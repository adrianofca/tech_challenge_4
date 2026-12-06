"""Painel consolidado de drift: evolução mensal, variáveis degradadas e concept drift.

Lê as métricas já calculadas por src/drift/report.py (sem reexecutar o Evidently).
Veredito por coluna: o KS diz SE a distribuição mudou (p < 0,05); o PSI por quantis
diz QUANTO (< 0,10 leve · 0,10-0,25 moderado · >= 0,25 significativo).

Uso:
    uv run python -m src.drift.summary
"""

import json
import logging

import pandas as pd

from src.config import PRODUCTION_SCORED_FILE, REFERENCE_SCORED_FILE, TARGET
from src.drift.report import DRIFT_REPORTS_DIR, METRICS_FILE, MONITORED_COLUMNS
from src.drift.simulate import MONTH_COLUMN, N_MONTHS
from src.drift.stats import DEGRADED_LEVELS, KS_ALPHA, PSI_MODERATE, PSI_SIGNIFICANT, severity
from src.model.predict import load_model
from src.reporting.markdown import df_to_md, md_table

logger = logging.getLogger(__name__)

SUMMARY_FILE = DRIFT_REPORTS_DIR / "drift_summary.md"
N_DEBT_BANDS = 4


def load_monthly_metrics() -> list[dict]:
    return json.loads(METRICS_FILE.read_text(encoding="utf-8"))["months"]


def verdicts(month: dict) -> dict[str, str]:
    return {col: severity(month["psi"][col], month["ks"][col]) for col in MONITORED_COLUMNS}


def degraded_columns(month: dict) -> list[str]:
    return [col for col, level in verdicts(month).items() if level in DEGRADED_LEVELS]


def evolution_table(months: list[dict]) -> list[dict[str, object]]:
    """Uma linha por mês: intensidade, alerta e variáveis degradadas."""
    rows = []
    for month in months:
        degraded = degraded_columns(month)
        rows.append(
            {
                "mês": month["month"],
                "intensidade": f"{month['intensity']:.0%}",
                "alerta": "🔴 DRIFT" if degraded else "🟢 OK",
                "variáveis degradadas": ", ".join(f"`{c}`" for c in degraded) or "—",
                "psi_score": round(month["psi"]["score"], 4),
            }
        )
    return rows


def importance_rank() -> dict[str, int]:
    """Posição de cada feature no ranking de importância do modelo (1 = mais importante)."""
    _, metadata = load_model()
    return {row["feature"]: pos for pos, row in enumerate(metadata["feature_importance"], 1)}


def detail_panel(month: dict) -> pd.DataFrame:
    """Painel por coluna de um mês: importância, PSI por quantis, p-valor do KS, veredito."""
    ranks, levels = importance_rank(), verdicts(month)
    panel = pd.DataFrame(
        {
            "coluna": MONITORED_COLUMNS,
            "importância": [ranks.get(col, "saída do modelo") for col in MONITORED_COLUMNS],
            "psi_quantis": [round(month["psi"][col], 4) for col in MONITORED_COLUMNS],
            "ks_p_valor": [f"{month['ks'][col]:.2g}" for col in MONITORED_COLUMNS],
            "drift": [levels[col] for col in MONITORED_COLUMNS],
        }
    )
    return panel.sort_values("psi_quantis", ascending=False)


def default_by_debt_band(reference: pd.DataFrame, production: pd.DataFrame) -> pd.DataFrame:
    """Inadimplência por faixa de debt_ratio (quartis da Referência): evidência de concept drift."""
    edges = reference["debt_ratio"].quantile([0, 0.25, 0.5, 0.75, 1]).to_numpy()
    edges[0], edges[-1] = -float("inf"), float("inf")
    labels = ["Q1 (menos endividados)", "Q2", "Q3", "Q4 (mais endividados)"]
    bases = {"Referência": reference, **{
        f"Mês {m}": production[production[MONTH_COLUMN] == m] for m in (1, N_MONTHS)
    }}
    table = pd.DataFrame(
        {
            name: df.groupby(pd.cut(df["debt_ratio"], edges, labels=labels), observed=False)[
                TARGET
            ].mean()
            for name, df in bases.items()
        }
    )
    return (table * 100).round(2).rename_axis("faixa de debt_ratio").reset_index()


def _legend_lines() -> list[str]:
    verdict = (
        f"- **Veredito:** `ks_p_valor` >= {KS_ALPHA} é estável. Senão, pelo `psi_quantis`: "
        f"< {PSI_MODERATE} leve · até {PSI_SIGNIFICANT} MODERADO · acima SIGNIFICATIVO."
    )
    evidently = (
        "- **PSI por quantis** é registrado como teste do Evidently: os HTMLs "
        "`drift_M*_psi.html` mostram exatamente estes valores."
    )
    return [verdict, evidently]


def _evolution_section(months: list[dict]) -> list[str]:
    false_alarm = "ALARME ⚠️" if degraded_columns(months[0]) else "nenhuma variável com drift ✅"
    return [
        "## Evolução mensal",
        "",
        md_table(evolution_table(months)),
        "",
        f"**Controle de alarme falso (mês 1, sem drift):** {false_alarm}",
    ]


def _detail_section(month: dict) -> list[str]:
    return [f"## Detalhe do mês {month['month']}", "", df_to_md(detail_panel(month)), ""]


def _concept_section(concept: pd.DataFrame) -> list[str]:
    return [
        "## Evidência de concept drift — inadimplência (%) por faixa de endividamento",
        "",
        df_to_md(concept),
        "",
        "Mesma faixa de `debt_ratio`, inadimplência maior: a relação entre as variáveis",
        "e o alvo mudou — o modelo, treinado na Referência, subestima esse risco.",
    ]


def build_report(months: list[dict], concept: pd.DataFrame) -> str:
    sections = [
        ["# Painel de Drift — Referência x Produção (6 meses)"],
        ["> Gerado por `src/drift/summary.py` a partir de `drift_metrics.json`."],
        _evolution_section(months),
        [*_detail_section(months[-1]), *_legend_lines()],
        _concept_section(concept),
    ]
    return "\n\n".join("\n".join(section) for section in sections) + "\n"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    concept = default_by_debt_band(
        pd.read_csv(REFERENCE_SCORED_FILE), pd.read_csv(PRODUCTION_SCORED_FILE)
    )
    report = build_report(load_monthly_metrics(), concept)
    SUMMARY_FILE.write_text(report, encoding="utf-8")
    print(report)
    logger.info("Painel salvo em %s", SUMMARY_FILE)


if __name__ == "__main__":
    main()
