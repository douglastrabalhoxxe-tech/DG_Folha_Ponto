function renderRecentPunchHistory() {
    const panel = document.getElementById('tablet-recent-punches');
    const list = document.getElementById('tablet-recent-list');
    if (!panel || !list) return;
    panel.hidden = !isKioskDevice();
    list.replaceChildren();
    if (panel.hidden) return;
    if (!recentPunches.length) {
        const empty = document.createElement('li');
        empty.className = 'tablet-recent-empty';
        empty.textContent = 'Nenhum ponto registrado neste quiosque.';
        list.append(empty);
        return;
    }
    recentPunches.forEach(item => {
        const row = document.createElement('li');
        row.className = 'tablet-recent-item';
        const name = document.createElement('span');
        name.className = 'tablet-recent-name';
        name.textContent = item.nome || 'Funcionário';
        const meta = document.createElement('span');
        meta.className = 'tablet-recent-meta';
        const time = document.createElement('time');
        time.dateTime = item.data_hora_local;
        time.textContent = String(item.data_hora_local || '').slice(11, 16) || '--:--';
        const status = document.createElement('span');
        const synced = item.status === 'sincronizado';
        status.className = `tablet-recent-status ${synced ? 'synced' : 'pending'}`;
        status.textContent = synced ? 'Sincronizado' : 'Pendente';
        meta.append(time, status);
        row.append(name, meta);
        list.append(row);
    });
}

async function persistRecentPunchHistory() {
    const device = getDevice();
    if (!device?.dispositivo?.modo_kiosk || !window.KioskOfflineFace?.saveRecentPunches) return;
    const snapshot = recentPunches.slice(0, 5);
    recentPunchPersistence = recentPunchPersistence
        .catch(() => null)
        .then(() => window.KioskOfflineFace.saveRecentPunches(device, snapshot));
    await recentPunchPersistence;
}

async function loadRecentPunchHistory() {
    const device = getDevice();
    recentPunches = [];
    if (device?.dispositivo?.modo_kiosk && window.KioskOfflineFace?.loadRecentPunches) {
        recentPunches = await window.KioskOfflineFace.loadRecentPunches(device).catch(() => []);
    }
    renderRecentPunchHistory();
}

async function recordRecentPunch(funcionario, result, dataHoraLocal) {
    if (!isKioskDevice() || !result?.uuid_batida) return;
    const item = {
        uuid_batida: String(result.uuid_batida),
        nome: String(funcionario?.nome || 'Funcionário'),
        data_hora_local: String(dataHoraLocal || localIsoDateTime()),
        status: result.modo === 'salvo-localmente' || result.modo === 'offline'
            ? 'pendente'
            : 'sincronizado'
    };
    recentPunches = [item, ...recentPunches.filter(existing => existing.uuid_batida !== item.uuid_batida)].slice(0, 5);
    renderRecentPunchHistory();
    await persistRecentPunchHistory();
}

async function markRecentPunchSynchronized(uuidBatida) {
    const index = recentPunches.findIndex(item => String(item.uuid_batida) === String(uuidBatida));
    if (index < 0) return;
    recentPunches[index] = {...recentPunches[index], status: 'sincronizado'};
    renderRecentPunchHistory();
    await persistRecentPunchHistory();
}

async function clearPendingQueue() {
    throw new Error('Pendencias sem recibo oficial nao podem ser apagadas. Sincronize ou procure o RH.');
}

function uuid() {
    if (crypto.randomUUID) return crypto.randomUUID();
    return `batida-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function createPunchAttempt(date = new Date()) {
    return {
        uuid_batida: uuid(),
        data_hora_local: localIsoDateTime(date),
        timezone_dispositivo: Intl.DateTimeFormat().resolvedOptions().timeZone || ''
    };
}

function ensurePunchAttempt() {
    if (!activePunchAttempt) activePunchAttempt = createPunchAttempt();
    return activePunchAttempt;
}

function localIsoDateTime(date = new Date()) {
    const pad = value => String(value).padStart(2, '0');
    return [
        date.getFullYear(),
        pad(date.getMonth() + 1),
        pad(date.getDate())
    ].join('-') + 'T' + [
        pad(date.getHours()),
        pad(date.getMinutes()),
        pad(date.getSeconds())
    ].join(':');
}

async function readJson(response) {
    const envelope = await response.json().catch(() => ({}));
    if (!response.ok) {
        const payloadError = envelope.error || {};
        const error = new Error(
            (typeof payloadError === 'string' ? payloadError : payloadError.message)
            || envelope.message || `Erro ${response.status}`
        );
        error.status = response.status;
        error.code = payloadError.code || envelope.code || '';
        error.body = envelope;
        if (PORTAL_PONTO_MODE && ([401, 403].includes(error.status) || error.code === 'csrf_invalido')) {
            // Sessao expirada (401) nao apaga a prova persistida do navegador:
            // o aparelho continua autorizado offline e sincroniza depois.
            const sessionExpired = error.status === 401
                || error.code === 'csrf_invalido'
                || error.code === 'sessao_portal_invalida';
            if (sessionExpired && loadPersistedPortalDevice()) {
                portalAccessMessage = 'Sessão expirada neste navegador. Batidas offline ficam salvas neste aparelho e serão enviadas quando você entrar no Portal novamente.';
                error.message = portalAccessMessage;
            } else {
                invalidatePortalAccess(error);
                error.message = portalAccessMessage;
            }
        }
        throw error;
    }
    return envelope.meta?.api_version === 'v1' ? (envelope.data || {}) : envelope;
}

