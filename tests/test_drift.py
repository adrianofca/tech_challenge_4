"""Testes da Etapa 2: simulação de drift e medidas do painel (PSI e veredito)."""

import numpy as np
import pandas as pd
import pytest

from src.config import TARGET
from src.contracts.schema import REVOLVING_MAX
from src.contracts.validate import validate_batch
from src.drift.simulate import apply_drift
from src.drift.summary import psi_quantile, severity

N_ROWS = 1_000
UNCHANGED_COLUMNS = ["age", "past_due_30_59", "past_due_90", "dependents", TARGET]


@pytest.fixture
def production_batch() -> pd.DataFrame:
    """Lote válido pelo contrato, com renda de cauda longa como no dataset real."""
    rng = np.random.default_rng(0)
    return pd.DataFrame(
        {
            "record_id": np.arange(N_ROWS),
            TARGET: rng.integers(0, 2, N_ROWS),
            "revolving_utilization": rng.uniform(0, 1, N_ROWS),
            "age": rng.integers(18, 90, N_ROWS),
            "past_due_30_59": rng.integers(0, 3, N_ROWS),
            "debt_ratio": rng.uniform(0, 1, N_ROWS),
            "monthly_income": rng.lognormal(8.6, 0.6, N_ROWS).round(0),
            "open_credit_lines": rng.integers(0, 20, N_ROWS),
            "past_due_90": rng.integers(0, 3, N_ROWS),
            "real_estate_loans": rng.integers(0, 4, N_ROWS),
            "past_due_60_89": rng.integers(0, 3, N_ROWS),
            "dependents": rng.integers(0, 5, N_ROWS).astype(float),
        }
    )


# --- Simulação de drift (src/drift/simulate.py) ---


def test_drift_is_reproducible(production_batch: pd.DataFrame) -> None:
    pd.testing.assert_frame_equal(apply_drift(production_batch), apply_drift(production_batch))


def test_drift_does_not_change_input(production_batch: pd.DataFrame) -> None:
    original = production_batch.copy()
    apply_drift(production_batch)
    pd.testing.assert_frame_equal(production_batch, original)


def test_drift_shifts_income_and_revolving(production_batch: pd.DataFrame) -> None:
    drifted = apply_drift(production_batch)
    income_ratio = drifted["monthly_income"].median() / production_batch["monthly_income"].median()
    revolving_ratio = (
        drifted["revolving_utilization"].median()
        / production_batch["revolving_utilization"].median()
    )
    assert income_ratio == pytest.approx(1.30, abs=0.05)
    assert revolving_ratio == pytest.approx(1.60, abs=0.10)


def test_drift_keeps_absolute_debt(production_batch: pd.DataFrame) -> None:
    """debt_ratio é derivado: a dívida (razão x renda) não muda, só a renda."""
    drifted = apply_drift(production_batch)
    debt_before = production_batch["debt_ratio"] * production_batch["monthly_income"]
    debt_after = drifted["debt_ratio"] * drifted["monthly_income"]
    np.testing.assert_allclose(debt_after, debt_before, rtol=1e-3)


def test_drift_respects_contract_limit(production_batch: pd.DataFrame) -> None:
    production_batch["revolving_utilization"] = 9.0  # x1,6 passaria do limite R5
    drifted = apply_drift(production_batch)
    assert drifted["revolving_utilization"].max() <= REVOLVING_MAX


def test_drift_does_not_touch_other_columns(production_batch: pd.DataFrame) -> None:
    drifted = apply_drift(production_batch)
    pd.testing.assert_frame_equal(
        drifted[UNCHANGED_COLUMNS], production_batch[UNCHANGED_COLUMNS]
    )


def test_drifted_batch_still_passes_contract(production_batch: pd.DataFrame) -> None:
    """Dado com drift continua VÁLIDO: contrato e monitoramento são camadas diferentes."""
    result = validate_batch(apply_drift(production_batch), "test_drifted")
    assert result.status == "APPROVED"


# --- PSI por quantis (src/drift/summary.py) ---


def test_psi_is_near_zero_for_same_distribution() -> None:
    rng = np.random.default_rng(1)
    reference = pd.Series(rng.normal(0, 1, 10_000))
    production = pd.Series(rng.normal(0, 1, 10_000))
    assert psi_quantile(reference, production) < 0.01


def test_psi_detects_shifted_distribution() -> None:
    rng = np.random.default_rng(2)
    reference = pd.Series(rng.normal(0, 1, 10_000))
    production = pd.Series(rng.normal(1, 1, 10_000))
    assert psi_quantile(reference, production) >= 0.25


def test_psi_detects_drift_in_long_tail_variable() -> None:
    """Renda +30%: o ponto cego do PSI de faixas iguais não afeta o PSI por quantis."""
    rng = np.random.default_rng(3)
    reference = pd.Series(rng.lognormal(8.6, 0.6, 10_000))
    production = pd.Series(rng.lognormal(8.6, 0.6, 10_000) * 1.30)
    assert psi_quantile(reference, production) >= 0.10


def test_psi_counts_values_beyond_reference_range() -> None:
    reference = pd.Series(np.linspace(0, 1, 1_000))
    production = pd.Series(np.full(1_000, 5.0))  # tudo acima do máximo da Referência
    psi = psi_quantile(reference, production)
    assert np.isfinite(psi)
    assert psi >= 0.25


def test_psi_handles_discrete_column() -> None:
    """Coluna quase toda zero (ex.: atrasos) gera quantis repetidos."""
    values = pd.Series([0] * 950 + [1] * 40 + [2] * 10)
    assert psi_quantile(values, values) == pytest.approx(0.0, abs=1e-9)


# --- Veredito do painel (src/drift/summary.py) ---


@pytest.mark.parametrize(
    ("ks_p_value", "psi", "expected"),
    [
        (0.50, 0.40, "estável"),  # KS não confirma a mudança
        (0.05, 0.40, "estável"),  # limite: p = alfa não é significativo
        (1e-10, 0.05, "leve"),
        (1e-10, 0.10, "MODERADO"),  # limite inferior do moderado
        (1e-10, 0.17, "MODERADO"),
        (1e-10, 0.25, "SIGNIFICATIVO"),  # limite inferior do significativo
    ],
)
def test_severity(ks_p_value: float, psi: float, expected: str) -> None:
    assert severity(psi, ks_p_value) == expected