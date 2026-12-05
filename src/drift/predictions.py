"""Geração de predições do modelo baseline nas bases de Referência e Produção.

Três bases são pontuadas:
- Referência (reference_clean): base de comparação do monitoramento de drift.
- Produção sem drift (production_clean): grupo de CONTROLE — mesmo período, sem alteração.
- Produção com drift (production_drifted): o "futuro" simulado.

Comparar controle x drift isola o efeito do drift: a única diferença entre as duas
bases são as alterações feitas em src/drift/simulate.py.

Uso:
    uv run python -m src.drift.predictions
"""

import logging
from pathlib import Path

import pandas as pd
from xgboost import XGBClassifier

from src.config import (
    PRODUCTION_CLEAN_FILE,
    PRODUCTION_DRIFTED_FILE,
    PRODUCTION_SCORED_FILE,
    REFERENCE_CLEAN_FILE,
    REFERENCE_SCORED_FILE,
    REPORTS_DIR,
    TARGET,
)
from src.model.metrics import credit_metrics
from src.model.predict import load_model, predict
from src.reporting.markdown import md_table

logger = logging.getLogger(__name__)

REPORT_FILE = REPORTS_DIR / "drift" / "predictions.md"


def score_file(source: Path, model: XGBClassifier, metadata: dict) -> pd.DataFrame:
    """Lê uma base e devolve com as colunas score, prediction e decision."""
    return predict(pd.read_csv(source), model, metadata)


def summarize(name: str, scored: pd.DataFrame, threshold: float) -> dict[str, object]:
    """Distribuição das predições + desempenho (possível porque temos o rótulo)."""
    metrics = credit_metrics(scored[TARGET], scored["score"].to_numpy(), threshold)
    return {
        "base": name,
        "registros": len(scored),
        "score_médio": round(float(scored["score"].mean()), 4),
        "aprovação": f"{metrics['approval_rate']:.2%}",
        "inadimplência_real": f"{metrics['default_rate']:.2%}",
        "auc": metrics["auc"],
        "ks": metrics["ks"],
        "precision": metrics["precision"],
        "recall": metrics["recall"],
    }


def build_report(rows: list[dict[str, object]]) -> str:
    return "\n".join(
        [
            "# Predições — Referência x Produção",
            "",
            "> Gerado por `src/drift/predictions.py`.",
            "",
            md_table(rows),
            "",
            "- **Referência** inclui os dados de treino: suas métricas são otimistas e servem",
            "  apenas como base de distribuição, não de desempenho.",
            "- **Controle x drift**: mesmos clientes e rótulos; a diferença vem só do drift.",
            "",
        ]
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    model, metadata = load_model()
    threshold = metadata["decision_threshold"]

    reference = score_file(REFERENCE_CLEAN_FILE, model, metadata)
    control = score_file(PRODUCTION_CLEAN_FILE, model, metadata)
    drifted = score_file(PRODUCTION_DRIFTED_FILE, model, metadata)
    reference.to_csv(REFERENCE_SCORED_FILE, index=False)
    drifted.to_csv(PRODUCTION_SCORED_FILE, index=False)

    rows = [
        summarize("Referência", reference, threshold),
        summarize("Produção sem drift (controle)", control, threshold),
        summarize("Produção com drift", drifted, threshold),
    ]
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(build_report(rows), encoding="utf-8")
    print(md_table(rows))
    logger.info("Relatório salvo em %s", REPORT_FILE)


if __name__ == "__main__":
    main()