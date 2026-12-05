"""Simulação de Data Drift: gera o Dataset de Produção "envelhecido".

Cenário: 12 meses após o treino, o mercado passa por inflação e aperto de crédito.
- monthly_income: +30% em média (inflação salarial nominal).
- revolving_utilization: +60% em média (clientes recorrendo mais ao rotativo).
- debt_ratio: drift DERIVADO — a dívida não mudou, mas a renda subiu, então a razão cai.

O lote envelhecido passa pelo contrato de dados (política "gate"): só o que for
aprovado vira o Dataset de Produção usado na análise de drift.

Uso:
    uv run python -m src.drift.simulate
"""

import logging

import numpy as np
import pandas as pd

from src.config import PRODUCTION_CLEAN_FILE, PRODUCTION_DRIFTED_FILE, RANDOM_SEED
from src.contracts.schema import REVOLVING_MAX
from src.contracts.validate import log_result, persist_result, validate_batch

logger = logging.getLogger(__name__)

INCOME_FACTOR_MEAN, INCOME_FACTOR_STD = 1.30, 0.05
REVOLVING_FACTOR_MEAN, REVOLVING_FACTOR_STD = 1.60, 0.10
DRIFTED_COLUMNS = ["monthly_income", "revolving_utilization", "debt_ratio"]


def apply_drift(df: pd.DataFrame, seed: int = RANDOM_SEED) -> pd.DataFrame:
    """Aplica um fator multiplicativo aleatório (por cliente) às variáveis escolhidas."""
    rng = np.random.default_rng(seed)
    income_factor = rng.normal(INCOME_FACTOR_MEAN, INCOME_FACTOR_STD, len(df))
    revolving_factor = rng.normal(REVOLVING_FACTOR_MEAN, REVOLVING_FACTOR_STD, len(df))
    drifted = df.copy()
    drifted["monthly_income"] = (df["monthly_income"] * income_factor).round(0)
    drifted["debt_ratio"] = df["debt_ratio"] / income_factor
    drifted["revolving_utilization"] = (df["revolving_utilization"] * revolving_factor).clip(
        0, REVOLVING_MAX
    )
    return drifted


def compare_medians(before: pd.DataFrame, after: pd.DataFrame) -> pd.DataFrame:
    """Mediana antes/depois — robusta aos valores extremos do dataset."""
    comparison = pd.DataFrame(
        {"antes": before[DRIFTED_COLUMNS].median(), "depois": after[DRIFTED_COLUMNS].median()}
    )
    comparison["variação_%"] = (comparison["depois"] / comparison["antes"] - 1) * 100
    return comparison.round(3)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    production = pd.read_csv(PRODUCTION_CLEAN_FILE)
    drifted = apply_drift(production)

    result = validate_batch(drifted, batch_id="production_drifted", policy="gate")
    log_result(result)
    persist_result(result)

    result.valid.to_csv(PRODUCTION_DRIFTED_FILE, index=False)
    print(compare_medians(production, result.valid))
    logger.info("Dataset de Produção salvo em %s", PRODUCTION_DRIFTED_FILE)


if __name__ == "__main__":
    main()