// Base de conhecimento e regras de defeso (mesma lógica de sdk/python/peixevision/especies.py).

const pad = (n) => String(n).padStart(2, '0');
const fmt = (d) => `${pad(d.getUTCDate())}/${pad(d.getUTCMonth() + 1)}/${d.getUTCFullYear()}`;
const iso = (d) => `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
const DIA = 86400000;

function data(md, ano) {
  const [m, d] = md.split('-').map(Number);
  return new Date(Date.UTC(ano, m - 1, d));
}

/** Data de hoje no fuso do Amazonas (UTC-4), sem horário. */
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
    const ini = data(defeso.inicio, anoIni);
    const fim = data(defeso.fim, atravessa ? anoIni + 1 : anoIni);
    if (ini <= hoje && hoje <= fim) {
      const faltam = Math.round((fim - hoje) / DIA);
      return {
        tem_defeso: true, em_defeso: true, inicio: iso(ini), fim: iso(fim), dias_restantes: faltam,
        texto: `EM DEFESO até ${fmt(fim)} (faltam ${faltam} dias). A captura, o transporte e a venda são proibidos neste período.`,
      };
    }
  }
  let prox = data(defeso.inicio, ano);
  if (prox < hoje) prox = data(defeso.inicio, ano + 1);
  const fim = data(defeso.fim, atravessa ? prox.getUTCFullYear() + 1 : prox.getUTCFullYear());
  return {
    tem_defeso: true, em_defeso: false, inicio: iso(prox), fim: iso(fim),
    dias_ate_inicio: Math.round((prox - hoje) / DIA),
    texto: `Fora do defeso. Próximo período: ${fmt(prox)} a ${fmt(fim)}.`,
  };
}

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
    const { taxons_inaturalist, ...resto } = e; // eslint-disable-line no-unused-vars
    return {
      ...resto,
      situacao_defeso: situacaoDefeso(e.regras, hoje),
      contemplada_pelo_modelo: !contempladas || contempladas.includes(id),
      confundivel_com: (e.confundivel_com || []).map((c) => ({ id: c, nome_popular: this.nome(c) })),
    };
  }

  resumo(id, contempladas = null) {
    const e = this.porId[id];
    return {
      id, nome_popular: e.nome_popular || id, nome_cientifico: e.nome_cientifico || '', familia: e.familia || '—',
      nivel_identificacao: e.nivel_identificacao || 'espécie',
      outros_nomes: e.outros_nomes || [],
      em_defeso: situacaoDefeso(e.regras).em_defeso,
      defeso: (e.regras && e.regras.defeso) || null,
      tem_receitas: !!(e.culinaria && e.culinaria.receitas && e.culinaria.receitas.length),
      dossie_curado: !!e.caracteristicas,
      perto_de_parintins: (e.registros_perto_de_parintins || 0) > 0,
      tem_foto: !!e.foto_referencia,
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
