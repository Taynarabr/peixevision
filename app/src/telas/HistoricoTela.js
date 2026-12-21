import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Image, RefreshControl, ScrollView, Text, TouchableOpacity, View } from 'react-native';
import { Alerta, Cartao, Selo, s } from '../componentes/comuns';
import { cores, pct } from '../tema';

function Numero({ valor, rotulo }) {
  return (
    <Cartao style={{ flex: 1, minWidth: '45%', marginRight: 8, padding: 12 }}>
      <Text style={{ fontSize: 24, fontWeight: '800', color: cores.rio }}>{valor}</Text>
      <Text style={s.suave}>{rotulo}</Text>
    </Cartao>
  );
}

export default function HistoricoTela({ motor, especies }) {
  const [itens, setItens] = useState([]);
  const [est, setEst] = useState(null);
  const [erro, setErro] = useState(null);
  const [atualizando, setAtualizando] = useState(false);

  const carregar = useCallback(async () => {
    setAtualizando(true);
    setErro(null);
    try {
      const [h, e] = await Promise.all([motor.historico(), motor.estatisticas()]);
      setItens(h);
      setEst(e);
    } catch (e) {
      setErro(e.message);
    } finally {
      setAtualizando(false);
    }
  }, [motor]);

  useEffect(() => { carregar(); }, [carregar]);

  const nomeDe = (id) => (id === 'outra' ? 'outra espécie' : (especies.find((e) => e.id === id) || {}).nome_popular || id);

  const apagar = (id) => Alert.alert('Apagar registro', 'Deseja apagar esta identificação?', [
    { text: 'Cancelar', style: 'cancel' },
    { text: 'Apagar', style: 'destructive', onPress: async () => { await motor.apagar(id); carregar(); } },
  ]);

  return (
    <ScrollView
      contentContainerStyle={{ padding: 16, paddingBottom: 40 }}
      refreshControl={<RefreshControl refreshing={atualizando} onRefresh={carregar} />}
    >
      <Text style={s.titulo}>Histórico</Text>
      <Text style={[s.suave, { marginBottom: 12 }]}>Puxe para baixo para atualizar.</Text>
      {erro && <Alerta nivel="alto">{erro}</Alerta>}
      {est && (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
          <Numero valor={est.total} rotulo="identificações" />
          <Numero valor={(est.por_decisao && est.por_decisao.identificado) || 0} rotulo="com boa confiança" />
          <Numero valor={est.feedback.avaliadas} rotulo="avaliadas por usuários" />
          <Numero valor={pct(est.feedback.acuracia_em_campo)} rotulo="acurácia em campo" />
        </View>
      )}
      {itens.length === 0 && !erro && !atualizando && (
        <Cartao><Text style={[s.suave, { textAlign: 'center' }]}>Nenhuma identificação ainda.</Text></Cartao>
      )}
      {itens.map((r) => (
        <TouchableOpacity key={r.id} onLongPress={() => apagar(r.id)} activeOpacity={0.8}>
          <Cartao style={{ flexDirection: 'row', alignItems: 'center', padding: 10 }}>
            <Image source={{ uri: r.miniatura }} style={{ width: 64, height: 64, borderRadius: 10, backgroundColor: '#eee' }} />
            <View style={{ flex: 1, marginLeft: 12 }}>
              <Text style={{ fontWeight: '800', color: cores.tinta, fontSize: 16 }}>{r.nome_popular || 'Não reconhecido'}</Text>
              <View style={{ marginVertical: 3 }}><Selo decisao={r.decisao} /></View>
              <Text style={s.suave}>
                {new Date(r.criado_em).toLocaleString('pt-BR')} · {pct(r.confianca)}{r.local ? ` · ${r.local}` : ''}
              </Text>
              {r.feedback_correto === true && <Text style={[s.suave, { color: cores.folha }]}>✔ confirmado pelo usuário</Text>}
              {r.feedback_correto === false && (
                <Text style={[s.suave, { color: cores.urucum }]}>✖ corrigido para {nomeDe(r.especie_correta)}</Text>
              )}
            </View>
          </Cartao>
        </TouchableOpacity>
      ))}
      {itens.length > 0 && <Text style={[s.suave, { fontSize: 12 }]}>Toque e segure um item para apagá-lo.</Text>}
    </ScrollView>
  );
}
