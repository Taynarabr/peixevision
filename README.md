# 🐟 PeixeVision

**Sistema Inteligente de Identificação de Espécies de Peixes Amazônicos**
Projeto Final de Inteligência Artificial — IFAM Campus Parintins, 2026 · Taynara Batista Ribeiro

O usuário fotografa um peixe e o sistema informa a espécie mais provável, a **confiança real e calibrada** do modelo, as 3 espécies mais parecidas, **onde a rede neural "olhou"** para decidir e uma ficha da espécie (características, habitat, alimentação, conservação e **se está em período de defeso hoje**). Quando o peixe não é uma das espécies conhecidas, o sistema **diz que não sabe** em vez de inventar uma resposta.

A IA está empacotada em **SDKs**: roda **nativamente no celular, offline** (SDK React Native + ONNX Runtime), em qualquer computador (SDK Python) ou atrás de uma API (FastAPI).

```
                       ┌─────────────────────────── Treino (Colab + Google Drive) ───────────────────────────┐
                       │ iNaturalist (CC) + Amazon Fish → PyTorch → EfficientNet-B0 × MobileNetV3 × ResNet   │
                       │ → calibração, centróides, limiares → peixevision.onnx + modelo_mobile.json          │
                       └──────────────┬──────────────────────────────────────────────┬─────────────────────┘
                                      │                                              │
             ┌────────────────────────▼─────────────┐              ┌─────────────────▼─────────────────────┐
             │ SDK React Native (sdk/react-native)  │              │ SDK Python (sdk/python, pip)          │
             │ ONNX Runtime nativo · offline        │              │ ONNX Runtime · CPU · CLI              │
             └────────────────────────┬─────────────┘              └─────────────────┬─────────────────────┘
                                      │                                              │
             ┌────────────────────────▼─────────────┐   HTTP/JSON  ┌─────────────────▼─────────────────────┐
             │ App PeixeVision (Android/iOS)        │ ◀──────────▶ │ Backend FastAPI + interface web       │
             │ modo 📱 no aparelho | 🖥️ servidor     │  (opcional)  │ histórico/feedback SQLite             │
             └──────────────────────────────────────┘              └───────────────────────────────────────┘
```

## O que vai além do pedido

| Pedido no enunciado | O que o PeixeVision faz |
|---|---|
| Confiança = saída real do modelo | Confiança **calibrada** (Temperature Scaling) + diagrama de confiabilidade e ECE |
| Informar limitação quando o peixe não é contemplado | Rejeição com **dois critérios** (confiança + similaridade de embeddings), avaliada com **AUROC** num conjunto de peixes que o modelo nunca viu |
| Classificar a espécie | **Mapa de ativação (CAM)** mostrando a região da foto que levou à decisão |
| Métricas | Acurácia, top-3, precisão, recall, F1 (macro e por espécie), matriz de confusão, t-SNE, curva cobertura × acurácia, **comparação de 3 arquiteturas** |
| Aplicação web/mobile | **App nativo que roda a IA offline no celular**, + modo servidor + interface web |
| Código organizado | IA reutilizável como **SDK** (Python e React Native), com testes |
| Selecionar um conjunto de espécies | **Modo amplo:** descobre sozinho todas as espécies de peixes com fotos públicas na Amazônia (filtradas pela base científica Amazon Fish), mais resposta no **nível de gênero** quando a espécie é incerta |
| Informações da espécie | **Dossiê completo:** biologia, onde e como vive, mapa de ocorrência, registros perto de Parintins, regras de pesca com **verificador de tamanho mínimo**, **calendário do defeso**, **culinária com receitas** e foto de referência |
| Histórico | Histórico com fotos + **feedback do usuário** → "acurácia em campo" e fotos rotuladas para **retreino** |

## Estrutura

```
peixevision/
├── dados/especies.json             # 20 dossiês curados (biologia, pesca, culinária e receitas)
├── treinamento/
│   ├── PeixeVision_Colab.ipynb     # treino no Colab lendo/salvando tudo no Google Drive
│   ├── baixar_dataset.py           # descobre as espécies amazônicas e monta a base (iNaturalist CC + Amazon Fish)
│   ├── gerar_dossies.py            # dossiê de cada espécie (curado + iNaturalist + Wikipédia + ocorrências)
│   ├── treinar.py                  # treino, avaliação, calibração, rejeição, figuras, ONNX
│   └── exportar_mobile.py          # pacote do modelo para o celular (modelo_mobile.json)
├── sdk/
│   ├── python/                     # SDK Python  — pip install -e sdk/python  (+ CLI `peixevision`)
│   └── react-native/               # SDK React Native/Expo — inferência no aparelho
├── backend/                        # FastAPI (usa o SDK Python) + interface web + testes
├── app/                            # app Expo: modo offline (SDK RN) ou servidor
└── docs/                           # documentação técnica, base de dados, roteiro da apresentação
```

