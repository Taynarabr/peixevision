# PeixeVision — Documentação técnica

**Projeto 6 — Sistema Inteligente de Identificação de Espécies de Peixes Amazônicos**
Disciplina de Inteligência Artificial · IFAM Campus Parintins · 2026
Responsável: Taynara Batista Ribeiro · Professor: Ronem Lavareda

---

## 1. Problema
Na Amazônia, centenas de espécies de peixes são pescadas e vendidas, e várias são muito parecidas (tambaqui × pirapitinga × pacu, por exemplo). Identificar a espécie corretamente importa para:
* **o pescador e o feirante**, que precisam saber se a espécie está em **defeso** ou abaixo do tamanho mínimo;
* **o consumidor e o turista**, que querem saber o que estão comprando;
* **a fiscalização e a pesquisa**, que dependem de registros corretos.

Esse conhecimento costuma ficar com especialistas e pescadores experientes.

## 2. Objetivo
Desenvolver uma prova de conceito que, a partir de uma **fotografia**, identifique a espécie entre o **maior número possível de peixes da região amazônica** (todas as espécies com fotos públicas suficientes), mostre a **confiança real** da classificação, **reconheça quando não sabe** e apresente informações úteis da espécie, inclusive a situação de defeso na data da consulta.

## 3. Tecnologias

| Camada | Tecnologia | Por quê |
|---|---|---|
| Treino | Python, **PyTorch**, torchvision, scikit-learn, Google Colab (GPU T4) | padrão da área, GPU gratuita |
| Modelos | **EfficientNet-B0** (escolhido), MobileNetV3-Large e ResNet-50 (comparação) | ótima relação acurácia × tamanho |
| Exportação | **ONNX** + ONNX Runtime | o mesmo modelo roda no celular, no PC e no servidor, sem PyTorch |
| SDK Python | pacote `peixevision` (ONNX Runtime, NumPy, Pillow) + CLI | IA reutilizável em qualquer programa |
| SDK móvel | `peixevision-react-native` (onnxruntime-react-native, expo-image-manipulator, jpeg-js) | inferência **nativa e offline** no Android/iOS |
| Backend | **FastAPI**, Uvicorn, SQLite (usa o SDK Python) | API documentada automaticamente em `/docs` |
| Interfaces | **React Native (Expo)**, app compilado (EAS/APK) + página web | demonstração no celular, mesmo sem internet, e no projetor |
| Treino na nuvem | Google Colab + **Google Drive** (código, cache da base e dos dossiês, modelos) | treino reprodutível sem uploads manuais |

## 4. Base de dados
Ver [`BASE_DE_DADOS.md`](BASE_DE_DADOS.md). Em resumo, **só fontes públicas**:
* **Imagens:** iNaturalist, só observações *research grade* com licença Creative Commons (créditos em `dados/creditos.csv`). No modo amplo, as espécies são descobertas automaticamente na região amazônica e filtradas pela base científica **Amazon Fish**.
* **Divisão por observação** em treino/validação/teste (70/15/15), sem vazamento.
* **Fora do escopo:** espécies raras (abaixo do mínimo de fotos), usadas só para avaliar a rejeição.
* **Dossiês:** 20 fichas curadas (biologia, pesca, culinária e receitas) + fichas automáticas para todas as classes (iNaturalist, Wikipédia, IUCN, ocorrências, foto CC).

| Conjunto | Nº de imagens |
|---|---|
| Classes (espécies) | *preencher com `backend/modelo/RESULTADOS.md`* |
| Treino | |
| Validação | |
| Teste | |
| Fora do escopo | |

## 5. Metodologia

