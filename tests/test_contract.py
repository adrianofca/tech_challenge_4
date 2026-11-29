"""Testes do contrato de dados: cada regra deve interceptar o erro correspondente."""

import numpy as np
import pandas as pd
import pytest

from src.config import TARGET
from src.contracts.validate import validate_batch

N_ROWS = 200


@pytest.fixture
def clean_batch() -> pd.DataFrame:
    rng = np.random.default_rng(0)
    return pd.DataFrame(
        {
            "record_id": np.arange(N_ROWS),
            TARGET: rng.integers(0, 2, N_ROWS),
            "revolving_utilization": rng.uniform(0, 1, N_ROWS),
            "age": rng.integers(18, 90, N_ROWS),
            "past_due_30_59": rng.integers(0, 3, N_ROWS),
            "debt_ratio": rng.uniform(0, 1, N_ROWS),
            "monthly_income": rng.uniform(1_000, 20_000, N_ROWS),
            "open_credit_lines": rng.integers(0, 20, N_ROWS),
            "past_due_90": rng.integers(0, 3, N_ROWS),
            "real_estate_loans": rng.integers(0, 4, N_ROWS),
            "past_due_60_89": rng.integers(0, 3, N_ROWS),
            "dependents": rng.integers(0, 5, N_ROWS).astype(float),
        }
    )


def test_clean_batch_is_approved(clean_batch: pd.DataFrame) -> None:
    result = validate_batch(clean_batch, "test_clean")
    assert result.status == "APPROVED"
    assert len(result.valid) == N_ROWS


@pytest.mark.parametrize(
    ("rule", "column", "value"),
    [
        ("R2", "age", 15),
        ("R2", "age", 120),
        ("R3", "monthly_income", np.nan),
        ("R3", "monthly_income", -100.0),
        ("R4", "past_due_90", 98),
        ("R4", "past_due_30_59", 96),
        ("R5", "revolving_utilization", 50_708.0),
        ("R6", "dependents", np.nan),
        ("R7", TARGET, 2),
        ("R9", "debt_ratio", 5_000.0),
        ("R9", "debt_ratio", -1.0),
    ],
)
def test_row_rule_quarantines_record(
    clean_batch: pd.DataFrame, rule: str, column: str, value: float
) -> None:
    clean_batch.loc[0, column] = value
    result = validate_batch(clean_batch, f"test_{rule}")
    assert result.status == "APPROVED_WITH_QUARANTINE"
    assert 0 in result.quarantine.index
    assert rule in result.quarantine.loc[0, "violated_rules"]
    assert len(result.valid) == N_ROWS - 1


def test_duplicate_record_is_quarantined(clean_batch: pd.DataFrame) -> None:
    batch = pd.concat([clean_batch, clean_batch.iloc[[0]].assign(record_id=999)])
    result = validate_batch(batch, "test_R8")
    assert result.status == "APPROVED_WITH_QUARANTINE"
    assert result.quarantine["violated_rules"].str.contains("R8").all()
    assert len(result.quarantine) == 1


def test_missing_column_blocks_batch(clean_batch: pd.DataFrame) -> None:
    result = validate_batch(clean_batch.drop(columns="monthly_income"), "test_R1")
    assert result.status == "BLOCKED"
    assert "R1" in result.reason
    assert result.valid.empty


def test_wrong_dtype_blocks_batch(clean_batch: pd.DataFrame) -> None:
    clean_batch["age"] = clean_batch["age"].astype(str)
    result = validate_batch(clean_batch, "test_R1_dtype")
    assert result.status == "BLOCKED"
    assert "R1" in result.reason


def test_small_batch_is_blocked(clean_batch: pd.DataFrame) -> None:
    result = validate_batch(clean_batch.head(10), "test_B1")
    assert result.status == "BLOCKED"
    assert result.reason.startswith("B1")


def test_high_failure_rate_blocks_batch(clean_batch: pd.DataFrame) -> None:
    clean_batch.loc[: int(N_ROWS * 0.10), "age"] = 10  # ~10% inválidos
    result = validate_batch(clean_batch, "test_B2")
    assert result.status == "BLOCKED"
    assert result.reason.startswith("B2")
    assert result.valid.empty


def test_curation_policy_never_blocks_by_rate(clean_batch: pd.DataFrame) -> None:
    clean_batch.loc[: int(N_ROWS * 0.50), "age"] = 10
    result = validate_batch(clean_batch, "test_curation", policy="curation")
    assert result.status == "APPROVED_WITH_QUARANTINE"


def test_warning_does_not_quarantine(clean_batch: pd.DataFrame) -> None:
    clean_batch.loc[0, "monthly_income"] = 150_000.0
    result = validate_batch(clean_batch, "test_W1")
    assert result.status == "APPROVED"
    assert result.summary()["warnings_by_rule"] == {"W1": 1}


def test_scoring_batch_without_target_is_valid(clean_batch: pd.DataFrame) -> None:
    result = validate_batch(clean_batch.drop(columns=TARGET), "test_no_target")
    assert result.status == "APPROVED"
