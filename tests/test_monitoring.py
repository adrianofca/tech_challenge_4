"""Testes da Etapa 3: coleta, regras de alerta, métricas de saúde, painel e MLflow.

Os testes de integração usam os artefatos reais de reports/ (Etapas 1 e 2), então
rodam sem os dados brutos nem as bibliotecas de ML.
"""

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
    drift_level,
    evaluate_alerts,
    performance_alerts,
)
from src.monitoring.charts import line_chart
from src.monitoring.collect import (
    Snapshot,
    batch_type,
    collect_snapshot,
    load_batch_events,
    parse_pair,
    parse_predictions,
)
from src.monitoring.dashboard import build_dashboard
from src.monitoring.health import build_health, detection_timeline, ingestion_health
from src.monitoring.run import generate
from src.monitoring.tracking import flatten_numbers, log_to_mlflow

VALIDATION_DIR = REPORTS_DIR / "validation"


@pytest.fixture(scope="module")
def snapshot() -> Snapshot:
    return collect_snapshot(REPORTS_DIR, MODELS_DIR)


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


# --- Coleta ---


def test_parse_pair_handles_percentages_and_decimals() -> None:
    assert parse_pair("75.44% → 65.93%") == pytest.approx((0.7544, 0.6593))
    assert parse_pair("0.862 → 0.782") == (0.862, 0.782)


def test_batch_type_separates_demo_curation_and_production() -> None:
    assert batch_type("demo_B_lote_legado") == "demo"
    assert batch_type("production_curation") == "curadoria"
    assert batch_type("production_M3") == "producao"


def test_real_predictions_table_has_six_months() -> None:
    rows = parse_predictions(REPORTS_DIR / "drift" / "predictions.md")
    assert [row["mes"] for row in rows] == [1, 2, 3, 4, 5, 6]
    assert rows[-1]["auc"] == (0.862, 0.782)


def test_load_batch_events_reads_month_from_name(tmp_path: Path) -> None:
    _write_batch(tmp_path, _batch("production_M4"))
    _write_batch(tmp_path, _batch("demo_A_erros_injetados"))
    events = {e["lote"]: e for e in load_batch_events(tmp_path)}
    assert events["production_M4"]["mes"] == 4
    assert events["demo_A_erros_injetados"]["mes"] is None


# --- Regras de alerta ---


@pytest.mark.parametrize(
    ("psi", "ks_p", "level"),
    [
        (0.05, 0.6, "estável"),
        (0.05, 0.01, "leve"),
        (0.15, 0.01, "MODERADO"),
        (0.30, 0.01, "SIGNIFICATIVO"),
    ],
)
def test_drift_level_matches_stage_2_verdict(psi: float, ks_p: float, level: str) -> None:
    assert drift_level(psi, ks_p) == level


def test_blocked_production_batch_is_critical(tmp_path: Path) -> None:
    _write_batch(
        tmp_path,
        _batch(
            "production_M9",
            status="BLOCKED",
            reason="B2: 19.8% de registros inválidos",
            n_rows=1000,
            n_valid=0,
            n_quarantined=198,
            failure_rate=0.198,
        ),
    )
    event = load_batch_events(tmp_path)[0]
    alerts = batch_alerts(event)
    assert [a["regra"] for a in alerts] == ["DQ-01", "DQ-02"]
    assert alerts[0]["severidade"] == "CRITICA"


def test_demo_batch_never_raises_alerts(tmp_path: Path) -> None:
    _write_batch(
        tmp_path,
        _batch(
            "demo_B_lote_legado",
            status="BLOCKED",
            reason="B2",
            n_rows=1000,
            n_quarantined=198,
            failure_rate=0.198,
        ),
    )
    assert batch_alerts(load_batch_events(tmp_path)[0]) == []


def test_drift_alerts_group_by_severity() -> None:
    month = {
        "month": 7,
        "psi": {
            "monthly_income": 0.17,
            "revolving_utilization": 0.30,
            "debt_ratio": 0.02,
            "score": 0.01,
        },
        "ks": {
            "monthly_income": 0.0,
            "revolving_utilization": 0.0,
            "debt_ratio": 0.5,
            "score": 0.5,
        },
    }
    by_rule = {a["regra"]: a for a in drift_alerts(month)}
    assert by_rule["DRIFT-01"]["mensagem"].endswith("monthly_income")
    assert "revolving_utilization" in by_rule["DRIFT-02"]["mensagem"]
    assert by_rule["DRIFT-02"]["severidade"] == "CRITICA"


