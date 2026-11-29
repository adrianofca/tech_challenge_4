"""Treino do modelo baseline de risco de crédito (XGBoost).

- Treina somente com o Dataset de Referência saneado pelo contrato de dados.
- Validação holdout estratificada (80/20) dentro da referência.
- Desbalanceamento tratado com scale_pos_weight (sem reamostragem).
- Ponto de corte de decisão definido pelo critério do KS.

Artefatos:
    models/baseline_xgb.json        modelo
    models/baseline_metadata.json   linhagem, corte, métricas, importâncias
    reports/model_baseline.md       relatório legível

Uso:
    uv run python -m src.model.train
"""

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import xgboost
from sklearn.inspection import permutation_importance
from sklearn.model_selection import train_test_split
from xgboost import XGBClassifier

from src.config import (
    FEATURES,
    MODEL_FILE,
    MODEL_METADATA_FILE,
    MODELS_DIR,
    RANDOM_SEED,
    REFERENCE_CLEAN_FILE,
    REPORTS_DIR,
    TARGET,
)
from src.contracts.schema import CONTRACT_VERSION
from src.model.metrics import CreditMetrics, credit_metrics, ks_threshold
from src.reporting.markdown import md_table

logger = logging.getLogger(__name__)

REPORT_FILE = REPORTS_DIR / "model_baseline.md"
VALIDATION_SIZE = 0.20

HYPERPARAMS = {
    "n_estimators": 400,
    "max_depth": 4,
    "learning_rate": 0.05,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "min_child_weight": 5,
    "eval_metric": "auc",
    "random_state": RANDOM_SEED,
    "n_jobs": -1,
}


@dataclass(frozen=True)
class DataSplit:
    X_train: pd.DataFrame
    X_val: pd.DataFrame
    y_train: pd.Series
    y_val: pd.Series


@dataclass(frozen=True)
class Evaluation:
    threshold: float
    train: CreditMetrics
    validation: CreditMetrics


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def split_data(df: pd.DataFrame) -> DataSplit:
    X_train, X_val, y_train, y_val = train_test_split(
        df[FEATURES],
        df[TARGET],
        test_size=VALIDATION_SIZE,
        stratify=df[TARGET],
        random_state=RANDOM_SEED,
    )
    return DataSplit(X_train, X_val, y_train, y_val)


def fit_model(split: DataSplit) -> XGBClassifier:
    """Treina o XGBoost compensando o desbalanceamento com scale_pos_weight."""
    scale_pos_weight = float((split.y_train == 0).sum() / (split.y_train == 1).sum())
    model = XGBClassifier(**HYPERPARAMS, scale_pos_weight=scale_pos_weight)
    model.fit(split.X_train, split.y_train, eval_set=[(split.X_val, split.y_val)], verbose=False)
    return model


def evaluate(model: XGBClassifier, split: DataSplit) -> Evaluation:
    """Define o corte pelo KS na validação e calcula as métricas nos dois conjuntos."""
    train_scores = model.predict_proba(split.X_train)[:, 1]
    val_scores = model.predict_proba(split.X_val)[:, 1]
    threshold = ks_threshold(split.y_val, val_scores)
    return Evaluation(
        threshold=threshold,
        train=credit_metrics(split.y_train, train_scores, threshold),
        validation=credit_metrics(split.y_val, val_scores, threshold),
    )


def feature_importance(model: XGBClassifier, split: DataSplit) -> pd.DataFrame:
    """Importância por permutação (queda de AUC) e por ganho do XGBoost."""
    permutation = permutation_importance(
        model, split.X_val, split.y_val, scoring="roc_auc", n_repeats=5, random_state=RANDOM_SEED
    )
    gain = model.get_booster().get_score(importance_type="gain")
    importance = pd.DataFrame(
        {
            "feature": FEATURES,
            "permutation_auc_drop": permutation.importances_mean.round(4),
            "xgb_gain": [round(gain.get(feature, 0.0), 2) for feature in FEATURES],
        }
    )
    return importance.sort_values("permutation_auc_drop", ascending=False).reset_index(drop=True)


