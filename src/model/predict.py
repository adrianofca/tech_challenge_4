"""Carregamento do modelo baseline e geração de predições."""

import json

import pandas as pd
from xgboost import XGBClassifier

from src.config import MODEL_FILE, MODEL_METADATA_FILE


def load_model() -> tuple[XGBClassifier, dict]:
    if not MODEL_FILE.exists():
        raise FileNotFoundError(
            f"Modelo não encontrado em {MODEL_FILE}. Rode: uv run python -m src.model.train"
        )
    model = XGBClassifier()
    model.load_model(MODEL_FILE)
    metadata = json.loads(MODEL_METADATA_FILE.read_text(encoding="utf-8"))
    return model, metadata


def predict(df: pd.DataFrame, model: XGBClassifier, metadata: dict) -> pd.DataFrame:
    """Devolve o lote com score (probabilidade de inadimplência) e decisão de crédito."""
    scores = model.predict_proba(df[metadata["features"]])[:, 1]
    threshold = metadata["decision_threshold"]
    return df.assign(
        score=scores,
        prediction=(scores >= threshold).astype(int),
        decision=["NEGADO" if s >= threshold else "APROVADO" for s in scores],
    )
