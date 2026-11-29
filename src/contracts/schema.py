"""Contrato de dados (Data Contract) da entrada do modelo de crédito.

Define, com Pandera:
- HARD_SCHEMA: regras rígidas (R1–R9). Violação => registro em quarentena
  ou lote bloqueado.
- SOFT_SCHEMA: avisos (W1–W3). Violação => apenas registrado em log
  (dado suspeito, não inválido — sinal precoce de drift).

Uso (exporta o contrato versionado para contracts/):
    uv run python -m src.contracts.schema
"""

import pandas as pd
import pandera.pandas as pa
import yaml
from pandera import extensions

from src.config import FEATURES, ID_COLUMN, PAST_DUE_COLUMNS, ROOT_DIR, TARGET

CONTRACT_NAME = "credit_scoring_input"
CONTRACT_VERSION = "1.0.0"
CONTRACT_FILE = ROOT_DIR / "contracts" / "credit_contract_v1.yaml"

# Limites das regras rígidas
AGE_MIN, AGE_MAX = 18, 100
PAST_DUE_MAX = 20
REVOLVING_MAX = 10
DEPENDENTS_MAX = 20
DEBT_RATIO_MAX = 10
SENTINEL_CODES = (96, 98)

# Limites dos avisos
WARN_INCOME_MAX = 100_000
WARN_AGE_MAX = 90
WARN_REVOLVING_MAX = 1

# Política de lote (aplicada em src/contracts/validate.py)
MAX_FAILURE_RATE = 0.05  # B2: acima disso o lote inteiro é bloqueado
MIN_BATCH_ROWS = 100  # B1: volume mínimo para um lote ser processado

RULES = {
    "R1": "Estrutura: colunas obrigatórias presentes e com tipo correto",
    "R2": f"age entre {AGE_MIN} e {AGE_MAX}",
    "R3": "monthly_income não nula e >= 0",
    "R4": (
        f"atrasos (30-59, 60-89, 90+) entre 0 e {PAST_DUE_MAX} "
        f"(bloqueia códigos sentinela {SENTINEL_CODES[0]}/{SENTINEL_CODES[1]})"
    ),
    "R5": f"revolving_utilization entre 0 e {REVOLVING_MAX}",
    "R6": f"dependents não nulo, entre 0 e {DEPENDENTS_MAX}",
    "R7": "serious_dlqin2yrs em {0, 1}",
    "R8": "sem registros duplicados (features + alvo) e record_id único",
    "R9": f"debt_ratio >= 0 e coerente com a renda declarada (<= {DEBT_RATIO_MAX})",
}
WARNINGS = {
    "W1": f"monthly_income > {WARN_INCOME_MAX:,} (renda atípica)".replace(",", "."),
    "W2": f"age > {WARN_AGE_MAX} (idade atípica)",
    "W3": f"revolving_utilization > {WARN_REVOLVING_MAX} (uso acima do limite de crédito)",
}
BATCH_RULES = {
    "B1": f"lote com pelo menos {MIN_BATCH_ROWS} registros",
    "B2": f"taxa de registros inválidos <= {MAX_FAILURE_RATE:.0%}",
}


# --- Checks customizados registrados (serializáveis no YAML do contrato) ---


@extensions.register_check_method(statistics=["columns"], supported_types=pd.DataFrame)
def no_duplicate_rows(df: pd.DataFrame, *, columns: list[str]) -> pd.Series:
    """Marca como inválida toda ocorrência repetida (mantém a primeira)."""
    present = [col for col in columns if col in df.columns]
    return ~df[present].duplicated(keep="first")


@extensions.register_check_method(statistics=["max_ratio"], supported_types=pd.DataFrame)
def debt_ratio_coherent(df: pd.DataFrame, *, max_ratio: float) -> pd.Series:
    """debt_ratio só é confiável quando há renda; com renda, deve ser <= max_ratio."""
    if not {"debt_ratio", "monthly_income"} <= set(df.columns):
        return pd.Series(True, index=df.index)  # ausência de coluna é tratada pela R1
    return (df["debt_ratio"] <= max_ratio) | df["monthly_income"].isna()


def _rule_message(rule_id: str) -> str:
    """Mensagem de falha no formato 'ID: descrição' (usada para mapear a regra)."""
    return f"{rule_id}: {RULES.get(rule_id) or WARNINGS[rule_id]}"


def _past_due_columns() -> dict[str, pa.Column]:
    check = pa.Check.in_range(0, PAST_DUE_MAX, error=_rule_message("R4"))
    return {col: pa.Column(int, check, nullable=False) for col in PAST_DUE_COLUMNS}


def _required(dtype: type, check: pa.Check) -> pa.Column:
    """Coluna obrigatória e não nula."""
    return pa.Column(dtype, check, nullable=False)


