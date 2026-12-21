// Motor "no aparelho": usa o SDK peixevision-react-native (ONNX Runtime nativo).
// Funciona offline, mas exige um app compilado (dev build / APK) — não roda no Expo Go.
import { Directory, File, Paths } from 'expo-file-system';

const MODELO = require('../../assets/modelo/peixevision.onnx');
const DADOS = require('../../assets/modelo/modelo_mobile.json');
const FOTOS = require('../../assets/modelo/fotos').default || {};
const ARQ_HISTORICO = 'peixevision_historico.json';

function lerHistorico() {
  try {
    const f = new File(Paths.document, ARQ_HISTORICO);
    return f.exists ? JSON.parse(f.textSync()) : [];
  } catch (e) {
    return [];
  }
}

function gravarHistorico(itens) {
  const f = new File(Paths.document, ARQ_HISTORICO);
  if (!f.exists) f.create();
  f.write(JSON.stringify(itens));
}

function guardarFoto(uri, id) {
  try {
    const pasta = new Directory(Paths.document, 'fotos');
    if (!pasta.exists) pasta.create();
    const destino = new File(pasta, `${id}.jpg`);
    new File(uri).copy(destino);
    return destino.uri;
  } catch (e) {
    return uri; // se não conseguir copiar, guarda a referência original
  }
}

function apagarFoto(uri) {
  try {
    const f = new File(uri);
    if (f.exists && f.uri.includes('/fotos/')) f.delete();
  } catch (e) { /* ignora */ }
}

export async function criarMotorLocal() {
  if (!DADOS || DADOS.formato !== 'peixevision-mobile/1') {
    throw new Error('O modelo ainda não foi copiado para o app (assets/modelo). '
      + 'Rode "python treinamento/exportar_mobile.py" depois do treino e gere o app de novo.');
  }
  // require dinâmico: no Expo Go o módulo nativo não existe e o erro é tratado por quem chama
  // eslint-disable-next-line global-require
  const { PeixeVision } = require('peixevision-react-native');
  const pv = await PeixeVision.carregar({ modelo: MODELO, dados: DADOS });
  let historico = lerHistorico();

  return {
    tipo: 'local',
    descricao: 'No aparelho (offline)',
    pv,
    async saude() {
      return { modelo_carregado: true, arquitetura: pv.config.arquitetura, classes: pv.classes };
    },
    async especies() {
      return { aviso: pv.especies.aviso, fontes: pv.especies.fontes, culinaria_geral: pv.culinariaGeral, especies: pv.listarEspecies() };
    },
    fotoEspecie(id) {
      return FOTOS[id] || null;
    },
    async especie(id) {
      const f = pv.ficha(id);
      if (!f) throw new Error('Espécie não encontrada');
      return f;
    },
    async identificar(foto, local) {
      const r = await pv.identificar(foto.uri, { largura: foto.width, altura: foto.height });
      const id = Date.now();
      const registro = {
        id,
        criado_em: new Date().toISOString(),
        especie_id: r.especie ? r.especie.id : null,
        nome_popular: r.especie ? r.especie.nome_popular : (r.grupo ? `Gênero ${r.grupo.nome}` : null),
        decisao: r.decisao,
        confianca: r.confianca,
        similaridade: r.similaridade,
        top3: r.top3,
        avisos: r.avisos_imagem,
        local: local || null,
        versao_modelo: r.versao_modelo,
        tempo_ms: r.tempo_ms,
        feedback_correto: null,
        especie_correta: null,
        miniatura: guardarFoto(foto.uri, id),
      };
      historico = [registro, ...historico].slice(0, 500);
      gravarHistorico(historico);
      return { ...r, id, fotoUri: foto.uri };
    },
    async historico() {
      return historico;
    },
    async estatisticas() {
      const porDecisao = {};
      const porEspecie = {};
      let avaliadas = 0;
      let corretas = 0;
      const confusoes = {};
      for (const r of historico) {
        porDecisao[r.decisao] = (porDecisao[r.decisao] || 0) + 1;
        if (r.especie_id) porEspecie[r.especie_id] = (porEspecie[r.especie_id] || 0) + 1;
        if (r.feedback_correto !== null) {
          avaliadas++;
          if (r.feedback_correto) corretas++;
          else if (r.especie_correta) {
            const k = `${r.especie_id}>${r.especie_correta}`;
            confusoes[k] = (confusoes[k] || 0) + 1;
          }
        }
      }
      return {
        total: historico.length,
        por_decisao: porDecisao,
        por_especie: Object.entries(porEspecie).map(([id, total]) => ({ id, nome_popular: pv.especies.nome(id), total })),
        feedback: {
          avaliadas, corretas, acuracia_em_campo: avaliadas ? corretas / avaliadas : null,
          confusoes_mais_comuns: Object.entries(confusoes).map(([k, n]) => {
            const [predita, correta] = k.split('>');
            return { predita, correta, n };
          }),
        },
      };
    },
    async feedback(id, correto, especieCorreta) {
      historico = historico.map((r) => (r.id === id
        ? { ...r, feedback_correto: correto, especie_correta: correto ? null : especieCorreta } : r));
      gravarHistorico(historico);
      return { ok: true };
    },
    async apagar(id) {
      const r = historico.find((x) => x.id === id);
      if (r) apagarFoto(r.miniatura);
      historico = historico.filter((x) => x.id !== id);
      gravarHistorico(historico);
      return { ok: true };
    },
    async modelo() {
      return {
        carregado: true,
        erro: null,
        config: pv.config,
        especies_contempladas: pv.classes.map((c) => ({ id: c, nome_popular: pv.especies.nome(c) })),
        metricas: pv.metricas,
        figuras: [], // as figuras ficam no backend/relatório; no aparelho mostramos as métricas
      };
    },
  };
}
