function updateFuncionarioAppClock() {
    const target = document.getElementById('fa-header-time');
    if (!target) return;
    target.textContent = new Date().toLocaleTimeString('pt-BR', {
        hour: '2-digit',
        minute: '2-digit'
    });
}
updateFuncionarioAppClock();
setInterval(updateFuncionarioAppClock, 1000);

const FUNCIONARIO_APP_CONTEXT = document.getElementById('funcionario-app-context').dataset;
const FUNCIONARIO_PONTO_ALERTA = JSON.parse(FUNCIONARIO_APP_CONTEXT.alerta || '{"ativo":false}');
const FUNCIONARIO_APP_NOTIFICATION_CONFIG = {
    // Rota com Service-Worker-Allowed: / (escopo raiz). /static/ so cobre /static/.
    swUrl: FUNCIONARIO_APP_CONTEXT.swUrl,
    swScope: '/',
    homeUrl: FUNCIONARIO_APP_CONTEXT.homeUrl,
    iconUrl: FUNCIONARIO_APP_CONTEXT.iconUrl,
    badgeUrl: FUNCIONARIO_APP_CONTEXT.iconUrl
};

function isIosDevice() {
    const ua = navigator.userAgent || '';
    // iPadOS 13+ se identifica como MacIntel com touch
    return /iPad|iPhone|iPod/.test(ua)
        || (navigator.platform === 'MacIntel' && Number(navigator.maxTouchPoints || 0) > 1);
}

function isStandalonePwa() {
    try {
        if (window.matchMedia && (
            window.matchMedia('(display-mode: standalone)').matches
            || window.matchMedia('(display-mode: fullscreen)').matches
        )) {
            return true;
        }
    } catch (_e) { /* ignore */ }
    // Safari iOS legado
    return Boolean(window.navigator.standalone);
}

function portalWebPushSupported() {
    return Boolean(
        'serviceWorker' in navigator
        && 'PushManager' in window
        && 'Notification' in window
    );
}

function showPortalPushBanner(mode) {
    const banner = document.getElementById('portal-push-banner');
    if (!banner) return;
    const text = document.getElementById('portal-push-banner-text');
    const btn = document.getElementById('portal-push-banner-btn');
    banner.hidden = false;

    if (mode === 'ios-install') {
        if (text) {
            text.innerHTML = '<strong>iPhone/iPad:</strong> o Safari na aba não recebe push. '
                + 'Toque em <strong>Compartilhar</strong> → <strong>Adicionar à Tela de Início</strong>, '
                + 'abra o Portal por esse ícone e ative as notificações.';
        }
        if (btn) {
            btn.innerHTML = '<i class="bi bi-phone me-1"></i>Como ativar no iOS';
        }
        return;
    }
    if (mode === 'unsupported') {
        if (text) {
            text.innerHTML = '<strong>Este navegador não suporta Web Push.</strong> '
                + 'No iPhone use Safari e adicione à Tela de Início (iOS 16.4+). '
                + 'No Android, use o app Portal ou o Chrome.';
        }
        if (btn) {
            btn.innerHTML = '<i class="bi bi-info-circle me-1"></i>Entendi';
            btn.dataset.appAction = 'fecharAvisoNotificacoesPortal';
        }
        return;
    }
    // permission / default
    if (text) {
        text.innerHTML = '<strong>Ative as notificações</strong> para receber avisos do RH mesmo com o app fechado.';
    }
    if (btn) {
        btn.innerHTML = '<i class="bi bi-bell-fill me-1"></i>Ativar notificações';
        // O clique ja e tratado por data-app-action: um onclick aqui faria a
        // ativacao rodar duas vezes ao mesmo tempo.
        btn.dataset.appAction = 'ativarNotificacoesPortal';
    }
}

function hidePortalPushBanner() {
    const banner = document.getElementById('portal-push-banner');
    if (banner) banner.hidden = true;
}
window.fecharAvisoNotificacoesPortal = hidePortalPushBanner;

function buildFuncionarioPontoNotificationKey(alerta) {
    const today = new Date().toISOString().slice(0, 10);
    const firstItem = Array.isArray(alerta.itens) && alerta.itens.length ? alerta.itens[0] : {};
    return [
        today,
        alerta.total || 0,
        firstItem.data || 'sem-data',
        firstItem.tipo || 'pendencia'
    ].join(':');
}

function buildFuncionarioPontoNotificationBody(alerta) {
    const firstItem = Array.isArray(alerta.itens) && alerta.itens.length ? alerta.itens[0] : null;
    if (!firstItem) return alerta.mensagem || 'Procure o RH para ajustar seu ponto.';
    return `${alerta.mensagem} Primeiro caso: ${firstItem.data} - ${firstItem.tipo}.`;
}

