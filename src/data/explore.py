"""Análise exploratória do dataset bruto.

Gera reports/exploracao_dados.md com o perfil das colunas e as anomalias
que fundamentam as regras do contrato de dados (Etapa 1).

Uso:
    uv run python -m src.data.explore
"""

import pandas as pd

from src.config import FEATURES, ID_COLUMN, PAST_DUE_COLUMNS, REPORTS_DIR, TARGET
from src.data.load import load_raw

OUTPUT_FILE = REPORTS_DIR / "exploracao_dados.md"


def _md_table(df: pd.DataFrame) -> str:
    """Converte um DataFrame em tabela Markdown (sem dependências extras)."""
    header = "| " + " | ".join(str(c) for c in df.columns) + " |"
    sep = "| " + " | ".join("---" for _ in df.columns) + " |"
    rows = ["| " + " | ".join(str(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join([header, sep, *rows])


def column_profile(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for col in [TARGET, *FEATURES]:
        s = df[col]
        rows.append(
            {
                "coluna": col,
                "tipo": str(s.dtype),
                "nulos_%": round(s.isna().mean() * 100, 2),
                "min": round(s.min(), 3),
                "p01": round(s.quantile(0.01), 3),
                "mediana": round(s.median(), 3),
                "p99": round(s.quantile(0.99), 3),
                "max": round(s.max(), 3),
            }
        )
    return pd.DataFrame(rows)


def anomaly_checks(df: pd.DataFrame) -> pd.DataFrame:
    n = len(df)
    past_due_codes = df[PAST_DUE_COLUMNS].isin([96, 98]).any(axis=1)
    checks = {
        "Idade < 18": (df["age"] < 18).sum(),
        "Idade = 0": (df["age"] == 0).sum(),
        "Idade > 100": (df["age"] > 100).sum(),
        "Renda mensal nula": df["monthly_income"].isna().sum(),
        "Renda mensal = 0": (df["monthly_income"] == 0).sum(),
        "Dependentes nulos": df["dependents"].isna().sum(),
        "Atrasos com código 96/98 (sentinela)": past_due_codes.sum(),
        "Uso de crédito rotativo > 1 (acima do limite)": (df["revolving_utilization"] > 1).sum(),
        "Uso de crédito rotativo > 10 (implausível)": (df["revolving_utilization"] > 10).sum(),
        "Debt ratio > 1": (df["debt_ratio"] > 1).sum(),
        "Debt ratio > 1 com renda nula": ((df["debt_ratio"] > 1) & df["monthly_income"].isna()).sum(),
        "Linhas duplicadas (ignorando record_id)": df.drop(columns=ID_COLUMN).duplicated().sum(),
    }
    return pd.DataFrame(
        [
            {"verificação": k, "ocorrências": int(v), "% do total": round(v / n * 100, 2)}
            for k, v in checks.items()
        ]
    )


def build_report(df: pd.DataFrame) -> str:
    target_rate = df[TARGET].mean() * 100
    return "\n".join(
        [
            "# Exploração do Dataset — Give Me Some Credit",
            "",
            "> Gerado automaticamente por `src/data/explore.py`.",
            "",
            "## Visão geral",
            "",
            f"- Registros: **{len(df):,}**".replace(",", "."),
            f"- Features: **{len(FEATURES)}**",
            f"- Variável alvo: `{TARGET}` (inadimplência grave em 2 anos)",
            f"- Taxa de inadimplência: **{target_rate:.2f}%** (classe desbalanceada)",
            "",
            "## Perfil das colunas",
            "",
            _md_table(column_profile(df)),
            "",
            "## Anomalias encontradas",
            "",
            _md_table(anomaly_checks(df)),
            "",
        ]
    )


def main() -> None:
    df = load_raw()
    report = build_report(df)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(report, encoding="utf-8")
    print(report)
    print(f"\nRelatório salvo em {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
