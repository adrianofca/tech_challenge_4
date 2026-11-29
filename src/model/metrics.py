"""Métricas de desempenho usuais em risco de crédito."""

import numpy as np
from scipy.stats import ks_2samp
from sklearn.metrics import (
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)


def ks_statistic(y_true: np.ndarray, scores: np.ndarray) -> float:
    """KS: máxima separação entre as distribuições de score de bons e maus pagadores."""
    y_true = np.asarray(y_true)
    return float(ks_2samp(scores[y_true == 1], scores[y_true == 0]).statistic)


def ks_threshold(y_true: np.ndarray, scores: np.ndarray) -> float:
    """Ponto de corte que maximiza a separação (TPR - FPR) — critério do KS."""
    fpr, tpr, thresholds = roc_curve(y_true, scores)
    return float(thresholds[np.argmax(tpr - fpr)])


def classification_report(y_true: np.ndarray, scores: np.ndarray, threshold: float) -> dict:
    """Métricas de ranking (AUC/Gini/KS), calibração (Brier) e de decisão no corte."""
    y_pred = (scores >= threshold).astype(int)
    auc = roc_auc_score(y_true, scores)
    return {
        "auc": round(float(auc), 4),
        "gini": round(float(2 * auc - 1), 4),
        "ks": round(ks_statistic(y_true, scores), 4),
        "brier": round(float(brier_score_loss(y_true, scores)), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "approval_rate": round(float(1 - y_pred.mean()), 4),
        "default_rate": round(float(np.mean(y_true)), 4),
    }
