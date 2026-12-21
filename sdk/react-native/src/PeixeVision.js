// SDK PeixeVision para React Native / Expo — inferência 100% no aparelho (ONNX Runtime).
import { Asset } from 'expo-asset';
import { InferenceSession, Tensor } from 'onnxruntime-react-native';
import { BaseEspecies, hojeLocal } from './especies';
import { mapaAtivacao, mediaLotes, normalizar, ordenarIndices, produtoEscalar, softmax } from './matematica';
import { avaliarQualidade, prepararImagem, tamanhoDaImagem } from './preprocessamento';

export const IDENTIFICADO = 'identificado';
export const INCERTO = 'incerto';
export const FORA_DO_ESCOPO = 'fora_do_escopo';
export const GENERO = 'genero'; // espécie incerta, mas o gênero é provável

async function caminhoDoModelo(modelo) {
  if (typeof modelo === 'string') return modelo; // já é um caminho/URI
  const asset = Asset.fromModule(modelo); // require('.../peixevision.onnx')
  await asset.downloadAsync();
  if (!asset.localUri) throw new Error('Não foi possível localizar o arquivo do modelo (.onnx).');
  return asset.localUri;
}

async function criarSessao(uri) {
  const comPrefixo = uri.startsWith('file://') ? uri : `file://${uri}`;
  try {
    return await InferenceSession.create(comPrefixo);
  } catch (e1) {
    try {
      return await InferenceSession.create(comPrefixo.replace(/^file:\/\//, ''));
    } catch (e2) {
      throw new Error(`Falha ao abrir o modelo ONNX: ${e2.message || e1.message}`);
    }
  }
}

export class PeixeVision {
  /**
   * Carrega o modelo. Exemplo:
   *   const pv = await PeixeVision.carregar({
   *     modelo: require('./assets/modelo/peixevision.onnx'),
   *     dados: require('./assets/modelo/modelo_mobile.json'),
   *   });
   */
  static async carregar({ modelo, dados }) {
    if (!dados || dados.formato !== 'peixevision-mobile/1') {
      throw new Error('modelo_mobile.json ausente ou inválido. Rode treinamento/exportar_mobile.py e copie '
        + 'os arquivos para app/assets/modelo/.');
    }
    const sessao = await criarSessao(await caminhoDoModelo(modelo));
    return new PeixeVision(sessao, dados);
  }

  constructor(sessao, dados) {
    this.sessao = sessao;
    this.dados = dados;
    this.config = dados.config;
    this.classes = dados.config.classes;
    this.centroides = dados.centroides;
    this.pesos = dados.pesos_fc;
    this.especies = new BaseEspecies(dados.especies);
    this.metricas = dados.metricas || null;
  }

  get versao() { return this.config.versao_modelo || '-'; }

  get culinariaGeral() { return this.dados.especies.culinaria_geral || {}; }

  listarEspecies() { return this.especies.ids.map((id) => this.especies.resumo(id, this.classes)); }

  ficha(id, hoje = hojeLocal()) {
    const f = this.especies.ficha(id, this.classes, hoje);
    if (f) f.alertas = this.especies.alertas(id, hoje);
    return f;
  }

  /**
   * Identifica o peixe da foto.
   * @param {string} uri  arquivo da imagem (ex.: resultado do expo-image-picker)
   * @param {{largura?:number, altura?:number, hoje?:Date}} opcoes
   * @returns resultado no mesmo formato do SDK Python/API, com `mapaAtencao`
   *          ({largura, altura, valores}) e `uriRecorte` em vez da imagem pronta.
   */
  async identificar(uri, opcoes = {}) {
    const t0 = Date.now();
    let { largura, altura } = opcoes;
    if (!largura || !altura) ({ largura, altura } = await tamanhoDaImagem(uri));
    const tta = this.config.tta_espelhamento !== false;
    const prep = await prepararImagem(uri, { largura, altura }, this.config, tta);

    const entrada = new Tensor('float32', prep.tensor, [prep.lote, 3, prep.tam, prep.tam]);
    const saida = await this.sessao.run({ imagem: entrada });
    const n = this.classes.length;
    const logits = mediaLotes(saida.logits.data, prep.lote, n);
    const [, canais, h, w] = saida.mapas.dims;
    const dimEmb = saida.embedding.dims[1];
    const emb = normalizar(mediaLotes(saida.embedding.data, prep.lote, dimEmb));

    const prob = softmax(logits, this.config.temperatura || 1);
    const ordem = ordenarIndices(prob);
    const k = ordem[0];
    const sims = this.centroides.map((c) => produtoEscalar(c, emb));
    const sim = sims[k];

    const lim = this.config.limiares || {};
    const limC = lim.confianca ?? 0.5;
    const limS = lim.similaridade ?? 0.5;
    const okC = prob[k] >= limC;
    const okS = sim >= limS;
    let decisao = okC && okS ? IDENTIFICADO : (okC || okS ? INCERTO : FORA_DO_ESCOPO);

    // nível de gênero: soma das probabilidades das espécies do mesmo gênero
    let grupo = null;
    const generos = (this.config.taxonomia || {}).genero;
    if (generos && decisao !== IDENTIFICADO) {
      const soma = {};
      const membros = {};
      generos.forEach((g, i) => {
        soma[g] = (soma[g] || 0) + prob[i];
        (membros[g] = membros[g] || []).push(i);
      });
      const g = Object.keys(soma).reduce((a, b) => (soma[b] > soma[a] ? b : a));
      const limG = lim.genero ?? limC;
      const simMax = Math.max(...membros[g].map((i) => sims[i]));
      if (membros[g].length > 1 && soma[g] >= limG && simMax >= limS * 0.85) {
        decisao = GENERO;
        const ord = [...membros[g]].sort((a, b) => prob[b] - prob[a]);
        grupo = {
          nivel: 'gênero', nome: g, confianca: soma[g],
          especies: ord.map((i) => ({ id: this.classes[i], nome_popular: this.especies.nome(this.classes[i]), confianca: prob[i] })),
        };
      }
    }

    // CAM com os mapas da 1ª imagem do lote (a original, não a espelhada)
    const mapas = saida.mapas.data.subarray(0, canais * h * w);
    const cam = mapaAtivacao(mapas, canais, h, w, this.pesos[k]);

    const hoje = opcoes.hoje || hojeLocal();
    const top3 = ordem.slice(0, 3).map((i) => ({
      id: this.classes[i],
      nome_popular: this.especies.nome(this.classes[i]),
      nome_cientifico: (this.especies.porId[this.classes[i]] || {}).nome_cientifico || '',
      confianca: prob[i],
      similaridade: sims[i],
    }));
    const classe = this.classes[k];
    const temEspecie = decisao === IDENTIFICADO || decisao === INCERTO;
    let alertas = temEspecie ? this.especies.alertas(classe, hoje) : [];
    if (grupo) {
      grupo.especies.forEach((e) => this.especies.alertas(e.id, hoje)
        .filter((a) => a.tipo === 'defeso' && a.nivel === 'alto')
        .forEach((a) => alertas.push({ ...a, texto: `${e.nome_popular}: ${a.texto}` })));
    }
    return {
      decisao,
      grupo,
      mensagem: PeixeVision.mensagem(decisao, top3, grupo),
      especie: temEspecie ? this.especies.ficha(classe, this.classes, hoje) : null,
      confianca: prob[k],
      similaridade: sim,
      criterios: { confianca_ok: okC, similaridade_ok: okS, limiar_confianca: limC, limiar_similaridade: limS },
      top3,
      probabilidades: Object.fromEntries(this.classes.map((c, i) => [c, prob[i]])),
      mapaAtencao: { largura: w, altura: h, valores: cam },
      uriRecorte: prep.uriRecorte,
      avisos_imagem: avaliarQualidade(prep.rgba, prep.tam, largura, altura),
      alertas,
      versao_modelo: this.versao,
      tempo_ms: Date.now() - t0,
    };
  }

  static mensagem(decisao, top, grupo = null) {
    const n1 = top[0] ? top[0].nome_popular : '';
    if (decisao === GENERO && grupo) {
      const nomes = grupo.especies.slice(0, 3).map((e) => e.nome_popular).join(', ');
      return `Não deu para separar a espécie, mas o peixe é provavelmente do gênero ${grupo.nome} `
        + `(${Math.round(grupo.confianca * 100)}%). Espécies possíveis: ${nomes}.`;
    }
    if (decisao === IDENTIFICADO) return `Espécie identificada: ${n1}.`;
    if (decisao === INCERTO) {
      const n2 = top[1] ? top[1].nome_popular : '';
      return `Resultado incerto: o mais provável é ${n1}${n2 ? `, mas pode ser ${n2}` : ''}. `
        + 'Tente outra foto com o peixe inteiro, de lado e bem iluminado.';
    }
    return 'Este peixe não parece ser uma das espécies contempladas pelo modelo. '
      + 'Veja as mais parecidas, mas não as considere uma identificação.';
  }

  async liberar() {
    if (this.sessao && this.sessao.release) await this.sessao.release();
  }
}
