# Métricas de observabilidade — Etapa 3

Definições das métricas de saúde do pipeline, dos limiares dos alertas e do runbook
de resposta. Implementação em `src/monitoring/` e `src/pipeline.py`; decisões D31–D36
em `docs/decisoes.md`.

## Como gerar

```bash
uv run python -m src.pipeline               # Etapas 1–2 com log de execução + observabilidade + MLflow
uv run python -m src.pipeline --no-mlflow   # idem, sem registrar no MLflow
uv run python -m src.monitoring.run         # só reavalia a observabilidade sobre os artefatos atuais
uv run mlflow ui --backend-store-uri sqlite:///mlflow.db   # interface do MLflow
```

Saídas em `reports/observability/`:

| Arquivo | Conteúdo |
| --- | --- |
| `dashboard.html` | painel autocontido (abre offline): indicadores, execução, alertas, gráficos, logs |
| `pipeline_runs.jsonl` | log de execução: status, duração e pico de memória por etapa (últimas 20 execuções) |
| `pipeline_log.jsonl` | log centralizado em ordem cronológica: execução, ingestão, drift e alertas |
| `alerts.json` | alertas da última avaliação |
| `saude_pipeline.md` | métricas de saúde em Markdown |

## 1. Execução do pipeline (infraestrutura e latência)

| Métrica | Definição | Fonte |
| --- | --- | --- |
| Status da execução | `success` se todas as etapas passaram; `failed` na primeira falha | `pipeline_runs.jsonl` |
| Duração por etapa | tempo de parede (`time.perf_counter`) de cada etapa | idem |
| Pico de memória por etapa | maior volume alocado durante a etapa (`tracemalloc`) | idem |
| Etapa mais lenta | etapa com maior duração na última execução | calculado |

Referência medida (máquina de desenvolvimento, Python 3.12): execução completa em ~41 s; a etapa mais
lenta é a geração dos relatórios do Evidently (~21 s).

Limitação: o `tracemalloc` mede as alocações do Python e do NumPy/pandas. A memória nativa
de bibliotecas em C++ (XGBoost) não entra na medida.

## 2. Saúde da ingestão (Etapa 1 — contrato de dados)

| Métrica | Definição | Fonte | Valor atual |
| --- | --- | --- | --- |
| Taxa de sucesso da ingestão | lotes de produção aceitos ÷ lotes de produção | `reports/validation/production_M*.json` | 100% (6/6) |
| Lotes bloqueados | lotes com status `BLOCKED` (regras R1, B1 ou B2) | idem | 0 |
| Taxa de quarentena | registros em quarentena ÷ registros recebidos | idem | 0,0227% (8 de 35.252) |
| Taxa de aviso W3 | registros com `revolving_utilization > 1` ÷ registros do lote | idem | 2,3% (M1) → 22,8% (M6) |
| Conformidade dos cenários demo | cenários `demo_*` com o status esperado pelo contrato | idem | 3/3 |

Cenários `demo_*` são testes de contrato com resultado conhecido. Não entram nas métricas de
produção e não geram alerta. Um lote `BLOCKED` de demonstração é o comportamento esperado.

## 3. Detecção (Etapa 2 — drift)

| Métrica | Definição | Fonte |
| --- | --- | --- |
| PSI por quantis | divergência de distribuição por variável (10 faixas pelos decis da Referência) | `reports/drift/drift_metrics.json` |
| KS (p-valor) | teste de hipótese de mesma distribuição | idem |
| Veredito por variável | `estável` se p ≥ 0,05; senão `leve` (PSI < 0,10), `MODERADO` (< 0,25) ou `SIGNIFICATIVO` | `src/drift/stats.py` |

Todas as variáveis do arquivo (10 features + `score`) são avaliadas; o painel mostra a matriz
de vereditos completa, mês a mês.

## 4. Desempenho do modelo

A linha de base dos alertas é a **validação do modelo** (métricas gravadas em
`models/baseline_metadata.json` no treino): é a referência disponível em produção.
O **controle** (mesmos clientes sem drift) aparece no painel só como contexto analítico.

| Métrica | Definição | Validação | Controle M6 | Com drift M6 |
| --- | --- | --- | --- | --- |
| AUC | capacidade de ordenar bons e maus pagadores | 0,861 | 0,862 | 0,782 |
| Inadimplência da carteira aprovada | inadimplência real entre os aprovados — o prejuízo | 2,12% | 2,02% | 4,57% |
| Aprovação | proporção de aprovados pelo corte | 75,41% | 75,71% | 65,93% |

