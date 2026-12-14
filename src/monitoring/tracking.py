"""Rastreamento no MLflow (Etapa 3): ativo por padrão; --no-mlflow desliga.

Cada avaliação vira um run do experimento de observabilidade, com:
- parâmetros: versão do modelo e do contrato, dados de treino, execução do pipeline;
- métricas de saúde (pipeline, ingestão, detecção, modelo);
- duração e pico de memória de cada etapa da última execução;
- PSI por variável e desempenho por mês, com o mês como passo (step);
- o painel HTML, os alertas e o log centralizado como artefatos.

Interface: `uv run mlflow ui --backend-store-uri sqlite:///mlflow.db`.
"""

import logging
from pathlib import Path
from types import ModuleType
from typing import Any

from src.monitoring.alerts import latest_run
from src.monitoring.collect import Snapshot

logger = logging.getLogger(__name__)

EXPERIMENT_NAME = "credit-scoring-observabilidade"
RUN_NAME = "monitoramento_pipeline"
DRIFT_SCENARIO = "inflação com aperto de crédito (6 meses)"


def flatten_numbers(prefix: str, data: dict[str, Any]) -> dict[str, float]:
    """Achata um dicionário aninhado em métricas numéricas (ex.: ingestion.accepted_batches)."""
    flat: dict[str, float] = {}
    for key, value in data.items():
        name = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(flatten_numbers(name, value))
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            flat[name] = float(value)
    return flat


def _params(snapshot: Snapshot) -> dict[str, str]:
    lineage, steps = snapshot.model["lineage"], latest_run(snapshot.runs)
    return {
        "model_version": str(snapshot.model["model_version"]),
        "data_contract_version": str(lineage["data_contract_version"]),
        "training_data": str(lineage["training_data"]),
        "drift_scenario": DRIFT_SCENARIO,
        "pipeline_run_id": steps[0]["run_id"] if steps else "nenhuma",
    }


def step_metrics(snapshot: Snapshot) -> dict[str, float]:
    """Duração e pico de memória de cada etapa da última execução do pipeline."""
    metrics = {}
    for step in latest_run(snapshot.runs):
        metrics[f"step_duration_s.{step['step']}"] = step["duration_s"]
        metrics[f"step_peak_memory_mb.{step['step']}"] = step["peak_memory_mb"]
    return metrics


def _log_monthly(mlflow: ModuleType, snapshot: Snapshot) -> None:
    for month in snapshot.drift_months:
        for column, value in month["psi"].items():
            mlflow.log_metric(f"psi.{column}", float(value), step=month["month"])
    for row in snapshot.performance:
        for scenario in ("control", "drifted"):
            for metric in ("auc", "approved_default_rate", "approval_rate"):
                name = f"{metric}.{scenario}"
                mlflow.log_metric(name, row[scenario][metric], step=row["month"])


def log_to_mlflow(snapshot: Snapshot, health: dict[str, Any], artifacts: list[Path]) -> None:
    """Grava um run no MLflow com parâmetros, métricas e artefatos da avaliação."""
    import mlflow  # import tardio: o MLflow leva alguns segundos para carregar

    mlflow.set_experiment(EXPERIMENT_NAME)
    with mlflow.start_run(run_name=RUN_NAME):
        mlflow.log_params(_params(snapshot))
        mlflow.log_metrics(flatten_numbers("", health) | step_metrics(snapshot))
        _log_monthly(mlflow, snapshot)
        for artifact in artifacts:
            mlflow.log_artifact(str(artifact))
    logger.info("Run registrado no MLflow, experimento '%s'", EXPERIMENT_NAME)