## Como executar

### 1. Treinar (Google Colab + Drive)
1. No Google Drive, crie a pasta **`PeixeVision`** e coloque nela o **`peixevision.zip`** (uma vez só).
2. Escolha o modo no notebook: `amplo` (máximo de espécies) ou `comercial` (20 espécies). Não precisa de fotos próprias.
3. Abra `treinamento/PeixeVision_Colab.ipynb` no Colab, ative a **GPU T4** e execute as células em ordem.
   * 1ª vez: descobre as espécies, baixa as imagens, gera os dossiês e salva `PeixeVision/dataset/base_<modo>.zip` no Drive.
   * Próximas vezes: só reaproveita a base do Drive.
4. O modelo fica em `PeixeVision/modelos/ultimo/`:
   * `modelo_peixevision.zip` → descompacte em `backend/` (servidor e SDK Python);
   * `modelo_app.zip` → descompacte em `app/assets/` (modelo dentro do app).

### 2. App nativo com a IA no celular (offline)
O ONNX Runtime tem código nativo, então **o modo offline não roda no Expo Go**: é preciso gerar o app.

```bash
cd app
npm install
# opção A — APK na nuvem (não precisa de Android Studio; precisa de conta grátis em expo.dev)
npx eas-cli@latest login
npm run apk                 # = eas build -p android --profile preview  → link para baixar o .apk
# opção B — no computador com Android Studio e o celular no cabo USB
npx expo run:android
```
Sempre que treinar um modelo novo, atualize `app/assets/modelo/` e gere o app de novo.

### 3. Backend + interface web (opcional)
```bash
cd backend
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt                      # já instala o SDK Python
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
* Interface web: <http://localhost:8000> · API (Swagger): <http://localhost:8000/docs>
* No app, aba **Modelo → 🖥️ Servidor**, informe `http://IP_DO_COMPUTADOR:8000`. O modo servidor funciona até no Expo Go (`npx expo start`, depois `s` para Expo Go).
* Testes: `python testes/test_logica.py`

### 4. SDK Python (sem servidor)
```bash
pip install -e sdk/python
peixevision identificar foto.jpg --modelo backend/modelo --mapa cam.jpg
```
```python
from peixevision import PeixeVision
pv = PeixeVision("backend/modelo")
r = pv.identificar("foto.jpg")
```
Detalhes em [`sdk/python/README.md`](sdk/python/README.md) e [`sdk/react-native/README.md`](sdk/react-native/README.md).

## API (backend)

| Método | Rota | Descrição |
|---|---|---|
| GET | `/api/saude` | estado do servidor e do modelo |
| POST | `/api/identificar` | foto → espécie, confiança, top-3, CAM, avisos, alertas |
| GET | `/api/especies` · `/api/especies/{id}` | espécies contempladas e ficha completa |
| GET | `/api/historico` · `/api/historico/{id}` | histórico de identificações |
| POST | `/api/historico/{id}/feedback` | usuário confirma/corrige a espécie |
| GET | `/api/estatisticas` | totais, acurácia em campo, confusões mais comuns |
| GET | `/api/retreino/exportar` | ZIP com as fotos rotuladas pelos usuários |
| GET | `/api/modelo` | configuração, métricas e figuras do treino |

## Documentação
* [`docs/DOCUMENTACAO_TECNICA.md`](docs/DOCUMENTACAO_TECNICA.md) — problema, objetivo, tecnologias, dataset, metodologia, resultados, limitações, diferencial, referências
* [`docs/BASE_DE_DADOS.md`](docs/BASE_DE_DADOS.md) — de onde vêm as imagens e as informações das espécies (com links)
* [`docs/ROTEIRO_APRESENTACAO.md`](docs/ROTEIRO_APRESENTACAO.md) — roteiro da demonstração
* `backend/modelo/RESULTADOS.md` — gerado automaticamente com as métricas reais após o treino

## Licença e créditos
Código: MIT. Imagens: licenças Creative Commons dos autores no iNaturalist — veja `dados/creditos.csv`. As informações de pesca são educativas; confira sempre a norma vigente no IPAAM/IBAMA.