async function unregisterLegacyPortalServiceWorkers() {
    if (!('serviceWorker' in navigator) || !navigator.serviceWorker.getRegistrations) return;
    const currentPath = new URL(
        FUNCIONARIO_APP_NOTIFICATION_CONFIG.swUrl,
        window.location.origin
    ).pathname;
    try {
        const regs = await navigator.serviceWorker.getRegistrations();
        await Promise.all(regs.map(async (reg) => {
            const scriptPath = (() => {
                const url = (reg.active && reg.active.scriptURL)
                    || (reg.waiting && reg.waiting.scriptURL)
                    || (reg.installing && reg.installing.scriptURL)
                    || '';
                if (!url) return '';
                try { return new URL(url, window.location.origin).pathname; }
                catch (_e) { return url; }
            })();
            // SW antigo em /static/ tinha escopo /static/ e quebrava push no iOS/PWA.
            // Somente UM caminho diferente do vigente pode ser removido — o registro
            // atual (mesmo pathname) NUNCA e desregistrado aqui.
            if (scriptPath && scriptPath !== currentPath
                && scriptPath.includes('funcionario_app_sw')) {
                try { await reg.unregister(); } catch (_e) { /* ignore */ }
            }
        }));
    } catch (_e) { /* ignore */ }
}

async function ensurePortalShellServiceWorker() {
    // Registra o SW do Portal em todo carregamento (nao apenas no fluxo de
    // push): e ele que abre o Portal sem internet. O navegador ja procura
    // versao nova a cada troca de tela; recarregar a pagina quando ela chega
    // so interrompia o que o funcionario estava fazendo.
    const registration = await registerFuncionarioNotificationWorker();
    registration?.active?.postMessage({type: 'PREPARAR_OFFLINE'});
}

let portalSwRegistro = null;

function registerFuncionarioNotificationWorker() {
    // Um registro por carregamento; se falhar, a proxima chamada tenta de novo.
    if (!portalSwRegistro) {
        portalSwRegistro = registrarSwPortal().then((registration) => {
            if (!registration) portalSwRegistro = null;
            return registration;
        });
    }
    return portalSwRegistro;
}

async function registrarSwPortal() {
    if (!('serviceWorker' in navigator)) return null;
    try {
        await unregisterLegacyPortalServiceWorkers();
        const registration = await navigator.serviceWorker.register(
            FUNCIONARIO_APP_NOTIFICATION_CONFIG.swUrl,
            { scope: FUNCIONARIO_APP_NOTIFICATION_CONFIG.swScope }
        );
        // Espera o SW ficar pronto (importante no iOS para PushManager.subscribe)
        if (navigator.serviceWorker.ready) {
            try { await navigator.serviceWorker.ready; } catch (_e) { /* ignore */ }
        }
        return registration;
    } catch (error) {
        try {
            return await navigator.serviceWorker.getRegistration(FUNCIONARIO_APP_NOTIFICATION_CONFIG.swScope);
        } catch (fallbackError) {
            return null;
        }
    }
}

async function notifyFuncionarioPontoPendente() {
    const alerta = FUNCIONARIO_PONTO_ALERTA || {};
    if (!alerta.ativo || !('Notification' in window)) return;

    const storageKey = 'folhaPonto:lastPontoPendenteNotification';
    const notificationKey = buildFuncionarioPontoNotificationKey(alerta);
    if (localStorage.getItem(storageKey) === notificationKey) return;

    // Permission prompt sempre exige gesto explicito. O carregamento automatico
    // nunca abre uma permissao atras do onboarding ou de outra tela.
    const permission = Notification.permission;
    if (permission !== 'granted') return;

    const title = 'Ajuste de ponto pendente';
    const options = {
        body: buildFuncionarioPontoNotificationBody(alerta),
        tag: 'folha-ponto-pendente',
        renotify: true,
        requireInteraction: true,
        icon: FUNCIONARIO_APP_NOTIFICATION_CONFIG.iconUrl,
        badge: FUNCIONARIO_APP_NOTIFICATION_CONFIG.badgeUrl,
        data: {
            url: FUNCIONARIO_APP_NOTIFICATION_CONFIG.homeUrl
        }
    };

    const registration = await registerFuncionarioNotificationWorker();
    if (registration && registration.showNotification) {
        await registration.showNotification(title, options);
    } else if (typeof Notification === 'function') {
        new Notification(title, options);
    }
    localStorage.setItem(storageKey, notificationKey);
}

function urlBase64ToUint8Array(base64String) {
    const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
    const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
    const raw = atob(base64);
    const output = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i += 1) output[i] = raw.charCodeAt(i);
    return output;
}

function comPrazo(promessa, ms, nome) {
    let relogio;
    const limite = new Promise((_resolve, reject) => {
        relogio = setTimeout(() => {
            const erro = new Error(`sem resposta em ${ms / 1000}s`);
            erro.name = nome;
            reject(erro);
        }, ms);
    });
    return Promise.race([promessa, limite]).finally(() => clearTimeout(relogio));
}

function inscricaoUsaChave(sub, chave) {
    const atual = sub.options?.applicationServerKey;
    if (!atual) return true;
    const bytes = new Uint8Array(atual);
    return bytes.length === chave.length && bytes.every((valor, i) => valor === chave[i]);
}

