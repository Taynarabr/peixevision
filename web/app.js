// Interface do PeixeVision para o navegador.
import { PeixeVision, BaseEspecies, IDENTIFICADO, INCERTO, GENERO, hojeLocal } from './motor.js';
import { desenharMapaAtencao } from './imagem.js';

const CHAVE_HISTORICO = 'peixevision_historico';
const LIMITE_HISTORICO = 30;

const $ = (id) => document.getElementById(id);
const pct = (v) => `${Math.round(v * 100)}%`;

/** Cria um elemento. Textos sempre entram com textContent (nada de HTML vindo dos dados). */
function el(tag, props = {}, ...filhos) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'class') n.className = v;
    else if (k === 'text') n.textContent = v;
    else if (typeof v === 'function') n.addEventListener(k.replace(/^on/, ''), v);
    else n.setAttribute(k, v === true ? '' : v);
  }
  for (const f of filhos.flat()) {
    if (f === null || f === undefined || f === false) continue;
    n.append(f instanceof Node ? f : document.createTextNode(String(f)));
  }
  return n;
}

/** Aceita string ou lista de strings/objetos e devolve lista de textos. */
function lista(v) {
  if (!v) return [];
  const arr = Array.isArray(v) ? v : [v];
  return arr.map((x) => (typeof x === 'string' ? x : (x.texto || x.nome || JSON.stringify(x))));
}

let pv = null;
let base = null;
let dadosModelo = null;

// ---------- inicialização ----------

async function iniciar() {
  if (window.ort) {
    // arquivos .wasm do ONNX Runtime (mesma versão do <script> do index.html); 1 thread evita
    // exigir cabeçalhos especiais do servidor
    window.ort.env.wasm.wasmPaths = 'https://cdn.jsdelivr.net/npm/onnxruntime-web@1.22.0/dist/';
    window.ort.env.wasm.numThreads = 1;
  }
  configurarAbas();
  configurarInstalacao();
  configurarBusca();
  $('limpar-historico').addEventListener('click', () => {
    try { localStorage.removeItem(CHAVE_HISTORICO); } catch (e) { /* navegador bloqueou o armazenamento */ }
    renderHistorico();
  });
  $('entrada-foto').addEventListener('change', aoEscolherFoto);
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('sw.js').catch(() => { /* sem offline, o site continua funcionando */ });
  }
  renderHistorico();

  try {
    const resposta = await fetch('modelo/modelo_mobile.json');
    if (!resposta.ok) throw new Error('arquivo não encontrado');
    dadosModelo = await resposta.json();
  } catch (e) {
    dadosModelo = null;
  }
  if (!dadosModelo || dadosModelo.formato !== 'peixevision-mobile/1') {
    definirStatus('Modelo ainda não instalado nesta pasta. Veja web/modelo/LEIA-ME.md.', 'erro');
    $('info-modelo').textContent = 'Modelo não encontrado.';
    base = new BaseEspecies(semModeloEspecies());
    renderListaEspecies();
    preencherSobre();
    return;
  }
  base = new BaseEspecies(dadosModelo.especies);
  renderListaEspecies();
  preencherSobre();

  definirStatus('Carregando o modelo… (na primeira vez pode levar alguns segundos)');
  try {
    pv = await PeixeVision.carregar({
      urlModelo: 'modelo/peixevision.onnx', dados: dadosModelo, ort: window.ort,
    });
    definirStatus(`Pronto. Modelo ${pv.versao} com ${pv.classes.length} espécies. Escolha uma foto.`, 'ok');
    $('entrada-foto').disabled = false;
    $('rotulo-foto').setAttribute('aria-disabled', 'false');
    $('rotulo-foto').style.opacity = '1';
    $('rotulo-foto').style.pointerEvents = 'auto';
  } catch (e) {
    definirStatus(`Não consegui carregar o modelo: ${e.message}`, 'erro');
  }
}

function semModeloEspecies() {
  return { especies: [], aviso: '', fontes_gerais: [] };
}

function definirStatus(texto, tipo = '') {
  const p = $('status');
  p.textContent = texto;
  p.style.color = tipo === 'erro' ? 'var(--erro)' : tipo === 'ok' ? 'var(--ok)' : '';
}