def _lineage(split: DataSplit) -> dict:
    """Rastreabilidade: de quais dados e de qual contrato o modelo veio."""
    return {
        "training_data": REFERENCE_CLEAN_FILE.name,
        "training_data_sha256": file_sha256(REFERENCE_CLEAN_FILE),
        "data_contract_version": CONTRACT_VERSION,
        "n_train": len(split.X_train),
        "n_validation": len(split.X_val),
    }


def build_metadata(
    model: XGBClassifier, split: DataSplit, evaluation: Evaluation, importance: pd.DataFrame
) -> dict:
    scale_pos_weight = model.get_params()["scale_pos_weight"]
    return {
        "model_name": "credit_scoring_baseline",
        "model_version": "1.0.0",
        "algorithm": f"XGBClassifier (xgboost {xgboost.__version__})",
        "trained_at": datetime.now(UTC).isoformat(),
        "features": FEATURES,
        "target": TARGET,
        "decision_threshold": round(evaluation.threshold, 6),
        "decision_rule": "score >= threshold => negar crédito (alto risco)",
        "hyperparams": {**HYPERPARAMS, "scale_pos_weight": round(scale_pos_weight, 4)},
        "lineage": _lineage(split),
        "metrics": {"train": evaluation.train, "validation": evaluation.validation},
        "feature_importance": importance.to_dict(orient="records"),
    }


def train(df: pd.DataFrame) -> tuple[XGBClassifier, dict]:
    """Pipeline de treino: split -> fit -> avaliação -> importância -> metadados."""
    split = split_data(df)
    model = fit_model(split)
    evaluation = evaluate(model, split)
    importance = feature_importance(model, split)
    return model, build_metadata(model, split, evaluation, importance)


def _header_lines(metadata: dict) -> list[str]:
    lineage = metadata["lineage"]
    return [
        f"- **Algoritmo:** {metadata['algorithm']}",
        f"- **Versão do modelo:** {metadata['model_version']}",
        (
            f"- **Dados de treino:** `{lineage['training_data']}` "
            f"(contrato v{lineage['data_contract_version']}, "
            f"sha256 `{lineage['training_data_sha256'][:12]}…`)"
        ),
        f"- **Registros:** {lineage['n_train']} treino · {lineage['n_validation']} validação",
        (
            f"- **Ponto de corte (critério KS):** {metadata['decision_threshold']:.4f} — "
            f"{metadata['decision_rule']}"
        ),
    ]


def _metrics_table(metadata: dict) -> str:
    metrics = metadata["metrics"]
    return md_table(
        [
            {"métrica": name, "treino": metrics["train"][name], "validação": value}
            for name, value in metrics["validation"].items()
        ]
    )


def build_report(metadata: dict) -> str:
    return "\n".join(
        [
            "# Modelo Baseline — Credit Scoring",
            "",
            "> Gerado por `src/model/train.py`.",
            "",
            *_header_lines(metadata),
            "",
            "## Desempenho",
            "",
            _metrics_table(metadata),
            "",
            "## Importância das features",
            "",
            "`permutation_auc_drop`: queda de AUC na validação ao embaralhar a feature.",
            "",
            md_table(metadata["feature_importance"]),
            "",
        ]
    )


def save_artifacts(model: XGBClassifier, metadata: dict) -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    model.save_model(MODEL_FILE)
    MODEL_METADATA_FILE.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    REPORT_FILE.write_text(build_report(metadata), encoding="utf-8")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    model, metadata = train(pd.read_csv(REFERENCE_CLEAN_FILE))
    save_artifacts(model, metadata)
    val_metrics = metadata["metrics"]["validation"]
    logger.info(
        "Validação: AUC=%.4f Gini=%.4f KS=%.4f Brier=%.4f aprovação=%.1f%%",
        val_metrics["auc"],
        val_metrics["gini"],
        val_metrics["ks"],
        val_metrics["brier"],
        val_metrics["approval_rate"] * 100,
    )
    logger.info("Artefatos salvos em %s e %s", MODELS_DIR, REPORT_FILE)


if __name__ == "__main__":
    main()
