"""Separação do dataset bruto em Referência e Produção.

- Referência (70%): base do treino do modelo; será limpa pelo contrato de dados.
- Produção (30%): simula dados futuros; recebe o drift na Etapa 2 e é mantida
  crua para demonstrar o contrato interceptando registros inválidos.

O split é estratificado pela variável alvo e reproduzível (semente fixa).

Uso:
    uv run python -m src.data.split
"""

import pandas as pd
from sklearn.model_selection import train_test_split

from src.config import (
    DATA_PROCESSED_DIR,
    PRODUCTION_FILE,
    PRODUCTION_SIZE,
    RANDOM_SEED,
    REFERENCE_FILE,
    TARGET,
)
from src.data.load import load_raw


def split_reference_production(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    reference, production = train_test_split(
        df,
        test_size=PRODUCTION_SIZE,
        stratify=df[TARGET],
        random_state=RANDOM_SEED,
    )
    return reference.reset_index(drop=True), production.reset_index(drop=True)


def main() -> None:
    df = load_raw()
    reference, production = split_reference_production(df)

    DATA_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    reference.to_csv(REFERENCE_FILE, index=False)
    production.to_csv(PRODUCTION_FILE, index=False)

    for name, part in (("Referência", reference), ("Produção", production)):
        print(
            f"{name:<11} {len(part):>7,} registros | "
            f"inadimplência {part[TARGET].mean() * 100:.2f}%"
        )
    print(f"\nArquivos salvos em {DATA_PROCESSED_DIR}")


if __name__ == "__main__":
    main()
