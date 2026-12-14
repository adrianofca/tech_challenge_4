"""Log centralizado do pipeline em ordem cronológica (reports/observability/pipeline_log.jsonl).

Junta em uma única linha do tempo, um evento JSON por linha:
- source "pipeline":   etapa executada (status, duração, memória) — log de execução;
- source "ingestion":  lote validado pelo contrato (Etapa 1);
- source "drift":      teste mensal de drift com as variáveis degradadas (Etapa 2);
- source "monitoring": alerta emitido nesta avaliação (Etapa 3).
"""

import json
from pathlib import Path
from typing import Any

from src.drift.stats import DEGRADED_LEVELS, severity
from src.monitoring.alerts import Alert
from src.monitoring.collect import DriftMonth, Snapshot

LogEntry = dict[str, Any]


def degraded_columns(month: DriftMonth) -> list[str]:
    """Variáveis com veredito MODERADO ou SIGNIFICATIVO no mês."""
    return [
        col
        for col, psi in month["psi"].items()
        if severity(psi, month["ks"][col]) in DEGRADED_LEVELS
    ]


def _step_entries(snapshot: Snapshot) -> list[LogEntry]:
    return [
        {"ts": record["started_at"], "source": "pipeline", "event": "step_executed", **record}
        for record in snapshot.runs
    ]


def _ingestion_entries(snapshot: Snapshot) -> list[LogEntry]:
    keys = ("batch_id", "kind", "status", "n_rows", "n_quarantined", "reason")
    return [
        {"ts": e["validated_at"], "source": "ingestion", "event": "batch_validated"}
        | {key: e[key] for key in keys}
        for e in snapshot.events
    ]


def _drift_entries(snapshot: Snapshot) -> list[LogEntry]:
    return [
        {
            "ts": snapshot.drift_generated_at,
            "source": "drift",
            "event": "monthly_drift_test",
            "month": month["month"],
            "intensity": round(month["intensity"], 2),
            "degraded_columns": degraded_columns(month),
        }
        for month in snapshot.drift_months
    ]


def _alert_entries(alerts: list[Alert], generated_at: str) -> list[LogEntry]:
    return [
        {"ts": generated_at, "source": "monitoring", "event": "alert_raised", **alert}
        for alert in alerts
    ]


def build_event_log(snapshot: Snapshot, alerts: list[Alert], generated_at: str) -> list[LogEntry]:
    """Todos os eventos em ordem cronológica (ordenação estável dentro do mesmo instante)."""
    entries = [
        *_step_entries(snapshot),
        *_ingestion_entries(snapshot),
        *_drift_entries(snapshot),
        *_alert_entries(alerts, generated_at),
    ]
    return sorted(entries, key=lambda entry: entry["ts"])


def write_jsonl(entries: list[LogEntry], path: Path) -> None:
    lines = [json.dumps(entry, ensure_ascii=False) for entry in entries]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
