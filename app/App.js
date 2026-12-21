import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Platform, StatusBar as RNStatusBar, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { API_PADRAO, MODO_PADRAO } from './src/config';
import { criarMotorLocal } from './src/motor/local';
import { criarMotorServidor } from './src/motor/servidor';
import { cores } from './src/tema';
import IdentificarTela from './src/telas/IdentificarTela';
import EspeciesTela from './src/telas/EspeciesTela';
import HistoricoTela from './src/telas/HistoricoTela';
import ModeloTela from './src/telas/ModeloTela';

const ABAS = [
  { id: 'identificar', rotulo: 'Identificar', icone: '📷' },
  { id: 'especies', rotulo: 'Espécies', icone: '🐟' },
  { id: 'historico', rotulo: 'Histórico', icone: '🕘' },
  { id: 'modelo', rotulo: 'Modelo', icone: '📊' },
];

const TOPO = Platform.OS === 'android' ? (RNStatusBar.currentHeight || 24) : Platform.OS === 'ios' ? 50 : 0;

export default function App() {
  const [aba, setAba] = useState('identificar');
  const [modo, setModo] = useState(MODO_PADRAO); // 'local' (no aparelho) | 'servidor'
  const [apiUrl, setApiUrl] = useState(API_PADRAO);
  const [motor, setMotor] = useState(null);
  const [erroLocal, setErroLocal] = useState(null);
  const [especies, setEspecies] = useState(null);
  const [erroEspecies, setErroEspecies] = useState(null);
  const [online, setOnline] = useState(null);
  const motorLocal = useRef(null);

  // cria o "motor" de IA conforme o modo escolhido
  useEffect(() => {
    let ativo = true;
    (async () => {
      if (modo === 'local') {
        try {
          if (!motorLocal.current) motorLocal.current = await criarMotorLocal();
          if (ativo) { setMotor(motorLocal.current); setErroLocal(null); }
        } catch (e) {
          if (ativo) { setErroLocal(e.message); setModo('servidor'); }
        }
      } else if (ativo) {
        setMotor(criarMotorServidor(apiUrl));
      }
    })();
    return () => { ativo = false; };
  }, [modo, apiUrl]);

  const carregarBase = useCallback(async () => {
    if (!motor) return;
    setErroEspecies(null);
    try {
      const [sd, esp] = await Promise.all([motor.saude(), motor.especies()]);
      setOnline(sd.modelo_carregado ? 'ok' : 'sem_modelo');
      setEspecies(esp);
    } catch (e) {
      setOnline('offline');
      setErroEspecies(e.message);
    }
  }, [motor]);

  useEffect(() => { carregarBase(); }, [carregarBase]);

  const listaEspecies = (especies && especies.especies) || [];
  const rotuloModo = motor && motor.tipo === 'local' ? '📱 offline' : '🖥️ servidor';
  const textoEstado = { ok: `● ${rotuloModo}`, sem_modelo: '● sem modelo', offline: '● sem conexão' }[online] || '…';
  const corEstado = { ok: '#8fe3b0', sem_modelo: '#f5c96b', offline: '#f39b7f' }[online] || '#cfe3de';

  return (
    <View style={estilos.raiz}>
      <StatusBar style="light" />
      <View style={[estilos.cabecalho, { paddingTop: TOPO + 10 }]}>
        <Text style={estilos.marca}>🐟 PeixeVision</Text>
        <TouchableOpacity onPress={() => (online === 'offline' ? setAba('modelo') : carregarBase())}>
          <Text style={{ color: corEstado, fontWeight: '700', fontSize: 12 }}>{textoEstado}</Text>
        </TouchableOpacity>
      </View>

      <View style={{ flex: 1 }}>
        {!motor ? (
          <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
            <ActivityIndicator size="large" color={cores.folha} />
            <Text style={{ color: cores.suave, marginTop: 8 }}>Carregando a rede neural…</Text>
          </View>
        ) : (
          <>
            {aba === 'identificar' && <IdentificarTela motor={motor} especies={listaEspecies} />}
            {aba === 'especies' && <EspeciesTela motor={motor} dados={especies} erro={erroEspecies} />}
            {aba === 'historico' && <HistoricoTela motor={motor} especies={listaEspecies} />}
            {aba === 'modelo' && (
              <ModeloTela motor={motor} modo={modo} setModo={setModo} apiUrl={apiUrl} setApiUrl={setApiUrl} erroLocal={erroLocal} />
            )}
          </>
        )}
      </View>

      <View style={estilos.barra}>
        {ABAS.map((a) => (
          <TouchableOpacity key={a.id} style={estilos.botaoAba} onPress={() => setAba(a.id)} accessibilityRole="tab">
            <Text style={{ fontSize: 20, opacity: aba === a.id ? 1 : 0.55 }}>{a.icone}</Text>
            <Text style={[estilos.rotuloAba, aba === a.id && { color: cores.rio, fontWeight: '800' }]}>{a.rotulo}</Text>
          </TouchableOpacity>
        ))}
      </View>
    </View>
  );
}

const estilos = StyleSheet.create({
  raiz: { flex: 1, backgroundColor: cores.papel },
  cabecalho: {
    backgroundColor: cores.rio, paddingHorizontal: 16, paddingBottom: 12,
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
  },
  marca: { color: '#fff', fontSize: 22, fontWeight: '800' },
  barra: {
    flexDirection: 'row', backgroundColor: '#fff', borderTopWidth: 1, borderTopColor: cores.linha,
    paddingBottom: Platform.OS === 'ios' ? 24 : 8, paddingTop: 6,
  },
  botaoAba: { flex: 1, alignItems: 'center' },
  rotuloAba: { fontSize: 11, color: cores.suave, marginTop: 2 },
});
