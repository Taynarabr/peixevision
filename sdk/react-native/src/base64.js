// Decodificador base64 -> Uint8Array sem dependências (não depende de atob/Buffer).
const TABELA = new Uint8Array(256).fill(255);
'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'.split('').forEach((c, i) => {
  TABELA[c.charCodeAt(0)] = i;
});
TABELA['-'.charCodeAt(0)] = 62; // base64url
TABELA['_'.charCodeAt(0)] = 63;

export function base64ParaBytes(b64) {
  const limpo = b64.replace(/^data:[^,]*,/, '').replace(/[^A-Za-z0-9+/\-_]/g, '');
  const n = Math.floor((limpo.length * 3) / 4);
  const saida = new Uint8Array(n);
  let j = 0;
  for (let i = 0; i < limpo.length; i += 4) {
    const a = TABELA[limpo.charCodeAt(i)];
    const b = TABELA[limpo.charCodeAt(i + 1)];
    const c = i + 2 < limpo.length ? TABELA[limpo.charCodeAt(i + 2)] : 0;
    const d = i + 3 < limpo.length ? TABELA[limpo.charCodeAt(i + 3)] : 0;
    const v = (a << 18) | (b << 12) | (c << 6) | d;
    if (j < n) saida[j++] = (v >> 16) & 255;
    if (j < n && i + 2 < limpo.length) saida[j++] = (v >> 8) & 255;
    if (j < n && i + 3 < limpo.length) saida[j++] = v & 255;
  }
  return saida.subarray(0, j);
}
