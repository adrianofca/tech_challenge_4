"""Utilitários para gerar relatórios em Markdown (sem dependências extras)."""

from collections.abc import Mapping, Sequence

import pandas as pd


def md_table(rows: Sequence[Mapping[str, object]]) -> str:
    """Converte uma lista de registros (dicionários) em tabela Markdown."""
    columns = list(rows[0])
    header = "| " + " | ".join(columns) + " |"
    separator = "| " + " | ".join("---" for _ in columns) + " |"
    body = ["| " + " | ".join(str(row[col]) for col in columns) + " |" for row in rows]
    return "\n".join([header, separator, *body])


def df_to_md(df: pd.DataFrame) -> str:
    """Converte um DataFrame em tabela Markdown."""
    return md_table(df.to_dict(orient="records"))