async function inscreverPushNoNavegador(registration, publicKey, esperas = [0, 1500, 4000]) {
    // O servico de push do Android falha de forma passageira logo depois de
    // instalar o app ou limpar os dados: tenta de novo antes de desistir. Uma
    // inscricao presa a outra chave do servidor e trocada, pois nunca receberia.
    const chave = urlBase64ToUint8Array(publicKey);
    let erro = null;
    for (const espera of esperas) {
        if (espera) await new Promise((resolve) => setTimeout(resolve, espera));
        try {
            const atual = await comPrazo(
                registration.pushManager.getSubscription(), 10000, 'TimeoutError'
            );
            if (atual && inscricaoUsaChave(atual, chave)) return atual;
            if (atual) await atual.unsubscribe();
            return await comPrazo(registration.pushManager.subscribe({
                userVisibleOnly: true,
                applicationServerKey: chave
            }), 45000, 'TimeoutError');
        } catch (err) {
            erro = err;
            console.warn('[push] Falha ao inscrever Web Push no navegador', err);
            // Sem permissao no aparelho, repetir nao muda o resultado; sem
            // resposta, a tentativa anterior ainda esta em curso.
            if (err?.name === 'NotAllowedError' || err?.name === 'TimeoutError') break;
        }
    }
    throw erro;
}

const PORTAL_PUSH_CONFIRMADO_KEY = 'folhaPonto:pushConfirmado';
const PORTAL_PUSH_CONFIRMADO_MS = 12 * 60 * 60 * 1000;

function pushConfirmadoHaPouco(sub) {
    // Evita reenviar a mesma inscricao ao servidor a cada troca de tela. O
    // endereco inicial traz o funcionario: trocar de conta reenvia.
    try {
        const salvo = JSON.parse(localStorage.getItem(PORTAL_PUSH_CONFIRMADO_KEY) || '{}');
        return salvo.endpoint === sub.endpoint
            && salvo.conta === FUNCIONARIO_APP_NOTIFICATION_CONFIG.homeUrl
            && Date.now() - Number(salvo.em || 0) < PORTAL_PUSH_CONFIRMADO_MS;
    } catch (_e) {
        return false;
    }
}

function lembrarPushConfirmado(sub) {
    try {
        localStorage.setItem(PORTAL_PUSH_CONFIRMADO_KEY, JSON.stringify({
            endpoint: sub.endpoint,
            conta: FUNCIONARIO_APP_NOTIFICATION_CONFIG.homeUrl,
            em: Date.now()
        }));
    } catch (_e) { /* sem armazenamento local, apenas reenvia */ }
}

let portalPushEmCurso = null;
let portalPushEtapa = '';

// Sair da tela cancela a inscricao no navegador. Registra em que etapa parou;
// a proxima tela retoma sozinha.
window.addEventListener('pagehide', () => {
    if (portalPushEmCurso && portalPushEtapa) {
        enviarDiagnosticoPush('resultado', `interrompido:${portalPushEtapa}`, {});
    }
});

// O app tenta de novo sozinho quando o servico de push falha, mas nao a cada
// troca de tela: isso atrasaria o portal e insistiria demais no servico. A
// espera cresce a cada falha seguida: 15 min, 1 h, 4 h, 16 h e depois 24 h.
const PORTAL_PUSH_FALHA_KEY = 'folhaPonto:pushFalhouEm';

function falhasDoPush() {
    // Guardado como "<quando>:<falhas seguidas>".
    let guardado = null;
    try { guardado = localStorage.getItem(PORTAL_PUSH_FALHA_KEY); } catch (_e) { /* ignore */ }
    const [quando, seguidas] = String(guardado || '0:0').split(':').map(Number);
    return {quando, seguidas: seguidas || 0};
}

function pushFalhouHaPouco() {
    const {quando, seguidas} = falhasDoPush();
    const espera = Math.min(15 * 4 ** Math.max(seguidas - 1, 0), 24 * 60) * 60 * 1000;
    return Date.now() - quando < espera;
}

function lembrarFalhaDoPush(falhou) {
    const valor = falhou ? `${Date.now()}:${falhasDoPush().seguidas + 1}` : '0:0';
    try { localStorage.setItem(PORTAL_PUSH_FALHA_KEY, valor); } catch (_e) { /* ignore */ }
}

async function mostrarAvisosSemPush(itens) {
    // Sem inscricao de push, o proprio celular mostra os avisos novos quando o
    // portal esta aberto. O service worker decide o que ainda nao foi mostrado.
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    const registration = await registerFuncionarioNotificationWorker();
    registration?.active?.postMessage({type: 'AVISOS_PORTAL', itens});
    // Onde o navegador permitir (Chrome com o app instalado), verifica tambem
    // com o app fechado, sem depender do servico de push.
    await registration?.periodicSync?.register('avisos-portal', {minInterval: 60 * 60 * 1000})
        .catch(() => null);
}

const PORTAL_PUSH_PEDIDO_KEY = 'folhaPonto:pushPedidoEm';

function pedidoDeAtivacaoPendente() {
    try {
        return Date.now() - Number(localStorage.getItem(PORTAL_PUSH_PEDIDO_KEY) || 0) < 10 * 60 * 1000;
    } catch (_e) {
        return false;
    }
}

function lembrarPedidoDeAtivacao(quando) {
    try { localStorage.setItem(PORTAL_PUSH_PEDIDO_KEY, String(quando)); } catch (_e) { /* ignore */ }
}

async function retomarNotificacoesPortal() {
    const {sub, motivo, detalhe} = await ensurePortalWebPushSubscription(false);
    if (!pedidoDeAtivacaoPendente() || portalAtivacaoEmCurso || motivo === 'aguardando-nova-tentativa') return;
    if (sub) {
        lembrarPedidoDeAtivacao(0);
        showToast('Notificações ativadas. Você receberá avisos do RH mesmo com o app fechado (se o sistema permitir).', 'success');
    }
    enviarDiagnosticoPush('resultado', motivo, {retomada: true, erro: detalhe || ''});
}

