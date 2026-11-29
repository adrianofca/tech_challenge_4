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
from typing import NamedTuple

import numpy as np
import pandas as pd

from src.config import (
    FEATURES,
    PRODUCTION_CLEAN_FILE,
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


class Injection(NamedTuple):
    row: int
    rule_id: str
    description: str
    column: str | None  # None => duplica a linha anterior
    value: float | None


class Scenario(NamedTuple):
    title: str
    expected: str
    result: ValidationResult


INJECTIONS = [
    Injection(0, "R2", "Cliente menor de idade (age = 15)", "age", 15),
    Injection(1, "R3", "Renda mensal ausente", "monthly_income", np.nan),
    Injection(2, "R4", "Código sentinela 98 em atrasos 90+", "past_due_90", 98),
    Injection(
        3, "R5", "Uso de crédito rotativo implausível (50.708)", "revolving_utilization", 50_708.0
    ),
    Injection(4, "R6", "Número de dependentes ausente", "dependents", np.nan),
    Injection(5, "R7", "Rótulo inválido (alvo = 2)", TARGET, 2),
    Injection(6, "R9", "Dívida 5.000x a renda (debt_ratio incoerente)", "debt_ratio", 5_000.0),
    Injection(8, "R8", "Registro duplicado (cópia da linha 7)", None, None),
    Injection(
        9, "W1", "Renda atípica de 150.000 (aviso, não bloqueia)", "monthly_income", 150_000.0
    ),
]


def build_injected_batch(clean: pd.DataFrame) -> pd.DataFrame:
    batch = clean.sample(BATCH_SIZE, random_state=RANDOM_SEED).reset_index(drop=True)
    for injection in INJECTIONS:
        if injection.column is None:  # duplicata: copia features e alvo da linha anterior
            for col in [*FEATURES, TARGET]:
                batch.at[injection.row, col] = batch.at[injection.row - 1, col]
        else:
            batch.loc[injection.row, injection.column] = injection.value
    return batch


def _detected_rules(result: ValidationResult, row: int) -> str:
    failures = pd.concat([result.failures, result.warnings])
    failures = failures[failures["index"].notna()]
    rules = sorted(set(failures.loc[failures["index"].astype(int) == row, "rule_id"]))
    return ", ".join(rules) or "—"


def injection_table(result: ValidationResult) -> str:
    quarantined = set(result.quarantine.index)
    lines = [
        "| Linha | Erro injetado | Regra esperada | Regra(s) detectada(s) | Ação |",
        "| --- | --- | --- | --- | --- |",
    ]
    for injection in INJECTIONS:
        detected = _detected_rules(result, injection.row)
        action = "Quarentena" if injection.row in quarantined else "Aceito (apenas log)"
        mark = "✅" if injection.rule_id in detected else "❌"
        lines.append(
            f"| {injection.row} | {injection.description} | {injection.rule_id} "
            f"| {mark} {detected} | {action} |"
        )
    return "\n".join(lines)


def scenario_section(scenario: Scenario) -> list[str]:
    summary = scenario.result.summary()
    return [
        f"### {scenario.title}",
        "",
        f"- **Esperado:** {scenario.expected}",
        f"- **Status:** `{summary['status']}`",
        f"- **Motivo:** {summary['reason']}",
        (
            f"- **Registros:** {summary['n_rows']} recebidos · {summary['n_valid']} aceitos · "
            f"{summary['n_quarantined']} em quarentena ({summary['failure_rate']:.2%})"
        ),
        f"- **Violações por regra:** `{summary['violations_by_rule']}`",
        f"- **Avisos por regra:** `{summary['warnings_by_rule']}`",
        "",
    ]


def _rules_table() -> str:
    rows = [
        *(f"| {rule_id} | Rígida | {text} |" for rule_id, text in RULES.items()),
        *(f"| {rule_id} | Aviso | {text} |" for rule_id, text in WARNINGS.items()),
        *(f"| {rule_id} | Lote | {text} |" for rule_id, text in BATCH_RULES.items()),
    ]
    return "\n".join(["| ID | Severidade | Regra |", "| --- | --- | --- |", *rows])


def build_report(scenarios: list[Scenario]) -> str:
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
        _rules_table(),
        "",
        "## Cenários de ingestão",
        "",
    ]
    for scenario in scenarios:
        parts += scenario_section(scenario)
        if scenario.title.startswith("A."):
            parts += [injection_table(scenario.result), ""]
    return "\n".join(parts)


# (batch_id, título, resultado esperado) — na mesma ordem dos lotes de run_scenarios
SCENARIO_SPECS = [
    (
        "demo_A_erros_injetados",
        "A. Lote com um erro injetado por regra",
        "registros inválidos em quarentena; lote segue (taxa < 5%)",
    ),
    (
        "demo_B_lote_legado",
        "B. Lote bruto do sistema legado",
        "lote BLOQUEADO por excesso de registros inválidos (B2)",
    ),
    (
        "demo_C_quebra_schema",
        "C. Quebra de schema (coluna ausente)",
        "lote BLOQUEADO por falha estrutural (R1)",
    ),
]


def run_scenarios(clean: pd.DataFrame, raw: pd.DataFrame) -> list[Scenario]:
    batches = [
        build_injected_batch(clean),
        raw.sample(BATCH_SIZE, random_state=RANDOM_SEED),
        clean.sample(BATCH_SIZE, random_state=RANDOM_SEED).drop(columns="monthly_income"),
    ]
    return [
        Scenario(title, expected, validate_batch(batch, batch_id=batch_id))
        for (batch_id, title, expected), batch in zip(SCENARIO_SPECS, batches, strict=True)
    ]


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    scenarios = run_scenarios(pd.read_csv(PRODUCTION_CLEAN_FILE), pd.read_csv(PRODUCTION_FILE))
    for scenario in scenarios:
        log_result(scenario.result)
        persist_result(scenario.result)
    OUTPUT_FILE.write_text(build_report(scenarios), encoding="utf-8")
    logger.info("Evidência salva em %s", OUTPUT_FILE)


if __name__ == "__main__":
    main()
