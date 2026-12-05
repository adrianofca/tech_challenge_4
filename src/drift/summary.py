"""Painel consolidado de drift: aponta as variáveis degradadas.

Combina três medidas por coluna:
- PSI do Evidently: bins de LARGURA IGUAL (Sturges) sobre toda a faixa de valores.
- PSI por quantis: bins com 10% da Referência cada (padrão da indústria de crédito).
  Corrige o ponto cego do PSI do Evidently em variáveis de cauda longa (ex.: renda).
- KS (p-valor) do Evidently: confirma se a diferença é estatisticamente significativa.

Veredito: o KS diz SE a distribuição mudou (p < 0,05); o PSI por quantis diz QUANTO
(< 0,10 leve · 0,10-0,25 moderado · >= 0,25 significativo). Variável degradada =
drift moderado ou significativo.

Uso:
    uv run python -m src.drift.summary
"""

import logging

import numpy as np
import pandas as pd
from evidently.core.report import Snapshot

from src.config import PRODUCTION_SCORED_FILE, REFERENCE_SCORED_FILE
from src.drift.report import DRIFT_REPORTS_DIR, MONITORED_COLUMNS, run_drift_report, to_dataset
from src.model.predict import load_model
from src.reporting.markdown import df_to_md

logger = logging.getLogger(__name__)

SUMMARY_FILE = DRIFT_REPORTS_DIR / "drift_summary.md"
N_QUANTILE_BINS = 10
MIN_BIN_SHARE = 1e-4  # evita log(0) quando uma faixa fica vazia
PSI_MODERATE, PSI_SIGNIFICANT = 0.10, 0.25
KS_ALPHA = 0.05
DEGRADED_LEVELS = ["MODERADO", "SIGNIFICATIVO"]


def psi_quantile(reference: pd.Series, production: pd.Series) -> float:
    """PSI com faixas definidas pelos quantis da Referência."""
    quantiles = np.linspace(0, 1, N_QUANTILE_BINS + 1)
    edges = np.unique(np.quantile(reference, quantiles))
    edges[0], edges[-1] = -np.inf, np.inf
    ref_share = np.histogram(reference, edges)[0] / len(reference)
    prod_share = np.histogram(production, edges)[0] / len(production)
    ref_share = np.clip(ref_share, MIN_BIN_SHARE, None)
    prod_share = np.clip(prod_share, MIN_BIN_SHARE, None)
    return float(np.sum((prod_share - ref_share) * np.log(prod_share / ref_share)))


def evidently_values(snapshot: Snapshot) -> dict[str, float]:
    """Extrai o valor do teste por coluna (métricas ValueDrift do snapshot)."""
    return {
        metric["config"]["column"]: metric["value"]
        for metric in snapshot.dict()["metrics"]
        if metric["config"]["type"].endswith("ValueDrift")
    }


def severity(psi: float, ks_p_value: float) -> str:
    """KS diz SE mudou; PSI diz QUANTO mudou."""
    if ks_p_value >= KS_ALPHA:
        return "estável"
    if psi < PSI_MODERATE:
        return "leve"
    return "SIGNIFICATIVO" if psi >= PSI_SIGNIFICANT else "MODERADO"


def importance_rank() -> dict[str, int]:
    """Posição de cada feature no ranking de importância do modelo (1 = mais importante)."""
    _, metadata = load_model()
    return {row["feature"]: pos for pos, row in enumerate(metadata["feature_importance"], 1)}


def build_panel(reference: pd.DataFrame, production: pd.DataFrame) -> pd.DataFrame:
    ref_ds, prod_ds = to_dataset(reference), to_dataset(production)
    psi_evidently = evidently_values(run_drift_report(ref_ds, prod_ds, "psi"))
    ks_p_values = evidently_values(run_drift_report(ref_ds, prod_ds, "ks"))
    ranks = importance_rank()
    rows = []
    for column in MONITORED_COLUMNS:
        psi = psi_quantile(reference[column], production[column])
        rows.append(
            {
                "coluna": column,
                "importância": ranks.get(column, "saída do modelo"),
                "psi_evidently": round(psi_evidently[column], 4),
                "psi_quantis": round(psi, 4),
                "ks_p_valor": f"{ks_p_values[column]:.2g}",
                "drift": severity(psi, ks_p_values[column]),
            }
        )
    return pd.DataFrame(rows).sort_values("psi_quantis", ascending=False)


def build_report(panel: pd.DataFrame) -> str:
    degraded = panel.loc[panel["drift"].isin(DEGRADED_LEVELS), "coluna"].tolist()
    return "\n".join(
        [
            "# Painel de Drift — Referência x Produção",
            "",
            "> Gerado por `src/drift/summary.py` · detalhes em `drift_psi.html` e `drift_ks.html`.",
            "",
            f"**Colunas com drift ({len(degraded)}):** " + ", ".join(f"`{c}`" for c in degraded),
            "",
            df_to_md(panel),
            "",
            (
                f"- **Veredito:** `ks_p_valor` >= {KS_ALPHA} é estável. Senão, pelo "
                f"`psi_quantis`: < {PSI_MODERATE} leve · até {PSI_SIGNIFICANT} MODERADO · "
                "acima SIGNIFICATIVO."
            ),
            "- **psi_evidently** usa faixas de largura igual e subestima variáveis de cauda",
            "  longa (`monthly_income`): quase todos os clientes caem na primeira faixa.",
            "",
        ]
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    panel = build_panel(pd.read_csv(REFERENCE_SCORED_FILE), pd.read_csv(PRODUCTION_SCORED_FILE))
    report = build_report(panel)
    SUMMARY_FILE.write_text(report, encoding="utf-8")
    print(report)
    logger.info("Painel salvo em %s", SUMMARY_FILE)


if __name__ == "__main__":
    main()