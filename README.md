# Credit Risk Observability — Tech Challenge Fase 4 (FIAP MLET)

Camada de **sustentação e confiabilidade** para um modelo de *Credit Scoring* em produção: contratos de qualidade de dados, simulação e detecção de *Data/Concept Drift*, observabilidade do pipeline e governança (LGPD).

> **Vídeo STAR:** _link a definir_

---

## 1. Contexto

<!-- Situação da fintech, risco de degradação silenciosa, objetivo do projeto. -->

## 2. Arquitetura

<!-- Diagrama do fluxo: ingestão → contrato de dados → predição → detecção de drift → MLflow. -->

```
src/
  data/        ingestão e split referência / produção
  contracts/   data contracts (Pandera)
  model/       treino do baseline e predição
  drift/       simulação de drift e relatórios Evidently
  monitoring/  logs estruturados e métricas no MLflow
reports/       relatórios HTML gerados
docs/          documentação complementar
```

## 3. Como executar

### Pré-requisitos

- [uv](https://docs.astral.sh/uv/) (gerencia Python 3.12 e dependências)
- Dataset **Give Me Some Credit** ([Kaggle](https://www.kaggle.com/c/GiveMeSomeCredit/data)): copiar `cs-training.csv` e `Data Dictionary.xls` para `data/raw/`

### Instalação

```bash
uv sync
```

<!-- Comandos de execução de cada etapa serão adicionados aqui. -->

## 4. Dataset

<!-- Descrição das variáveis, variável alvo, separação Referência x Produção. -->

## 5. Etapa 1 — Validação de Dados e Contratos

<!-- Modelo baseline, regras do contrato, demonstração do lote inválido bloqueado. -->

## 6. Etapa 2 — Simulação e Detecção de Drift

<!-- Variáveis alteradas, testes estatísticos (PSI/KS), relatório Evidently. -->

## 7. Etapa 3 — Observabilidade de Pipelines e Modelos

<!-- MLflow, logs centralizados, métricas de saúde operacional e alertas. -->

## 8. Etapa 4 — Governança e LGPD

### 8.1 Tratamento de dados pessoais (PII)

### 8.2 Base legal para a decisão de crédito

### 8.3 Plano de retenção

### 8.4 Mitigação de vieses

## 9. Análise Causal da Degradação

<!-- Cadeia causal: choque econômico → mudança nas features → mudança na relação com inadimplência → impacto no negócio. -->

## 10. Lições Aprendidas

## 11. Equipe
