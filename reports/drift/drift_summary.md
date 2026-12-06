# Painel de Drift — Referência x Produção (6 meses)

> Gerado por `src/drift/summary.py` a partir de `drift_metrics.json`.

## Evolução mensal

| mês | intensidade | alerta | variáveis degradadas | psi_score |
| --- | --- | --- | --- | --- |
| 1 | 0% | 🟢 OK | — | 0.0006 |
| 2 | 20% | 🟢 OK | — | 0.0062 |
| 3 | 40% | 🟢 OK | — | 0.0281 |
| 4 | 60% | 🟢 OK | — | 0.0283 |
| 5 | 80% | 🔴 DRIFT | `revolving_utilization`, `monthly_income` | 0.0469 |
| 6 | 100% | 🔴 DRIFT | `revolving_utilization`, `monthly_income` | 0.0567 |

**Controle de alarme falso (mês 1, sem drift):** nenhuma variável com drift ✅

## Detalhe do mês 6

| coluna | importância | psi_quantis | ks_p_valor | drift |
| --- | --- | --- | --- | --- |
| monthly_income | 7 | 0.1706 | 2.4e-160 | MODERADO |
| revolving_utilization | 1 | 0.1398 | 5.4e-209 | MODERADO |
| debt_ratio | 6 | 0.086 | 3.2e-77 | leve |
| score | saída do modelo | 0.0567 | 1.2e-47 | leve |
| open_credit_lines | 8 | 0.0021 | 0.28 | estável |
| dependents | 10 | 0.0004 | 1 | estável |
| age | 5 | 0.0003 | 0.95 | estável |
| real_estate_loans | 9 | 0.0003 | 1 | estável |
| past_due_30_59 | 3 | 0.0001 | 1 | estável |
| past_due_90 | 2 | 0.0 | 1 | estável |
| past_due_60_89 | 4 | 0.0 | 1 | estável |

- **Veredito:** `ks_p_valor` >= 0.05 é estável. Senão, pelo `psi_quantis`: < 0.1 leve · até 0.25 MODERADO · acima SIGNIFICATIVO.
- **PSI por quantis** é registrado como teste do Evidently: os HTMLs `drift_M*_psi.html` mostram exatamente estes valores.

## Evidência de concept drift — inadimplência (%) por faixa de endividamento

| faixa de debt_ratio | Referência | Mês 1 | Mês 6 |
| --- | --- | --- | --- |
| Q1 (menos endividados) | 5.79 | 5.52 | 5.38 |
| Q2 | 5.69 | 5.35 | 5.66 |
| Q3 | 6.23 | 4.88 | 5.41 |
| Q4 (mais endividados) | 10.16 | 10.26 | 17.62 |

Mesma faixa de `debt_ratio`, inadimplência maior: a relação entre as variáveis
e o alvo mudou — o modelo, treinado na Referência, subestima esse risco.
