"""Testes da Etapa 2: simulação temporal (data + concept drift), PSI, Evidently e painel."""

import numpy as np
import pandas as pd
import pytest

from src.config import TARGET
from src.contracts.schema import REVOLVING_MAX
from src.contracts.validate import validate_batch
from src.drift.report import drift_values, run_drift_report, to_dataset
from src.drift.simulate import (
    MONTH_COLUMN,
    N_MONTHS,
    apply_concept_drift,
    apply_data_drift,
    month_intensity,
    run_simulation,
    split_into_months,
    stress_level,
)
from src.drift.stats import PSI_QUANTILE_METHOD, psi_quantile, severity
from src.model.metrics import approved_default_rate

N_ROWS = 1_200
UNCHANGED_COLUMNS = ["age", "past_due_30_59", "past_due_90", "dependents", TARGET]


@pytest.fixture
def production_batch() -> pd.DataFrame:
    """Lote válido pelo contrato, com renda de cauda longa como no dataset real."""
    rng = np.random.default_rng(0)
    return pd.DataFrame(
        {
            "record_id": np.arange(N_ROWS),
            TARGET: (rng.uniform(size=N_ROWS) < 0.07).astype(int),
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


def _rng() -> np.random.Generator:
    return np.random.default_rng(42)


# --- Linha do tempo ---


def test_intensity_grows_from_zero_to_one() -> None:
    intensities = [month_intensity(m) for m in range(1, N_MONTHS + 1)]
    assert intensities[0] == 0.0
    assert intensities[-1] == 1.0
    assert intensities == sorted(intensities)


def test_split_into_months_covers_all_records(production_batch: pd.DataFrame) -> None:
    months = split_into_months(production_batch)
    assert len(months) == N_MONTHS
    assert sorted(pd.concat(months)["record_id"]) == list(production_batch["record_id"])
    assert max(len(m) for m in months) - min(len(m) for m in months) <= 1
    assert [int(m[MONTH_COLUMN].iloc[0]) for m in months] == list(range(1, N_MONTHS + 1))


# --- Data drift ---


def test_zero_intensity_changes_nothing(production_batch: pd.DataFrame) -> None:
    drifted = apply_data_drift(production_batch, 0.0, _rng())
    pd.testing.assert_frame_equal(drifted, production_batch, check_dtype=False)


def test_data_drift_is_reproducible(production_batch: pd.DataFrame) -> None:
    pd.testing.assert_frame_equal(
        apply_data_drift(production_batch, 1.0, _rng()),
        apply_data_drift(production_batch, 1.0, _rng()),
    )


def test_data_drift_does_not_change_input(production_batch: pd.DataFrame) -> None:
    original = production_batch.copy()
    apply_data_drift(production_batch, 1.0, _rng())
    pd.testing.assert_frame_equal(production_batch, original)


def test_full_intensity_shifts_income_debt_and_revolving(production_batch: pd.DataFrame) -> None:
    drifted = apply_data_drift(production_batch, 1.0, _rng())

    def ratio(col: str) -> float:
        return drifted[col].median() / production_batch[col].median()

    assert ratio("monthly_income") == pytest.approx(1.30, abs=0.05)
    assert ratio("revolving_utilization") == pytest.approx(1.60, abs=0.10)
    assert ratio("debt_ratio") == pytest.approx(1.65 / 1.30, abs=0.06)  # renda real cai


def test_data_drift_respects_contract_limit(production_batch: pd.DataFrame) -> None:
    production_batch["revolving_utilization"] = 9.0  # x1,6 passaria do limite R5
    drifted = apply_data_drift(production_batch, 1.0, _rng())
    assert drifted["revolving_utilization"].max() <= REVOLVING_MAX


def test_data_drift_does_not_touch_other_columns(production_batch: pd.DataFrame) -> None:
    drifted = apply_data_drift(production_batch, 1.0, _rng())
    pd.testing.assert_frame_equal(drifted[UNCHANGED_COLUMNS], production_batch[UNCHANGED_COLUMNS])


def test_drifted_batch_still_passes_contract(production_batch: pd.DataFrame) -> None:
    """Dado com drift continua VÁLIDO: contrato e monitoramento são camadas diferentes."""
    result = validate_batch(apply_data_drift(production_batch, 1.0, _rng()), "test_drifted")
    assert result.status == "APPROVED"


# --- Concept drift ---


def test_concept_drift_only_creates_new_defaults(production_batch: pd.DataFrame) -> None:
    drifted = apply_concept_drift(production_batch, 1.0, _rng())
    assert (drifted.loc[production_batch[TARGET] == 1, TARGET] == 1).all()
    assert drifted[TARGET].sum() > production_batch[TARGET].sum()


def test_concept_drift_is_zero_without_intensity(production_batch: pd.DataFrame) -> None:
    drifted = apply_concept_drift(production_batch, 0.0, _rng())
    pd.testing.assert_series_equal(drifted[TARGET], production_batch[TARGET])


def test_concept_drift_hits_only_indebted_clients(production_batch: pd.DataFrame) -> None:
    drifted = apply_concept_drift(production_batch, 1.0, _rng())
    new_defaults = drifted[TARGET] != production_batch[TARGET]
    assert (stress_level(production_batch["debt_ratio"])[new_defaults] > 0).all()


def test_stress_level_is_zero_for_less_indebted_half() -> None:
    stress = stress_level(pd.Series(np.arange(100, dtype=float)))
    assert (stress.iloc[:50] == 0).all()
    assert stress.iloc[-1] == pytest.approx(1.0)


def test_first_month_matches_control(production_batch: pd.DataFrame) -> None:
    drifted, control, _ = run_simulation(production_batch)
    month_1 = drifted[drifted[MONTH_COLUMN] == 1].reset_index(drop=True)
    control_1 = control[control[MONTH_COLUMN] == 1].reset_index(drop=True)
    pd.testing.assert_frame_equal(month_1, control_1, check_dtype=False)


# --- Métrica de negócio ---


def test_approved_default_rate_counts_only_approved() -> None:
    y_true, y_pred = np.array([1, 0, 1, 1]), np.array([0, 0, 1, 1])
    assert approved_default_rate(y_true, y_pred) == pytest.approx(0.5)


def test_approved_default_rate_without_approvals_is_zero() -> None:
    assert approved_default_rate(np.array([1, 0]), np.array([1, 1])) == 0.0


# --- PSI por quantis ---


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


def test_evidently_uses_registered_quantile_psi(production_batch: pd.DataFrame) -> None:
    """O HTML do Evidently e o painel mostram o mesmo PSI (correção do ponto cego)."""
    scored = production_batch.assign(score=0.3, prediction=0)
    drifted = apply_data_drift(production_batch, 1.0, _rng()).assign(score=0.3, prediction=0)
    snapshot = run_drift_report(to_dataset(scored), to_dataset(drifted), PSI_QUANTILE_METHOD)
    values = drift_values(snapshot)
    expected = psi_quantile(scored["monthly_income"], drifted["monthly_income"])
    assert values["monthly_income"] == pytest.approx(expected)


# --- Veredito do painel ---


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