### 5.1 Pipeline de inferência
1. **Recepção da foto** (JSON base64 ou multipart) e correção da orientação EXIF.
2. **Verificação de qualidade**: resolução, brilho e nitidez (variância do Laplaciano). Gera avisos para o usuário.
3. **Pré-processamento** idêntico ao da avaliação: redimensiona o menor lado para 256 px, recorta o centro em 224×224, normaliza com média/desvio do ImageNet.
4. **TTA (test-time augmentation):** a rede vê a foto original e a espelhada, e os resultados são combinados pela média.
5. **Classificação:** a CNN devolve *logits*, os mapas da última convolução e o *embedding* (vetor de 1.280 números).
6. **Calibração:** `confiança = softmax(logits / T)`, com T aprendido na validação.
7. **Decisão:** compara a confiança e a similaridade de cosseno entre o embedding e o centróide da espécie com dois limiares:
   * os dois acima do limiar → **identificado**;
   * só um acima → **incerto** (mostra as alternativas e pede outra foto);
   * nenhum → **fora do escopo** (não afirma a espécie).
8. **Explicação (CAM):** `CAM = Σ_k w_k · A_k` (pesos da camada final × mapas da última convolução), mostrado como mapa de calor sobre a foto.
9. **Ficha + alertas:** busca a espécie na base de conhecimento e calcula se ela está em defeso na data de hoje (fuso do Amazonas).
10. **Histórico:** salva o resultado e a foto. O usuário pode confirmar ou corrigir, o que gera a **acurácia em campo**.

### 5.1.1 Arquitetura de software: SDKs e execução nativa
A IA não fica presa a um servidor. O treino gera um **pacote de modelo** (`peixevision.onnx` + `modelo_mobile.json`/`config.json`, centróides e pesos para o CAM). Três consumidores usam o pacote com **a mesma lógica**:

| Onde roda | Componente | Observação |
|---|---|---|
| Celular, offline | SDK React Native → ONNX Runtime nativo (Android/iOS) | pré-processamento com `expo-image-manipulator` e `jpeg-js`; CAM desenhado com componentes nativos |
| Computador | SDK Python (`pip install`) + CLI `peixevision` | identificação de uma foto ou de pastas inteiras (CSV) |
| Servidor | FastAPI, que usa o SDK Python | histórico/feedback centralizados e interface web |

A equivalência entre os SDKs é verificada por testes: as regras de defeso em JavaScript e em Python dão os mesmos resultados para as mesmas datas. O app escolhe o modo **📱 no aparelho** (padrão) ou **🖥️ servidor**. Se o modo nativo não estiver disponível (ex.: Expo Go), ele passa sozinho para o modo servidor.

### 5.1.2 Classificação hierárquica (espécie → gênero)
Com muitas espécies parecidas (ex.: vários tucunarés *Cichla*), a probabilidade se divide entre irmãs. O sistema soma as probabilidades das espécies de cada **gênero**. Se a espécie não passa nos limiares, mas o gênero sim (soma ≥ limiar e embedding próximo de alguma espécie do gênero), a resposta é **"gênero identificado"**, com a lista das espécies possíveis e os alertas de defeso de cada uma. A métrica **acurácia no nível de gênero** é reportada junto com a acurácia da espécie.

### 5.1.3 Dossiê de cada espécie
`gerar_dossies.py` junta, para cada classe: a ficha curada (quando existir para a espécie ou o gênero), os dados do iNaturalist (nome em português, família, ordem, IUCN), o resumo da Wikipédia em português, pontos de ocorrência e uma foto de referência CC. O app e a web mostram o dossiê em seções: identificação, onde e como vive, pesca e conservação (com verificador de tamanho mínimo), cozinha (receitas) e curiosidades, além do calendário do defeso e da busca por nome.

