"""Métricas de saúde do pipeline e linha do tempo de detecção (Etapa 3).

Responde a três perguntas, na ordem em que a operação as faria:
1. A ingestão está funcionando? (lotes aceitos, registros em quarentena)
2. O drift foi detectado, e quando? (primeiro mês com alerta de cada categoria)
3. O modelo continua decidindo bem? (AUC e inadimplência aprovada, controle x drift)

Os cenários de demonstração (demo_*) não entram nas métricas de produção: são testes
de contrato com resultado esperado conhecido. Eles só entram na conformidade.
"""

from typing import Any

from src.monitoring.alerts import Alert
from src.monitoring.collect import BatchEvent, Snapshot

EXPECTED_DEMO_STATUS = {
    "demo_A_erros_injetados": "APPROVED_WITH_QUARANTINE",
    "demo_B_lote_legado": "BLOCKED",
    "demo_C_quebra_schema": "BLOCKED",
}


def ingestion_health(events: list[BatchEvent]) -> dict[str, Any]:
    """Saúde da ingestão de produção: lotes aceitos e registros em quarentena."""
    production = [event for event in events if event["tipo"] == "producao"]
    accepted = [event for event in production if event["status"] != "BLOCKED"]
    received = sum(event["registros"] for event in production)
    quarantined = sum(event["quarentena"] for event in production)
    return {
        "lotes_producao": len(production),
        "lotes_aceitos": len(accepted),
        "lotes_bloqueados": len(production) - len(accepted),
        "taxa_sucesso_ingestao": _ratio(len(accepted), len(production)),
        "registros_recebidos": received,
        "registros_quarentena": quarantined,
        "taxa_quarentena": _ratio(quarantined, received, digits=6),
        "cenarios_demo_conformes": demo_conformity(events),
    }


def demo_conformity(events: list[BatchEvent]) -> str:
    """Quantos cenários de demonstração tiveram o resultado esperado pelo contrato."""
    demos = [event for event in events if event["tipo"] == "demo"]
    conforming = [
        event for event in demos if EXPECTED_DEMO_STATUS.get(event["lote"]) == event["status"]
    ]
    return f"{len(conforming)}/{len(demos)}"


def _ratio(part: int, whole: int, digits: int = 4) -> float:
    return round(part / whole, digits) if whole else 0.0


def first_month(alerts: list[Alert], categories: set[str]) -> int | None:
    """Primeiro mês com algum alerta das categorias indicadas."""
    months = [a["mes"] for a in alerts if a["categoria"] in categories and a["mes"]]
    return min(months) if months else None


def detection_timeline(alerts: list[Alert]) -> dict[str, Any]:
    """Mês do primeiro sinal de cada tipo, para comparar a antecedência da detecção."""
    w3_months = [a["mes"] for a in alerts if a["regra"] == "DQ-03" and a["mes"]]
    return {
        "sinal_precoce_W3": min(w3_months) if w3_months else None,
        "alerta_de_desempenho": first_month(alerts, {"desempenho"}),
        "alerta_de_drift": first_month(alerts, {"drift"}),
        "alarme_falso_no_mes_1": any(a["mes"] == 1 for a in alerts),
    }


def model_health(snapshot: Snapshot) -> dict[str, Any]:
    """Desempenho no último mês: controle (sem drift) x produção com drift."""
    last = snapshot.predictions[-1]
    auc_before, auc_after = last["auc"]
    default_before, default_after = last["inadimplencia_aprovados"]
    return {
        "mes": last["mes"],
        "auc_controle": auc_before,
        "auc_drift": auc_after,
        "queda_auc": round(auc_before - auc_after, 3),
        "inadimplencia_aprovados_controle": round(default_before, 4),
        "inadimplencia_aprovados_drift": round(default_after, 4),
        "versao_modelo": snapshot.model["model_version"],
        "limiar_de_decisao": snapshot.model["decision_threshold"],
    }


def build_health(snapshot: Snapshot, alerts: list[Alert]) -> dict[str, Any]:
    """Conjunto completo de métricas de saúde usado pelo painel e pelo MLflow."""
    return {
        "ingestao": ingestion_health(snapshot.events),
        "deteccao": detection_timeline(alerts),
        "modelo": model_health(snapshot),
        "alertas_criticos": sum(a["severidade"] == "CRITICA" for a in alerts),
        "alertas_totais": len(alerts),
    }
