"""Métricas de saúde do pipeline e linha do tempo de detecção (Etapa 3).

Responde a quatro perguntas, na ordem em que a operação as faria:
1. O pipeline rodou? (status, duração e memória de cada etapa)
2. A ingestão está funcionando? (lotes aceitos, registros em quarentena)
3. O drift foi detectado, e quando? (primeiro mês com alerta de cada categoria)
4. O modelo continua decidindo bem? (AUC e inadimplência aprovada x validação)

Os cenários de demonstração (demo_*) não entram nas métricas de produção: são testes
de contrato com resultado esperado conhecido. Eles só entram na conformidade.
"""

from typing import Any

from src.monitoring.alerts import Alert, latest_run
from src.monitoring.collect import BatchEvent, Snapshot
from src.monitoring.runlog import StepRecord

EXPECTED_DEMO_STATUS = {
    "demo_A_erros_injetados": "APPROVED_WITH_QUARANTINE",
    "demo_B_lote_legado": "BLOCKED",
    "demo_C_quebra_schema": "BLOCKED",
}


def _ratio(part: float, whole: float, digits: int = 4) -> float:
    return round(part / whole, digits) if whole else 0.0


def pipeline_health(runs: list[StepRecord]) -> dict[str, Any]:
    """Resumo da execução mais recente: status, etapas, duração e pico de memória."""
    steps = latest_run(runs)
    if not steps:
        return {"last_run_id": None, "last_run_status": None}
    failed = [step for step in steps if step["status"] == "failed"]
    slowest = max(steps, key=lambda step: step["duration_s"])
    return {
        "last_run_id": steps[0]["run_id"],
        "last_run_status": "failed" if failed else "success",
        "started_at": steps[0]["started_at"],
        "steps_executed": len(steps),
        "steps_failed": len(failed),
        "total_duration_s": round(sum(step["duration_s"] for step in steps), 1),
        "slowest_step": slowest["step"],
        "slowest_step_duration_s": slowest["duration_s"],
        "peak_memory_mb": max(step["peak_memory_mb"] for step in steps),
    }


def demo_conformity(events: list[BatchEvent]) -> str:
    """Quantos cenários de demonstração tiveram o resultado esperado pelo contrato."""
    demos = [event for event in events if event["kind"] == "demo"]
    conforming = [e for e in demos if EXPECTED_DEMO_STATUS.get(e["batch_id"]) == e["status"]]
    return f"{len(conforming)}/{len(demos)}"


def ingestion_health(events: list[BatchEvent]) -> dict[str, Any]:
    """Saúde da ingestão de produção: lotes aceitos e registros em quarentena."""
    production = [event for event in events if event["kind"] == "production"]
    accepted = [event for event in production if event["status"] != "BLOCKED"]
    received = sum(event["n_rows"] for event in production)
    quarantined = sum(event["n_quarantined"] for event in production)
    return {
        "production_batches": len(production),
        "accepted_batches": len(accepted),
        "blocked_batches": len(production) - len(accepted),
        "ingestion_success_rate": _ratio(len(accepted), len(production)),
        "rows_received": received,
        "rows_quarantined": quarantined,
        "quarantine_rate": _ratio(quarantined, received, digits=6),
        "demo_conformity": demo_conformity(events),
    }


def first_month(
    alerts: list[Alert], rules: set[str] | None = None, category: str = ""
) -> int | None:
    """Primeiro mês com alerta das regras ou da categoria indicadas."""
    months = [
        alert["month"]
        for alert in alerts
        if alert["month"] and (alert["rule"] in (rules or set()) or alert["category"] == category)
    ]
    return min(months) if months else None


def detection_timeline(alerts: list[Alert]) -> dict[str, Any]:
    """Mês do primeiro sinal de cada tipo, para comparar a antecedência da detecção."""
    return {
        "early_signal_w3": first_month(alerts, rules={"DQ-03"}),
        "first_performance_alert": first_month(alerts, category="performance"),
        "first_critical_performance_alert": first_month(alerts, rules={"PERF-02", "PERF-04"}),
        "first_drift_alert": first_month(alerts, category="drift"),
        "false_alarm_month_1": any(alert["month"] == 1 for alert in alerts),
    }


def model_health(snapshot: Snapshot) -> dict[str, Any]:
    """Último mês em produção comparado à validação do modelo (e ao controle, como contexto)."""
    last, baseline = snapshot.performance[-1], snapshot.baseline
    drifted, control = last["drifted"], last["control"]
    return {
        "month": last["month"],
        "auc_baseline": baseline["auc"],
        "auc_control": control["auc"],
        "auc_drifted": drifted["auc"],
        "auc_drop": round(baseline["auc"] - drifted["auc"], 4),
        "approved_default_baseline": baseline["approved_default_rate"],
        "approved_default_control": control["approved_default_rate"],
        "approved_default_drifted": drifted["approved_default_rate"],
        "approved_default_increase": round(
            drifted["approved_default_rate"] - baseline["approved_default_rate"], 4
        ),
        "model_version": snapshot.model["model_version"],
        "decision_threshold": snapshot.model["decision_threshold"],
    }


def build_health(snapshot: Snapshot, alerts: list[Alert]) -> dict[str, Any]:
    """Conjunto completo de métricas de saúde usado pelo painel e pelo MLflow."""
    return {
        "pipeline": pipeline_health(snapshot.runs),
        "ingestion": ingestion_health(snapshot.events),
        "detection": detection_timeline(alerts),
        "model": model_health(snapshot),
        "critical_alerts": sum(alert["severity"] == "CRITICAL" for alert in alerts),
        "total_alerts": len(alerts),
    }
