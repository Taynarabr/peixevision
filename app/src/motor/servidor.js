// Motor "servidor": usa a API FastAPI (backend/). Funciona até no Expo Go.
import { api, urlDe } from '../api';

export function criarMotorServidor(base) {
  return {
    tipo: 'servidor',
    descricao: `Servidor ${base}`,
    saude: () => api.saude(base),
    especies: () => api.especies(base),
    especie: (id) => api.especie(base, id),
    fotoEspecie: (id) => ({ uri: urlDe(base, `/api/especies/${id}/foto`) }),
    async identificar(foto, local) {
      const r = await api.identificar(base, foto.base64, local);
      return { ...r, fotoUri: foto.uri };
    },
    async historico() {
      const h = await api.historico(base);
      return h.itens.map((r) => ({ ...r, miniatura: urlDe(base, r.miniatura_url) }));
    },
    estatisticas: () => api.estatisticas(base),
    feedback: (id, correto, especie) => api.feedback(base, id, correto, especie),
    apagar: (id) => api.apagar(base, id),
    async modelo() {
      const m = await api.modelo(base);
      return { ...m, figuras: m.figuras.map((f) => ({ ...f, url: urlDe(base, f.url) })) };
    },
  };
}
