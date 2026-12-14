"""Predições do modelo baseline mês a mês: produção com drift x controle.

- Referência (reference_clean): base de distribuição para o monitoramento de drift.
- Controle (production_control): os MESMOS clientes de cada mês, sem drift.
- Produção (production_drifted): os lotes mensais com data drift e concept drift.

Comparar controle x drift no mesmo mês isola o efeito do drift (análise da Etapa 2).
Métrica de negócio central: inadimplência da CARTEIRA APROVADA (o prejuízo real).

Saídas:
- reports/drift/predictions.md            tabela legível (controle → drift)
- reports/drift/predictions_metrics.json  métricas numéricas por mês (lidas pela Etapa 3)

Uso:
    uv run python -m src.drift.predictions
"""

import json
import logging
from typing import TypedDict

import pandas as pd
from xgboost import XGBClassifier

from src.config import (
    CONTROL_SCORED_FILE,
    PRODUCTION_CONTROL_FILE,
    PRODUCTION_DRIFTED_FILE,
    PRODUCTION_SCORED_FILE,
    REFERENCE_CLEAN_FILE,
    REFERENCE_SCORED_FILE,
    REPORTS_DIR,
    TARGET,
)
from src.drift.simulate import MONTH_COLUMN, month_intensity
from src.model.metrics import CreditMetrics, credit_metrics
from src.model.predict import load_model, predict
from src.reporting.markdown import md_table

logger = logging.getLogger(__name__)

REPORT_FILE = REPORTS_DIR / "drift" / "predictions.md"
METRICS_FILE = REPORTS_DIR / "drift" / "predictions_metrics.json"


class MonthPerformance(TypedDict):
    """Desempenho de um mês: controle (sem drift) e produção com drift, mesmos clientes."""

    month: int
    intensity: float
    n_rows: int
    control: CreditMetrics
    drifted: CreditMetrics
    good_denied: int
    bad_approved: int


def _metrics(scored: pd.DataFrame, threshold: float) -> CreditMetrics:
    return credit_metrics(scored[TARGET], scored["score"].to_numpy(), threshold)


def compare_month(
    month: int, control: pd.DataFrame, drifted: pd.DataFrame, threshold: float
) -> MonthPerformance:
    """Controle → drift para os mesmos clientes de um mês."""
    good, bad = drifted[TARGET] == 0, drifted[TARGET] == 1
    return MonthPerformance(
        month=month,
        intensity=month_intensity(month),
        n_rows=len(drifted),
        control=_metrics(control, threshold),
        drifted=_metrics(drifted, threshold),
        good_denied=int((good & (drifted["prediction"] == 1)).sum()),
        bad_approved=int((bad & (drifted["prediction"] == 0)).sum()),
    )


def compare_all_months(
    control: pd.DataFrame, drifted: pd.DataFrame, threshold: float
) -> list[MonthPerformance]:
    return [
        compare_month(int(month), control[control[MONTH_COLUMN] == month], batch, threshold)
        for month, batch in drifted.groupby(MONTH_COLUMN)
    ]


def _pair(performance: MonthPerformance, metric: str, fmt: str = ".2%") -> str:
    before, after = performance["control"][metric], performance["drifted"][metric]
    return f"{before:{fmt}} → {after:{fmt}}"


def to_table_row(performance: MonthPerformance) -> dict[str, object]:
    """Linha legível da tabela Markdown (rótulos em português)."""
    return {
        "mês": performance["month"],
        "intensidade": f"{performance['intensity']:.0%}",
        "registros": performance["n_rows"],
        "aprovação": _pair(performance, "approval_rate"),
        "inadimplência_real": _pair(performance, "default_rate"),
        "inadimplência_aprovados": _pair(performance, "approved_default_rate"),
        "auc": _pair(performance, "auc", ".3f"),
        "ks": _pair(performance, "ks", ".3f"),
        "bons_negados": performance["good_denied"],
        "maus_aprovados": performance["bad_approved"],
    }


def build_report(months: list[MonthPerformance]) -> str:
    return "\n".join(
        [
            "# Predições — Controle → Produção com drift (mês a mês)",
            "",
            (
                "> Gerado por `src/drift/predictions.py`. Cada célula: **controle → drift**, "
                "mesmos clientes do mês."
            ),
            "",
            md_table([to_table_row(month) for month in months]),
            "",
            "- **inadimplência_aprovados**: inadimplência da carteira aprovada — o prejuízo real.",
            "- **bons_negados / maus_aprovados**: decisões erradas do modelo com drift.",
            "- O mês 1 não tem drift: controle e produção devem coincidir.",
            "",
        ]
    )


def score_all(model: XGBClassifier, metadata: dict) -> dict[str, pd.DataFrame]:
    """Pontua as três bases e salva as versões pontuadas."""
    sources = {
        "reference": (REFERENCE_CLEAN_FILE, REFERENCE_SCORED_FILE),
        "control": (PRODUCTION_CONTROL_FILE, CONTROL_SCORED_FILE),
        "drifted": (PRODUCTION_DRIFTED_FILE, PRODUCTION_SCORED_FILE),
    }
    scored = {}
    for name, (source, target) in sources.items():
        scored[name] = predict(pd.read_csv(source), model, metadata)
        scored[name].to_csv(target, index=False)
    return scored


def save_outputs(months: list[MonthPerformance]) -> None:
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(build_report(months), encoding="utf-8")
    METRICS_FILE.write_text(json.dumps({"months": months}, indent=2), encoding="utf-8")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    model, metadata = load_model()
    scored = score_all(model, metadata)
    months = compare_all_months(
        scored["control"], scored["drifted"], metadata["decision_threshold"]
    )
    save_outputs(months)
    print(md_table([to_table_row(month) for month in months]))
    logger.info("Relatórios salvos em %s e %s", REPORT_FILE, METRICS_FILE)


if __name__ == "__main__":
    main()
