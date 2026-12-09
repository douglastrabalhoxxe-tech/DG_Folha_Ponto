/* Portal do Funcionario — SW leve (P-36)
 * - Cache de assets estaticos basicos
 * - HTML: network-first (sem gravar dados sensiveis de ponto)
 * - Notificacoes: clique abre a tela correspondente ao tipo do push (P-47)
 */
const CACHE_NAME = 'funcionario-app-v10-static';
const CACHE_PREFIX = 'funcionario-app-';
const CORE_ASSETS = [
  '/static/favicon.svg',
  '/branding/icon-192.png',
  '/branding/icon-512.png',
  '/static/style.css',
  '/static/vendor/inter/inter.css',
  '/static/vendor/bootstrap/bootstrap.min.css',
  '/static/vendor/bootstrap-icons/bootstrap-icons.min.css',
  '/static/vendor/bootstrap/bootstrap.bundle.min.js',
  '/static/dg_projetos_manifest.webmanifest',
  '/static/funcionario_offline.html',
  '/static/css/pages/funcionario_offline.css',
  '/static/js/pages/funcionario_offline.js'
];

function isStaticAsset(url) {
  try {
    const path = new URL(url).pathname;
    // /branding/ traz apenas a identidade visual do tenant (logo/icones).
    return path.startsWith('/static/') || path.startsWith('/branding/');
  } catch (_err) {
    return false;
  }
}

function isApiRequest(url) {
  try {
    const path = new URL(url).pathname;
    return path.startsWith('/api/') || path.startsWith('/apispec');
  } catch (_err) {
    return false;
  }
}

function isHtmlNavigation(request) {
  if (request.mode === 'navigate') return true;
  const accept = request.headers.get('accept') || '';
  return accept.includes('text/html');
}

const PUSH_DEEP_LINKS = Object.freeze({
  aviso: '/app/funcionario/mes#avisos-rh',
  aviso_rh: '/app/funcionario/mes#avisos-rh',
  vale: '/app/funcionario/mes#vales-descontos',
  vale_lancado: '/app/funcionario/mes#vales-descontos',
  espelho: '/app/funcionario/espelho',
  espelho_disponivel: '/app/funcionario/espelho',
  ciencia: '/app/funcionario/espelho',
  ciencia_espelho: '/app/funcionario/espelho',
  contestacao: '/app/funcionario/contestacoes',
  contestacao_atualizada: '/app/funcionario/contestacoes',
  pendencia_ponto: '/app/funcionario/ponto'
});

const PUSH_TYPES_WITH_PERIOD = new Set([
  'vale',
  'vale_lancado',
  'espelho',
  'espelho_disponivel',
  'ciencia',
  'ciencia_espelho',
  'pendencia_ponto'
]);

const PUSH_SCIENCE_TYPES = new Set([
  'espelho',
  'espelho_disponivel',
  'ciencia',
  'ciencia_espelho'
]);

function normalizePushType(value) {
  return String(value || '').trim().toLowerCase().replace(/[- ]/g, '_');
}

function validInteger(value, min, max) {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed >= min && parsed <= max ? parsed : null;
}

function resolvePushDeepLink(payload) {
  const data = payload && typeof payload === 'object' ? payload : {};
  const tipo = normalizePushType(data.tipo);
  const mappedUrl = PUSH_DEEP_LINKS[tipo];
  let target;

  try {
    target = new URL(mappedUrl || data.url || '/app/funcionario/', self.location.origin);
  } catch (_err) {
    target = new URL('/app/funcionario/', self.location.origin);
  }
  if (target.origin !== self.location.origin ||
      !(target.pathname === '/app/funcionario' ||
        target.pathname.startsWith('/app/funcionario/'))) {
    target = new URL('/app/funcionario/', self.location.origin);
  }

  if (mappedUrl) {
    const meta = data.meta && typeof data.meta === 'object' ? data.meta : {};
    const mes = validInteger(
      meta.mes !== undefined ? meta.mes : meta.mes_desconto,
      1,
      12
    );
    const ano = validInteger(
      meta.ano !== undefined ? meta.ano : meta.ano_desconto,
      2000,
      2100
    );
    if (PUSH_TYPES_WITH_PERIOD.has(tipo) && mes !== null && ano !== null) {
      target.searchParams.set('mes', String(mes));
      target.searchParams.set('ano', String(ano));
    } else if ((tipo === 'contestacao' || tipo === 'contestacao_atualizada') && ano !== null) {
      target.searchParams.set('ano', String(ano));
    }

    const contestacaoId = validInteger(meta.contestacao_id, 1, Number.MAX_SAFE_INTEGER);
    if ((tipo === 'contestacao' || tipo === 'contestacao_atualizada') && contestacaoId !== null) {
      target.searchParams.set('id', String(contestacaoId));
    }
    if (PUSH_SCIENCE_TYPES.has(tipo)) {
      target.searchParams.set('aceitar', '1');
    }
  }

  return `${target.pathname}${target.search}${target.hash}`;
}

