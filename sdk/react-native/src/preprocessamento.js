// Pré-processamento no celular: igual ao do treino (menor lado -> 256, recorte central 224,
// normalização ImageNet) + verificação de qualidade da foto.
import { Image } from 'react-native';
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';
import jpeg from 'jpeg-js';
import { base64ParaBytes } from './base64';

export function tamanhoDaImagem(uri) {
  return new Promise((resolve, reject) => {
    Image.getSize(uri, (largura, altura) => resolve({ largura, altura }), reject);
  });
}

async function renderizar(contexto) {
  const ref = await contexto.renderAsync();
  const r = await ref.saveAsync({ format: SaveFormat.JPEG, compress: 1, base64: true });
  return r;
}

/**
 * Redimensiona/recorta a foto e devolve:
 *  - tensor: Float32Array [lote, 3, tam, tam] (lote 2 = original + espelhada, para TTA)
 *  - rgba: pixels do recorte (Uint8Array RGBA), para a verificação de qualidade
 *  - uriRecorte: arquivo JPEG do recorte (é sobre ele que o mapa de atenção é desenhado)
 */
export async function prepararImagem(uri, { largura, altura }, config, tta = true) {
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

  let r = await renderizar(
    ImageManipulator.manipulate(uri)
      .resize({ width: nw, height: nh })
      .crop({ originX: esq, originY: topo, width: tam, height: tam }),
  );
  if (r.width !== tam || r.height !== tam) {
    // arredondamentos de plataforma: garante exatamente tam x tam
    r = await renderizar(ImageManipulator.manipulate(r.uri).resize({ width: tam, height: tam }));
  }
  const img = jpeg.decode(base64ParaBytes(r.base64), { useTArray: true, formatAsRGBA: true });
  if (img.width !== tam || img.height !== tam) {
    throw new Error(`Recorte com tamanho inesperado: ${img.width}x${img.height}`);
  }

  const media = config.media || [0.485, 0.456, 0.406];
  const desvio = config.desvio || [0.229, 0.224, 0.225];
  const lote = tta ? 2 : 1;
  const plano = tam * tam;
  const tensor = new Float32Array(lote * 3 * plano);
  for (let y = 0; y < tam; y++) {
    for (let x = 0; x < tam; x++) {
      const p = (y * tam + x) * 4;
      for (let c = 0; c < 3; c++) {
        const v = (img.data[p + c] / 255 - media[c]) / desvio[c];
        tensor[c * plano + y * tam + x] = v;
        if (tta) tensor[3 * plano + c * plano + y * tam + (tam - 1 - x)] = v; // espelhada
      }
    }
  }
  return { tensor, lote, tam, rgba: img.data, uriRecorte: r.uri };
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
  // o recorte do celular é menor que a imagem analisada no Python; limiar levemente maior
  if (variancia < 60) avisos.push('A foto pode estar desfocada; segure firme e toque na tela para focar.');
  return avisos;
}
