function getDevice() {
    if (PORTAL_PONTO_MODE) return portalDeviceContext;
    try {
        return JSON.parse(localStorage.getItem(DEVICE_KEY) || 'null');
    } catch {
        return null;
    }
}

function restoreNativeDeviceConfig() {
    if (PORTAL_PONTO_MODE) return;
    if (getDevice() || !window.KioskNative?.getDeviceConfig) return;
    try {
        const value = String(window.KioskNative.getDeviceConfig() || '');
        const device = JSON.parse(value || 'null');
        if (device?.identificador_unico && String(device?.chave || '').length >= 16) {
            localStorage.setItem(DEVICE_KEY, JSON.stringify(device));
        }
    } catch (error) {
        // O pareamento pode ser refeito sem apagar uma fila segura existente.
    }
}

function setDevice(data) {
    if (PORTAL_PONTO_MODE) {
        portalDeviceContext = data;
        try {
            // Persiste o contexto do Portal para a pagina offline do PWA
            // conseguir montar rascunhos de batida sem internet.
            localStorage.setItem(PORTAL_DEVICE_KEY, JSON.stringify(data));
        } catch (error) {
            // Sem espaco no localStorage: segue somente em memoria.
        }
        return;
    }
    const value = JSON.stringify(data);
    localStorage.setItem(DEVICE_KEY, value);
    try {
        window.KioskNative?.saveDeviceConfig(value);
    } catch (error) {
        // Fora do APK, localStorage segue como fonte do pareamento.
    }
}

function loadPersistedPortalDevice() {
    if (!PORTAL_PONTO_MODE || portalDeviceContext) return Boolean(portalDeviceContext);
    try {
        const raw = localStorage.getItem(PORTAL_DEVICE_KEY);
        const data = raw ? JSON.parse(raw) : null;
        if (data?.identificador_unico && String(data?.chave || '').length >= 16 && data?.dispositivo) {
            portalDeviceContext = data;
            // O roster autorizado (qualquer funcionario com "bater ponto"
            // habilitado) precisa voltar a memoria tambem; sem isso a tela
            // offline acusa "Nenhum funcionario autorizado" e nao abre a camera.
            populateFuncionarios(Array.isArray(data.funcionarios) ? data.funcionarios : []);
            updateDeviceLabel();
            return true;
        }
    } catch (error) {
        // Contexto persistido corrompido: sera renovado com o servidor.
    }
    return false;
}

async function persistPortalSelf() {
    if (!PORTAL_PONTO_MODE) return;
    try {
        const resp = await fetchSyncApi('/api/v1/portal/perfil', {credentials: 'same-origin'}).then(readJson);
        const func = resp?.funcionario || resp?.data?.funcionario || null;
        if (func?.id) {
            localStorage.setItem(PORTAL_SELF_KEY, JSON.stringify({
                funcionario_id_sistema: func.id,
                nome: func.nome || ''
            }));
        }
    } catch (error) {
        // Sem conexao: a pagina offline usa o ultimo self persistido.
    }
}

async function migrateOfflineDrafts() {
    if (!PORTAL_PONTO_MODE) return;
    let drafts = [];
    try {
        drafts = JSON.parse(localStorage.getItem(OFFLINE_DRAFTS_KEY) || '[]');
    } catch (error) {
        drafts = [];
    }
    if (!Array.isArray(drafts) || !drafts.length) return;
    const remaining = [];
    for (const draft of drafts) {
        try {
            if (draft?.uuid_batida) await addQueueRecord(draft);
        } catch (error) {
            remaining.push(draft);
            void logKioskEvent(
                'rascunho_offline_nao_migrado',
                {erro: error.message || 'Falha ao migrar rascunho offline.'},
                {nivel: 'warning', uuid_batida: String(draft?.uuid_batida || '')}
            );
        }
    }
    try {
        localStorage.setItem(OFFLINE_DRAFTS_KEY, JSON.stringify(remaining));
    } catch (error) {
        // Se naooveu persistencia, os rascunhos migrados ja estao na fila cifrada.
    }
    schedulePendingQueueSync({resetBackoff: true});
}

function hasStrongDeviceCredential(device = getDevice()) {
    return Boolean(device?.credencial_forte) || String(device?.chave || '').length >= 32;
}

function isFixedGpsMode() {
    return getDevice()?.dispositivo?.gps_modo === 'fixo';
}

function requiresObraLocalForExternalPunch(localizacao = null) {
    const dispositivo = getDevice()?.dispositivo || {};
    if (!dispositivo || dispositivo.gps_modo === 'fixo' || dispositivo.modo_kiosk) return false;
    if (localizacao && localizacao.localizacao_status !== 'obtida') return false;
    return true;
}

