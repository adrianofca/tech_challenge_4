# Saúde do pipeline — observabilidade (Etapa 3)

> Gerado por `src/monitoring/run.py`. Definições em `docs/metricas_observabilidade.md`.

## Execução do pipeline

Execução `20261214T142732Z-f55896`

| etapa | status | duração (s) | pico de memória (MB) |
| --- | --- | --- | --- |
| Split Referência / Produção | sucesso | 4.0 | 50.4 |
| Exportação do contrato | sucesso | 0.1 | 0.4 |
| Saneamento pelo contrato | sucesso | 5.8 | 48.2 |
| Treino do baseline | sucesso | 2.3 | 27.7 |
| Cenários do contrato | sucesso | 0.3 | 18.4 |
| Simulação de drift | sucesso | 2.1 | 21.6 |
| Predições mensais | sucesso | 5.0 | 27.8 |
| Relatórios Evidently | sucesso | 21.1 | 60.1 |
| Painel de drift | sucesso | 0.1 | 33.4 |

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
- Cenários de demonstração conformes: **3/3**

| cenário | esperado |
| --- | --- |
| demo_A_erros_injetados | APPROVED_WITH_QUARANTINE |
| demo_B_lote_legado | BLOCKED |
| demo_C_quebra_schema | BLOCKED |

## Linha do tempo da detecção

| sinal | primeiro mês |
| --- | --- |
| Aviso W3 em 5% do lote (DQ-03) | mês 2 |
| Alerta de desempenho | mês 4 |
| Alerta CRÍTICO de desempenho | mês 5 |
| Alerta de drift (PSI + KS) | mês 5 |

- Alarme falso no mês 1 (sem drift): **não**

## Modelo em produção (último mês)

Mês 6 · modelo `1.0.0` · corte 0.4875. Alertas comparam com a **validação**; o controle (mesmos clientes sem drift) é só contexto analítico.

| métrica | validação | controle | com drift |
| --- | --- | --- | --- |
| AUC | 0.8609 | 0.8620 | 0.7823 |
| Inadimplência aprovada | 2.12% | 2.02% | 4.57% |

## Alertas

| regra | severidade | categoria | mês | mensagem |
| --- | --- | --- | --- | --- |
| DQ-03 | ALERTA | dados | mês 2 | Aviso W3 (rotativo acima de 100%) em 12.6% do lote — sinal precoce |
| DQ-03 | ALERTA | dados | mês 3 | Aviso W3 (rotativo acima de 100%) em 16.9% do lote — sinal precoce |
| DQ-03 | ALERTA | dados | mês 4 | Aviso W3 (rotativo acima de 100%) em 18.5% do lote — sinal precoce |
| PERF-01 | ALERTA | desempenho | mês 4 | AUC caiu 0.067 em relação à validação (0.861 → 0.793) |
| PERF-03 | ALERTA | desempenho | mês 4 | Inadimplência da carteira aprovada subiu 1.90 p.p. (2.12% → 4.02%) |
| DQ-03 | ALERTA | dados | mês 5 | Aviso W3 (rotativo acima de 100%) em 20.7% do lote — sinal precoce |
| DRIFT-01 | ALERTA | drift | mês 5 | Drift moderado nas variáveis: revolving_utilization, monthly_income |
| PERF-01 | ALERTA | desempenho | mês 5 | AUC caiu 0.075 em relação à validação (0.861 → 0.786) |
| PERF-04 | CRÍTICO | desempenho | mês 5 | Inadimplência da carteira aprovada subiu 2.41 p.p. (2.12% → 4.53%) |
| DQ-03 | ALERTA | dados | mês 6 | Aviso W3 (rotativo acima de 100%) em 22.8% do lote — sinal precoce |
| DRIFT-01 | ALERTA | drift | mês 6 | Drift moderado nas variáveis: revolving_utilization, monthly_income |
| PERF-01 | ALERTA | desempenho | mês 6 | AUC caiu 0.079 em relação à validação (0.861 → 0.782) |
| PERF-04 | CRÍTICO | desempenho | mês 6 | Inadimplência da carteira aprovada subiu 2.45 p.p. (2.12% → 4.57%) |
