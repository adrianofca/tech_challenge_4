# Painel de Drift — Referência x Produção

> Gerado por `src/drift/summary.py` · detalhes em `drift_psi.html` e `drift_ks.html`.

**Colunas com drift (3):** `monthly_income`, `revolving_utilization`, `debt_ratio`

| coluna | importância | psi_evidently | psi_quantis | ks_p_valor | drift |
| --- | --- | --- | --- | --- | --- |
| monthly_income | 7 | 0.0019 | 0.17 | 0 | MODERADO |
| revolving_utilization | 1 | 0.7081 | 0.1464 | 0 | MODERADO |
| debt_ratio | 6 | 0.067 | 0.1124 | 0 | MODERADO |
| score | saída do modelo | 0.0398 | 0.0364 | 5.8e-118 | leve |
| age | 5 | 0.0005 | 0.0002 | 0.72 | estável |
| dependents | 10 | 0.0007 | 0.0001 | 1 | estável |
| open_credit_lines | 8 | 0.0006 | 0.0001 | 0.98 | estável |
| past_due_30_59 | 3 | 0.0012 | 0.0 | 1 | estável |
| past_due_90 | 2 | 0.001 | 0.0 | 1 | estável |
| past_due_60_89 | 4 | 0.0011 | 0.0 | 1 | estável |
| real_estate_loans | 9 | 0.0014 | 0.0 | 0.96 | estável |

- **Veredito:** `ks_p_valor` >= 0.05 é estável. Senão, pelo `psi_quantis`: < 0.1 leve · até 0.25 MODERADO · acima SIGNIFICATIVO.
- **psi_evidently** usa faixas de largura igual e subestima variáveis de cauda
  longa (`monthly_income`): quase todos os clientes caem na primeira faixa.
