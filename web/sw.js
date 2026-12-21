// Service worker do PeixeVision: deixa o app abrir e identificar sem internet depois de instalado.
// Estratégia: o site e o modelo vêm da rede quando há internet (assim as atualizações chegam) e do
// cache quando não há. A biblioteca ONNX (CDN) fica em cache porque é uma versão fixa.
const CACHE = 'peixevision-v1';
const ARQUIVOS = [
  './', './index.html', './app.js', './motor.js', './imagem.js', './manifest.webmanifest',
  './icons/icon-192.png', './icons/icon-512.png',
];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(ARQUIVOS)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((chaves) => Promise.all(chaves.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  const doSite = url.origin === self.location.origin;
  const cdn = url.hostname === 'cdn.jsdelivr.net';
  if (!doSite && !cdn) return;

  if (cdn) {
    e.respondWith(caches.open(CACHE).then(async (c) => {
      const cache = await c.match(req);
      if (cache) return cache;
      const resp = await fetch(req);
      if (resp.ok) c.put(req, resp.clone());
      return resp;
    }));
    return;
  }

  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try {
      const resp = await fetch(req);
      if (resp.ok) cache.put(req, resp.clone());
      return resp;
    } catch (erro) {
      const salvo = await cache.match(req) || await cache.match(req, { ignoreSearch: true });
      if (salvo) return salvo;
      if (req.mode === 'navigate') return cache.match('./index.html');
      throw erro;
    }
  })());
});
