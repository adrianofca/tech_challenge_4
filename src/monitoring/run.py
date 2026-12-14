"""Avalia a observabilidade do pipeline e gera painel, alertas e logs (Etapa 3).

Saídas em reports/observability/ (agregados, versionáveis — dados ficam fora do Git):
- dashboard.html          painel autocontido (indicadores, gráficos, alertas, logs)
- alerts.json             alertas avaliados pelas regras de src/monitoring/alerts.py
- pipeline_log.jsonl      log centralizado em ordem cronológica (execução, ingestão, drift)
- saude_pipeline.md       métricas de saúde em Markdown

O log de execução (pipeline_runs.jsonl) é gravado por src/pipeline.py.

Uso:
    uv run python -m src.monitoring.run              # gera os arquivos e registra no MLflow
    uv run python -m src.monitoring.run --no-mlflow  # só os arquivos locais
"""

import argparse
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.config import MODELS_DIR, OBSERVABILITY_DIR, REPORTS_DIR
from src.monitoring.alerts import Alert, evaluate_alerts
from src.monitoring.collect import Snapshot, collect_snapshot
from src.monitoring.dashboard import build_dashboard
from src.monitoring.eventlog import build_event_log, write_jsonl
from src.monitoring.health import build_health
from src.monitoring.health_report import health_markdown
from src.monitoring.tracking import log_to_mlflow

logger = logging.getLogger(__name__)


def write_outputs(
    out_dir: Path, snapshot: Snapshot, alerts: list[Alert], health: dict[str, Any]
) -> list[Path]:
    """Grava os quatro artefatos de observabilidade e devolve os caminhos."""
    now = datetime.now(UTC)
    out_dir.mkdir(parents=True, exist_ok=True)
    log_file = out_dir / "pipeline_log.jsonl"
    write_jsonl(build_event_log(snapshot, alerts, now.isoformat()), log_file)
    documents = {
        "alerts.json": json.dumps(alerts, indent=2, ensure_ascii=False),
        "saude_pipeline.md": health_markdown(snapshot, health, alerts),
        "dashboard.html": build_dashboard(snapshot, alerts, health, f"{now:%Y-%m-%d %H:%M} UTC"),
    }
    for name, content in documents.items():
        (out_dir / name).write_text(content, encoding="utf-8")
    return [log_file, *(out_dir / name for name in documents)]


def generate(
    reports_dir: Path = REPORTS_DIR,
    models_dir: Path = MODELS_DIR,
    out_dir: Path = OBSERVABILITY_DIR,
    track: bool = True,
) -> dict[str, Any]:
    """Coleta os sinais, avalia os alertas, grava os artefatos e (por padrão) registra no MLflow."""
    snapshot = collect_snapshot(reports_dir, models_dir)
    alerts = evaluate_alerts(snapshot)
    health = build_health(snapshot, alerts)
    artifacts = write_outputs(out_dir, snapshot, alerts, health)
    if track:
        log_to_mlflow(snapshot, health, artifacts)
    logger.info(
        "Observabilidade gerada em %s: %d alertas (%d críticos)",
        out_dir,
        health["total_alerts"],
        health["critical_alerts"],
    )
    return health


def parse_args(description: str | None = __doc__) -> argparse.Namespace:
    """Linha de comando comum a este módulo e a src/pipeline.py (--no-mlflow)."""
    parser = argparse.ArgumentParser(
        description=description, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--no-mlflow", action="store_true", help="não registra o run no MLflow")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    health = generate(track=not args.no_mlflow)
    print(json.dumps(health, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
