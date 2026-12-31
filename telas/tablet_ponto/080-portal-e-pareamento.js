function pontoApiPath(suffix) {
    return `${PORTAL_PONTO_MODE ? '/api/v1/portal/ponto' : '/api/v1/dispositivos'}/${suffix}`;
}

function invalidatePortalAccess(error = {}) {
    if (!PORTAL_PONTO_MODE) return;
    portalDeviceContext = null;
    portalAccessMessage = error.code === 'portal_contexto_invalido'
        ? 'Não foi possível recuperar a autorização deste navegador. Procure o responsável; as batidas pendentes foram preservadas.'
        : error.code === 'portal_contexto_alterado'
            ? 'O acesso foi atualizado em outra janela. Recarregue o Portal para continuar.'
        : error.status === 403
        ? 'Acesso à batida não autorizado. O responsável deve liberar "Bater no portal" nas configurações do usuário. Depois, entre novamente no Portal.'
        : error.status === 401 || error.code === 'csrf_invalido'
            ? 'Sua sessão expirou. Entre novamente no Portal do Funcionário para bater ponto.'
            : 'Não foi possível verificar a autorização. Verifique a conexão e recarregue o Portal.';
    stopCamera();
    updateDeviceLabel();
    updatePunchCooldownUi();
    setTerminalFeedback(portalAccessMessage, 'warning');
    showHomeUnlessResultActive();
}

function portalAccessReady() {
    if (PORTAL_PONTO_MODE && portalDeviceContext
        && localStorage.getItem(PORTAL_CONTEXT_PROOF_KEY) !== portalDeviceContext.chave) {
        invalidatePortalAccess({code: 'portal_contexto_alterado'});
    }
    if (!PORTAL_PONTO_MODE || portalDeviceContext) return true;
    setTerminalFeedback(portalAccessMessage, 'warning');
    showHomeUnlessResultActive();
    return false;
}

async function refreshPortalContext() {
    if (typeof navigator.locks?.request === 'function') {
        return navigator.locks.request('portal-ponto-contexto', refreshPortalContextNow);
    }
    return refreshPortalContextNow();
}

async function refreshPortalContextNow() {
    updatePunchCooldownUi();
    showHomeUnlessResultActive();
    try {
        const data = await fetchSyncApi('/api/v1/portal/ponto/contexto', {
            method: 'POST',
            credentials: 'same-origin',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                contexto_portal: localStorage.getItem(PORTAL_CONTEXT_PROOF_KEY) || ''
            })
        }).then(readJson);
        if (!data.contexto_portal || !data.dispositivo?.identificador_unico) {
            throw new Error('O servidor não confirmou a autorização para bater ponto.');
        }
        // A prova recupera somente este navegador. O servidor continua exigindo
        // sessão ativa e permissão atual em toda requisição de ponto do Portal.
        localStorage.setItem(PORTAL_CONTEXT_PROOF_KEY, data.contexto_portal);
        if (localStorage.getItem(PORTAL_CONTEXT_PROOF_KEY) !== data.contexto_portal) {
            throw new Error('Não foi possível preservar a autorização neste navegador.');
        }
        setDevice({
            identificador_unico: data.dispositivo.identificador_unico,
            chave: data.contexto_portal,
            credencial_forte: true,
            dispositivo: data.dispositivo,
            funcionarios: data.funcionarios || []
        });
        populateFuncionarios(data.funcionarios || []);
        void persistPortalSelf();
        localStorage.setItem(LAST_SERVER_TIME_KEY, data.servidor_hora || new Date().toISOString());
        updateDeviceLabel();
        updatePunchCooldownUi();
        setTerminalFeedback('Acesso autorizado. A foto identifica qualquer funcionário cadastrado.');
        // Portal NÃO prepara pacote facial offline - usa reconhecimento online do servidor
        return true;
    } catch (error) {
        // Falha de rede (sem status/codigo HTTP) ou sessao expirada (401):
        // mantem a autorizacao persistida neste navegador e segue enfileirando
        // offline. A prova assinada do dispositivo continua valendo no servidor.
        const sessionExpired = error?.status === 401
            || error?.code === 'csrf_invalido'
            || error?.code === 'sessao_portal_invalida';
        if (PORTAL_PONTO_MODE && (!error?.status || sessionExpired) && loadPersistedPortalDevice()) {
            setTerminalFeedback(
                sessionExpired
                    ? 'Sessão expirada: batidas serão salvas neste aparelho e enviadas quando a internet voltar.'
                    : 'Sem conexão: batidas serão salvas neste aparelho e enviadas quando a internet voltar.',
                'warning'
            );
            showHomeUnlessResultActive();
            return true;
        }
        invalidatePortalAccess(error);
        return false;
    }
}

async function requestDevicePairing(identificador, codigo) {
    return fetch('/api/v1/dispositivos/pareamentos', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({identificador_unico: identificador, codigo})
    }).then(readJson);
}

