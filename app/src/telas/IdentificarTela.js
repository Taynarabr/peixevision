import React, { useState } from 'react';
import { ActivityIndicator, Alert, Image, ScrollView, Text, TextInput, View, useWindowDimensions } from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import MapaAtencao from 'peixevision-react-native/src/MapaAtencao';
import { Alerta, BarraTop, Botao, Cartao, Chip, Medidor, Selo, s } from '../componentes/comuns';
import FichaEspecie from '../componentes/FichaEspecie';
import { cores, pct } from '../tema';

export default function IdentificarTela({ motor, especies }) {
  const { width } = useWindowDimensions();
  const lado = Math.floor((Math.min(width, 600) - 32 - 32 - 10) / 2);
  const [imagemUri, setImagemUri] = useState(null);
  const [carregando, setCarregando] = useState(false);
  const [resultado, setResultado] = useState(null);
  const [erro, setErro] = useState(null);
  const [local, setLocal] = useState('');
  const [fbEstado, setFbEstado] = useState(null); // null | 'escolher' | 'enviado'

  const escolherFoto = async (origem) => {
    const opcoes = { allowsEditing: true, aspect: [1, 1], quality: 0.8, base64: true };
    let r;
    if (origem === 'camera') {
      const perm = await ImagePicker.requestCameraPermissionsAsync();
      if (!perm.granted) {
        Alert.alert('Permissão necessária', 'Permita o acesso à câmera para fotografar o peixe.');
        return;
      }
      r = await ImagePicker.launchCameraAsync(opcoes);
    } else {
      r = await ImagePicker.launchImageLibraryAsync(opcoes);
    }
    if (!r.canceled && r.assets && r.assets[0]) {
      setImagemUri(r.assets[0].uri);
      enviar(r.assets[0]);
    }
  };

  const enviar = async (foto) => {
    setCarregando(true);
    setResultado(null);
    setErro(null);
    setFbEstado(null);
    try {
      setResultado(await motor.identificar(foto, local.trim()));
    } catch (e) {
      setErro(e.message);
    } finally {
      setCarregando(false);
    }
  };

  const feedback = async (correto, especieCorreta) => {
    try {
      await motor.feedback(resultado.id, correto, especieCorreta);
      setFbEstado('enviado');
    } catch (e) {
      Alert.alert('Erro', e.message);
    }
  };

  const r = resultado;
  const e = r && r.especie;

  return (
    <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 40 }} keyboardShouldPersistTaps="handled">
      <Cartao>
        <Text style={s.titulo}>Identificar peixe</Text>
        <Text style={[s.suave, { marginBottom: 12 }]}>
          Fotografe o peixe inteiro, de lado, com boa luz e fundo limpo.
        </Text>
        <View style={{ flexDirection: 'row', gap: 10 }}>
          <Botao titulo="📷  Câmera" onPress={() => escolherFoto('camera')} style={{ flex: 1 }} desativado={carregando} />
          <Botao titulo="🖼️  Galeria" tipo="secundario" onPress={() => escolherFoto('galeria')} style={{ flex: 1 }} desativado={carregando} />
        </View>
        <TextInput
          value={local}
          onChangeText={setLocal}
          placeholder="Local (opcional) — ex.: Feira do Bagaço"
          placeholderTextColor={cores.suave}
          style={{ borderWidth: 1, borderColor: cores.linha, borderRadius: 10, padding: 10, marginTop: 12, color: cores.tinta }}
        />
      </Cartao>

      {carregando && (
        <Cartao style={{ alignItems: 'center' }}>
          {imagemUri && <Image source={{ uri: imagemUri }} style={{ width: 180, height: 180, borderRadius: 12, marginBottom: 12 }} />}
          <ActivityIndicator size="large" color={cores.folha} />
          <Text style={[s.suave, { marginTop: 8 }]}>Analisando com a rede neural…</Text>
        </Cartao>
      )}

      {erro && !carregando && <Alerta nivel="alto">{erro}</Alerta>}

      {r && !carregando && (
        <>
          <Cartao>
            <Selo decisao={r.decisao} />
            <Text style={{ fontSize: 30, fontWeight: '800', color: cores.rio, marginTop: 8 }}>
              {e ? e.nome_popular : r.grupo ? `Gênero ${r.grupo.nome}` : 'Espécie não reconhecida'}
            </Text>
            {e && <Text style={{ fontStyle: 'italic', color: cores.suave, fontSize: 15 }}>{e.nome_cientifico}</Text>}
            <Text style={[s.texto, { marginTop: 8 }]}>{r.mensagem}</Text>
            {r.grupo && (
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', marginTop: 6 }}>
                {r.grupo.especies.map((g) => <Chip key={g.id} texto={`${g.nome_popular} ${pct(g.confianca)}`} />)}
              </View>
            )}

            {e && (
              <View style={{ marginTop: 10 }}>
                <Text style={s.suave}>Confiança da classificação</Text>
                <Medidor valor={r.confianca} />
                <Text style={{ fontWeight: '800', fontSize: 18, color: cores.tinta }}>{pct(r.confianca)}</Text>
              </View>
            )}

            {(r.avisos_imagem || []).map((a, i) => <Alerta key={`a${i}`} nivel="medio">📷 {a}</Alerta>)}
            {(r.alertas || []).map((a, i) => (
              <Alerta key={`l${i}`} nivel={a.nivel}>{a.tipo === 'defeso' ? '🚫 ' : 'ℹ️ '}{a.texto}</Alerta>
            ))}

            <Text style={s.subtitulo}>{e ? 'Top-3' : 'Mais parecidas (não é identificação)'}</Text>
            <BarraTop itens={r.top3} />

            <View style={{ flexDirection: 'row', gap: 10, marginTop: 12 }}>
              <View style={{ flex: 1 }}>
                {imagemUri && <Image source={{ uri: imagemUri }} style={{ width: '100%', aspectRatio: 1, borderRadius: 10 }} />}
                <Text style={[s.suave, { fontSize: 12, marginTop: 4 }]}>Foto enviada</Text>
              </View>
              <View style={{ flex: 1 }}>
                {typeof r.mapa_atencao === 'string' ? (
                  <Image source={{ uri: r.mapa_atencao }} style={{ width: '100%', aspectRatio: 1, borderRadius: 10 }} />
                ) : (
                  <MapaAtencao uri={r.uriRecorte} mapa={r.mapaAtencao} tamanho={lado} />
                )}
                <Text style={[s.suave, { fontSize: 12, marginTop: 4 }]}>Onde a rede “olhou”</Text>
              </View>
            </View>

            <View style={{ borderTopWidth: 1, borderTopColor: cores.linha, marginTop: 16, paddingTop: 12 }}>
              {fbEstado === 'enviado' ? (
                <Alerta nivel="info">Obrigado! Seu retorno ajuda a medir a acurácia em campo e a melhorar o modelo.</Alerta>
              ) : (
                <>
                  <Text style={{ fontWeight: '700', color: cores.tinta, marginBottom: 8 }}>A identificação está correta?</Text>
                  <View style={{ flexDirection: 'row', gap: 10 }}>
                    <Botao titulo="👍  Sim" onPress={() => feedback(true)} style={{ flex: 1 }} />
                    <Botao titulo="Não" tipo="perigo" onPress={() => setFbEstado('escolher')} style={{ flex: 1 }} />
                  </View>
                  {fbEstado === 'escolher' && (
                    <View style={{ marginTop: 10 }}>
                      <Text style={[s.suave, { marginBottom: 6 }]}>Qual é a espécie correta?</Text>
                      <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
                        {especies.map((esp) => (
                          <Chip key={esp.id} texto={esp.nome_popular} onPress={() => feedback(false, esp.id)} />
                        ))}
                        <Chip texto="Outra espécie" fundo="#eceeed" cor="#444" onPress={() => feedback(false, 'outra')} />
                      </View>
                    </View>
                  )}
                </>
              )}
            </View>
            <Text style={[s.suave, { fontSize: 11, marginTop: 12 }]}>
              {motor.tipo === 'local' ? 'No aparelho (offline)' : 'Servidor'} · modelo {r.versao_modelo} · {Math.round(r.tempo_ms)} ms · confiança = saída calibrada da rede neural
            </Text>
          </Cartao>

          {e && (
            <Cartao>
              <Text style={s.titulo}>Sobre a espécie</Text>
              <FichaEspecie especie={e} foto={e.foto_referencia && motor.fotoEspecie ? motor.fotoEspecie(e.id) : null} />
            </Cartao>
          )}
        </>
      )}
    </ScrollView>
  );
}
