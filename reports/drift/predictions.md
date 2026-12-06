# Predições — Controle → Produção com drift (mês a mês)

> Gerado por `src/drift/predictions.py`. Cada célula: **controle → drift**, mesmos clientes do mês.

| mês | intensidade | registros | aprovação | inadimplência_real | inadimplência_aprovados | auc | ks | bons_negados | maus_aprovados |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 0% | 5876 | 75.44% → 75.44% | 6.52% → 6.52% | 2.10% → 2.10% | 0.849 → 0.849 | 0.555 → 0.555 | 1153 | 93 |
| 2 | 20% | 5874 | 76.23% → 72.49% | 6.91% → 7.47% | 1.92% → 2.18% | 0.876 → 0.849 | 0.615 → 0.554 | 1270 | 93 |
| 3 | 40% | 5873 | 74.83% → 69.47% | 6.81% → 7.99% | 2.00% → 2.77% | 0.863 → 0.824 | 0.575 → 0.511 | 1437 | 113 |
| 4 | 60% | 5874 | 75.96% → 69.00% | 7.00% → 9.38% | 2.55% → 4.02% | 0.834 → 0.793 | 0.521 → 0.439 | 1433 | 163 |
| 5 | 80% | 5873 | 75.69% → 66.59% | 7.19% → 9.84% | 2.47% → 4.53% | 0.845 → 0.786 | 0.548 → 0.412 | 1561 | 177 |
| 6 | 100% | 5874 | 75.71% → 65.93% | 6.79% → 9.99% | 2.02% → 4.57% | 0.862 → 0.782 | 0.577 → 0.414 | 1591 | 177 |

- **inadimplência_aprovados**: inadimplência da carteira aprovada — o prejuízo real.
- **bons_negados / maus_aprovados**: decisões erradas do modelo com drift.
- O mês 1 não tem drift: controle e produção devem coincidir.