function updateObraLocalRequirementUi() {
    const required = requiresObraLocalForExternalPunch();
    const wrapper = document.getElementById('obra-local-wrap');
    const input = document.getElementById('obra-local');
    const label = document.getElementById('obra-local-label');
    const help = document.getElementById('obra-local-help');
    if (!input || !label || !help) return;
    const hiddenInFixedKiosk = isNativeKioskApp();
    if (wrapper) wrapper.hidden = hiddenInFixedKiosk;
    if (hiddenInFixedKiosk) {
        input.value = '';
        input.required = false;
        input.classList.remove('is-invalid');
        help.classList.remove('warning');
        return;
    }
    label.textContent = required ? 'Obra/local obrigatório' : 'Obra/local opcional';
    input.required = required;
    input.placeholder = required ? 'Ex.: Viagem Caibi, Obra Centro' : 'Ex.: Obra Centro';
    help.textContent = required
        ? 'Obrigatório para ponto fora do quiosque fixo.'
        : 'Use quando estiver em obra, viagem ou atendimento externo.';
    const missing = required && !input.value.trim();
    input.classList.toggle('is-invalid', missing);
    help.classList.toggle('warning', missing);
}

function validateObraLocalRequirement(localizacao = null) {
    updateObraLocalRequirementUi();
    if (!requiresObraLocalForExternalPunch(localizacao)) return true;
    const input = document.getElementById('obra-local');
    if (input.value.trim()) return true;
    input.classList.add('is-invalid');
    document.getElementById('obra-local-help').classList.add('warning');
    setTerminalFeedback('Informe a obra/local antes de bater ponto fora do quiosque fixo.', 'warning');
    input.focus();
    return false;
}

function getSavedFixedLocation() {
    const dispositivo = getDevice()?.dispositivo || {};
    if (dispositivo.gps_modo !== 'fixo') return null;
    const latitudeRaw = dispositivo.gps_latitude_fixa;
    const longitudeRaw = dispositivo.gps_longitude_fixa;
    if (latitudeRaw === null || latitudeRaw === undefined || latitudeRaw === ''
        || longitudeRaw === null || longitudeRaw === undefined || longitudeRaw === '') return null;
    const latitude = Number(latitudeRaw);
    const longitude = Number(longitudeRaw);
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return null;
    return {
        latitude,
        longitude,
        precisao_metros: Number(dispositivo.gps_precisao_fixa || 0),
        localizacao_status: 'obtida',
        localizacao_capturada_em: dispositivo.gps_localizacao_fixa_em || '',
        localizacao_erro: '',
        localizacao_origem: 'dispositivo_fixo'
    };
}

function cacheFixedLocation(localizacao) {
    const device = getDevice();
    if (!device?.dispositivo || device.dispositivo.gps_modo !== 'fixo') return;
    device.dispositivo.gps_latitude_fixa = Number(localizacao.latitude);
    device.dispositivo.gps_longitude_fixa = Number(localizacao.longitude);
    device.dispositivo.gps_precisao_fixa = Number(localizacao.precisao_metros || 0);
    device.dispositivo.gps_localizacao_fixa_em = localizacao.localizacao_capturada_em || new Date().toISOString();
    setDevice(device);
    applyGpsPolicyUi();
}

function applyGpsPolicyUi() {
    const fixedMode = isFixedGpsMode();
    const fixedLocation = getSavedFixedLocation();
    const button = document.getElementById('btn-refresh-gps');
    const help = document.getElementById('tablet-gps-map-help');
    if (!button || !help) return;
    button.hidden = Boolean(fixedLocation);
    button.textContent = fixedMode
        ? 'Definir localização fixa'
        : PORTAL_PONTO_MODE
            ? 'Liberar GPS por 10 minutos'
            : 'Atualizar localização';
    help.textContent = fixedMode
        ? (fixedLocation
            ? 'Localização fixa salva. Ela será reutilizada sem solicitar o GPS novamente.'
            : 'A primeira batida salvará a posição fixa deste tablet no Google Maps.')
        : PORTAL_PONTO_MODE
            ? 'A primeira captura libera esta localização por 10 minutos para as próximas batidas feitas neste aparelho.'
        : 'A localização serve só para validar a batida. O mapa abre se você tocar no link.';
    const instruction = document.getElementById('tablet-gps-instruction');
    if (instruction && !isButtonOnlyMode()) {
        instruction.textContent = fixedMode
            ? (fixedLocation
                ? 'Tablet fixo: a localização salva será usada nesta batida.'
                : 'Tablet fixo: a primeira batida solicitará GPS para salvar este local.')
            : PORTAL_PONTO_MODE
                ? 'Portal: o GPS obtido pode ser reutilizado neste aparelho por até 10 minutos.'
                : 'Atualize a localização do dispositivo antes de capturar a foto. GPS obrigatório para batidas mobile.';
    }
    if (fixedLocation) {
        setGpsStatus('GPS fixo salvo', 'ok');
        updateGpsMap(fixedLocation);
    }
    updateObraLocalRequirementUi();
}

