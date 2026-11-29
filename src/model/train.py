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
from datetime import UTC, datetime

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
from src.model.metrics import classification_report, ks_threshold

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


def file_sha256(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def train(df: pd.DataFrame) -> tuple[XGBClassifier, dict]:
    X, y = df[FEATURES], df[TARGET]
    X_train, X_val, y_train, y_val = train_test_split(
        X, y, test_size=VALIDATION_SIZE, stratify=y, random_state=RANDOM_SEED
    )
    scale_pos_weight = float((y_train == 0).sum() / (y_train == 1).sum())
    model = XGBClassifier(**HYPERPARAMS, scale_pos_weight=scale_pos_weight)
    model.fit(X_train, y_train, eval_set=[(X_val, y_val)], verbose=False)

    train_scores = model.predict_proba(X_train)[:, 1]
    val_scores = model.predict_proba(X_val)[:, 1]
    threshold = ks_threshold(y_val, val_scores)

    perm = permutation_importance(
        model, X_val, y_val, scoring="roc_auc", n_repeats=5, random_state=RANDOM_SEED
    )
    importance = (
        pd.DataFrame(
            {
                "feature": FEATURES,
                "permutation_auc_drop": perm.importances_mean.round(4),
                "xgb_gain": [
                    round(model.get_booster().get_score(importance_type="gain").get(f, 0.0), 2)
                    for f in FEATURES
                ],
            }
        )
        .sort_values("permutation_auc_drop", ascending=False)
        .reset_index(drop=True)
    )

    metadata = {
        "model_name": "credit_scoring_baseline",
        "model_version": "1.0.0",
        "algorithm": f"XGBClassifier (xgboost {xgboost.__version__})",
        "trained_at": datetime.now(UTC).isoformat(),
        "features": FEATURES,
        "target": TARGET,
        "decision_threshold": round(threshold, 6),
        "decision_rule": "score >= threshold => negar crédito (alto risco)",
        "hyperparams": {**HYPERPARAMS, "scale_pos_weight": round(scale_pos_weight, 4)},
        "lineage": {
            "training_data": REFERENCE_CLEAN_FILE.name,
            "training_data_sha256": file_sha256(REFERENCE_CLEAN_FILE),
            "data_contract_version": CONTRACT_VERSION,
            "n_train": len(X_train),
            "n_validation": len(X_val),
        },
        "metrics": {
            "train": classification_report(y_train, train_scores, threshold),
            "validation": classification_report(y_val, val_scores, threshold),
        },
        "feature_importance": importance.to_dict(orient="records"),
    }
    return model, metadata


def _md_table(rows: list[dict]) -> str:
    cols = list(rows[0])
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    lines += ["| " + " | ".join(str(r[c]) for c in cols) + " |" for r in rows]
    return "\n".join(lines)


def build_report(metadata: dict) -> str:
    m = metadata["metrics"]
    metric_rows = [
        {"métrica": k, "treino": m["train"][k], "validação": m["validation"][k]}
        for k in m["validation"]
    ]
    lin = metadata["lineage"]
    data_line = (
        f"- **Dados de treino:** `{lin['training_data']}` "
        f"(contrato v{lin['data_contract_version']}, "
        f"sha256 `{lin['training_data_sha256'][:12]}…`)"
    )
    threshold_line = (
        f"- **Ponto de corte (critério KS):** {metadata['decision_threshold']:.4f} — "
        f"{metadata['decision_rule']}"
    )
    return "\n".join(
        [
            "# Modelo Baseline — Credit Scoring",
            "",
            "> Gerado por `src/model/train.py`.",
            "",
            f"- **Algoritmo:** {metadata['algorithm']}",
            f"- **Versão do modelo:** {metadata['model_version']}",
            data_line,
            f"- **Registros:** {lin['n_train']} treino · {lin['n_validation']} validação",
            threshold_line,
            "",
            "## Desempenho",
            "",
            _md_table(metric_rows),
            "",
            "## Importância das features",
            "",
            "`permutation_auc_drop`: queda de AUC na validação ao embaralhar a feature.",
            "",
            _md_table(metadata["feature_importance"]),
            "",
        ]
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    df = pd.read_csv(REFERENCE_CLEAN_FILE)
    model, metadata = train(df)

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    model.save_model(MODEL_FILE)
    MODEL_METADATA_FILE.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    REPORT_FILE.write_text(build_report(metadata), encoding="utf-8")

    v = metadata["metrics"]["validation"]
    logger.info(
        "Validação: AUC=%.4f Gini=%.4f KS=%.4f Brier=%.4f aprovação=%.1f%%",
        v["auc"], v["gini"], v["ks"], v["brier"], v["approval_rate"] * 100,
    )
    logger.info("Artefatos salvos em %s e %s", MODELS_DIR, REPORT_FILE)


if __name__ == "__main__":
    main()