self.addEventListener('install', (event) => {
  // Precache item a item: um asset ausente (ex.: branding de um tenant) nao
  // pode invalidar todo o shell offline.
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => Promise.all(
      CORE_ASSETS.map((asset) => cache.add(asset).catch(() => null))
    )).catch(() => null)
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(
      keys.filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
        .map((key) => caches.delete(key))
    ))
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  // O escopo raiz serve ao push do Portal, mas nao deve substituir o shell
  // offline do terminal quando ambos usam a mesma origem.
  if (new URL(request.url).pathname.startsWith('/tablet/')) {
    event.respondWith(fetch(request));
    return;
  }

  // Nunca cachear API / dados de ponto.
  if (isApiRequest(request.url)) {
    event.respondWith(fetch(request));
    return;
  }

  // HTML (navegacao): network-first; offline usa shell fixo, sem dados
  // pessoais em cache.
  if (isHtmlNavigation(request)) {
    event.respondWith(
      fetch(request).catch(() => caches.open(CACHE_NAME).then((cache) => cache.match('/static/funcionario_offline.html')))
    );
    return;
  }

  // Demais requisicoes fora de /static/ (branding, sw.js, etc.) vao direto a
  // rede: o shell offline nao substitui imagens nem scripts.
  if (!isStaticAsset(request.url)) {
    event.respondWith(fetch(request));
    return;
  }

  // Assets estaticos: network-first com fallback de cache.
  event.respondWith(
    fetch(request)
      .then((response) => {
        if (response && response.ok) {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, copy)).catch(() => null);
        }
        return response;
      })
      .catch(() => caches.open(CACHE_NAME).then((cache) => cache.match(request, {ignoreVary: true})).then((cached) => cached || Response.error()))
  );
});

self.addEventListener('push', (event) => {
  let payload = {};
  try {
    payload = event.data ? event.data.json() : {};
  } catch (_err) {
    try {
      payload = { body: event.data ? event.data.text() : '', title: 'Folha Ponto' };
    } catch (_err2) {
      payload = {};
    }
  }

  const title = payload.title || 'Folha Ponto';
  const targetUrl = resolvePushDeepLink(payload);
  const options = {
    body: payload.body || 'Você tem uma nova notificação.',
    icon: '/branding/icon-192.png',
    badge: '/branding/icon-192.png',
    tag: payload.tag || 'folha-ponto-push',
    renotify: true,
    requireInteraction: payload.requireInteraction !== false,
    vibrate: [120, 60, 120],
    data: {
      url: targetUrl,
      notif_id: payload.notif_id || null,
      tipo: payload.tipo || 'info',
      meta: payload.meta || {}
    }
  };

  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();

  // Revalida tambem notificacoes criadas por uma versao antiga do SW. Assim,
  // event.notification.data.url nunca consegue abrir outra origem no clique.
  const notificationData = event.notification.data || {};
  const targetUrl = resolvePushDeepLink(notificationData);

  event.waitUntil((async () => {
    const targetAbsoluteUrl = new URL(targetUrl, self.location.origin).href;
    const openClients = await clients.matchAll({
      type: 'window',
      includeUncontrolled: true
    });

    for (const client of openClients) {
      let clientUrl;
      try {
        clientUrl = new URL(client.url);
      } catch (_err) {
        continue;
      }
      const portalWindow = clientUrl.origin === self.location.origin &&
        (clientUrl.pathname === '/app/funcionario' ||
          clientUrl.pathname.startsWith('/app/funcionario/'));
      if (!portalWindow) continue;
      if ('focus' in client) {
        try {
          if ('navigate' in client && client.url !== targetAbsoluteUrl) {
            await client.navigate(targetUrl);
          }
          return await client.focus();
        } catch (_err) {
          // Uma aba fechando nao pode impedir a abertura de outra do Portal.
        }
      }
    }

    if (clients.openWindow) {
      return clients.openWindow(targetUrl);
    }
    return undefined;
  })());
});
