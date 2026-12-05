# Predições — Referência x Produção

> Gerado por `src/drift/predictions.py`.

| base | registros | score_médio | aprovação | inadimplência_real | auc | ks | precision | recall |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Referência | 82517 | 0.3193 | 75.35% | 6.97% | 0.8806 | 0.5969 | 0.2266 | 0.8017 |
| Produção sem drift (controle) | 35252 | 0.3173 | 75.65% | 6.87% | 0.8546 | 0.5576 | 0.2144 | 0.76 |
| Produção com drift | 35252 | 0.3557 | 68.45% | 6.87% | 0.851 | 0.5456 | 0.178 | 0.8178 |

- **Referência** inclui os dados de treino: suas métricas são otimistas e servem
  apenas como base de distribuição, não de desempenho.
- **Controle x drift**: mesmos clientes e rótulos; a diferença vem só do drift.
