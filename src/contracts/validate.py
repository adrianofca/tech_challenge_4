"""Validação de lotes contra o contrato de dados.

Política híbrida:
- Falha estrutural (R1) ou volume abaixo do mínimo (B1)  -> lote BLOQUEADO.
- Taxa de registros inválidos acima do limite (B2)         -> lote BLOQUEADO.
- Caso contrário: registros inválidos vão para quarentena e os válidos seguem.
- Avisos (W*) nunca bloqueiam; são apenas registrados.

Há duas políticas:
- "gate": ingestão de produção (aplica B1 e B2).
- "curation": saneamento único de base histórica (nunca bloqueia por taxa).

Uso (saneia as bases histórica de referência e de produção):
    uv run python -m src.contracts.validate
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

import pandas as pd
import pandera.pandas as pa

from src.config import DATA_PROCESSED_DIR, PRODUCTION_FILE, REFERENCE_FILE, ROOT_DIR
from src.contracts.schema import (
    CONTRACT_VERSION,
    HARD_SCHEMA,
    MAX_FAILURE_RATE,
    MIN_BATCH_ROWS,
    SOFT_SCHEMA,
    rule_id_for,
)

logger = logging.getLogger(__name__)

QUARANTINE_DIR = ROOT_DIR / "data" / "quarantine"
VALIDATION_REPORTS_DIR = ROOT_DIR / "reports" / "validation"

Status = Literal["APPROVED", "APPROVED_WITH_QUARANTINE", "BLOCKED"]
Policy = Literal["gate", "curation"]


@dataclass
class ValidationResult:
    batch_id: str
    policy: Policy
    status: Status
    reason: str
    n_rows: int
    valid: pd.DataFrame = field(repr=False)
    quarantine: pd.DataFrame = field(repr=False)
    failures: pd.DataFrame = field(repr=False)
    warnings: pd.DataFrame = field(repr=False)
    contract_version: str = CONTRACT_VERSION
    validated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    @property
    def failure_rate(self) -> float:
        return len(self.quarantine) / self.n_rows if self.n_rows else 0.0

    def summary(self) -> dict:
        """Resumo agregado (sem dados pessoais) para logs e métricas."""
        return {
            "batch_id": self.batch_id,
            "contract_version": self.contract_version,
            "policy": self.policy,
            "validated_at": self.validated_at,
            "status": self.status,
            "reason": self.reason,
            "n_rows": self.n_rows,
            "n_valid": len(self.valid),
            "n_quarantined": len(self.quarantine),
            "failure_rate": round(self.failure_rate, 4),
            "violations_by_rule": _count_by_rule(self.failures),
            "warnings_by_rule": _count_by_rule(self.warnings),
        }


def _count_by_rule(failures: pd.DataFrame) -> dict[str, int]:
    if failures.empty:
        return {}
    # Conta registros distintos por regra (falha estrutural, sem índice, conta 1).
    counts = (
        failures.assign(index=failures["index"].astype(str))
        .drop_duplicates(["index", "rule_id"])
        .groupby("rule_id")
        .size()
    )
    return {k: int(v) for k, v in counts.sort_index().items()}


def _collect_failures(schema: pa.DataFrameSchema, df: pd.DataFrame) -> pd.DataFrame:
    """Executa o schema em modo lazy e devolve as falhas com o id da regra."""
    try:
        schema.validate(df, lazy=True)
        failures = pd.DataFrame(columns=["column", "check", "failure_case", "index"])
    except pa.errors.SchemaErrors as exc:
        failures = exc.failure_cases[["column", "check", "failure_case", "index"]].copy()
    failures["rule_id"] = [
        rule_id_for(col, chk) for col, chk in zip(failures["column"], failures["check"])
    ]
    return failures


def validate_batch(
    df: pd.DataFrame,
    batch_id: str,
    policy: Policy = "gate",
    max_failure_rate: float = MAX_FAILURE_RATE,
    min_rows: int = MIN_BATCH_ROWS,
) -> ValidationResult:
    df = df.reset_index(drop=True)
    failures = _collect_failures(HARD_SCHEMA, df)
    warnings = _collect_failures(SOFT_SCHEMA, df)

    structural = failures[failures["index"].isna()]
    row_failures = failures[failures["index"].notna()]

    def result(status: Status, reason: str, valid: pd.DataFrame, quarantine: pd.DataFrame):
        return ValidationResult(
            batch_id=batch_id,
            policy=policy,
            status=status,
            reason=reason,
            n_rows=len(df),
            valid=valid,
            quarantine=quarantine,
            failures=failures,
            warnings=warnings,
        )

    empty = df.iloc[0:0]

    if not structural.empty:
        rules = ", ".join(sorted(structural["rule_id"].unique()))
        detail = "; ".join(structural["failure_case"].astype(str).unique()[:5])
        return result("BLOCKED", f"Falha estrutural ({rules}): {detail}", empty, df)

    if policy == "gate" and len(df) < min_rows:
        return result("BLOCKED", f"B1: lote com {len(df)} registros (< {min_rows})", empty, df)

    bad_idx = row_failures["index"].astype(int).unique()
    rules_per_row = (
        row_failures.assign(index=row_failures["index"].astype(int))
        .groupby("index")["rule_id"]
        .agg(lambda s: ";".join(sorted(set(s))))
    )
    quarantine = df.loc[bad_idx].assign(violated_rules=rules_per_row.reindex(bad_idx).values)
    valid = df.drop(index=bad_idx)
    rate = len(bad_idx) / len(df) if len(df) else 0.0

    if policy == "gate" and rate > max_failure_rate:
        return result(
            "BLOCKED",
            f"B2: {rate:.1%} de registros inválidos (> {max_failure_rate:.0%})",
            empty,
            quarantine,
        )
    if len(bad_idx):
        return result(
            "APPROVED_WITH_QUARANTINE",
            f"{len(bad_idx)} registro(s) em quarentena ({rate:.2%})",
            valid,
            quarantine,
        )
    return result("APPROVED", "Todos os registros válidos", valid, quarantine)


def persist_result(result: ValidationResult) -> None:
    """Salva a quarentena (dados — fora do Git) e o resumo (agregado — versionado)."""
    QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)
    VALIDATION_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    if not result.quarantine.empty:
        result.quarantine.to_csv(QUARANTINE_DIR / f"{result.batch_id}.csv", index=False)
    (VALIDATION_REPORTS_DIR / f"{result.batch_id}.json").write_text(
        json.dumps(result.summary(), indent=2, ensure_ascii=False), encoding="utf-8"
    )


def log_result(result: ValidationResult) -> None:
    s = result.summary()
    level = logging.ERROR if result.status == "BLOCKED" else logging.INFO
    logger.log(
        level,
        "lote=%s status=%s linhas=%d válidas=%d quarentena=%d motivo=%s violações=%s avisos=%s",
        s["batch_id"],
        s["status"],
        s["n_rows"],
        s["n_valid"],
        s["n_quarantined"],
        s["reason"],
        s["violations_by_rule"],
        s["warnings_by_rule"],
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for name, path in (("reference", REFERENCE_FILE), ("production", PRODUCTION_FILE)):
        df = pd.read_csv(path)
        result = validate_batch(df, batch_id=f"{name}_curation", policy="curation")
        log_result(result)
        persist_result(result)
        out = DATA_PROCESSED_DIR / f"{name}_clean.csv"
        result.valid.to_csv(out, index=False)
        logger.info("Base saneada salva em %s (%d registros)", out, len(result.valid))


if __name__ == "__main__":
    main()
