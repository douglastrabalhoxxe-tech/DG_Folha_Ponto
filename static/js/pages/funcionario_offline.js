/* Portal do Funcionario — captura de ponto offline (PWA).
 *
 * Sem internet, o service worker entrega esta pagina estatica (sem dados
 * pessoais em cache). O funcionario registra a batida como rascunho local
 * (localStorage) e a fila continua visivel. Quando a conexao volta, os
 * rascunhos sao enviados a POST /api/v1/portal/ponto/batidas/lote com a sessao
 * do navegador e a prova do Portal. O servidor revalida tudo (sessao, permissao
 * "Bater no portal", contexto do navegador, credencial do dispositivo,
 * idempotencia por uuid_batida) e devolve o status item a item.
 *
 * Garantias:
 * - um rascunho so sai da fila local depois da confirmacao (ok) do servidor;
 * - nada se duplica: o uuid_batida e a chave de idempotencia do servidor;
 * - batida offline entra como pendente de regularizacao (validacao_status
 *   "pendente"): o horario oficial continua sendo o do servidor.
 */

const OFFLINE_DRAFTS_KEY = 'portalPontoOfflineDraftsV1';
const OFFLINE_CONTEXT_KEY = 'portalPontoDeviceV1';
const OFFLINE_SELF_KEY = 'portalPontoSelfV1';
const OFFLINE_LAST_SERVER_TIME_KEY = 'tabletPilotoLastServerTime';
const OFFLINE_LOTE_URL = '/api/v1/portal/ponto/batidas/lote';
const OFFLINE_SYNC_BATCH_SIZE = 10;
const OFFLINE_SYNC_INTERVAL_MS = 30 * 1000;

let offlineSyncInFlight = false;

function readStorageJson(key, fallback) {
    try {
        const raw = localStorage.getItem(key);
        if (!raw) return fallback;
        const value = JSON.parse(raw);
        return value ?? fallback;
    } catch (error) {
        return fallback;
    }
}

function writeStorageJson(key, value) {
    try {
        localStorage.setItem(key, JSON.stringify(value));
        return true;
    } catch (error) {
        return false;
    }
}

function loadDrafts() {
    const drafts = readStorageJson(OFFLINE_DRAFTS_KEY, []);
    return Array.isArray(drafts) ? drafts : [];
}

function saveDrafts(drafts) {
    return writeStorageJson(OFFLINE_DRAFTS_KEY, drafts);
}

function loadOfflineContext() {
    const context = readStorageJson(OFFLINE_CONTEXT_KEY, null);
    if (!context?.identificador_unico || String(context?.chave || '').length < 16) return null;
    return context;
}

function loadOfflineSelf() {
    const self = readStorageJson(OFFLINE_SELF_KEY, null);
    if (!self?.funcionario_id_sistema) return null;
    return self;
}

function offlineFeedback(message, level = 'info') {
    const target = document.getElementById('offline-feedback');
    if (!target) return;
    target.textContent = String(message || '');
    target.dataset.level = String(level || 'info');
}

function formatOfflineMoment(value) {
    const parsed = Date.parse(String(value || ''));
    if (!Number.isFinite(parsed)) return String(value || '');
    return new Date(parsed).toLocaleString('pt-BR');
}

function renderOfflineState() {
    const online = Boolean(navigator.onLine);
    const status = document.getElementById('offline-status');
    if (status) {
        status.textContent = online
            ? 'Há conexão com o servidor.'
            : 'Sem conexão com o servidor. As batidas ficam salvas neste aparelho.';
    }
    const title = document.getElementById('offline-title');
    if (title) {
        title.textContent = online ? 'Ponto offline — sincronização disponível' : 'Você está offline';
    }
    const self = loadOfflineSelf();
    const user = document.getElementById('offline-user');
    if (user) {
        user.textContent = self?.nome
            ? `Batida de ${self.nome}.`
            : 'Abra "Bater ponto" uma vez com internet para identificar o funcionário neste aparelho.';
    }
    const drafts = loadDrafts();
    const count = document.getElementById('offline-pending-count');
    if (count) count.textContent = String(drafts.length);
    const list = document.getElementById('offline-pending');
    if (list) {
        list.replaceChildren();
        drafts.forEach((draft) => {
            const item = document.createElement('li');
            const when = document.createElement('strong');
            when.textContent = formatOfflineMoment(draft?.data_hora_local);
            const detail = document.createElement('span');
            const obra = String(draft?.obra_local || '').trim();
            detail.textContent = obra ? ` — ${obra}` : '';
            item.append(when, detail);
            list.append(item);
        });
    }
    const punchButton = document.getElementById('btn-punch-offline');
    if (punchButton) punchButton.disabled = false;
}

