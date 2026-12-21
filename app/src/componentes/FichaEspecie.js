import React, { useState } from 'react';
import { Image, Linking, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { Alerta, Chip, s } from './comuns';
import { cores } from '../tema';

function Linha({ rotulo, valor }) {
  if (!valor) return null;
  return (
    <View style={{ marginBottom: 8 }}>
      <Text style={s.suave}>{rotulo}</Text>
      <Text style={s.texto}>{valor}</Text>
    </View>
  );
}

function Secao({ titulo, children, inicial = true }) {
  const [aberta, setAberta] = useState(inicial);
  return (
    <View style={{ marginTop: 12, borderTopWidth: 1, borderTopColor: cores.linha, paddingTop: 10 }}>
      <TouchableOpacity onPress={() => setAberta(!aberta)} style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
        <Text style={[s.subtitulo, { marginTop: 0 }]}>{titulo}</Text>
        <Text style={{ color: cores.suave, fontSize: 18 }}>{aberta ? '−' : '+'}</Text>
      </TouchableOpacity>
      {aberta && <View style={{ marginTop: 6 }}>{children}</View>}
    </View>
  );
}

function Receita({ r }) {
  const [aberta, setAberta] = useState(false);
  return (
    <View style={{ backgroundColor: cores.agua, borderRadius: 10, padding: 10, marginBottom: 8 }}>
      <TouchableOpacity onPress={() => setAberta(!aberta)}>
        <Text style={{ fontWeight: '800', color: cores.rio, fontSize: 15 }}>🍽️ {r.nome}</Text>
        <Text style={s.suave}>{r.rendimento} · toque para {aberta ? 'fechar' : 'ver'}</Text>
      </TouchableOpacity>
      {aberta && (
        <View style={{ marginTop: 8 }}>
          <Text style={{ fontWeight: '700', color: cores.tinta }}>Ingredientes</Text>
          {r.ingredientes.map((i, k) => <Text key={k} style={s.texto}>•  {i}</Text>)}
          <Text style={{ fontWeight: '700', color: cores.tinta, marginTop: 8 }}>Modo de preparo</Text>
          {r.modo_preparo.map((p, k) => <Text key={k} style={[s.texto, { marginBottom: 4 }]}>{k + 1}. {p}</Text>)}
          {!!r.dica && <Alerta nivel="info">Dica: {r.dica}</Alerta>}
        </View>
      )}
    </View>
  );
}

function VerificadorTamanho({ minimo }) {
  const [cm, setCm] = useState('');
  const valor = parseFloat(cm.replace(',', '.'));
  return (
    <View style={{ marginTop: 6 }}>
      <Text style={s.suave}>Mediu o peixe? Digite o comprimento total (cm):</Text>
      <TextInput
        value={cm} onChangeText={setCm} keyboardType="numeric" placeholder="ex.: 48"
        placeholderTextColor={cores.suave}
        style={{ borderWidth: 1, borderColor: cores.linha, borderRadius: 10, padding: 8, marginVertical: 6, color: cores.tinta, width: 120 }}
      />
      {!Number.isNaN(valor) && valor > 0 && (
        <Alerta nivel={valor >= minimo ? 'info' : 'alto'}>
          {valor >= minimo
            ? `✔ ${valor} cm está acima do mínimo de ${minimo} cm.`
            : `✖ Abaixo do mínimo de ${minimo} cm: o peixe deve ser devolvido à água.`}
        </Alerta>
      )}
    </View>
  );
}

/** Dossiê completo da espécie. `foto` = fonte de imagem (uri ou require) da foto de referência. */
export default function FichaEspecie({ especie: e, mostrarAlertas = false, foto }) {
  if (!e) return null;
  const c = e.culinaria || {};
  const regras = e.regras || {};
  return (
    <View>
      {mostrarAlertas && (e.alertas || []).map((a, i) => <Alerta key={i} nivel={a.nivel}>{a.texto}</Alerta>)}
      {foto && (
        <View style={{ marginBottom: 10 }}>
          <Image source={foto} style={{ width: '100%', aspectRatio: 4 / 3, borderRadius: 12, backgroundColor: '#eee' }} resizeMode="cover" />
          {e.foto_referencia && (
            <Text style={[s.suave, { fontSize: 11, marginTop: 3 }]}>
              Foto: {e.foto_referencia.atribuicao} ({e.foto_referencia.licenca}) via iNaturalist
            </Text>
          )}
        </View>
      )}
      {!!e.dossie_do_grupo && (
        <Alerta nivel="info">Informações de biologia, pesca e culinária do grupo {e.dossie_do_grupo}.</Alerta>
      )}
      {!!e.descricao && <Text style={[s.texto, { marginBottom: 6 }]}>{e.descricao}</Text>}
      {!!e.fonte_descricao && <Text style={[s.suave, { fontSize: 11, marginBottom: 6 }]}>Fonte: {e.fonte_descricao}</Text>}

      <Secao titulo="🧬 Identificação">
        <Linha rotulo="Família / ordem" valor={`${e.familia || '—'} · ${e.ordem || '—'}`} />
        <Linha rotulo="Outros nomes" valor={(e.outros_nomes || []).join(', ')} />
        <Linha rotulo="Tamanho" valor={e.tamanho} />
        {(e.caracteristicas || []).map((x, i) => <Text key={i} style={[s.texto, { marginBottom: 2 }]}>•  {x}</Text>)}
        {!!e.dica_diferenciacao && <Alerta nivel="info">Não confunda: {e.dica_diferenciacao}</Alerta>}
      </Secao>

      <Secao titulo="🌊 Onde e como vive">
        <Linha rotulo="Habitat" valor={e.habitat} />
        <Linha rotulo="Distribuição" valor={e.distribuicao} />
        <Linha rotulo="Alimentação" valor={e.alimentacao} />
        <Linha rotulo="Comportamento" valor={e.comportamento} />
        <Linha rotulo="Reprodução" valor={e.reproducao} />
        {(e.locais_registro || []).length > 0 && (
          <Linha rotulo="Registrada em (iNaturalist)" valor={e.locais_registro.slice(0, 8).map(([l, n]) => `${l} (${n})`).join(', ')} />
        )}
        {e.registros_perto_de_parintins > 0 && (
          <Alerta nivel="info">📍 {e.registros_perto_de_parintins} registro(s) a até 200 km de Parintins.</Alerta>
        )}
      </Secao>

      <Secao titulo="⚖️ Pesca e conservação">
        <Linha rotulo="Conservação" valor={e.conservacao && `${e.conservacao.status} — ${e.conservacao.fonte}`} />
        {e.conservacao_iucn && e.conservacao_iucn.status !== (e.conservacao || {}).status && (
          <Linha rotulo="Lista vermelha (IUCN)" valor={e.conservacao_iucn.status} />
        )}
        <Linha rotulo="Defeso" valor={e.situacao_defeso && e.situacao_defeso.texto} />
        <Linha rotulo="Regras" valor={regras.observacao && `${regras.observacao}${regras.fonte && regras.fonte !== '—' ? ` (${regras.fonte})` : ''}`} />
        {!!regras.tamanho_minimo_cm && <VerificadorTamanho minimo={regras.tamanho_minimo_cm} />}
      </Secao>

      <Secao titulo="🍲 Na cozinha" inicial={!!(c.receitas && c.receitas.length)}>
        <Linha rotulo="Sabor e textura" valor={c.sabor_textura} />
        <Linha rotulo="Espinhas" valor={c.espinhas} />
        <Linha rotulo="Como limpar e preparar" valor={c.preparo} />
        {!!c.observacao && <Text style={[s.suave, { marginBottom: 6 }]}>{c.observacao}</Text>}
        {(c.preparos_tipicos || []).length > 0 && (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', marginBottom: 6 }}>
            {c.preparos_tipicos.map((p) => <Chip key={p} texto={p} />)}
          </View>
        )}
        {(c.receitas || []).map((r) => <Receita key={r.nome} r={r} />)}
      </Secao>

      <Secao titulo="✨ Curiosidades e importância" inicial={false}>
        <Linha rotulo="Curiosidade" valor={e.curiosidades} />
        <Linha rotulo="Importância" valor={e.importancia} />
      </Secao>

      {e.links && Object.keys(e.links).length > 0 && (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', marginTop: 12 }}>
          {Object.entries(e.links).map(([nome, url]) => (
            <Chip key={nome} texto={`🔗 ${nome}`} onPress={() => Linking.openURL(url)} />
          ))}
        </View>
      )}
    </View>
  );
}