async function ensurePortalWebPushSubscription(forcePrompt = false) {
    // Uma ativacao por vez: duas inscricoes simultaneas disputam o mesmo
    // registro no navegador. O toque do usuario espera a checagem automatica.
    if (portalPushEmCurso) {
        const emCurso = await portalPushEmCurso.promessa;
        // So repete quando faltava o toque do usuario para pedir a permissao.
        if (!forcePrompt || !String(emCurso.motivo).startsWith('permissao')) return emCurso;
    }
    const atual = {forcePrompt, promessa: ativarWebPushPortal(forcePrompt)};
    portalPushEmCurso = atual;
    try {
        return await atual.promessa;
    } finally {
        if (portalPushEmCurso === atual) portalPushEmCurso = null;
        portalPushEtapa = '';
    }
}

async function ativarWebPushPortal(forcePrompt) {
    // Retorna {sub, motivo}: o motivo real vai para o console (diagnostico) e
    // para o toast, em vez de mensagem generica que esconde a causa real.
    // iOS: Web Push so existe na PWA instalada (Tela de Inicio), nao na aba do Safari
    if (isIosDevice() && !isStandalonePwa()) {
        showPortalPushBanner('ios-install');
        return {sub: null, motivo: 'ios-aba'};
    }

    if (!portalWebPushSupported()) {
        console.warn('[push] Web Push nao suportado', {
            serviceWorker: 'serviceWorker' in navigator,
            PushManager: 'PushManager' in window,
            Notification: 'Notification' in window
        });
        if (isIosDevice()) {
            showPortalPushBanner('ios-install');
        } else {
            showPortalPushBanner('unsupported');
        }
        return {sub: null, motivo: 'nao-suportado'};
    }

    let permission = Notification.permission;
    if (permission === 'default') {
        // iOS (e varios browsers) exigem gesto do usuario para o prompt
        if (!forcePrompt) {
            showPortalPushBanner('permission');
            return {sub: null, motivo: 'permissao-pendente'};
        }
        try {
            permission = await Notification.requestPermission();
        } catch (err) {
            console.warn('[push] requestPermission lancou excecao', err);
            return {sub: null, motivo: 'permissao-erro'};
        }
    }
    if (permission === 'denied') {
        console.warn('[push] Notificacoes bloqueadas (denied) nas configuracoes do navegador/app.');
        showPortalPushBanner('permission');
        return {sub: null, motivo: 'permissao-bloqueada'};
    }
    if (permission !== 'granted') {
        showPortalPushBanner('permission');
        return {sub: null, motivo: 'permissao-negada'};
    }

    portalPushEtapa = 'preparo';
    const registration = await comPrazo(
        registerFuncionarioNotificationWorker(), 30000, 'TimeoutError'
    ).catch(() => null);
    if (!registration || !registration.pushManager) {
        console.warn('[push] Registro do service worker indisponivel para push.');
        showPortalPushBanner(isIosDevice() ? 'ios-install' : 'permission');
        return {sub: null, motivo: 'sw-indisponivel'};
    }

    if (!forcePrompt) {
        const existente = await comPrazo(
            registration.pushManager.getSubscription(), 10000, 'TimeoutError'
        ).catch(() => null);
        if (existente && pushConfirmadoHaPouco(existente)) {
            hidePortalPushBanner();
            return {sub: existente, motivo: 'ok'};
        }
        if (pushFalhouHaPouco()) return {sub: null, motivo: 'aguardando-nova-tentativa'};
    }

    portalPushEtapa = 'chave';
    const vapidResp = await comPrazo(
        fetch('/api/v1/portal/push/chave-publica'), 15000, 'TimeoutError'
    ).catch(() => null);
    const vapidEnvelope = vapidResp ? await appReadJson(vapidResp).catch(() => ({})) : {};
    const vapidData = vapidEnvelope.data || {};
    const publicKey = vapidData.publicKey || '';
    if (!publicKey) {
        console.warn('[push] Chave VAPID ausente na resposta do servidor.', {status: vapidResp?.status});
        return {sub: null, motivo: 'chave-ausente'};
    }

    portalPushEtapa = 'navegador';
    let sub = null;
    try {
        // Sozinho, o app tenta uma vez so; as repeticoes ficam para o toque.
        sub = await inscreverPushNoNavegador(registration, publicKey, forcePrompt ? undefined : [0]);
    } catch (err) {
        lembrarFalhaDoPush(true);
        showPortalPushBanner(isIosDevice() ? 'ios-install' : 'permission');
        return {
            sub: null,
            motivo: `subscribe-falhou:${err?.name || 'Error'}`,
            detalhe: String(err?.message || err || '').slice(0, 150)
        };
    }

    portalPushEtapa = 'servidor';
    const json = sub.toJSON();
    const saved = await comPrazo(fetch('/api/v1/portal/push/inscricoes', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': window.csrfToken || ''
        },
        body: JSON.stringify({
            endpoint: json.endpoint,
            keys: json.keys || {}
        })
    }), 15000, 'TimeoutError').catch((err) => {
        console.warn('[push] Falha de rede ao salvar inscricao no servidor', err);
        return null;
    });

    const savedData = saved ? await appReadJson(saved).catch(() => null) : null;
    if (!saved || !saved.ok || !savedData || savedData.ok !== true) {
        console.warn('[push] Inscricao nao confirmada pelo servidor.', {
            status: saved?.status,
            resposta: savedData
        });
        lembrarFalhaDoPush(true);
        showPortalPushBanner('permission');
        return {sub: null, motivo: `servidor-recuso-${saved?.status || 'rede'}`};
    }
    hidePortalPushBanner();
    lembrarFalhaDoPush(false);
    lembrarPushConfirmado(sub);
    return {sub, motivo: 'ok'};
}

