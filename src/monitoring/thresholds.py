"""Limiares dos alertas de observabilidade (Etapa 3).

Valores espelham os das etapas anteriores para que um alerta da Etapa 3 seja
consistente com o veredito do painel de drift (src/drift/stats.py):
PSI e KS. Os demais são limites operacionais, documentados em
docs/metricas_observabilidade.md.

Este módulo não importa bibliotecas de ML: o monitoramento roda só com a
biblioteca padrão do Python.
"""

# Drift estatístico (Etapa 2) — mesmos valores de src/drift/stats.py
PSI_MODERATE = 0.10
PSI_SIGNIFICANT = 0.25
KS_ALPHA = 0.05

# Qualidade de dados (Etapa 1)
QUARANTINE_WARN_RATE = 0.005  # 0,5% dos registros de um lote em quarentena
W3_SHARE_WARN = 0.05  # aviso W3 (uso de rotativo > 100%) em 5% ou mais do lote

# Desempenho do modelo (controle x drift, mesmos clientes)
AUC_DROP_WARN = 0.05
AUC_DROP_CRITICAL = 0.10
APPROVED_DEFAULT_INCREASE_WARN = 0.01  # +1 p.p. na inadimplência da carteira aprovada
