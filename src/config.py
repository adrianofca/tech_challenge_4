"""Configurações centrais do projeto: caminhos, semente e nomes de colunas."""

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]

DATA_RAW_DIR = ROOT_DIR / "data" / "raw"
DATA_PROCESSED_DIR = ROOT_DIR / "data" / "processed"
REPORTS_DIR = ROOT_DIR / "reports"
OBSERVABILITY_DIR = REPORTS_DIR / "observability"
RUN_LOG_NAME = "pipeline_runs.jsonl"

RAW_TRAINING_FILE = DATA_RAW_DIR / "cs-training.csv"
REFERENCE_FILE = DATA_PROCESSED_DIR / "reference.csv"
PRODUCTION_FILE = DATA_PROCESSED_DIR / "production.csv"
REFERENCE_CLEAN_FILE = DATA_PROCESSED_DIR / "reference_clean.csv"
PRODUCTION_CLEAN_FILE = DATA_PROCESSED_DIR / "production_clean.csv"
PRODUCTION_DRIFTED_FILE = DATA_PROCESSED_DIR / "production_drifted.csv"
PRODUCTION_CONTROL_FILE = DATA_PROCESSED_DIR / "production_control.csv"
REFERENCE_SCORED_FILE = DATA_PROCESSED_DIR / "reference_scored.csv"
PRODUCTION_SCORED_FILE = DATA_PROCESSED_DIR / "production_scored.csv"
CONTROL_SCORED_FILE = DATA_PROCESSED_DIR / "control_scored.csv"

MODELS_DIR = ROOT_DIR / "models"
MODEL_FILE = MODELS_DIR / "baseline_xgb.json"
MODEL_METADATA_FILE = MODELS_DIR / "baseline_metadata.json"

RANDOM_SEED = 42
PRODUCTION_SIZE = 0.30

# Mapeamento dos nomes originais (Kaggle) para snake_case.
COLUMN_RENAME = {
    "Unnamed: 0": "record_id",
    "SeriousDlqin2yrs": "serious_dlqin2yrs",
    "RevolvingUtilizationOfUnsecuredLines": "revolving_utilization",
    "age": "age",
    "NumberOfTime30-59DaysPastDueNotWorse": "past_due_30_59",
    "DebtRatio": "debt_ratio",
    "MonthlyIncome": "monthly_income",
    "NumberOfOpenCreditLinesAndLoans": "open_credit_lines",
    "NumberOfTimes90DaysLate": "past_due_90",
    "NumberRealEstateLoansOrLines": "real_estate_loans",
    "NumberOfTime60-89DaysPastDueNotWorse": "past_due_60_89",
    "NumberOfDependents": "dependents",
}

ID_COLUMN = "record_id"
TARGET = "serious_dlqin2yrs"
FEATURES = [c for c in COLUMN_RENAME.values() if c not in (ID_COLUMN, TARGET)]
PAST_DUE_COLUMNS = ["past_due_30_59", "past_due_60_89", "past_due_90"]