### 5.2 Treinamento (transferência de aprendizado)
* A rede pré-treinada no ImageNet tem a cabeça trocada por `Pooling global → Dropout(0,3) → Linear(n_classes)`.
* **Fase 1** (3 épocas): só a cabeça é treinada, com o extrator congelado.
* **Fase 2** (até 20 épocas): ajuste fino da rede inteira com AdamW, LR 2e-4 no extrator e 2e-3 na cabeça, *cosine annealing* e parada antecipada (paciência 5) pelo **F1 macro da validação**.
* **Perda:** entropia cruzada com **pesos por classe** (a base é desbalanceada) e *label smoothing* 0,1.
* **Aumento de dados:** recorte aleatório redimensionado, espelhamento, rotação ±15°, TrivialAugmentWide e apagamento aleatório.
* Precisão mista (AMP) na GPU.
* **Seleção de arquitetura:** treina EfficientNet-B0, MobileNetV3-Large e ResNet-50 e escolhe a de maior F1 na **validação**. O teste só é usado para relatar o resultado final.

### 5.3 Pós-treino
* **Temperature Scaling** (Guo et al., 2017): um único parâmetro T, otimizado por L-BFGS na validação. Medido pelo ECE (*Expected Calibration Error*) antes e depois.
* **Centróides:** média normalizada dos embeddings de treino de cada espécie.
* **Limiares de rejeição:** escolhidos para aceitar 95% das fotos de validação (percentil 5 da confiança e da similaridade).
* **Exportação ONNX** com 3 saídas, verificada contra o PyTorch com ONNX Runtime.

### 5.4 Avaliação
* **Classificação (teste):** acurácia, acurácia top-3, precisão, recall e F1 (macro, ponderado e por espécie), matriz de confusão.
* **Calibração:** ECE e diagrama de confiabilidade.
* **Rejeição de desconhecidos:** AUROC de quatro critérios (MSP, energia, similaridade, combinado) e a proporção identificado/incerto/fora do escopo em fotos conhecidas e desconhecidas.
* **Cobertura × acurácia:** quanto a acurácia sobe quando o sistema pode se recusar a responder nas fotos menos confiantes.
* **t-SNE dos embeddings** e grade com **exemplos de erros** para análise qualitativa.
* **Comparação de arquiteturas:** F1, número de parâmetros e latência em CPU.
* **Em campo:** acurácia a partir do feedback dos usuários durante a demonstração.

## 6. Resultados
> Gerados automaticamente em `backend/modelo/RESULTADOS.md` e `metricas.json` após o treino. Copie as tabelas e figuras para cá.

| Métrica (teste) | Valor |
|---|---|
| Acurácia | |
| Acurácia top-3 | |
| Acurácia top-5 | |
| Acurácia no nível de gênero | |
| Precisão macro | |
| Recall macro | |
| F1 macro | |
| ECE antes → depois | |
| AUROC fora do escopo (combinado) | |

Figuras sugeridas: `matriz_confusao.png`, `metricas_por_especie.png`, `calibracao.png`, `fora_do_escopo.png`, `comparativo_arquiteturas.png`, `exemplos_erros.png`.

**Análise sugerida:** quais pares de espécies o modelo mais confunde (espera-se tambaqui × pirapitinga e pacu × piranha) e por quê; o efeito da calibração; quantas fotos desconhecidas foram rejeitadas e quantas passaram como "identificado".

## 7. Limitações
* **Escopo fechado:** só as espécies com fotos públicas suficientes viram classes; espécies raras ficam de fora. A rejeição reduz, mas não elimina, o risco de uma espécie desconhecida ser confundida com uma conhecida.
* **Viés da base:** muitas fotos do iNaturalist são de peixes vivos na água ou em aquário, diferentes de um peixe na banca da feira, e espécies ornamentais têm mais fotos que espécies comerciais.
* **Muitas classes:** com mais de 100 espécies e poucas fotos por classe, a acurácia exata cai. Por isso o projeto também reporta top-3/top-5 e acerto do gênero, e o app responde no nível de gênero quando a espécie é incerta.
* **Dossiês automáticos:** dependem da Wikipédia e do iNaturalist. Receitas e regras de pesca só existem para as 20 espécies curadas e os seus gêneros.
* **Híbridos de piscicultura** (tambacu, tambatinga) são comuns no mercado e podem ser classificados como tambaqui ou pirapitinga.
* **Classes desbalanceadas:** algumas espécies têm poucas fotos licenciadas.
* **Fotos parciais** (só a cabeça, postas, peixe tratado) não são o caso de uso previsto.
* **Regras de pesca** mudam. A base mostra a fonte, mas não substitui a consulta à norma vigente.
* **CAM** mostra a região usada pela rede, não uma explicação causal completa.
* O modo offline exige compilar o app (EAS ou Android Studio), pois o Expo Go não carrega o ONNX Runtime. O modelo fp32 ocupa ≈16 MB no APK. Uma quantização int8 é trabalho futuro.
* O redimensionamento no celular usa o algoritmo de imagem da plataforma, que pode diferir levemente do Pillow usado no treino. As probabilidades podem variar em poucas casas decimais entre o celular e o servidor.

