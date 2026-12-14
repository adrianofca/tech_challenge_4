# Credit Risk Observability — Tech Challenge Fase 4 (FIAP MLET)

Camada de sustentação e confiabilidade para um modelo de *Credit Scoring* em produção: contratos de dados, detecção de drift, observabilidade e governança (LGPD).

> 🚧 Em desenvolvimento — documentação completa será consolidada ao final do projeto.

## Como executar

### Pré-requisitos

- [uv](https://docs.astral.sh/uv/) (instala o Python 3.12 e as dependências)
- Dataset **Give Me Some Credit** ([Kaggle](https://www.kaggle.com/c/GiveMeSomeCredit/data)): copiar `cs-training.csv` e `Data Dictionary.xls` para `data/raw/`

### Passo a passo

```bash
uv sync                                    # instala o ambiente

# Pipeline completo (Etapas 1 a 3) com log de execução e registro no MLflow
uv run python -m src.pipeline              # --no-mlflow para não registrar no MLflow
uv run mlflow ui --backend-store-uri sqlite:///mlflow.db

# Ou etapa por etapa:
uv run python -m src.data.explore          # perfil e anomalias -> reports/exploracao_dados.md (fora do pipeline)

# Etapa 1 — Dados, contrato e modelo baseline
uv run python -m src.data.split            # split Referência (70%) / Produção (30%)
uv run python -m src.contracts.schema      # exporta o contrato -> contracts/credit_contract_v1.yaml
uv run python -m src.contracts.validate    # saneia as bases pelo contrato -> *_clean.csv
uv run python -m src.model.train           # treina o baseline -> models/ e reports/model_baseline.md
uv run python -m src.contracts.bad_batch   # demonstra o contrato bloqueando lotes ruins

# Etapa 2 — Simulação e detecção de drift
uv run python -m src.drift.simulate        # 6 lotes mensais com data + concept drift
uv run python -m src.drift.predictions     # controle x drift por mês -> predictions.md e .json
uv run python -m src.drift.report          # Evidently (PSI quantis, KS) -> drift_metrics.json + HTMLs
uv run python -m src.drift.summary         # painel mensal e concept drift -> drift_summary.md

# Etapa 3 — Observabilidade (reavalia sobre os artefatos atuais)
uv run python -m src.monitoring.run        # painel, alertas, logs e saúde -> reports/observability/ + MLflow

# Testes
uv run pytest
```
