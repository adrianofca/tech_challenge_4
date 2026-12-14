"""Limiares próprios dos alertas de observabilidade (Etapa 3).

Os limiares de drift (PSI, KS) e o veredito por variável NÃO são repetidos aqui:
vêm de src/drift/stats.py, fonte única, para que o alerta e o painel da Etapa 2
nunca se contradigam. Justificativas em docs/metricas_observabilidade.md.
"""

# Qualidade de dados (Etapa 1)
QUARANTINE_WARN_RATE = 0.005  # 0,5% dos registros de um lote em quarentena
W3_SHARE_WARN = 0.05  # aviso W3 (uso de rotativo > 100%) em 5% ou mais do lote

# Desempenho do modelo, comparado à VALIDAÇÃO do modelo (metadados do treino)
AUC_DROP_WARN = 0.05
AUC_DROP_CRITICAL = 0.10
APPROVED_DEFAULT_INCREASE_WARN = 0.01  # +1 p.p. na inadimplência da carteira aprovada
APPROVED_DEFAULT_INCREASE_CRITICAL = 0.02  # +2 p.p.: prejuízo material na carteira

# Operação do pipeline (log de execução)
SLOW_STEP_FACTOR = 2.0  # etapa 2x mais lenta que a mediana das execuções anteriores
SLOW_STEP_MIN_SECONDS = 5.0  # abaixo disso, variação de tempo é ruído