function buildOfflineDraft() {
    const context = loadOfflineContext();
    const self = loadOfflineSelf();
    if (!context) {
        offlineFeedback(
            'Este navegador ainda não foi autorizado. Abra "Bater ponto" com internet uma vez.',
            'warning'
        );
        return null;
    }
    if (!self) {
        offlineFeedback(
            'Não foi possível identificar o funcionário neste aparelho. Abra "Bater ponto" com internet uma vez.',
            'warning'
        );
        return null;
    }
    const obraInput = document.getElementById('offline-obra');
    const obraLocal = String(obraInput?.value || '').trim().slice(0, 120);
    const now = new Date();
    const uuid = typeof crypto?.randomUUID === 'function'
        ? crypto.randomUUID()
        : `offline-${now.getTime()}-${Math.floor(Math.random() * 1000000)}`;
    let ultimaHoraServidor = '';
    try {
        ultimaHoraServidor = String(localStorage.getItem(OFFLINE_LAST_SERVER_TIME_KEY) || '');
    } catch (error) {
        ultimaHoraServidor = '';
    }
    return {
        uuid_batida: uuid,
        funcionario_id_sistema: self.funcionario_id_sistema,
        data_hora_local: now.toISOString(),
        timezone_dispositivo: Intl.DateTimeFormat().resolvedOptions().timeZone || '',
        ultima_hora_servidor_conhecida: ultimaHoraServidor,
        identificador_unico: context.identificador_unico,
        chave: context.chave,
        tipo_sugerido: 'auto',
        validacao_status: 'pendente',
        modo: 'offline',
        origem: 'portal',
        status_revisao: 'pendente',
        localizacao_status: 'indisponivel',
        obra_local: obraLocal,
        observacao: 'Batida registrada offline no Portal do Funcionário; pendente de regularização.'
    };
}

function queueOfflineDraft() {
    const draft = buildOfflineDraft();
    if (!draft) {
        renderOfflineState();
        return false;
    }
    const drafts = loadDrafts();
    drafts.push(draft);
    if (!saveDrafts(drafts)) {
        offlineFeedback('Não foi possível salvar a batida neste aparelho (armazenamento indisponível).', 'error');
        renderOfflineState();
        return false;
    }
    offlineFeedback('Batida salva neste aparelho. Ela será enviada quando houver conexão.', 'info');
    renderOfflineState();
    if (navigator.onLine) void syncOfflineDrafts();
    return true;
}

async function fetchOfflineCsrfToken() {
    const self = loadOfflineSelf();
    const fid = self?.funcionario_id_sistema;
    const candidates = [];
    if (fid) candidates.push(`/app/funcionario?fid=${encodeURIComponent(fid)}`);
    candidates.push('/app/funcionario', '/login');
    for (const candidate of candidates) {
        try {
            const response = await fetch(candidate, {
                credentials: 'same-origin',
                cache: 'no-store'
            });
            if (!response.ok) continue;
            const html = await response.text();
            const match = html.match(/name="csrf-token"\s+content="([^"]+)"/);
            if (match && match[1]) return match[1];
        } catch (error) {
            // Sem conexao: tenta o proximo endereco.
        }
    }
    return '';
}

function chunkOfflineDrafts(drafts) {
    const batches = [];
    for (let index = 0; index < drafts.length; index += OFFLINE_SYNC_BATCH_SIZE) {
        batches.push(drafts.slice(index, index + OFFLINE_SYNC_BATCH_SIZE));
    }
    return batches;
}

