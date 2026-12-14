# Modelo Baseline — Credit Scoring

> Gerado por `src/model/train.py`.

- **Algoritmo:** XGBClassifier (xgboost 3.4.1)
- **Versão do modelo:** 1.0.0
- **Dados de treino:** `reference_clean.csv` (contrato v1.0.0, sha256 `327506548dde…`)
- **Registros:** 66013 treino · 16504 validação
- **Ponto de corte (critério KS):** 0.4875 — score >= threshold => negar crédito (alto risco)

## Desempenho

| métrica | treino | validação |
| --- | --- | --- |
| auc | 0.8855 | 0.8609 |
| gini | 0.7711 | 0.7218 |
| ks | 0.6057 | 0.5638 |
| brier | 0.1374 | 0.1396 |
| precision | 0.2287 | 0.2183 |
| recall | 0.8096 | 0.7704 |
| f1 | 0.3567 | 0.3402 |
| approval_rate | 0.7534 | 0.7541 |
| default_rate | 0.0697 | 0.0697 |
| approved_default_rate | 0.0176 | 0.0212 |

## Importância das features

`permutation_auc_drop`: queda de AUC na validação ao embaralhar a feature.

| feature | permutation_auc_drop | xgb_gain |
| --- | --- | --- |
| revolving_utilization | 0.0713 | 232.3 |
| past_due_90 | 0.0318 | 406.31 |
| past_due_30_59 | 0.0275 | 271.15 |
| past_due_60_89 | 0.016 | 215.05 |
| age | 0.0103 | 37.05 |
| debt_ratio | 0.0069 | 42.58 |
| monthly_income | 0.0064 | 31.35 |
| open_credit_lines | 0.0048 | 35.15 |
| real_estate_loans | 0.0027 | 55.75 |
| dependents | 0.0007 | 27.18 |
