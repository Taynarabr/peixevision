export const cores = {
  rio: '#0d3b3a',
  rio2: '#14524f',
  folha: '#2f7d4f',
  agua: '#e9f2ef',
  papel: '#f7f5ef',
  tinta: '#17201f',
  suave: '#5d6b68',
  linha: '#d9e0dc',
  urucum: '#c4471c',
  sol: '#d99a17',
  branco: '#ffffff',
  identificado: '#2f7d4f',
  incerto: '#b7791f',
  fora_do_escopo: '#6b7280',
  genero: '#3b7a8f',
};

export const ROTULO_DECISAO = {
  identificado: 'Identificado',
  incerto: 'Incerto',
  fora_do_escopo: 'Fora do escopo',
  genero: 'Gênero identificado',
};

export const pct = (v) => (v == null ? '—' : `${(v * 100).toFixed(1).replace('.', ',')}%`);
