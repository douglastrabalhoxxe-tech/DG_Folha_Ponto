// Executa o service worker real com cache e rede simulados (usado pelo pytest).
const fs = require('fs');
const vm = require('vm');

const ouvintes = {};
const guardados = new Map();
const rede = [];
const semBusca = (url) => url.split('?')[0];
const cache = {
    match: async (pedido, opcoes = {}) => {
        const url = new URL(pedido.url || pedido, 'https://portal.invalid').href;
        if (guardados.has(url)) return guardados.get(url).clone();
        return opcoes.ignoreSearch
            ? [...guardados].find(([chave]) => semBusca(chave) === semBusca(url))?.[1] : undefined;
    },
    keys: async (pedido) => [...guardados.keys()]
        .filter((chave) => semBusca(chave) === semBusca(pedido.url)).map((url) => ({url})),
    put: async (pedido, resposta) => {
        guardados.set(pedido.url || new URL(pedido, 'https://portal.invalid').href, resposta);
    },
    delete: async (pedido) => guardados.delete(pedido.url),
    add: async (url) => { rede.push(url); guardados.set(new URL(url, 'https://portal.invalid').href, new Response('x')); }
};
let online = true;
let inscricao = null;
const avisos = [];
const contexto = {
    URL, Response, caches: {open: async () => cache, keys: async () => []},
    fetch: async (pedido) => {
        if (!online) throw new TypeError('offline');
        if (String(pedido).includes('nao_lidas=1')) return Response.json({data: {notificacoes: [aviso(9)]}});
        rede.push(pedido.url.replace('https://portal.invalid', ''));
        return new Response('rede');
    },
    self: {
        location: {origin: 'https://portal.invalid'}, registration: {
            pushManager: {getSubscription: async () => inscricao},
            showNotification: async (titulo, opcoes) => { avisos.push([titulo, opcoes.data.url]); }
        }, clients: {claim: async () => {}},
        skipWaiting: async () => {}, addEventListener: (nome, fn) => { ouvintes[nome] = fn; }
    }
};
vm.createContext(contexto);
vm.runInContext(fs.readFileSync('static/funcionario_app_sw.js', 'utf8'), contexto);

const aviso = (id) => ({id, funcionario_id: 1, titulo: `Aviso ${id}`, corpo: 'x', tipo: 'aviso_rh', meta_json: '{}'});

async function pedir(caminho) {
    const esperas = [];
    let resposta;
    ouvintes.fetch({
        request: {url: `https://portal.invalid${caminho}`, method: 'GET', mode: 'no-cors', headers: new Headers()},
        waitUntil: (p) => esperas.push(p), respondWith: (p) => { resposta = p; }
    });
    const final = await resposta;
    await Promise.all(esperas);
    return final ? final.type : 'direto';
}
async function disparar(nome, dados = {}) {
    let espera;
    ouvintes[nome]({...dados, waitUntil: (p) => { espera = p; }});
    await espera;
}
(async () => {
    const saida = {};
    await disparar('install');
    saida.instalacao_baixou_wasm = rede.some((url) => url.endsWith('.wasm'));
    await disparar('message', {data: {type: 'PREPARAR_OFFLINE'}});
    await disparar('message', {data: {type: 'PREPARAR_OFFLINE'}});
    saida.downloads_wasm = rede.filter((url) => url.endsWith('.wasm')).length;
    rede.length = 0;
    await pedir('/static/js/a.js?v=1');
    await pedir('/static/js/a.js?v=1');
    saida.rede_mesma_versao = [...rede];
    await pedir('/static/js/a.js?v=2');
    saida.versoes_guardadas = [...guardados.keys()].filter((url) => url.includes('/a.js')).map((url) => url.split('?')[1]);
    saida.api = await pedir('/api/v1/portal/notificacoes');
    const abrirPortal = (ids) => disparar('message', {data: {type: 'AVISOS_PORTAL', itens: ids.map(aviso)}});
    await abrirPortal([5, 4, 3, 2]);
    await abrirPortal([6, 5, 4, 3, 2]);
    await disparar('periodicsync', {tag: 'avisos-portal'});
    inscricao = {};
    await abrirPortal([10]);
    saida.avisos = avisos;
    online = false;
    saida.offline_outra_versao = await pedir('/static/js/a.js?v=3');
    console.log(JSON.stringify(saida));
})();
