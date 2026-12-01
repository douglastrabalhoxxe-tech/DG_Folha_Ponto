const CACHE_NAME = 'tablet-ponto-v19-kiosk-shell';
const CACHE_PREFIX = 'tablet-ponto-';
const TABLET_SHELL = '/tablet/ponto';
const CORE_ASSETS = [
  '/static/tablet_manifest.webmanifest',
  '/static/favicon.svg',
  '/static/ponto-192.png',
  '/static/ponto-512.png',
  '/static/ponto-monochrome-512.png',
  '/static/style.css',
  '/static/vendor/inter/inter.css',
  '/static/vendor/bootstrap/bootstrap.min.css',
  '/static/vendor/bootstrap-icons/bootstrap-icons.min.css',
  '/static/vendor/bootstrap/bootstrap.bundle.min.js'
];
const KIOSK_ASSETS = [
  TABLET_SHELL,
  '/static/js/kiosk_offline_face.js',
  '/static/vendor/onnxruntime-web/ort.wasm.min.js',
  '/static/vendor/onnxruntime-web/ort-wasm-simd-threaded.mjs',
  '/static/vendor/onnxruntime-web/ort-wasm-simd-threaded.wasm'
];

function parsedUrl(value) {
  try {
    return new URL(value);
  } catch (_error) {
    return null;
  }
}

function isStaticAsset(url) {
  return Boolean(parsedUrl(url)?.pathname.startsWith('/static/'));
}

function isApiRequest(url) {
  const path = parsedUrl(url)?.pathname || '';
  return path.startsWith('/api/') || path.startsWith('/apispec');
}

function isHtmlNavigation(request) {
  if (request.mode === 'navigate') return true;
  return (request.headers.get('accept') || '').includes('text/html');
}

function isTabletShell(request) {
  const url = parsedUrl(request.url);
  return Boolean(url && url.origin === self.location.origin &&
    url.pathname === TABLET_SHELL && !url.search);
}

function staticAssetsFromHtml(html) {
  const assets = new Set();
  // O HTML e a fonte canonica das URLs ?v=<hash>. Uma lista fixa deixaria o
  // controller versionado fora do cache na primeira carga, antes do SW controlar
  // a pagina, e o shell offline voltaria sem JavaScript.
  for (const match of html.matchAll(/(?:src|href)=["']([^"']+)["']/g)) {
    const value = match[1];
    if (value.startsWith('/static/')) assets.add(value);
  }
  return [...assets];
}

async function cacheAssetsIndividually(assets) {
  const cache = await caches.open(CACHE_NAME);
  await Promise.all(assets.map(async asset => {
    try {
      const response = await fetch(asset, {cache: 'no-store'});
      if (response.ok && (asset !== TABLET_SHELL ||
        response.headers.get('X-Tablet-Ponto-Mode') === 'terminal')) {
        if (asset === TABLET_SHELL) {
          const linkedAssets = staticAssetsFromHtml(await response.clone().text());
          await cacheAssetsIndividually(linkedAssets);
        }
        await cache.put(asset, response);
      }
    } catch (_error) {
      // A instalacao do SW nao deve derrubar o terminal se um asset opcional
      // ainda estiver sendo instalado no servidor.
    }
  }));
}

self.addEventListener('install', event => {
  event.waitUntil(cacheAssetsIndividually(CORE_ASSETS));
  self.skipWaiting();
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys => Promise.all(
      keys
        .filter(key => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
        .map(key => caches.delete(key))
    ))
  );
  self.clients.claim();
});

self.addEventListener('message', event => {
  if (event.data?.type === 'CACHE_KIOSK_SHELL') {
    event.waitUntil(cacheAssetsIndividually([...CORE_ASSETS, ...KIOSK_ASSETS]));
  }
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET') return;

  // APIs, fotos protegidas e modelos autenticados nunca entram neste cache.
  if (isApiRequest(request.url)) {
    event.respondWith(fetch(request));
    return;
  }

  // O shell do quiosque e network-first: online sempre prevalece; o HTML
  // guardado existe apenas para a contingencia de perda de internet.
  if (isHtmlNavigation(request)) {
    if (!isTabletShell(request)) {
      event.respondWith(fetch(request));
      return;
    }
    event.respondWith(
      fetch(request)
        .then(response => {
          if (response.ok && response.headers.get('X-Tablet-Ponto-Mode') === 'terminal') {
            const cacheResponse = response.clone();
            return caches.open(CACHE_NAME)
              .then(cache => cache.put(TABLET_SHELL, cacheResponse))
              .then(() => response, () => response);
          }
          return response;
        })
        .catch(async () => (await (await caches.open(CACHE_NAME)).match(TABLET_SHELL)) || Response.error())
    );
    return;
  }

  if (!isStaticAsset(request.url)) {
    event.respondWith(fetch(request));
    return;
  }

  // Assets estaticos tambem priorizam a rede e usam cache apenas na falha.
  event.respondWith(
    fetch(request)
      .then(response => {
        if (response.ok) {
          caches.open(CACHE_NAME).then(cache => cache.put(request, response.clone()));
        }
        return response;
      })
      .catch(async () => (await (await caches.open(CACHE_NAME)).match(request)) || Response.error())
  );
});