function enviarDiagnosticoPush(fase, motivo, contexto) {
    // Fire-and-forget: grava no servidor o motivo real da ativacao/falha de
    // push, para diagnostico sem depender de print do console do celular.
    try {
        const base = {
            permission: ('Notification' in window) ? Notification.permission : 'sem-Notification',
            swSuportado: 'serviceWorker' in navigator,
            pushManager: 'PushManager' in window,
            swController: navigator.serviceWorker?.controller?.state || 'sem-controller',
            standalone: isStandalonePwa(),
            ios: isIosDevice(),
            ua: String(navigator.userAgent || '').slice(0, 120)
        };
        fetch('/api/v1/portal/push/diagnostico', {
            method: 'POST',
            keepalive: true,
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken || ''
            },
            body: JSON.stringify({
                fase,
                motivo: String(motivo || ''),
                contexto: Object.assign(base, contexto || {})
            })
        }).catch(() => null);
    } catch (_e) { /* diagnostico nunca quebra o fluxo */ }
}

async function enviarDiagnosticoSw() {
    // Reporta no servidor qual SW esta controlando a pagina e quais caches
    // existem (o nome do cache traz a versao, ex.: ...-v16-...). Ajuda a
    // confirmar se o celular ja esta com o SW novo ativo.
    if (!('serviceWorker' in navigator)) return;
    try {
        // Uma vez por dia basta: a cada tela, custava uma gravacao no banco.
        const hoje = new Date().toISOString().slice(0, 10);
        if (localStorage.getItem('folhaPonto:diagnosticoSw') === hoje) return;
        localStorage.setItem('folhaPonto:diagnosticoSw', hoje);
        const regs = await navigator.serviceWorker.getRegistrations();
        const registros = regs.map((reg) => ({
            script: (reg.active?.scriptURL || reg.waiting?.scriptURL || reg.installing?.scriptURL || '').slice(-80),
            active: reg.active?.state || '',
            waiting: reg.waiting?.state || '',
            scope: reg.scope
        }));
        const cachesNomes = 'caches' in window ? await caches.keys() : [];
        enviarDiagnosticoPush('sw', 'estado-sw', {
            controller: navigator.serviceWorker.controller?.scriptURL?.slice(-80) || 'sem-controller',
            controllerState: navigator.serviceWorker.controller?.state || '',
            registros: JSON.stringify(registros).slice(0, 400),
            caches: cachesNomes.join(',').slice(0, 200)
        });
    } catch (_e) { /* ignore */ }
}

let portalAtivacaoEmCurso = null;

window.ativarNotificacoesPortal = function ativarNotificacoesPortal() {
    if (!portalAtivacaoEmCurso) {
        const botoes = ['portal-push-banner-btn', 'pref-push-btn', 'portal-onboarding-push']
            .map((id) => document.getElementById(id)).filter(Boolean);
        const rotulos = botoes.map((botao) => botao.innerHTML);
        botoes.forEach((botao) => {
            botao.disabled = true;
            botao.textContent = 'Ativando… até 1 minuto';
        });
        lembrarPedidoDeAtivacao(Date.now());
        portalAtivacaoEmCurso = executarAtivacaoNotificacoes().finally(() => {
            portalAtivacaoEmCurso = null;
            botoes.forEach((botao, i) => {
                botao.disabled = false;
                botao.innerHTML = rotulos[i];
            });
        });
    }
    return portalAtivacaoEmCurso;
};

