# peixevision-react-native

SDK para **React Native / Expo** que identifica espécies de peixes amazônicos **no próprio celular**, sem internet e sem servidor. O modelo roda com o ONNX Runtime nativo do Android/iOS.

Faz o mesmo que o SDK Python e a API: pré-processamento igual ao do treino, TTA com espelhamento, confiança calibrada, rejeição de peixes fora do escopo, mapa de atenção (CAM), ficha da espécie e alerta de defeso.

## Instalação (projeto Expo)

```bash
npx expo install onnxruntime-react-native expo-image-manipulator expo-asset jpeg-js
npm install ../sdk/react-native            # ou o caminho/pacote publicado
```

`app.json`:
```json
{ "expo": { "plugins": ["onnxruntime-react-native"] } }
```

`metro.config.js` (o `.onnx` precisa ser tratado como asset):
```js
const { getDefaultConfig } = require('expo/metro-config');
const config = getDefaultConfig(__dirname);
config.resolver.assetExts.push('onnx');
module.exports = config;
```

> ⚠️ **Não funciona no Expo Go.** O ONNX Runtime tem código nativo, então é preciso gerar um app próprio: `npx expo run:android` (com Android Studio) ou `eas build -p android --profile preview` (gera um APK na nuvem).

## Uso

```js
import { PeixeVision, MapaAtencao } from 'peixevision-react-native';

const pv = await PeixeVision.carregar({
  modelo: require('./assets/modelo/peixevision.onnx'),
  dados: require('./assets/modelo/modelo_mobile.json'),
});

// uri/width/height vêm do expo-image-picker
const r = await pv.identificar(foto.uri, { largura: foto.width, altura: foto.height });

r.decisao        // 'identificado' | 'incerto' | 'fora_do_escopo'
r.especie        // ficha completa (ou null)
r.confianca      // probabilidade calibrada (0–1)
r.top3           // [{ id, nome_popular, confianca, similaridade }]
r.alertas        // defeso, tamanho mínimo, conservação
r.avisos_imagem  // foto escura, desfocada…

<MapaAtencao uri={r.uriRecorte} mapa={r.mapaAtencao} tamanho={160} />
```

Outras funções: `pv.listarEspecies()`, `pv.ficha(id)`, `pv.metricas`, `situacaoDefeso(regras, data)`.

## Arquivos do modelo

Gerados por `treinamento/treinar.py` (ou por `python treinamento/exportar_mobile.py` a partir de um modelo já treinado) e copiados para `app/assets/modelo/`:

| arquivo | conteúdo |
|---|---|
| `peixevision.onnx` | rede neural (≈16 MB com EfficientNet-B0) |
| `modelo_mobile.json` | classes, temperatura, limiares, centróides, pesos para o CAM, espécies e métricas |
