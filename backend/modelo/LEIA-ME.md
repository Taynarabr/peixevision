# Pasta do modelo

Preenchida automaticamente por `treinamento/treinar.py` (ou descompactando `modelo_peixevision.zip` do Drive aqui em `backend/`):

| Arquivo | Conteúdo |
|---|---|
| `peixevision.onnx` | rede neural exportada (saídas: `logits`, `mapas`, `embedding`) |
| `config.json` | classes, pré-processamento, temperatura de calibração e limiares |
| `centroides.npy` | centróide dos embeddings de treino de cada espécie |
| `pesos_fc.npy` | pesos da camada final, usados no mapa de ativação (CAM) |
| `especies.json` | dossiês de todas as espécies (usado pelo SDK Python e pela API) |
| `modelo_mobile.json` | pacote para o SDK React Native (vai para `app/assets/modelo/`) |
| `fotos_ref/` | foto de referência de cada espécie (licença CC, crédito no dossiê) |
| `metricas.json`, `RESULTADOS.md`, `figuras/` | avaliação no conjunto de teste |
| `historico_treino.csv`, `predicoes_teste.csv` | registros do experimento |

Sem esses arquivos o backend sobe normalmente, mas `/api/identificar` responde 503.
