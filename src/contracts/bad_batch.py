"""Demonstração do contrato de dados interceptando lotes ruins (Etapa 1).

Cenários de ingestão (política "gate"):
  A. Lote com 1 erro injetado por regra (R2–R9) + 1 aviso  -> APROVADO COM QUARENTENA
  B. Lote bruto do sistema legado (sem saneamento)         -> BLOQUEADO (B2)
  C. Quebra de schema: coluna monthly_income ausente       -> BLOQUEADO (R1)

Gera reports/contract_validation.md como evidência.

Uso:
    uv run python -m src.contracts.bad_batch
"""

import logging

import numpy as np
import pandas as pd

from src.config import (
    DATA_PROCESSED_DIR,
    FEATURES,
    PRODUCTION_FILE,
    RANDOM_SEED,
    REPORTS_DIR,
    TARGET,
)
from src.contracts.schema import BATCH_RULES, CONTRACT_VERSION, RULES, WARNINGS
from src.contracts.validate import ValidationResult, log_result, persist_result, validate_batch

logger = logging.getLogger(__name__)

BATCH_SIZE = 1_000
OUTPUT_FILE = REPORTS_DIR / "contract_validation.md"

# (linha, regra esperada, descrição do erro, coluna, valor)
INJECTIONS = [
    (0, "R2", "Cliente menor de idade (age = 15)", "age", 15),
    (1, "R3", "Renda mensal ausente", "monthly_income", np.nan),
    (2, "R4", "Código sentinela 98 em atrasos 90+", "past_due_90", 98),
    (3, "R5", "Uso de crédito rotativo implausível (50.708)", "revolving_utilization", 50_708.0),
    (4, "R6", "Número de dependentes ausente", "dependents", np.nan),
    (5, "R7", "Rótulo inválido (alvo = 2)", TARGET, 2),
    (6, "R9", "Dívida 5.000x a renda (debt_ratio incoerente)", "debt_ratio", 5_000.0),
    (8, "R8", "Registro duplicado (cópia da linha 7)", None, None),
    (9, "W1", "Renda atípica de 150.000 (aviso, não bloqueia)", "monthly_income", 150_000.0),
]


def build_injected_batch(clean: pd.DataFrame) -> pd.DataFrame:
    batch = clean.sample(BATCH_SIZE, random_state=RANDOM_SEED).reset_index(drop=True)
    for row, _, _, col, value in INJECTIONS:
        if col is None:  # duplicata: copia features e alvo da linha anterior
            for c in [*FEATURES, TARGET]:
                batch.at[row, c] = batch.at[row - 1, c]
        else:
            batch.loc[row, col] = value
    return batch


def _detected_rules(result: ValidationResult, row: int) -> str:
    fails = pd.concat([result.failures, result.warnings])
    fails = fails[fails["index"].notna()]
    rules = sorted(set(fails.loc[fails["index"].astype(int) == row, "rule_id"]))
    return ", ".join(rules) or "—"


def injection_table(result: ValidationResult) -> str:
    quarantined = set(result.quarantine.index)
    lines = [
        "| Linha | Erro injetado | Regra esperada | Regra(s) detectada(s) | Ação |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row, rule, desc, *_ in INJECTIONS:
        detected = _detected_rules(result, row)
        action = "Quarentena" if row in quarantined else "Aceito (apenas log)"
        ok = "✅" if rule in detected else "❌"
        lines.append(f"| {row} | {desc} | {rule} | {ok} {detected} | {action} |")
    return "\n".join(lines)


def scenario_section(title: str, expected: str, result: ValidationResult) -> list[str]:
    s = result.summary()
    return [
        f"### {title}",
        "",
        f"- **Esperado:** {expected}",
        f"- **Status:** `{s['status']}`",
        f"- **Motivo:** {s['reason']}",
        (
            f"- **Registros:** {s['n_rows']} recebidos · {s['n_valid']} aceitos · "
            f"{s['n_quarantined']} em quarentena ({s['failure_rate']:.2%})"
        ),
        f"- **Violações por regra:** `{s['violations_by_rule']}`",
        f"- **Avisos por regra:** `{s['warnings_by_rule']}`",
        "",
    ]


def build_report(results: dict[str, tuple[str, ValidationResult]]) -> str:
    rules = "\n".join(f"| {k} | Rígida | {v} |" for k, v in RULES.items())
    warns = "\n".join(f"| {k} | Aviso | {v} |" for k, v in WARNINGS.items())
    batch = "\n".join(f"| {k} | Lote | {v} |" for k, v in BATCH_RULES.items())
    parts = [
        "# Evidência — Contrato de Dados interceptando lotes inválidos",
        "",
        (
            f"> Gerado por `src/contracts/bad_batch.py` · Contrato `v{CONTRACT_VERSION}` "
            "(`contracts/credit_contract_v1.yaml`)"
        ),
        "",
        "## Regras do contrato",
        "",
        "| ID | Severidade | Regra |",
        "| --- | --- | --- |",
        rules,
        warns,
        batch,
        "",
        "## Cenários de ingestão",
        "",
    ]
    for title, (expected, result) in results.items():
        parts += scenario_section(title, expected, result)
        if title.startswith("A."):
            parts += [injection_table(result), ""]
    return "\n".join(parts)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    clean = pd.read_csv(DATA_PROCESSED_DIR / "production_clean.csv")
    raw = pd.read_csv(PRODUCTION_FILE)

    batch_a = build_injected_batch(clean)
    batch_b = raw.sample(BATCH_SIZE, random_state=RANDOM_SEED)
    batch_c = clean.sample(BATCH_SIZE, random_state=RANDOM_SEED).drop(columns="monthly_income")

    results = {
        "A. Lote com um erro injetado por regra": (
            "registros inválidos em quarentena; lote segue (taxa < 5%)",
            validate_batch(batch_a, batch_id="demo_A_erros_injetados"),
        ),
        "B. Lote bruto do sistema legado": (
            "lote BLOQUEADO por excesso de registros inválidos (B2)",
            validate_batch(batch_b, batch_id="demo_B_lote_legado"),
        ),
        "C. Quebra de schema (coluna ausente)": (
            "lote BLOQUEADO por falha estrutural (R1)",
            validate_batch(batch_c, batch_id="demo_C_quebra_schema"),
        ),
    }
    for _, result in results.values():
        log_result(result)
        persist_result(result)

    OUTPUT_FILE.write_text(build_report(results), encoding="utf-8")
    logger.info("Evidência salva em %s", OUTPUT_FILE)


if __name__ == "__main__":
    main()