function preencherSobre() {
  const info = dadosModelo && dadosModelo.config
    ? `Versão ${dadosModelo.config.versao_modelo || '-'} · arquitetura ${dadosModelo.config.arquitetura || '-'} · `
      + `${(dadosModelo.config.classes || []).length} espécies contempladas.`
    : 'Modelo não instalado.';
  $('info-modelo').textContent = info;
  $('aviso').textContent = base.aviso;
  const ul = $('fontes');
  ul.replaceChildren(...base.fontes.map((f) => el('li', { text: f })));
}

// ---------- abas ----------

function configurarAbas() {
  const botoes = [...document.querySelectorAll('nav [data-aba]')];
  botoes.forEach((b) => b.addEventListener('click', () => {
    botoes.forEach((x) => x.setAttribute('aria-selected', String(x === b)));
    for (const sec of document.querySelectorAll('main > section')) {
      sec.hidden = sec.id !== `aba-${b.dataset.aba}`;
    }
    if (b.dataset.aba === 'historico') renderHistorico();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }));
}

// ---------- instalação (PWA) ----------

function configurarInstalacao() {
  let evento = null;
  const botao = $('instalar');
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const jaInstalado = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  if (ios && !jaInstalado) $('dica-ios').hidden = false;
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    evento = e;
    botao.hidden = false;
  });
  botao.addEventListener('click', async () => {
    if (!evento) return;
    evento.prompt();
    await evento.userChoice;
    evento = null;
    botao.hidden = true;
  });
  window.addEventListener('appinstalled', () => { botao.hidden = true; });
}

// ---------- espécies ----------

function configurarBusca() {
  $('busca').addEventListener('input', renderListaEspecies);
}

function renderListaEspecies() {
  const termo = $('busca').value.trim().toLowerCase();
  const classes = dadosModelo ? dadosModelo.config.classes : [];
  const itens = base.ids
    .map((id) => base.resumo(id, classes))
    .filter((e) => !termo || `${e.nome_popular} ${e.nome_cientifico} ${e.familia}`.toLowerCase().includes(termo))
    .sort((a, b) => a.nome_popular.localeCompare(b.nome_popular, 'pt-BR'));
  const ul = $('lista-especies');
  if (!itens.length) {
    ul.replaceChildren(el('li', { class: 'vazio', text: 'Nenhuma espécie encontrada.' }));
    return;
  }
  ul.replaceChildren(...itens.map((e) => el('li', {},
    el('button', { type: 'button', onclick: () => abrirFicha(e.id) },
      el('span', {}, e.nome_popular, el('small', { text: `${e.nome_cientifico} · ${e.familia}` })),
      e.em_defeso ? el('span', { class: 'badge b-fora', text: 'Defeso' }) : null,
      e.contemplada_pelo_modelo ? null : el('span', { class: 'badge b-genero', text: 'Fora do modelo' }),
    ))));
}

function abrirFicha(id) {
  const classes = dadosModelo ? dadosModelo.config.classes : null;
  const f = base.ficha(id, classes, hojeLocal());
  if (!f) return;
  $('conteudo-ficha').replaceChildren(montarFicha(f));
  $('modal-ficha').showModal();
}