def test_performance_alerts_use_control_as_baseline() -> None:
    row = {
        "mes": 3,
        "auc": (0.90, 0.78),
        "ks": (0.6, 0.5),
        "aprovacao": (0.75, 0.7),
        "inadimplencia_aprovados": (0.02, 0.035),
    }
    rules = [a["regra"] for a in performance_alerts(row)]
    assert rules == ["PERF-02", "PERF-03"]


# --- Integração com os artefatos reais ---


def test_no_alerts_in_month_one_control(alerts: list[Alert]) -> None:
    assert not [a for a in alerts if a["mes"] == 1]


def test_timeline_orders_signals_as_expected(alerts: list[Alert]) -> None:
    timeline = detection_timeline(alerts)
    assert timeline["sinal_precoce_W3"] == 2
    assert timeline["alerta_de_desempenho"] == 4
    assert timeline["alerta_de_drift"] == 5
    assert timeline["alarme_falso_no_mes_1"] is False


def test_drift_alert_names_the_degraded_variables(alerts: list[Alert]) -> None:
    drift = [a for a in alerts if a["categoria"] == "drift" and a["mes"] == 6]
    assert drift
    assert "monthly_income" in drift[0]["mensagem"]
    assert "revolving_utilization" in drift[0]["mensagem"]


def test_real_ingestion_is_fully_accepted(snapshot: Snapshot) -> None:
    health = ingestion_health(snapshot.events)
    assert health["lotes_producao"] == 6
    assert health["taxa_sucesso_ingestao"] == 1.0
    assert health["registros_quarentena"] == 8
    assert health["registros_recebidos"] == 35_252
    assert health["cenarios_demo_conformes"] == "3/3"


def test_real_build_health_has_no_critical_alerts(snapshot: Snapshot, alerts: list[Alert]) -> None:
    health = build_health(snapshot, alerts)
    assert health["alertas_criticos"] == 0
    assert health["modelo"]["queda_auc"] == pytest.approx(0.08)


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
    health = build_health(snapshot, alerts)
    html = build_dashboard(snapshot, alerts, health, "2026-12-11 00:00 UTC")
    assert "<!DOCTYPE html>" in html
    assert "<script" not in html
    assert "http://" not in html.replace("http://www.w3.org/2000/svg", "")
    assert html.count("<svg") == 4  # PSI, AUC, inadimplência e W3


# --- MLflow ---


def test_flatten_numbers_skips_none_and_bool() -> None:
    flat = flatten_numbers("", {"a": {"b": 1, "c": None}, "d": True, "e": 2.5})
    assert flat == {"a.b": 1.0, "e": 2.5}


def test_mlflow_skipped_without_dependency(
    monkeypatch: pytest.MonkeyPatch, snapshot: Snapshot, alerts: list[Alert]
) -> None:
    monkeypatch.setitem(sys.modules, "mlflow", None)  # força ImportError
    health = build_health(snapshot, alerts)
    assert log_to_mlflow(snapshot, health, []) is False


def test_mlflow_logs_params_metrics_and_artifacts(
    monkeypatch: pytest.MonkeyPatch,
    snapshot: Snapshot,
    alerts: list[Alert],
    tmp_path: Path,
) -> None:
    calls: list[tuple] = []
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
    monkeypatch.setitem(sys.modules, "mlflow", fake)

    artifact = tmp_path / "dashboard.html"
    artifact.write_text("<html></html>", encoding="utf-8")
    health = build_health(snapshot, alerts)
    assert log_to_mlflow(snapshot, health, [artifact]) is True

    kinds = [call[0] for call in calls]
    assert kinds[:2] == ["experiment", "start_run"]
    assert ("artifact", "dashboard.html") in calls
    assert ("metric", "auc_drift", 6) in calls
    assert kinds[-1] == "end_run"


# --- Execução completa ---


def test_generate_writes_all_outputs(tmp_path: Path) -> None:
    health = generate(out_dir=tmp_path, track=False)
    names = {p.name for p in tmp_path.iterdir()}
    assert {"dashboard.html", "alerts.json", "pipeline_log.jsonl", "saude_pipeline.md"} <= names
    assert health["alertas_criticos"] == 0
    log_lines = (tmp_path / "pipeline_log.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(log_lines) == len(load_batch_events(VALIDATION_DIR)) + 6
