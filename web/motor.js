// Motor do PeixeVision para o navegador (ONNX Runtime Web).
// Mesma lógica do SDK React Native (sdk/react-native/src) e do SDK Python: decisão por
// confiança + similaridade, nível de gênero, defeso, tamanho mínimo e mapa de atenção (CAM).
import { prepararImagem, avaliarQualidade } from './imagem.js';

export const IDENTIFICADO = 'identificado';
export const INCERTO = 'incerto';
export const FORA_DO_ESCOPO = 'fora_do_escopo';
export const GENERO = 'genero';

// ---------- matemática ----------

export function softmax(valores, temperatura = 1) {
  const z = Array.from(valores, (v) => v / temperatura);
  const max = Math.max(...z);
  const e = z.map((v) => Math.exp(v - max));
  const soma = e.reduce((a, b) => a + b, 0);
  return e.map((v) => v / soma);
}

export function normalizar(v) {
  let s = 0;
  for (let i = 0; i < v.length; i++) s += v[i] * v[i];
  const n = Math.sqrt(s) + 1e-8;
  return Array.from(v, (x) => x / n);
}

export function produtoEscalar(a, b) {
  let s = 0;
  for (let i = 0; i < a.length; i++) s += a[i] * b[i];
  return s;
}

/** Média dos `lote` vetores de tamanho `tamanho` (original + espelhada, no TTA). */
export function mediaLotes(dados, lote, tamanho) {
  const m = new Float64Array(tamanho);
  for (let b = 0; b < lote; b++) for (let i = 0; i < tamanho; i++) m[i] += dados[b * tamanho + i];
  for (let i = 0; i < tamanho; i++) m[i] /= lote;
  return m;
}

export function ordenarIndices(valores) {
  return Array.from(valores.keys()).sort((a, b) => valores[b] - valores[a]);
}

/** CAM: soma dos mapas da última convolução ponderada pelos pesos da classe, normalizada 0..1. */
export function mapaAtivacao(mapas, canais, altura, largura, pesosClasse) {
  const hw = altura * largura;
  const cam = new Float64Array(hw);
  for (let k = 0; k < canais; k++) {
    const w = pesosClasse[k];
    const base = k * hw;
    for (let i = 0; i < hw; i++) cam[i] += w * mapas[base + i];
  }
  let max = 0;
  for (let i = 0; i < hw; i++) {
    if (cam[i] < 0) cam[i] = 0;
    if (cam[i] > max) max = cam[i];
  }
  return Array.from(cam, (v) => (max > 0 ? v / max : 0));
}

// ---------- datas e defeso (fuso do Amazonas, UTC-4) ----------

