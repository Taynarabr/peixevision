// Pré-processamento no navegador: igual ao treino e ao SDK (menor lado -> 256, recorte central 224,
// normalização ImageNet, versão espelhada para o TTA) + verificação de qualidade da foto.

/** Lê o arquivo já com a orientação do EXIF corrigida (fotos de celular ficam deitadas sem isso). */
export async function lerImagem(arquivo) {
  try {
    return await createImageBitmap(arquivo, { imageOrientation: 'from-image' });
  } catch (e) {
    // navegadores antigos: usa o elemento <img>
    const url = URL.createObjectURL(arquivo);
    try {
      const img = new Image();
      img.src = url;
      await img.decode();
      return img;
    } finally {
      URL.revokeObjectURL(url);
    }
  }
}

/**
 * Redimensiona e recorta a foto. Devolve:
 *  - tensor: Float32Array [lote, 3, tam, tam] (lote 2 com TTA: original + espelhada)
 *  - rgba: pixels do recorte (Uint8ClampedArray), para a verificação de qualidade
 *  - recorte: canvas do recorte (é sobre ele que o mapa de atenção é desenhado)
 */
export async function prepararImagem(arquivo, config, tta = true) {
  const imagem = await lerImagem(arquivo);
  const largura = imagem.width;
  const altura = imagem.height;
  const alvo = config.redimensionar_para || 256;
  const tam = config.tamanho_entrada || 224;

  let nw;
  let nh;
  if (largura <= altura) {
    nw = alvo;
    nh = Math.floor((alvo * altura) / largura);
  } else {
    nw = Math.floor((alvo * largura) / altura);
    nh = alvo;
  }
  const topo = Math.round((nh - tam) / 2);
  const esq = Math.round((nw - tam) / 2);

  const c1 = document.createElement('canvas');
  c1.width = nw;
  c1.height = nh;
  const x1 = c1.getContext('2d', { willReadFrequently: true });
  x1.imageSmoothingQuality = 'high';
  x1.drawImage(imagem, 0, 0, nw, nh);

  const recorte = document.createElement('canvas');
  recorte.width = tam;
  recorte.height = tam;
  const x2 = recorte.getContext('2d', { willReadFrequently: true });
  x2.drawImage(c1, esq, topo, tam, tam, 0, 0, tam, tam);
  const rgba = x2.getImageData(0, 0, tam, tam).data;

  const media = config.media || [0.485, 0.456, 0.406];
  const desvio = config.desvio || [0.229, 0.224, 0.225];
  const lote = tta ? 2 : 1;
  const plano = tam * tam;
  const tensor = new Float32Array(lote * 3 * plano);
  for (let y = 0; y < tam; y++) {
    for (let x = 0; x < tam; x++) {
      const p = (y * tam + x) * 4;
      for (let c = 0; c < 3; c++) {
        const v = (rgba[p + c] / 255 - media[c]) / desvio[c];
        tensor[c * plano + y * tam + x] = v;
        if (tta) tensor[3 * plano + c * plano + y * tam + (tam - 1 - x)] = v; // espelhada
      }
    }
  }
  return { tensor, lote, tam, rgba, recorte, largura, altura };
}

/** Mesmos avisos do SDK Python: resolução, brilho e foco (variância do Laplaciano). */
export function avaliarQualidade(rgba, tam, largura, altura) {
  const avisos = [];
  if (Math.min(largura, altura) < 160) avisos.push('Imagem com resolução baixa; aproxime a câmera do peixe.');
  const g = new Float32Array(tam * tam);
  let soma = 0;
  for (let i = 0; i < tam * tam; i++) {
    const p = i * 4;
    g[i] = 0.299 * rgba[p] + 0.587 * rgba[p + 1] + 0.114 * rgba[p + 2];
    soma += g[i];
  }
  const brilho = soma / (tam * tam);
  if (brilho < 45) avisos.push('Foto muito escura; procure um lugar mais iluminado.');
  else if (brilho > 215) avisos.push('Foto muito clara/estourada; evite luz direta do sol ou flash.');
  let s = 0;
  let s2 = 0;
  let n = 0;
  for (let y = 1; y < tam - 1; y++) {
    for (let x = 1; x < tam - 1; x++) {
      const i = y * tam + x;
      const l = -4 * g[i] + g[i - tam] + g[i + tam] + g[i - 1] + g[i + 1];
      s += l;
      s2 += l * l;
      n++;
    }
  }
  const variancia = s2 / n - (s / n) ** 2;
  if (variancia < 60) avisos.push('A foto pode estar desfocada; tire outra com a câmera firme.');
  return avisos;
}

/** Cor do colormap "jet" para x em [0,1] -> [r,g,b] 0..255 */
function corJet(x) {
  const c = (v) => Math.round(Math.max(0, Math.min(1, v)) * 255);
  return [c(1.5 - Math.abs(4 * x - 3)), c(1.5 - Math.abs(4 * x - 2)), c(1.5 - Math.abs(4 * x - 1))];
}

/**
 * Desenha a foto com o mapa de atenção (CAM) por cima, no canvas `destino`.
 * O mapa (ex.: 7x7) é ampliado por interpolação bilinear para a resolução do recorte.
 */
export function desenharMapaAtencao(destino, recorte, mapa, opacidade = 0.55) {
  const { largura: w, altura: h, valores } = mapa;
  const fator = 32;
  const W = w * fator;
  const H = h * fator;
  const off = document.createElement('canvas');
  off.width = W;
  off.height = H;
  const ctx = off.getContext('2d');
  const img = ctx.createImageData(W, H);
  for (let y = 0; y < H; y++) {
    const fy = Math.min(h - 1, Math.max(0, (y + 0.5) / fator - 0.5));
    const y0 = Math.floor(fy);
    const y1 = Math.min(h - 1, y0 + 1);
    const dy = fy - y0;
    for (let x = 0; x < W; x++) {
      const fx = Math.min(w - 1, Math.max(0, (x + 0.5) / fator - 0.5));
      const x0 = Math.floor(fx);
      const x1 = Math.min(w - 1, x0 + 1);
      const dx = fx - x0;
      const v = valores[y0 * w + x0] * (1 - dx) * (1 - dy) + valores[y0 * w + x1] * dx * (1 - dy)
        + valores[y1 * w + x0] * (1 - dx) * dy + valores[y1 * w + x1] * dx * dy;
      const p = (y * W + x) * 4;
      if (v < 0.05) {
        img.data[p + 3] = 0;
        continue;
      }
      const [r, g, b] = corJet(v);
      img.data[p] = r;
      img.data[p + 1] = g;
      img.data[p + 2] = b;
      img.data[p + 3] = Math.round(255 * opacidade * v);
    }
  }
  ctx.putImageData(img, 0, 0);

  destino.width = recorte.width;
  destino.height = recorte.height;
  const d = destino.getContext('2d');
  d.imageSmoothingEnabled = true;
  d.drawImage(recorte, 0, 0);
  d.drawImage(off, 0, 0, destino.width, destino.height);
}