HARD_SCHEMA = pa.DataFrameSchema(
    name=f"{CONTRACT_NAME}_hard",
    columns={
        ID_COLUMN: pa.Column(int, nullable=False, unique=True),
        "age": _required(
            int, pa.Check.in_range(AGE_MIN, AGE_MAX, error=_rule_message("R2"))
        ),
        "monthly_income": _required(float, pa.Check.ge(0, error=_rule_message("R3"))),
        "revolving_utilization": _required(
            float, pa.Check.in_range(0, REVOLVING_MAX, error=_rule_message("R5"))
        ),
        "dependents": _required(
            float, pa.Check.in_range(0, DEPENDENTS_MAX, error=_rule_message("R6"))
        ),
        "debt_ratio": _required(float, pa.Check.ge(0, error=_rule_message("R9"))),
        "open_credit_lines": pa.Column(int, pa.Check.ge(0), nullable=False),
        "real_estate_loans": pa.Column(int, pa.Check.ge(0), nullable=False),
        **_past_due_columns(),
        # O alvo só existe quando o rótulo chega (dados históricos/feedback);
        # lotes de scoring em tempo real não o possuem.
        TARGET: pa.Column(int, pa.Check.isin([0, 1], error=_rule_message("R7")), required=False),
    },
    checks=[
        pa.Check.no_duplicate_rows(columns=[*FEATURES, TARGET], error=_rule_message("R8")),
        pa.Check.debt_ratio_coherent(max_ratio=DEBT_RATIO_MAX, error=_rule_message("R9")),
    ],
    strict=False,  # colunas extras (ex.: predições) são permitidas
)


def _warning_column(dtype: type, max_value: float, rule_id: str) -> pa.Column:
    check = pa.Check.le(max_value, error=_rule_message(rule_id))
    return pa.Column(dtype, check, nullable=True, required=False)


SOFT_SCHEMA = pa.DataFrameSchema(
    name=f"{CONTRACT_NAME}_soft",
    columns={
        "monthly_income": _warning_column(float, WARN_INCOME_MAX, "W1"),
        "age": _warning_column(int, WARN_AGE_MAX, "W2"),
        "revolving_utilization": _warning_column(float, WARN_REVOLVING_MAX, "W3"),
    },
    strict=False,
)

# Falhas nativas do Pandera que não carregam o código da regra na mensagem.
_NATIVE_CHECK_RULES = {
    "column_in_dataframe": "R1",
    "dtype": "R1",
    "field_uniqueness": "R8",
}
_NULLABLE_RULES = {"monthly_income": "R3", "dependents": "R6"}


def rule_id_for(column: str | None, check: str) -> str:
    """Traduz uma falha do Pandera para o identificador da regra do contrato."""
    check = str(check)
    prefix = check.split(":", 1)[0]
    if prefix in RULES or prefix in WARNINGS:
        return prefix
    if check.startswith("dtype"):
        return "R1"
    if check == "not_nullable":
        return _NULLABLE_RULES.get(column, "R1")
    return _NATIVE_CHECK_RULES.get(check, "R1")


def _contract_metadata() -> dict:
    """Metadados do contrato: identificação, política de lote e catálogo de regras."""
    return {
        "name": CONTRACT_NAME,
        "version": CONTRACT_VERSION,
        "owner": "Time de Risco de Crédito / MLOps",
        "description": "Contrato de entrada do modelo de Credit Scoring (Give Me Some Credit).",
        "batch_policy": {
            "min_rows": MIN_BATCH_ROWS,
            "max_failure_rate": MAX_FAILURE_RATE,
            "on_row_failure": "quarentena do registro",
            "on_batch_failure": "bloqueio do lote inteiro",
            "on_structural_failure": "bloqueio do lote inteiro",
        },
        "rules": {"hard": RULES, "soft_warnings": WARNINGS, "batch": BATCH_RULES},
    }


def export_contract() -> None:
    """Gera o documento do contrato versionado (metadados + schemas Pandera)."""
    document = {
        "contract": _contract_metadata(),
        "hard_schema": yaml.safe_load(HARD_SCHEMA.to_yaml()),
        "soft_schema": yaml.safe_load(SOFT_SCHEMA.to_yaml()),
    }
    header = (
        "# Data Contract versionado — gerado por `uv run python -m src.contracts.schema`.\n"
        "# Não editar manualmente: altere src/contracts/schema.py e incremente a versão.\n"
    )
    content = yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
    CONTRACT_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONTRACT_FILE.write_text(header + content, encoding="utf-8")
    print(f"Contrato v{CONTRACT_VERSION} exportado para {CONTRACT_FILE}")


if __name__ == "__main__":
    export_contract()