function populateFuncionarios(items) {
    funcionariosPiloto = items || [];
    const select = document.getElementById('employee-select');
    if (!funcionariosPiloto.length) {
        select.innerHTML = '<option value="">Nenhum funcionário autorizado</option>';
        selectedFuncionario = null;
        return;
    }
    select.innerHTML = funcionariosPiloto.map(item => `
        <option value="${Number(item.funcionario_id_sistema)}">${escapeHtml(item.nome)} - ${escapeHtml(item.cargo || 'Sem cargo')}</option>
    `).join('');
    selectedFuncionario = funcionariosPiloto[0];
}

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
}

async function pairDevice() {
    if (PORTAL_PONTO_MODE) return;
    if (manualPairingInFlight) return;
    manualPairingInFlight = true;
    const identificador = document.getElementById('pair-device-id').value.trim();
    const codigo = document.getElementById('pair-code').value.trim();
    const feedback = document.getElementById('pair-feedback');
    const button = document.getElementById('btn-pair-device');
    button.disabled = true;
    feedback.textContent = 'Validando pareamento...';
    try {
        const previousDevice = getDevice();
        const pairing = {data: await requestDevicePairing(identificador, codigo), credencial: codigo};
        const {data} = pairing;
        const credencial = data.credencial_dispositivo || pairing.credencial;
        if (!data.dispositivo?.modo_kiosk) {
            await migrateNonKioskQueueToV2(previousDevice);
        }
        setDevice({
            identificador_unico: identificador,
            chave: credencial,
            credencial_forte: Boolean(data.credencial_dispositivo) || credencial.length >= 32,
            dispositivo: data.dispositivo,
            funcionarios: data.funcionarios || []
        });
        localStorage.setItem(LAST_SERVER_TIME_KEY, data.servidor_hora || new Date().toISOString());
        populateFuncionarios(data.funcionarios || []);
        updateDeviceLabel();
        await updatePendingQueueStatus();
        await loadRecentPunchHistory();
        showView('view-home');
        document.getElementById('tablet-feedback').textContent = 'Tablet pareado e pronto para registrar batidas.';
        // Preparar offline facial apenas para quiosques fixos (APKs)
        if (data.dispositivo?.modo_kiosk) {
            void prepareOfflineFace();
        }
    } catch (error) {
        feedback.textContent = error.message;
    } finally {
        manualPairingInFlight = false;
        button.disabled = false;
    }
}

function refreshPairingIfPossible() {
    if (punchInFlight) return Promise.resolve(false);
    if (pairingRefreshInFlight) return pairingRefreshInFlight;
    let refreshPromise;
    refreshPromise = refreshPairingIfPossibleOnce().finally(() => {
        if (pairingRefreshInFlight === refreshPromise) pairingRefreshInFlight = null;
    });
    pairingRefreshInFlight = refreshPromise;
    return refreshPromise;
}

async function refreshPairingIfPossibleOnce() {
    if (PORTAL_PONTO_MODE) return refreshPortalContext();
    const device = getDevice();
    if (!device) {
        showView('view-pairing');
        return false;
    }
    updateDeviceLabel();
    populateFuncionarios(device.funcionarios || []);
    if (!serverAvailable()) {
        showHomeUnlessResultActive();
        // Preparar offline facial apenas para quiosques fixos (APKs)
        if (device.dispositivo?.modo_kiosk) {
            void prepareOfflineFace();
        }
        return false;
    }
    try {
        if (device.dispositivo?.modo_kiosk && !hasStrongDeviceCredential(device)) {
            const legacyRemaining = await loadQueueRecords({includeLegacy: true});
            if (legacyRemaining.length) {
                throw new Error(
                    'Há batidas antigas que ainda não sincronizaram. Mantenha o quiosque online e procure o RH antes de renovar o pareamento.'
                );
            }
        }
        const pairing = {data: await requestDevicePairing(device.identificador_unico, device.chave)};
        const {data} = pairing;
        if (!device.dispositivo?.modo_kiosk) {
            await migrateNonKioskQueueToV2(device);
        }
        if (data.credencial_dispositivo) {
            device.chave = data.credencial_dispositivo;
            device.credencial_forte = true;
        }
        device.dispositivo = data.dispositivo;
        device.funcionarios = data.funcionarios || [];
        setDevice(device);
        updateDeviceLabel();
        localStorage.setItem(LAST_SERVER_TIME_KEY, data.servidor_hora || new Date().toISOString());
        populateFuncionarios(device.funcionarios);
        // Preparar offline facial apenas para quiosques fixos (APKs)
        if (data.dispositivo?.modo_kiosk) {
            void prepareOfflineFace();
        }
    } catch (error) {
        document.getElementById('tablet-feedback').textContent = error.message;
        return false;
    }
    await updatePendingQueueStatus();
    showHomeUnlessResultActive();
    return true;
}

