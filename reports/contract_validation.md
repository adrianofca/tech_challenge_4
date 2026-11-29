# Evidência — Contrato de Dados interceptando lotes inválidos

> Gerado por `src/contracts/bad_batch.py` · Contrato `v1.0.0` (`contracts/credit_contract_v1.yaml`)

## Regras do contrato

| ID | Severidade | Regra |
| --- | --- | --- |
| R1 | Rígida | Estrutura: colunas obrigatórias presentes e com tipo correto |
| R2 | Rígida | age entre 18 e 100 |
| R3 | Rígida | monthly_income não nula e >= 0 |
| R4 | Rígida | atrasos (30-59, 60-89, 90+) entre 0 e 20 (bloqueia códigos sentinela 96/98) |
| R5 | Rígida | revolving_utilization entre 0 e 10 |
| R6 | Rígida | dependents não nulo, entre 0 e 20 |
| R7 | Rígida | serious_dlqin2yrs em {0, 1} |
| R8 | Rígida | sem registros duplicados (features + alvo) e record_id único |
| R9 | Rígida | debt_ratio >= 0 e coerente com a renda declarada (<= 10) |
| W1 | Aviso | monthly_income > 100.000 (renda atípica) |
| W2 | Aviso | age > 90 (idade atípica) |
| W3 | Aviso | revolving_utilization > 1 (uso acima do limite de crédito) |
| B1 | Lote | lote com pelo menos 100 registros |
| B2 | Lote | taxa de registros inválidos <= 5% |

## Cenários de ingestão

### A. Lote com um erro injetado por regra

- **Esperado:** registros inválidos em quarentena; lote segue (taxa < 5%)
- **Status:** `APPROVED_WITH_QUARANTINE`
- **Motivo:** 8 registro(s) em quarentena (0.80%)
- **Registros:** 1000 recebidos · 992 aceitos · 8 em quarentena (0.80%)
- **Violações por regra:** `{'R2': 1, 'R3': 1, 'R4': 1, 'R5': 1, 'R6': 1, 'R7': 1, 'R8': 1, 'R9': 1}`
- **Avisos por regra:** `{'W1': 3, 'W3': 21}`

| Linha | Erro injetado | Regra esperada | Regra(s) detectada(s) | Ação |
| --- | --- | --- | --- | --- |
| 0 | Cliente menor de idade (age = 15) | R2 | ✅ R2 | Quarentena |
| 1 | Renda mensal ausente | R3 | ✅ R3 | Quarentena |
| 2 | Código sentinela 98 em atrasos 90+ | R4 | ✅ R4 | Quarentena |
| 3 | Uso de crédito rotativo implausível (50.708) | R5 | ✅ R5, W3 | Quarentena |
| 4 | Número de dependentes ausente | R6 | ✅ R6 | Quarentena |
| 5 | Rótulo inválido (alvo = 2) | R7 | ✅ R7 | Quarentena |
| 6 | Dívida 5.000x a renda (debt_ratio incoerente) | R9 | ✅ R9 | Quarentena |
| 8 | Registro duplicado (cópia da linha 7) | R8 | ✅ R8 | Quarentena |
| 9 | Renda atípica de 150.000 (aviso, não bloqueia) | W1 | ✅ W1 | Aceito (apenas log) |

### B. Lote bruto do sistema legado

- **Esperado:** lote BLOQUEADO por excesso de registros inválidos (B2)
- **Status:** `BLOCKED`
- **Motivo:** B2: 19.8% de registros inválidos (> 5%)
- **Registros:** 1000 recebidos · 0 aceitos · 198 em quarentena (19.80%)
- **Violações por regra:** `{'R2': 1, 'R3': 183, 'R5': 1, 'R6': 28, 'R9': 15}`
- **Avisos por regra:** `{'W2': 10, 'W3': 26}`

### C. Quebra de schema (coluna ausente)

- **Esperado:** lote BLOQUEADO por falha estrutural (R1)
- **Status:** `BLOCKED`
- **Motivo:** Falha estrutural (R1): monthly_income
- **Registros:** 1000 recebidos · 0 aceitos · 1000 em quarentena (100.00%)
- **Violações por regra:** `{'R1': 1}`
- **Avisos por regra:** `{'W3': 20}`
