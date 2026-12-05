"""Relatórios de Data Drift com o Evidently AI (Referência x Produção).

Compara a distribuição de cada feature (e do score do modelo) entre as bases,
usando dois testes estatísticos:
- PSI (Population Stability Index): magnitude da mudança; drift se PSI >= 0,1.
- KS (Kolmogorov-Smirnov): teste de hipótese; drift se p-valor < 0,05.

Gera um HTML interativo por teste em reports/drift/.

Uso:
    uv run python -m src.drift.report
"""

import logging

import pandas as pd
from evidently import DataDefinition, Dataset, Report
from evidently.core.report import Snapshot
from evidently.presets import DataDriftPreset

from src.config import FEATURES, PRODUCTION_SCORED_FILE, REFERENCE_SCORED_FILE, REPORTS_DIR

logger = logging.getLogger(__name__)

DRIFT_REPORTS_DIR = REPORTS_DIR / "drift"
MONITORED_COLUMNS = [*FEATURES, "score"]
STAT_TESTS = ["psi", "ks"]


def to_dataset(df: pd.DataFrame) -> Dataset:
    """Converte para o formato do Evidently, declarando as colunas como numéricas."""
    definition = DataDefinition(numerical_columns=MONITORED_COLUMNS)
    return Dataset.from_pandas(df[MONITORED_COLUMNS], data_definition=definition)


def run_drift_report(reference: Dataset, production: Dataset, method: str) -> Snapshot:
    """Executa o DataDriftPreset aplicando o mesmo teste a todas as colunas."""
    report = Report([DataDriftPreset(columns=MONITORED_COLUMNS, method=method)])
    return report.run(current_data=production, reference_data=reference)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    reference = to_dataset(pd.read_csv(REFERENCE_SCORED_FILE))
    production = to_dataset(pd.read_csv(PRODUCTION_SCORED_FILE))
    DRIFT_REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    for method in STAT_TESTS:
        snapshot = run_drift_report(reference, production, method)
        output = DRIFT_REPORTS_DIR / f"drift_{method}.html"
        snapshot.save_html(str(output))
        logger.info("Relatório %s salvo em %s", method.upper(), output)


if __name__ == "__main__":
    main()