"""Painel HTML de observabilidade (Etapa 3).

Um único arquivo HTML autocontido (CSS e SVG embutidos, sem rede), que pode ser
aberto no navegador ou anexado ao MLflow como artefato. Seções: indicadores,
execução do pipeline, drift, desempenho, qualidade de dados, alertas, logs de
ingestão e linhagem do modelo.
"""

from html import escape
from typing import Any

from src.drift.stats import PSI_MODERATE, PSI_SIGNIFICANT, severity
from src.monitoring.alerts import Alert, latest_run
from src.monitoring.charts import line_chart
from src.monitoring.collect import Snapshot
from src.monitoring.labels import (
    BATCH_KIND_LABELS,
    CATEGORY_LABELS,
    SEVERITY_LABELS,
    STEP_LABELS,
    STEP_STATUS_LABELS,
    label,
)
from src.monitoring.thresholds import (
    APPROVED_DEFAULT_INCREASE_CRITICAL,
    APPROVED_DEFAULT_INCREASE_WARN,
    AUC_DROP_CRITICAL,
    AUC_DROP_WARN,
    W3_SHARE_WARN,
)

PSI_CHART_COLUMNS = 5  # variáveis com maior PSI no último mês; a matriz mostra todas
TONES = {
    "CRITICAL": "crit",
    "WARNING": "warn",
    "success": "ok",
    "failed": "crit",
    "APPROVED": "ok",
    "APPROVED_WITH_QUARANTINE": "warn",
    "BLOCKED": "crit",
    "estável": "ok",
    "leve": "neutral",
    "MODERADO": "warn",
    "SIGNIFICATIVO": "crit",
}

CSS = """
body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:0;background:#f5f6f8;
color:#111827}
main{max-width:1100px;margin:0 auto;padding:24px}
h1{font-size:24px;margin:0 0 4px} h2{font-size:18px;margin:32px 0 12px}
.sub{color:#6b7280;font-size:14px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;
margin-top:16px}
.card{background:#fff;border-radius:10px;padding:14px;box-shadow:0 1px 2px rgba(0,0,0,.06)}
.card .label{font-size:12px;color:#6b7280;text-transform:uppercase;letter-spacing:.04em}
.card .value{font-size:24px;font-weight:600;margin-top:4px}
.card .hint{font-size:12px;color:#6b7280;margin-top:2px}
.chart{background:#fff;border-radius:10px;padding:12px;margin-bottom:16px;
box-shadow:0 1px 2px rgba(0,0,0,.06)}
.chart svg{width:100%;height:auto}
.chart-title{font-size:14px;font-weight:600;fill:#111827}
.tick{font-size:11px;fill:#4b5563}
.grid{stroke:#e5e7eb;stroke-width:1}
.axis{stroke:#9ca3af;stroke-width:1}
.threshold{stroke:#6b7280;stroke-width:1;stroke-dasharray:5 4}
table{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;overflow:hidden;
font-size:13px;margin-bottom:8px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid #e5e7eb;vertical-align:top}
th{background:#f9fafb;color:#374151}
.badge{display:inline-block;border-radius:999px;padding:2px 8px;font-size:12px;font-weight:600}
.crit{background:#fee2e2;color:#991b1b} .warn{background:#fef3c7;color:#92400e}
.ok{background:#dcfce7;color:#166534} .neutral{background:#e5e7eb;color:#374151}
.note{font-size:13px;color:#4b5563;margin-top:8px}
"""


# --- Blocos de construção ---


def _badge(text: str, key: str) -> str:
    return f"<span class='badge {TONES.get(key, 'neutral')}'>{escape(text)}</span>"


