"""Testes da Etapa 3: coleta, regras de alerta, saúde, log centralizado, painel e MLflow.

Os testes de integração usam os artefatos reais de reports/ e models/ (Etapas 1 e 2),
então rodam sem os dados brutos. O log de execução real é substituído por registros
controlados, para que o resultado não dependa da última execução do pipeline.
"""

import dataclasses
import json
import sys
import types
from pathlib import Path
from typing import Any

import pytest

from src.config import MODELS_DIR, REPORTS_DIR
from src.monitoring.alerts import (
    Alert,
    batch_alerts,
    drift_alerts,
    evaluate_alerts,
    grade,
    operations_alerts,
    performance_alerts,
)
from src.monitoring.charts import line_chart
from src.monitoring.collect import Snapshot, batch_kind, collect_snapshot, load_batch_events
from src.monitoring.dashboard import build_dashboard
from src.monitoring.eventlog import build_event_log
from src.monitoring.health import build_health, detection_timeline, ingestion_health
from src.monitoring.run import generate
from src.monitoring.runlog import RUN_LOG_FILE, StepRecord, load_records
from src.monitoring.tracking import flatten_numbers, log_to_mlflow

VALIDATION_DIR = REPORTS_DIR / "validation"
BASELINE = {"auc": 0.86, "approved_default_rate": 0.02}


@pytest.fixture(scope="module")
def snapshot() -> Snapshot:
    return dataclasses.replace(collect_snapshot(REPORTS_DIR, MODELS_DIR), runs=[])


@pytest.fixture(scope="module")
def alerts(snapshot: Snapshot) -> list[Alert]:
    return evaluate_alerts(snapshot)


def _batch(batch_id: str, **overrides: object) -> dict[str, Any]:
    raw = {
        "batch_id": batch_id,
        "status": "APPROVED",
        "reason": "Todos os registros válidos",
        "n_rows": 1000,
        "n_valid": 1000,
        "n_quarantined": 0,
        "failure_rate": 0.0,
        "violations_by_rule": {},
        "warnings_by_rule": {},
        "validated_at": "2026-12-01T00:00:00+00:00",
    }
    raw.update(overrides)
    return raw


def _write_batch(directory: Path, raw: dict) -> None:
    (directory / f"{raw['batch_id']}.json").write_text(json.dumps(raw), encoding="utf-8")


def _step(
    run_id: str, step: str, duration: float, status: str = "success", error: str | None = None
) -> StepRecord:
    return StepRecord(
        run_id=run_id,
        step=step,
        status=status,
        started_at="2026-12-14T10:00:00+00:00",
        duration_s=duration,
        peak_memory_mb=10.0,
        error=error,
    )


def _month_performance(auc: float, approved_default: float) -> dict[str, Any]:
    perfect = {"auc": 0.99, "approved_default_rate": 0.0}  # controle: não deve influenciar
    drifted = {"auc": auc, "approved_default_rate": approved_default}
    return {"month": 3, "control": perfect, "drifted": drifted}


# --- Coleta ---


def test_batch_kind_separates_demo_curation_and_production() -> None:
    assert batch_kind("demo_B_lote_legado") == "demo"
    assert batch_kind("production_curation") == "curation"
    assert batch_kind("production_M3") == "production"


def test_load_batch_events_reads_month_from_name(tmp_path: Path) -> None:
    _write_batch(tmp_path, _batch("production_M4"))
    _write_batch(tmp_path, _batch("demo_A_erros_injetados"))
    events = {e["batch_id"]: e for e in load_batch_events(tmp_path)}
    assert events["production_M4"]["month"] == 4
    assert events["demo_A_erros_injetados"]["month"] is None


def test_snapshot_reads_numeric_predictions_and_baseline(snapshot: Snapshot) -> None:
    assert [row["month"] for row in snapshot.performance] == [1, 2, 3, 4, 5, 6]
    assert snapshot.performance[-1]["drifted"]["auc"] == pytest.approx(0.7823)
    assert snapshot.baseline["auc"] == pytest.approx(0.8609)
    assert snapshot.baseline["approved_default_rate"] == pytest.approx(0.0212)


# --- Regras de alerta ---


@pytest.mark.parametrize(
    ("value", "expected"), [(0.01, None), (0.05, "WARNING"), (0.09, "WARNING"), (0.10, "CRITICAL")]
)
def test_grade_uses_warning_and_critical_limits(value: float, expected: str | None) -> None:
    assert grade(value, warn=0.05, critical=0.10) == expected


