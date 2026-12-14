"""Orquestrador do pipeline completo (Etapas 1 a 3), com log de execução.

Executa as etapas em ordem. Cada uma é cronometrada por src/monitoring/runlog.py
(status, duração, pico de memória) em reports/observability/pipeline_runs.jsonl.
Se uma etapa falhar, as seguintes não rodam, mas a observabilidade é gerada mesmo
assim: o painel mostra a falha (alerta OPS-01) e o processo termina com código 1.

A exploração de dados (src.data.explore) fica de fora: é análise, não produção.

Uso:
    uv run python -m src.pipeline              # pipeline completo + MLflow
    uv run python -m src.pipeline --no-mlflow  # sem registrar no MLflow
"""

import logging
from collections.abc import Callable, Sequence
from pathlib import Path

from src.contracts import bad_batch, validate
from src.contracts.schema import export_contract
from src.data import split
from src.drift import predictions, report, simulate, summary
from src.model import train
from src.monitoring.run import generate, parse_args
from src.monitoring.runlog import RUN_LOG_FILE, new_run_id, track_step

logger = logging.getLogger(__name__)

Step = tuple[str, Callable[[], None]]

STEPS: tuple[Step, ...] = (
    ("split", split.main),
    ("contract_export", export_contract),
    ("curation", validate.main),
    ("train", train.main),
    ("contract_demos", bad_batch.main),
    ("drift_simulation", simulate.main),
    ("predictions", predictions.main),
    ("drift_report", report.main),
    ("drift_summary", summary.main),
)


def run_steps(steps: Sequence[Step], run_id: str, log_file: Path = RUN_LOG_FILE) -> bool:
    """Executa as etapas em ordem; para na primeira falha. Devolve True se todas passaram."""
    for name, step in steps:
        logger.info("[%s] etapa %s", run_id, name)
        try:
            with track_step(name, run_id, log_file):
                step()
        except Exception:
            logger.exception("Etapa %s falhou; as seguintes não serão executadas", name)
            return False
    return True


def main() -> None:
    args = parse_args(__doc__)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run_id = new_run_id()
    succeeded = run_steps(STEPS, run_id)
    health = generate(track=not args.no_mlflow)
    logger.info("Execução %s: %s", run_id, health["pipeline"])
    if not succeeded:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
