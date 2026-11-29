# Exploração do Dataset — Give Me Some Credit

> Gerado automaticamente por `src/data/explore.py`.

## Visão geral

- Registros: **150.000**
- Features: **10**
- Variável alvo: `serious_dlqin2yrs` (inadimplência grave em 2 anos)
- Taxa de inadimplência: **6.68%** (classe desbalanceada)

## Perfil das colunas

| coluna | tipo | nulos_% | min | p01 | mediana | p99 | max |
| --- | --- | --- | --- | --- | --- | --- | --- |
| serious_dlqin2yrs | int64 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | 1.0 |
| revolving_utilization | float64 | 0.0 | 0.0 | 0.0 | 0.154 | 1.093 | 50708.0 |
| age | int64 | 0.0 | 0.0 | 24.0 | 52.0 | 87.0 | 109.0 |
| past_due_30_59 | int64 | 0.0 | 0.0 | 0.0 | 0.0 | 4.0 | 98.0 |
| debt_ratio | float64 | 0.0 | 0.0 | 0.0 | 0.367 | 4979.04 | 329664.0 |
| monthly_income | float64 | 19.82 | 0.0 | 0.0 | 5400.0 | 25000.0 | 3008750.0 |
| open_credit_lines | int64 | 0.0 | 0.0 | 0.0 | 8.0 | 24.0 | 58.0 |
| past_due_90 | int64 | 0.0 | 0.0 | 0.0 | 0.0 | 3.0 | 98.0 |
| real_estate_loans | int64 | 0.0 | 0.0 | 0.0 | 1.0 | 4.0 | 54.0 |
| past_due_60_89 | int64 | 0.0 | 0.0 | 0.0 | 0.0 | 2.0 | 98.0 |
| dependents | float64 | 2.62 | 0.0 | 0.0 | 0.0 | 4.0 | 20.0 |

## Anomalias encontradas

| verificação | ocorrências | % do total |
| --- | --- | --- |
| Idade < 18 | 1 | 0.0 |
| Idade = 0 | 1 | 0.0 |
| Idade > 100 | 13 | 0.01 |
| Renda mensal nula | 29731 | 19.82 |
| Renda mensal = 0 | 1634 | 1.09 |
| Dependentes nulos | 3924 | 2.62 |
| Atrasos com código 96/98 (sentinela) | 269 | 0.18 |
| Uso de crédito rotativo > 1 (acima do limite) | 3321 | 2.21 |
| Uso de crédito rotativo > 10 (implausível) | 241 | 0.16 |
| Debt ratio > 1 | 35137 | 23.42 |
| Debt ratio > 1 com renda nula | 27904 | 18.6 |
| Linhas duplicadas (ignorando record_id) | 609 | 0.41 |
