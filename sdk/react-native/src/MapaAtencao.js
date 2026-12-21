// Componente que desenha o mapa de atenção (CAM) sobre o recorte da foto.
// Puro React Native (não importa o ONNX Runtime) — pode ser usado também com resultados da API.
import React, { useMemo } from 'react';
import { Image, View } from 'react-native';
import { corJet } from './matematica';

function ampliar({ largura, altura, valores }, fator) {
  // interpolação bilinear para suavizar a grade (ex.: 7x7 -> 28x28)
  const W = largura * fator;
  const H = altura * fator;
  const out = new Array(W * H);
  for (let y = 0; y < H; y++) {
    const fy = Math.min(altura - 1, Math.max(0, (y + 0.5) / fator - 0.5));
    const y0 = Math.floor(fy);
    const y1 = Math.min(altura - 1, y0 + 1);
    const dy = fy - y0;
    for (let x = 0; x < W; x++) {
      const fx = Math.min(largura - 1, Math.max(0, (x + 0.5) / fator - 0.5));
      const x0 = Math.floor(fx);
      const x1 = Math.min(largura - 1, x0 + 1);
      const dx = fx - x0;
      const v = valores[y0 * largura + x0] * (1 - dx) * (1 - dy) + valores[y0 * largura + x1] * dx * (1 - dy)
        + valores[y1 * largura + x0] * (1 - dx) * dy + valores[y1 * largura + x1] * dx * dy;
      out[y * W + x] = v;
    }
  }
  return { W, H, out };
}

/**
 * <MapaAtencao uri={r.uriRecorte} mapa={r.mapaAtencao} tamanho={160} />
 */
export default function MapaAtencao({ uri, mapa, tamanho = 160, opacidade = 0.55, fator = 4, style }) {
  const grade = useMemo(() => (mapa ? ampliar(mapa, fator) : null), [mapa, fator]);
  if (!grade) return null;
  const cw = tamanho / grade.W;
  const ch = tamanho / grade.H;
  return (
    <View style={[{ width: tamanho, height: tamanho, borderRadius: 10, overflow: 'hidden' }, style]}>
      {uri ? <Image source={{ uri }} style={{ width: tamanho, height: tamanho, position: 'absolute' }} /> : null}
      {grade.out.map((v, i) => {
        if (v < 0.05) return null;
        const [r, g, b] = corJet(v);
        return (
          <View
            key={i}
            style={{
              position: 'absolute',
              left: (i % grade.W) * cw,
              top: Math.floor(i / grade.W) * ch,
              width: cw + 0.5,
              height: ch + 0.5,
              backgroundColor: `rgba(${r},${g},${b},${(opacidade * v).toFixed(3)})`,
            }}
          />
        );
      })}
    </View>
  );
}
