# Métricas de observabilidade — Etapa 3

Definições das métricas de saúde do pipeline, dos limiares dos alertas e do runbook
de resposta. Os valores e limiares estão implementados em `src/monitoring/`.

## 1. Saúde da ingestão (Etapa 1 — contrato de dados)

| Métrica | Definição | Fonte | Valor atual |
| --- | --- | --- | --- |
| Taxa de sucesso da ingestão | lotes de produção aceitos ÷ lotes de produção | `reports/validation/production_M*.json` | 100% (6/6) |
| Lotes bloqueados | lotes com status `BLOCKED` (regras R1, B1 ou B2) | idem | 0 |
| Taxa de quarentena | registros em quarentena ÷ registros recebidos | idem | 0,0227% (8 de 35.252) |
| Taxa de aviso W3 | registros com `revolving_utilization > 1` ÷ registros do lote | idem | 2,3% (M1) → 22,8% (M6) |
| Conformidade dos cenários demo | cenários `demo_*` com o status esperado pelo contrato | idem | 3/3 |

Cenários `demo_*` são testes de contrato com resultado conhecido. Não entram nas métricas de
produção e não geram alerta. Um lote `BLOCKED` de demonstração é o comportamento esperado.

## 2. Detecção (Etapa 2 — drift)

| Métrica | Definição | Fonte | Valor atual |
| --- | --- | --- | --- |
| PSI por quantis | divergência de distribuição por variável (10 faixas pelos decis da Referência) | `reports/drift/drift_metrics.json` | ver painel |
| KS (p-valor) | teste de hipótese de mesma distribuição | idem | ver painel |
| Veredito por variável | `estável` se p ≥ 0,05; senão `leve` (PSI < 0,10), `MODERADO` (< 0,25) ou `SIGNIFICATIVO` | calculado | — |
| Primeiro mês com alerta de drift | menor mês com alerta `DRIFT-*` | `alerts.json` | mês 5 |
| Alarme falso no controle | existe algum alerta no mês 1 (sem drift)? | idem | não |

## 3. Desempenho do modelo (controle × drift)

Controle e produção com drift têm os **mesmos clientes e rótulos**; a diferença vem só do drift.
A Referência não entra aqui, porque contém os dados de treino e os resultados seriam otimistas.

| Métrica | Definição | Valor no mês 6 |
| --- | --- | --- |
| AUC | capacidade de ordenar bons e maus pagadores | 0,862 → 0,782 |
| Inadimplência da carteira aprovada | inadimplência real entre os aprovados — o prejuízo | 2,02% → 4,57% |
| Aprovação | proporção de aprovados pelo corte | 75,71% → 65,93% |

Limitação: os rótulos (inadimplência) chegam com atraso em produção. Os alertas de desempenho
exigem essas informações, então dependem de um ciclo de feedback. Os alertas de dados e de
drift não dependem de rótulo.

## 4. Infraestrutura e latência

A latência de execução e o volume por hora **não são coletados nesta versão**: os resumos da
Etapa 1 registram o instante de validação, não a duração. Fica como melhoria: instrumentar
`validate_batch` com cronômetro e enviar o tempo ao log. A estabilidade da infraestrutura é
coberta pelo registro do contrato, do modelo (versão, hash dos dados de treino) e pela
execução reprodutível (`src/monitoring/run.py`).

## 5. Limiares dos alertas

Definidos em `src/monitoring/thresholds.py`.

| Regra | Categoria | Condição | Severidade |
| --- | --- | --- | --- |
| DQ-01 | dados | lote de produção `BLOCKED` | CRÍTICA |
| DQ-02 | dados | quarentena > 0,5% do lote | ALERTA |
| DQ-03 | dados | aviso W3 em ≥ 5% do lote (sinal precoce) | ALERTA |
| DRIFT-01 | drift | variável com veredito `MODERADO` | ALERTA |
| DRIFT-02 | drift | variável com veredito `SIGNIFICATIVO` | CRÍTICA |
| PERF-01 | desempenho | queda de AUC ≥ 0,05 vs. controle | ALERTA |
| PERF-02 | desempenho | queda de AUC ≥ 0,10 vs. controle | CRÍTICA |
| PERF-03 | desempenho | inadimplência aprovada sobe ≥ 1 p.p. vs. controle | ALERTA |

Os limiares de PSI e KS são os mesmos de `src/drift/stats.py`, para que o alerta e o veredito
do painel da Etapa 2 não se contradigam.

## 6. Linha do tempo observada

| Sinal | Primeiro mês |
| --- | --- |
| Aviso W3 em 5% dos lotes (DQ-03) | 2 |
| Queda de desempenho (PERF-03, inadimplência aprovada) | 4 |
| Queda de AUC (PERF-01) | 5 |
| Drift estatístico moderado (DRIFT-01) | 5 |

Leitura: o sinal de qualidade de dados antecipa os demais, e o desempenho piora antes que o
PSI cruze o limiar. Monitorar só a distribuição das variáveis atrasa a detecção.

Interpretação cuidadosa: a subida do aviso W3 é consequência direta do cenário simulado, que
aumenta o uso do rotativo de todos os clientes. Em produção, esse sinal indica mudança na
distribuição da entrada. Não prova dano sozinho.

## 7. Runbook

| Alerta | Ação |
| --- | --- |
| DQ-01 (lote bloqueado) | Conferir a regra violada no `pipeline_log.jsonl`. Se for falha estrutural (R1), verificar a origem do schema. Se for B2, investigar o sistema de origem antes de reprocessar. |
| DQ-02 / DQ-03 | Revisar a distribuição da variável no lote. Acionar o time de dados. Não bloqueia a ingestão. |
| DRIFT-01 | Recalcular o PSI com a janela seguinte. Agendar avaliação de recalibração do corte. |
| DRIFT-02 / PERF-02 | Avaliar retreino ou restrição de decisão automática. Registrar a decisão em `docs/decisoes.md`. |
| PERF-01 / PERF-03 | Confirmar com os rótulos recentes. Verificar se o corte de decisão (`decision_threshold`) continua adequado. |

## 8. Privacidade

Os artefatos de observabilidade contêm apenas agregados e identificadores de lote. Os
registros em quarentena ficam em `data/quarantine/`, fora do Git (D5). Logs e painéis não
exibem dados pessoais de clientes.
