"""Regras de alerta da observabilidade (Etapa 3).

Três categorias, cada uma ligada a uma etapa do projeto:

- dados (Etapa 1): lote bloqueado, quarentena acima do normal, aviso W3 crescendo;
- drift (Etapa 2): variável com PSI moderado ou significativo e KS significativo;
- desempenho (Etapa 2): queda de AUC e aumento da inadimplência aprovada (controle x drift).

Severidades: CRITICA (ação imediata) e ALERTA (investigar). Um alerta por regra e mês,
listando as variáveis afetadas, para que o painel não vire ruído.
"""

from typing import Literal, TypedDict

from src.monitoring.collect import BatchEvent, PredictionRow, Snapshot
from src.monitoring.thresholds import (
    APPROVED_DEFAULT_INCREASE_WARN,
    AUC_DROP_CRITICAL,
    AUC_DROP_WARN,
    KS_ALPHA,
    PSI_MODERATE,
    PSI_SIGNIFICANT,
    QUARANTINE_WARN_RATE,
    W3_SHARE_WARN,
)

MONITORED = ("monthly_income", "revolving_utilization", "debt_ratio", "score")
Severity = Literal["CRITICA", "ALERTA"]
Category = Literal["dados", "drift", "desempenho"]


class Alert(TypedDict):
    regra: str
    severidade: Severity
    categoria: Category
    mes: int | None
    lote: str | None
    mensagem: str


def drift_level(psi: float, ks_p_value: float) -> str:
    """Mesmo veredito do painel da Etapa 2: KS diz se mudou; PSI diz quanto."""
    if ks_p_value >= KS_ALPHA:
        return "estável"
    if psi < PSI_MODERATE:
        return "leve"
    return "SIGNIFICATIVO" if psi >= PSI_SIGNIFICANT else "MODERADO"


def _alert(
    regra: str,
    severidade: Severity,
    categoria: Category,
    mensagem: str,
    mes: int | None = None,
    lote: str | None = None,
) -> Alert:
    return Alert(
        regra=regra,
        severidade=severidade,
        categoria=categoria,
        mes=mes,
        lote=lote,
        mensagem=mensagem,
    )


def batch_alerts(event: BatchEvent) -> list[Alert]:
    """Alertas de qualidade de dados de um lote de produção (cenários demo não contam)."""
    if event["tipo"] != "producao":
        return []
    alerts = []
    if event["status"] == "BLOCKED":
        alerts.append(_blocked_alert(event))
    if event["taxa_quarentena"] > QUARANTINE_WARN_RATE:
        alerts.append(_quarantine_alert(event))
    w3_share = event["avisos"].get("W3", 0) / event["registros"]
    if w3_share >= W3_SHARE_WARN:
        alerts.append(_w3_alert(event, w3_share))
    return alerts


def _blocked_alert(event: BatchEvent) -> Alert:
    return _alert(
        "DQ-01",
        "CRITICA",
        "dados",
        f"Lote bloqueado pelo contrato: {event['motivo']}",
        mes=event["mes"],
        lote=event["lote"],
    )


def _quarantine_alert(event: BatchEvent) -> Alert:
    rate = event["taxa_quarentena"]
    return _alert(
        "DQ-02",
        "ALERTA",
        "dados",
        f"Quarentena de {rate:.2%} acima de {QUARANTINE_WARN_RATE:.1%}",
        mes=event["mes"],
        lote=event["lote"],
    )


def _w3_alert(event: BatchEvent, share: float) -> Alert:
    return _alert(
        "DQ-03",
        "ALERTA",
        "dados",
        f"Aviso W3 (uso de rotativo acima do limite) em {share:.1%} do lote — sinal precoce",
        mes=event["mes"],
        lote=event["lote"],
    )


def drift_alerts(month: dict) -> list[Alert]:
    """Alertas de drift de um mês, agrupados por severidade."""
    levels = {col: drift_level(month["psi"][col], month["ks"][col]) for col in MONITORED}
    moderate = [col for col, level in levels.items() if level == "MODERADO"]
    significant = [col for col, level in levels.items() if level == "SIGNIFICATIVO"]
    alerts = []
    if moderate:
        alerts.append(_drift_alert(month, "DRIFT-01", "ALERTA", "moderado", moderate))
    if significant:
        alerts.append(_drift_alert(month, "DRIFT-02", "CRITICA", "significativo", significant))
    return alerts


def _drift_alert(
    month: dict, regra: str, severidade: Severity, nivel: str, columns: list[str]
) -> Alert:
    return _alert(
        regra,
        severidade,
        "drift",
        f"Drift {nivel} nas variáveis: {', '.join(columns)}",
        mes=month["month"],
    )


def performance_alerts(row: PredictionRow) -> list[Alert]:
    """Queda de desempenho do modelo com drift, comparada ao controle do mesmo mês."""
    alerts = []
    auc_drop = row["auc"][0] - row["auc"][1]
    if auc_drop >= AUC_DROP_CRITICAL:
        alerts.append(_auc_alert(row, "PERF-02", "CRITICA", auc_drop))
    elif auc_drop >= AUC_DROP_WARN:
        alerts.append(_auc_alert(row, "PERF-01", "ALERTA", auc_drop))
    default_before, default_after = row["inadimplencia_aprovados"]
    if default_after - default_before >= APPROVED_DEFAULT_INCREASE_WARN:
        alerts.append(_default_alert(row, default_before, default_after))
    return alerts


def _auc_alert(row: PredictionRow, regra: str, severidade: Severity, drop: float) -> Alert:
    return _alert(
        regra,
        severidade,
        "desempenho",
        f"AUC caiu {drop:.3f} em relação ao controle ({row['auc'][0]:.3f} → {row['auc'][1]:.3f})",
        mes=row["mes"],
    )


def _default_alert(row: PredictionRow, before: float, after: float) -> Alert:
    return _alert(
        "PERF-03",
        "ALERTA",
        "desempenho",
        f"Inadimplência da carteira aprovada subiu de {before:.2%} para {after:.2%}",
        mes=row["mes"],
    )


def evaluate_alerts(snapshot: Snapshot) -> list[Alert]:
    """Todos os alertas do pipeline, na ordem de mês e de categoria."""
    alerts: list[Alert] = []
    for event in snapshot.events:
        alerts.extend(batch_alerts(event))
    for month in snapshot.months:
        alerts.extend(drift_alerts(month))
    for row in snapshot.predictions:
        alerts.extend(performance_alerts(row))
    return sorted(alerts, key=lambda alert: (alert["mes"] or 0, alert["categoria"]))