const pad = (n) => String(n).padStart(2, '0');
const fmt = (d) => `${pad(d.getUTCDate())}/${pad(d.getUTCMonth() + 1)}/${d.getUTCFullYear()}`;
const iso = (d) => `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
const DIA = 86400000;

function dataMD(md, ano) {
  const [m, d] = md.split('-').map(Number);
  return new Date(Date.UTC(ano, m - 1, d));
}

export function hojeLocal(agora = new Date()) {
  const t = new Date(agora.getTime() - 4 * 3600000);
  return new Date(Date.UTC(t.getUTCFullYear(), t.getUTCMonth(), t.getUTCDate()));
}

export function situacaoDefeso(regras, hoje = hojeLocal()) {
  const defeso = regras && regras.defeso;
  if (!defeso) {
    return { tem_defeso: false, em_defeso: false, texto: 'Sem período de defeso cadastrado para esta espécie.' };
  }
  const atravessa = defeso.fim < defeso.inicio;
  const ano = hoje.getUTCFullYear();
  for (const anoIni of [ano - 1, ano]) {
    const ini = dataMD(defeso.inicio, anoIni);
    const fim = dataMD(defeso.fim, atravessa ? anoIni + 1 : anoIni);
    if (ini <= hoje && hoje <= fim) {
      const faltam = Math.round((fim - hoje) / DIA);
      return {
        tem_defeso: true, em_defeso: true, inicio: iso(ini), fim: iso(fim), dias_restantes: faltam,
        texto: `EM DEFESO até ${fmt(fim)} (faltam ${faltam} dias). A captura, o transporte e a venda são proibidos neste período.`,
      };
    }
  }
  let prox = dataMD(defeso.inicio, ano);
  if (prox < hoje) prox = dataMD(defeso.inicio, ano + 1);
  const fim = dataMD(defeso.fim, atravessa ? prox.getUTCFullYear() + 1 : prox.getUTCFullYear());
  return {
    tem_defeso: true, em_defeso: false, inicio: iso(prox), fim: iso(fim),
    dias_ate_inicio: Math.round((prox - hoje) / DIA),
    texto: `Fora do defeso. Próximo período: ${fmt(prox)} a ${fmt(fim)}.`,
  };
}

// ---------- base de espécies ----------

export class BaseEspecies {
  constructor(dados) {
    this.dados = dados;
    this.porId = {};
    for (const e of dados.especies) this.porId[e.id] = e;
  }

  get aviso() { return this.dados.aviso || ''; }
  get fontes() { return this.dados.fontes_gerais || []; }
  get ids() { return Object.keys(this.porId); }

  nome(id) { return (this.porId[id] && this.porId[id].nome_popular) || id; }

  ficha(id, contempladas = null, hoje = hojeLocal()) {
    const e = this.porId[id];
    if (!e) return null;
    // eslint-disable-next-line no-unused-vars
    const { taxons_inaturalist, ...resto } = e;
    return {
      ...resto,
      situacao_defeso: situacaoDefeso(e.regras, hoje),
      contemplada_pelo_modelo: !contempladas || contempladas.includes(id),
      confundivel_com: (e.confundivel_com || []).map((c) => ({ id: c, nome_popular: this.nome(c) })),
      alertas: this.alertas(id, hoje),
    };
  }

  resumo(id, contempladas = null) {
    const e = this.porId[id];
    return {
      id, nome_popular: e.nome_popular || id, nome_cientifico: e.nome_cientifico || '', familia: e.familia || '—',
      nivel_identificacao: e.nivel_identificacao || 'espécie',
      em_defeso: situacaoDefeso(e.regras).em_defeso,
      tem_receitas: !!(e.culinaria && e.culinaria.receitas && e.culinaria.receitas.length),
      contemplada_pelo_modelo: !contempladas || contempladas.includes(id),
    };
  }

  alertas(id, hoje = hojeLocal()) {
    const e = this.porId[id];
    if (!e) return [];
    const out = [];
    const regras = e.regras || {};
    const sd = situacaoDefeso(regras, hoje);
    if (sd.em_defeso) out.push({ tipo: 'defeso', nivel: 'alto', texto: sd.texto });
    else if (sd.tem_defeso && sd.dias_ate_inicio <= 30) {
      out.push({ tipo: 'defeso', nivel: 'medio',
        texto: `O defeso começa em ${sd.dias_ate_inicio} dias (${sd.inicio.slice(8, 10)}/${sd.inicio.slice(5, 7)}).` });
    }
    if (regras.tamanho_minimo_cm) {
      out.push({ tipo: 'tamanho_minimo', nivel: 'medio',
        texto: `Tamanho mínimo de captura: ${regras.tamanho_minimo_cm} cm. Peixes menores devem ser devolvidos à água.` });
    }
    const status = (e.conservacao && e.conservacao.status) || '';
    if (/Vulnerável|Em perigo|Criticamente/.test(status)) {
      out.push({ tipo: 'conservacao', nivel: 'medio', texto: `Conservação: ${status}.` });
    }
    if (regras.observacao && e.id === 'pirarucu') out.push({ tipo: 'regra', nivel: 'alto', texto: regras.observacao });
    return out;
  }
}

// ---------- classificador ----------

function mensagem(decisao, top, grupo) {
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

export class PeixeVision {
  /**
   * @param {object} opcoes
   * @param {string} opcoes.urlModelo  caminho do peixevision.onnx
   * @param {object} opcoes.dados      conteúdo do modelo_mobile.json (já carregado)
   * @param {object} opcoes.ort        módulo ort (ONNX Runtime Web, global do script)
   */
  static async carregar({ urlModelo, dados, ort }) {
    if (!dados || dados.formato !== 'peixevision-mobile/1') {
      throw new Error('modelo_mobile.json ausente ou inválido. Rode treinamento/exportar_mobile.py '
        + 'e copie os arquivos para web/modelo/.');
    }
    const resposta = await fetch(urlModelo);
    if (!resposta.ok) throw new Error(`Não foi possível baixar o modelo (${resposta.status}).`);
    const bytes = new Uint8Array(await resposta.arrayBuffer());
    const sessao = await ort.InferenceSession.create(bytes, { executionProviders: ['wasm'] });
    return new PeixeVision(sessao, dados, ort);
  }

  constructor(sessao, dados, ort) {
    this.sessao = sessao;
    this.ort = ort;
    this.dados = dados;
    this.config = dados.config;
    this.classes = dados.config.classes;
    this.centroides = dados.centroides;
    this.pesos = dados.pesos_fc;
    this.especies = new BaseEspecies(dados.especies);
    this.metricas = dados.metricas || null;
  }

  get versao() { return this.config.versao_modelo || '-'; }
  listarEspecies() { return this.especies.ids.map((id) => this.especies.resumo(id, this.classes)); }
  ficha(id, hoje = hojeLocal()) { return this.especies.ficha(id, this.classes, hoje); }

  /** Identifica a foto (objeto File ou Blob). Retorna o mesmo formato do SDK Python e do app. */
  async identificar(arquivo, opcoes = {}) {
    const t0 = performance.now();
    const prep = await prepararImagem(arquivo, this.config, this.config.tta_espelhamento !== false);

    const entrada = new this.ort.Tensor('float32', prep.tensor, [prep.lote, 3, prep.tam, prep.tam]);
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

    // CAM: primeira imagem do lote (a original, não a espelhada)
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
    const alertas = temEspecie ? this.especies.alertas(classe, hoje) : [];
    if (grupo) {
      grupo.especies.forEach((e) => this.especies.alertas(e.id, hoje)
        .filter((a) => a.tipo === 'defeso' && a.nivel === 'alto')
        .forEach((a) => alertas.push({ ...a, texto: `${e.nome_popular}: ${a.texto}` })));
    }

    return {
      decisao,
      grupo,
      mensagem: mensagem(decisao, top3, grupo),
      especie: temEspecie ? this.especies.ficha(classe, this.classes, hoje) : null,
      confianca: prob[k],
      similaridade: sim,
      criterios: { confianca_ok: okC, similaridade_ok: okS, limiar_confianca: limC, limiar_similaridade: limS },
      top3,
      mapaAtencao: { largura: w, altura: h, valores: cam },
      recorte: prep.recorte,
      avisos_imagem: avaliarQualidade(prep.rgba, prep.tam, prep.largura, prep.altura),
      alertas,
      versao_modelo: this.versao,
      tempo_ms: Math.round(performance.now() - t0),
    };
  }
}
