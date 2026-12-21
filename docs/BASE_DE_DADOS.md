# Base de dados do PeixeVision

O projeto usa **só fontes públicas**, sem fotos próprias. São duas bases:
* **imagens**, para treinar e avaliar a rede neural;
* **dossiês**, com o conhecimento sobre cada espécie exibido ao usuário.

## 1. Quais espécies entram no modelo

### Modo amplo (padrão): o máximo de espécies amazônicas
O `treinamento/baixar_dataset.py` monta a lista de espécies sozinho:
1. Consulta no iNaturalist **todas as espécies de peixes** (peixes ósseos + raias de água doce) com fotos *research grade* e licença Creative Commons dentro do retângulo que envolve a bacia amazônica.
2. Mantém só as espécies que constam na base científica **Amazon Fish** (Jézéquel et al., 2020: 2.406 espécies nativas válidas da bacia). Isso elimina espécies marinhas ou de outras bacias que caem no retângulo.
3. Toda espécie com pelo menos `--min-fotos` observações (padrão 40) vira uma **classe** (padrão: até 150 classes).
4. As espécies raras (poucas fotos) viram o conjunto **fora do escopo**, usado para medir se o sistema reconhece quando não sabe.

O número final de classes depende das fotos disponíveis no dia. O script e o notebook mostram a lista.

**Compromisso:** mais espécies dão mais cobertura, mas cada classe fica com menos fotos e a acurácia exata da espécie cai. Para compensar:
* o modelo informa o **top-3/top-5**;
* quando não consegue separar espécies muito parecidas, responde **no nível de gênero**;
* para priorizar a qualidade, aumente `--min-fotos` (ex.: 80) e reduza `--max-classes`.

### Modo comercial: 20 espécies com dossiê curado
`--modo comercial` usa só as espécies de `dados/especies.json`:

| id | Nome popular | Nome científico | Nível |
|---|---|---|---|
| tambaqui | Tambaqui | *Colossoma macropomum* | espécie |
| pirarucu | Pirarucu | *Arapaima gigas* | espécie |
| tucunare | Tucunaré | *Cichla* spp. | gênero |
| jaraqui | Jaraqui | *Semaprochilodus* spp. | gênero |
| pacu | Pacu | *Mylossoma* spp. | gênero |
| matrinxa | Matrinxã | *Brycon amazonicus* | espécie |
| pirapitinga | Pirapitinga | *Piaractus brachypomus* | espécie |
| piranha_caju | Piranha-caju | *Pygocentrus nattereri* | espécie |
| aruana | Aruanã | *Osteoglossum bicirrhosum* | espécie |
| surubim | Surubim/Caparari | *Pseudoplatystoma* spp. | gênero |
| bodo | Bodó | *Pterygoplichthys pardalis* | espécie |
| traira | Traíra | *Hoplias malabaricus* | espécie |
| curimata | Curimatã | *Prochilodus nigricans* | espécie |
| pescada | Pescada-branca | *Plagioscion squamosissimus* | espécie |
| mapara | Mapará | *Hypophthalmus* spp. | gênero |
| sardinha | Sardinha | *Triportheus* spp. | gênero |
| piraiba | Piraíba/Filhote | *Brachyplatystoma filamentosum* | espécie |
| dourada | Dourada | *Brachyplatystoma rousseauxii* | espécie |
| aracu | Aracu | *Leporinus*/*Schizodon* spp. | gênero |
| acara_acu | Acará-açu | *Astronotus* spp. | gênero |

## 2. Imagens

### 2.1 iNaturalist (licenças Creative Commons)
* **O que é:** plataforma de ciência cidadã (California Academy of Sciences + National Geographic) com milhões de observações fotografadas de seres vivos.
* **O que entra:** só observações **"research grade"**, cuja identificação foi confirmada pela comunidade, e só fotos com licença **CC0, CC-BY, CC-BY-NC e variações**.
* **Rastreabilidade:** cada foto fica em `dados/creditos.csv` com autor, licença e link da observação.
* **Sem vazamento:** divisão treino (70%) / validação (15%) / teste (15%) **por observação**.
* **Ocorrências:** as coordenadas e os locais das observações alimentam o mapa e os "locais de registro" do dossiê.
* **Velocidade:** as chamadas à API respeitam ~1 por segundo e as fotos são baixadas em paralelo.

### 2.2 Amazon Fish (filtro de espécies nativas)
Base científica de distribuição de peixes da bacia amazônica (tabelas de ocorrência, sem fotos). O script baixa a lista de espécies do Figshare e a usa como filtro. Se o download falhar, segue só com o recorte geográfico e avisa.

## 2.3 Outras bases públicas avaliadas

| Base | Conteúdo | Uso possível no projeto |
|---|---|---|
| **Smithsonian / Robillard et al. (2023)** — Figshare `doi.org/10.25573/data.c.5761097` | ~3.000 imagens (campo no rio Morona, Peru, + espécimes de museu), **33 gêneros**, imagens com fundo removido | trabalho relacionado; teste externo para gêneros em comum. Confira a licença no Figshare antes de usar no treino |
| **Roboflow Universe — "dataset-peixes-amazonicos"** | projeto de visão computacional com peixes amazônicos | possível fonte extra; a página não informa classes nem licença: verificar antes |
| **SIEPE-Dataset** (WCAMA/SBC) | fotos de pesca artesanal da bacia Araguaia-Tocantins para aprendizado de máquina | espécies em parte diferentes das do Amazonas; útil como referência |
| **FishBase** (fishbase.se) | fotos e dados de referência de quase todas as espécies | **só consulta** (as fotos têm direitos variados) |

## 3. Dossiês das espécies (`dados/especies.json` → `dados/dossies.json`)

**Dossiês curados** (`dados/especies.json`, 20 espécies comerciais): nomes populares, nome científico, família/ordem, descrição, características de reconhecimento, tamanho, alimentação, habitat, distribuição, comportamento, reprodução, importância, curiosidades, status de conservação, regras de pesca (defeso e tamanho mínimo) com fonte, espécies com que se confunde e, na seção **culinária**, sabor e textura, espinhas, como limpar, preparos típicos e **receitas** com ingredientes e modo de preparo. Há também dicas gerais de preparo (ex.: como "ticar" peixes de espinha em Y).

**Dossiês automáticos** (`treinamento/gerar_dossies.py`), para todas as classes do modelo:
* nome popular em português, família, ordem e status IUCN (iNaturalist);
* resumo da Wikipédia em português (ou o do iNaturalist);
* pontos de ocorrência e locais de registro, com destaque para registros a até 200 km de Parintins;
* foto de referência Creative Commons, com crédito ao autor;
* links para iNaturalist, FishBase e Wikipédia;
* quando a espécie (ou o gênero) tem dossiê curado, as informações curadas são incorporadas, como as receitas e as regras de defeso.

Fontes dos dossiês curados:
* SANTOS, G. M.; FERREIRA, E. J. G.; ZUANON, J. A. S. *Peixes comerciais de Manaus*. Manaus: INPA.
* FishBase (Froese & Pauly, eds.).
* IDAM — período de defeso de 10 espécies no Amazonas (outubro/2024): tambaqui de 1º/10 a 31/03; caparari, surubim, pirapitinga, mapará, sardinha, pacu, aruanã, aruanã-preta e matrinxã de 15/11 a 15/03.
* Portaria IBAMA nº 8/1996 (tamanho mínimo do tambaqui: 55 cm).
* Portaria GM/MMA nº 1.667, de 27/04/2026 — nova Lista Nacional de Espécies Ameaçadas (tambaqui = Vulnerável).
* pescanaregra.com.br (compilação de regras de pesca do Amazonas) para tamanhos mínimos de pirarucu, surubim e jaraqui.

> As regras de pesca mudam com frequência (há um plano nacional de recuperação do tambaqui em discussão). O app mostra sempre a fonte e recomenda confirmar no IPAAM/IBAMA.

## 4. Links das bases e fontes

| Base / fonte | Link |
|---|---|
| Amazon Fish — dados (Figshare) | https://doi.org/10.6084/m9.figshare.9923762 |
| Amazon Fish — site | https://www.amazon-fish.com/ |
| Amazon Fish — artigo (Scientific Data, 2020) | https://link.springer.com/content/pdf/10.1038/s41597-020-0436-4.pdf |
| Ictio (ciência cidadã de pesca) | https://en.aguasamazonicas.org/programs/citizen-science-2/solutions-2/ictio |
| Wikipédia em português (API de resumos) | https://pt.wikipedia.org/api/rest_v1/ |
| iNaturalist (site) | https://www.inaturalist.org |
| iNaturalist — API usada pelo script | https://api.inaturalist.org/v1/observations |
| Exemplo: fotos de tambaqui com identificação confirmada | https://www.inaturalist.org/observations?taxon_name=Colossoma%20macropomum&quality_grade=research |
| Robillard et al. (2023) — artigo | https://www.ncbi.nlm.nih.gov/pmc/articles/PMC10151603/ |
| Robillard et al. (2023) — imagens e modelos (Figshare) | https://doi.org/10.25573/data.c.5761097 |
| Robillard et al. (2023) — modelos e metadados | https://doi.org/10.25573/data.17315126 |
| Robillard et al. (2023) — aplicativo | https://sidatasciencelab.github.io/Amazonian_Fish_ML_Classifier/ |
| Robillard et al. (2023) — código | https://github.com/MikeTrizna/streamlit_fish_masking |
| Roboflow — dataset-peixes-amazonicos | https://universe.roboflow.com/super-9vhao/dataset-peixes-amazonicos |
| SIEPE-Dataset (artigo WCAMA/SBC) | https://sol.sbc.org.br/index.php/wcama/article/view/43452 |
| FishBase — fotos do tambaqui (só consulta) | https://www.fishbase.se/photos/ThumbnailsSummary.php?ID=263 |
| IDAM — defeso de 10 espécies | https://www.idam.am.gov.br/idam-orienta-pescadores-sobre-inicio-do-periodo-de-defeso-de-dez-peixes/ |
| Regras de pesca do Amazonas (compilação) | https://pescanaregra.com.br/pesca/amazonas/ |
| Lista de espécies ameaçadas 2026 (notícia) | https://www.folhabv.com.br/agro/tambaqui-e-matrinxa-estao-entre-peixes-de-agua-doce-da-amazonia-ameacados-de-extincao/ |

## 5. Onde a base fica guardada (Google Drive)

O notebook do Colab mantém a base no Drive para não precisar baixar nem enviar nada de novo:

```
Meu Drive/PeixeVision/
├── peixevision.zip        código do projeto
├── dataset/base_amplo.zip imagens + catálogo + dossiês (criado na 1ª execução)
├── dataset/creditos_amplo.csv  autor e licença de cada foto
├── proprias/<classe>/     (opcional) fotos próprias
└── modelos/ultimo/        último modelo treinado
```
