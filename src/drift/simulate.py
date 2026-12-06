"""Simulação de Data Drift e Concept Drift ao longo de 6 meses de produção.

Cenário de estresse "inflação com aperto de crédito" (efeito pleno no mês 6, linear):
- monthly_income: reajuste nominal de +30% — abaixo da inflação, a renda REAL cai.
- debt_ratio: pagamentos de dívida e custo de vida sobem +65% (inflação + juros) sobre
  a renda reajustada => a razão sobe ~27%. (Data Dictionary: DebtRatio inclui custo de vida.)
- revolving_utilization: +60% — famílias apertadas recorrem ao rotativo.

Concept drift: com juros altos, o comprometimento de renda passa a determinar a
inadimplência. Bons pagadores muito endividados passam a inadimplir (0 -> 1); o modelo,
treinado no mundo antigo, dá pouco peso ao debt_ratio e subestima esse risco.

O mês 1 não tem drift: é o controle de alarme falso do monitoramento.
Cada lote passa pelo contrato de dados (política "gate").

Saídas:
- production_drifted.csv: lotes com drift (coluna month), só registros aprovados.
- production_control.csv: os mesmos clientes sem drift (contrafactual).

Uso:
    uv run python -m src.drift.simulate
"""

import logging

import numpy as np
import pandas as pd

from src.config import (
    ID_COLUMN,
    PRODUCTION_CLEAN_FILE,
    PRODUCTION_CONTROL_FILE,
    PRODUCTION_DRIFTED_FILE,
    RANDOM_SEED,
    TARGET,
)
from src.contracts.schema import REVOLVING_MAX
from src.contracts.validate import ValidationResult, log_result, persist_result, validate_batch

logger = logging.getLogger(__name__)

N_MONTHS = 6
MONTH_COLUMN = "month"
# (média, desvio) do fator de crescimento por cliente no mês 6
INCOME_GROWTH = (0.30, 0.05)
COST_GROWTH = (0.65, 0.05)
REVOLVING_GROWTH = (0.60, 0.10)
DEFAULT_SHOCK = 0.15  # prob. máxima de um bom pagador muito endividado inadimplir (mês 6)
DRIFTED_COLUMNS = ["monthly_income", "debt_ratio", "revolving_utilization"]


def month_intensity(month: int) -> float:
    """Intensidade do drift: 0 no mês 1, 1 no último mês."""
    return (month - 1) / (N_MONTHS - 1)


def _growth_factor(
    rng: np.random.Generator, spec: tuple[float, float], intensity: float, size: int
) -> np.ndarray:
    mean, std = spec
    return 1 + intensity * rng.normal(mean, std, size)


def apply_data_drift(df: pd.DataFrame, intensity: float, rng: np.random.Generator) -> pd.DataFrame:
    """Altera renda, endividamento e rotativo de forma economicamente coerente."""
    income = _growth_factor(rng, INCOME_GROWTH, intensity, len(df))
    cost = _growth_factor(rng, COST_GROWTH, intensity, len(df))
    revolving = _growth_factor(rng, REVOLVING_GROWTH, intensity, len(df))
    drifted = df.copy()
    drifted["monthly_income"] = (df["monthly_income"] * income).round(0)
    drifted["debt_ratio"] = df["debt_ratio"] * cost / income
    drifted["revolving_utilization"] = (df["revolving_utilization"] * revolving).clip(
        0, REVOLVING_MAX
    )
    return drifted


def stress_level(debt_ratio: pd.Series) -> pd.Series:
    """0 para a metade menos endividada do lote; cresce linearmente até 1 no topo."""
    return ((debt_ratio.rank(pct=True) - 0.5) / 0.5).clip(lower=0)


def apply_concept_drift(
    df: pd.DataFrame, intensity: float, rng: np.random.Generator
) -> pd.DataFrame:
    """Bons pagadores endividados passam a inadimplir: muda P(inadimplência | features)."""
    flip_probability = intensity * DEFAULT_SHOCK * stress_level(df["debt_ratio"])
    new_defaults = (df[TARGET] == 0) & (rng.uniform(size=len(df)) < flip_probability)
    return df.assign(**{TARGET: df[TARGET].mask(new_defaults, 1)})


def split_into_months(df: pd.DataFrame, seed: int = RANDOM_SEED) -> list[pd.DataFrame]:
    """Embaralha e divide a produção em lotes mensais de tamanho equilibrado."""
    shuffled = df.sample(frac=1, random_state=seed).reset_index(drop=True)
    positions = np.array_split(np.arange(len(shuffled)), N_MONTHS)
    return [
        shuffled.iloc[pos].assign(**{MONTH_COLUMN: month})
        for month, pos in enumerate(positions, start=1)
    ]


def simulate_month(batch: pd.DataFrame, month: int, rng: np.random.Generator) -> pd.DataFrame:
    intensity = month_intensity(month)
    return apply_concept_drift(apply_data_drift(batch, intensity, rng), intensity, rng)


def run_simulation(
    production: pd.DataFrame, seed: int = RANDOM_SEED
) -> tuple[pd.DataFrame, pd.DataFrame, list[ValidationResult]]:
    """Simula os meses, valida cada lote no contrato e devolve (drift, controle, resultados)."""
    rng = np.random.default_rng(seed)
    drifted, control, results = [], [], []
    for batch in split_into_months(production, seed):
        month = int(batch[MONTH_COLUMN].iloc[0])
        result = validate_batch(simulate_month(batch, month, rng), batch_id=f"production_M{month}")
        results.append(result)
        drifted.append(result.valid)
        control.append(batch[batch[ID_COLUMN].isin(result.valid[ID_COLUMN])])
    return pd.concat(drifted), pd.concat(control), results


def monthly_medians(drifted: pd.DataFrame) -> pd.DataFrame:
    """Mediana das variáveis alteradas e taxa de inadimplência por mês."""
    grouped = drifted.groupby(MONTH_COLUMN)
    summary = grouped[DRIFTED_COLUMNS].median()
    summary["inadimplência_%"] = grouped[TARGET].mean() * 100
    return summary.round(3)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    drifted, control, results = run_simulation(pd.read_csv(PRODUCTION_CLEAN_FILE))
    for result in results:
        log_result(result)
        persist_result(result)
    drifted.to_csv(PRODUCTION_DRIFTED_FILE, index=False)
    control.to_csv(PRODUCTION_CONTROL_FILE, index=False)
    print(monthly_medians(drifted))
    logger.info("Produção com drift salva em %s", PRODUCTION_DRIFTED_FILE)


if __name__ == "__main__":
    main()
