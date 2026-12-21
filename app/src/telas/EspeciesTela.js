import React, { useMemo, useState } from 'react';
import { ActivityIndicator, Image, Modal, ScrollView, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { Alerta, Botao, Cartao, Chip, s } from '../componentes/comuns';
import FichaEspecie from '../componentes/FichaEspecie';
import { cores } from '../tema';

const MESES = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D'];
const FILTROS = [
  { id: 'todas', rotulo: 'Todas' },
  { id: 'modelo', rotulo: 'No modelo' },
  { id: 'receitas', rotulo: '🍲 Com receitas' },
  { id: 'defeso', rotulo: '🚫 Em defeso' },
  { id: 'parintins', rotulo: '📍 Perto de Parintins' },
];

const semAcento = (t) => (t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

/** Meses (0-11) cobertos por um período de defeso {inicio:'MM-DD', fim:'MM-DD'} */
function mesesDefeso(defeso) {
  if (!defeso) return [];
  const ini = Number(defeso.inicio.slice(0, 2)) - 1;
  const fim = Number(defeso.fim.slice(0, 2)) - 1;
  const out = [];
  for (let m = ini; ; m = (m + 1) % 12) {
    out.push(m);
    if (m === fim || out.length > 12) break;
  }
  return out;
}

function Calendario({ especies, aoAbrir }) {
  const mesAtual = new Date().getMonth();
  const comDefeso = especies.filter((e) => e.defeso);
  return (
    <View>
      <Text style={[s.suave, { marginBottom: 8 }]}>
        Meses de defeso no Amazonas (dados cadastrados; confirme a norma vigente). A coluna destacada é o mês atual.
      </Text>
      <View style={{ flexDirection: 'row', marginLeft: 110 }}>
        {MESES.map((m, i) => (
          <Text key={i} style={{ width: 18, textAlign: 'center', fontSize: 11, fontWeight: i === mesAtual ? '800' : '400', color: cores.suave }}>{m}</Text>
        ))}
      </View>
      {comDefeso.map((e) => {
        const ms = mesesDefeso(e.defeso);
        return (
          <TouchableOpacity key={e.id} onPress={() => aoAbrir(e.id)} style={{ flexDirection: 'row', alignItems: 'center', marginVertical: 3 }}>
            <Text numberOfLines={1} style={{ width: 110, fontSize: 13, color: cores.tinta }}>{e.nome_popular}</Text>
            {MESES.map((_, i) => (
              <View key={i} style={{
                width: 16, height: 16, marginHorizontal: 1, borderRadius: 3,
                backgroundColor: ms.includes(i) ? cores.urucum : '#e7ece9',
                borderWidth: i === mesAtual ? 1.5 : 0, borderColor: cores.tinta,
              }} />
            ))}
          </TouchableOpacity>
        );
      })}
      {comDefeso.length === 0 && <Text style={s.suave}>Nenhuma espécie com defeso cadastrado.</Text>}
    </View>
  );
}

export default function EspeciesTela({ motor, dados, erro }) {
  const [aberta, setAberta] = useState(null);
  const [carregando, setCarregando] = useState(false);
  const [busca, setBusca] = useState('');
  const [filtro, setFiltro] = useState('todas');
  const [painel, setPainel] = useState(null); // 'calendario' | 'dicas'

  const lista = useMemo(() => {
    if (!dados) return [];
    const q = semAcento(busca.trim());
    return dados.especies.filter((e) => {
      if (filtro === 'modelo' && !e.contemplada_pelo_modelo) return false;
      if (filtro === 'receitas' && !e.tem_receitas) return false;
      if (filtro === 'defeso' && !e.em_defeso) return false;
      if (filtro === 'parintins' && !e.perto_de_parintins) return false;
      if (!q) return true;
      return [e.nome_popular, e.nome_cientifico, e.familia, ...(e.outros_nomes || [])].some((t) => semAcento(t).includes(q));
    }).sort((a, b) => Number(b.dossie_curado) - Number(a.dossie_curado) || a.nome_popular.localeCompare(b.nome_popular));
  }, [dados, busca, filtro]);

  const abrir = async (id) => {
    setPainel(null);
    setCarregando(true);
    try {
      setAberta(await motor.especie(id));
    } catch (e) {
      setAberta({ erro: e.message });
    } finally {
      setCarregando(false);
    }
  };

  const dicas = (dados && dados.culinaria_geral) || {};

  return (
    <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 40 }} keyboardShouldPersistTaps="handled">
      <Text style={s.titulo}>Espécies</Text>
      <Text style={[s.suave, { marginBottom: 10 }]}>
        Dossiê de cada espécie: biologia, onde vive, regras de pesca e receitas.
      </Text>
      <TextInput
        value={busca} onChangeText={setBusca} placeholder="🔎 Buscar por nome popular ou científico"
        placeholderTextColor={cores.suave}
        style={{ borderWidth: 1, borderColor: cores.linha, borderRadius: 10, padding: 10, backgroundColor: '#fff', color: cores.tinta }}
      />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginVertical: 10 }}>
        {FILTROS.map((f) => <Chip key={f.id} texto={f.rotulo} ativo={filtro === f.id} onPress={() => setFiltro(f.id)} />)}
      </ScrollView>
      <View style={{ flexDirection: 'row', gap: 10, marginBottom: 12 }}>
        <Botao titulo="📅 Calendário do defeso" tipo="secundario" style={{ flex: 1, paddingHorizontal: 8 }} onPress={() => setPainel('calendario')} />
        <Botao titulo="🔪 Dicas de preparo" tipo="secundario" style={{ flex: 1, paddingHorizontal: 8 }} onPress={() => setPainel('dicas')} />
      </View>
      {erro && <Alerta nivel="alto">{erro}</Alerta>}
      {!dados && !erro && <ActivityIndicator color={cores.folha} />}
      {dados && <Text style={[s.suave, { marginBottom: 8 }]}>{lista.length} de {dados.especies.length} espécies</Text>}
      {lista.map((e) => {
        const foto = e.tem_foto && motor.fotoEspecie ? motor.fotoEspecie(e.id) : null;
        return (
          <TouchableOpacity key={e.id} onPress={() => abrir(e.id)} activeOpacity={0.7}>
            <Cartao style={{ paddingVertical: 10, flexDirection: 'row', alignItems: 'center' }}>
              {foto ? (
                <Image source={foto} style={{ width: 56, height: 56, borderRadius: 10, marginRight: 12, backgroundColor: '#eee' }} />
              ) : (
                <View style={{ width: 56, height: 56, borderRadius: 10, marginRight: 12, backgroundColor: cores.agua, alignItems: 'center', justifyContent: 'center' }}>
                  <Text style={{ fontSize: 24 }}>🐟</Text>
                </View>
              )}
              <View style={{ flex: 1 }}>
                <Text style={{ fontSize: 17, fontWeight: '800', color: cores.rio }}>{e.nome_popular}</Text>
                <Text style={{ fontStyle: 'italic', color: cores.suave, marginBottom: 4 }}>{e.nome_cientifico}</Text>
                <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
                  <Chip texto={e.familia} />
                  {e.em_defeso && <Chip texto="em defeso" fundo="#fbe9e3" cor={cores.urucum} />}
                  {e.tem_receitas && <Chip texto="receitas" fundo="#fdf3dc" cor="#6b4a07" />}
                  {!e.contemplada_pelo_modelo && <Chip texto="fora do modelo" fundo="#eceeed" cor="#555" />}
                </View>
              </View>
            </Cartao>
          </TouchableOpacity>
        );
      })}
      {dados && <Text style={[s.suave, { fontSize: 12 }]}>{dados.aviso}</Text>}

      <Modal visible={!!painel} animationType="slide" onRequestClose={() => setPainel(null)}>
        <ScrollView style={{ backgroundColor: cores.papel }} contentContainerStyle={{ padding: 16, paddingTop: 50, paddingBottom: 40 }}>
          {painel === 'calendario' && (
            <>
              <Text style={s.titulo}>Calendário do defeso</Text>
              <Calendario especies={(dados && dados.especies) || []} aoAbrir={abrir} />
            </>
          )}
          {painel === 'dicas' && (
            <>
              <Text style={s.titulo}>Dicas de preparo</Text>
              {(dicas.dicas || []).map((d, i) => <Text key={i} style={[s.texto, { marginVertical: 5 }]}>•  {d}</Text>)}
              {!!dicas.aviso && <Alerta nivel="medio">{dicas.aviso}</Alerta>}
            </>
          )}
          <Botao titulo="Fechar" tipo="secundario" onPress={() => setPainel(null)} style={{ marginTop: 20 }} />
        </ScrollView>
      </Modal>

      <Modal visible={!!aberta || carregando} animationType="slide" onRequestClose={() => setAberta(null)}>
        <View style={{ flex: 1, backgroundColor: cores.papel }}>
          <ScrollView contentContainerStyle={{ padding: 16, paddingTop: 50, paddingBottom: 40 }}>
            {carregando && <ActivityIndicator size="large" color={cores.folha} />}
            {aberta && aberta.erro && <Alerta nivel="alto">{aberta.erro}</Alerta>}
            {aberta && !aberta.erro && (
              <>
                <Text style={{ fontSize: 28, fontWeight: '800', color: cores.rio }}>{aberta.nome_popular}</Text>
                <Text style={{ fontStyle: 'italic', color: cores.suave, marginBottom: 10 }}>{aberta.nome_cientifico}</Text>
                <FichaEspecie
                  especie={aberta}
                  mostrarAlertas
                  foto={aberta.foto_referencia && motor.fotoEspecie ? motor.fotoEspecie(aberta.id) : null}
                />
              </>
            )}
            <Botao titulo="Fechar" tipo="secundario" onPress={() => setAberta(null)} style={{ marginTop: 20 }} />
          </ScrollView>
        </View>
      </Modal>
    </ScrollView>
  );
}