async function executarAtivacaoNotificacoes() {
    enviarDiagnosticoPush('inicio', 'clique-ativar', {});
    if (isIosDevice() && !isStandalonePwa()) {
        showToast(
            'No iPhone/iPad o push não funciona pela aba do Safari.\n\n'
            + '1) Abra o Portal no Safari\n'
            + '2) Toque em Compartilhar → Adicionar à Tela de Início\n'
            + '3) Abra o app pelo ícone na tela inicial\n'
            + '4) Toque novamente em Ativar notificações e permita\n\n'
            + 'Requer iOS 16.4 ou superior.',
            'info',
            9000
        );
        showPortalPushBanner('ios-install');
        enviarDiagnosticoPush('resultado', 'ios-aba', {});
        return null;
    }

    const {sub, motivo, detalhe} = await ensurePortalWebPushSubscription(true);
    enviarDiagnosticoPush('resultado', motivo, {tentouPrompt: true, erro: detalhe || ''});
    lembrarPedidoDeAtivacao(0);
    if (sub) {
        showToast('Notificações ativadas. Você receberá avisos do RH mesmo com o app fechado (se o sistema permitir).', 'success');
    } else if (motivo === 'permissao-bloqueada') {
        showToast(
            'As notificações estão bloqueadas nas configurações deste navegador/app. '
            + 'Abra as configurações do app instalado (ou do site no navegador) e permita notificações; '
            + 'depois toque em Ativar novamente.',
            'warning',
            9000
        );
    } else if (motivo === 'permissao-negada' || motivo === 'permissao-erro') {
        showToast('A permissão não foi concedida desta vez. Toque em Ativar notificações e escolha "Permitir".', 'warning', 7000);
    } else if (isIosDevice()) {
        showToast(
            'Não foi possível ativar no iOS. Confirme que abriu o Portal pelo ícone da Tela de Início, '
            + 'que o iOS é 16.4+ e que as notificações estão permitidas em Ajustes → Notificações.',
            'warning',
            7000
        );
    } else if (motivo === 'servidor-recuso-401' || motivo === 'servidor-recuso-403') {
        showToast('Sua sessão expirou. Entre novamente no Portal e ative as notificações.', 'warning', 7000);
    } else if (String(motivo || '').startsWith('servidor-recuso')) {
        showToast(`O servidor não confirmou a inscrição de notificações (${motivo}). Tente novamente com internet ativa.`, 'warning', 7000);
    } else if (motivo === 'chave-ausente') {
        showToast('A chave de notificações não veio do servidor. Verifique a conexão e tente novamente.', 'warning', 7000);
    } else if (motivo === 'subscribe-falhou:NotAllowedError') {
        showToast(
            'O celular está bloqueando as notificações deste app. Abra Configurações → Apps → '
            + 'Portal do Funcionário (e também o Chrome) → Notificações, permita e toque em Ativar novamente.',
            'warning',
            9000
        );
    } else if (String(motivo || '').startsWith('subscribe-falhou') || motivo === 'sw-indisponivel') {
        const codigo = String(motivo).split(':')[1] || 'SW';
        showToast(
            'O serviço de avisos do Google não respondeu neste celular. O app vai tentar de novo sozinho. '
            + `Enquanto isso, os avisos novos aparecem quando você abrir o portal. (${codigo})`,
            'warning',
            9000
        );
    } else {
        showToast('Não foi possível ativar. Permita notificações nas configurações do navegador/app Portal do Funcionário.', 'warning');
    }
    return sub;
}

async function carregarCaixaNotificacoesPortal() {
    const list = document.getElementById('portal-notif-list');
    if (!list) return;
    try {
        const r = await fetch('/api/v1/portal/notificacoes?nao_lidas=0');
        const envelope = await appReadJson(r);
        const data = envelope.data || {};
        const items = data.notificacoes || [];
        const badge = document.getElementById('portal-inbox-badge');
        const unread = items.filter(item => !item.lida).length;
        if (badge) {
            badge.hidden = unread === 0;
            badge.textContent = unread > 99 ? '99+' : String(unread);
        }
        mostrarAvisosSemPush(items.filter(item => !item.lida)).catch(() => null);
        list.replaceChildren();
        if (!items.length) {
            const empty = document.createElement('p');
            empty.className = 'text-muted small px-2 py-2';
            empty.textContent = 'Nenhuma notificação.';
            list.append(empty);
            return;
        }
        items.slice(0, 20).forEach(n => {
            const link = document.createElement('a');
            link.className = 'fa-inbox-item';
            link.dataset.nid = String(Number(n.id) || 0);
            link.dataset.unread = n.lida ? '0' : '1';
            try {
                const target = new URL(String(n.url || FUNCIONARIO_APP_NOTIFICATION_CONFIG.homeUrl), window.location.origin);
                link.href = target.origin === window.location.origin
                    ? `${target.pathname}${target.search}${target.hash}`
                    : FUNCIONARIO_APP_NOTIFICATION_CONFIG.homeUrl;
            } catch (_error) {
                link.href = FUNCIONARIO_APP_NOTIFICATION_CONFIG.homeUrl;
            }
            const title = document.createElement('strong');
            title.textContent = String(n.titulo || 'Notificação');
            const body = document.createElement('span');
            body.textContent = String(n.corpo || '');
            link.append(title, body);
            list.append(link);
        });
        list.querySelectorAll('a[data-nid]').forEach(a => {
            a.addEventListener('click', () => {
                const nid = a.getAttribute('data-nid');
                if (!nid || nid === '0') return;
                fetch(`/api/v1/portal/notificacoes/${nid}`, {
                    method: 'PATCH',
                    headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken || ''},
                    body: '{}'
                }).catch(() => null);
            });
        });
    } catch (_err) {
        list.replaceChildren();
        const error = document.createElement('p');
        error.className = 'text-muted small px-2 py-2';
        error.textContent = 'Não foi possível carregar. Verifique sua conexão e tente novamente.';
        list.append(error);
    }
}

let portalInboxLastFocus = null;

function closePortalInbox() {
    const root = document.getElementById('portal-inbox');
    if (!root) return;
    root.hidden = true;
    const shell = document.querySelector('.func-app');
    if (shell) shell.inert = false;
    portalInboxLastFocus?.focus?.();
}

function openPortalInbox() {
    const root = document.getElementById('portal-inbox');
    if (!root) return;
    portalInboxLastFocus = document.activeElement;
    root.hidden = false;
    const shell = document.querySelector('.func-app');
    if (shell) shell.inert = true;
    root.querySelector('.fa-inbox-panel')?.focus();
    carregarCaixaNotificacoesPortal().catch(() => null);
}

