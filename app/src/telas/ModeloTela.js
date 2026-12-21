import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Image, ScrollView, Text, TextInput, View } from 'react-native';
import { api } from '../api';
import { Alerta, Botao, Cartao, Chip, s } from '../componentes/comuns';
import { cores, pct } from '../tema';

function Metrica({ valor, rotulo }) {
  return (
    <View style={{ width: '50%', paddingVertical: 8 }}>
      <Text style={{ fontSize: 22, fontWeight: '800', color: cores.rio }}>{valor}</Text>
      <Text style={s.suave}>{rotulo}</Text>
    </View>
  );
}

export default function ModeloTela({ motor, modo, setModo, apiUrl, setApiUrl, erroLocal }) {
  const [info, setInfo] = useState(null);
  const [erro, setErro] = useState(null);
  const [url, setUrl] = useState(apiUrl);
  const [teste, setTeste] = useState(null);

  const carregar = useCallback(async () => {
    setErro(null);
    setInfo(null);
    try {
      setInfo(await motor.modelo());
    } catch (e) {
      setErro(e.message);
    }
  }, [motor]);

  useEffect(() => { carregar(); }, [carregar]);

  const testar = async () => {
    setTeste('testando');
    try {
      const sd = await api.saude(url.trim());
      setTeste(sd.modelo_carregado ? `✔ Conectado · modelo ${sd.arquitetura} (${sd.classes.length} espécies)` : `⚠ Conectado, mas: ${sd.erro_modelo}`);
      setApiUrl(url.trim());
    } catch (e) {
      setTeste(`✖ ${e.message}`);
    }
  };

  const m = info && info.metricas;
  const g = m && m.geral;
  const c = info && info.config;

  return (
    <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 40 }} keyboardShouldPersistTaps="handled">
      <Cartao>
        <Text style={s.subtitulo}>Onde a IA roda</Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', marginVertical: 6 }}>
          <Chip texto="📱 No aparelho (offline)" ativo={modo === 'local'} onPress={() => setModo('local')} />
          <Chip texto="🖥️ Servidor" ativo={modo === 'servidor'} onPress={() => setModo('servidor')} />
        </View>
        {erroLocal && (
          <Alerta nivel="medio">
            Modo offline indisponível: {erroLocal}{'\n'}No Expo Go ele não funciona: gere o app com
            "npx expo run:android" ou "npm run apk".
          </Alerta>
        )}
        {modo === 'local' ? (
          <Text style={s.suave}>A rede neural roda dentro do celular (ONNX Runtime). Não precisa de internet.</Text>
        ) : (
          <>
            <Text style={s.suave}>Endereço do backend (IP do computador ou URL do Colab)</Text>
            <TextInput
              value={url}
              onChangeText={setUrl}
              autoCapitalize="none"
              autoCorrect={false}
              keyboardType="url"
              style={{ borderWidth: 1, borderColor: cores.linha, borderRadius: 10, padding: 10, marginVertical: 8, color: cores.tinta }}
            />
            <Botao titulo={teste === 'testando' ? 'Testando…' : 'Salvar e testar'} onPress={testar} desativado={teste === 'testando'} />
            {teste && teste !== 'testando' && <Text style={[s.texto, { marginTop: 8 }]}>{teste}</Text>}
          </>
        )}
      </Cartao>

      {erro && <Alerta nivel="alto">{erro}</Alerta>}
      {!info && !erro && <ActivityIndicator color={cores.folha} />}
      {info && !info.carregado && <Alerta nivel="alto">{info.erro}</Alerta>}

      {info && info.carregado && (
        <>
          <Cartao>
            <Text style={s.titulo}>Como funciona</Text>
            <Text style={[s.texto, { marginTop: 6 }]}>
              Rede neural convolucional {c.arquitetura} pré-treinada no ImageNet e ajustada para {c.classes.length} espécies
              (transferência de aprendizado). A confiança é calibrada por Temperature Scaling (T = {c.temperatura.toFixed(2)}).
            </Text>
            <Text style={[s.texto, { marginTop: 6 }]}>
              Para não dar respostas indevidamente confiantes, a foto só é considerada identificada se a confiança for
              ≥ {pct(c.limiares.confianca)} e a similaridade com o padrão da espécie for ≥ {c.limiares.similaridade.toFixed(2)}.
            </Text>
            <Text style={s.subtitulo}>Espécies contempladas</Text>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
              {info.especies_contempladas.map((e) => <Chip key={e.id} texto={e.nome_popular} />)}
            </View>
          </Cartao>

          {g && (
            <Cartao>
              <Text style={s.titulo}>Desempenho (teste)</Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', marginTop: 4 }}>
                <Metrica valor={pct(g.acuracia)} rotulo="acurácia" />
                <Metrica valor={pct(g.f1_macro)} rotulo="F1-score macro" />
                <Metrica valor={pct(g.precisao_macro)} rotulo="precisão macro" />
                <Metrica valor={pct(g.recall_macro)} rotulo="recall macro" />
                <Metrica valor={pct(g.acuracia_top3)} rotulo="acurácia top-3" />
                {g.acuracia_top5 != null && <Metrica valor={pct(g.acuracia_top5)} rotulo="acurácia top-5" />}
                {g.acuracia_genero != null && <Metrica valor={pct(g.acuracia_genero)} rotulo="acerto do gênero" />}
                {m.fora_do_escopo && (
                  <Metrica valor={m.fora_do_escopo.auroc['Combinado (MSP + similaridade)'].toFixed(3).replace('.', ',')} rotulo="AUROC fora do escopo" />
                )}
              </View>
              <Text style={s.subtitulo}>Por espécie</Text>
              {Object.entries(m.por_classe).map(([nome, v]) => (
                <View key={nome} style={{ flexDirection: 'row', paddingVertical: 4, borderBottomWidth: 1, borderBottomColor: cores.linha }}>
                  <Text style={{ flex: 1, color: cores.tinta }}>{nome}</Text>
                  <Text style={{ width: 80, textAlign: 'right', color: cores.suave }}>F1 {pct(v.f1)}</Text>
                  <Text style={{ width: 50, textAlign: 'right', color: cores.suave }}>n={v.suporte}</Text>
                </View>
              ))}
              <Text style={[s.suave, { marginTop: 8 }]}>
                Base: {Object.entries(m.n_imagens).map(([k, v]) => `${k} ${v}`).join(' · ')}
              </Text>
            </Cartao>
          )}

          {info.figuras.map((f) => (
            <Cartao key={f.nome} style={{ padding: 10 }}>
              <Image source={{ uri: f.url }} style={{ width: '100%', height: 240 }} resizeMode="contain" />
              <Text style={[s.suave, { fontSize: 12 }]}>{f.nome}</Text>
            </Cartao>
          ))}
        </>
      )}
    </ScrollView>
  );
}
