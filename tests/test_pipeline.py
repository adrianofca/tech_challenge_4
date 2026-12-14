"""Testes do log de execução (src/monitoring/runlog.py) e do orquestrador (src/pipeline.py)."""

from pathlib import Path

import pytest

from src.monitoring.runlog import (
    StepRecord,
    append_record,
    keep_recent_runs,
    load_records,
    track_step,
)
from src.pipeline import STEPS, run_steps


def _record(run_id: str, step: str = "split") -> StepRecord:
    return StepRecord(
        run_id=run_id,
        step=step,
        status="success",
        started_at="2026-12-14T10:00:00+00:00",
        duration_s=1.0,
        peak_memory_mb=1.0,
        error=None,
    )


def test_load_records_without_file_is_empty(tmp_path: Path) -> None:
    assert load_records(tmp_path / "missing.jsonl") == []


def test_track_step_records_duration_and_memory(tmp_path: Path) -> None:
    log_file = tmp_path / "runs.jsonl"
    with track_step("split", "r1", log_file):
        _ = [0] * 100_000
    (record,) = load_records(log_file)
    assert record["status"] == "success"
    assert record["error"] is None
    assert record["duration_s"] >= 0
    assert record["peak_memory_mb"] > 0


def test_track_step_records_failure_and_reraises(tmp_path: Path) -> None:
    log_file = tmp_path / "runs.jsonl"
    with pytest.raises(ValueError, match="boom"), track_step("train", "r1", log_file):
        raise ValueError("boom")
    (record,) = load_records(log_file)
    assert record["status"] == "failed"
    assert record["error"] == "ValueError: boom"


def test_keep_recent_runs_discards_oldest_runs() -> None:
    records = [_record("r1"), _record("r1", "train"), _record("r2"), _record("r3")]
    kept = keep_recent_runs(records, max_runs=2)
    assert [record["run_id"] for record in kept] == ["r2", "r3"]


def test_append_record_applies_retention(tmp_path: Path) -> None:
    log_file = tmp_path / "runs.jsonl"
    for index in range(25):
        append_record(_record(f"r{index:02d}"), log_file)
    run_ids = [record["run_id"] for record in load_records(log_file)]
    assert len(run_ids) == 20
    assert run_ids[0] == "r05"


def test_run_steps_stops_at_first_failure(tmp_path: Path) -> None:
    executed: list[str] = []

    def failing() -> None:
        raise RuntimeError("falha simulada")

    steps = [
        ("split", lambda: executed.append("split")),
        ("train", failing),
        ("predictions", lambda: executed.append("predictions")),
    ]
    log_file = tmp_path / "runs.jsonl"
    assert run_steps(steps, "r1", log_file) is False
    assert executed == ["split"]
    assert [(r["step"], r["status"]) for r in load_records(log_file)] == [
        ("split", "success"),
        ("train", "failed"),
    ]


def test_pipeline_steps_follow_project_order() -> None:
    names = [name for name, _ in STEPS]
    assert names.index("curation") < names.index("train") < names.index("drift_simulation")
    assert names.index("predictions") < names.index("drift_report") < names.index("drift_summary")
