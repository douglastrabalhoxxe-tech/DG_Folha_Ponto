/* Portal do Funcionario — SW com experiencia completa offline (P-36 + Kiosk)
 * - Cache do shell do tablet/ponto (modo portal) com reconhecimento facial,
 *   GPS, criptografia IndexedDB, provas ECDSA e sincronizacao em lote
 * - HTML: network-first; offline serve o shell do tablet cacheado
 * - Notificacoes: clique abre a tela correspondente ao tipo do push (P-47)
 * - Retencao: 15 dias; limpeza automatica apos sincronizacao confirmada
 */
const CACHE_NAME = 'funcionario-app-v17-login-offline-redirect-bater-ponto';
const CACHE_PREFIX = 'funcionario-app-';
const TABLET_SHELL = '/tablet/ponto';
const PORTAL_SHELL = '/tablet/ponto?origem=portal';
const PORTAL_PUNCH_PAGE = '/app/funcionario/bater-ponto';
const OFFLINE_PAGE = '/static/funcionario_offline.html';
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
  // Pagina offline do Portal: precisa estar no precache para o fallback de
  // navegacao funcionar sem internet (ex.: abrir /login offline).
  OFFLINE_PAGE,
  '/static/css/pages/funcionario_offline.css',
  '/static/js/pages/funcionario_offline.js',
];
const KIOSK_ASSETS = [
  TABLET_SHELL,
  PORTAL_SHELL,
  '/static/js/pages/tablet_ponto__context1_v26.js',
  '/static/js/kiosk_offline_face.js',
  '/static/vendor/onnxruntime-web/ort.wasm.min.js',
  '/static/vendor/onnxruntime-web/ort-wasm-simd-threaded.mjs',
  '/static/vendor/onnxruntime-web/ort-wasm-simd-threaded.wasm'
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

function isTabletShell(request) {
  const url = parsedUrl(request.url);
  return Boolean(url && url.origin === self.location.origin &&
    url.pathname === TABLET_SHELL);
}

function staticAssetsFromHtml(html) {
  const assets = new Set();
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
      if (response.ok) {
        if (asset === TABLET_SHELL) {
          const linkedAssets = staticAssetsFromHtml(await response.clone().text());
          await cacheAssetsIndividually(linkedAssets);
        }
        await cache.put(asset, response);
      }
    } catch (_error) {
      // Falha silenciosa em assets opcionais
    }
  }));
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
  // Precache: core assets + kiosk shell (tablet/ponto modo portal).
  // allSettled + confirmacao: um asset que falha nao pode deixar o cache sem
  // o shell offline (causa ERR_FAILED). Falhas sao reententadas no activate.
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    const add = async (url) => {
      try {
        await cache.add(url);
        return true;
      } catch (_err) {
        return false;
      }
    };
    await Promise.allSettled([...CORE_ASSETS, ...KIOSK_ASSETS].map((url) => add(url)));
    const shell = await cache.match(PORTAL_SHELL);
    if (!shell) await add(PORTAL_SHELL);
    const offline = await cache.match(OFFLINE_PAGE);
    if (!offline) await add(OFFLINE_PAGE);
  })());
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    for (const url of [...CORE_ASSETS, ...KIOSK_ASSETS]) {
      const hit = await cache.match(url);
      if (!hit) {
        try { await cache.add(url); } catch (_err) { /* tenta de novo no proximo ciclo */ }
      }
    }
    const keys = await caches.keys();
    await Promise.all(
      keys.filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
        .map((key) => caches.delete(key))
    );
    self.clients.claim();
  })());
});

