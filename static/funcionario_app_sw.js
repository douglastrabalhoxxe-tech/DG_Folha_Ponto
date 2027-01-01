/* Portal do Funcionario — SW com experiencia completa offline (P-36 + Kiosk)
 * - Cache do shell do tablet/ponto (modo portal) com reconhecimento facial,
 *   GPS, criptografia IndexedDB, provas ECDSA e sincronizacao em lote
 * - HTML: network-first; offline serve o shell do tablet cacheado
 * - Notificacoes: clique abre a tela correspondente ao tipo do push (P-47)
 * - Retencao: 15 dias; limpeza automatica apos sincronizacao confirmada
 */
const CACHE_NAME = 'funcionario-app-v18-troca-de-tela-rapida';
const CACHE_PREFIX = 'funcionario-app-';
// Fora do prefixo: a troca de versao do app nao repete avisos ja mostrados.
const CACHE_AVISOS = 'portal-avisos';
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
const SHELL_PAGES = [TABLET_SHELL, PORTAL_SHELL];
const OFFLINE_FACE_ASSETS = [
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

function staticAssetsFromHtml(html) {
  const assets = new Set();
  for (const match of html.matchAll(/(?:src|href)=["']([^"']+)["']/g)) {
    const value = match[1];
    if (value.startsWith('/static/')) assets.add(value);
  }
  return [...assets];
}

async function adicionarSeFaltar(cache, url) {
  if (await cache.match(url)) return;
  try { await cache.add(url); } catch (_err) { /* tenta de novo na proxima visita */ }
}

// O reconhecimento facial offline pesa cerca de 13 MB. Baixado na instalacao,
// segurava a ativacao do SW (e, com ela, o push) ate terminar no 4G. Agora a
// pagina pede este preparo depois de carregada; o que ja existe nao e baixado.
async function prepararOffline() {
  const cache = await caches.open(CACHE_NAME);
  for (const url of [...CORE_ASSETS, ...SHELL_PAGES, ...OFFLINE_FACE_ASSETS]) {
    await adicionarSeFaltar(cache, url);
  }
  const shell = await cache.match(PORTAL_SHELL);
  if (!shell) return;
  for (const url of staticAssetsFromHtml(await shell.text())) {
    await adicionarSeFaltar(cache, url);
  }
}

async function guardarAsset(request, response) {
  if (!response || !response.ok) return;
  const cache = await caches.open(CACHE_NAME);
  if (new URL(request.url).searchParams.has('v')) {
    // Uma versao nova substitui a antiga do mesmo arquivo.
    const antigas = await cache.keys(request, {ignoreSearch: true, ignoreVary: true});
    await Promise.all(antigas.filter((item) => item.url !== request.url)
      .map((item) => cache.delete(item, {ignoreVary: true})));
  }
  await cache.put(request, response);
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
    target = new URL(mappedUrl || data.url || '/app/funcionario', self.location.origin);
  } catch (_err) {
    target = new URL('/app/funcionario', self.location.origin);
  }
  if (target.origin !== self.location.origin ||
      !(target.pathname === '/app/funcionario' ||
        target.pathname.startsWith('/app/funcionario/'))) {
    target = new URL('/app/funcionario', self.location.origin);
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
  // So o essencial e leve: um asset que falha nao impede a instalacao e e
  // baixado depois por prepararOffline.
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    await Promise.all([...CORE_ASSETS, ...SHELL_PAGES]
      .map((url) => adicionarSeFaltar(cache, url)));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(
      keys.filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
        .map((key) => caches.delete(key))
    );
    // A tela e pedida ao servidor enquanto o SW ainda acorda.
    await self.registration.navigationPreload?.enable().catch(() => null);
    await self.clients.claim();
  })());
});

