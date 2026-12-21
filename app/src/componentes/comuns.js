import React from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { cores, pct, ROTULO_DECISAO } from '../tema';

export function Cartao({ children, style }) {
  return <View style={[s.cartao, style]}>{children}</View>;
}

export function Botao({ titulo, onPress, tipo = 'primario', desativado, style }) {
  const estilos = { primario: s.bPrim, secundario: s.bSec, perigo: s.bPerigo };
  const texto = { primario: s.tPrim, secundario: s.tSec, perigo: s.tPerigo };
  return (
    <TouchableOpacity
      style={[s.botao, estilos[tipo], desativado && { opacity: 0.5 }, style]}
      onPress={onPress}
      disabled={desativado}
      accessibilityRole="button"
    >
      <Text style={[s.tBotao, texto[tipo]]}>{titulo}</Text>
    </TouchableOpacity>
  );
}

export function Selo({ decisao }) {
  return (
    <View style={[s.selo, { backgroundColor: cores[decisao] || cores.suave }]}>
      <Text style={s.tSelo}>{ROTULO_DECISAO[decisao] || decisao}</Text>
    </View>
  );
}

export function Medidor({ valor, cor = cores.folha, altura = 10 }) {
  const largura = `${Math.max(0, Math.min(1, valor || 0)) * 100}%`;
  return (
    <View style={[s.trilho, { height: altura }]}>
      <View style={{ width: largura, height: '100%', backgroundColor: cor, borderRadius: 99 }} />
    </View>
  );
}

export function BarraTop({ itens }) {
  return (
    <View>
      {itens.map((t) => (
        <View key={t.id} style={s.linhaTop}>
          <Text style={s.nomeTop} numberOfLines={1}>{t.nome_popular}</Text>
          <View style={{ flex: 1 }}><Medidor valor={t.confianca} cor="#7fa99c" altura={8} /></View>
          <Text style={s.valorTop}>{pct(t.confianca)}</Text>
        </View>
      ))}
    </View>
  );
}

export function Alerta({ nivel = 'info', children }) {
  const estilo = { alto: s.aAlto, medio: s.aMedio, info: s.aInfo }[nivel] || s.aInfo;
  const texto = { alto: '#7a2a10', medio: '#6b4a07', info: cores.rio }[nivel] || cores.rio;
  return (
    <View style={[s.alerta, estilo]}>
      <Text style={{ color: texto, fontSize: 14, lineHeight: 20 }}>{children}</Text>
    </View>
  );
}

export function Chip({ texto, cor = cores.rio, fundo = cores.agua, onPress, ativo }) {
  const C = onPress ? TouchableOpacity : View;
  return (
    <C onPress={onPress} style={[s.chip, { backgroundColor: ativo ? cores.rio : fundo }]}>
      <Text style={{ color: ativo ? '#fff' : cor, fontSize: 12, fontWeight: '600' }}>{texto}</Text>
    </C>
  );
}

export const s = StyleSheet.create({
  cartao: {
    backgroundColor: cores.branco, borderRadius: 14, padding: 16, marginBottom: 14,
    borderWidth: 1, borderColor: cores.linha,
    shadowColor: '#0d3b3a', shadowOpacity: 0.06, shadowRadius: 8, shadowOffset: { width: 0, height: 2 }, elevation: 2,
  },
  botao: { paddingVertical: 12, paddingHorizontal: 16, borderRadius: 10, alignItems: 'center', justifyContent: 'center' },
  bPrim: { backgroundColor: cores.rio },
  bSec: { backgroundColor: cores.agua },
  bPerigo: { backgroundColor: '#fbe9e3' },
  tBotao: { fontSize: 15, fontWeight: '700' },
  tPrim: { color: '#fff' },
  tSec: { color: cores.rio },
  tPerigo: { color: cores.urucum },
  selo: { alignSelf: 'flex-start', paddingHorizontal: 10, paddingVertical: 3, borderRadius: 99 },
  tSelo: { color: '#fff', fontWeight: '700', fontSize: 12 },
  trilho: { backgroundColor: '#e7ece9', borderRadius: 99, overflow: 'hidden', marginVertical: 4 },
  linhaTop: { flexDirection: 'row', alignItems: 'center', marginVertical: 4 },
  nomeTop: { width: 110, fontSize: 13, color: cores.tinta },
  valorTop: { width: 56, textAlign: 'right', fontSize: 13, color: cores.suave },
  alerta: { borderRadius: 10, padding: 10, marginVertical: 5, borderLeftWidth: 4 },
  aAlto: { backgroundColor: '#fbe9e3', borderLeftColor: cores.urucum },
  aMedio: { backgroundColor: '#fdf3dc', borderLeftColor: cores.sol },
  aInfo: { backgroundColor: cores.agua, borderLeftColor: cores.rio2 },
  chip: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 99, marginRight: 6, marginBottom: 6 },
  titulo: { fontSize: 22, fontWeight: '800', color: cores.rio },
  subtitulo: { fontSize: 16, fontWeight: '700', color: cores.rio, marginTop: 12, marginBottom: 4 },
  suave: { color: cores.suave, fontSize: 13 },
  texto: { color: cores.tinta, fontSize: 15, lineHeight: 22 },
});
