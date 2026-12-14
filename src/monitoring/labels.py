"""Rótulos em português exibidos no painel e nos relatórios.

Os identificadores no código e nos arquivos JSON ficam em inglês; a interface usa
estes rótulos.
"""

from collections.abc import Mapping

SEVERITY_LABELS = {"CRITICAL": "CRÍTICO", "WARNING": "ALERTA"}

CATEGORY_LABELS = {
    "operations": "operação",
    "data": "dados",
    "drift": "drift",
    "performance": "desempenho",
}

BATCH_KIND_LABELS = {"production": "produção", "demo": "demonstração", "curation": "curadoria"}

STEP_STATUS_LABELS = {"success": "sucesso", "failed": "falha"}

STEP_LABELS = {
    "split": "Split Referência / Produção",
    "contract_export": "Exportação do contrato",
    "curation": "Saneamento pelo contrato",
    "train": "Treino do baseline",
    "contract_demos": "Cenários do contrato",
    "drift_simulation": "Simulação de drift",
    "predictions": "Predições mensais",
    "drift_report": "Relatórios Evidently",
    "drift_summary": "Painel de drift",
}


def label(mapping: Mapping[str, str], key: str | None) -> str:
    """Rótulo em português; devolve a própria chave quando não há tradução."""
    if key is None:
        return "—"
    return mapping.get(key, key)
