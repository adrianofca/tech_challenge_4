"""Painel HTML de observabilidade: saúde da ingestão, drift, desempenho e alertas (Etapa 3).

Gera um único arquivo HTML autocontido (CSS e SVG embutidos, sem rede), que pode ser
aberto no navegador ou anexado ao MLflow como artefato.
"""

from html import escape
from typing import Any

from src.monitoring.alerts import MONITORED, Alert
from src.monitoring.charts import line_chart
from src.monitoring.collect import BatchEvent, Snapshot
from src.monitoring.thresholds import (
    AUC_DROP_WARN,
    PSI_MODERATE,
    PSI_SIGNIFICANT,
    W3_SHARE_WARN,
)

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
font-size:13px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid #e5e7eb;vertical-align:top}
th{background:#f9fafb;color:#374151}
.badge{display:inline-block;border-radius:999px;padding:2px 8px;font-size:12px;font-weight:600}
.CRITICA{background:#fee2e2;color:#991b1b} .ALERTA{background:#fef3c7;color:#92400e}
.OK{background:#dcfce7;color:#166534} .BLOCKED{background:#fee2e2;color:#991b1b}
.APPROVED{background:#dcfce7;color:#166534} .APPROVED_WITH_QUARANTINE{background:#fef3c7;
color:#92400e}
.note{font-size:13px;color:#4b5563;margin-top:8px}
"""


def _months_labels(snapshot: Snapshot) -> list[str]:
    return [f"M{month['month']}" for month in snapshot.months]


def _psi_chart(snapshot: Snapshot) -> str:
    series = {col: [month["psi"][col] for month in snapshot.months] for col in MONITORED}
    return line_chart(
        "Drift por mês — PSI por quantis (acima da linha = drift)",
        _months_labels(snapshot),
        series,
        thresholds=[
            (PSI_MODERATE, f"limiar moderado ({PSI_MODERATE})"),
            (PSI_SIGNIFICANT, f"limiar significativo ({PSI_SIGNIFICANT})"),
        ],
        value_format="{:.3f}",
    )


def _performance_chart(snapshot: Snapshot) -> str:
    rows = snapshot.predictions
    return line_chart(
        "Desempenho — AUC do controle (sem drift) x produção com drift",
        [f"M{row['mes']}" for row in rows],
        {
            "AUC controle": [row["auc"][0] for row in rows],
            "AUC com drift": [row["auc"][1] for row in rows],
        },
        value_format="{:.3f}",
    )


def _default_chart(snapshot: Snapshot) -> str:
    rows = snapshot.predictions
    return line_chart(
        "Inadimplência da carteira aprovada (%) — o prejuízo real",
        [f"M{row['mes']}" for row in rows],
        {
            "controle": [row["inadimplencia_aprovados"][0] * 100 for row in rows],
            "com drift": [row["inadimplencia_aprovados"][1] * 100 for row in rows],
        },
        value_format="{:.2f}",
    )


def _w3_chart(events: list[BatchEvent]) -> str:
    production = sorted(
        (e for e in events if e["tipo"] == "producao" and e["mes"]),
        key=lambda e: e["mes"],
    )
    share = [e["avisos"].get("W3", 0) / e["registros"] * 100 for e in production]
    return line_chart(
        "Sinal precoce — % de registros com aviso W3 por lote",
        [f"M{e['mes']}" for e in production],
        {"aviso W3": share},
        thresholds=[(W3_SHARE_WARN * 100, f"limiar de alerta ({W3_SHARE_WARN:.0%})")],
        value_format="{:.1f}",
    )


def _card(label: str, value: str, hint: str = "") -> str:
    hint_html = f'<div class="hint">{escape(hint)}</div>' if hint else ""
    return (
        f'<div class="card"><div class="label">{escape(label)}</div>'
        f'<div class="value">{escape(value)}</div>{hint_html}</div>'
    )


def _month_value(month: int | None) -> str:
    return f"mês {month}" if month else "nenhum"


def _cards(health: dict[str, Any]) -> str:
    ingest = health["ingestao"]
    detect = health["deteccao"]
    model = health["modelo"]
    return "".join(
        [
            _card(
                "Ingestão aceita",
                f"{ingest['lotes_aceitos']}/{ingest['lotes_producao']} lotes",
                f"{ingest['registros_quarentena']} registros em quarentena",
            ),
            _card(
                "Alertas críticos",
                str(health["alertas_criticos"]),
                f"{health['alertas_totais']} alertas no total",
            ),
            _card(
                "Sinal precoce (W3)",
                _month_value(detect["sinal_precoce_W3"]),
                "aviso de uso de rotativo",
            ),
            _card(
                "Alerta de desempenho",
                _month_value(detect["alerta_de_desempenho"]),
                "queda de AUC ou de inadimplência",
            ),
            _card(
                "Alerta de drift", _month_value(detect["alerta_de_drift"]), "PSI e KS nas variáveis"
            ),
            _card(
                "AUC no último mês",
                f"{model['auc_drift']:.3f}",
                f"controle {model['auc_controle']:.3f} (queda {model['queda_auc']:.3f})",
            ),
        ]
    )


def _alerts_table(alerts: list[Alert]) -> str:
    if not alerts:
        return '<p class="note">Nenhum alerta gerado.</p>'
    rows = "".join(
        f"<tr><td>{escape(a['regra'])}</td>"
        f"<td><span class='badge {a['severidade']}'>{escape(a['severidade'])}</span></td>"
        f"<td>{escape(a['categoria'])}</td><td>{escape(_month_value(a['mes']))}</td>"
        f"<td>{escape(a['mensagem'])}</td></tr>"
        for a in alerts
    )
    return (
        "<table><tr><th>Regra</th><th>Severidade</th><th>Categoria</th><th>Mês</th>"
        f"<th>Mensagem</th></tr>{rows}</table>"
    )


def _batches_table(events: list[BatchEvent]) -> str:
    rows = "".join(
        f"<tr><td>{escape(e['lote'])}</td><td>{escape(e['tipo'])}</td>"
        f"<td><span class='badge {e['status']}'>{escape(e['status'])}</span></td>"
        f"<td>{e['registros']}</td><td>{e['quarentena']}</td>"
        f"<td>{escape(_rules_text(e['violacoes']))}</td></tr>"
        for e in events
    )
    return (
        "<table><tr><th>Lote</th><th>Tipo</th><th>Status</th><th>Registros</th>"
        f"<th>Quarentena</th><th>Regras violadas</th></tr>{rows}</table>"
    )


def _rules_text(rules: dict[str, int]) -> str:
    return ", ".join(f"{rule}×{count}" for rule, count in rules.items()) or "—"


def _lineage_table(snapshot: Snapshot) -> str:
    model = snapshot.model
    lineage = model["lineage"]
    rows = [
        ("Versão do modelo", model["model_version"]),
        ("Algoritmo", model["algorithm"]),
        ("Contrato de dados", f"v{lineage['data_contract_version']}"),
        (
            "Dados de treino",
            f"{lineage['training_data']} (sha256 {lineage['training_data_sha256'][:12]}…)",
        ),
        ("Corte de decisão (KS)", f"{model['decision_threshold']:.4f}"),
        ("AUC de validação", f"{model['metrics']['validation']['auc']:.4f}"),
    ]
    body = "".join(f"<tr><td>{escape(k)}</td><td>{escape(str(v))}</td></tr>" for k, v in rows)
    return f"<table><tr><th>Item</th><th>Valor</th></tr>{body}</table>"


def build_dashboard(
    snapshot: Snapshot, alerts: list[Alert], health: dict[str, Any], generated_at: str
) -> str:
    """Documento HTML completo com os indicadores, os gráficos e as tabelas."""
    sections = [
        (
            "<h1>Painel de observabilidade — credit scoring</h1>"
            f'<div class="sub">Etapas 1 a 3 · gerado em {escape(generated_at)} · '
            "somente agregados, sem dados de clientes</div>"
        ),
        "<h2>Indicadores</h2>",
        f'<div class="cards">{_cards(health)}</div>',
        "<h2>Drift e desempenho</h2>",
        f'<div class="chart">{_psi_chart(snapshot)}</div>',
        f'<div class="chart">{_performance_chart(snapshot)}</div>',
        f'<div class="chart">{_default_chart(snapshot)}</div>',
        "<h2>Qualidade de dados</h2>",
        f'<div class="chart">{_w3_chart(snapshot.events)}</div>',
        f"<h2>Alertas</h2>{_alerts_table(alerts)}",
        f"<h2>Logs de ingestão (contrato de dados)</h2>{_batches_table(snapshot.events)}",
        f"<h2>Modelo em produção</h2>{_lineage_table(snapshot)}",
        (
            '<p class="note">Limiares: <code>src/monitoring/thresholds.py</code>. '
            "Definições das métricas: <code>docs/metricas_observabilidade.md</code>. "
            f"Queda de AUC de alerta: {AUC_DROP_WARN}.</p>"
        ),
    ]
    return (
        '<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Painel de observabilidade — credit scoring</title>"
        f"<style>{CSS}</style></head><body><main>{''.join(sections)}</main></body></html>"
    )