// Atualizacao de versao sob demanda: a pagina pede SKIP_WAITING quando existe
// um SW esperando, para o novo shell offline valer sem fechar todas as abas.
self.addEventListener('message', (event) => {
  if (event.data?.type === 'SKIP_WAITING') self.skipWaiting();
  if (event.data?.type === 'PREPARAR_OFFLINE') event.waitUntil(prepararOffline());
  if (event.data?.type === 'AVISOS_PORTAL') event.waitUntil(mostrarAvisosNovos(event.data.itens || []));
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  const url = new URL(request.url);

  // Login offline: sem rede nao da para autenticar. O POST vira redirect
  // (o navegador segue 302 de POST como GET) para a tela de bater ponto,
  // que usa a prova do dispositivo salva neste aparelho.
  if (request.method === 'POST'
      && url.pathname === '/login') {
    event.respondWith(
      fetch(request).catch(() => Response.redirect(PORTAL_PUNCH_PAGE, 302))
    );
    return;
  }

  if (request.method !== 'GET') return;

  // O escopo raiz serve ao push do Portal, mas nao deve substituir o SW do
  // terminal em /tablet/ (sw.js do quiosque e assets proprios): so navegações
  // HTML de /tablet/ entram no fluxo offline abaixo; o resto vai reto a rede
  // (sem respondWith o navegador busca sozinho, sem passar pelo SW).
  if (url.pathname.startsWith('/tablet/') && !isHtmlNavigation(request)) return;

  // Nunca cachear API / dados de ponto.
  if (isApiRequest(request.url)) return;

  // HTML (navegacao): network-first; a resposta boa e cacheada para uso
  // offline futuro. Sem rede:
  // - / e /login vao direto para a tela de bater
  //   ponto do Portal (shell em modo portal cacheado): sem internet nao ha
  //   login, e a prova do dispositivo banca a sessao offline;
  // - demais paginas do app caem no cache da URL, depois no shell do
  //   portal, depois na pagina offline.
  if (isHtmlNavigation(request)) {
    const isPortalApp = url.pathname === '/app/funcionario' || url.pathname.startsWith('/app/funcionario/');
    const isLoginEntry = url.pathname === '/' || url.pathname === '/login';
    const isPunch = url.pathname === PORTAL_PUNCH_PAGE || url.pathname === TABLET_SHELL
      || url.pathname.startsWith('/tablet/');
    const isShellRequest = isPunch || isPortalApp;
    event.respondWith((async () => {
      try {
        const response = (await event.preloadResponse) || await fetch(request);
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
  if (!isStaticAsset(request.url)) return;

  // Assets estaticos:
  // - com ?v= o conteudo nunca muda: o cache responde na hora, sem rede;
  // - bibliotecas (/static/vendor/): o cache responde e atualiza por tras;
  // - demais: rede primeiro, cache quando estiver sem internet.
  event.respondWith((async () => {
    const cache = await caches.open(CACHE_NAME);
    const daRede = async () => {
      const response = await fetch(request);
      event.waitUntil(guardarAsset(request, response.clone()).catch(() => null));
      return response;
    };
    const versionado = url.searchParams.has('v');
    const biblioteca = url.pathname.startsWith('/static/vendor/');
    if (versionado || biblioteca) {
      const pronto = await cache.match(request, {ignoreVary: true});
      if (pronto) {
        if (!versionado) event.waitUntil(daRede().catch(() => null));
        return pronto;
      }
    }
    try {
      return await daRede();
    } catch (_err) {
      return (await cache.match(request, {ignoreVary: true}))
        || (await cache.match(request, {ignoreVary: true, ignoreSearch: true}))
        || Response.error();
    }
  })());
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

  event.waitUntil(mostrarNotificacao(payload));
});

function mostrarNotificacao(payload) {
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

  return self.registration.showNotification(title, options);
}

const AVISOS_MOSTRADOS = '/app/funcionario/avisos-mostrados';

function metaDoAviso(item) {
  try { return JSON.parse(item.meta_json || '{}'); } catch (_err) { return {}; }
}

// Avisos novos sem depender do servico de push. Cada aviso aparece uma vez; com
// inscricao ativa nao faz nada, porque o push ja entrega.
async function mostrarAvisosNovos(itens) {
  if (!itens.length || await self.registration.pushManager?.getSubscription().catch(() => null)) return;
  const cache = await caches.open(CACHE_AVISOS);
  const guardado = await cache.match(AVISOS_MOSTRADOS);
  const mostrados = guardado ? await guardado.json() : {};
  const novos = itens.filter((item) => Number(item.id) > (mostrados[item.funcionario_id] || 0));
  if (!novos.length) return;
  for (const item of novos) {
    mostrados[item.funcionario_id] = Math.max(mostrados[item.funcionario_id] || 0, Number(item.id));
  }
  await cache.put(AVISOS_MOSTRADOS, new Response(JSON.stringify(mostrados)));
  // A lista vem do mais novo para o mais antigo: mostra os tres mais recentes.
  for (const item of novos.slice(0, 3).reverse()) {
    await mostrarNotificacao({
      title: item.titulo, body: item.corpo, url: item.url, tipo: item.tipo,
      meta: metaDoAviso(item), notif_id: item.id, tag: `folha-${item.tipo}-${item.id}`
    });
  }
}

self.addEventListener('periodicsync', (event) => {
  if (event.tag !== 'avisos-portal') return;
  event.waitUntil((async () => {
    const response = await fetch('/api/v1/portal/notificacoes?nao_lidas=1');
    if (!response.ok) return;
    const envelope = await response.json();
    await mostrarAvisosNovos(envelope.data?.notificacoes || []);
  })().catch(() => null));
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
