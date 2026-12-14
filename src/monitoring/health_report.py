"""Relatório de saúde do pipeline em Markdown (reports/observability/saude_pipeline.md).

Mesma informação do painel HTML, em formato legível no GitHub.
"""

from typing import Any

from src.monitoring.alerts import Alert, latest_run
from src.monitoring.collect import Snapshot
from src.monitoring.health import EXPECTED_DEMO_STATUS
from src.monitoring.labels import (
    CATEGORY_LABELS,
    SEVERITY_LABELS,
    STEP_LABELS,
    STEP_STATUS_LABELS,
    label,
)
from src.reporting.markdown import md_table


def _month_text(month: int | None) -> str:
    return f"mês {month}" if month else "—"


def pipeline_section(snapshot: Snapshot) -> list[str]:
    steps = latest_run(snapshot.runs)
    if not steps:
        return ["_Nenhuma execução registrada: rode `uv run python -m src.pipeline`._"]
    rows = [
        {
            "etapa": label(STEP_LABELS, step["step"]),
            "status": label(STEP_STATUS_LABELS, step["status"]),
            "duração (s)": f"{step['duration_s']:.1f}",
            "pico de memória (MB)": f"{step['peak_memory_mb']:.1f}",
        }
        for step in steps
    ]
    return [f"Execução `{steps[0]['run_id']}`", md_table(rows)]


def _production_rows(snapshot: Snapshot) -> list[dict[str, object]]:
    return [
        {
            "lote": e["batch_id"],
            "status": e["status"],
            "registros": e["n_rows"],
            "quarentena": e["n_quarantined"],
            "avisos W3": e["warnings"].get("W3", 0),
            "regras violadas": ", ".join(e["violations"]) or "—",
        }
        for e in snapshot.events
        if e["kind"] == "production"
    ]


def ingestion_section(snapshot: Snapshot, ingestion: dict[str, Any]) -> list[str]:
    demos = [
        {"cenário": batch, "esperado": status} for batch, status in EXPECTED_DEMO_STATUS.items()
    ]
    return [
        md_table(_production_rows(snapshot)),
        (
            f"- Taxa de sucesso da ingestão: **{ingestion['ingestion_success_rate']:.0%}** "
            f"({ingestion['accepted_batches']}/{ingestion['production_batches']} lotes aceitos)\n"
            f"- Registros em quarentena: **{ingestion['rows_quarantined']}** de "
            f"{ingestion['rows_received']} ({ingestion['quarantine_rate']:.4%})\n"
            f"- Cenários de demonstração conformes: **{ingestion['demo_conformity']}**"
        ),
        md_table(demos),
    ]


def detection_section(detection: dict[str, Any]) -> list[str]:
    rows = [
        {"sinal": "Aviso W3 em 5% do lote (DQ-03)", "primeiro mês": detection["early_signal_w3"]},
        {"sinal": "Alerta de desempenho", "primeiro mês": detection["first_performance_alert"]},
        {
            "sinal": "Alerta CRÍTICO de desempenho",
            "primeiro mês": detection["first_critical_performance_alert"],
        },
        {"sinal": "Alerta de drift (PSI + KS)", "primeiro mês": detection["first_drift_alert"]},
    ]
    rows = [{**row, "primeiro mês": _month_text(row["primeiro mês"])} for row in rows]
    false_alarm = "sim" if detection["false_alarm_month_1"] else "não"
    return [md_table(rows), f"- Alarme falso no mês 1 (sem drift): **{false_alarm}**"]


def _comparison_row(model: dict[str, Any], name: str, prefix: str, fmt: str) -> dict[str, str]:
    """Uma métrica na validação, no controle e com drift (chaves <prefix>_baseline etc.)."""
    return {
        "métrica": name,
        "validação": f"{model[f'{prefix}_baseline']:{fmt}}",
        "controle": f"{model[f'{prefix}_control']:{fmt}}",
        "com drift": f"{model[f'{prefix}_drifted']:{fmt}}",
    }


def model_section(model: dict[str, Any]) -> list[str]:
    rows = [
        _comparison_row(model, "AUC", "auc", ".4f"),
        _comparison_row(model, "Inadimplência aprovada", "approved_default", ".2%"),
    ]
    return [
        (
            f"Mês {model['month']} · modelo `{model['model_version']}` · "
            f"corte {model['decision_threshold']:.4f}. Alertas comparam com a **validação**; "
            "o controle (mesmos clientes sem drift) é só contexto analítico."
        ),
        md_table(rows),
    ]


def alerts_section(alerts: list[Alert]) -> list[str]:
    if not alerts:
        return ["_Nenhum alerta._"]
    rows = [
        {
            "regra": alert["rule"],
            "severidade": label(SEVERITY_LABELS, alert["severity"]),
            "categoria": label(CATEGORY_LABELS, alert["category"]),
            "mês": _month_text(alert["month"]),
            "mensagem": alert["message"],
        }
        for alert in alerts
    ]
    return [md_table(rows)]


def health_markdown(snapshot: Snapshot, health: dict[str, Any], alerts: list[Alert]) -> str:
    """Documento de saúde do pipeline, com a mesma informação do painel."""
    sections = [
        "# Saúde do pipeline — observabilidade (Etapa 3)",
        "> Gerado por `src/monitoring/run.py`. Definições em `docs/metricas_observabilidade.md`.",
        "## Execução do pipeline",
        *pipeline_section(snapshot),
        "## Ingestão (contrato de dados)",
        *ingestion_section(snapshot, health["ingestion"]),
        "## Linha do tempo da detecção",
        *detection_section(health["detection"]),
        "## Modelo em produção (último mês)",
        *model_section(health["model"]),
        "## Alertas",
        *alerts_section(alerts),
    ]
    return "\n\n".join(sections) + "\n"
