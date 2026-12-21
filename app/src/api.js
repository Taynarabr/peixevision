// Cliente da API PeixeVision
const limpar = (base) => base.replace(/\/+$/, '');

async function requisitar(base, caminho, opcoes = {}, tempoLimite = 30000) {
  const controle = new AbortController();
  const timer = setTimeout(() => controle.abort(), tempoLimite);
  try {
    const r = await fetch(limpar(base) + caminho, { ...opcoes, signal: controle.signal });
    const corpo = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(corpo.detail || `Erro ${r.status}`);
    return corpo;
  } catch (e) {
    if (e.name === 'AbortError') throw new Error('O servidor demorou para responder. Verifique a conexão.');
    if (e.message && e.message.includes('Network request failed')) {
      throw new Error('Não foi possível conectar ao servidor. Confira o endereço na aba Modelo → Conexão.');
    }
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

export const urlDe = (base, caminho) => limpar(base) + caminho;

export const api = {
  saude: (b) => requisitar(b, '/api/saude', {}, 8000),
  especies: (b) => requisitar(b, '/api/especies'),
  especie: (b, id) => requisitar(b, `/api/especies/${id}`),
  identificar: (b, base64, local) =>
    requisitar(b, '/api/identificar', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ imagem: base64, local: local || null }),
    }, 60000),
  historico: (b) => requisitar(b, '/api/historico?limite=100'),
  estatisticas: (b) => requisitar(b, '/api/estatisticas'),
  feedback: (b, id, correto, especieCorreta) =>
    requisitar(b, `/api/historico/${id}/feedback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ correto, especie_correta: correto ? null : especieCorreta }),
    }),
  apagar: (b, id) => requisitar(b, `/api/historico/${id}`, { method: 'DELETE' }),
  modelo: (b) => requisitar(b, '/api/modelo'),
};
