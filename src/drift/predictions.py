"""Predições do modelo baseline mês a mês: produção com drift x controle.

- Referência (reference_clean): base de distribuição para o monitoramento de drift.
- Controle (production_control): os MESMOS clientes de cada mês, sem drift.
- Produção (production_drifted): os lotes mensais com data drift e concept drift.

Comparar controle x drift no mesmo mês isola o efeito do drift.
Métrica de negócio central: inadimplência da CARTEIRA APROVADA (o prejuízo real).

Uso:
    uv run python -m src.drift.predictions
"""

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
from src.model.metrics import credit_metrics
from src.model.predict import load_model, predict
from src.reporting.markdown import md_table

logger = logging.getLogger(__name__)

REPORT_FILE = REPORTS_DIR / "drift" / "predictions.md"


class MonthComparison(TypedDict):
    mês: int
    intensidade: str
    registros: int
    aprovação: str
    inadimplência_real: str
    inadimplência_aprovados: str
    auc: str
    ks: str
    bons_negados: int
    maus_aprovados: int


def approved_default_rate(scored: pd.DataFrame) -> float:
    """Inadimplência entre os clientes APROVADOS pelo modelo (prejuízo da carteira)."""
    approved = scored[scored["prediction"] == 0]
    return float(approved[TARGET].mean()) if len(approved) else 0.0


def _pair(before: float, after: float, fmt: str = ".2%") -> str:
    return f"{before:{fmt}} → {after:{fmt}}"


def compare_month(
    month: int, control: pd.DataFrame, drifted: pd.DataFrame, threshold: float
) -> MonthComparison:
    """Controle → drift para os mesmos clientes de um mês."""
    before = credit_metrics(control[TARGET], control["score"].to_numpy(), threshold)
    after = credit_metrics(drifted[TARGET], drifted["score"].to_numpy(), threshold)
    good, bad = drifted[TARGET] == 0, drifted[TARGET] == 1
    return MonthComparison(
        mês=month,
        intensidade=f"{month_intensity(month):.0%}",
        registros=len(drifted),
        aprovação=_pair(before["approval_rate"], after["approval_rate"]),
        inadimplência_real=_pair(before["default_rate"], after["default_rate"]),
        inadimplência_aprovados=_pair(
            approved_default_rate(control), approved_default_rate(drifted)
        ),
        auc=_pair(before["auc"], after["auc"], ".3f"),
        ks=_pair(before["ks"], after["ks"], ".3f"),
        bons_negados=int((good & (drifted["prediction"] == 1)).sum()),
        maus_aprovados=int((bad & (drifted["prediction"] == 0)).sum()),
    )


def compare_all_months(
    control: pd.DataFrame, drifted: pd.DataFrame, threshold: float
) -> list[MonthComparison]:
    return [
        compare_month(month, control[control[MONTH_COLUMN] == month], batch, threshold)
        for month, batch in drifted.groupby(MONTH_COLUMN)
    ]


def build_report(rows: list[MonthComparison]) -> str:
    return "\n".join(
        [
            "# Predições — Controle → Produção com drift (mês a mês)",
            "",
            (
                "> Gerado por `src/drift/predictions.py`. Cada célula: **controle → drift**, "
                "mesmos clientes do mês."
            ),
            "",
            md_table(rows),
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


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    model, metadata = load_model()
    scored = score_all(model, metadata)
    rows = compare_all_months(scored["control"], scored["drifted"], metadata["decision_threshold"])
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(build_report(rows), encoding="utf-8")
    print(md_table(rows))
    logger.info("Relatório salvo em %s", REPORT_FILE)


if __name__ == "__main__":
    main()