// Atualizacao de versao sob demanda: a pagina pede SKIP_WAITING quando existe
// um SW esperando, para o novo shell offline valer sem fechar todas as abas.
self.addEventListener('message', (event) => {
  if (!event.data || event.data.type !== 'SKIP_WAITING') return;
  self.skipWaiting();
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  const url = new URL(request.url);

  // Login offline: sem rede nao da para autenticar. O POST vira redirect
  // (o navegador segue 302 de POST como GET) para a tela de bater ponto,
  // que usa a prova do dispositivo salva neste aparelho.
  if (request.method === 'POST'
      && (url.pathname === '/login' || url.pathname === '/app/funcionario/login')) {
    event.respondWith(
      fetch(request).catch(() => Response.redirect(PORTAL_PUNCH_PAGE, 302))
    );
    return;
  }

  if (request.method !== 'GET') return;

  // O escopo raiz serve ao push do Portal, mas nao deve substituir o SW do
  // terminal em /tablet/ (sw.js do quiosque e assets proprios): so navegações
  // HTML de /tablet/ entram no fluxo offline abaixo; o resto vai reto a rede.
  if (url.pathname.startsWith('/tablet/') && !isHtmlNavigation(request)) {
    event.respondWith(fetch(request));
    return;
  }

  // Nunca cachear API / dados de ponto.
  if (isApiRequest(request.url)) {
    event.respondWith(fetch(request));
    return;
  }

  // HTML (navegacao): network-first; a resposta boa e cacheada para uso
  // offline futuro. Sem rede:
  // - /, /login e /app/funcionario/login vao direto para a tela de bater
  //   ponto do Portal (shell em modo portal cacheado): sem internet nao ha
  //   login, e a prova do dispositivo banca a sessao offline;
  // - demais paginas do app caem no cache da URL, depois no shell do
  //   portal, depois na pagina offline.
  if (isHtmlNavigation(request)) {
    const isPortalApp = url.pathname === '/app/funcionario' || url.pathname.startsWith('/app/funcionario/');
    const isLoginEntry = url.pathname === '/' || url.pathname === '/login'
      || url.pathname === '/app/funcionario/login';
    const isPunch = url.pathname === PORTAL_PUNCH_PAGE || url.pathname === TABLET_SHELL
      || url.pathname.startsWith('/tablet/');
    const isShellRequest = isPunch || isPortalApp;
    event.respondWith((async () => {
      try {
        const response = await fetch(request);
        if (response && response.ok && response.type === 'basic') {
          const cache = await caches.open(CACHE_NAME);
          cache.put(request, response.clone()).catch(() => null);
        }
        return response;
      } catch (_err) {
        const cache = await caches.open(CACHE_NAME);
        if (isLoginEntry || (!isShellRequest && !isPunch)) {
          // Entrada generica ou de login offline: vai direto para bater ponto.
          return Response.redirect(PORTAL_PUNCH_PAGE, 302);
        }
        const cached = await cache.match(request, {ignoreVary: true});
        if (cached) return cached;
        const fallbacks = (isShellRequest || isPunch)
          ? [PORTAL_SHELL, TABLET_SHELL, OFFLINE_PAGE]
          : [OFFLINE_PAGE];
        for (const candidate of fallbacks) {
          const found = await cache.match(candidate);
          if (found) return found;
        }
        // Nunca deixar a navegacao sem resposta (ERR_FAILED): entrega uma
        // pagina minima offline com recarregar, mesmo sem nenhum cache.
        return new Response(
          '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
          + '<meta name="viewport" content="width=device-width,initial-scale=1">'
          + '<title>Sem conexão</title></head>'
          + '<body style="font-family:sans-serif;padding:24px;background:#0b0b0e;color:#e8e8ea">'
          + '<h1>Sem conexão com o servidor</h1>'
          + '<p>Abra o Portal uma vez com internet para preparar este aparelho. '
          + 'Depois disso, as batidas offline ficam salvas neste aparelho e são '
          + 'enviadas quando a conexão voltar.</p>'
          + '<p><a href="/app/funcionario/bater-ponto" style="color:#7aa2ff">Ir para Bater ponto</a></p>'
          + '</body></html>',
          {status: 200, headers: {'Content-Type': 'text/html; charset=utf-8'}}
        );
      }
    })());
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
