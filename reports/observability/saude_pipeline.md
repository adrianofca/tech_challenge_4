# Saúde do pipeline — observabilidade (Etapa 3)

> Gerado por `src/monitoring/run.py` a partir das Etapas 1 e 2.

## Ingestão (contrato de dados)

| lote | status | registros | quarentena | avisos W3 | regras violadas |
| --- | --- | --- | --- | --- | --- |
| production_M1 | APPROVED | 5876 | 0 | 135 | — |
| production_M2 | APPROVED_WITH_QUARANTINE | 5876 | 2 | 743 | R9 |
| production_M3 | APPROVED_WITH_QUARANTINE | 5875 | 2 | 990 | R9 |
| production_M4 | APPROVED_WITH_QUARANTINE | 5875 | 1 | 1086 | R9 |
| production_M5 | APPROVED_WITH_QUARANTINE | 5875 | 2 | 1214 | R9 |
| production_M6 | APPROVED_WITH_QUARANTINE | 5875 | 1 | 1337 | R9 |

- Taxa de sucesso da ingestão: **100%** (6/6 lotes aceitos)

- Registros em quarentena: **8** de 35252 (0.0227%)

- Cenários de demonstração conformes ao esperado: **3/3**

| cenário | esperado |
| --- | --- |
| demo_A_erros_injetados | APPROVED_WITH_QUARANTINE |
| demo_B_lote_legado | BLOCKED |
| demo_C_quebra_schema | BLOCKED |

## Linha do tempo da detecção

| sinal | primeiro mês |
| --- | --- |
| sinal_precoce_W3 | 2 |
| alerta_de_desempenho | 4 |
| alerta_de_drift | 5 |
| alarme_falso_no_mes_1 | — |

## Modelo (controle x drift, último mês)

| indicador | valor |
| --- | --- |
| mes | 6 |
| auc_controle | 0.862 |
| auc_drift | 0.782 |
| queda_auc | 0.08 |
| inadimplencia_aprovados_controle | 0.0202 |
| inadimplencia_aprovados_drift | 0.0457 |
| versao_modelo | 1.0.0 |
| limiar_de_decisao | 0.487527 |

## Alertas

| regra | severidade | mês | mensagem |
| --- | --- | --- | --- |
| DQ-03 | ALERTA | 2 | Aviso W3 (uso de rotativo acima do limite) em 12.6% do lote — sinal precoce |
| DQ-03 | ALERTA | 3 | Aviso W3 (uso de rotativo acima do limite) em 16.9% do lote — sinal precoce |
| DQ-03 | ALERTA | 4 | Aviso W3 (uso de rotativo acima do limite) em 18.5% do lote — sinal precoce |
| PERF-03 | ALERTA | 4 | Inadimplência da carteira aprovada subiu de 2.55% para 4.02% |
| DQ-03 | ALERTA | 5 | Aviso W3 (uso de rotativo acima do limite) em 20.7% do lote — sinal precoce |
| PERF-01 | ALERTA | 5 | AUC caiu 0.059 em relação ao controle (0.845 → 0.786) |
| PERF-03 | ALERTA | 5 | Inadimplência da carteira aprovada subiu de 2.47% para 4.53% |
| DRIFT-01 | ALERTA | 5 | Drift moderado nas variáveis: monthly_income, revolving_utilization |
| DQ-03 | ALERTA | 6 | Aviso W3 (uso de rotativo acima do limite) em 22.8% do lote — sinal precoce |
| PERF-01 | ALERTA | 6 | AUC caiu 0.080 em relação ao controle (0.862 → 0.782) |
| PERF-03 | ALERTA | 6 | Inadimplência da carteira aprovada subiu de 2.02% para 4.57% |
| DRIFT-01 | ALERTA | 6 | Drift moderado nas variáveis: monthly_income, revolving_utilization |

