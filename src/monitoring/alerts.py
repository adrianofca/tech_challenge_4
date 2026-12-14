"""Regras de alerta da observabilidade (Etapa 3).

Quatro categorias:

- operations: etapa do pipeline com falha ou lenta (log de execução);
- data (Etapa 1): lote bloqueado, quarentena acima do normal, aviso W3 crescendo;
- drift (Etapa 2): variável com veredito MODERADO ou SIGNIFICATIVO (src/drift/stats.py);
- performance: queda de AUC e aumento da inadimplência aprovada em relação à
  VALIDAÇÃO do modelo. Em produção não existe controle sem drift, então a linha de
  base é a que o modelo tinha quando foi aprovado.

Severidades: CRITICAL (ação imediata) e WARNING (investigar). Um alerta por regra e
mês, listando as variáveis afetadas, para que o painel não vire ruído.
"""

from statistics import median
from typing import Literal, TypedDict

from src.drift.predictions import MonthPerformance
from src.drift.stats import severity
from src.model.metrics import CreditMetrics
from src.monitoring.collect import BatchEvent, DriftMonth, Snapshot
from src.monitoring.labels import STEP_LABELS, label
from src.monitoring.runlog import StepRecord
from src.monitoring.thresholds import (
    APPROVED_DEFAULT_INCREASE_CRITICAL,
    APPROVED_DEFAULT_INCREASE_WARN,
    AUC_DROP_CRITICAL,
    AUC_DROP_WARN,
    QUARANTINE_WARN_RATE,
    SLOW_STEP_FACTOR,
    SLOW_STEP_MIN_SECONDS,
    W3_SHARE_WARN,
)

Severity = Literal["CRITICAL", "WARNING"]
Category = Literal["operations", "data", "drift", "performance"]
CATEGORY_ORDER: tuple[Category, ...] = ("operations", "data", "drift", "performance")


class Alert(TypedDict):
    rule: str
    severity: Severity
    category: Category
    month: int | None
    batch_id: str | None
    message: str


def make_alert(
    rule: str,
    level: Severity,
    category: Category,
    message: str,
    month: int | None = None,
    batch_id: str | None = None,
) -> Alert:
    return Alert(
        rule=rule,
        severity=level,
        category=category,
        month=month,
        batch_id=batch_id,
        message=message,
    )


def grade(value: float, warn: float, critical: float) -> Severity | None:
    """Severidade de um desvio: None abaixo do limiar de alerta."""
    if value >= critical:
        return "CRITICAL"
    return "WARNING" if value >= warn else None


# --- Dados (Etapa 1) ---


def batch_alerts(event: BatchEvent) -> list[Alert]:
    """Alertas de qualidade de dados de um lote de produção (cenários demo não contam)."""
    if event["kind"] != "production":
        return []
    month, batch_id = event["month"], event["batch_id"]
    alerts = []
    if event["status"] == "BLOCKED":
        message = f"Lote bloqueado pelo contrato: {event['reason']}"
        alerts.append(make_alert("DQ-01", "CRITICAL", "data", message, month, batch_id))
    if event["failure_rate"] > QUARANTINE_WARN_RATE:
        message = f"Quarentena de {event['failure_rate']:.2%} acima de {QUARANTINE_WARN_RATE:.1%}"
        alerts.append(make_alert("DQ-02", "WARNING", "data", message, month, batch_id))
    w3_share = event["warnings"].get("W3", 0) / event["n_rows"]
    if w3_share >= W3_SHARE_WARN:
        message = f"Aviso W3 (rotativo acima de 100%) em {w3_share:.1%} do lote — sinal precoce"
        alerts.append(make_alert("DQ-03", "WARNING", "data", message, month, batch_id))
    return alerts


# --- Drift (Etapa 2) ---


def drift_alerts(month: DriftMonth) -> list[Alert]:
    """Alertas de drift de um mês, para TODAS as variáveis monitoradas, por severidade."""
    levels = {col: severity(psi, month["ks"][col]) for col, psi in month["psi"].items()}
    rules = (("MODERADO", "DRIFT-01", "WARNING"), ("SIGNIFICATIVO", "DRIFT-02", "CRITICAL"))
    alerts = []
    for verdict, rule, level in rules:
        columns = [col for col, col_level in levels.items() if col_level == verdict]
        if columns:
            message = f"Drift {verdict.lower()} nas variáveis: {', '.join(columns)}"
            alerts.append(make_alert(rule, level, "drift", message, month["month"]))
    return alerts


