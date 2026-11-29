# Registro de Decisões

Decisões técnicas e de governança tomadas ao longo do projeto, com justificativa.
Base para a consolidação do README final.

| ID | Data | Etapa | Decisão | Justificativa |
| --- | --- | --- | --- | --- |
| D1 | 2026-11-29 | Setup | Dataset **Give Me Some Credit** (Kaggle, 150 mil registros) | Atende o mínimo de 5.000 amostras (German Credit tem só 1.000). Possui renda, dívida e atrasos — variáveis sensíveis a choques econômicos. Lending Club avaliado e descartado: volume (1,6 GB), risco de *data leakage* e viés de maturação exigiriam esforço desproporcional. |
| D2 | 2026-11-29 | Setup | **Pandera** para data contracts | Schema em Python puro, leve, mensagens de falha detalhadas por registro; Great Expectations (GX 1.x) é mais verboso para o escopo. |
| D3 | 2026-11-29 | Setup | **MLflow** para observabilidade | Roda localmente sem infraestrutura; centraliza métricas, parâmetros e artefatos HTML por execução. |
| D4 | 2026-11-29 | Setup | Python **3.12** via `uv`; `pandas < 3` | Python 3.14 da máquina pode não ser suportado por todas as libs. Evidently 0.7.x é incompatível com pandas 3 (`ImportError`). |
| D5 | 2026-11-29 | Setup | Dados nunca versionados no Git (`data/raw`, `data/processed`, `data/quarantine`) | LGPD — minimização e controle de acesso; o repositório guarda apenas código, contratos, modelos e relatórios agregados. |
| D6 | 2026-11-29 | 1 | Split **estratificado 70/30** (semente 42) em Referência/Produção; colunas renomeadas para `snake_case`; índice original mantido como `record_id` | Separação clara exigida pelo enunciado; mesma taxa de inadimplência (6,68%) nas duas bases; `record_id` garante rastreabilidade de cada registro. |
| D7 | 2026-11-29 | 1 | Renda nula é **rejeitada** (não imputada) | Segue o exemplo do enunciado ("renda não pode ser nula"). Elimina também um defeito do sistema de origem: em 27.904 dos 29.731 registros sem renda, o `debt_ratio` é a dívida absoluta (divisão por 1), e não uma razão. |
| D8 | 2026-11-29 | 1 | Contrato com **9 regras rígidas (R1–R9), 3 avisos (W1–W3) e 2 regras de lote (B1–B2)**, exportado em YAML versionado (`v1.0.0`) | Vai além do mínimo de 3 regras; separa dado inválido (bloqueia) de dado suspeito (só alerta — sinal precoce de drift). Checks customizados registrados na API de extensões do Pandera para serem serializáveis. |
| D9 | 2026-11-29 | 1 | Política **híbrida** de ingestão: quarentena por registro; bloqueio do lote se falha estrutural, < 100 registros ou > 5% inválidos | Mais realista que bloqueio total; demonstra os dois comportamentos (quarentena e bloqueio). |
| D10 | 2026-11-29 | 1 | Duas políticas: **gate** (ingestão de produção) e **curation** (saneamento único de base histórica). Referência e Produção foram saneadas; a Produção bruta é usada no cenário B de bloqueio | A base de origem tem ~20% de registros inválidos — sem saneamento, qualquer lote seria bloqueado e não haveria dados para simular drift. |
| D11 | 2026-11-29 | 1 | Coluna alvo **opcional** no contrato | Lotes de scoring em tempo real não têm rótulo; ele só chega depois (feedback de inadimplência). |
| D12 | 2026-11-29 | 1 | Baseline **XGBoost** com `scale_pos_weight`, holdout 80/20, ponto de corte pelo **critério KS**, importância por permutação | Desbalanceamento (6,7%) tratado sem reamostragem. Resultado: AUC 0,861 · Gini 0,722 · KS 0,564. **Limitação:** Brier 0,14 — score ordena bem mas não é probabilidade calibrada (efeito do `scale_pos_weight`); calibração fica como melhoria futura. |
| D13 | 2026-11-29 | 1 | Modelo versionado em `models/` com metadados de linhagem (sha256 dos dados de treino, versão do contrato, hiperparâmetros, corte) | Reprodutibilidade e auditabilidade (governança); artefato pequeno (~800 KB). |
| D14 | 2026-11-29 | — | README mínimo durante o desenvolvimento; documentação completa consolidada no final a partir deste registro | Escrever uma única vez sem perder as justificativas das decisões. |