function montarFicha(f) {
  const cabeca = el('div', {},
    el('button', { class: 'fechar', type: 'button', 'aria-label': 'Fechar', onclick: () => $('modal-ficha').close(), text: '×' }),
    el('h2', { text: f.nome_popular || f.id }),
    el('p', { text: f.nome_cientifico ? `${f.nome_cientifico}` : '' }),
    el('p', { class: 'credito', text: [f.familia, f.ordem].filter(Boolean).join(' · ') }),
    f.outros_nomes && f.outros_nomes.length ? el('p', { class: 'credito', text: `Também chamado de: ${lista(f.outros_nomes).join(', ')}` }) : null,
  );

  const corpo = [];
  if (f.contemplada_pelo_modelo === false) {
    corpo.push(el('div', { class: 'alerta info', text: 'Esta espécie não faz parte do modelo atual, então a foto não a identifica. As informações valem mesmo assim.' }));
  }
  for (const a of (f.alertas || [])) corpo.push(el('div', { class: `alerta ${a.nivel || 'info'}`, text: a.texto }));
  if (f.situacao_defeso) corpo.push(el('div', { class: 'alerta info', text: f.situacao_defeso.texto }));

  if (f.foto_referencia && f.foto_referencia.arquivo) {
    const fr = f.foto_referencia;
    corpo.push(el('img', { class: 'foto-ref', src: `modelo/${fr.arquivo}`, alt: f.nome_popular, loading: 'lazy' }));
    const credito = [fr.atribuicao, fr.licenca].filter(Boolean).join(' · ');
    if (credito) corpo.push(el('p', { class: 'credito', text: `Foto: ${credito}` }));
  }

  const secao = (titulo, conteudo) => {
    const itens = Array.isArray(conteudo) ? conteudo.filter(Boolean) : [conteudo].filter(Boolean);
    if (!itens.length) return null;
    return el('div', {}, el('h3', { text: titulo }), ...itens);
  };
  const par = (t) => (t ? el('p', { text: t }) : null);
  const ul = (itens) => (itens && itens.length ? el('ul', {}, ...lista(itens).map((t) => el('li', { text: t }))) : null);

  const cu = f.culinaria || {};
  corpo.push(
    secao('Onde vive', [par(f.habitat), par(f.distribuicao)]),
    secao('Como vive', [par(f.alimentacao), par(f.comportamento)]),
    secao('Reprodução', [par(f.reproducao)]),
    secao('Características', [ul(f.caracteristicas)]),
    secao('Tamanho e importância', [par(f.tamanho), par(f.importancia)]),
    secao('Como diferenciar', [par(f.dica_diferenciacao),
      f.confundivel_com && f.confundivel_com.length
        ? el('p', { class: 'credito', text: `Pode ser confundido com: ${f.confundivel_com.map((c) => c.nome_popular).join(', ')}` })
        : null]),
    secao('Conservação', [f.conservacao && f.conservacao.status ? par(f.conservacao.status) : null]),
    secao('Na cozinha', [par(cu.sabor_textura), par(cu.espinhas), par(cu.preparo), ul(cu.preparos_tipicos)]),
  );
  for (const r of (cu.receitas || [])) {
    corpo.push(el('div', { class: 'receita' },
      el('h3', { style: 'margin-top:0', text: r.nome }),
      r.rendimento ? el('p', { class: 'credito', text: `Rende: ${r.rendimento}` }) : null,
      el('strong', { text: 'Ingredientes' }), ul(r.ingredientes),
      el('strong', { text: 'Modo de preparo' }),
      el('ol', {}, ...lista(r.modo_preparo).map((t) => el('li', { text: t }))),
      r.dica ? el('p', { class: 'credito', text: `Dica: ${r.dica}` }) : null,
    ));
  }
  corpo.push(el('p', { class: 'credito', text: base.aviso }));
  return el('div', {}, cabeca, ...corpo.filter(Boolean));
}

// ---------- identificação ----------

async function aoEscolherFoto(ev) {
  const arquivo = ev.target.files && ev.target.files[0];
  ev.target.value = '';
  if (!arquivo || !pv) return;

  $('resultado-area').replaceChildren(el('div', { class: 'cartao vazio', text: 'Identificando…' }));
  try {
    const r = await pv.identificar(arquivo);
    renderResultado(r);
    salvarHistorico(r);
  } catch (e) {
    $('resultado-area').replaceChildren(el('div', { class: 'cartao', text: `Não foi possível identificar esta foto: ${e.message}` }));
  }
}

const ROTULO_DECISAO = {
  [IDENTIFICADO]: ['identificado', 'Identificado'],
  [INCERTO]: ['incerto', 'Incerto'],
  [GENERO]: ['genero', 'Nível de gênero'],
  fora_do_escopo: ['fora', 'Fora do escopo'],
};

