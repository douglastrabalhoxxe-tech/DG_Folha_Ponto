// Executa o JS real do Portal com um navegador simulado (usado pelo pytest).
const fs = require('fs');
const vm = require('vm');

const cenario = JSON.parse(process.argv[2]);
const chamadas = {subscribe: 0, unsubscribe: 0, toasts: [], diagnosticos: [], inscricoes: 0};
const elementos = {};
const elemento = (id) => (elementos[id] ||= {
    id, dataset: {}, hidden: true, addEventListener() {}, querySelectorAll: () => [], replaceChildren() {}, append() {}
});
elemento('funcionario-app-context').dataset = {
    swUrl: '/app/funcionario/sw.js', homeUrl: '/app/funcionario?fid=1', iconUrl: '/i.png', alerta: '{"ativo":false}'
};
const chaveAtual = Buffer.from('chave-atual');
const inscricao = (chave) => ({
    endpoint: 'https://push.invalid/1',
    options: {applicationServerKey: new Uint8Array(chave).buffer},
    toJSON: () => ({endpoint: 'https://push.invalid/1', keys: {}}),
    unsubscribe: async () => { chamadas.unsubscribe += 1; existente = null; }
});
let existente = cenario.existente ? inscricao(Buffer.from(cenario.existente)) : null;
const registro = {
    active: {postMessage() {}},
    pushManager: {
        getSubscription: async () => existente,
        subscribe: async () => {
            const erro = cenario.erros?.[chamadas.subscribe];
            chamadas.subscribe += 1;
            if (cenario.travado) return new Promise(() => {});
            await new Promise((resolve) => setImmediate(resolve));
            if (erro) throw Object.assign(new Error('falha simulada'), {name: erro});
            existente = inscricao(chaveAtual);
            return existente;
        }
    }
};
const guardado = {};
const ouvintes = {};
const contexto = {
    console: {warn() {}, log() {}}, URL, URLSearchParams, setImmediate, clearTimeout, setInterval() {},
    // As esperas entre tentativas nao atrasam o teste; os prazos nao disparam.
    setTimeout: (fn, ms) => (ms >= 10000 ? 0 : setImmediate(fn)),
    atob: (texto) => Buffer.from(texto, 'base64').toString('latin1'),
    localStorage: {getItem: (k) => guardado[k] ?? null, setItem: (k, v) => { guardado[k] = v; }},
    document: {getElementById: elemento, addEventListener() {}, querySelector: () => null, visibilityState: 'visible'},
    navigator: {
        userAgent: 'Android', platform: 'Linux',
        serviceWorker: {register: async () => registro, ready: Promise.resolve(registro), getRegistrations: async () => []}
    },
    Notification: {permission: 'granted'}, PushManager: {}, location: {origin: 'https://portal.invalid'},
    addEventListener: (nome, fn) => { ouvintes[nome] = fn; },
    showToast: (texto) => chamadas.toasts.push(texto),
    appReadJson: async (r) => r.corpo,
    fetch: async (url, opcoes) => {
        if (url.endsWith('/diagnostico')) chamadas.diagnosticos.push(JSON.parse(opcoes.body));
        if (url.endsWith('/inscricoes')) chamadas.inscricoes += 1;
        const data = url.endsWith('/chave-publica') ? {publicKey: chaveAtual.toString('base64url')} : {};
        if (url.endsWith('/inscricoes') && cenario.servidorRecusa) return {ok: false, status: 500, corpo: {}};
        return {ok: true, status: 200, corpo: {ok: true, data}};
    }
};
contexto.window = contexto;
vm.createContext(contexto);
vm.runInContext(fs.readFileSync('static/js/pages/funcionario_app_base.js', 'utf8'), contexto);
(async () => {
    if (cenario.automatico) {
        for (let i = 0; i < 3; i += 1) await vm.runInContext('ensurePortalWebPushSubscription(false)', contexto);
    } else if (cenario.travado) {
        contexto.ativarNotificacoesPortal();
        for (let i = 0; i < 20; i += 1) await new Promise((resolve) => setImmediate(resolve));
        ouvintes.pagehide();
        chamadas.botao = elementos['portal-push-banner-btn'].textContent;
    } else if (cenario.falhaAutomatica) {
        const abrir = () => vm.runInContext('ensurePortalWebPushSubscription(false)', contexto);
        const passar = (minutos) => {
            const [quando, falhas] = guardado['folhaPonto:pushFalhouEm'].split(':').map(Number);
            guardado['folhaPonto:pushFalhouEm'] = `${quando - minutos * 60000}:${falhas}`;
        };
        chamadas.automaticas = [];
        for (const minutos of [0, 0, 16, 16, 61]) {
            if (minutos) passar(minutos);
            await abrir();
            chamadas.automaticas.push(chamadas.subscribe);
        }
        await contexto.ativarNotificacoesPortal();
    } else if (cenario.retomada) {
        guardado['folhaPonto:pushPedidoEm'] = String(Date.now());
        await vm.runInContext('retomarNotificacoesPortal()', contexto);
        await vm.runInContext('retomarNotificacoesPortal()', contexto);
    } else {
        await Promise.all([contexto.ativarNotificacoesPortal(), contexto.ativarNotificacoesPortal()]);
    }
    console.log(JSON.stringify(chamadas));
})();
