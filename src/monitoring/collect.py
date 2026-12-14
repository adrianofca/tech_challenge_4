"""Coleta centralizada dos sinais de observabilidade (Etapa 3).

Lê somente artefatos JSON já gerados pelo pipeline — nenhum dado de cliente:

- reports/validation/*.json                     contrato por lote (logs de ingestão)
- reports/drift/drift_metrics.json              PSI e KS por variável e por mês
- reports/drift/predictions_metrics.json        desempenho por mês: controle e drift
- models/baseline_metadata.json                 versão, linhagem e métricas de validação
- reports/observability/pipeline_runs.jsonl     status, duração e memória das etapas
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypedDict

from src.config import RUN_LOG_NAME
from src.drift.predictions import MonthPerformance
from src.model.metrics import CreditMetrics
from src.monitoring.runlog import StepRecord, load_records

MONTH_PATTERN = re.compile(r"production_M(\d+)$")
BatchKind = Literal["production", "demo", "curation"]


class BatchEvent(TypedDict):
    """Um lote validado pelo contrato de dados (Etapa 1)."""

    batch_id: str
    kind: BatchKind
    month: int | None
    status: str
    reason: str
    n_rows: int
    n_valid: int
    n_quarantined: int
    failure_rate: float
    violations: dict[str, int]
    warnings: dict[str, int]
    validated_at: str


class DriftMonth(TypedDict):
    """PSI e p-valor do KS por variável monitorada em um mês (Etapa 2)."""

    month: int
    intensity: float
    psi: dict[str, float]
    ks: dict[str, float]


@dataclass(frozen=True)
class Snapshot:
    """Todos os sinais lidos de uma vez, prontos para avaliação."""

    events: list[BatchEvent]
    drift_generated_at: str
    drift_months: list[DriftMonth]
    performance: list[MonthPerformance]
    model: dict[str, Any]
    runs: list[StepRecord]

    @property
    def baseline(self) -> CreditMetrics:
        """Métricas de validação do modelo: a linha de base dos alertas de desempenho."""
        return self.model["metrics"]["validation"]


def batch_kind(batch_id: str) -> BatchKind:
    """Classifica o lote: cenários de demonstração, saneamento histórico ou produção."""
    if batch_id.startswith("demo_"):
        return "demo"
    if batch_id.endswith("_curation"):
        return "curation"
    return "production"


def _batch_month(batch_id: str) -> int | None:
    match = MONTH_PATTERN.search(batch_id)
    return int(match.group(1)) if match else None


def _to_batch_event(raw: dict[str, Any]) -> BatchEvent:
    return BatchEvent(
        batch_id=raw["batch_id"],
        kind=batch_kind(raw["batch_id"]),
        month=_batch_month(raw["batch_id"]),
        status=raw["status"],
        reason=raw["reason"],
        n_rows=raw["n_rows"],
        n_valid=raw["n_valid"],
        n_quarantined=raw["n_quarantined"],
        failure_rate=raw["failure_rate"],
        violations=raw["violations_by_rule"],
        warnings=raw["warnings_by_rule"],
        validated_at=raw["validated_at"],
    )


def _read_json(path: Path) -> Any:  # noqa: ANN401 — documento JSON genérico
    return json.loads(path.read_text(encoding="utf-8"))


def load_batch_events(validation_dir: Path) -> list[BatchEvent]:
    """Lê os resumos de validação e devolve os lotes ordenados por nome."""
    return [_to_batch_event(_read_json(path)) for path in sorted(validation_dir.glob("*.json"))]


def load_model_info(metadata_file: Path) -> dict[str, Any]:
    """Versão, linhagem, corte de decisão e métricas de validação do modelo."""
    metadata = _read_json(metadata_file)
    keys = ("model_version", "algorithm", "lineage", "decision_threshold", "metrics")
    return {key: metadata[key] for key in keys}


def collect_snapshot(reports_dir: Path, models_dir: Path) -> Snapshot:
    """Reúne todas as fontes de observabilidade em um único retrato do pipeline."""
    drift = _read_json(reports_dir / "drift" / "drift_metrics.json")
    return Snapshot(
        events=load_batch_events(reports_dir / "validation"),
        drift_generated_at=drift["generated_at"],
        drift_months=drift["months"],
        performance=_read_json(reports_dir / "drift" / "predictions_metrics.json")["months"],
        model=load_model_info(models_dir / "baseline_metadata.json"),
        runs=load_records(reports_dir / "observability" / RUN_LOG_NAME),
    )