function renderResultado(r) {
  const [classe, rotulo] = ROTULO_DECISAO[r.decisao] || ['fora', r.decisao];
  const cabeca = el('div', { class: 'cartao' },
    el('span', { class: `badge b-${classe}`, text: rotulo }),
    el('p', { style: 'margin:10px 0 4px;font-weight:600', text: r.mensagem }),
    el('p', { class: 'criterios', text: `Confiança ${pct(r.confianca)} (mínimo ${pct(r.criterios.limiar_confianca)}) · `
      + `semelhança com a espécie ${r.similaridade.toFixed(2)} (mínimo ${r.criterios.limiar_similaridade.toFixed(2)})` }),
  );

  const canvas = el('canvas', { class: 'cam', 'aria-label': 'Foto com as regiões que o modelo olhou' });
  desenharMapaAtencao(canvas, r.recorte, r.mapaAtencao);
  const coluna = el('div', { class: 'cartao' },
    canvas,
    el('p', { class: 'criterios', text: 'Áreas coloridas: onde a rede prestou mais atenção (mapa de atenção).' }),
  );

  const barras = el('div', { class: 'cartao' },
    el('strong', { text: 'Mais prováveis' }),
    ...r.top3.map((t) => el('div', { class: 'barra' },
      el('div', { class: 'topo' }, el('span', { text: t.nome_popular }), el('span', { text: pct(t.confianca) })),
      el('div', { class: 'trilho' }, el('div', { class: 'preench', style: `width:${Math.round(t.confianca * 100)}%` })),
      el('div', { class: 'criterios', text: t.nome_cientifico }),
    )),
  );
  if (r.grupo) {
    barras.append(el('p', { class: 'criterios', text: `Espécies do gênero ${r.grupo.nome}: ${r.grupo.especies.map((e) => e.nome_popular).join(', ')}` }));
  }

  const avisos = [
    ...r.alertas.map((a) => el('div', { class: `alerta ${a.nivel || 'info'}`, text: a.texto })),
    ...r.avisos_imagem.map((t) => el('div', { class: 'alerta medio', text: t })),
  ];
  const areaAvisos = avisos.length ? el('div', { class: 'cartao' }, ...avisos) : null;

  const ficha = r.especie
    ? el('details', { class: 'cartao' },
      el('summary', { style: 'cursor:pointer;font-weight:700', text: `Dossiê de ${r.especie.nome_popular}` }),
      montarFicha(r.especie))
    : null;

  const area = [
    cabeca,
    el('div', { class: 'resultado' }, coluna, barras),
    areaAvisos,
    ficha,
    el('p', { class: 'criterios', text: `Modelo ${r.versao_modelo} · ${r.tempo_ms} ms neste aparelho` }),
  ];
  $('resultado-area').replaceChildren(...area.filter(Boolean));
  $('resultado-area').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

// ---------- histórico (só neste navegador) ----------

function lerHistorico() {
  try {
    return JSON.parse(localStorage.getItem(CHAVE_HISTORICO) || '[]');
  } catch (e) {
    return [];
  }
}

function salvarHistorico(r) {
  const itens = lerHistorico();
  itens.unshift({
    quando: new Date().toISOString(),
    decisao: r.decisao,
    nome: r.decisao === GENERO && r.grupo ? `Gênero ${r.grupo.nome}` : (r.top3[0] ? r.top3[0].nome_popular : '—'),
    confianca: r.confianca,
  });
  try {
    localStorage.setItem(CHAVE_HISTORICO, JSON.stringify(itens.slice(0, LIMITE_HISTORICO)));
  } catch (e) { /* armazenamento cheio ou bloqueado: segue sem histórico */ }
}

function renderHistorico() {
  const itens = lerHistorico();
  const ul = $('lista-historico');
  if (!itens.length) {
    ul.replaceChildren(el('li', { class: 'vazio', text: 'Nenhuma identificação ainda.' }));
    return;
  }
  ul.replaceChildren(...itens.map((h) => el('li', {},
    el('strong', { text: h.nome }),
    ` · ${new Date(h.quando).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })} · `,
    el('span', { class: `badge b-${(ROTULO_DECISAO[h.decisao] || ['fora'])[0]}`, text: (ROTULO_DECISAO[h.decisao] || [0, h.decisao])[1] }),
    el('span', { class: 'criterios', text: ` ${pct(h.confianca)}` }),
  )));
}

iniciar();