async function contestarEspelhoPortal() {
    const mesEl = document.getElementById('portal-contest-mes');
    const anoEl = document.getElementById('portal-contest-ano');
    const motivoEl = document.getElementById('portal-contest-motivo');
    if (!motivoEl) return;
    const motivo = (motivoEl.value || '').trim();
    if (motivo.length < 8) {
        showToast('Descreva o motivo da contestação (mínimo 8 caracteres).', 'warning');
        return;
    }
    const mes = mesEl ? Number(mesEl.value) : (new Date().getMonth() + 1);
    const ano = anoEl ? Number(anoEl.value) : new Date().getFullYear();
    try {
        const r = await fetch('/api/v1/portal/contestacoes', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken || ''
            },
            body: JSON.stringify({ mes, ano, motivo })
        });
        await appReadJson(r);
        showToast('Contestação enviada ao RH. Você será notificado quando houver resposta.', 'success');
        motivoEl.value = '';
        carregarCaixaNotificacoesPortal();
    } catch (error) {
        showToast(error.message || 'Não foi possível registrar a contestação.', 'error');
    }
}

const portalOnboarding = {
    step: 0,
    review: false,
    busy: false,
    lastFocus: null,
};

function portalOnboardingElements() {
    const root = document.getElementById('portal-onboarding');
    return {
        root,
        dialog: root ? root.querySelector('.fa-onboarding-dialog') : null,
        steps: root ? Array.from(root.querySelectorAll('[data-onboarding-step]')) : [],
        progress: document.getElementById('portal-onboarding-progress'),
        label: document.getElementById('portal-onboarding-step-label'),
        next: document.getElementById('portal-onboarding-next'),
        skip: document.getElementById('portal-onboarding-skip'),
        close: document.getElementById('portal-onboarding-close'),
        message: document.getElementById('portal-onboarding-message'),
        eyebrow: document.getElementById('portal-onboarding-eyebrow'),
        push: document.getElementById('portal-onboarding-push'),
    };
}

function renderPortalOnboarding() {
    const el = portalOnboardingElements();
    if (!el.root) return;
    const lastStep = portalOnboarding.step === el.steps.length - 1;
    el.steps.forEach((item, index) => {
        item.hidden = index !== portalOnboarding.step;
    });
    if (el.progress) {
        el.progress.style.width = `${((portalOnboarding.step + 1) / el.steps.length) * 100}%`;
    }
    if (el.label) {
        el.label.textContent = `Etapa ${portalOnboarding.step + 1} de ${el.steps.length}`;
    }
    if (el.eyebrow) {
        el.eyebrow.textContent = portalOnboarding.review ? 'Guia do portal' : 'Primeiro acesso';
    }
    if (el.skip) {
        el.skip.textContent = portalOnboarding.review ? 'Fechar guia' : 'Pular guia';
    }
    if (el.next) {
        el.next.innerHTML = lastStep
            ? (portalOnboarding.review
                ? '<i class="bi bi-check2-circle me-1" aria-hidden="true"></i>Finalizar revisão'
                : '<i class="bi bi-check2-circle me-1" aria-hidden="true"></i>Começar a usar')
            : 'Próximo <i class="bi bi-arrow-right ms-1" aria-hidden="true"></i>';
    }
    if (el.close) {
        const closeLabel = portalOnboarding.review ? 'Fechar guia' : 'Pular guia';
        el.close.setAttribute('aria-label', closeLabel);
        el.close.setAttribute('title', closeLabel);
    }
}

function openPortalOnboarding(review = false) {
    const el = portalOnboardingElements();
    if (!el.root) return;
    portalOnboarding.step = 0;
    portalOnboarding.review = Boolean(review);
    portalOnboarding.busy = false;
    portalOnboarding.lastFocus = document.activeElement;
    if (el.message) {
        el.message.textContent = '';
        delete el.message.dataset.tone;
    }
    el.root.hidden = false;
    const shell = document.querySelector('.func-app');
    if (shell) {
        shell.inert = true;
        shell.setAttribute('aria-hidden', 'true');
    }
    document.body.classList.add('fa-onboarding-open');
    renderPortalOnboarding();
    window.setTimeout(() => {
        if (el.dialog) el.dialog.focus();
    }, 0);
}

function closePortalOnboarding() {
    const el = portalOnboardingElements();
    if (!el.root) return;
    el.root.hidden = true;
    const shell = document.querySelector('.func-app');
    if (shell) {
        shell.inert = false;
        shell.removeAttribute('aria-hidden');
    }
    document.body.classList.remove('fa-onboarding-open');
    if (portalOnboarding.review) {
        const url = new URL(window.location.href);
        url.searchParams.delete('onboarding');
        window.history.replaceState({}, '', url.pathname + url.search + url.hash);
    }
    if (portalOnboarding.lastFocus && typeof portalOnboarding.lastFocus.focus === 'function') {
        portalOnboarding.lastFocus.focus();
    }
}

