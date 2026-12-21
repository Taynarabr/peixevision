# peixevision (SDK Python)

Identificação de espécies de peixes amazônicos por foto, **offline** (ONNX Runtime, só CPU).

```bash
pip install -e sdk/python          # a partir da raiz do repositório
```

```python
from peixevision import PeixeVision

pv = PeixeVision("backend/modelo")      # pasta gerada pelo treino
r = pv.identificar("tambaqui.jpg")      # caminho, bytes ou PIL.Image
print(r["decisao"], r["especie"]["nome_popular"] if r["especie"] else "-", r["confianca"])
for alerta in r["alertas"]:
    print(alerta["texto"])
```

Linha de comando:
```bash
peixevision identificar foto.jpg --modelo backend/modelo --mapa cam.jpg
peixevision identificar pasta_de_fotos/ --modelo backend/modelo --csv resultados.csv
peixevision especies --modelo backend/modelo
peixevision especie tambaqui
```

Resultado de `identificar`: `decisao` (`identificado` | `incerto` | `fora_do_escopo`), `mensagem`, `especie` (ficha completa ou `None`), `confianca` (calibrada), `similaridade`, `top3`, `mapa_atencao` (CAM em data URL JPEG), `avisos_imagem`, `alertas` (defeso, tamanho mínimo, conservação), `versao_modelo`, `tempo_ms`.