# --- Desempenho (comparado à validação do modelo) ---


def _auc_alert(month: int, baseline: CreditMetrics, current: CreditMetrics) -> Alert | None:
    drop = baseline["auc"] - current["auc"]
    level = grade(drop, AUC_DROP_WARN, AUC_DROP_CRITICAL)
    if level is None:
        return None
    rule = "PERF-02" if level == "CRITICAL" else "PERF-01"
    message = (
        f"AUC caiu {drop:.3f} em relação à validação ({baseline['auc']:.3f} → {current['auc']:.3f})"
    )
    return make_alert(rule, level, "performance", message, month)


def _approved_default_alert(
    month: int, baseline: CreditMetrics, current: CreditMetrics
) -> Alert | None:
    before, after = baseline["approved_default_rate"], current["approved_default_rate"]
    level = grade(
        after - before, APPROVED_DEFAULT_INCREASE_WARN, APPROVED_DEFAULT_INCREASE_CRITICAL
    )
    if level is None:
        return None
    rule = "PERF-04" if level == "CRITICAL" else "PERF-03"
    message = (
        f"Inadimplência da carteira aprovada subiu {(after - before) * 100:.2f} p.p. "
        f"({before:.2%} → {after:.2%})"
    )
    return make_alert(rule, level, "performance", message, month)


def performance_alerts(performance: MonthPerformance, baseline: CreditMetrics) -> list[Alert]:
    """Queda de AUC e aumento da inadimplência aprovada em relação à validação."""
    month, current = performance["month"], performance["drifted"]
    candidates = (
        _auc_alert(month, baseline, current),
        _approved_default_alert(month, baseline, current),
    )
    return [alert for alert in candidates if alert]


# --- Operação (log de execução do pipeline) ---


def latest_run(runs: list[StepRecord]) -> list[StepRecord]:
    """Registros da execução mais recente do pipeline."""
    if not runs:
        return []
    run_id = runs[-1]["run_id"]
    return [record for record in runs if record["run_id"] == run_id]


def _typical_duration(runs: list[StepRecord], step: str, run_id: str) -> float | None:
    """Mediana da duração da etapa nas execuções anteriores bem-sucedidas."""
    history = [
        record["duration_s"]
        for record in runs
        if record["step"] == step and record["run_id"] != run_id and record["status"] == "success"
    ]
    return median(history) if history else None


def _slow_step_alert(record: StepRecord, typical: float | None) -> Alert | None:
    if typical is None or record["duration_s"] < SLOW_STEP_MIN_SECONDS:
        return None
    if record["duration_s"] < SLOW_STEP_FACTOR * typical:
        return None
    message = (
        f"Etapa '{label(STEP_LABELS, record['step'])}' levou {record['duration_s']:.1f} s "
        f"(mediana anterior {typical:.1f} s)"
    )
    return make_alert("OPS-02", "WARNING", "operations", message)


def _failed_step_alert(record: StepRecord) -> Alert:
    message = (
        f"Etapa '{label(STEP_LABELS, record['step'])}' falhou ({record['error']}); "
        "as etapas seguintes não foram executadas"
    )
    return make_alert("OPS-01", "CRITICAL", "operations", message)


def operations_alerts(runs: list[StepRecord]) -> list[Alert]:
    """Falhas (OPS-01) e lentidão (OPS-02) na execução mais recente do pipeline."""
    alerts = []
    for record in latest_run(runs):
        if record["status"] == "failed":
            alerts.append(_failed_step_alert(record))
            continue
        slow = _slow_step_alert(record, _typical_duration(runs, record["step"], record["run_id"]))
        if slow:
            alerts.append(slow)
    return alerts


def _sort_key(alert: Alert) -> tuple[int, int]:
    return alert["month"] or 0, CATEGORY_ORDER.index(alert["category"])


def evaluate_alerts(snapshot: Snapshot) -> list[Alert]:
    """Todos os alertas: operação primeiro, depois por mês e categoria."""
    alerts = operations_alerts(snapshot.runs)
    for event in snapshot.events:
        alerts.extend(batch_alerts(event))
    for month in snapshot.drift_months:
        alerts.extend(drift_alerts(month))
    for performance in snapshot.performance:
        alerts.extend(performance_alerts(performance, snapshot.baseline))
    return sorted(alerts, key=_sort_key)
