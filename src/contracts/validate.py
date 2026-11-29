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
from pathlib import Path
from typing import Literal, TypedDict

import pandas as pd
import pandera.pandas as pa

from src.config import (
    PRODUCTION_CLEAN_FILE,
    PRODUCTION_FILE,
    REFERENCE_CLEAN_FILE,
    REFERENCE_FILE,
    ROOT_DIR,
)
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
FAILURE_COLUMNS = ["column", "check", "failure_case", "index"]

Status = Literal["APPROVED", "APPROVED_WITH_QUARANTINE", "BLOCKED"]
Policy = Literal["gate", "curation"]


class ValidationSummary(TypedDict):
    """Resumo agregado de um lote (sem dados pessoais) para logs e métricas."""

    batch_id: str
    contract_version: str
    policy: Policy
    validated_at: str
    status: Status
    reason: str
    n_rows: int
    n_valid: int
    n_quarantined: int
    failure_rate: float
    violations_by_rule: dict[str, int]
    warnings_by_rule: dict[str, int]


@dataclass(frozen=True)
class Decision:
    """Veredito sobre o lote; reject_all indica que nenhum registro é aproveitado."""

    status: Status
    reason: str
    reject_all: bool = False


@dataclass
class ValidationResult:
    batch_id: str
    policy: Policy
    decision: Decision
    n_rows: int
    valid: pd.DataFrame = field(repr=False)
    quarantine: pd.DataFrame = field(repr=False)
    failures: pd.DataFrame = field(repr=False)
    warnings: pd.DataFrame = field(repr=False)
    contract_version: str = CONTRACT_VERSION
    validated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    @property
    def status(self) -> Status:
        return self.decision.status

    @property
    def reason(self) -> str:
        return self.decision.reason

    @property
    def failure_rate(self) -> float:
        return len(self.quarantine) / self.n_rows if self.n_rows else 0.0

    def summary(self) -> ValidationSummary:
        return ValidationSummary(
            batch_id=self.batch_id,
            contract_version=self.contract_version,
            policy=self.policy,
            validated_at=self.validated_at,
            status=self.status,
            reason=self.reason,
            n_rows=self.n_rows,
            n_valid=len(self.valid),
            n_quarantined=len(self.quarantine),
            failure_rate=round(self.failure_rate, 4),
            violations_by_rule=_count_by_rule(self.failures),
            warnings_by_rule=_count_by_rule(self.warnings),
        )


def _count_by_rule(failures: pd.DataFrame) -> dict[str, int]:
    """Conta registros distintos por regra (falha estrutural, sem índice, conta 1)."""
    if failures.empty:
        return {}
    counts = (
        failures.assign(index=failures["index"].astype(str))
        .drop_duplicates(["index", "rule_id"])
        .groupby("rule_id")
        .size()
    )
    return {rule: int(count) for rule, count in counts.sort_index().items()}


def _collect_failures(schema: pa.DataFrameSchema, df: pd.DataFrame) -> pd.DataFrame:
    """Executa o schema em modo lazy e devolve as falhas com o id da regra."""
    try:
        schema.validate(df, lazy=True)
        failures = pd.DataFrame(columns=FAILURE_COLUMNS)
    except pa.errors.SchemaErrors as exc:
        failures = exc.failure_cases[FAILURE_COLUMNS].copy()
    failures["rule_id"] = [
        rule_id_for(col, chk) for col, chk in zip(failures["column"], failures["check"])
    ]
    return failures


def _build_quarantine(df: pd.DataFrame, failures: pd.DataFrame) -> pd.DataFrame:
    """Registros com falha por linha, anotados com as regras violadas."""
    row_failures = failures[failures["index"].notna()]
    row_index = row_failures["index"].astype(int)
    rules_per_row = (
        row_failures.assign(index=row_index)
        .groupby("index")["rule_id"]
        .agg(lambda rules: ";".join(sorted(set(rules))))
    )
    bad_index = row_index.unique()
    return df.loc[bad_index].assign(violated_rules=rules_per_row.reindex(bad_index).values)


