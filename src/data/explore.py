"""Análise exploratória do dataset bruto.

Gera reports/exploracao_dados.md com o perfil das colunas e as anomalias
que fundamentam as regras do contrato de dados (Etapa 1).

Uso:
    uv run python -m src.data.explore
"""

from collections.abc import Callable

import pandas as pd

from src.config import FEATURES, ID_COLUMN, PAST_DUE_COLUMNS, REPORTS_DIR, TARGET
from src.contracts.schema import AGE_MAX, AGE_MIN, REVOLVING_MAX, SENTINEL_CODES
from src.data.load import load_raw
from src.reporting.markdown import df_to_md

OUTPUT_FILE = REPORTS_DIR / "exploracao_dados.md"

# Cada verificação devolve uma máscara booleana com os registros anômalos.
ANOMALY_CHECKS: dict[str, Callable[[pd.DataFrame], pd.Series]] = {
    f"Idade < {AGE_MIN}": lambda df: df["age"] < AGE_MIN,
    "Idade = 0": lambda df: df["age"] == 0,
    f"Idade > {AGE_MAX}": lambda df: df["age"] > AGE_MAX,
    "Renda mensal nula": lambda df: df["monthly_income"].isna(),
    "Renda mensal = 0": lambda df: df["monthly_income"] == 0,
    "Dependentes nulos": lambda df: df["dependents"].isna(),
    f"Atrasos com código {SENTINEL_CODES[0]}/{SENTINEL_CODES[1]} (sentinela)": lambda df: (
        df[PAST_DUE_COLUMNS].isin(SENTINEL_CODES).any(axis=1)
    ),
    "Uso de crédito rotativo > 1 (acima do limite)": lambda df: df["revolving_utilization"] > 1,
    f"Uso de crédito rotativo > {REVOLVING_MAX} (implausível)": lambda df: (
        df["revolving_utilization"] > REVOLVING_MAX
    ),
    "Debt ratio > 1": lambda df: df["debt_ratio"] > 1,
    "Debt ratio > 1 com renda nula": lambda df: (
        (df["debt_ratio"] > 1) & df["monthly_income"].isna()
    ),
    "Linhas duplicadas (ignorando record_id)": lambda df: (
        df.drop(columns=ID_COLUMN).duplicated()
    ),
}


def _column_stats(series: pd.Series) -> dict[str, object]:
    return {
        "coluna": series.name,
        "tipo": str(series.dtype),
        "nulos_%": round(series.isna().mean() * 100, 2),
        "min": round(series.min(), 3),
        "p01": round(series.quantile(0.01), 3),
        "mediana": round(series.median(), 3),
        "p99": round(series.quantile(0.99), 3),
        "max": round(series.max(), 3),
    }


def column_profile(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame([_column_stats(df[col]) for col in [TARGET, *FEATURES]])


def anomaly_checks(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for label, check in ANOMALY_CHECKS.items():
        count = int(check(df).sum())
        share = round(count / len(df) * 100, 2)
        rows.append({"verificação": label, "ocorrências": count, "% do total": share})
    return pd.DataFrame(rows)


def _overview_lines(df: pd.DataFrame) -> list[str]:
    target_rate = df[TARGET].mean() * 100
    return [
        f"- Registros: **{len(df):,}**".replace(",", "."),
        f"- Features: **{len(FEATURES)}**",
        f"- Variável alvo: `{TARGET}` (inadimplência grave em 2 anos)",
        f"- Taxa de inadimplência: **{target_rate:.2f}%** (classe desbalanceada)",
    ]


def build_report(df: pd.DataFrame) -> str:
    return "\n".join(
        [
            "# Exploração do Dataset — Give Me Some Credit",
            "",
            "> Gerado automaticamente por `src/data/explore.py`.",
            "",
            "## Visão geral",
            "",
            *_overview_lines(df),
            "",
            "## Perfil das colunas",
            "",
            df_to_md(column_profile(df)),
            "",
            "## Anomalias encontradas",
            "",
            df_to_md(anomaly_checks(df)),
            "",
        ]
    )


def main() -> None:
    report = build_report(load_raw())
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(report, encoding="utf-8")
    print(report)
    print(f"\nRelatório salvo em {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
