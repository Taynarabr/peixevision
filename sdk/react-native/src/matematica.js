// Funções numéricas usadas na inferência (equivalentes às do SDK Python).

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

export function mediaLotes(dados, lote, tamanho) {
  // dados: Float32Array com `lote` vetores de `tamanho` -> média dos vetores
  const m = new Float64Array(tamanho);
  for (let b = 0; b < lote; b++) for (let i = 0; i < tamanho; i++) m[i] += dados[b * tamanho + i];
  for (let i = 0; i < tamanho; i++) m[i] /= lote;
  return m;
}

export function ordenarIndices(valores) {
  return Array.from(valores.keys()).sort((a, b) => valores[b] - valores[a]);
}

/** CAM: soma dos mapas da última convolução ponderada pelos pesos da classe. */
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

/** Cor do colormap "jet" para x em [0,1] -> [r,g,b] 0..255 */
export function corJet(x) {
  const c = (v) => Math.round(Math.max(0, Math.min(1, v)) * 255);
  return [c(1.5 - Math.abs(4 * x - 3)), c(1.5 - Math.abs(4 * x - 2)), c(1.5 - Math.abs(4 * x - 1))];
}
