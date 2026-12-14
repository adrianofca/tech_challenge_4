"""Log de execução do pipeline: status, duração e pico de memória de cada etapa.

Cada etapa executada por src/pipeline.py gera um registro em
reports/observability/pipeline_runs.jsonl (um JSON por linha). O arquivo guarda as
últimas MAX_RUNS_KEPT execuções, para comparar a duração de uma etapa com o seu
histórico (alerta de lentidão).

Pico de memória: medido com tracemalloc (alocações do Python e do NumPy/pandas).
Não inclui a memória nativa de bibliotecas em C++, como o XGBoost.
"""

import json
import time
import tracemalloc
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, TypedDict

from src.config import OBSERVABILITY_DIR, RUN_LOG_NAME

RUN_LOG_FILE = OBSERVABILITY_DIR / RUN_LOG_NAME
MAX_RUNS_KEPT = 20
BYTES_PER_MB = 2**20

StepStatus = Literal["success", "failed"]


class StepRecord(TypedDict):
    """Uma etapa executada pelo pipeline."""

    run_id: str
    step: str
    status: StepStatus
    started_at: str
    duration_s: float
    peak_memory_mb: float
    error: str | None


def new_run_id() -> str:
    """Identificador da execução: instante UTC + sufixo aleatório curto."""
    return f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:6]}"


def load_records(log_file: Path = RUN_LOG_FILE) -> list[StepRecord]:
    """Registros do log de execução, na ordem em que foram gravados."""
    if not log_file.exists():
        return []
    lines = log_file.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def keep_recent_runs(records: list[StepRecord], max_runs: int = MAX_RUNS_KEPT) -> list[StepRecord]:
    """Descarta as execuções mais antigas, mantendo as últimas max_runs."""
    run_ids = list(dict.fromkeys(record["run_id"] for record in records))
    recent = set(run_ids[-max_runs:])
    return [record for record in records if record["run_id"] in recent]


def append_record(record: StepRecord, log_file: Path = RUN_LOG_FILE) -> None:
    """Acrescenta um registro ao log e aplica a retenção."""
    records = keep_recent_runs([*load_records(log_file), record])
    log_file.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(entry, ensure_ascii=False) for entry in records]
    log_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _build_record(
    run_id: str, step: str, started_at: str, duration_s: float, error: str | None
) -> StepRecord:
    peak_bytes = tracemalloc.get_traced_memory()[1]
    return StepRecord(
        run_id=run_id,
        step=step,
        status="failed" if error else "success",
        started_at=started_at,
        duration_s=round(duration_s, 3),
        peak_memory_mb=round(peak_bytes / BYTES_PER_MB, 1),
        error=error,
    )


@contextmanager
def track_step(step: str, run_id: str, log_file: Path = RUN_LOG_FILE) -> Iterator[None]:
    """Cronometra uma etapa e grava o registro, com sucesso ou falha (a exceção segue)."""
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    error: str | None = None
    tracemalloc.start()
    start = time.perf_counter()
    try:
        yield
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        record = _build_record(run_id, step, started_at, time.perf_counter() - start, error)
        tracemalloc.stop()
        append_record(record, log_file)
