"""Leitura do dataset bruto Give Me Some Credit."""

from pathlib import Path

import pandas as pd

from src.config import COLUMN_RENAME, RAW_TRAINING_FILE


def load_raw(path: Path = RAW_TRAINING_FILE) -> pd.DataFrame:
    """Lê o CSV bruto e padroniza os nomes das colunas para snake_case."""
    if not path.exists():
        raise FileNotFoundError(
            f"Arquivo não encontrado: {path}. Baixe o dataset em "
            "https://www.kaggle.com/c/GiveMeSomeCredit/data e copie para data/raw/."
        )
    df = pd.read_csv(path)
    missing = set(COLUMN_RENAME) - set(df.columns)
    if missing:
        raise ValueError(f"Colunas esperadas ausentes no arquivo bruto: {sorted(missing)}")
    return df.rename(columns=COLUMN_RENAME)[list(COLUMN_RENAME.values())]