async function savePortalOnboarding(action) {
    if (portalOnboarding.busy) return;
    const el = portalOnboardingElements();
    portalOnboarding.busy = true;
    if (el.message) {
        el.message.textContent = '';
        delete el.message.dataset.tone;
    }
    [el.next, el.skip, el.close].forEach((button) => {
        if (button) button.disabled = true;
    });
    try {
        const response = await fetch('/api/v1/portal/onboarding', {
            method: 'PATCH',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken || '',
            },
            body: JSON.stringify({ acao: action }),
        });
        await appReadJson(response);
        closePortalOnboarding();
    } catch (error) {
        if (el.message) {
            el.message.textContent = error.message || 'Não foi possível salvar sua escolha. Tente novamente.';
        }
    } finally {
        portalOnboarding.busy = false;
        [el.next, el.skip, el.close].forEach((button) => {
            if (button) button.disabled = false;
        });
    }
}

function skipPortalOnboarding() {
    if (portalOnboarding.review) {
        closePortalOnboarding();
        return;
    }
    savePortalOnboarding('pular');
}

function advancePortalOnboarding() {
    const el = portalOnboardingElements();
    if (portalOnboarding.step < el.steps.length - 1) {
        portalOnboarding.step += 1;
        renderPortalOnboarding();
        if (el.dialog) el.dialog.scrollTop = 0;
        return;
    }
    if (portalOnboarding.review) {
        closePortalOnboarding();
        return;
    }
    savePortalOnboarding('concluir');
}

async function enablePushFromOnboarding() {
    const el = portalOnboardingElements();
    if (!el.push || typeof window.ativarNotificacoesPortal !== 'function') return;
    el.push.disabled = true;
    if (el.message) {
        el.message.textContent = '';
        delete el.message.dataset.tone;
    }
    try {
        const subscription = await window.ativarNotificacoesPortal();
        if (subscription) {
            el.push.innerHTML = '<i class="bi bi-check2 me-1" aria-hidden="true"></i>Notificações ativadas';
            if (el.message) {
                el.message.dataset.tone = 'success';
                el.message.textContent = 'Notificações ativadas neste aparelho.';
            }
        } else if (el.message) {
            el.message.textContent = 'A ativação não foi concluída. Você pode tentar novamente ou configurar depois em Preferências.';
        }
    } catch (_error) {
        if (el.message) {
            el.message.textContent = 'Não foi possível ativar as notificações agora. Tente novamente mais tarde.';
        }
    } finally {
        el.push.disabled = false;
    }
}

document.addEventListener('DOMContentLoaded', () => {
    const inbox = document.getElementById('portal-inbox');
    document.getElementById('portal-inbox-toggle')?.addEventListener('click', openPortalInbox);
    document.getElementById('portal-inbox-close')?.addEventListener('click', closePortalInbox);
    inbox?.addEventListener('click', event => {
        if (event.target === inbox) closePortalInbox();
    });
    document.addEventListener('keydown', event => {
        if (!inbox || inbox.hidden) return;
        if (event.key === 'Escape') {
            event.preventDefault();
            closePortalInbox();
            return;
        }
        if (event.key !== 'Tab') return;
        const focusable = Array.from(inbox.querySelectorAll('button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'))
            .filter(item => item.offsetParent !== null);
        if (!focusable.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
        }
    });
    const el = portalOnboardingElements();
    if (!el.root) return;
    if (el.next) el.next.addEventListener('click', advancePortalOnboarding);
    if (el.skip) el.skip.addEventListener('click', skipPortalOnboarding);
    if (el.close) el.close.addEventListener('click', skipPortalOnboarding);
    if (el.push) el.push.addEventListener('click', enablePushFromOnboarding);
    if (el.root) {
        el.root.addEventListener('keydown', (event) => {
            if (event.key === 'Escape') {
                event.preventDefault();
                skipPortalOnboarding();
                return;
            }
            if (event.key !== 'Tab') return;
            const focusable = Array.from(el.root.querySelectorAll(
                'button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
            )).filter((item) => !item.hidden && item.offsetParent !== null);
            if (!focusable.length) {
                event.preventDefault();
                if (el.dialog) el.dialog.focus();
                return;
            }
            const first = focusable[0];
            const last = focusable[focusable.length - 1];
            if (event.shiftKey && document.activeElement === first) {
                event.preventDefault();
                last.focus();
            } else if (!event.shiftKey && document.activeElement === last) {
                event.preventDefault();
                first.focus();
            }
        });
    }
    const review = new URLSearchParams(window.location.search).get('onboarding') === '1';
    if (review || el.root.dataset.autoOpen === '1') {
        openPortalOnboarding(review);
    }
});

document.addEventListener('visibilitychange', () => {
    // Voltar ao portal que ficou aberto tambem busca os avisos novos.
    if (document.visibilityState === 'visible') carregarCaixaNotificacoesPortal().catch(() => null);
});

window.addEventListener('load', () => {
    // Garante o SW do Portal ativo em toda visita, com ou sem push: e ele que
    // serve o shell offline (bater ponto) e recebe avisos com o app fechado.
    // So depois da tela pronta, para nao disputar a rede com ela.
    ensurePortalShellServiceWorker().catch(() => null);
    setTimeout(() => {
        enviarDiagnosticoSw();
        notifyFuncionarioPontoPendente().catch(() => null);
        // Reinscreve se ja houver permissao; no iOS fora da PWA so mostra orientacao
        retomarNotificacoesPortal().catch(() => null);
        // Atualiza o contador da caixa unificada sem abrir o painel.
        if (document.getElementById('portal-notif-list')) {
            carregarCaixaNotificacoesPortal().catch(() => null);
        }
    }, 1200);
});