def _table(headers: list[str], rows: list[list[str]]) -> str:
    """Tabela HTML; as células já devem vir escapadas."""
    head = "".join(f"<th>{escape(header)}</th>" for header in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<table><tr>{head}</tr>{body}</table>"


def _card(title: str, value: str, hint: str = "") -> str:
    hint_html = f'<div class="hint">{escape(hint)}</div>' if hint else ""
    return (
        f'<div class="card"><div class="label">{escape(title)}</div>'
        f'<div class="value">{escape(value)}</div>{hint_html}</div>'
    )


def _chart(svg: str) -> str:
    return f'<div class="chart">{svg}</div>'


def _month_text(month: int | None) -> str:
    return f"mês {month}" if month else "nenhum"


# --- Gráficos ---


def _psi_chart(snapshot: Snapshot) -> str:
    months = snapshot.drift_months
    last_psi = months[-1]["psi"]
    top = sorted(last_psi, key=last_psi.get, reverse=True)[:PSI_CHART_COLUMNS]
    return line_chart(
        f"PSI por quantis — {PSI_CHART_COLUMNS} variáveis com maior PSI no último mês",
        [f"M{month['month']}" for month in months],
        {col: [month["psi"][col] for month in months] for col in top},
        thresholds=[(PSI_MODERATE, "moderado"), (PSI_SIGNIFICANT, "significativo")],
        value_format="{:.3f}",
    )


def _auc_chart(snapshot: Snapshot) -> str:
    rows, auc = snapshot.performance, snapshot.baseline["auc"]
    return line_chart(
        "AUC em produção x validação do modelo",
        [f"M{row['month']}" for row in rows],
        {
            "com drift": [row["drifted"]["auc"] for row in rows],
            "controle (sem drift)": [row["control"]["auc"] for row in rows],
        },
        thresholds=[
            (auc, f"validação ({auc:.3f})"),
            (auc - AUC_DROP_WARN, "alerta"),
            (auc - AUC_DROP_CRITICAL, "crítico"),
        ],
        value_format="{:.3f}",
    )


def _default_chart(snapshot: Snapshot) -> str:
    rows, base = snapshot.performance, snapshot.baseline["approved_default_rate"] * 100
    return line_chart(
        "Inadimplência da carteira aprovada (%) x validação — o prejuízo real",
        [f"M{row['month']}" for row in rows],
        {
            "com drift": [row["drifted"]["approved_default_rate"] * 100 for row in rows],
            "controle (sem drift)": [row["control"]["approved_default_rate"] * 100 for row in rows],
        },
        thresholds=[
            (base, f"validação ({base:.2f}%)"),
            (base + APPROVED_DEFAULT_INCREASE_WARN * 100, "alerta (+1 p.p.)"),
            (base + APPROVED_DEFAULT_INCREASE_CRITICAL * 100, "crítico (+2 p.p.)"),
        ],
        value_format="{:.2f}",
    )


def _w3_chart(snapshot: Snapshot) -> str:
    production = sorted(
        (e for e in snapshot.events if e["kind"] == "production" and e["month"]),
        key=lambda e: e["month"],
    )
    return line_chart(
        "Sinal precoce — % de registros com aviso W3 por lote",
        [f"M{e['month']}" for e in production],
        {"aviso W3": [e["warnings"].get("W3", 0) / e["n_rows"] * 100 for e in production]},
        thresholds=[(W3_SHARE_WARN * 100, f"limiar de alerta ({W3_SHARE_WARN:.0%})")],
        value_format="{:.1f}",
    )


# --- Tabelas ---


def _verdict_matrix(snapshot: Snapshot) -> str:
    """Veredito (KS + PSI) de TODAS as variáveis monitoradas, mês a mês."""
    months = snapshot.drift_months
    rows = []
    for col in months[0]["psi"]:
        verdicts = [severity(month["psi"][col], month["ks"][col]) for month in months]
        rows.append([escape(col), *(_badge(verdict, verdict) for verdict in verdicts)])
    return _table(["variável", *(f"M{month['month']}" for month in months)], rows)


def _pipeline_table(snapshot: Snapshot) -> str:
    steps = latest_run(snapshot.runs)
    if not steps:
        return '<p class="note">Nenhuma execução registrada: rode <code>src.pipeline</code>.</p>'
    rows = [
        [
            escape(label(STEP_LABELS, step["step"])),
            _badge(label(STEP_STATUS_LABELS, step["status"]), step["status"]),
            f"{step['duration_s']:.1f}",
            f"{step['peak_memory_mb']:.1f}",
            escape(step["error"] or "—"),
        ]
        for step in steps
    ]
    return _table(["Etapa", "Status", "Duração (s)", "Pico de memória (MB)", "Erro"], rows)


def _alerts_table(alerts: list[Alert]) -> str:
    if not alerts:
        return '<p class="note">Nenhum alerta gerado.</p>'
    rows = [
        [
            escape(alert["rule"]),
            _badge(label(SEVERITY_LABELS, alert["severity"]), alert["severity"]),
            escape(label(CATEGORY_LABELS, alert["category"])),
            escape(_month_text(alert["month"])),
            escape(alert["message"]),
        ]
        for alert in alerts
    ]
    return _table(["Regra", "Severidade", "Categoria", "Mês", "Mensagem"], rows)


def _batches_table(snapshot: Snapshot) -> str:
    rows = [
        [
            escape(e["batch_id"]),
            escape(label(BATCH_KIND_LABELS, e["kind"])),
            _badge(e["status"], e["status"]),
            str(e["n_rows"]),
            str(e["n_quarantined"]),
            escape(", ".join(f"{rule}×{n}" for rule, n in e["violations"].items()) or "—"),
        ]
        for e in snapshot.events
    ]
    return _table(["Lote", "Tipo", "Status", "Registros", "Quarentena", "Regras violadas"], rows)


def _lineage_table(snapshot: Snapshot) -> str:
    model, lineage, baseline = snapshot.model, snapshot.model["lineage"], snapshot.baseline
    rows = [
        ("Versão do modelo", model["model_version"]),
        ("Algoritmo", model["algorithm"]),
        ("Contrato de dados", f"v{lineage['data_contract_version']}"),
        (
            "Dados de treino",
            f"{lineage['training_data']} (sha256 {lineage['training_data_sha256'][:12]}…)",
        ),
        ("Corte de decisão (KS)", f"{model['decision_threshold']:.4f}"),
        ("AUC de validação", f"{baseline['auc']:.4f}"),
        ("Inadimplência aprovada na validação", f"{baseline['approved_default_rate']:.2%}"),
    ]
    return _table(["Item", "Valor"], [[escape(k), escape(str(v))] for k, v in rows])


# --- Indicadores ---


def _pipeline_card(pipeline: dict[str, Any]) -> str:
    if pipeline["last_run_id"] is None:
        return _card("Última execução", "—", "nenhuma execução registrada")
    status = label(STEP_STATUS_LABELS, pipeline["last_run_status"])
    return _card(
        "Última execução",
        status,
        f"{pipeline['steps_executed']} etapas em {pipeline['total_duration_s']:.0f} s",
    )


def _ingestion_card(ingestion: dict[str, Any]) -> str:
    return _card(
        "Ingestão aceita",
        f"{ingestion['accepted_batches']}/{ingestion['production_batches']} lotes",
        f"{ingestion['rows_quarantined']} registros em quarentena",
    )


def _model_card(model: dict[str, Any]) -> str:
    return _card(
        "AUC no último mês",
        f"{model['auc_drifted']:.3f}",
        f"validação {model['auc_baseline']:.3f} (queda {model['auc_drop']:.3f})",
    )


def _cards(health: dict[str, Any]) -> str:
    detection = health["detection"]
    cards = [
        _pipeline_card(health["pipeline"]),
        _ingestion_card(health["ingestion"]),
        _card("Alertas críticos", str(health["critical_alerts"]), f"de {health['total_alerts']}"),
        _card("Sinal precoce (W3)", _month_text(detection["early_signal_w3"]), "uso de rotativo"),
        _card("Alerta de desempenho", _month_text(detection["first_performance_alert"])),
        _card("Alerta de drift", _month_text(detection["first_drift_alert"]), "PSI e KS"),
        _model_card(health["model"]),
    ]
    return "".join(cards)


def _sections(
    snapshot: Snapshot, alerts: list[Alert], health: dict[str, Any], generated_at: str
) -> list[str]:
    return [
        "<h1>Painel de observabilidade — credit scoring</h1>",
        (
            f'<div class="sub">Gerado em {escape(generated_at)} · '
            "somente agregados, sem dados de clientes</div>"
        ),
        f'<h2>Indicadores</h2><div class="cards">{_cards(health)}</div>',
        f"<h2>Execução do pipeline</h2>{_pipeline_table(snapshot)}",
        f"<h2>Alertas</h2>{_alerts_table(alerts)}",
        "<h2>Desempenho do modelo</h2>",
        _chart(_auc_chart(snapshot)) + _chart(_default_chart(snapshot)),
        "<h2>Drift das variáveis</h2>",
        _chart(_psi_chart(snapshot)) + _verdict_matrix(snapshot),
        f"<h2>Qualidade de dados</h2>{_chart(_w3_chart(snapshot))}",
        f"<h2>Logs de ingestão (contrato de dados)</h2>{_batches_table(snapshot)}",
        f"<h2>Modelo em produção</h2>{_lineage_table(snapshot)}",
        '<p class="note">Limiares e runbook: <code>docs/metricas_observabilidade.md</code>.</p>',
    ]


def build_dashboard(
    snapshot: Snapshot, alerts: list[Alert], health: dict[str, Any], generated_at: str
) -> str:
    """Documento HTML completo com os indicadores, os gráficos e as tabelas."""
    body = "".join(_sections(snapshot, alerts, health, generated_at))
    return (
        '<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Painel de observabilidade — credit scoring</title>"
        f"<style>{CSS}</style></head><body><main>{body}</main></body></html>"
    )
