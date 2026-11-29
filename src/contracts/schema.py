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

# Política de lote (aplicada em src/contracts/validate.py)
MAX_FAILURE_RATE = 0.05  # B2: acima disso o lote inteiro é bloqueado
MIN_BATCH_ROWS = 100  # B1: volume mínimo para um lote ser processado

RULES = {
    "R1": "Estrutura: colunas obrigatórias presentes e com tipo correto",
    "R2": "age entre 18 e 100",
    "R3": "monthly_income não nula e >= 0",
    "R4": "atrasos (30-59, 60-89, 90+) entre 0 e 20 (bloqueia códigos sentinela 96/98)",
    "R5": "revolving_utilization entre 0 e 10",
    "R6": "dependents não nulo, entre 0 e 20",
    "R7": "serious_dlqin2yrs em {0, 1}",
    "R8": "sem registros duplicados (features + alvo) e record_id único",
    "R9": "debt_ratio >= 0 e coerente com a renda declarada (<= 10)",
}
WARNINGS = {
    "W1": "monthly_income > 100.000 (renda atípica)",
    "W2": "age > 90 (idade atípica)",
    "W3": "revolving_utilization > 1 (uso acima do limite de crédito)",
}
BATCH_RULES = {
    "B1": f"lote com pelo menos {MIN_BATCH_ROWS} registros",
    "B2": f"taxa de registros inválidos <= {MAX_FAILURE_RATE:.0%}",
}


# --- Checks customizados registrados (serializáveis no YAML do contrato) ---


@extensions.register_check_method(statistics=["columns"], supported_types=pd.DataFrame)
def no_duplicate_rows(df: pd.DataFrame, *, columns: list[str]) -> pd.Series:
    """Marca como inválida toda ocorrência repetida (mantém a primeira)."""
    cols = [c for c in columns if c in df.columns]
    return ~df[cols].duplicated(keep="first")


@extensions.register_check_method(statistics=["max_ratio"], supported_types=pd.DataFrame)
def debt_ratio_coherent(df: pd.DataFrame, *, max_ratio: float) -> pd.Series:
    """debt_ratio só é confiável quando há renda; com renda, deve ser <= max_ratio."""
    if not {"debt_ratio", "monthly_income"} <= set(df.columns):
        return pd.Series(True, index=df.index)  # ausência de coluna é tratada pela R1
    return (df["debt_ratio"] <= max_ratio) | df["monthly_income"].isna()


def _err(rule_id: str) -> str:
    return f"{rule_id}: {RULES.get(rule_id) or WARNINGS[rule_id]}"


_past_due_columns = {
    col: pa.Column(int, pa.Check.in_range(0, 20, error=_err("R4")), nullable=False)
    for col in PAST_DUE_COLUMNS
}

HARD_SCHEMA = pa.DataFrameSchema(
    name=f"{CONTRACT_NAME}_hard",
    columns={
        ID_COLUMN: pa.Column(int, nullable=False, unique=True),
        "age": pa.Column(int, pa.Check.in_range(18, 100, error=_err("R2")), nullable=False),
        "monthly_income": pa.Column(float, pa.Check.ge(0, error=_err("R3")), nullable=False),
        "revolving_utilization": pa.Column(
            float, pa.Check.in_range(0, 10, error=_err("R5")), nullable=False
        ),
        "dependents": pa.Column(float, pa.Check.in_range(0, 20, error=_err("R6")), nullable=False),
        "debt_ratio": pa.Column(float, pa.Check.ge(0, error=_err("R9")), nullable=False),
        "open_credit_lines": pa.Column(int, pa.Check.ge(0), nullable=False),
        "real_estate_loans": pa.Column(int, pa.Check.ge(0), nullable=False),
        **_past_due_columns,
        # O alvo só existe quando o rótulo chega (dados históricos/feedback);
        # lotes de scoring em tempo real não o possuem.
        TARGET: pa.Column(int, pa.Check.isin([0, 1], error=_err("R7")), required=False),
    },
    checks=[
        pa.Check.no_duplicate_rows(columns=[*FEATURES, TARGET], error=_err("R8")),
        pa.Check.debt_ratio_coherent(max_ratio=10, error=_err("R9")),
    ],
    strict=False,  # colunas extras (ex.: predições) são permitidas
)

SOFT_SCHEMA = pa.DataFrameSchema(
    name=f"{CONTRACT_NAME}_soft",
    columns={
        "monthly_income": pa.Column(
            float, pa.Check.le(100_000, error=_err("W1")), nullable=True, required=False
        ),
        "age": pa.Column(int, pa.Check.le(90, error=_err("W2")), required=False),
        "revolving_utilization": pa.Column(
            float, pa.Check.le(1, error=_err("W3")), required=False
        ),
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


def export_contract() -> None:
    """Gera o documento do contrato versionado (metadados + schemas Pandera)."""
    document = {
        "contract": {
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
            "rules": {
                "hard": RULES,
                "soft_warnings": WARNINGS,
                "batch": BATCH_RULES,
            },
        },
        "hard_schema": yaml.safe_load(HARD_SCHEMA.to_yaml()),
        "soft_schema": yaml.safe_load(SOFT_SCHEMA.to_yaml()),
    }
    CONTRACT_FILE.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "# Data Contract versionado — gerado por `uv run python -m src.contracts.schema`.\n"
        "# Não editar manualmente: altere src/contracts/schema.py e incremente a versão.\n"
    )
    CONTRACT_FILE.write_text(
        header + yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    print(f"Contrato v{CONTRACT_VERSION} exportado para {CONTRACT_FILE}")


if __name__ == "__main__":
    export_contract()