def _structural_reason(failures: pd.DataFrame) -> str | None:
    """Motivo do bloqueio por falha estrutural (sem índice de linha), se houver."""
    structural = failures[failures["index"].isna()]
    if structural.empty:
        return None
    rules = ", ".join(sorted(structural["rule_id"].unique()))
    detail = "; ".join(structural["failure_case"].astype(str).unique()[:5])
    return f"Falha estrutural ({rules}): {detail}"


def _decide(
    n_rows: int, n_invalid: int, structural_reason: str | None, policy: Policy
) -> Decision:
    """Aplica a política do lote (R1, B1, B2) e decide o status."""
    if structural_reason:
        return Decision("BLOCKED", structural_reason, reject_all=True)
    if policy == "gate" and n_rows < MIN_BATCH_ROWS:
        reason = f"B1: lote com {n_rows} registros (< {MIN_BATCH_ROWS})"
        return Decision("BLOCKED", reason, reject_all=True)
    rate = n_invalid / n_rows if n_rows else 0.0
    if policy == "gate" and rate > MAX_FAILURE_RATE:
        reason = f"B2: {rate:.1%} de registros inválidos (> {MAX_FAILURE_RATE:.0%})"
        return Decision("BLOCKED", reason)
    if n_invalid:
        reason = f"{n_invalid} registro(s) em quarentena ({rate:.2%})"
        return Decision("APPROVED_WITH_QUARANTINE", reason)
    return Decision("APPROVED", "Todos os registros válidos")


def _route_records(
    df: pd.DataFrame, quarantine: pd.DataFrame, decision: Decision
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Separa (válidos, quarentena) conforme a decisão."""
    if decision.reject_all:
        return df.iloc[0:0], df
    if decision.status == "BLOCKED":
        return df.iloc[0:0], quarantine
    return df.drop(index=quarantine.index), quarantine


def validate_batch(df: pd.DataFrame, batch_id: str, policy: Policy = "gate") -> ValidationResult:
    """Valida um lote contra o contrato e aplica a política de ingestão."""
    df = df.reset_index(drop=True)
    failures = _collect_failures(HARD_SCHEMA, df)
    quarantine = _build_quarantine(df, failures)
    decision = _decide(len(df), len(quarantine), _structural_reason(failures), policy)
    valid, quarantine = _route_records(df, quarantine, decision)
    return ValidationResult(
        batch_id=batch_id,
        policy=policy,
        decision=decision,
        n_rows=len(df),
        valid=valid,
        quarantine=quarantine,
        failures=failures,
        warnings=_collect_failures(SOFT_SCHEMA, df),
    )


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
    summary = result.summary()
    level = logging.ERROR if result.status == "BLOCKED" else logging.INFO
    logger.log(
        level,
        "lote=%s status=%s linhas=%d válidas=%d quarentena=%d motivo=%s violações=%s avisos=%s",
        summary["batch_id"],
        summary["status"],
        summary["n_rows"],
        summary["n_valid"],
        summary["n_quarantined"],
        summary["reason"],
        summary["violations_by_rule"],
        summary["warnings_by_rule"],
    )


def curate(name: str, source: Path, target: Path) -> None:
    """Saneia uma base histórica: mantém só os registros válidos."""
    result = validate_batch(pd.read_csv(source), batch_id=f"{name}_curation", policy="curation")
    log_result(result)
    persist_result(result)
    result.valid.to_csv(target, index=False)
    logger.info("Base saneada salva em %s (%d registros)", target, len(result.valid))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    curate("reference", REFERENCE_FILE, REFERENCE_CLEAN_FILE)
    curate("production", PRODUCTION_FILE, PRODUCTION_CLEAN_FILE)


if __name__ == "__main__":
    main()