## 8. Diferencial da solução
1. **Honestidade do modelo:** confiança calibrada e rejeição de peixes desconhecidos, ambas medidas com métricas próprias (ECE e AUROC).
2. **Explicabilidade:** mapa de atenção (CAM) em cada resposta.
3. **Dossiê completo de cada espécie:** biologia, onde vive, mapa de ocorrência, regras de pesca, receitas e modo de preparo, para todas as espécies do modelo.
4. **Utilidade local:** alerta de **defeso calculado para o dia da consulta**, tamanho mínimo e status de conservação. É informação que o pescador de Parintins usa de verdade.
5. **IA embarcada e reutilizável:** SDKs Python e React Native, com o modelo rodando **nativamente no celular, sem internet**, o que importa em rios e comunidades sem sinal.
6. **Aprendizado contínuo:** o feedback do usuário vira métrica de campo e dados para retreino.
7. **Experimento comparativo** entre três arquiteturas, com custo computacional.
8. **Rastreabilidade dos dados:** créditos e licença de cada imagem.

## 9. Trabalhos e sistemas relacionados
1. **ROBILLARD, A. J. et al.** Application of a deep learning image classifier for identification of Amazonian fishes. *Ecology and Evolution*, v. 13, e9987, 2023. DOI: 10.1002/ece3.9987. — U-Net (ResNet-34) remove o fundo e uma ResNet-101 classifica 33 gêneros, com 97,9% de acurácia na validação. Diferenças: o PeixeVision usa espécies comerciais do Amazonas brasileiro, calibração, rejeição e uma aplicação para o usuário final.
2. **Nyckel — Amazonian Fishes Identifier** (nyckel.com/pretrained-classifiers/amazonian-fishes-identifier). Classificador comercial pré-treinado. Não informa métricas nem rejeita espécies desconhecidas.
3. **iNaturalist / Seek** — identificação automática de seres vivos por foto em escala global. É genérico e não traz informação regional de pesca.
4. *Classificação de espécies de peixe utilizando redes neurais convolucionais*, arXiv:1905.03642, 2019.

## 10. Referências técnicas
* TAN, M.; LE, Q. EfficientNet: Rethinking Model Scaling for Convolutional Neural Networks. ICML, 2019.
* HOWARD, A. et al. Searching for MobileNetV3. ICCV, 2019.
* HE, K. et al. Deep Residual Learning for Image Recognition. CVPR, 2016.
* GUO, C. et al. On Calibration of Modern Neural Networks. ICML, 2017.
* HENDRYCKS, D.; GIMPEL, K. A Baseline for Detecting Misclassified and Out-of-Distribution Examples in Neural Networks. ICLR, 2017.
* LIU, W. et al. Energy-based Out-of-distribution Detection. NeurIPS, 2020.
* ZHOU, B. et al. Learning Deep Features for Discriminative Localization (CAM). CVPR, 2016.
* SANTOS, G. M.; FERREIRA, E. J. G.; ZUANON, J. A. S. Peixes comerciais de Manaus. INPA.
* FROESE, R.; PAULY, D. (eds.). FishBase. www.fishbase.se
