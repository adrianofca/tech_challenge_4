"""Rastreamento no MLflow (opcional) para a Etapa 3.

Registra, em um run do experimento de observabilidade:
- indicadores de saúde (ingestão, detecção, desempenho) como métricas;
- PSI por variável e AUC controle x drift por mês, com o mês como passo (step);
- o painel HTML e o arquivo de alertas como artefatos.

O MLflow é dependência do grupo de ML. Se não estiver instalado, o pipeline segue
e apenas os arquivos locais são gerados.
"""

import logging
from pathlib import Path
from types import ModuleType
from typing import Any

from src.monitoring.collect import Snapshot

logger = logging.getLogger(__name__)

EXPERIMENT_NAME = "credit-scoring-observabilidade"
RUN_NAME = "monitoramento_pipeline"


def flatten_numbers(prefix: str, data: dict[str, Any]) -> dict[str, float]:
    """Achata um dicionário aninhado em métricas numéricas (ex.: ingestao.lotes_aceitos)."""
    flat: dict[str, float] = {}
    for key, value in data.items():
        name = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(flatten_numbers(name, value))
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            flat[name] = float(value)
    return flat


def log_to_mlflow(
    snapshot: Snapshot,
    health: dict[str, Any],
    artifacts: list[Path],
) -> bool:
    """Grava o run no MLflow. Devolve False (sem falhar) se o MLflow não estiver instalado."""
    try:
        import mlflow
    except ImportError:
        logger.warning("MLflow não instalado: rastreamento pulado (apenas arquivos locais).")
        return False
    mlflow.set_experiment(EXPERIMENT_NAME)
    with mlflow.start_run(run_name=RUN_NAME):
        mlflow.log_params(_params(snapshot))
        mlflow.log_metrics(flatten_numbers("", health))
        _log_monthly(mlflow, snapshot)
        for artifact in artifacts:
            mlflow.log_artifact(str(artifact))
    return True


def _params(snapshot: Snapshot) -> dict[str, str]:
    lineage = snapshot.model["lineage"]
    return {
        "modelo_versao": str(snapshot.model["model_version"]),
        "contrato_versao": str(lineage["data_contract_version"]),
        "dados_treino": str(lineage["training_data"]),
        "cenario_drift": "inflação com aperto de crédito (6 meses)",
    }


def _log_monthly(mlflow: ModuleType, snapshot: Snapshot) -> None:
    for month in snapshot.months:
        for column, value in month["psi"].items():
            mlflow.log_metric(f"psi_{column}", float(value), step=int(month["month"]))
    for row in snapshot.predictions:
        step = int(row["mes"])
        mlflow.log_metric("auc_controle", row["auc"][0], step=step)
        mlflow.log_metric("auc_drift", row["auc"][1], step=step)
        mlflow.log_metric(
            "inadimplencia_aprovados_drift", row["inadimplencia_aprovados"][1], step=step
        )
