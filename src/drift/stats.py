"""Medidas estatísticas de drift e veredito por variável.

O PSI por quantis é registrado como teste estatístico do Evidently ("psi_quantile"),
para que o relatório HTML e o painel usem exatamente a mesma medida.

Por que não o PSI nativo do Evidently: ele usa faixas de LARGURA IGUAL (regra de
Sturges) sobre os dados combinados. Em variáveis de cauda longa (renda), quase todos
os clientes caem na 1ª faixa e o drift some; em variáveis com outliers e teto
(rotativo), pequenas mudanças de massa entre faixas largas inflam o valor.
O PSI por quantis (10 faixas pelos decis da Referência) é o padrão em crédito.
"""

import numpy as np
import pandas as pd
from evidently.legacy.calculations.stattests.registry import StatTest, register_stattest
from evidently.legacy.core import ColumnType

PSI_QUANTILE_METHOD = "psi_quantile"
N_QUANTILE_BINS = 10
MIN_BIN_SHARE = 1e-4  # evita log(0) quando uma faixa fica vazia
PSI_MODERATE, PSI_SIGNIFICANT = 0.10, 0.25
KS_ALPHA = 0.05
DEGRADED_LEVELS = ("MODERADO", "SIGNIFICATIVO")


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


def severity(psi: float, ks_p_value: float) -> str:
    """KS diz SE mudou (p < alfa); PSI por quantis diz QUANTO mudou."""
    if ks_p_value >= KS_ALPHA:
        return "estável"
    if psi < PSI_MODERATE:
        return "leve"
    return "SIGNIFICATIVO" if psi >= PSI_SIGNIFICANT else "MODERADO"


def _evidently_psi_quantile(
    reference: pd.Series, current: pd.Series, feature_type: ColumnType, threshold: float
) -> tuple[float, bool]:
    """Adaptador para a assinatura de teste estatístico do Evidently."""
    value = psi_quantile(reference, current)
    return value, value >= threshold


register_stattest(
    StatTest(
        name=PSI_QUANTILE_METHOD,
        display_name="PSI (quantis)",
        allowed_feature_types=[ColumnType.Numerical],
        default_threshold=PSI_MODERATE,
    ),
    _evidently_psi_quantile,
)
