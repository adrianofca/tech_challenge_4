"""Gera o painel de observabilidade e os logs centralizados do pipeline (Etapa 3).

Saídas em reports/observability/ (agregados, versionáveis — dados ficam fora do Git):
- dashboard.html          painel autocontido (indicadores, gráficos, alertas, logs)
- alerts.json             alertas avaliados pelas regras de src/monitoring/alerts.py
- pipeline_log.jsonl      log estruturado, um evento por linha (ingestão e drift)
- saude_pipeline.md       métricas de saúde em Markdown, para o README e a documentação

Uso:
    uv run python -m src.monitoring.run          # gera os arquivos
    uv run python -m src.monitoring.run --mlflow # também registra no MLflow, se instalado
"""

import argparse
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.config import MODELS_DIR, REPORTS_DIR
from src.monitoring.alerts import MONITORED, Alert, drift_level, evaluate_alerts
from src.monitoring.collect import Snapshot, collect_snapshot
from src.monitoring.dashboard import build_dashboard
from src.monitoring.health import EXPECTED_DEMO_STATUS, build_health
from src.monitoring.tracking import log_to_mlflow

logger = logging.getLogger(__name__)

OBSERVABILITY_DIR = REPORTS_DIR / "observability"


def pipeline_log(snapshot: Snapshot) -> list[dict[str, Any]]:
    """Eventos da Etapa 1 (ingestão) e da Etapa 2 (drift), em ordem cronológica."""
    events = [
        {
            "etapa": 1,
            "evento": "ingestao_lote",
            "ts": event["validado_em"],
            "lote": event["lote"],
            "tipo": event["tipo"],
            "status": event["status"],
            "registros": event["registros"],
            "quarentena": event["quarentena"],
            "motivo": event["motivo"],
        }
        for event in snapshot.events
    ]
    events += [
        {
            "etapa": 2,
            "evento": "teste_drift_mensal",
            "mes": month["month"],
            "intensidade": round(month["intensity"], 2),
            "variaveis_com_drift": _drifted(month),
        }
        for month in snapshot.months
    ]
    return sorted(events, key=lambda entry: (entry["etapa"], str(entry.get("ts", ""))))


def _drifted(month: dict[str, Any]) -> list[str]:
    """Variáveis com drift moderado ou significativo no mês."""
    return [
        col
        for col in MONITORED
        if drift_level(month["psi"][col], month["ks"][col]) in {"MODERADO", "SIGNIFICATIVO"}
    ]


def write_jsonl(entries: list[dict[str, Any]], path: Path) -> None:
    lines = [json.dumps(entry, ensure_ascii=False) for entry in entries]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _md_table(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "_sem dados_"
    columns = list(rows[0])
    header = "| " + " | ".join(columns) + " |"
    separator = "| " + " | ".join("---" for _ in columns) + " |"
    body = ["| " + " | ".join(str(row[c]) for c in columns) + " |" for row in rows]
    return "\n".join([header, separator, *body])


def _ingestion_rows(snapshot: Snapshot) -> list[dict[str, Any]]:
    return [
        {
            "lote": e["lote"],
            "status": e["status"],
            "registros": e["registros"],
            "quarentena": e["quarentena"],
            "avisos W3": e["avisos"].get("W3", 0),
            "regras violadas": ", ".join(e["violacoes"]) or "—",
        }
        for e in snapshot.events
        if e["tipo"] == "producao"
    ]


def health_markdown(snapshot: Snapshot, health: dict[str, Any], alerts: list[Alert]) -> str:
    """Documento de saúde do pipeline, com a mesma informação do painel."""
    ingest, detect, model = health["ingestao"], health["deteccao"], health["modelo"]
    alert_rows = [
        {
            "regra": a["regra"],
            "severidade": a["severidade"],
            "mês": a["mes"] or "—",
            "mensagem": a["mensagem"],
        }
        for a in alerts
    ]
    demo_rows = [
        {"cenário": lote, "esperado": EXPECTED_DEMO_STATUS[lote]} for lote in EXPECTED_DEMO_STATUS
    ]
    return "\n\n".join(
        [
            "# Saúde do pipeline — observabilidade (Etapa 3)",
            "> Gerado por `src/monitoring/run.py` a partir das Etapas 1 e 2.",
            "## Ingestão (contrato de dados)",
            _md_table(_ingestion_rows(snapshot)),
            (
                f"- Taxa de sucesso da ingestão: **{ingest['taxa_sucesso_ingestao']:.0%}** "
                f"({ingest['lotes_aceitos']}/{ingest['lotes_producao']} lotes aceitos)"
            ),
            (
                f"- Registros em quarentena: **{ingest['registros_quarentena']}** de "
                f"{ingest['registros_recebidos']} ({ingest['taxa_quarentena']:.4%})"
            ),
            (
                "- Cenários de demonstração conformes ao esperado: "
                f"**{ingest['cenarios_demo_conformes']}**"
            ),
            _md_table(demo_rows),
            "## Linha do tempo da detecção",
            _md_table([{"sinal": k, "primeiro mês": v if v else "—"} for k, v in detect.items()]),
            "## Modelo (controle x drift, último mês)",
            _md_table([{"indicador": k, "valor": v} for k, v in model.items()]),
            "## Alertas",
            _md_table(alert_rows) if alert_rows else "_nenhum alerta_",
            "",
        ]
    )


def generate(
    reports_dir: Path = REPORTS_DIR,
    models_dir: Path = MODELS_DIR,
    out_dir: Path = OBSERVABILITY_DIR,
    track: bool = False,
) -> dict[str, Any]:
    """Executa a coleta, a avaliação e a escrita de todos os artefatos de observabilidade."""
    out_dir.mkdir(parents=True, exist_ok=True)
    snapshot = collect_snapshot(reports_dir, models_dir)
    alerts = evaluate_alerts(snapshot)
    health = build_health(snapshot, alerts)
    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    write_jsonl(pipeline_log(snapshot), out_dir / "pipeline_log.jsonl")
    (out_dir / "alerts.json").write_text(
        json.dumps(alerts, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (out_dir / "saude_pipeline.md").write_text(
        health_markdown(snapshot, health, alerts), encoding="utf-8"
    )
    dashboard = out_dir / "dashboard.html"
    dashboard.write_text(build_dashboard(snapshot, alerts, health, generated_at), encoding="utf-8")

    if track:
        log_to_mlflow(snapshot, health, [dashboard, out_dir / "alerts.json"])
    logger.info("Observabilidade gerada em %s (%d alertas)", out_dir, len(alerts))
    return health


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--mlflow", action="store_true", help="registra o run no MLflow")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    health = generate(track=args.mlflow)
    print(json.dumps(health, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