def test_blocked_production_batch_is_critical(tmp_path: Path) -> None:
    raw = _batch(
        "production_M9",
        status="BLOCKED",
        reason="B2: 19.8% de registros inválidos",
        n_valid=0,
        n_quarantined=198,
        failure_rate=0.198,
    )
    _write_batch(tmp_path, raw)
    alerts = batch_alerts(load_batch_events(tmp_path)[0])
    assert [a["rule"] for a in alerts] == ["DQ-01", "DQ-02"]
    assert alerts[0]["severity"] == "CRITICAL"


def test_demo_batch_never_raises_alerts(tmp_path: Path) -> None:
    raw = _batch("demo_B_lote_legado", status="BLOCKED", n_quarantined=198, failure_rate=0.198)
    _write_batch(tmp_path, raw)
    assert batch_alerts(load_batch_events(tmp_path)[0]) == []


def test_drift_alerts_cover_every_monitored_column() -> None:
    month = {
        "month": 7,
        "intensity": 1.0,
        "psi": {"monthly_income": 0.17, "age": 0.30, "debt_ratio": 0.02},
        "ks": {"monthly_income": 0.0, "age": 0.0, "debt_ratio": 0.5},
    }
    by_rule = {a["rule"]: a for a in drift_alerts(month)}
    assert by_rule["DRIFT-01"]["message"].endswith("monthly_income")
    assert by_rule["DRIFT-02"]["message"].endswith("age")  # coluna fora da lista antiga
    assert by_rule["DRIFT-02"]["severity"] == "CRITICAL"


def test_performance_alerts_compare_with_validation_not_control() -> None:
    rules = [a["rule"] for a in performance_alerts(_month_performance(0.80, 0.045), BASELINE)]
    assert rules == ["PERF-01", "PERF-04"]


def test_stable_month_raises_no_performance_alert() -> None:
    assert performance_alerts(_month_performance(0.85, 0.025), BASELINE) == []


def test_failed_step_raises_critical_ops_alert() -> None:
    runs = [_step("r1", "split", 1.0), _step("r1", "train", 0.5, "failed", "ValueError: x")]
    alerts = operations_alerts(runs)
    assert [(a["rule"], a["severity"]) for a in alerts] == [("OPS-01", "CRITICAL")]
    assert "ValueError" in alerts[0]["message"]


def test_slow_step_is_compared_with_previous_runs() -> None:
    history = [_step("r1", "drift_report", 10.0), _step("r2", "drift_report", 12.0)]
    assert operations_alerts([*history, _step("r3", "drift_report", 30.0)])[0]["rule"] == "OPS-02"
    assert operations_alerts([*history, _step("r3", "drift_report", 15.0)]) == []


def test_slow_step_ignores_short_steps_and_first_run() -> None:
    assert operations_alerts([_step("r1", "split", 0.5), _step("r2", "split", 3.0)]) == []
    assert operations_alerts([_step("r1", "drift_report", 60.0)]) == []


# --- Integração com os artefatos reais ---


def test_no_alerts_in_month_one_control(alerts: list[Alert]) -> None:
    assert not [a for a in alerts if a["month"] == 1]


def test_timeline_orders_signals_as_expected(alerts: list[Alert]) -> None:
    timeline = detection_timeline(alerts)
    assert timeline["early_signal_w3"] == 2
    assert timeline["first_performance_alert"] == 4
    assert timeline["first_critical_performance_alert"] == 5
    assert timeline["first_drift_alert"] == 5
    assert timeline["false_alarm_month_1"] is False


def test_thresholds_do_not_fire_on_control_sampling_noise(snapshot: Snapshot) -> None:
    """O controle (sem drift) oscila só por amostragem: nenhum alerta de desempenho."""
    as_drifted = [{**row, "drifted": row["control"]} for row in snapshot.performance]
    assert not [a for row in as_drifted for a in performance_alerts(row, snapshot.baseline)]


def test_drift_alert_names_the_degraded_variables(alerts: list[Alert]) -> None:
    drift = [a for a in alerts if a["category"] == "drift" and a["month"] == 6]
    assert "monthly_income" in drift[0]["message"]
    assert "revolving_utilization" in drift[0]["message"]


def test_real_ingestion_is_fully_accepted(snapshot: Snapshot) -> None:
    health = ingestion_health(snapshot.events)
    assert health["production_batches"] == 6
    assert health["ingestion_success_rate"] == 1.0
    assert health["rows_quarantined"] == 8
    assert health["rows_received"] == 35_252
    assert health["demo_conformity"] == "3/3"


def test_real_model_health_is_measured_against_validation(
    snapshot: Snapshot, alerts: list[Alert]
) -> None:
    health = build_health(snapshot, alerts)
    assert health["model"]["auc_drop"] == pytest.approx(0.0786, abs=1e-4)
    assert health["critical_alerts"] == 2  # PERF-04 nos meses 5 e 6
    assert health["pipeline"]["last_run_id"] is None


