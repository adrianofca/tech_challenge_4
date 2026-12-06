"""Detecção de drift com o Evidently AI, mês a mês (Referência x Produção).

Para cada mês executa, uma única vez:
- DataDriftPreset com PSI por quantis (teste registrado em src/drift/stats.py);
- DataDriftPreset com KS (teste de hipótese).
Os valores vão para reports/drift/drift_metrics.json (consumido pelo painel e pela
observabilidade da Etapa 3). HTMLs interativos são salvos para os meses de HTML_EXPORTS,
incluindo o relatório de classificação (controle x drift, mesmos clientes) do último mês.

Uso:
    uv run python -m src.drift.report
"""

import json
import logging
from datetime import UTC, datetime

import pandas as pd
from evidently import BinaryClassification, DataDefinition, Dataset, Report
from evidently.core.report import Snapshot
from evidently.presets import ClassificationPreset, DataDriftPreset

from src.config import (
    CONTROL_SCORED_FILE,
    FEATURES,
    PRODUCTION_SCORED_FILE,
    REFERENCE_SCORED_FILE,
    REPORTS_DIR,
    TARGET,
)
from src.drift.simulate import MONTH_COLUMN, N_MONTHS, month_intensity
from src.drift.stats import PSI_QUANTILE_METHOD

logger = logging.getLogger(__name__)

DRIFT_REPORTS_DIR = REPORTS_DIR / "drift"
METRICS_FILE = DRIFT_REPORTS_DIR / "drift_metrics.json"
MONITORED_COLUMNS = [*FEATURES, "score"]
STAT_TESTS = {"psi": PSI_QUANTILE_METHOD, "ks": "ks"}
# Mês 1 (sem drift) mostra a ausência de alarme falso; o último mês mostra a degradação.
HTML_EXPORTS = {1: ("psi",), N_MONTHS: ("psi", "ks", "classification")}


def to_dataset(df: pd.DataFrame) -> Dataset:
    """Formato do Evidently: features numéricas + definição da classificação binária."""
    definition = DataDefinition(
        numerical_columns=MONITORED_COLUMNS,
        classification=[
            BinaryClassification(
                target=TARGET, prediction_labels="prediction", prediction_probas="score"
            )
        ],
    )
    return Dataset.from_pandas(df[[*MONITORED_COLUMNS, TARGET, "prediction"]], definition)


def run_drift_report(reference: Dataset, production: Dataset, method: str) -> Snapshot:
    """DataDriftPreset aplicando o mesmo teste estatístico a todas as colunas monitoradas."""
    report = Report([DataDriftPreset(columns=MONITORED_COLUMNS, method=method)])
    return report.run(current_data=production, reference_data=reference)


def run_classification_report(control: Dataset, production: Dataset) -> Snapshot:
    """Desempenho do modelo: controle (sem drift) como referência, mesmos clientes."""
    return Report([ClassificationPreset()]).run(current_data=production, reference_data=control)


def drift_values(snapshot: Snapshot) -> dict[str, float]:
    """Valor do teste por coluna (métricas ValueDrift), validando a estrutura do snapshot."""
    values = {
        metric["config"].get("column"): float(metric["value"])
        for metric in snapshot.dict().get("metrics", [])
        if str(metric.get("config", {}).get("type", "")).endswith("ValueDrift")
    }
    missing = set(MONITORED_COLUMNS) - set(values)
    if missing:
        raise ValueError(f"Snapshot do Evidently sem ValueDrift para: {sorted(missing)}")
    return values


def _save_html(snapshot: Snapshot, month: int, kind: str) -> None:
    output = DRIFT_REPORTS_DIR / f"drift_M{month}_{kind}.html"
    snapshot.save_html(str(output))
    logger.info("HTML salvo em %s", output)


def analyze_month(reference: Dataset, month: int, scored: dict[str, pd.DataFrame]) -> dict:
    """Executa os testes do mês e salva os HTMLs previstos em HTML_EXPORTS."""
    production = to_dataset(scored["drifted"][scored["drifted"][MONTH_COLUMN] == month])
    exports = HTML_EXPORTS.get(month, ())
    result = {"month": month, "intensity": month_intensity(month)}
    for name, method in STAT_TESTS.items():
        snapshot = run_drift_report(reference, production, method)
        result[name] = drift_values(snapshot)
        if name in exports:
            _save_html(snapshot, month, name)
    if "classification" in exports:
        control = to_dataset(scored["control"][scored["control"][MONTH_COLUMN] == month])
        _save_html(run_classification_report(control, production), month, "classification")
    return result


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    scored = {
        "drifted": pd.read_csv(PRODUCTION_SCORED_FILE),
        "control": pd.read_csv(CONTROL_SCORED_FILE),
    }
    reference = to_dataset(pd.read_csv(REFERENCE_SCORED_FILE))
    DRIFT_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    months = [analyze_month(reference, month, scored) for month in range(1, N_MONTHS + 1)]
    document = {"generated_at": datetime.now(UTC).isoformat(), "months": months}
    METRICS_FILE.write_text(json.dumps(document, indent=2), encoding="utf-8")
    logger.info("Métricas de drift salvas em %s", METRICS_FILE)


if __name__ == "__main__":
    main()