**Calibração dos limiares:** sem drift, o controle oscila mês a mês só por amostragem (~5.900
clientes por mês). A maior queda de AUC no controle é 0,027 e o maior aumento da
inadimplência aprovada é 0,43 p.p., abaixo dos limiares (0,05 e 1 p.p.). Logo, os limiares
não disparam por ruído (teste `test_thresholds_do_not_fire_on_control_sampling_noise`).

Limitação: os rótulos (inadimplência) chegam com atraso em produção. Os alertas de desempenho
dependem desse ciclo de feedback; os alertas de dados, drift e operação não dependem de rótulo.

## 5. Limiares dos alertas

Limiares próprios em `src/monitoring/thresholds.py`; os de drift vêm de `src/drift/stats.py`.

| Regra | Categoria | Condição | Severidade |
| --- | --- | --- | --- |
| OPS-01 | operação | etapa do pipeline falhou (as seguintes não rodaram) | CRÍTICO |
| OPS-02 | operação | etapa ≥ 2× a mediana das execuções anteriores e ≥ 5 s | ALERTA |
| DQ-01 | dados | lote de produção `BLOCKED` | CRÍTICO |
| DQ-02 | dados | quarentena > 0,5% do lote | ALERTA |
| DQ-03 | dados | aviso W3 em ≥ 5% do lote (sinal precoce) | ALERTA |
| DRIFT-01 | drift | variável com veredito `MODERADO` | ALERTA |
| DRIFT-02 | drift | variável com veredito `SIGNIFICATIVO` | CRÍTICO |
| PERF-01 | desempenho | queda de AUC ≥ 0,05 vs. validação | ALERTA |
| PERF-02 | desempenho | queda de AUC ≥ 0,10 vs. validação | CRÍTICO |
| PERF-03 | desempenho | inadimplência aprovada ≥ +1 p.p. vs. validação | ALERTA |
| PERF-04 | desempenho | inadimplência aprovada ≥ +2 p.p. vs. validação | CRÍTICO |

## 6. Linha do tempo observada

| Sinal | Primeiro mês |
| --- | --- |
| Aviso W3 em 5% do lote (DQ-03) | 2 |
| Queda de desempenho (PERF-01 e PERF-03) | 4 |
| Prejuízo crítico (PERF-04, +2,41 p.p.) | 5 |
| Drift estatístico moderado (DRIFT-01: renda e rotativo) | 5 |
| Alarme falso no mês 1 (sem drift) | nenhum |

Leitura: o sinal de qualidade de dados antecipa os demais, e o desempenho piora antes que o
PSI cruze o limiar. Monitorar só a distribuição das variáveis atrasaria a detecção.

Interpretação cuidadosa: a subida do aviso W3 é consequência direta do cenário simulado, que
aumenta o uso do rotativo de todos os clientes. Em produção, esse sinal indica mudança na
distribuição da entrada. Sozinho, não prova dano.

## 7. Runbook

| Alerta | Ação |
| --- | --- |
| OPS-01 (etapa falhou) | Ver o erro na tabela de execução do painel ou em `pipeline_runs.jsonl`. Corrigir e reexecutar `src.pipeline`. Os artefatos das etapas não executadas são da execução anterior. |
| OPS-02 (etapa lenta) | Comparar o volume do lote com o histórico. Verificar a máquina (memória, disco). Se persistir, investigar a etapa. |
| DQ-01 (lote bloqueado) | Conferir a regra violada em `pipeline_log.jsonl`. Se for falha estrutural (R1), verificar a origem do schema. Se for B2, investigar o sistema de origem antes de reprocessar. |
| DQ-02 / DQ-03 | Revisar a distribuição da variável no lote. Acionar o time de dados. Não bloqueia a ingestão. |
| DRIFT-01 | Recalcular o PSI com a janela seguinte. Agendar avaliação de recalibração do corte. |
| DRIFT-02 / PERF-02 / PERF-04 | Avaliar retreino ou restrição da decisão automática (ex.: revisão manual na faixa de corte). Registrar a decisão em `docs/decisoes.md`. |
| PERF-01 / PERF-03 | Confirmar com os rótulos recentes. Verificar se o corte de decisão (`decision_threshold`) continua adequado. |

## 8. Privacidade

Os artefatos de observabilidade contêm apenas agregados e identificadores de lote. Os
registros em quarentena ficam em `data/quarantine/`, fora do Git (D5). Logs, painel e
MLflow não exibem dados pessoais de clientes.