# --- Log centralizado ---


def test_event_log_is_chronological_and_merges_sources(
    snapshot: Snapshot, alerts: list[Alert]
) -> None:
    runs = [_step("r1", "split", 1.0)]
    entries = build_event_log(dataclasses.replace(snapshot, runs=runs), alerts, "2099-01-01")
    timestamps = [entry["ts"] for entry in entries]
    assert timestamps == sorted(timestamps)
    sources = {entry["source"] for entry in entries}
    assert sources == {"pipeline", "ingestion", "drift", "monitoring"}


# --- Gráficos e painel ---


def test_chart_is_svg_and_escapes_labels() -> None:
    svg = line_chart("<script>x</script>", ["M1", "M2"], {"a": [1.0, 2.0]})
    assert svg.startswith("<svg")
    assert "<script>" not in svg
    assert "polyline" in svg


def test_chart_handles_flat_series() -> None:
    svg = line_chart("flat", ["M1", "M2"], {"a": [0.5, 0.5]}, thresholds=[(0.5, "limiar")])
    assert "NaN" not in svg


def test_dashboard_is_self_contained(snapshot: Snapshot, alerts: list[Alert]) -> None:
    html = build_dashboard(snapshot, alerts, build_health(snapshot, alerts), "2026-12-14 00:00")
    assert "<!DOCTYPE html>" in html
    assert "<script" not in html
    assert "http://" not in html.replace("http://www.w3.org/2000/svg", "")
    assert html.count("<svg") == 4  # AUC, inadimplência aprovada, PSI e W3
    assert "past_due_90" in html  # matriz de vereditos com todas as variáveis


def test_dashboard_shows_pipeline_steps(snapshot: Snapshot, alerts: list[Alert]) -> None:
    with_runs = dataclasses.replace(snapshot, runs=[_step("r1", "train", 2.5)])
    html = build_dashboard(with_runs, alerts, build_health(with_runs, alerts), "agora")
    assert "Treino do baseline" in html
    assert "Nenhuma execução registrada" not in html


# --- MLflow ---


def test_flatten_numbers_skips_none_and_bool() -> None:
    flat = flatten_numbers("", {"a": {"b": 1, "c": None}, "d": True, "e": 2.5})
    assert flat == {"a.b": 1.0, "e": 2.5}


def _fake_mlflow(calls: list[tuple]) -> types.ModuleType:
    fake = types.ModuleType("mlflow")

    class _Run:
        def __enter__(self) -> "_Run":  # noqa: PYI034
            calls.append(("start_run",))
            return self

        def __exit__(self, *exc: object) -> bool:
            calls.append(("end_run",))
            return False

    fake.set_experiment = lambda name: calls.append(("experiment", name))
    fake.start_run = lambda run_name: _Run()
    fake.log_params = lambda params: calls.append(("params", params))
    fake.log_metrics = lambda metrics: calls.append(("metrics", metrics))
    fake.log_metric = lambda key, value, step: calls.append(("metric", key, step))
    fake.log_artifact = lambda path: calls.append(("artifact", Path(path).name))
    return fake


def test_mlflow_logs_params_metrics_steps_and_artifacts(
    monkeypatch: pytest.MonkeyPatch, snapshot: Snapshot, alerts: list[Alert], tmp_path: Path
) -> None:
    calls: list[tuple] = []
    monkeypatch.setitem(sys.modules, "mlflow", _fake_mlflow(calls))
    artifact = tmp_path / "dashboard.html"
    artifact.write_text("<html></html>", encoding="utf-8")
    with_runs = dataclasses.replace(snapshot, runs=[_step("r1", "train", 2.5)])

    log_to_mlflow(with_runs, build_health(with_runs, alerts), [artifact])

    metrics = next(call[1] for call in calls if call[0] == "metrics")
    assert [call[0] for call in calls][:2] == ["experiment", "start_run"]
    assert metrics["step_duration_s.train"] == 2.5
    assert ("metric", "auc.drifted", 6) in calls
    assert ("artifact", "dashboard.html") in calls
    assert calls[-1] == ("end_run",)


# --- Execução completa ---


def test_generate_writes_all_outputs(tmp_path: Path) -> None:
    health = generate(out_dir=tmp_path, track=False)
    names = {p.name for p in tmp_path.iterdir()}
    assert names == {"dashboard.html", "alerts.json", "pipeline_log.jsonl", "saude_pipeline.md"}
    log_lines = (tmp_path / "pipeline_log.jsonl").read_text(encoding="utf-8").splitlines()
    expected = (
        len(load_batch_events(VALIDATION_DIR))
        + 6
        + len(load_records(RUN_LOG_FILE))
        + health["total_alerts"]
    )
    assert len(log_lines) == expected