async function syncOfflineBatch(context, batch) {
    const csrfToken = await fetchOfflineCsrfToken();
    if (!csrfToken) {
        return {confirmed: [], pending: batch, error: 'Sessao/CSRF indisponivel para sincronizar.'};
    }
    let response;
    try {
        response = await fetch(OFFLINE_LOTE_URL, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrfToken},
            body: JSON.stringify({
                identificador_unico: context.identificador_unico,
                chave: context.chave,
                batidas: batch
            })
        });
    } catch (error) {
        return {confirmed: [], pending: batch, error: 'Falha de rede ao sincronizar.'};
    }
    if (response.status === 401) {
        return {confirmed: [], pending: batch, error: 'Sessao expirada. Entre novamente no Portal.'};
    }
    const data = await response.json().catch(() => null);
    if (!response.ok || !data?.ok) {
        const message = String(data?.error?.message || data?.error || 'O servidor recusou o lote.');
        return {confirmed: [], pending: batch, error: message};
    }
    const results = Array.isArray(data.resultados) ? data.resultados : [];
    const confirmed = [];
    const pending = [];
    results.forEach((result) => {
        const uuid = String(result?.uuid_batida || '');
        if (result?.ok) {
            if (uuid) confirmed.push(uuid);
            const servidor = String(result?.batida?.data_hora_servidor || '');
            if (servidor) {
                localStorage.setItem(OFFLINE_LAST_SERVER_TIME_KEY, servidor);
            }
            return;
        }
        const draft = batch.find((item) => String(item?.uuid_batida || '') === uuid);
        if (draft) pending.push(draft);
    });
    batch.forEach((draft) => {
        const uuid = String(draft?.uuid_batida || '');
        if (!confirmed.includes(uuid) && !pending.some((item) => String(item?.uuid_batida || '') === uuid)) {
            pending.push(draft);
        }
    });
    return {confirmed, pending, error: ''};
}

async function syncOfflineDrafts() {
    if (offlineSyncInFlight) return;
    const drafts = loadDrafts();
    if (!drafts.length) {
        renderOfflineState();
        return;
    }
    if (!navigator.onLine) {
        offlineFeedback('Sem conexao: as batidas continuam salvas neste aparelho.', 'warning');
        renderOfflineState();
        return;
    }
    const context = loadOfflineContext();
    if (!context) {
        offlineFeedback(
            'Este navegador ainda nao foi autorizado. Abra "Bater ponto" com internet uma vez.',
            'warning'
        );
        renderOfflineState();
        return;
    }
    offlineSyncInFlight = true;
    // Acumula os pendentes de TODOS os lotes: um lote posterior nao pode
    // apagar da fila local o que o lote anterior deixou por confirmar.
    const remaining = [];
    let errorMessage = '';
    try {
        for (const batch of chunkOfflineDrafts(drafts)) {
            const result = await syncOfflineBatch(context, batch);
            if (result.error) {
                errorMessage = result.error;
                remaining.push(...(result.pending.length ? result.pending : batch));
                break;
            }
            remaining.push(...result.pending);
        }
    } finally {
        offlineSyncInFlight = false;
    }
    saveDrafts(remaining);
    if (errorMessage) {
        offlineFeedback(`Nao foi possivel sincronizar: ${errorMessage}`, 'error');
    } else if (remaining.length) {
        offlineFeedback(
            `${remaining.length} batida(s) continuam pendentes de regularizacao no servidor.`,
            'warning'
        );
    } else {
        offlineFeedback('Batidas sincronizadas com o servidor.', 'info');
    }
    renderOfflineState();
}

document.getElementById('offline-time').textContent = new Date().toLocaleString('pt-BR');
document.getElementById('offline-retry').addEventListener('click', () => window.location.reload());
document.getElementById('btn-punch-offline').addEventListener('click', () => queueOfflineDraft());
document.getElementById('btn-sync').addEventListener('click', () => void syncOfflineDrafts());
window.addEventListener('online', () => {
    renderOfflineState();
    void syncOfflineDrafts();
});
window.addEventListener('offline', renderOfflineState);
window.setInterval(() => void syncOfflineDrafts(), OFFLINE_SYNC_INTERVAL_MS);
renderOfflineState();
if (navigator.onLine) void syncOfflineDrafts();
