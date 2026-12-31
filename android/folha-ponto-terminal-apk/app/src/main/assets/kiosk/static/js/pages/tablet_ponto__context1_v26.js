const __page_context_tablet_ponto__context1 = JSON.parse(document.getElementById('js-context-tablet_ponto-1').dataset.values);
const __context_value_tablet_ponto__context1 = (index) => __page_context_tablet_ponto__context1[index];

const FALLBACK_FUNCIONARIO = __context_value_tablet_ponto__context1(0);
const TERMINAL_APK_VERSION = __context_value_tablet_ponto__context1(1);
const PORTAL_PONTO_MODE = Boolean(__context_value_tablet_ponto__context1(2));
const DEVICE_KEY = 'tabletPilotoDevice';
const QUEUE_KEY = 'tabletPilotoOfflineQueue';
const LAST_SERVER_TIME_KEY = 'tabletPilotoLastServerTime';
const TABLET_DB_NAME = 'folhaPontoTabletPiloto';
const TABLET_DB_VERSION = Number(window.FOLHA_PONTO_TABLET_DB_VERSION || 4);
const QUEUE_STORE = 'offlinePunches';
const KIOSK_KEY_STORE = 'kioskSecrets';
const KIOSK_SECURE_STORE = 'kioskSecure';
const TABLET_QUEUE_KEY_ID = 'tablet-queue-key:v2';
const TABLET_QUEUE_ENCRYPTION_V2 = 'tablet-aes-gcm-v2';
const DIAGNOSTIC_STORE = 'kioskDiagnostics';
const DIAGNOSTIC_MAX_RECORDS = 500;
const LOCAL_PUNCH_COOLDOWN_MS = 3 * 60 * 1000;
const CONFIRM_EXIT_TIMEOUT_MS = 30 * 1000;
const MAX_CAPTURE_DIMENSION = 960;
const SUCCESS_AUTO_RETURN_MS = 4 * 1000;
const GPS_TARGET_ACCURACY_METERS = 20;
const GPS_MAX_WAIT_MS = 25000;
const GPS_FALLBACK_WAIT_MS = 12000;
const ONLINE_RECOGNITION_TIMEOUT_MS = 10000;
const PENDING_SYNC_CHECK_INTERVAL_MS = 5 * 60 * 1000;
const PENDING_SYNC_DEBOUNCE_MS = 1500;
const PENDING_SYNC_JITTER_MS = 1500;
const PENDING_SYNC_RETRY_BASE_MS = 15 * 1000;
const PENDING_SYNC_RETRY_MAX_MS = 5 * 60 * 1000;
const PENDING_SYNC_BATCH_SIZE = 10;
const QUEUE_DIAGNOSTIC_DEBOUNCE_MS = 60 * 1000;
    const QUEUE_RETENTION_DAYS = 15;
const REMOTE_SYNC_COMMAND_INTERVAL_MS = 5 * 60 * 1000;
const NATIVE_NETWORK_TIMEOUT_MS = 15000;
const SYNC_API_TIMEOUT_MS = 120000;
const PORTAL_GPS_LEASE_KEY = 'portalPontoGpsLeaseV1';
const PORTAL_GPS_LEASE_MS = 10 * 60 * 1000;
const PORTAL_CONTEXT_PROOF_KEY = 'portalPontoContextProofV1';
const PORTAL_DEVICE_KEY = 'portalPontoDeviceV1';
const PORTAL_SELF_KEY = 'portalPontoSelfV1';
const OFFLINE_DRAFTS_KEY = 'portalPontoOfflineDraftsV1';

const browserFetch = window.fetch.bind(window);
const nativeNetworkRequests = new Map();
let nativeNetworkRequestSequence = 0;
let pairingRefreshInFlight = null;
let manualPairingInFlight = false;
let portalDeviceContext = null;
let portalAccessMessage = 'Verificando autorização para bater ponto...';

function nativeResponseFromJson(responseJson) {
    const nativeResponse = typeof responseJson === 'string'
        ? JSON.parse(responseJson || '{}')
        : (responseJson || {});
    if (nativeResponse.error) throw new Error(nativeResponse.error);
    const binary = atob(nativeResponse.body_base64 || '');
    const bytes = new Uint8Array(binary.length);
    for (let index = 0; index < binary.length; index += 1) {
        bytes[index] = binary.charCodeAt(index);
    }
    return new Response(bytes, {
        status: Number(nativeResponse.status || 500),
        statusText: nativeResponse.status_text || '',
        headers: nativeResponse.headers || {}
    });
}

window.KioskNativeNetworkResponse = (requestId, responseJson) => {
    const pending = nativeNetworkRequests.get(String(requestId));
    if (!pending) return;
    nativeNetworkRequests.delete(String(requestId));
    pending.cleanup();
    try {
        pending.resolve(nativeResponseFromJson(responseJson));
    } catch (error) {
        pending.reject(new TypeError(error.message || 'Resposta invalida da ponte de rede.'));
    }
};

function requestThroughAsyncNativeBridge(bridge, requestJson, signal) {
    return new Promise((resolve, reject) => {
        const requestId = `kiosk-${Date.now()}-${nativeNetworkRequestSequence += 1}`;
        let timeoutId = null;
        const abort = () => {
            if (!nativeNetworkRequests.delete(requestId)) return;
            cleanup();
            reject(new DOMException('Requisicao cancelada.', 'AbortError'));
        };
        const cleanup = () => {
            if (timeoutId !== null) clearTimeout(timeoutId);
            signal?.removeEventListener('abort', abort);
        };
        nativeNetworkRequests.set(requestId, {resolve, reject, cleanup});
        signal?.addEventListener('abort', abort, {once: true});
        timeoutId = setTimeout(() => {
            if (!nativeNetworkRequests.delete(requestId)) return;
            cleanup();
            reject(new DOMException('Tempo esgotado ao acessar o servidor.', 'TimeoutError'));
        }, NATIVE_NETWORK_TIMEOUT_MS);
        try {
            bridge.networkRequestAsync(requestJson, requestId);
        } catch (error) {
            nativeNetworkRequests.delete(requestId);
            cleanup();
            const bridgeError = error instanceof Error
                ? error
                : new Error('Ponte de rede assíncrona indisponível.');
            bridgeError.nativeAsyncUnavailable = true;
            reject(bridgeError);
        }
    });
}

window.fetch = async (input, init = {}) => {
    const bridge = window.KioskNative;
    const request = input instanceof Request ? input : null;
    const method = String(init.method || request?.method || 'GET').toUpperCase();
    const url = new URL(request?.url || String(input), window.location.href);
    if (PORTAL_PONTO_MODE && url.pathname.startsWith('/api/v1/portal/ponto/')) {
        init = {...init, silent: true};
    }
    const nativeApiRequest = Boolean(
        !PORTAL_PONTO_MODE
        && (bridge?.networkRequestAsync || bridge?.networkRequest)
        && url.origin === window.location.origin
        && url.pathname.startsWith('/api/v1/')
    );
    if (!nativeApiRequest) {
        return browserFetch(input, init);
    }
    try {
        const signal = init.signal || request?.signal || null;
        if (signal?.aborted) {
            throw new DOMException('Requisicao cancelada.', 'AbortError');
        }
        const body = init.body ?? (request && method !== 'GET' && method !== 'HEAD'
            ? await request.clone().text()
            : null);
        if (body !== null && typeof body !== 'string') return browserFetch(input, init);
        const headers = new Headers(request?.headers || undefined);
        new Headers(init.headers || undefined).forEach((value, key) => headers.set(key, value));
        const requestJson = JSON.stringify({
            url: url.toString(),
            method,
            headers: Object.fromEntries(headers.entries()),
            body: body || ''
        });
        if (typeof bridge.networkRequestAsync === 'function') {
            try {
                return await requestThroughAsyncNativeBridge(bridge, requestJson, signal);
            } catch (error) {
                if (!error?.nativeAsyncUnavailable || typeof bridge.networkRequest !== 'function') throw error;
            }
        }
        return nativeResponseFromJson(bridge.networkRequest(requestJson));
    } catch (error) {
        if (error?.name === 'AbortError' || error?.name === 'TimeoutError') throw error;
        throw new TypeError(error.message || 'Nenhum servidor configurado esta disponivel.');
    }
};

async function fetchSyncApi(input, init = {}) {
    const controller = new AbortController();
    const upstreamSignal = init.signal || null;
    let timedOut = false;
    const abortFromUpstream = () => controller.abort();
    if (upstreamSignal?.aborted) abortFromUpstream();
    else upstreamSignal?.addEventListener('abort', abortFromUpstream, {once: true});
    const timeoutId = setTimeout(() => {
        timedOut = true;
        controller.abort();
    }, SYNC_API_TIMEOUT_MS);
    try {
        return await fetch(input, {silent: true, ...init, signal: controller.signal});
    } catch (error) {
        if (!timedOut) throw error;
        const timeoutError = new Error('Tempo esgotado ao sincronizar com o servidor.');
        timeoutError.name = 'TimeoutError';
        throw timeoutError;
    } finally {
        clearTimeout(timeoutId);
        upstreamSignal?.removeEventListener('abort', abortFromUpstream);
    }
}

let cameraStream = null;
let capturedImageData = '';
let activePunchAttempt = null;
let offlineProvisionInFlight = null;
let offlineProvisionContext = null;
let manualOfflineRefreshInFlight = null;
let offlineSyncInFlight = null;
let registeredPhotoObjectUrl = '';
let confirmationPhotoGeneration = 0;
let recentPunches = [];
let recentPunchPersistence = Promise.resolve();
let remoteSyncCommandPollInFlight = null;
let pendingSyncTimer = null;
let pendingSyncDeadline = 0;
let pendingSyncFailures = 0;
let syncFlowState = '';
let queueMonitoringBucket = null;
let stableQueueKeyInFlight = null;
let lastQueueFailureDiagnosticAt = 0;
let diagnosticUploadTimer = null;
let lastKnownPendingCount = 0;
let funcionariosPiloto = [];
let selectedFuncionario = null;
let punchInFlight = false;
let biometricEnrollmentFuncionario = null;
let biometricEnrollmentInFlight = false;
let lastPunchLocation = null;
let successReturnInterval = null;
let successReturnTimeout = null;
let successReturnDeadline = 0;

function isKioskDevice() {
    return Boolean(getDevice()?.dispositivo?.modo_kiosk);
}

function serverAvailable() {
    try {
        if (window.KioskNative?.hasServerConnection) {
            return Boolean(window.KioskNative.hasServerConnection());
        }
    } catch (error) {
        return false;
    }
    return navigator.onLine;
}

function serverConnectionLabel() {
    try {
        const mode = String(window.KioskNative?.connectionMode?.() || '');
        if (mode === 'local') return 'Online pela rede local';
        if (mode === 'public') return 'Online pela internet';
    } catch (error) {
        // O navegador comum nao possui a ponte nativa.
    }
    return serverAvailable() ? 'Online' : 'Offline: batidas salvas no aparelho';
}

function isInstalledDisplayMode() {
    return window.matchMedia('(display-mode: fullscreen)').matches
        || window.matchMedia('(display-mode: standalone)').matches
        || window.navigator.standalone === true;
}

function isNativeKioskApp() {
    return typeof window.KioskNative?.isLocalMode === 'function';
}

function isFullscreenActive() {
    return isNativeKioskApp()
        || Boolean(document.fullscreenElement)
        || isInstalledDisplayMode();
}

function isPortraitOrientation() {
    return window.matchMedia('(orientation: portrait)').matches;
}

function updateTerminalModeUi() {
    const kiosk = isKioskDevice();
    const gate = document.getElementById('terminal-mode-gate');
    const message = document.getElementById('terminal-mode-message');
    const button = document.getElementById('btn-ativar-terminal');
    document.body.classList.toggle('kiosk-device', kiosk);
    if (!kiosk) {
        gate.classList.remove('active');
        return;
    }
    const fullscreen = isFullscreenActive();
    const portrait = isPortraitOrientation();
    gate.classList.toggle('active', !fullscreen || !portrait);
    if (!portrait) {
        message.textContent = 'Gire o aparelho para a posicao vertical. O terminal foi configurado somente para retrato.';
        button.textContent = fullscreen ? 'Tentar manter vertical' : 'Ativar tela cheia e vertical';
    } else {
        message.textContent = 'Toque abaixo para remover as barras do navegador e manter o terminal em tela cheia.';
        button.textContent = 'Ativar tela cheia';
    }
}

async function enterTerminalMode() {
    if (!isKioskDevice()) return true;
    try {
        if (!isFullscreenActive() && document.documentElement.requestFullscreen) {
            await document.documentElement.requestFullscreen({navigationUI: 'hide'});
        }
    } catch (error) {
        // O navegador pode exigir novo toque; o painel permanece visivel.
    }
    try {
        if (screen.orientation?.lock) {
            await screen.orientation.lock('portrait-primary');
        }
    } catch (error) {
        // Android aplica o bloqueio no PWA/APK; no navegador orientamos o giro.
    }
    updateTerminalModeUi();
    return isFullscreenActive() && isPortraitOrientation();
}

function stopSuccessAutoReturn() {
    if (successReturnInterval) clearInterval(successReturnInterval);
    if (successReturnTimeout) clearTimeout(successReturnTimeout);
    successReturnInterval = null;
    successReturnTimeout = null;
    successReturnDeadline = 0;
}

function updateSuccessCountdown() {
    const countdown = document.getElementById('success-countdown');
    if (!countdown || !successReturnDeadline) return;
    const remaining = Math.max(
        0,
        Math.ceil((successReturnDeadline - Date.now()) / 1000)
    );
    countdown.textContent = String(remaining);
    if (remaining === 0) resetHome();
}

function startSuccessAutoReturn() {
    stopSuccessAutoReturn();
    successReturnDeadline = Date.now() + SUCCESS_AUTO_RETURN_MS;
    updateSuccessCountdown();
    successReturnInterval = setInterval(updateSuccessCountdown, 250);
    successReturnTimeout = setTimeout(resetHome, SUCCESS_AUTO_RETURN_MS);
}

function showView(viewId) {
    if (PORTAL_PONTO_MODE && viewId === 'view-pairing') viewId = 'view-home';
    if (viewId !== 'view-success') stopSuccessAutoReturn();
    document.getElementById('terminal-card').hidden = false;
    document.getElementById('camera-shell').classList.remove('active');
    document.querySelectorAll('.tablet-view').forEach(view => {
        view.classList.toggle('active', view.id === viewId);
    });
}

function hasActiveResultView() {
    return Boolean(
        document.getElementById('view-success')?.classList.contains('active')
        || document.getElementById('view-failure')?.classList.contains('active')
        || document.getElementById('view-confirm-exit')?.classList.contains('active')
    );
}

function showHomeUnlessResultActive() {
    if (!hasActiveResultView()) showView('view-home');
}

function showCamera() {
    document.getElementById('terminal-card').hidden = true;
    document.getElementById('camera-shell').classList.add('active');
}

function updateTabletClock() {
    const now = new Date();
    document.getElementById('tablet-time').textContent = now.toLocaleTimeString('pt-BR', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit'
    });
    document.getElementById('tablet-date').textContent = now.toLocaleDateString('pt-BR', {
        weekday: 'long',
        day: '2-digit',
        month: 'long',
        year: 'numeric'
    });
}

function updateNetworkStatus() {
    const pill = document.getElementById('network-pill');
    const online = serverAvailable();
    pill.classList.toggle('online', online);
    pill.classList.toggle('offline', !online);
    pill.textContent = serverConnectionLabel();
}

function setOfflineFaceStatus(state = 'unavailable', message = '', referenceCount = null) {
    const pill = document.getElementById('offline-face-pill');
    if (!pill) return;
    const kiosk = isKioskDevice();
    pill.hidden = !kiosk;
    if (!kiosk) return;
    const labels = {
        loading: 'Facial local: preparando',
        ready: 'Facial local: pronto',
        error: 'Facial local: indisponível',
        unavailable: 'Facial local: não preparado'
    };
    pill.textContent = state === 'ready' && Number(referenceCount) > 0
        ? `Facial local: ${Number(referenceCount)} pessoas`
        : (labels[state] || labels.unavailable);
    pill.title = message || 'Reconhecimento executado no próprio quiosque fixo.';
    pill.classList.toggle('online', state === 'ready');
    pill.classList.toggle('offline', state !== 'ready');
}

function attachManualFaceRefreshOperation(context, operationId) {
    if (!context || context.cancelled || !Number.isSafeInteger(operationId) || operationId <= 0) return;
    context.allowBackgroundCommit = false;
    context.manualOperationIds.add(operationId);
}

function startOfflineFaceProvision(device, options = {}) {
    const manualOperationId = Number(options.manualOperationId || 0);
    const background = Boolean(options.background);
    if (offlineProvisionInFlight) {
        attachManualFaceRefreshOperation(offlineProvisionContext, manualOperationId);
        return offlineProvisionInFlight;
    }
    const provisionContext = {
        allowBackgroundCommit: !Number.isSafeInteger(manualOperationId) || manualOperationId <= 0,
        cancelled: false,
        manualOperationIds: new Set()
    };
    attachManualFaceRefreshOperation(provisionContext, manualOperationId);
    offlineProvisionContext = provisionContext;
    const provisioning = window.KioskOfflineFace.provision(device, {
        shouldCommit: () => (
            !provisionContext.cancelled
            && (
                provisionContext.allowBackgroundCommit
                || provisionContext.manualOperationIds.size > 0
            )
        )
    })
        .then(bundle => {
            if (provisionContext.cancelled) {
                return {ready: false, cancelled: true, message: 'Atualizacao facial cancelada.'};
            }
            if (bundle?.emitido_em) {
                localStorage.setItem(LAST_SERVER_TIME_KEY, bundle.emitido_em);
            }
            const referenceCount = Number(bundle.referencias?.length || 0);
            setOfflineFaceStatus(
                'ready',
                `Pronto até ${new Date(bundle.expira_em).toLocaleString('pt-BR')}.`,
                referenceCount
            );
            // O bundle existe agora: pre-baixa os modelos ONNX (barra de
            // progresso) para o reconhecimento offline funcionar sem internet.
            if (serverAvailable()) {
                void window.KioskOfflineFace.readiness(getDevice(), true).catch(() => null);
            }
            void logKioskEvent('pacote_facial_atualizado', {
                referencias: referenceCount,
                expira_em: bundle.expira_em || '',
                provision_id: bundle.provision_id || ''
            });
            return {
                ready: true,
                updatedFromServer: true,
                bundle,
                message: 'Consulta de cadastros faciais concluida.'
            };
        })
        .catch(error => {
            if (provisionContext.cancelled) {
                return {ready: false, cancelled: true, message: 'Atualizacao facial cancelada.'};
            }
            if (!background) {
                setOfflineFaceStatus('error', error.message || 'Contingência facial indisponível.');
            }
            return {ready: false, message: error.message || 'Contingência facial indisponível.'};
        });
    const trackedProvisioning = provisioning.finally(() => {
        if (offlineProvisionInFlight === trackedProvisioning) {
            offlineProvisionInFlight = null;
            if (offlineProvisionContext === provisionContext) {
                offlineProvisionContext = null;
            }
        }
    });
    offlineProvisionInFlight = trackedProvisioning;
    return trackedProvisioning;
}

async function ensureOfflineModelsReady() {
    // Offline models apenas para quiosques fixos (APKs), não para PWA/Portal
    if (!window.KioskOfflineFace || !serverAvailable()) return false;
    const device = getDevice();
    if (!device?.dispositivo?.modo_kiosk) return false;
    try {
        const ready = await window.KioskOfflineFace.readiness(device, true);
        if (ready.ready) {
            void logKioskEvent('modelos_offline_prontos', {referencias: Number(ready.bundle?.referencias?.length || 0)});
        }
        return Boolean(ready.ready);
    } catch (error) {
        void logKioskEvent(
            'modelos_offline_falharam',
            {erro: String(error?.message || '').slice(0, 300)},
            {nivel: 'warning'}
        ).then(scheduleDiagnosticUpload);
        return false;
    }
}

async function prepareOfflineFace() {
    const device = getDevice();
    // Offline facial disponível SOMENTE para quiosques fixos (APKs), não para PWA/Portal
    if (!device?.dispositivo?.modo_kiosk) {
        setOfflineFaceStatus();
        return {ready: false, message: 'Offline facial disponível somente no quiosque fixo.'};
    }
    if (!window.KioskOfflineFace) {
        setOfflineFaceStatus('error', 'Motor seguro do quiosque não foi carregado.');
        return {ready: false, message: 'Motor seguro do quiosque não foi carregado.'};
    }
    const local = await window.KioskOfflineFace.readiness(device, false);
    if (local.ready) {
        setOfflineFaceStatus(
            'ready',
            local.message,
            local.bundle?.referencias?.length
        );
        // O pacote local continua atendendo imediatamente. Havendo servidor,
        // consulte em segundo plano para trazer cadastros faciais novos sem
        // interromper a contingência local — e garanta os modelos ONNX no cache.
        if (serverAvailable() && !manualOfflineRefreshInFlight) {
            void startOfflineFaceProvision(device, {background: true});
            void ensureOfflineModelsReady();
        }
        return local;
    }
    if (!serverAvailable()) {
        if (!local.ready) setOfflineFaceStatus('error', local.message);
        return local;
    }
    if (manualOfflineRefreshInFlight) {
        return manualOfflineRefreshInFlight.catch(() => local);
    }
    return startOfflineFaceProvision(device);
}

async function refreshOfflineFacesManually(operationId) {
    const device = getDevice();
    if (!device?.dispositivo?.modo_kiosk) {
        throw new Error('Nao e um quiosque fixo.');
    }
    if (!window.KioskOfflineFace) {
        throw new Error('Motor seguro do quiosque nao foi carregado.');
    }

    if (!offlineProvisionInFlight && !serverAvailable()) {
        throw new Error('Nenhum servidor configurado esta disponivel para consultar os cadastros faciais.');
    }
    setOfflineFaceStatus('loading', 'Consultando cadastros faciais no servidor...');
    // Uma consulta automatica ja aceita pelo servidor e a mesma atualizacao
    // solicitada manualmente. Compartilhe-a para nao iniciar um segundo POST.
    const result = await startOfflineFaceProvision(device, {manualOperationId: operationId});
    if (!result.ready) {
        throw new Error(result.message || 'Nao foi possivel consultar os cadastros faciais.');
    }
    if (!result.updatedFromServer) {
        throw new Error('O servidor nao confirmou a consulta dos cadastros faciais.');
    }
    const total = Number(result.bundle?.referencias?.length || 0);
    const message = total > 0
        ? `Consulta concluida: ${total} cadastro(s) facial(is) disponivel(is) neste aparelho.`
        : 'Consulta concluida: nenhum cadastro facial disponivel para este aparelho.';
    setTerminalFeedback(message);
    return {...result, message, total};
}

window.KioskRefreshOfflineFaces = operationId => {
    const acceptedOperationId = Number(operationId);
    if (!Number.isSafeInteger(acceptedOperationId) || acceptedOperationId <= 0) {
        return Promise.reject(new Error('Identificador da atualizacao facial invalido.'));
    }
    attachManualFaceRefreshOperation(offlineProvisionContext, acceptedOperationId);
    if (!manualOfflineRefreshInFlight) {
        const refresh = refreshOfflineFacesManually(acceptedOperationId);
        const trackedRefresh = refresh.finally(() => {
            if (manualOfflineRefreshInFlight === trackedRefresh) {
                manualOfflineRefreshInFlight = null;
            }
        });
        manualOfflineRefreshInFlight = trackedRefresh;
    }
    // Cada invocacao recebe seu proprio envelope. Uma nova tentativa nativa
    // pode compartilhar o POST ainda ativo, mas nunca recebe o ID da anterior.
    const acceptedRefresh = manualOfflineRefreshInFlight;
    return acceptedRefresh.then(result => ({
        ...result,
        operation_id: acceptedOperationId
    })).finally(() => {
        offlineProvisionContext?.manualOperationIds.delete(acceptedOperationId);
    });
};

window.KioskCancelOfflineFaceRefresh = operationId => {
    const cancelledOperationId = Number(operationId);
    if (!Number.isSafeInteger(cancelledOperationId) || cancelledOperationId <= 0) return false;
    const context = offlineProvisionContext;
    const removed = Boolean(context?.manualOperationIds.delete(cancelledOperationId));
    if (
        removed
        && context
        && !context.allowBackgroundCommit
        && context.manualOperationIds.size === 0
    ) {
        context.cancelled = true;
        if (offlineProvisionContext === context) {
            offlineProvisionContext = null;
            offlineProvisionInFlight = null;
            manualOfflineRefreshInFlight = null;
        }
    }
    return removed;
};

window.addEventListener('kiosk-offline-status', event => {
    const detail = event.detail || {};
    setOfflineFaceStatus(
        detail.state,
        detail.message || '',
        detail.referenceCount
    );
    updateOfflineProgress(detail);
});

function updateOfflineProgress(detail) {
    const bar = document.getElementById('offline-progress');
    if (!bar) return;
    const pct = Number(detail?.progress);
    if (detail?.state === 'loading' && Number.isFinite(pct)) {
        bar.hidden = false;
        const fill = document.getElementById('offline-progress-bar');
        const label = document.getElementById('offline-progress-label');
        if (fill) fill.style.width = `${Math.round(pct * 100)}%`;
        if (label) label.textContent = `Baixando reconhecimento facial offline… ${Math.round(pct * 100)}%`;
    } else {
        bar.hidden = true;
    }
}

function setGpsStatus(label, state = '') {
    const pill = document.getElementById('gps-pill');
    pill.textContent = label;
    pill.classList.toggle('online', state === 'ok');
    pill.classList.toggle('offline', state === 'error');
}

function updateGpsMap(localizacao) {
    const latitude = Number(localizacao?.latitude);
    const longitude = Number(localizacao?.longitude);
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return;

    const coordinates = `${latitude.toFixed(6)},${longitude.toFixed(6)}`;
    const encodedCoordinates = encodeURIComponent(coordinates);
    const frame = document.getElementById('tablet-gps-map-frame');
    const placeholder = document.getElementById('tablet-gps-map-placeholder');
    const link = document.getElementById('tablet-gps-map-link');

    const standaloneShell = Boolean(window.KioskNative?.isStandaloneShell?.());
    if (frame.dataset.locationKey !== coordinates) {
        frame.src = `https://maps.google.com/maps?q=${encodedCoordinates}&z=18&t=k&output=embed`;
        frame.dataset.locationKey = coordinates;
    }
    frame.hidden = false;
    placeholder.hidden = true;
    link.href = `https://www.google.com/maps/search/?api=1&query=${encodedCoordinates}`;
    link.hidden = standaloneShell;
}

async function refreshGpsCoordinates() {
    setTerminalFeedback(isFixedGpsMode() ? 'Definindo localização fixa...' : 'Atualizando GPS...');
    const localizacao = await capturePunchLocation();
    if (localizacao.localizacao_status === 'obtida') {
        lastPunchLocation = localizacao;
        const precision = Math.max(1, Math.round(localizacao.precisao_metros));
        const portalLeaseMinutes = portalGpsLeaseMinutes(localizacao);
        setGpsStatus(
            portalLeaseMinutes
                ? `GPS compartilhado · ${portalLeaseMinutes} min`
                : `GPS pronto: ±${precision} m`,
            'ok'
        );
        setTerminalFeedback(
            isFixedGpsMode()
                ? `Localização fixa salva com precisão ±${precision} m. As próximas batidas reutilizarão este ponto.`
                : portalLeaseMinutes
                    ? `Localização da obra pronta neste aparelho por mais ${portalLeaseMinutes} minuto(s), para as próximas batidas do grupo.`
                : `GPS atualizado com precisão ±${precision} m. Agora pode bater o ponto.`,
            ''
        );
    } else {
        setTerminalFeedback(localizacao.localizacao_erro || 'Não foi possível atualizar o GPS.', 'warning');
    }
}

function geolocationFailure(error) {
    const code = Number(error?.code || 0);
    if (code === 1) {
        return {
            localizacao_status: 'permissao_negada',
            localizacao_erro: 'Permissao de localizacao negada.'
        };
    }
    if (code === 2) {
        return {
            localizacao_status: 'indisponivel',
            localizacao_erro: 'Localizacao indisponivel no aparelho.'
        };
    }
    if (code === 3) {
        return {
            localizacao_status: 'timeout',
            localizacao_erro: 'Tempo esgotado ao obter localizacao.'
        };
    }
    return {
        localizacao_status: 'erro',
        localizacao_erro: error?.message || 'Falha ao obter localizacao.'
    };
}

function normalizeGeoPosition(position) {
    return {
        latitude: Number(position.coords.latitude),
        longitude: Number(position.coords.longitude),
        precisao_metros: Number(position.coords.accuracy || 0),
        localizacao_status: 'obtida',
        localizacao_capturada_em: new Date(position.timestamp || Date.now()).toISOString(),
        localizacao_erro: ''
    };
}

function clearPortalGpsLease() {
    try {
        sessionStorage.removeItem(PORTAL_GPS_LEASE_KEY);
    } catch (_error) {
        // O navegador pode bloquear storage; nesse caso o GPS segue por batida.
    }
}

function readPortalGpsLease() {
    if (!PORTAL_PONTO_MODE) return null;
    try {
        const lease = JSON.parse(sessionStorage.getItem(PORTAL_GPS_LEASE_KEY) || 'null');
        const expiresAt = Date.parse(lease?.expira_em || '');
        const capturedAt = Date.parse(lease?.localizacao_capturada_em || '');
        const latitude = Number(lease?.latitude);
        const longitude = Number(lease?.longitude);
        if (!Number.isFinite(expiresAt) || expiresAt <= Date.now()
            || !Number.isFinite(capturedAt) || capturedAt > Date.now() + 60_000
            || !Number.isFinite(latitude) || !Number.isFinite(longitude)) {
            clearPortalGpsLease();
            return null;
        }
        return {
            latitude,
            longitude,
            precisao_metros: Number(lease.precisao_metros || 0),
            localizacao_status: 'obtida',
            localizacao_capturada_em: new Date(capturedAt).toISOString(),
            localizacao_erro: '',
            localizacao_origem: 'portal_compartilhada_10m',
            localizacao_lease_expira_em: new Date(expiresAt).toISOString()
        };
    } catch (_error) {
        clearPortalGpsLease();
        return null;
    }
}

function savePortalGpsLease(localizacao) {
    if (!PORTAL_PONTO_MODE || localizacao?.localizacao_status !== 'obtida') return localizacao;
    const capturedAt = Date.parse(localizacao.localizacao_capturada_em || '') || Date.now();
    const expiresAt = Math.min(Date.now(), capturedAt) + PORTAL_GPS_LEASE_MS;
    const lease = {
        latitude: Number(localizacao.latitude),
        longitude: Number(localizacao.longitude),
        precisao_metros: Number(localizacao.precisao_metros || 0),
        localizacao_capturada_em: new Date(capturedAt).toISOString(),
        expira_em: new Date(expiresAt).toISOString()
    };
    try {
        sessionStorage.setItem(PORTAL_GPS_LEASE_KEY, JSON.stringify(lease));
    } catch (_error) {
        return localizacao;
    }
    return {
        ...localizacao,
        localizacao_origem: 'portal_capturada_lease_10m',
        localizacao_lease_expira_em: lease.expira_em
    };
}

function portalGpsLeaseMinutes(localizacao) {
    const expiresAt = Date.parse(localizacao?.localizacao_lease_expira_em || '');
    if (!Number.isFinite(expiresAt)) return 0;
    return Math.max(1, Math.ceil((expiresAt - Date.now()) / 60_000));
}

function getBestHighAccuracyPosition() {
    return new Promise(resolve => {
        let bestPosition = null;
        let resolved = false;
        let fallbackTimer = null;
        let maxTimer = null;
        let watchId = null;

        const finish = (result) => {
            if (resolved) return;
            resolved = true;
            if (watchId !== null) navigator.geolocation.clearWatch(watchId);
            clearTimeout(fallbackTimer);
            clearTimeout(maxTimer);
            resolve(result);
        };

        const rememberBest = (position) => {
            if (!bestPosition || Number(position.coords.accuracy || Infinity) < Number(bestPosition.coords.accuracy || Infinity)) {
                bestPosition = position;
                const accuracy = Math.round(Number(position.coords.accuracy || 0));
                setGpsStatus(`Buscando GPS de alta precisão · melhor ±${accuracy} m`);
            }
            if (Number(position.coords.accuracy || Infinity) <= GPS_TARGET_ACCURACY_METERS) {
                finish({position});
            }
        };

        fallbackTimer = setTimeout(() => {
            if (bestPosition) finish({position: bestPosition});
        }, GPS_FALLBACK_WAIT_MS);

        maxTimer = setTimeout(() => {
            finish(bestPosition
                ? {position: bestPosition}
                : {error: {code: 3, message: 'Tempo esgotado ao obter localizacao de alta precisao.'}});
        }, GPS_MAX_WAIT_MS);

        try {
            watchId = navigator.geolocation.watchPosition(
                rememberBest,
                error => finish({error}),
                {
                    enableHighAccuracy: true,
                    timeout: GPS_MAX_WAIT_MS,
                    maximumAge: 0
                }
            );
        } catch (error) {
            finish({error});
        }
    });
}

async function capturePunchLocation() {
    const localizacaoFixa = getSavedFixedLocation();
    if (localizacaoFixa) {
        setGpsStatus('GPS fixo salvo', 'ok');
        updateGpsMap(localizacaoFixa);
        return localizacaoFixa;
    }
    const portalLease = readPortalGpsLease();
    if (portalLease) {
        const remaining = portalGpsLeaseMinutes(portalLease);
        setGpsStatus(`GPS compartilhado · ${remaining} min`, 'ok');
        setTerminalFeedback(
            `Localizacao da obra reutilizada neste aparelho. Valida por mais ${remaining} minuto(s).`
        );
        updateGpsMap(portalLease);
        return portalLease;
    }
    setGpsStatus('Obtendo GPS...');
    if (!window.isSecureContext && !['localhost', '127.0.0.1'].includes(window.location.hostname)) {
        const result = {
            localizacao_status: 'contexto_inseguro',
            localizacao_erro: 'GPS exige acesso HTTPS no celular.'
        };
        setGpsStatus('GPS exige HTTPS', 'error');
        return result;
    }
    if (!navigator.geolocation) {
        const result = {
            localizacao_status: 'indisponivel',
            localizacao_erro: 'Geolocalizacao nao suportada pelo navegador.'
        };
        setGpsStatus('GPS indisponível', 'error');
        return result;
    }

    if (navigator.permissions && navigator.permissions.query) {
        try {
            const status = await navigator.permissions.query({name: 'geolocation'});
            if (status.state === 'denied') {
                setGpsStatus('GPS negado', 'error');
                return {
                    localizacao_status: 'permissao_negada',
                    localizacao_erro: 'Permissao de localizacao negada.'
                };
            }
        } catch (ignore) {
            // permissions API não disponível / não suportada
        }
    }

    const best = await getBestHighAccuracyPosition();
    if (best.position) {
        let result = normalizeGeoPosition(best.position);
        result = savePortalGpsLease(result);
        const accuracy = Math.round(result.precisao_metros);
        if (isFixedGpsMode()) cacheFixedLocation(result);
        setGpsStatus(
            PORTAL_PONTO_MODE
                ? `GPS da obra · 10 min · ±${accuracy} m`
                : `GPS alta precisão · ±${accuracy} m`,
            'ok'
        );
        updateGpsMap(result);
        return result;
    }
    const result = geolocationFailure(best.error);
    setGpsStatus(result.localizacao_erro || 'GPS não autorizado', 'error');
    return result;
}

async function ensureLocationBeforeCamera() {
    setTerminalFeedback('Atualizando GPS antes da foto...');
    const localizacao = await capturePunchLocation();
    if (localizacao.localizacao_status !== 'obtida') {
        showFailure(
            `Atualize a localização do dispositivo antes de capturar a foto. ${localizacao.localizacao_erro || ''}`.trim(),
            'GPS OBRIGATÓRIO',
            false
        );
        return false;
    }
    lastPunchLocation = localizacao;
    if (!validateObraLocalRequirement(localizacao)) {
        return false;
    }
    return true;
}

function clearLastPunchLocation() {
    lastPunchLocation = null;
}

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
        : 'Atualize o GPS para exibir sua posição no Google Maps.';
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

function getQueue() {
    try {
        return JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]');
    } catch {
        return [];
    }
}

function setQueue(items) {
    localStorage.setItem(QUEUE_KEY, JSON.stringify(items));
}

function openTabletDb() {
    return new Promise((resolve, reject) => {
        if (!('indexedDB' in window)) {
            reject(new Error('IndexedDB indisponivel.'));
            return;
        }
        const request = indexedDB.open(TABLET_DB_NAME, TABLET_DB_VERSION);
        request.onupgradeneeded = () => {
            const db = request.result;
            if (!db.objectStoreNames.contains(QUEUE_STORE)) {
                db.createObjectStore(QUEUE_STORE, {keyPath: 'uuid_batida'});
            }
            if (!db.objectStoreNames.contains(KIOSK_KEY_STORE)) {
                db.createObjectStore(KIOSK_KEY_STORE, {keyPath: 'id'});
            }
            if (!db.objectStoreNames.contains(KIOSK_SECURE_STORE)) {
                db.createObjectStore(KIOSK_SECURE_STORE, {keyPath: 'id'});
            }
            if (!db.objectStoreNames.contains(DIAGNOSTIC_STORE)) {
                const store = db.createObjectStore(DIAGNOSTIC_STORE, {keyPath: 'evento_id'});
                store.createIndex('criado_em', 'criado_em', {unique: false});
            }
        };
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error || new Error('Erro ao abrir IndexedDB.'));
    });
}

async function withTabletStore(storeName, mode, callback) {
    const db = await openTabletDb();
    try {
        return await new Promise((resolve, reject) => {
            const tx = db.transaction(storeName, mode);
            const store = tx.objectStore(storeName);
            const result = callback(store);
            tx.oncomplete = () => resolve(result);
            tx.onerror = () => reject(tx.error || new Error('Erro na fila offline.'));
            tx.onabort = () => reject(tx.error || new Error('Operacao da fila offline cancelada.'));
        });
    } finally {
        db.close();
    }
}

async function withQueueStore(mode, callback) {
    return withTabletStore(QUEUE_STORE, mode, callback);
}

async function tabletStoreRecord(storeName, id) {
    return withTabletStore(storeName, 'readonly', store => new Promise((resolve, reject) => {
        const request = store.get(id);
        request.onsuccess = () => resolve(request.result || null);
        request.onerror = () => reject(request.error || new Error('Erro ao ler armazenamento seguro.'));
    }));
}

function bytesToB64(bytes) {
    let binary = '';
    bytes.forEach(byte => { binary += String.fromCharCode(byte); });
    return btoa(binary);
}

function b64ToBytes(value) {
    const binary = atob(value);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
    return bytes;
}

async function deriveLegacyOfflineKey(deviceOverride = null) {
    const device = deviceOverride || getDevice() || {};
    if (!window.crypto?.subtle || !device.chave) return null;
    const encoder = new TextEncoder();
    const baseKey = await crypto.subtle.importKey(
        'raw',
        encoder.encode(device.chave),
        'PBKDF2',
        false,
        ['deriveKey']
    );
    return crypto.subtle.deriveKey(
        {
            name: 'PBKDF2',
            salt: encoder.encode(device.identificador_unico || 'tablet-piloto'),
            iterations: 120000,
            hash: 'SHA-256'
        },
        baseKey,
        {name: 'AES-GCM', length: 256},
        false,
        ['encrypt', 'decrypt']
    );
}

function tabletQueueAad(uuidBatida) {
    return new TextEncoder().encode(`tablet-queue-v2|${String(uuidBatida || '')}`);
}

function validStableQueueKey(key) {
    return Boolean(
        key
        && key.type === 'secret'
        && key.algorithm?.name === 'AES-GCM'
        && key.extractable === false
        && Array.isArray(key.usages)
        && key.usages.includes('encrypt')
        && key.usages.includes('decrypt')
    );
}

async function queueContainsV2Records() {
    const records = await withQueueStore('readonly', store => new Promise((resolve, reject) => {
        const request = store.getAll();
        request.onsuccess = () => resolve(request.result || []);
        request.onerror = () => reject(request.error || new Error('Erro ao conferir fila segura.'));
    }));
    return records.some(record => record?.encrypted === TABLET_QUEUE_ENCRYPTION_V2);
}

async function loadOrCreateStableQueueKey(options = {}) {
    const existing = await tabletStoreRecord(KIOSK_KEY_STORE, TABLET_QUEUE_KEY_ID);
    if (validStableQueueKey(existing?.aesKey)) return existing.aesKey;
    if (existing || await queueContainsV2Records()) {
        throw new Error('Chave estavel da fila ausente ou invalida. Preserve os dados e procure o RH.');
    }
    if (options.create === false) {
        throw new Error('Chave estavel da fila ainda nao foi criada.');
    }
    if (!window.crypto?.subtle) throw new Error('Criptografia segura indisponivel neste aparelho.');
    const aesKey = await crypto.subtle.generateKey(
        {name: 'AES-GCM', length: 256},
        false,
        ['encrypt', 'decrypt']
    );
    await withTabletStore(KIOSK_KEY_STORE, 'readwrite', store => store.put({
        id: TABLET_QUEUE_KEY_ID,
        aesKey,
        criado_em: new Date().toISOString()
    }));
    const persisted = await tabletStoreRecord(KIOSK_KEY_STORE, TABLET_QUEUE_KEY_ID);
    if (!validStableQueueKey(persisted?.aesKey)) {
        throw new Error('O aparelho nao preservou a chave estavel da fila.');
    }
    return persisted.aesKey;
}

function stableQueueKey(options = {}) {
    if (stableQueueKeyInFlight) return stableQueueKeyInFlight;
    const operation = loadOrCreateStableQueueKey(options);
    const tracked = operation.finally(() => {
        if (stableQueueKeyInFlight === tracked) stableQueueKeyInFlight = null;
    });
    stableQueueKeyInFlight = tracked;
    return tracked;
}

async function encryptTabletQueuePayload(payload, keyOverride = null) {
    if (!payload?.uuid_batida) throw new Error('Batida local sem identificador seguro.');
    const key = keyOverride || await stableQueueKey();
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const encoded = new TextEncoder().encode(JSON.stringify(payload));
    const cipher = await crypto.subtle.encrypt(
        {name: 'AES-GCM', iv, additionalData: tabletQueueAad(payload.uuid_batida), tagLength: 128},
        key,
        encoded
    );
    return {
        uuid_batida: payload.uuid_batida,
        created_at: new Date().toISOString(),
        encrypted: TABLET_QUEUE_ENCRYPTION_V2,
        iv: bytesToB64(iv),
        data: bytesToB64(new Uint8Array(cipher))
    };
}

async function decryptTabletQueueV2(record) {
    const key = await stableQueueKey({create: false});
    const plain = await crypto.subtle.decrypt(
        {
            name: 'AES-GCM',
            iv: b64ToBytes(record.iv),
            additionalData: tabletQueueAad(record.uuid_batida),
            tagLength: 128
        },
        key,
        b64ToBytes(record.data)
    );
    const payload = JSON.parse(new TextDecoder().decode(plain));
    if (String(payload?.uuid_batida || '') !== String(record.uuid_batida || '')) {
        throw new Error('UUID da fila segura ficou inconsistente.');
    }
    return payload;
}

async function encryptOfflinePayload(payload, deviceOverride = null) {
    const device = deviceOverride || getDevice();
    if (device?.dispositivo?.modo_kiosk) {
        if (!window.KioskOfflineFace) throw new Error('Motor seguro do quiosque indisponivel.');
        return window.KioskOfflineFace.encryptQueuePayload(payload, device);
    }
    return encryptTabletQueuePayload(payload);
}

async function decryptOfflineRecord(record, options = {}) {
    const device = options.device || getDevice();
    if (record?.encrypted === 'kiosk-aes-gcm-v1') {
        if (!device?.dispositivo?.modo_kiosk || !window.KioskOfflineFace) {
            throw new Error('Fila segura pertence a um quiosque facial autorizado.');
        }
        return window.KioskOfflineFace.decryptQueueRecord(record, device);
    }
    if (record?.encrypted === TABLET_QUEUE_ENCRYPTION_V2) {
        return decryptTabletQueueV2(record);
    }
    if (device?.dispositivo?.modo_kiosk && !options.allowLegacy) {
        throw new Error('Fila legada do quiosque deve ser migrada antes da contingencia facial.');
    }
    if (!record?.encrypted) return record;
    const key = await deriveLegacyOfflineKey(device);
    if (!key) throw new Error('Nao foi possivel descriptografar fila offline.');
    const plain = await crypto.subtle.decrypt(
        {name: 'AES-GCM', iv: b64ToBytes(record.iv)},
        key,
        b64ToBytes(record.data)
    );
    return JSON.parse(new TextDecoder().decode(plain));
}

async function addQueueRecord(payload) {
    const record = await encryptOfflinePayload(payload);
    if (!('indexedDB' in window)) {
        throw new Error('IndexedDB obrigatorio para preservar a fila cifrada.');
    }
    const expectedEncryption = isKioskDevice()
        ? 'kiosk-aes-gcm-v1'
        : TABLET_QUEUE_ENCRYPTION_V2;
    if (record?.encrypted !== expectedEncryption) {
        throw new Error('Fila cifrada obrigatoria indisponivel neste aparelho.');
    }
    await withQueueStore('readwrite', store => store.put(record));
    const persisted = await withQueueStore('readonly', store => new Promise((resolve, reject) => {
        const request = store.get(payload.uuid_batida);
        request.onsuccess = () => resolve(request.result || null);
        request.onerror = () => reject(request.error || new Error('Erro ao confirmar fila segura.'));
    }));
    if (!persisted || persisted.encrypted !== expectedEncryption) {
        throw new Error('O aparelho nao confirmou a gravacao offline. Tente novamente.');
    }
    const confirmed = await decryptOfflineRecord(persisted, {device: getDevice()});
    if (String(confirmed?.uuid_batida || '') !== String(payload.uuid_batida || '')) {
        throw new Error('A confirmacao da batida offline ficou inconsistente. Tente novamente.');
    }
}

async function migrateNonKioskQueueToV2(previousDevice) {
    if (previousDevice?.dispositivo?.modo_kiosk) {
        const kioskRecords = await loadQueueRecords();
        if (kioskRecords.length) {
            throw new Error(
                'O quiosque ainda possui batidas pendentes. Sincronize antes de trocar o pareamento.'
            );
        }
        return {migrated: 0};
    }
    const localRecords = getQueue();
    if (!('indexedDB' in window)) {
        if (localRecords.length) {
            throw new Error('Nao foi possivel migrar a fila antes de atualizar a credencial.');
        }
        return {migrated: 0};
    }
    const indexedRecords = await withQueueStore('readonly', store => new Promise((resolve, reject) => {
        const request = store.getAll();
        request.onsuccess = () => resolve(request.result || []);
        request.onerror = () => reject(request.error || new Error('Erro ao ler fila para migracao.'));
    }));
    const merged = new Map();
    [...localRecords, ...indexedRecords].forEach(record => {
        const recordUuid = String(record?.uuid_batida || '');
        if (recordUuid) merged.set(recordUuid, record);
    });
    const records = Array.from(merged.values());
    if (!records.length) {
        setQueue([]);
        return {migrated: 0};
    }
    if (!localRecords.length && records.every(
        record => record?.encrypted === TABLET_QUEUE_ENCRYPTION_V2
    )) {
        for (const record of records) await decryptTabletQueueV2(record);
        return {migrated: 0};
    }

    const key = await stableQueueKey();
    const migratedRecords = [];
    for (const record of records) {
        const payload = record?.encrypted === TABLET_QUEUE_ENCRYPTION_V2
            ? await decryptTabletQueueV2(record)
            : await decryptOfflineRecord(record, {device: previousDevice, allowLegacy: true});
        if (String(payload?.uuid_batida || '') !== String(record.uuid_batida || '')) {
            throw new Error('Fila antiga inconsistente; a credencial nao foi atualizada.');
        }
        migratedRecords.push(await encryptTabletQueuePayload(payload, key));
    }

    await withQueueStore('readwrite', store => {
        store.clear();
        migratedRecords.forEach(record => store.put(record));
    });
    for (const expected of migratedRecords) {
        const persisted = await withQueueStore('readonly', store => new Promise((resolve, reject) => {
            const request = store.get(expected.uuid_batida);
            request.onsuccess = () => resolve(request.result || null);
            request.onerror = () => reject(request.error || new Error('Erro ao reler fila migrada.'));
        }));
        if (persisted?.encrypted !== TABLET_QUEUE_ENCRYPTION_V2) {
            throw new Error('Migracao da fila nao foi confirmada; a credencial foi preservada.');
        }
        const confirmed = await decryptTabletQueueV2(persisted);
        if (String(confirmed?.uuid_batida || '') !== String(expected.uuid_batida || '')) {
            throw new Error('UUID da fila migrada nao foi confirmado.');
        }
    }
    setQueue([]);
    return {migrated: migratedRecords.length};
}

async function loadQueueRecords(options = {}) {
    if (isKioskDevice()) {
        if (!('indexedDB' in window)) throw new Error('IndexedDB obrigatorio no quiosque.');
        const indexedRecords = await withQueueStore('readonly', store => {
            const request = store.getAll();
            return new Promise((resolve, reject) => {
                request.onsuccess = () => resolve(request.result || []);
                request.onerror = () => reject(request.error || new Error('Erro ao ler fila segura.'));
            });
        });
        if (!options.includeLegacy) return indexedRecords;
        const merged = new Map();
        [...getQueue(), ...indexedRecords].forEach(record => {
            const key = record?.uuid_batida || `legado-${merged.size}`;
            merged.set(key, record);
        });
        return Array.from(merged.values());
    }
    if ('indexedDB' in window) {
        try {
            return await withQueueStore('readonly', store => {
                const request = store.getAll();
                return new Promise((resolve, reject) => {
                    request.onsuccess = () => resolve(request.result || []);
                    request.onerror = () => reject(request.error || new Error('Erro ao ler fila offline.'));
                });
            });
        } catch (error) {
            return getQueue();
        }
    }
    return getQueue();
}

function queueDateValue(value) {
    const timestamp = Date.parse(String(value || ''));
    return Number.isFinite(timestamp) ? timestamp : Number.MAX_SAFE_INTEGER;
}

async function orderedQueueEntries(records, device, allowLegacy) {
    const entries = await Promise.all(records.map(async record => {
        try {
            return {
                record,
                item: await decryptOfflineRecord(record, {device, allowLegacy}),
                decryptError: null
            };
        } catch (error) {
            return {record, item: null, decryptError: error};
        }
    }));
    return entries.sort((left, right) => {
        const leftLocal = queueDateValue(left.item?.data_hora_local);
        const rightLocal = queueDateValue(right.item?.data_hora_local);
        if (leftLocal !== rightLocal) return leftLocal - rightLocal;
        const leftCreated = queueDateValue(left.record?.created_at);
        const rightCreated = queueDateValue(right.record?.created_at);
        if (leftCreated !== rightCreated) return leftCreated - rightCreated;
        return String(left.record?.uuid_batida || '').localeCompare(String(right.record?.uuid_batida || ''));
    });
}

async function deleteQueueRecord(uuidBatida) {
    if ('indexedDB' in window) {
        await withQueueStore('readwrite', store => store.delete(uuidBatida));
    }
    setQueue(getQueue().filter(record => record?.uuid_batida !== uuidBatida));
}

async function updatePendingQueueStatus() {
    const records = await loadQueueRecords();
    const btn = document.getElementById('btn-sync-pendentes');
    const clearBtn = document.getElementById('btn-clear-pendentes');
    const queuePill = document.getElementById('queue-pill');
    const banner = document.getElementById('tablet-queue-banner');
    const total = records.length;
    lastKnownPendingCount = total;
    btn.hidden = total === 0;
    btn.disabled = Boolean(offlineSyncInFlight);
    btn.setAttribute('aria-busy', offlineSyncInFlight ? 'true' : 'false');
    clearBtn.hidden = total === 0;
    clearBtn.disabled = Boolean(offlineSyncInFlight);
    btn.textContent = total === 1
        ? 'Sincronizar 1 pendente'
        : `Sincronizar ${total} pendentes`;
    if (queuePill) {
        queuePill.textContent = total === 0
            ? 'Pendentes: 0'
            : (total === 1 ? 'Pendente: 1 batida' : `Pendentes: ${total} batidas`);
        queuePill.classList.toggle('queue-pending', total > 0);
        queuePill.title = total > 0
            ? 'Há batidas salvas neste aparelho aguardando sincronização com o servidor.'
            : 'Nenhuma batida offline pendente.';
    }
    if (banner) {
        if (total > 0) {
            if (syncFlowState !== 'enviando') {
                setSyncFlowState(serverAvailable() ? 'salvo_localmente' : 'aguardando_conexao', {pending: total});
            }
        } else if (!syncFlowState) {
            banner.textContent = '';
            banner.classList.remove('is-visible');
        }
    }
    void reportQueueMonitoringTransition(total);
    return total;
}

function scheduleDiagnosticUpload() {
    if (diagnosticUploadTimer || !serverAvailable()) return;
    diagnosticUploadTimer = setTimeout(() => {
        diagnosticUploadTimer = null;
        if (serverAvailable()) void uploadKioskDiagnostics().catch(() => null);
    }, 2000);
}

async function reportQueueMonitoringTransition(total) {
    const bucket = total > 0 ? 'pendente' : 'vazia';
    if (queueMonitoringBucket === null) {
        queueMonitoringBucket = bucket;
        if (!total) return;
    } else if (queueMonitoringBucket === bucket) {
        return;
    } else {
        queueMonitoringBucket = bucket;
    }
    await logKioskEvent(
        total > 0 ? 'fila_local_passou_a_pendente' : 'fila_local_totalmente_sincronizada',
        {total_pendente: total},
        {nivel: total > 0 ? 'warning' : 'info', fila_pendente: total}
    );
    scheduleDiagnosticUpload();
}

async function pruneQueueByRetention() {
    // Batidas offline nao sincronizadas dentro da janela de retencao (15 dias)
    // sao descartadas do aparelho: o horario oficial e sempre o do servidor e
    // um registro tao antigo sem entrega indica teste/abandono, nao falta.
    const cutoff = Date.now() - QUEUE_RETENTION_DAYS * 24 * 60 * 60 * 1000;
    let records = [];
    try {
        records = await loadQueueRecords();
    } catch (_error) {
        return 0;
    }
    let removed = 0;
    for (const record of records) {
        const createdAt = Date.parse(record?.created_at || '');
        if (Number.isFinite(createdAt) && createdAt < cutoff) {
            if (record?.uuid_batida) {
                await deleteQueueRecord(record.uuid_batida);
                void logKioskEvent(
                    'fila_batida_expirada_removida',
                    {retencao_dias: QUEUE_RETENTION_DAYS, created_at: record.created_at},
                    {uuid_batida: record.uuid_batida}
                );
                removed += 1;
            }
        }
    }
    return removed;
}

function reportPersistentQueueFailure(error, pending) {
    const now = Date.now();
    if (now - lastQueueFailureDiagnosticAt < QUEUE_DIAGNOSTIC_DEBOUNCE_MS) return;
    lastQueueFailureDiagnosticAt = now;
    void logKioskEvent(
        'fila_local_com_falha_persistente',
        {erro: error?.message || 'Envio ainda não concluído.'},
        {nivel: 'warning', fila_pendente: pending}
    ).then(scheduleDiagnosticUpload);
}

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

async function withDiagnosticStore(mode, callback) {
    const db = await openTabletDb();
    try {
        return await new Promise((resolve, reject) => {
            const tx = db.transaction(DIAGNOSTIC_STORE, mode);
            const store = tx.objectStore(DIAGNOSTIC_STORE);
            const result = callback(store);
            tx.oncomplete = () => resolve(result);
            tx.onerror = () => reject(tx.error || new Error('Erro no diagnóstico local.'));
        });
    } finally {
        db.close();
    }
}

function diagnosticConnectionMode() {
    try {
        return String(window.KioskNative?.connectionMode?.() || (navigator.onLine ? 'browser-online' : 'offline'));
    } catch (_error) {
        return navigator.onLine ? 'browser-online' : 'offline';
    }
}

function safeDiagnosticDetails(details = {}) {
    const safe = {};
    Object.entries(details || {}).forEach(([key, value]) => {
        if (['chave', 'foto_data_url', 'foto_movimento_data_url', 'offline_pacote'].includes(key)) return;
        if (value == null || ['string', 'number', 'boolean'].includes(typeof value)) {
            safe[key] = typeof value === 'string' ? value.slice(0, 1000) : value;
        }
    });
    return safe;
}

async function logKioskEvent(evento, detalhes = {}, options = {}) {
    if (!('indexedDB' in window)) return;
    try {
        let filaPendente = options.fila_pendente;
        if (filaPendente == null) {
            filaPendente = (await loadQueueRecords().catch(() => [])).length;
        }
        const record = {
            evento_id: uuid(),
            criado_em: new Date().toISOString(),
            app_versao: TERMINAL_APK_VERSION,
            nivel: String(options.nivel || 'info'),
            evento: String(evento || 'evento_desconhecido'),
            uuid_batida: String(options.uuid_batida || detalhes.uuid_batida || ''),
            fila_pendente: Number(filaPendente || 0),
            modo_conexao: diagnosticConnectionMode(),
            detalhes: safeDiagnosticDetails(detalhes)
        };
        await withDiagnosticStore('readwrite', store => store.put(record));
        const records = await withDiagnosticStore('readonly', store => {
            const request = store.getAll();
            return new Promise((resolve, reject) => {
                request.onsuccess = () => resolve(request.result || []);
                request.onerror = () => reject(request.error || new Error('Erro ao ler diagnóstico local.'));
            });
        });
        if (records.length > DIAGNOSTIC_MAX_RECORDS) {
            const excess = records
                .sort((a, b) => String(a.criado_em).localeCompare(String(b.criado_em)))
                .slice(0, records.length - DIAGNOSTIC_MAX_RECORDS);
            await withDiagnosticStore('readwrite', store => {
                excess.forEach(item => store.delete(item.evento_id));
            });
        }
    } catch (_error) {
        // Diagnóstico nunca pode interromper uma batida.
    }
}

async function uploadKioskDiagnostics() {
    const device = getDevice();
    if (!device || !serverAvailable() || !('indexedDB' in window)) return {sent: 0};
    const records = await withDiagnosticStore('readonly', store => {
        const request = store.getAll();
        return new Promise((resolve, reject) => {
            request.onsuccess = () => resolve((request.result || []).slice(0, 100));
            request.onerror = () => reject(request.error || new Error('Erro ao ler diagnóstico local.'));
        });
    });
    if (!records.length) return {sent: 0};
    const data = await fetch(PORTAL_PONTO_MODE ? pontoApiPath('diagnosticos') : '/api/v1/dispositivos/diagnosticos', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
            identificador_unico: device.identificador_unico,
            chave: device.chave,
            eventos: records
        })
    }).then(readJson);
    const acceptedIds = new Set(data.evento_ids || []);
    if (acceptedIds.size) {
        await withDiagnosticStore('readwrite', store => {
            acceptedIds.forEach(eventId => store.delete(eventId));
        });
    }
    return {sent: acceptedIds.size};
}

function updateDeviceLabel() {
    const device = getDevice();
    document.getElementById('terminal-device').textContent = PORTAL_PONTO_MODE
        ? (device ? 'Portal autorizado para batidas' : 'Portal aguardando autorização')
        : device
            ? `Tablet pareado: ${device.dispositivo?.nome || device.identificador_unico}`
            : 'Tablet não pareado';
    applyGpsPolicyUi();
    updateTerminalModeUi();
    setOfflineFaceStatus();
}

function setTerminalFeedback(message, type = '') {
    const feedback = document.getElementById('tablet-feedback');
    feedback.textContent = message;
    feedback.classList.toggle('warning', type === 'warning');
}

function friendlyEmployeeError(error, fallback = 'Não foi possível concluir agora. Tente novamente.') {
    if (PORTAL_PONTO_MODE && ([401, 403].includes(error?.status) || error?.code === 'csrf_invalido')) {
        return portalAccessMessage;
    }
    const message = String(error?.message || '').toLocaleLowerCase('pt-BR');
    if (
        error?.name === 'TimeoutError'
        || message.includes('tempo esgotado')
        || message.includes('failed to fetch')
        || message.includes('network')
        || message.includes('servidor')
        || message.includes('conexão')
        || message.includes('conexao')
    ) {
        return 'A conexão está instável. Se o ponto já foi salvo, o envio continuará automaticamente.';
    }
    return fallback;
}

function classifyOfflineFaceFailure(error) {
    const message = String(error?.message || '').toLocaleLowerCase('pt-BR');
    const entries = [
        ['modelos faciais offline ainda nao estao', 'modelos_offline_nao_cacheados', 'Abra "Bater ponto" com internet uma vez para preparar o reconhecimento offline neste aparelho.'],
        ['failed to fetch', 'modelos_offline_nao_cacheados', 'Abra "Bater ponto" com internet uma vez para preparar o reconhecimento offline neste aparelho.'],
        ['nenhum rosto detectado pelo yunet local', 'rosto_ausente', 'Nenhum rosto foi detectado. Enquadre apenas o seu rosto e tente novamente.'],
        ['apenas uma pessoa pode aparecer na camera', 'multiplos_rostos', 'Apenas uma pessoa pode aparecer na câmera. Tente novamente.'],
        ['aproxime o rosto da camera', 'rosto_pequeno', 'Aproxime o rosto da câmera e tente novamente.'],
        ['embedding sface local invalido', 'embedding_invalido', 'O reconhecimento local precisa ser preparado novamente. Reconecte o quiosque e atualize as faciais locais.'],
        ['olhe de frente para a camera', 'pose_inadequada', 'Olhe de frente para a câmera e tente novamente.'],
        ['imagem desfocada', 'imagem_desfocada', 'A imagem ficou desfocada. Limpe a câmera, mantenha-se imóvel e tente novamente.'],
        ['iluminacao inadequada', 'iluminacao_inadequada', 'A iluminação está inadequada. Ajuste a luz e tente novamente.'],
        ['rosto nao reconhecido no pacote offline', 'abaixo_limiar', 'Rosto não reconhecido. Posicione-se de frente, próximo à câmera, e tente novamente.'],
        ['reconhecimento facial ambiguo', 'ambiguidade', 'O reconhecimento ficou ambíguo. Aguarde conexão ou procure o responsável.'],
        ['pacote facial offline', 'pacote_indisponivel', 'O pacote facial local precisa ser preparado novamente. Reconecte o quiosque e atualize as faciais locais.'],
        ['modelos obrigatorios', 'motor_indisponivel', 'O reconhecimento local precisa ser preparado novamente. Reconecte o quiosque e atualize as faciais locais.'],
        ['falha ao baixar', 'modelo_nao_baixado', 'Os modelos faciais offline ainda não foram baixados. Abra "Bater ponto" com internet e espere a barra de progresso concluir.'],
        ['nao foi possivel', 'modelo_nao_baixado', 'Os modelos faciais offline ainda não foram baixados. Abra "Bater ponto" com internet e espere a barra de progresso concluir.'],
        ['onnx', 'motor_indisponivel', 'Reconhecimento local indisponível neste aparelho. Reabra "Bater ponto" com internet para preparar.'],
        ['ort ', 'motor_indisponivel', 'Reconhecimento local indisponível neste aparelho. Reabra "Bater ponto" com internet para preparar.']
    ];
    const matched = entries.find(([needle]) => message.includes(needle));
    return matched
        ? {motivo: matched[1], mensagem: matched[2]}
        : {motivo: 'erro_local_desconhecido', mensagem: 'Não foi possível validar o rosto neste aparelho. Tente novamente.'};
}

function reportOfflineFaceFailure(error) {
    const failure = classifyOfflineFaceFailure(error);
    // A tela mostra sempre a mensagem genérica; o log recebe o motivo real
    // (categoria + mensagem técnica sanitizada) para diagnóstico no servidor.
    // Nunca imagem, vetor, referência, pontuação ou identificação do funcionário.
    void logKioskEvent(
        'reconhecimento_offline_rejeitado',
        {
            motivo: failure.motivo,
            origem: 'reconhecimento_offline',
            erro: String(error?.message || '').slice(0, 300)
        },
        {nivel: 'warning'}
    ).then(scheduleDiagnosticUpload);
    return failure.mensagem;
}

function setNoCameraTestVisible(visible) {
    const canShow = visible && !PORTAL_PONTO_MODE && !isMobileOrTablet();
    document.getElementById('btn-teste-sem-camera').hidden = !canShow;
    if (canShow) {
        document.getElementById('employee-select-wrap').hidden = false;
    }
}

function isMobileOrTablet() {
    const ua = navigator.userAgent || '';
    const ipadDesktopMode = navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1;
    return ipadDesktopMode || /Android|iPhone|iPad|iPod|Mobile|Tablet|Windows Phone/i.test(ua);
}

function isButtonOnlyMode() {
    return !PORTAL_PONTO_MODE && !isMobileOrTablet() && document.getElementById('button-only-mode').checked;
}

function applyDeviceModeRestrictions() {
    const modeRow = document.querySelector('.tablet-mode-row');
    const modeInput = document.getElementById('button-only-mode');
    const gpsInstruction = document.getElementById('tablet-gps-instruction');
    if (!PORTAL_PONTO_MODE && !isMobileOrTablet()) {
        modeRow.hidden = false;
        if (gpsInstruction) gpsInstruction.hidden = true;
        return;
    }
    modeInput.checked = false;
    modeRow.hidden = true;
    document.getElementById('btn-teste-sem-camera').hidden = true;
    if (gpsInstruction) gpsInstruction.hidden = false;
}

function updatePunchModeLabel() {
    applyDeviceModeRestrictions();
    document.getElementById('tablet-action-help').textContent = isButtonOnlyMode()
        ? 'Toque na digital para registrar o ponto'
        : 'Toque na digital para abrir a camera frontal';
    document.getElementById('employee-select-wrap').hidden = !isButtonOnlyMode();
    const gpsInstruction = document.getElementById('tablet-gps-instruction');
    if (gpsInstruction) {
        gpsInstruction.textContent = isButtonOnlyMode()
            ? (requiresObraLocalForExternalPunch()
                ? 'Modo botão externo: informe obra/local antes de registrar.'
                : 'Modo botão: GPS não é obrigatório para teste sem câmera.')
            : isFixedGpsMode()
                ? (getSavedFixedLocation()
                    ? 'Tablet fixo: a localização salva será usada nesta batida.'
                    : 'Tablet fixo: a primeira batida solicitará GPS para salvar este local.')
                : 'Atualize a localização do dispositivo antes de capturar a foto. GPS obrigatório para batidas mobile.';
    }
    if (!isButtonOnlyMode()) {
        setTerminalFeedback('Modo facial: a foto identifica o funcionário automaticamente.');
    } else {
        setTerminalFeedback('Modo botão: escolha o funcionário antes de registrar.');
    }
}

function currentFuncionario() {
    const fid = Number(document.getElementById('employee-select').value || 0);
    selectedFuncionario = funcionariosPiloto.find(item => Number(item.funcionario_id_sistema) === fid) || null;
    updatePunchCooldownUi();
    return selectedFuncionario;
}

function portalSelfFuncionario() {
    if (!PORTAL_PONTO_MODE) return null;
    try {
        const self = JSON.parse(localStorage.getItem(PORTAL_SELF_KEY) || 'null');
        const fid = Number(self?.funcionario_id_sistema || 0);
        if (!fid) return null;
        return funcionariosPiloto.find(item => Number(item.funcionario_id_sistema) === fid)
            || {funcionario_id_sistema: fid, nome: String(self?.nome || '')};
    } catch (error) {
        return null;
    }
}

async function handlePunchButton() {
    if (!portalAccessReady()) return;
    if (biometricEnrollmentInFlight) {
        setTerminalFeedback('Aguarde o teste e a atualizacao das faciais terminarem.');
        return;
    }
    if (punchInFlight) return;
    await enterTerminalMode();
    if (isButtonOnlyMode()) {
        await registerButtonOnlyPunch();
        return;
    }
    const hasLocation = await ensureLocationBeforeCamera();
    if (!hasLocation) return;
    await openFrontCamera();
}

function funcionarioId(funcionario) {
    return Number(funcionario?.funcionario_id_sistema || funcionario?.id || 0);
}

function cooldownStorageKey(funcionario) {
    const fid = funcionarioId(funcionario);
    return fid ? `tabletPilotoUltimaBatida:${fid}` : '';
}

function getPunchCooldownRemainingMs(funcionario) {
    const key = cooldownStorageKey(funcionario);
    if (!key) return 0;
    const last = Number(localStorage.getItem(key) || 0);
    if (!last) return 0;
    return Math.max(0, LOCAL_PUNCH_COOLDOWN_MS - (Date.now() - last));
}

function setPunchCooldown(funcionario) {
    const key = cooldownStorageKey(funcionario);
    if (!key) return;
    localStorage.setItem(key, String(Date.now()));
    updatePunchCooldownUi();
}

function formatCooldown(ms) {
    const totalSeconds = Math.ceil(ms / 1000);
    const minutes = Math.floor(totalSeconds / 60);
    const seconds = String(totalSeconds % 60).padStart(2, '0');
    return `${minutes}:${seconds}`;
}

function cooldownMessage(funcionario) {
    const remaining = getPunchCooldownRemainingMs(funcionario);
    if (!remaining) return '';
    return `Ponto já registrado. Aguarde ${formatCooldown(remaining)} ou dirija-se ao RH para informar o motivo de bater novamente.`;
}

function setPunchBusy(isBusy) {
    punchInFlight = isBusy;
    updatePunchCooldownUi();
}

function updatePunchCooldownUi() {
    const button = document.getElementById('btn-bater-ponto');
    const testButton = document.getElementById('btn-teste-sem-camera');
    const funcionario = isButtonOnlyMode() ? currentFuncionarioSilently() : null;
    const remaining = funcionario ? getPunchCooldownRemainingMs(funcionario) : 0;
    const portalBlocked = PORTAL_PONTO_MODE && !portalDeviceContext;
    const blocked = punchInFlight || remaining > 0 || portalBlocked;
    button.disabled = blocked;
    testButton.disabled = blocked;
    if (PORTAL_PONTO_MODE) document.getElementById('btn-capturar').disabled = blocked;
    if (portalBlocked) {
        button.setAttribute('aria-label', portalAccessMessage);
        return;
    }
    if (punchInFlight) {
        button.setAttribute('aria-label', 'Registrando ponto');
        return;
    }
    button.setAttribute('aria-label', remaining > 0 ? cooldownMessage(funcionario) : 'Bater ponto');
    if (remaining > 0) {
        setTerminalFeedback(cooldownMessage(funcionario), 'warning');
    }
}

function currentFuncionarioSilently() {
    const fid = Number(document.getElementById('employee-select').value || 0);
    return funcionariosPiloto.find(item => Number(item.funcionario_id_sistema) === fid) || null;
}

function setCameraTitle(title, subtitle = '') {
    const element = document.querySelector('.camera-title');
    element.textContent = '';
    element.append(document.createTextNode(title));
    if (subtitle) {
        element.append(document.createElement('br'));
        const detail = document.createElement('span');
        detail.className = 'text-secondary';
        detail.textContent = subtitle;
        element.append(detail);
    }
}

async function openFrontCamera(options = {}) {
    if (!portalAccessReady()) return;
    const preserveCapture = Boolean(options?.preserveCapture);
    if (!getDevice()) {
        showView('view-pairing');
        return;
    }
    if (!funcionariosPiloto.length) {
        document.getElementById('tablet-feedback').textContent = 'Nenhum funcionário autorizado.';
        return;
    }
    setNoCameraTestVisible(false);
    setTerminalFeedback('Abrindo camera frontal...');
    if (!preserveCapture) clearCapturedImage();
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        setTerminalFeedback(
            'Camera bloqueada neste endereco nao seguro. No PC, teste por http://127.0.0.1:5000/tablet/ponto ou use HTTPS no tablet.',
            'warning'
        );
        setNoCameraTestVisible(true);
        return;
    }
    showCamera();
    try {
        stopCamera();
        cameraStream = await navigator.mediaDevices.getUserMedia({
            audio: false,
            video: {
                facingMode: { ideal: 'user' },
                width: { ideal: 1280 },
                height: { ideal: 1920 }
            }
        });
        document.getElementById('camera-video').srcObject = cameraStream;
        if (!preserveCapture) setCameraTitle('Câmera frontal', 'Enquadre o rosto');
    } catch (error) {
        setTerminalFeedback('Nao foi possivel acessar a camera. Verifique permissao do navegador ou use HTTPS.', 'warning');
        setNoCameraTestVisible(true);
        showView('view-home');
    }
}

async function registerButtonOnlyPunch() {
    if (PORTAL_PONTO_MODE) return;
    const funcionario = currentFuncionario();
    if (!getDevice()) {
        showView('view-pairing');
        return;
    }
    if (!funcionario) {
        setTerminalFeedback('Selecione um funcionario autorizado.', 'warning');
        return;
    }
    setNoCameraTestVisible(false);
    setTerminalFeedback('Registrando ponto pelo botao...');
    const localCooldown = cooldownMessage(funcionario);
    if (localCooldown) {
        showPunchRejection(localCooldown);
        return;
    }
    setPunchBusy(true);
    try {
        const result = await registerPunch(funcionario, {
            aprovado: true,
            status: 'botao_sem_camera',
            confianca: 0,
            motivo: 'registro_manual_terminal'
        });
        if (result.modo === 'rejeitado') {
            showPunchRejection(result.mensagem);
            return;
        }
        const mensagem = result.modo === 'online'
            ? 'Batida registrada pelo botao e sincronizada.'
            : result.mensagem;
        showSuccess(funcionario, {
            ...result,
            mensagem
        });
    } catch (error) {
        setTerminalFeedback(friendlyEmployeeError(error, 'Não foi possível registrar pelo botão. Tente novamente.'), 'warning');
    } finally {
        setPunchBusy(false);
    }
}

async function registerNoCameraTest() {
    if (PORTAL_PONTO_MODE) return;
    const funcionario = currentFuncionario();
    if (!getDevice()) {
        showView('view-pairing');
        return;
    }
    if (!funcionario) {
        setTerminalFeedback('Selecione um funcionario autorizado.', 'warning');
        return;
    }
    const localCooldown = cooldownMessage(funcionario);
    if (localCooldown) {
        showPunchRejection(localCooldown);
        return;
    }
    setPunchBusy(true);
    try {
        const result = await registerPunch(funcionario, {
            aprovado: true,
            status: 'teste_sem_camera',
            confianca: 0,
            motivo: 'camera_indisponivel'
        });
        if (result.modo === 'rejeitado') {
            showPunchRejection(result.mensagem);
            return;
        }
        const mensagem = result.modo === 'online'
            ? 'Batida de teste registrada sem camera. Nao vale como reconhecimento facial.'
            : result.mensagem;
        showSuccess(funcionario, {
            ...result,
            mensagem
        });
    } catch (error) {
        setTerminalFeedback(friendlyEmployeeError(error, 'Não foi possível registrar o teste. Tente novamente.'), 'warning');
    } finally {
        setPunchBusy(false);
    }
}

function stopCamera() {
    if (!cameraStream) return;
    cameraStream.getTracks().forEach(track => track.stop());
    cameraStream = null;
}

function captureCurrentFrame() {
    const video = document.getElementById('camera-video');
    if (!video.videoWidth || !video.videoHeight) return '';
    const canvas = document.getElementById('capture-canvas');
    const scale = Math.min(
        1,
        MAX_CAPTURE_DIMENSION / Math.max(video.videoWidth, video.videoHeight)
    );
    canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
    canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
    const ctx = canvas.getContext('2d');
    ctx.translate(canvas.width, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL('image/jpeg', 0.86);
}

async function capturePhoto() {
    if (!portalAccessReady()) return;
    const imageData = captureCurrentFrame();
    if (!imageData) return;
    const thumb = document.getElementById('captured-thumb');
    thumb.src = imageData;
    thumb.hidden = false;
    stopCamera();
    capturedImageData = imageData;
    if (biometricEnrollmentFuncionario) {
        await saveKioskBiometricEnrollment(imageData);
        return;
    }
    activePunchAttempt = createPunchAttempt();
    setPunchBusy(true);
    try {
        await validateCapturedFace();
    } finally {
        setPunchBusy(false);
    }
}

window.KioskOpenBiometricEnrollment = async () => {
    if (biometricEnrollmentInFlight) {
        setTerminalFeedback('A validacao do cadastro facial ainda esta em andamento.');
        return false;
    }
    if (!window.KioskNative?.isStandaloneShell?.() || !isKioskDevice()) {
        setTerminalFeedback('Cadastro facial disponivel somente no Kiosque Fixo.', 'warning');
        return false;
    }
    const device = getDevice();
    if (!device?.identificador_unico || !device?.chave) {
        setTerminalFeedback('Conecte e pareie o Kiosque Fixo antes de cadastrar a facial.', 'warning');
        return false;
    }
    if (!serverAvailable()) {
        setTerminalFeedback('Conecte o Kiosque ao servidor para atualizar a lista de funcionarios.', 'warning');
        return false;
    }
    try {
        const roster = await fetch('/api/v1/dispositivos/funcionarios/terminal', {
            headers: {
                'X-Device-Id': device.identificador_unico,
                'X-Device-Credential': device.chave
            }
        }).then(readJson);
        device.funcionarios = roster.funcionarios || [];
        setDevice(device);
        populateFuncionarios(device.funcionarios);
    } catch (error) {
        setTerminalFeedback(`Nao foi possivel atualizar a lista de funcionarios: ${error.message || 'falha de conexao'}`, 'warning');
        return false;
    }
    if (!funcionariosPiloto.length) {
        setTerminalFeedback('Nenhum funcionario ativo autorizado foi retornado pelo servidor.', 'warning');
        return false;
    }
    const employee = await chooseBiometricEnrollmentFuncionario();
    if (!employee) return false;
    biometricEnrollmentFuncionario = employee;
    clearCapturedImage();
    await openFrontCamera();
    if (!cameraStream) biometricEnrollmentFuncionario = null;
    return Boolean(cameraStream);
};

function chooseBiometricEnrollmentFuncionario() {
    return new Promise(resolve => {
        const overlay = document.createElement('div');
        Object.assign(overlay.style, {
            position: 'fixed', inset: '0', zIndex: '10000', background: 'rgba(0,0,0,.82)',
            display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '20px'
        });
        const panel = document.createElement('div');
        Object.assign(panel.style, {
            width: 'min(100%, 460px)', background: '#202127', color: '#fff', borderRadius: '16px',
            padding: '22px', boxShadow: '0 10px 40px #000'
        });
        const title = document.createElement('h2');
        title.textContent = 'Cadastro facial';
        const help = document.createElement('p');
        help.textContent = 'Escolha o funcionario ativo autorizado para cadastrar ou recadastrar.';
        const select = document.createElement('select');
        select.className = 'tablet-select';
        select.style.width = '100%';
        funcionariosPiloto.forEach(employee => {
            const option = document.createElement('option');
            option.value = String(funcionarioId(employee));
            option.textContent = `${employee.nome} - ${employee.cargo || 'Sem cargo'}${employee.tem_biometria ? ' (recadastrar)' : ' (sem facial)'}`;
            select.append(option);
        });
        const warning = document.createElement('p');
        warning.style.color = '#ffd18a';
        const acknowledgeLabel = document.createElement('label');
        acknowledgeLabel.style.display = 'flex';
        acknowledgeLabel.style.gap = '10px';
        acknowledgeLabel.style.margin = '16px 0';
        const acknowledge = document.createElement('input');
        acknowledge.type = 'checkbox';
        const acknowledgeText = document.createElement('span');
        acknowledgeText.textContent = 'Confirmo a substituicao da foto biometrica atual.';
        acknowledgeLabel.append(acknowledge, acknowledgeText);
        const actions = document.createElement('div');
        Object.assign(actions.style, {display: 'flex', gap: '12px', justifyContent: 'flex-end'});
        const cancel = document.createElement('button');
        cancel.className = 'btn btn-outline-light';
        cancel.textContent = 'Cancelar';
        const proceed = document.createElement('button');
        proceed.className = 'btn btn-primary';
        proceed.textContent = 'Continuar para a camera';
        const selectedEmployee = () => funcionariosPiloto.find(item => funcionarioId(item) === Number(select.value));
        const update = () => {
            const item = selectedEmployee();
            const recapture = Boolean(item?.tem_biometria);
            warning.textContent = recapture
                ? `A foto biometrica atual de ${item.nome} sera substituida.`
                : `Uma nova foto biometrica sera cadastrada para ${item?.nome || 'o funcionario selecionado'}.`;
            acknowledgeLabel.hidden = !recapture;
            proceed.disabled = recapture && !acknowledge.checked;
        };
        select.addEventListener('change', update);
        acknowledge.addEventListener('change', update);
        actions.append(cancel, proceed);
        panel.append(title, help, select, warning, acknowledgeLabel, actions);
        overlay.append(panel);
        document.body.append(overlay);
        const finish = employee => { overlay.remove(); resolve(employee || null); };
        cancel.addEventListener('click', () => finish(null));
        proceed.addEventListener('click', () => finish(selectedEmployee()));
        update();
    });
}

async function saveKioskBiometricEnrollment(imageData) {
    if (biometricEnrollmentInFlight) return;
    biometricEnrollmentInFlight = true;
    const employee = biometricEnrollmentFuncionario;
    biometricEnrollmentFuncionario = null;
    const captureButton = document.getElementById('btn-capturar');
    captureButton.disabled = true;
    let enrollmentSaved = false;
    if (!employee || !serverAvailable()) {
        setTerminalFeedback('Sem conexao com o servidor. A foto nao foi cadastrada.', 'warning');
        biometricEnrollmentInFlight = false;
        captureButton.disabled = false;
        return;
    }
    setCameraTitle('Salvando cadastro facial', 'Aguarde a confirmacao do servidor');
    try {
        const device = getDevice();
        await fetch('/api/v1/dispositivos/biometrias/cadastro-quiosque', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                identificador_unico: device.identificador_unico,
                chave: device.chave,
                funcionario_id_sistema: employee.funcionario_id_sistema,
                foto_data_url: imageData
            })
        }).then(readJson);
        enrollmentSaved = true;
        setCameraTitle('Testando reconhecimento', 'Batida de teste sem lancamento no ponto oficial');
        const testUuid = globalThis.crypto?.randomUUID?.();
        if (!testUuid) throw new Error('Nao foi possivel iniciar o identificador do teste facial.');
        const recognitionEnvelope = await fetch('/api/v1/dispositivos/reconhecimento', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                identificador_unico: device.identificador_unico,
                chave: device.chave,
                foto_data_url: imageData,
                funcionario_id_sistema: employee.funcionario_id_sistema,
                uuid_batida: testUuid,
                data_hora_local: new Date().toISOString()
            })
        }).then(readJson);
        const recognition = recognitionEnvelope.resultado || recognitionEnvelope;
        if (recognition.aprovado !== true
            || Number(recognition.funcionario_id_sistema) !== funcionarioId(employee)) {
            throw new Error('O servidor nao confirmou o reconhecimento da foto de teste.');
        }
        employee.tem_biometria = 1;
        setTerminalFeedback(`Batida de teste confirmada para ${employee.nome}. Atualizando as referencias locais...`);
        stopCamera();
        showView('view-home');
        clearCapturedImage();
        if (typeof window.KioskNative?.refreshFacesAfterEnrollment === 'function') {
            window.KioskNative.refreshFacesAfterEnrollment();
        } else {
            setTerminalFeedback('Facial salva no servidor. Abra Configuracoes e toque em Atualizar faciais locais.', 'warning');
        }
    } catch (error) {
        biometricEnrollmentFuncionario = employee;
        setTerminalFeedback(enrollmentSaved
            ? `Facial salva, mas a batida de teste nao foi confirmada: ${error.message || 'tente novamente'}. As referencias locais ainda nao foram atualizadas.`
            : `Nao foi possivel salvar a facial: ${error.message || 'erro de conexao'}`, 'warning');
        setCameraTitle('Camera frontal', 'Enquadre o rosto e tente novamente');
    } finally {
        biometricEnrollmentInFlight = false;
        captureButton.disabled = false;
    }
}

const SYNC_FLOW_COPY = {
    salvo_localmente: 'Ponto salvo com segurança no aparelho.',
    enviando: 'Enviando ao servidor…',
    sincronizado: 'Ponto sincronizado com o servidor.',
    aguardando_conexao: 'Salvo com segurança — aguardando conexão.',
};

function setSyncFlowState(state, options = {}) {
    if (!Object.prototype.hasOwnProperty.call(SYNC_FLOW_COPY, state)) return;
    syncFlowState = state;
    const pending = Math.max(0, Number(options.pending || 0));
    const suffix = pending > 1 ? ` ${pending} batidas aguardando envio.`
        : pending === 1 ? ' 1 batida aguardando envio.' : '';
    const message = `${SYNC_FLOW_COPY[state]}${suffix}`;
    const banner = document.getElementById('tablet-queue-banner');
    if (banner) {
        banner.dataset.syncState = state;
        banner.textContent = message;
        banner.classList.toggle('is-visible', state !== 'sincronizado' || Boolean(options.keepVisible));
    }
    const successState = document.getElementById('success-sync-state');
    if (successState && document.getElementById('view-success')?.classList.contains('active')) {
        successState.dataset.syncState = state;
        successState.textContent = message;
        successState.hidden = false;
    }
}

async function detectFaceIfAvailable(imageData) {
    if (!('FaceDetector' in window)) {
        return {ok: true, status: 'indisponivel'};
    }
    try {
        const detector = new FaceDetector({fastMode: true, maxDetectedFaces: 1});
        const blob = await (await fetch(imageData)).blob();
        const bitmap = await createImageBitmap(blob);
        const faces = await detector.detect(bitmap);
        bitmap.close?.();
        return {ok: faces.length > 0, status: faces.length > 0 ? 'rosto_detectado' : 'sem_rosto'};
    } catch (error) {
        return {ok: true, status: 'erro_detector'};
    }
}

async function recognizeFace(funcionario) {
    if (!portalAccessReady()) throw new Error(portalAccessMessage);
    const device = getDevice();
    if (!serverAvailable()) {
        const error = new Error('Sem conexão com o servidor.');
        error.offlineFallback = true;
        throw error;
    }
    const attempt = ensurePunchAttempt();
    const body = {
        identificador_unico: device.identificador_unico,
        chave: device.chave,
        foto_data_url: capturedImageData,
        uuid_batida: attempt.uuid_batida,
        data_hora_local: attempt.data_hora_local
    };
    if (funcionario?.funcionario_id_sistema) {
        body.funcionario_id_sistema = funcionario.funcionario_id_sistema;
    }
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), ONLINE_RECOGNITION_TIMEOUT_MS);
    let data;
    try {
        data = await fetch(pontoApiPath('reconhecimento'), {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(body),
            signal: controller.signal
        }).then(readJson);
    } catch (error) {
        if (!error.status || error.status >= 500 || error.name === 'AbortError') {
            error.offlineFallback = true;
        }
        throw error;
    } finally {
        clearTimeout(timeout);
    }
    const result = data.resultado || {};
    if (
        String(result.uuid_batida || '') !== String(attempt.uuid_batida)
        || String(result.data_hora_local || '') !== String(attempt.data_hora_local)
    ) {
        throw new Error('O servidor nao confirmou o vinculo desta captura com a batida atual.');
    }
    if (result.servidor_hora) {
        localStorage.setItem(LAST_SERVER_TIME_KEY, result.servidor_hora);
    }
    return result;
}

function resolveRecognizedFuncionario(reconhecimento, fallbackFuncionario = null) {
    if (fallbackFuncionario) return fallbackFuncionario;
    const funcionario = reconhecimento?.funcionario || null;
    const fid = Number(
        funcionario?.funcionario_id_sistema
        || reconhecimento?.funcionario_id_sistema
        || 0
    );
    return funcionariosPiloto.find(item => Number(item.funcionario_id_sistema) === fid)
        || funcionario
        || null;
}

function clearCapturedImage() {
    capturedImageData = '';
    activePunchAttempt = null;
    confirmationPhotoGeneration += 1;
    const thumb = document.getElementById('captured-thumb');
    thumb.hidden = true;
    thumb.removeAttribute('src');
    const confirmationPhoto = document.getElementById('registered-photo');
    const confirmationFallback = document.getElementById('registered-photo-fallback');
    if (registeredPhotoObjectUrl) {
        URL.revokeObjectURL(registeredPhotoObjectUrl);
        registeredPhotoObjectUrl = '';
    }
    confirmationPhoto.hidden = true;
    confirmationPhoto.removeAttribute('src');
    confirmationPhoto.alt = 'Foto de confirmação do funcionário';
    confirmationFallback.hidden = false;
}

function canUseOfflineFaceFallback(error) {
    // Offline fallback apenas para quiosques fixos (APKs), não para Portal/PWA
    return Boolean(error?.offlineFallback && isKioskDevice() && isFixedGpsMode());
}

async function startOfflineFaceRecognition() {
    const device = getDevice();
    if (!window.KioskOfflineFace) {
        throw new Error('Contingência facial segura não foi carregada neste quiosque.');
    }
    const readiness = await window.KioskOfflineFace.readiness(device, true);
    if (!readiness.ready) {
        throw new Error(
            `${readiness.message || 'Reconhecimento facial local indisponível.'} Reconecte o quiosque para preparar o pacote local.`
        );
    }
    setTerminalFeedback('Validando o rosto neste aparelho.');
    await validateOfflineCapturedFace();
}

async function registerPortalOfflineCapturedFace() {
    const device = getDevice();
    const self = portalSelfFuncionario();
    if (!self) {
        clearCapturedImage();
        showFailure('Autorize este aparelho no Portal com internet uma vez para poder bater ponto offline.');
        return;
    }
    // Portal NÃO usa reconhecimento facial offline local - apenas enfileira a foto
    // para o servidor validar na sincronização. Isso evita baixar modelos ONNX no PWA.
    const reconhecimento = {
        status: 'pendente',
        confianca: 0,
        motivo: 'offline_foto_enviada_para_validacao_no_servidor',
        frontalDataUrl: capturedImageData
    };
    try {
        const result = await registerPunch(self, reconhecimento);
        if (result.modo === 'rejeitado') {
            clearCapturedImage();
            showPunchRejection(result.mensagem);
        } else {
            showSuccess(self, result);
        }
    } catch (error) {
        clearCapturedImage();
        showFailure(friendlyEmployeeError(error, 'Não foi possível salvar o ponto neste aparelho. Tente novamente.'));
    }
}

async function validateOfflineCapturedFace() {
    setCameraTitle('Validando no aparelho', 'Aguarde...');
    try {
        const device = getDevice();
        const reconhecimento = await window.KioskOfflineFace.recognizeOffline(
            capturedImageData,
            device
        );
        const funcionario = resolveRecognizedFuncionario(reconhecimento);
        if (!funcionario) {
            throw new Error('Funcionário não autorizado no pacote seguro deste quiosque.');
        }
        const result = await registerPunch(funcionario, reconhecimento);
        if (result.modo === 'rejeitado') {
            clearCapturedImage();
            showPunchRejection(result.mensagem);
        } else {
            showSuccess(funcionario, result);
        }
    } catch (error) {
        clearCapturedImage();
        showFailure(reportOfflineFaceFailure(error));
    } finally {
        setCameraTitle('Câmera frontal', 'Enquadre o rosto');
    }
}

async function validateCapturedFace() {
    showCamera();
    setCameraTitle('Validando rosto', 'Aguarde...');
    await new Promise(resolve => requestAnimationFrame(resolve));
    const funcionarioManual = isButtonOnlyMode() ? currentFuncionario() : null;
    const face = await detectFaceIfAvailable(capturedImageData);
    if (!face.ok) {
        clearCapturedImage();
        showFailure('Nenhum rosto foi detectado. Enquadre o rosto e tente novamente.');
        setCameraTitle('Câmera frontal', 'Enquadre o rosto');
        return;
    }
    // Portal offline: nao tenta o servidor. Salva a batida na fila cifrada com
    // a foto; na sincronizacao o servidor valida o rosto pela foto (mesma
    // prova do que o quiosque, que revalida a prova assinada no servidor).
    if (PORTAL_PONTO_MODE && !serverAvailable()) {
        await registerPortalOfflineCapturedFace();
        setCameraTitle('Câmera frontal', 'Enquadre o rosto');
        return;
    }
    try {
        if (isKioskDevice() && isFixedGpsMode()) {
            if (!window.KioskOfflineFace) {
                clearCapturedImage();
                showFailure('Reconhecimento facial local não foi carregado neste quiosque.');
                return;
            }
            let readiness = await window.KioskOfflineFace.readiness(getDevice(), true);
            if (!readiness.ready && serverAvailable()) {
                setTerminalFeedback('Preparando o reconhecimento facial neste aparelho.');
                readiness = await prepareOfflineFace();
            }
            if (readiness.ready) {
                await validateOfflineCapturedFace();
                return;
            }
            clearCapturedImage();
            showFailure(
                `${readiness.message || 'Reconhecimento facial local indisponível.'} Reconecte o quiosque para preparar o pacote local.`
            );
            return;
        }
        const reconhecimento = await recognizeFace(funcionarioManual);
        const funcionario = resolveRecognizedFuncionario(reconhecimento, funcionarioManual);
        if (!reconhecimento.aprovado) {
            clearCapturedImage();
            showFailure(facialFailureMessage(reconhecimento.motivo));
        } else if (!funcionario) {
            clearCapturedImage();
            showFailure('Funcionário não autorizado para este terminal. Dirija-se ao RH.');
        } else {
            const result = await registerPunch(funcionario, reconhecimento);
            if (result.modo === 'rejeitado') {
                clearCapturedImage();
                showPunchRejection(result.mensagem);
            } else {
                showSuccess(funcionario, result);
            }
        }
    } catch (error) {
        // Offline fallback apenas para quiosques fixos, não para Portal/PWA
        if (canUseOfflineFaceFallback(error)) {
            try {
                await startOfflineFaceRecognition();
                return;
            } catch (fallbackError) {
                clearCapturedImage();
                void logKioskEvent(
                    'reconhecimento_offline_fallback_falhou',
                    {erro: String(fallbackError?.message || '').slice(0, 300)},
                    {nivel: 'error'}
                ).then(scheduleDiagnosticUpload);
                showFailure(friendlyEmployeeError(fallbackError, 'Não foi possível validar o rosto neste aparelho. Tente novamente.'));
            }
        } else {
            clearCapturedImage();
            showFailure(friendlyEmployeeError(error, 'Não foi possível validar o rosto. Tente novamente.'));
        }
    }
    setCameraTitle('Câmera frontal', 'Enquadre o rosto');
}

async function saveSignedOfflinePunch(funcionario, reconhecimento, basePayload) {
    const device = getDevice();
    const portalOffline = PORTAL_PONTO_MODE && String(device?.identificador_unico || '').startsWith('portal-web-');
    if ((!isKioskDevice() && !portalOffline) || !window.KioskOfflineFace) {
        return {
            modo: 'rejeitado',
            mensagem: 'A contingência facial local está disponível somente no quiosque fixo ou no Portal autorizado.'
        };
    }
    const payload = {
        ...basePayload,
        validacao_status: 'aprovado_offline',
        confianca: reconhecimento.confianca ?? basePayload.confianca,
        reconhecimento_token: '',
        modo: 'offline',
        observacao: 'Reconhecimento facial local do quiosque fixo; prova revalidada no servidor.',
        foto_data_url: reconhecimento.frontalDataUrl
    };
    payload.offline_pacote = await window.KioskOfflineFace.buildSignedProof(
        device,
        reconhecimento,
        payload
    );
    await queuePunch(payload);
    setSyncFlowState(serverAvailable() ? 'salvo_localmente' : 'aguardando_conexao', {pending: 1});
    void updatePendingQueueStatus().catch(() => {
        setTerminalFeedback('Batida salva. O envio automático continuará em segundo plano.', 'warning');
    });
    setPunchCooldown(funcionario);
    void logKioskEvent(
        'batida_local_confirmada_no_aparelho',
        {mensagem: 'Registro cifrado relido e confirmado no IndexedDB.'},
        {uuid_batida: payload.uuid_batida}
    );
    schedulePendingQueueSync({resetBackoff: true});
    return {
        modo: 'salvo-localmente',
        uuid_batida: payload.uuid_batida,
        mensagem: 'Ponto salvo neste aparelho. O envio automático será retomado em poucos segundos.'
    };
}

function askExitConfirmation(message) {
    document.getElementById('confirm-exit-message').textContent = message;
    showView('view-confirm-exit');
    const noButton = document.getElementById('btn-confirm-exit-no');
    const yesButton = document.getElementById('btn-confirm-exit-yes');
    noButton.focus();
    return new Promise(resolve => {
        // Quiosque compartilhado: sem resposta, nada é registrado.
        const timer = setTimeout(() => answer(false), CONFIRM_EXIT_TIMEOUT_MS);
        const answer = value => {
            clearTimeout(timer);
            noButton.onclick = null;
            yesButton.onclick = null;
            resolve(value);
        };
        noButton.onclick = () => answer(false);
        yesButton.onclick = () => answer(true);
    });
}

async function registerPunch(funcionario, reconhecimento = {}) {
    if (pairingRefreshInFlight) await pairingRefreshInFlight;
    if (!portalAccessReady()) return {modo: 'rejeitado', mensagem: portalAccessMessage};
    const device = getDevice();
    const offlineFacial = reconhecimento.status === 'aprovado_offline';
    const attempt = ensurePunchAttempt();
    if (
        (reconhecimento.uuid_batida && String(reconhecimento.uuid_batida) !== attempt.uuid_batida)
        || (reconhecimento.data_hora_local
            && String(reconhecimento.data_hora_local) !== attempt.data_hora_local)
    ) {
        return {
            modo: 'rejeitado',
            mensagem: 'A captura facial nao pertence a esta tentativa de batida. Tire uma nova foto.'
        };
    }
    const localCooldown = cooldownMessage(funcionario);
    if (localCooldown) {
        return {modo: 'rejeitado', mensagem: localCooldown};
    }
    let localizacao = lastPunchLocation;
    if (!localizacao || localizacao.localizacao_status !== 'obtida') {
        localizacao = await capturePunchLocation();
    }
    if ((PORTAL_PONTO_MODE || isMobileOrTablet()) && localizacao.localizacao_status !== 'obtida') {
        return {
            modo: 'rejeitado',
            mensagem: 'Ative a localização do celular para registrar o ponto. O GPS é obrigatório na batida mobile.'
        };
    }
    if (!validateObraLocalRequirement(localizacao)) {
        return {
            modo: 'rejeitado',
            mensagem: 'Informe a obra/local antes de bater ponto fora do quiosque fixo.'
        };
    }
    const obraLocal = document.getElementById('obra-local').value.trim();
    const portalGpsLease = PORTAL_PONTO_MODE
        && ['portal_capturada_lease_10m', 'portal_compartilhada_10m'].includes(
            String(localizacao.localizacao_origem || '')
        );
    const payload = {
        identificador_unico: device.identificador_unico,
        chave: device.chave,
        uuid_batida: attempt.uuid_batida,
        funcionario_id_sistema: funcionario.funcionario_id_sistema,
        data_hora_local: attempt.data_hora_local,
        timezone_dispositivo: attempt.timezone_dispositivo,
        ultima_hora_servidor_conhecida: localStorage.getItem(LAST_SERVER_TIME_KEY) || '',
        tipo_sugerido: 'auto',
        validacao_status: reconhecimento.status || 'aprovado',
        confianca: reconhecimento.confianca ?? 0.92,
        reconhecimento_token: reconhecimento.reconhecimento_token || '',
        modo: offlineFacial || !serverAvailable() ? 'offline' : 'online',
        status_revisao: 'pendente',
        obra_local: obraLocal,
        observacao: offlineFacial
            ? 'Reconhecimento facial local do quiosque fixo, validado pela foto cadastrada.'
            : (serverAvailable() ? 'Batida mobile online.' : 'Batida mobile offline.'),
        geolocalizacao_justificativa: portalGpsLease
            ? `Localizacao da obra valida por 10 minutos neste aparelho; capturada em ${localizacao.localizacao_capturada_em}.`
            : isFixedGpsMode()
            ? 'Localização fixa do tablet reutilizada; sem rastreamento contínuo.'
            : requiresObraLocalForExternalPunch(localizacao)
                ? `Obra/local informado: ${obraLocal}.`
            : '',
        ...localizacao,
        // Portal offline: a foto segue cifrada na fila para o servidor validar
        // o rosto na sincronizacao (fluxo online do reconhecimento, atrasado).
        ...(PORTAL_PONTO_MODE && !serverAvailable() && capturedImageData
            ? {foto_data_url: capturedImageData}
            : {})
    };
    if (offlineFacial) {
        return saveSignedOfflinePunch(funcionario, reconhecimento, payload);
    }
    if (!serverAvailable()) {
        if (isKioskDevice() && !offlineFacial) {
            return {
                modo: 'rejeitado',
                mensagem: 'Sem internet, o quiosque aceita somente batida facial validada pela contingência segura.'
            };
        }
        await queuePunch(payload);
        setSyncFlowState('aguardando_conexao', {pending: 1});
        void updatePendingQueueStatus().catch(error => {
            setTerminalFeedback('Batida salva com segurança. O envio automático continuará em segundo plano.', 'warning');
        });
        setPunchCooldown(funcionario);
        await logKioskEvent(
            'batida_offline_confirmada_no_aparelho',
            {mensagem: 'Registro cifrado relido e confirmado no IndexedDB.'},
            {uuid_batida: payload.uuid_batida}
        );
        schedulePendingQueueSync({resetBackoff: true});
        return {
            modo: 'offline',
            uuid_batida: payload.uuid_batida,
            mensagem: 'Ponto salvo neste aparelho. O envio ao servidor ocorrerá em poucos segundos quando houver conexão.'
        };
    }
    try {
        setSyncFlowState('enviando');
        const sendPunch = extra => fetchSyncApi(pontoApiPath('batidas'), {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({...payload, ...extra})
        }).then(readJson);
        let data;
        try {
            // Página antiga em cache não tem a tela da pergunta.
            data = await sendPunch({
                aceita_confirmacao: Boolean(document.getElementById('view-confirm-exit'))
            });
        } catch (error) {
            if (error.status !== 409 || error.code !== 'confirmar_saida') throw error;
            if (!await askExitConfirmation(error.message)) {
                setSyncFlowState('sincronizado');
                return {
                    modo: 'rejeitado',
                    mensagem: 'Saída não registrada. A sua entrada continua valendo.'
                };
            }
            data = await sendPunch({});
        }
        if (data.batida && data.batida.data_hora_servidor) {
            localStorage.setItem(LAST_SERVER_TIME_KEY, data.batida.data_hora_servidor);
        }
        if (isFixedGpsMode() && data.batida?.latitude !== null && data.batida?.longitude !== null) {
            cacheFixedLocation({
                latitude: data.batida.latitude,
                longitude: data.batida.longitude,
                precisao_metros: data.batida.precisao_metros,
                localizacao_capturada_em: data.batida.localizacao_capturada_em
            });
        }
        const statusAplicacao = String(data.batida?.status_aplicacao || '');
        if (!validAppliedReceipt(data.batida, payload.uuid_batida, payload.data_hora_local)) {
            await logKioskEvent(
                'batida_online_sem_recibo_aplicado',
                {status: statusAplicacao || 'ausente'},
                {nivel: 'error', uuid_batida: payload.uuid_batida}
            );
            if (!isKioskDevice()) {
                await queuePunch({
                    ...payload,
                    modo: 'offline',
                    observacao: `Aguardando recibo oficial aplicado (status: ${statusAplicacao || 'ausente'}).`
                });
                setPunchCooldown(funcionario);
                setSyncFlowState('salvo_localmente', {pending: 1});
                void updatePendingQueueStatus().catch(() => null);
                schedulePendingQueueSync({resetBackoff: true});
                return {
                    modo: 'offline',
                    uuid_batida: payload.uuid_batida,
                    recibo_aplicado: false,
                    mensagem: 'Batida preservada neste aparelho e aguardando recibo oficial aplicado.'
                };
            }
            return {
                modo: 'rejeitado',
                mensagem: `O servidor recebeu a batida ${payload.uuid_batida}, mas não confirmou a aplicação no ponto oficial. Procure o RH.`
            };
        }
        setPunchCooldown(funcionario);
        setSyncFlowState('sincronizado');
        return {
            modo: offlineFacial ? 'offline-sincronizado' : 'online',
            uuid_batida: payload.uuid_batida,
            recibo_aplicado: true,
            avisos: data.batida?.avisos || [],
            nsr: data.batida?.nsr || null,
            mensagem: offlineFacial
                ? 'Batida offline sincronizada e aplicada automaticamente no ponto oficial.'
                : reconhecimento.status === 'aprovado'
                ? (isFixedGpsMode()
                    ? 'Batida facial gravada no ponto oficial com a localização fixa do tablet.'
                    : 'Batida facial gravada no ponto oficial com localização GPS.')
                : 'Batida registrada no histórico do tablet com localização GPS.'
        };
    } catch (error) {
        // 503 com batida_registrada: o servidor ja persistiu a batida, mas ela
        // nao aplicou no ponto oficial (ex.: dia completo). Nao reenfileirar:
        // isso prendia a fila em "pendente" para sempre.
        if (error.status === 503
            && error.code === 'ponto_principal_indisponivel'
            && error.body?.batida_registrada) {
            const batida = error.body.batida || {};
            await logKioskEvent(
                'batida_registrada_sem_aplicacao',
                {
                    status_aplicacao: String(batida.status_aplicacao || ''),
                    erro_aplicacao: String(batida.erro_aplicacao || '').slice(0, 500),
                    mapeamento_observacao: String(batida.mapeamento_observacao || '').slice(0, 500)
                },
                {nivel: 'warning', uuid_batida: payload.uuid_batida}
            );
            setSyncFlowState('salvo_localmente', {pending: lastKnownPendingCount});
            return {
                modo: 'registrada_sem_aplicacao',
                uuid_batida: payload.uuid_batida,
                recibo_aplicado: false,
                mensagem: 'Esta batida já foi registrada, mas ainda não entrou no ponto oficial. Se o dia já estiver completo, procure o RH.'
            };
        }
        if (error.status && error.status < 500) {
            if (error.status === 409 && error.code === 'batida_recente') {
                setPunchCooldown(funcionario);
                return {
                    modo: 'rejeitado',
                    mensagem: error.message
                };
            }
            const serverMessage = String(error.message || '').trim();
            return {
                modo: 'rejeitado',
                mensagem: serverMessage && !/^Erro \d{3}$/.test(serverMessage)
                    ? serverMessage
                    : 'Esta batida não foi autorizada. Verifique o cadastro com o RH.'
            };
        }
        if (isKioskDevice() && !offlineFacial) {
            try {
                const receipt = await fetchPunchReceipt(
                    device,
                    payload.uuid_batida,
                    payload.data_hora_local
                );
                localStorage.setItem(LAST_SERVER_TIME_KEY, receipt.data_hora_servidor);
                setPunchCooldown(funcionario);
                setSyncFlowState('sincronizado');
                void logKioskEvent(
                    'batida_online_confirmada_por_recibo',
                    {},
                    {uuid_batida: payload.uuid_batida}
                );
                return {
                    modo: 'online',
                    uuid_batida: payload.uuid_batida,
                    recibo_aplicado: true,
                    mensagem: 'Batida confirmada no ponto oficial.'
                };
            } catch (_receiptError) {
                // Sem recibo conclusivo: salva a mesma UUID com prova facial local.
            }
            if (isFixedGpsMode() && window.KioskOfflineFace) {
                try {
                    const localRecognition = await window.KioskOfflineFace.recognizeOffline(
                        capturedImageData,
                        device
                    );
                    if (
                        Number(localRecognition.funcionario_id_sistema)
                        !== Number(funcionario.funcionario_id_sistema)
                    ) {
                        return {
                            modo: 'rejeitado',
                            mensagem: 'A validação local identificou outra pessoa. Faça uma nova captura.'
                        };
                    }
                    return await saveSignedOfflinePunch(funcionario, localRecognition, payload);
                } catch (fallbackError) {
                    return {
                        modo: 'rejeitado',
                        mensagem: friendlyEmployeeError(
                            fallbackError,
                            'O servidor não confirmou a batida e a contingência local não pôde salvá-la. Tente novamente.'
                        )
                    };
                }
            }
            return {
                modo: 'rejeitado',
                mensagem: 'O servidor não confirmou a batida. Tente novamente.'
            };
        }
        await queuePunch({...payload, modo: 'offline', observacao: `Fila offline: ${error.message}`});
        setSyncFlowState('aguardando_conexao', {pending: 1});
        void updatePendingQueueStatus().catch(statusError => {
            setTerminalFeedback(
                `Batida salva, mas a fila nao pôde ser atualizada na tela: ${statusError.message}`,
                'warning'
            );
        });
        setPunchCooldown(funcionario);
        await logKioskEvent(
            'batida_enfileirada_apos_falha_de_rede',
            {erro: error.message || 'Falha de rede.'},
            {nivel: 'warning', uuid_batida: payload.uuid_batida}
        );
        schedulePendingQueueSync({resetBackoff: true});
        return {
            modo: 'offline',
            uuid_batida: payload.uuid_batida,
            mensagem: 'Ponto salvo com segurança neste aparelho. O envio será retomado automaticamente quando houver conexão.'
        };
    }
}

async function queuePunch(payload) {
    await addQueueRecord(payload);
    lastKnownPendingCount = Math.max(1, lastKnownPendingCount);
}

async function syncOfflineQueue(options = {}) {
    if (offlineSyncInFlight) return offlineSyncInFlight;
    offlineSyncInFlight = syncOfflineQueueNow(options)
        .finally(() => {
            offlineSyncInFlight = null;
            void updatePendingQueueStatus().catch(() => null);
        });
    void updatePendingQueueStatus().catch(() => null);
    return offlineSyncInFlight;
}

function pendingSyncJitter() {
    return Math.floor(Math.random() * (PENDING_SYNC_JITTER_MS + 1));
}

function schedulePendingQueueSync({delayMs = PENDING_SYNC_DEBOUNCE_MS, resetBackoff = false} = {}) {
    if (resetBackoff) pendingSyncFailures = 0;
    const target = Date.now() + Math.max(0, Number(delayMs || 0)) + pendingSyncJitter();
    if (pendingSyncTimer && pendingSyncDeadline <= target) return;
    if (pendingSyncTimer) clearTimeout(pendingSyncTimer);
    pendingSyncDeadline = target;
    pendingSyncTimer = setTimeout(() => {
        pendingSyncTimer = null;
        pendingSyncDeadline = 0;
        void syncPendingQueueIfNeeded();
    }, Math.max(0, target - Date.now()));
}

function schedulePendingSyncRetry() {
    const exponent = Math.min(pendingSyncFailures, 5);
    const delayMs = Math.min(
        PENDING_SYNC_RETRY_MAX_MS,
        PENDING_SYNC_RETRY_BASE_MS * (2 ** Math.max(0, exponent - 1))
    );
    schedulePendingQueueSync({delayMs});
}

async function syncPendingQueueIfNeeded() {
    if (punchInFlight) {
        schedulePendingQueueSync({delayMs: PENDING_SYNC_DEBOUNCE_MS});
        return;
    }
    let records;
    try {
        records = await loadQueueRecords({includeLegacy: !hasStrongDeviceCredential()});
    } catch (error) {
        pendingSyncFailures += 1;
        schedulePendingSyncRetry();
        void logKioskEvent(
            'sincronizacao_automatica_fila_indisponivel',
            {erro: error.message || 'Falha ao consultar a fila local.'},
            {nivel: 'warning'}
        );
        return;
    }
    if (!records.length) {
        pendingSyncFailures = 0;
        return;
    }
    if (!serverAvailable()) return;
    try {
        const result = await syncOfflineQueue({
            allowLegacy: !hasStrongDeviceCredential(),
            lightweight: true
        });
        if (
            result?.deferred
            || Number(result?.pending || 0) > 0
            || Number(result?.rejected || 0) > 0
        ) {
            pendingSyncFailures += 1;
            schedulePendingSyncRetry();
            return;
        }
        pendingSyncFailures = 0;
    } catch (error) {
        pendingSyncFailures += 1;
        schedulePendingSyncRetry();
        void logKioskEvent(
            'sincronizacao_automatica_falhou',
            {erro: error.message || 'Falha no envio automático.'},
            {nivel: 'warning'}
        );
    }
}

async function reportRemoteSyncCommand(device, command, status, result = {}, errorMessage = '') {
    await fetchSyncApi(`/api/v1/dispositivos/sincronizacoes/comandos/${encodeURIComponent(command.id)}/resultado`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
            identificador_unico: device.identificador_unico,
            chave: device.chave,
            token: command.token,
            status,
            total_enviado: Number(result?.sent || 0),
            total_aceito: Number(result?.accepted || 0),
            total_rejeitado: Number(result?.rejected || 0),
            total_pendente: Number(result?.pending || 0),
            erro: String(errorMessage || '').slice(0, 1000)
        })
    }).then(readJson);
}

async function pollRemoteSyncCommandNow() {
    const device = getDevice();
    if (punchInFlight || !serverAvailable() || !device) return;
    let command = null;
    try {
        const data = await fetchSyncApi('/api/v1/dispositivos/sincronizacoes/comandos', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                identificador_unico: device.identificador_unico,
                chave: device.chave
            })
        }).then(readJson);
        command = data.comando || null;
        if (!command?.id || !command?.token || punchInFlight) return;
        const result = await syncOfflineQueue({allowLegacy: !hasStrongDeviceCredential(device)});
        const failed = Number(result?.rejected || 0) > 0;
        await reportRemoteSyncCommand(
            device,
            command,
            failed ? 'erro' : 'concluido',
            result,
            failed ? String(result?.errors?.[0] || 'Há batidas que continuam pendentes.') : ''
        );
    } catch (error) {
        if (command?.id && command?.token && serverAvailable()) {
            await reportRemoteSyncCommand(device, command, 'erro', {}, error.message || 'Falha na sincronização remota.')
                .catch(() => null);
        }
        void logKioskEvent(
            'comando_sincronizacao_falhou',
            {erro: error.message || 'Falha ao consultar comando remoto.'},
            {nivel: 'warning'}
        );
    }
}

function pollRemoteSyncCommand() {
    if (PORTAL_PONTO_MODE) return;
    if (remoteSyncCommandPollInFlight || punchInFlight || !serverAvailable()) return;
    remoteSyncCommandPollInFlight = pollRemoteSyncCommandNow()
        .finally(() => {
            remoteSyncCommandPollInFlight = null;
        });
}

async function forceKioskSync() {
    void logKioskEvent('sincronizacao_manual_iniciada');
    updateNetworkStatus();
    if (PORTAL_PONTO_MODE && !getDevice()) {
        await refreshPairingIfPossible();
        if (!portalAccessReady()) return {ok: false, pending: lastKnownPendingCount};
    }
    if (!getDevice()) {
        setTerminalFeedback('Pareie este quiosque antes de sincronizar.', 'warning');
        return {ok: false, pending: 0};
    }
    if (!serverAvailable()) {
        const pending = await updatePendingQueueStatus();
        setSyncFlowState('aguardando_conexao', {pending});
        setTerminalFeedback('As batidas continuam salvas com segurança neste aparelho.', 'warning');
        return {ok: false, pending};
    }
    setSyncFlowState('enviando', {pending: lastKnownPendingCount});
    setTerminalFeedback('Sincronizando batidas pendentes...');
    try {
        const result = await syncOfflineQueue({allowLegacy: !hasStrongDeviceCredential()});
        const pending = await updatePendingQueueStatus();
        if (pending) {
            setSyncFlowState('salvo_localmente', {pending});
            setTerminalFeedback('As batidas pendentes continuam protegidas no aparelho.', 'warning');
            return {
                ok: false,
                pending,
                synced: Number(result?.accepted || 0),
                rejected: Number(result?.rejected || pending),
                error: result?.errors?.[0] || 'O servidor nao aceitou todas as batidas.'
            };
        }
        const synced = Number(result?.accepted || 0);
        const message = synced
            ? `${synced} batida(s) sincronizada(s). Nenhuma pendência.`
            : 'Pontos atualizados. Nenhuma batida pendente.';
        setSyncFlowState('sincronizado', {keepVisible: true});
        setTerminalFeedback(message);
        void logKioskEvent(
            'sincronizacao_manual_concluida',
            {sincronizadas: synced},
            {fila_pendente: 0}
        );
        void uploadKioskDiagnostics().catch(() => null);
        return {ok: true, pending: 0, synced, rejected: 0, message};
    } catch (error) {
        const pending = await updatePendingQueueStatus();
        setSyncFlowState(serverAvailable() ? 'salvo_localmente' : 'aguardando_conexao', {pending});
        setTerminalFeedback('Não foi possível concluir o envio agora. As batidas continuam salvas no aparelho.', 'warning');
        reportPersistentQueueFailure(error, pending);
        return {
            ok: false,
            pending,
            synced: 0,
            rejected: pending,
            error: error.message || 'Nao foi possivel sincronizar agora.'
        };
    }
}

window.KioskForceSync = forceKioskSync;
window.KioskPendingCount = () => lastKnownPendingCount;
// Recuperacao da v25: a fila local permanece cifrada e preservada durante a
// atualizacao. Bloqueie apenas uma batida ou sincronizacao que esteja ativa;
// a v26, baseada na ponte nativa da v24, fara a entrega da pendencia ao abrir.
window.KioskCanInstallUpdate = () => Boolean(
    !punchInFlight
    && !offlineSyncInFlight
);

function validAppliedReceipt(batida, expectedUuid, expectedLocalTime = '') {
    return Boolean(
        batida
        && String(batida.uuid_batida || '') === String(expectedUuid || '')
        && (!expectedLocalTime
            || String(batida.data_hora_local || '') === String(expectedLocalTime))
        && String(batida.status_aplicacao || '') === 'aplicado'
        && Number(batida.registro_ponto_id || 0) > 0
        && String(batida.campo_ponto || '')
        && String(batida.data_hora_servidor || '')
    );
}

async function fetchPunchReceipt(device, uuidBatida, expectedLocalTime = '') {
    const data = await fetchSyncApi(pontoApiPath('batidas/recibos'), {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
            identificador_unico: device.identificador_unico,
            chave: device.chave,
            uuid_batida: uuidBatida
        })
    }).then(readJson);
    if (!validAppliedReceipt(data.batida, uuidBatida, expectedLocalTime)) {
        const status = String(data.batida?.status_aplicacao || 'ausente');
        throw new Error(`Servidor não confirmou aplicação no ponto oficial (status: ${status}).`);
    }
    return data.batida;
}

function punchBatchItems(data) {
    const items = data?.resultados || data?.recibos || data?.batidas || [];
    return Array.isArray(items) ? items : [];
}

function punchReceiptFromBatchItem(result) {
    if (!result || typeof result !== 'object') return null;
    return result.batida || result.recibo || result;
}

function queuedPunchForBatch(item) {
    const {identificador_unico: _identificador, chave: _chave, ...batida} = item || {};
    return {...batida, modo: batida.modo || 'offline'};
}

async function applyQueuedPunchReceipt(item, receipt, eventName = 'sincronizacao_batida_aplicada') {
    if (!validAppliedReceipt(receipt, item.uuid_batida, item.data_hora_local)) return false;
    await deleteQueueRecord(item.uuid_batida);
    await markRecentPunchSynchronized(item.uuid_batida).catch(() => null);
    void logKioskEvent(
        eventName,
        {
            registro_ponto_id: Number(receipt.registro_ponto_id),
            campo_ponto: receipt.campo_ponto
        },
        {uuid_batida: item.uuid_batida}
    );
    if (receipt.data_hora_servidor) {
        localStorage.setItem(LAST_SERVER_TIME_KEY, receipt.data_hora_servidor);
    }
    return true;
}

async function confirmQueuedPunchAfterFailure(device, item) {
    try {
        const receipt = await fetchPunchReceipt(device, item.uuid_batida, item.data_hora_local);
        return await applyQueuedPunchReceipt(item, receipt, 'sincronizacao_batida_confirmada_por_recibo');
    } catch (_receiptError) {
        return false;
    }
}

async function sendQueuedPunchIndividually(device, item) {
    try {
        let batidaItem = item;
        // Batida do Portal salva offline com foto (sem reconhecimento local):
        // valida o rosto no servidor agora, com a mesma foto, e segue o fluxo
        // online padrao (token vinculado ao uuid/data_hora desta batida).
        if (item?.foto_data_url && !item?.reconhecimento_token) {
            const reconhecimento = await fetchSyncApi(pontoApiPath('reconhecimento'), {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    identificador_unico: device.identificador_unico,
                    chave: device.chave,
                    foto_data_url: item.foto_data_url,
                    uuid_batida: item.uuid_batida,
                    data_hora_local: item.data_hora_local
                })
            }).then(readJson);
            const resultado = reconhecimento?.resultado || {};
            if (resultado.aprovado) {
                batidaItem = {
                    ...item,
                    validacao_status: 'aprovado',
                    reconhecimento_token: String(resultado.reconhecimento_token || ''),
                    funcionario_id_sistema: resultado.funcionario_id_sistema ?? item.funcionario_id_sistema,
                    confianca: Number(resultado.confianca || item.confianca || 0)
                };
            } else {
                void logKioskEvent(
                    'sincronizacao_reconhecimento_foto_nao_aprovado',
                    {motivo: String(resultado.motivo || '')},
                    {nivel: 'warning', uuid_batida: item.uuid_batida}
                );
            }
        }
        const {foto_data_url: _foto, offline_pacote: _pacote, ...envio} = batidaItem;
        const data = await fetchSyncApi(pontoApiPath('batidas'), {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                ...envio,
                identificador_unico: device.identificador_unico,
                chave: device.chave,
                modo: envio.modo || 'offline'
            })
        }).then(readJson);
        if (await applyQueuedPunchReceipt(item, data.batida)) return {ok: true};
        // Batida persistida no servidor (200 com o mesmo uuid), porem sem
        // aplicacao no ponto oficial (ex.: pendente de revisao): sai da fila
        // local para nao travar o contador de pendentes. O historico oficial
        // permanece no servidor.
        if (data.batida && String(data.batida.uuid_batida || '') === String(item.uuid_batida || '')) {
            await deleteQueueRecord(item.uuid_batida);
            await markRecentPunchSynchronized(item.uuid_batida).catch(() => null);
            void logKioskEvent(
                'sincronizacao_batida_registrada_sem_aplicacao',
                {
                    status_aplicacao: String(data.batida.status_aplicacao || ''),
                    status_revisao: String(data.batida.status_revisao || '')
                },
                {nivel: 'warning', uuid_batida: item.uuid_batida}
            );
            return {ok: true, registered: true};
        }
        throw new Error('O servidor ainda não confirmou esta batida.');
    } catch (error) {
        if ([401, 403].includes(Number(error?.status))) return {ok: false, error};
        // Batida ja persistida no servidor (503 ponto_principal_indisponivel):
        // remove da fila local para destravar o contador de pendentes.
        if (error?.status === 503
            && error?.code === 'ponto_principal_ind disponibilivel'
            && error?.body?.batida_registrada) {
            await deleteQueueRecord(item.uuid_batida);
            await markRecentPunchSynchronized(item.uuid_batida).catch(() => null);
            void logKioskEvent(
                'fila_batida_registrada_sem_aplicacao_removida',
                {
                    status_aplicacao: String(error.body.batida?.status_aplicacao || ''),
                    erro_aplicacao: String(error.body.batida?.erro_aplicacao || '').slice(0, 500)
                },
                {nivel: 'warning', uuid_batida: item.uuid_batida}
            );
            return {ok: true, registered: true};
        }
        if (await confirmQueuedPunchAfterFailure(device, item)) return {ok: true};
        return {ok: false, error};
    }
}

async function sendQueuedPunchBatch(device, items) {
    const response = await fetchSyncApi(pontoApiPath('batidas/lote'), {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
            identificador_unico: device.identificador_unico,
            chave: device.chave,
            batidas: items.map(queuedPunchForBatch)
        })
    });
    if ([404, 405].includes(response.status)) return {unsupported: true, results: []};
    const data = await readJson(response);
    return {unsupported: false, results: punchBatchItems(data)};
}

async function syncOfflineQueueNow(options = {}) {
    if (pairingRefreshInFlight) await pairingRefreshInFlight;
    const device = getDevice();
    if (!device || !serverAvailable()) {
        return {sent: 0, accepted: 0, rejected: 0, pending: 0, errors: [], deferred: true};
    }
    const allowLegacy = Boolean(options.allowLegacy);
    const lightweight = Boolean(options.lightweight);
    const removidas = await pruneQueueByRetention();
    let records = await loadQueueRecords({includeLegacy: allowLegacy});
    if (!records.length) {
        if (!lightweight) {
            // Preparar offline facial apenas para quiosques fixos (APKs)
            if (device.dispositivo?.modo_kiosk) {
                void prepareOfflineFace().catch(error => {
                    setOfflineFaceStatus('error', error.message || 'Falha ao atualizar modelos faciais.');
                });
            }
        }
        return {sent: 0, accepted: 0, rejected: 0, pending: 0, errors: []};
    }
    const orderedEntries = await orderedQueueEntries(records, device, allowLegacy);
    const errors = [];
    let accepted = 0;
    let rejected = 0;
    const readyEntries = [];
    setSyncFlowState('enviando', {pending: records.length});
    for (const entry of orderedEntries) {
        if (entry.decryptError || !entry.item?.uuid_batida) {
            rejected += 1;
            const error = entry.decryptError || new Error('Registro local incompleto.');
            errors.push(error.message);
            reportPersistentQueueFailure(error, records.length);
            continue;
        }
        if (PORTAL_PONTO_MODE) {
            const sameDevice = entry.item.identificador_unico === device.identificador_unico;
            if (sameDevice || (String(entry.item.identificador_unico || '').startsWith('portal-web-') && entry.item.chave)) {
                // Cada batida do Portal segue a ordem original da fila. Outro
                // contexto conserva sua própria prova e vínculo facial.
                const itemDevice = sameDevice ? device : {
                    identificador_unico: entry.item.identificador_unico,
                    chave: entry.item.chave
                };
                const result = await sendQueuedPunchIndividually(itemDevice, entry.item);
                if (result.ok) accepted += 1;
                else {
                    rejected += 1;
                    errors.push(result.error?.message || 'Envio ainda não concluído.');
                    reportPersistentQueueFailure(result.error, records.length - accepted);
                    if ([401, 403].includes(Number(result.error?.status)) || result.error?.code === 'csrf_invalido') break;
                }
                continue;
            }
            rejected += 1;
            const error = new Error('Batida de uma autorização antiga preservada neste aparelho. Procure o responsável para conferir a entrega.');
            errors.push(error.message);
            reportPersistentQueueFailure(error, records.length);
            // Registro de autorizacao antiga NAO sincroniza nunca (contexto de
            // dispositivo revogado/re-pareado). Mantê-lo travaria o contador de
            // pendentes para sempre e reenviaria a cada ciclo. Remove da fila
            // local para destravar; o histórico oficial permanece no servidor.
            if (entry.item?.uuid_batida) {
                await deleteQueueRecord(entry.item.uuid_batida);
                void logKioskEvent(
                    'fila_batida_orfã_cancelada',
                    {motivo: 'autorizacao_antiga'},
                    {uuid_batida: entry.item.uuid_batida}
                );
            }
            continue;
        }
        readyEntries.push(entry);
        void logKioskEvent(
            'sincronizacao_batida_enviando',
            {},
            {uuid_batida: entry.item.uuid_batida}
        );
    }

    let batchSupported = true;
    for (let offset = 0; offset < readyEntries.length; offset += PENDING_SYNC_BATCH_SIZE) {
        const batch = readyEntries.slice(offset, offset + PENDING_SYNC_BATCH_SIZE);
        if (!batchSupported) {
            for (const entry of batch) {
                const result = await sendQueuedPunchIndividually(device, entry.item);
                if (result.ok) {
                    accepted += 1;
                } else {
                    rejected += 1;
                    errors.push(result.error?.message || 'Envio ainda não concluído.');
                    reportPersistentQueueFailure(result.error, records.length - accepted);
                }
            }
            continue;
        }

        try {
            const batchResponse = await sendQueuedPunchBatch(device, batch.map(entry => entry.item));
            if (batchResponse.unsupported) {
                batchSupported = false;
                for (const entry of batch) {
                    const result = await sendQueuedPunchIndividually(device, entry.item);
                    if (result.ok) {
                        accepted += 1;
                    } else {
                        rejected += 1;
                        errors.push(result.error?.message || 'Envio ainda não concluído.');
                        reportPersistentQueueFailure(result.error, records.length - accepted);
                    }
                }
                continue;
            }
            const byUuid = new Map(batchResponse.results.map(result => [
                String(result?.uuid_batida || result?.batida?.uuid_batida || result?.recibo?.uuid_batida || ''),
                result
            ]));
            for (const entry of batch) {
                const item = entry.item;
                const result = byUuid.get(String(item.uuid_batida));
                const receipt = punchReceiptFromBatchItem(result);
                if (await applyQueuedPunchReceipt(item, receipt)) {
                    accepted += 1;
                    continue;
                }
                if (await confirmQueuedPunchAfterFailure(device, item)) {
                    accepted += 1;
                    continue;
                }
                rejected += 1;
                const resultError = result?.erro || result?.error;
                const message = resultError?.message || resultError || 'O servidor ainda não confirmou esta batida.';
                errors.push(String(message));
                reportPersistentQueueFailure(new Error(String(message)), records.length - accepted);
                void logKioskEvent(
                    'sincronizacao_batida_mantida_na_fila',
                    {erro: String(message)},
                    {nivel: 'warning', uuid_batida: item.uuid_batida}
                );
            }
        } catch (error) {
            for (const entry of batch) {
                const authenticationFailure = [401, 403].includes(Number(error?.status));
                if (!authenticationFailure && await confirmQueuedPunchAfterFailure(device, entry.item)) {
                    accepted += 1;
                    continue;
                }
                rejected += 1;
                errors.push(error.message || 'Envio ainda não concluído.');
                reportPersistentQueueFailure(error, records.length - accepted);
                void logKioskEvent(
                    'sincronizacao_batida_mantida_na_fila',
                    {erro: error.message || 'Envio ainda não concluído.'},
                    {nivel: 'warning', uuid_batida: entry.item.uuid_batida}
                );
            }
        }
    }
    const pending = await updatePendingQueueStatus();
    if (!lightweight) {
        void registerDeviceSync({
            total_enviado: records.length,
            total_aceito: accepted,
            total_rejeitado: rejected,
            erro: errors.slice(0, 4).join(' | ')
        }).catch(() => null);
    }
    if (accepted) setSyncFlowState(pending ? 'salvo_localmente' : 'sincronizado', {pending});
    if (rejected) {
        setSyncFlowState(serverAvailable() ? 'salvo_localmente' : 'aguardando_conexao', {pending});
        setTerminalFeedback(
            PORTAL_PONTO_MODE && !portalDeviceContext
                ? portalAccessMessage
                : 'Algumas batidas continuam salvas no aparelho e serão reenviadas automaticamente.',
            'warning'
        );
    }
    if (removidas) {
        setTerminalFeedback(
            `${removidas} batida(s) de teste/vencida(s) (> ${QUEUE_RETENTION_DAYS} dias) foram removidas deste aparelho.`,
            'info'
        );
        setSyncFlowState(pending ? 'salvo_localmente' : 'sincronizado', {pending});
    }
    if (!lightweight) {
        // Preparar offline facial apenas para quiosques fixos (APKs)
        if (device.dispositivo?.modo_kiosk) {
            void prepareOfflineFace().catch(error => {
                setOfflineFaceStatus('error', error.message || 'Falha ao atualizar modelos faciais.');
            });
        }
        void uploadKioskDiagnostics().catch(() => null);
    }
    return {
        sent: records.length,
        accepted,
        rejected,
        pending,
        errors
    };
}

async function registerDeviceSync(payload = {}) {
    if (PORTAL_PONTO_MODE) return;
    const device = getDevice();
    if (!device || !serverAvailable()) return;
    await fetchSyncApi('/api/v1/dispositivos/sincronizacoes', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
            identificador_unico: device.identificador_unico,
            chave: device.chave,
            total_enviado: Number(payload.total_enviado || 0),
            total_aceito: Number(payload.total_aceito || 0),
            total_rejeitado: Number(payload.total_rejeitado || 0),
            app_type: 'ponto',
            app_version: TERMINAL_APK_VERSION,
            erro: payload.erro || ''
        })
    }).catch(() => null);
}

async function loadRegisteredPhoto(funcionario, photo, fallback, generation) {
    const device = getDevice();
    if (!funcionario?.foto_url || !device) return;
    try {
        const photoUrl = PORTAL_PONTO_MODE
            ? `/api/v1/portal/ponto/foto/${encodeURIComponent(funcionario.funcionario_id_sistema)}`
            : funcionario.foto_url;
        const response = await fetch(photoUrl, {
            cache: 'no-store',
            headers: {
                'X-Device-Id': device.identificador_unico,
                'X-Device-Credential': device.chave
            }
        });
        if (!response.ok) {
            if (PORTAL_PONTO_MODE && [401, 403].includes(response.status)) {
                if (response.status === 401 && loadPersistedPortalDevice()) {
                    // Sessao expirada nao revoga o dispositivo persistido.
                } else {
                    invalidatePortalAccess({status: response.status});
                }
            }
            throw new Error('Foto indisponível.');
        }
        const blob = await response.blob();
        if (!blob.type.startsWith('image/')) throw new Error('Resposta de foto inválida.');
        if (generation !== confirmationPhotoGeneration) return;
        if (registeredPhotoObjectUrl) URL.revokeObjectURL(registeredPhotoObjectUrl);
        registeredPhotoObjectUrl = URL.createObjectURL(blob);
        photo.src = registeredPhotoObjectUrl;
        photo.hidden = false;
        fallback.hidden = true;
    } catch (_error) {
        if (generation !== confirmationPhotoGeneration) return;
        photo.hidden = true;
        fallback.hidden = false;
    }
}

function showSuccess(funcionario, result = {}) {
    const now = new Date();
    const photoGeneration = confirmationPhotoGeneration += 1;
    stopCamera();
    const title = document.getElementById('success-title');
    const savedLocally = result.modo === 'salvo-localmente' || result.modo === 'offline';
    const officiallyApplied = result.recibo_aplicado === true;
    if (title) title.textContent = officiallyApplied ? 'PONTO APLICADO' : 'PONTO PENDENTE';
    const resultIcon = document.querySelector('#view-success .result-icon');
    const resultIconGlyph = resultIcon?.querySelector('i');
    resultIcon?.classList.toggle('success', officiallyApplied);
    if (resultIconGlyph) {
        resultIconGlyph.className = officiallyApplied ? 'bi bi-check2' : 'bi bi-hourglass-split';
    }
    document.getElementById('success-date').textContent = now.toLocaleDateString('pt-BR', {
        weekday: 'long',
        day: '2-digit',
        month: 'long',
        year: 'numeric'
    });
    document.getElementById('success-time').textContent = now.toLocaleTimeString('pt-BR', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit'
    });
    document.getElementById('employee-name').textContent = funcionario.nome || 'Funcionario';
    document.getElementById('employee-role').textContent = [funcionario.cargo, funcionario.departamento].filter(Boolean).join(' - ') || 'Funcao na empresa';
    const photo = document.getElementById('registered-photo');
    const fallback = document.getElementById('registered-photo-fallback');
    if (capturedImageData) {
        photo.src = capturedImageData;
        photo.alt = 'Foto capturada nesta batida de ponto';
        photo.hidden = false;
        fallback.hidden = true;
    } else if (funcionario.foto_url) {
        photo.hidden = true;
        fallback.hidden = false;
        photo.alt = 'Foto cadastrada do funcionário';
        void loadRegisteredPhoto(funcionario, photo, fallback, photoGeneration);
    } else {
        photo.hidden = true;
        photo.removeAttribute('src');
        fallback.hidden = false;
    }
    const avisos = result.avisos || [];
    const comprovante = result.nsr ? ` Comprovante NSR ${result.nsr} (PDF no portal).` : '';
    document.getElementById('success-message').textContent = (avisos.length
        ? `Batida registrada. Atenção: ${avisos.join(' ')} Confira em Ajustes no portal.`
        : result.mensagem || 'Batida registrada.') + comprovante;
    void recordRecentPunch(funcionario, result, localIsoDateTime(now)).catch(() => null);
    clearLastPunchLocation();
    document.getElementById('view-success').dataset.uuidBatida = String(result.uuid_batida || '');
    showView('view-success');
    setSyncFlowState(!officiallyApplied || savedLocally
        ? (serverAvailable() ? 'salvo_localmente' : 'aguardando_conexao')
        : 'sincronizado', {pending: savedLocally ? Math.max(1, lastKnownPendingCount) : 0});
    void logKioskEvent(
        'tela_confirmacao_exibida',
        {modo: result.modo || '', funcionario_id: funcionario.funcionario_id_sistema},
        {uuid_batida: result.uuid_batida || ''}
    );
    try {
        window.KioskNative?.onPunchConfirmationShown?.(String(result.uuid_batida || ''));
    } catch (_error) {
        // O temporizador JavaScript continua como primeira proteção.
    }
    startSuccessAutoReturn();
}

function facialFailureMessage(motivo) {
    const messages = {
        foto_invalida: 'A imagem capturada é inválida. Tire uma nova foto.',
        rosto_nao_detectado: 'Nenhum rosto foi detectado. Enquadre o rosto e tente novamente.',
        multiplos_rostos: 'Apenas uma pessoa pode aparecer na foto. Tente novamente.',
        rosto_muito_distante: 'Aproxime o rosto da câmera e tente novamente.',
        reconhecimento_offline_indisponivel: 'O reconhecimento facial exige conexão com o servidor. Conecte o tablet e tente novamente.',
        motor_indisponivel: 'O reconhecimento facial está indisponível. Dirija-se ao RH.',
        motor_ocupado: 'Vários reconhecimentos ao mesmo tempo. Aguarde alguns segundos e tente de novo.',
        funcionario_nao_autorizado: 'Funcionário não autorizado para este terminal. Dirija-se ao RH.'
    };
    return messages[motivo]
        || 'Rosto não reconhecido ou funcionário sem foto cadastrada. Favor dirigir-se ao RH para atualizar seu cadastro.';
}

function showPunchRejection(message = '') {
    const normalized = String(message || '').toLocaleLowerCase('pt-BR');
    const duplicate = normalized.includes('ponto já registrado')
        || normalized.includes('ponto ja registrado');
    showFailure(
        message || 'A batida foi recusada pelo servidor.',
        duplicate
            ? 'PONTO JÁ REGISTRADO'
            : (normalized.startsWith('saída não registrada') ? 'SAÍDA NÃO REGISTRADA' : 'BATIDA RECUSADA'),
        false
    );
}

function showFailure(message = '', title = 'NÃO RECONHECIDO', allowRetry = true) {
    document.getElementById('failure-title').textContent = title;
    document.getElementById('failure-message').textContent = message
        || 'Rosto não reconhecido ou funcionário sem foto cadastrada. Favor dirigir-se ao RH para atualizar seu cadastro.';
    document.getElementById('btn-tentar-novamente').hidden = !allowRetry;
    showView('view-failure');
}

function resetHome() {
    stopSuccessAutoReturn();
    stopCamera();
    biometricEnrollmentFuncionario = null;
    clearCapturedImage();
    document.getElementById('view-success').removeAttribute('data-uuid-batida');
    const successState = document.getElementById('success-sync-state');
    if (successState) successState.hidden = true;
    showView('view-home');
    try {
        window.KioskNative?.onPunchHomeRestored?.();
    } catch (_error) {
        // O navegador comum nao possui a proteção nativa.
    }
    void logKioskEvent('tela_inicial_restaurada');
}

window.KioskForceReturnHome = resetHome;

document.querySelector('.portal-ponto-terminal .fa-bottom-nav')?.addEventListener('click', event => {
    if (!PORTAL_PONTO_MODE || !punchInFlight || !event.target.closest('a')) return;
    event.preventDefault();
    const message = 'Aguarde a conclusão da batida antes de sair desta tela.';
    setTerminalFeedback(message, 'warning');
    window.showToast?.(message, 'warning');
});

document.getElementById('btn-bater-ponto').addEventListener('click', handlePunchButton);
document.getElementById('btn-teste-sem-camera').addEventListener('click', registerNoCameraTest);
document.getElementById('btn-sync-pendentes').addEventListener('click', async () => {
    await forceKioskSync();
});
document.getElementById('btn-clear-pendentes').addEventListener('click', async () => {
    if (!await showConfirm('Limpar as batidas pendentes deste navegador? Use isso quando elas foram rejeitadas e voce quer fazer um novo teste.')) return;
    try {
        await clearPendingQueue();
    } catch (error) {
        setTerminalFeedback(error.message, 'warning');
    }
});
document.getElementById('button-only-mode').addEventListener('change', updatePunchModeLabel);
document.getElementById('obra-local').addEventListener('input', updateObraLocalRequirementUi);
document.getElementById('btn-pair-device')?.addEventListener('click', pairDevice);
document.getElementById('employee-select').addEventListener('change', currentFuncionario);
document.getElementById('btn-capturar').addEventListener('click', capturePhoto);
document.getElementById('btn-cancelar-camera').addEventListener('click', resetHome);
document.getElementById('btn-refazer-camera').addEventListener('click', openFrontCamera);
document.getElementById('btn-voltar-sucesso').addEventListener('click', resetHome);
document.getElementById('btn-voltar-falha').addEventListener('click', resetHome);
document.getElementById('btn-tentar-novamente').addEventListener('click', openFrontCamera);
document.getElementById('btn-camera-info').addEventListener('click', () => {
    showToast('A câmera frontal valida a identidade e grava a batida facial no ponto oficial. Registros por botão sem câmera permanecem somente no histórico do tablet.', 'info', 7000);
});
document.getElementById('btn-ativar-terminal').addEventListener('click', enterTerminalMode);
document.addEventListener('fullscreenchange', updateTerminalModeUi);
window.addEventListener('orientationchange', updateTerminalModeUi);
window.matchMedia('(orientation: portrait)').addEventListener?.('change', updateTerminalModeUi);

document.getElementById('btn-refresh-gps').addEventListener('click', refreshGpsCoordinates);

async function initializeTerminal() {
    restoreNativeDeviceConfig();
    loadPersistedPortalDevice();
    updateTabletClock();
    updateNetworkStatus();
    setGpsStatus('GPS obrigatório');
    applyGpsPolicyUi();
    applyDeviceModeRestrictions();
    updatePunchModeLabel();
    updatePunchCooldownUi();
    await refreshPairingIfPossible();
    await updatePendingQueueStatus();
    await loadRecentPunchHistory();
    await migrateOfflineDrafts();
    await logKioskEvent('aplicativo_iniciado');
    void uploadKioskDiagnostics().catch(() => null);
    schedulePendingQueueSync();
}

void initializeTerminal().catch(error => {
    setTerminalFeedback(friendlyEmployeeError(error, 'Não foi possível preparar o terminal. Procure o responsável.'), 'warning');
});
setInterval(updateTabletClock, 1000);
setInterval(updatePunchCooldownUi, 1000);
setInterval(() => schedulePendingQueueSync(), PENDING_SYNC_CHECK_INTERVAL_MS);
setInterval(pollRemoteSyncCommand, REMOTE_SYNC_COMMAND_INTERVAL_MS);
window.addEventListener('online', async () => {
    updateNetworkStatus();
    if (punchInFlight) return;
    schedulePendingQueueSync({resetBackoff: true});
    await refreshPairingIfPossible();
    void uploadKioskDiagnostics().catch(() => null);
    const device = getDevice();
    // Preparar offline facial apenas para quiosques fixos (APKs)
    if (device?.dispositivo?.modo_kiosk) {
        void prepareOfflineFace();
        void ensureOfflineModelsReady();
    }
});
window.addEventListener('offline', () => {
    updateNetworkStatus();
    void logKioskEvent('conexao_offline', {}, {nivel: 'warning'});
    const device = getDevice();
    // Preparar offline facial apenas para quiosques fixos (APKs)
    if (device?.dispositivo?.modo_kiosk) {
        void prepareOfflineFace();
    }
});
window.addEventListener('storage', event => {
    if (!PORTAL_PONTO_MODE || event.key !== PORTAL_CONTEXT_PROOF_KEY
        || !portalDeviceContext || event.newValue === portalDeviceContext.chave || punchInFlight) return;
    invalidatePortalAccess({code: 'portal_contexto_alterado'});
    void refreshPairingIfPossible();
});
window.addEventListener('kiosk-native-connection', async () => {
    updateNetworkStatus();
    void logKioskEvent('conexao_nativa_alterada', {modo: diagnosticConnectionMode()});
    if (punchInFlight) return;
    if (!serverAvailable()) {
        const device = getDevice();
        if (device?.dispositivo?.modo_kiosk) {
            void prepareOfflineFace();
        }
        return;
    }
    schedulePendingQueueSync({resetBackoff: true});
    await refreshPairingIfPossible();
    void uploadKioskDiagnostics().catch(() => null);
});
window.addEventListener('error', event => {
    void logKioskEvent(
        'erro_javascript',
        {
            mensagem: event.message || 'Erro JavaScript',
            arquivo: event.filename || '',
            linha: event.lineno || 0
        },
        {nivel: 'error'}
    );
});
window.addEventListener('unhandledrejection', event => {
    void logKioskEvent(
        'promessa_rejeitada',
        {mensagem: String(event.reason?.message || event.reason || 'Erro assíncrono')},
        {nivel: 'error'}
    );
});
window.addEventListener('beforeunload', () => {
    stopCamera();
    if (registeredPhotoObjectUrl) URL.revokeObjectURL(registeredPhotoObjectUrl);
});
if (!PORTAL_PONTO_MODE && 'serviceWorker' in navigator && !window.KioskNative) {
    navigator.serviceWorker.register('/tablet/sw.js', {scope: '/tablet/'})
        .then(() => window.KioskOfflineFace?.cacheKioskShell())
        .catch(error => setOfflineFaceStatus('error', `Service worker indisponível: ${error.message}`));
} else if (PORTAL_PONTO_MODE && 'serviceWorker' in navigator && !window.KioskNative) {
    // O shell do Portal (/tablet/ponto?origem=portal) nao carrega o base do
    // app: registra aqui o SW do Portal para o offline funcionar tambem
    // quando o funcionario entra direto por Bater ponto.
    navigator.serviceWorker.register('/app/funcionario/sw.js', {scope: '/'})
        .then(registration => {
            registration.update?.().catch(() => null);
            if (registration.waiting && navigator.serviceWorker.controller) {
                registration.waiting.postMessage({type: 'SKIP_WAITING'});
            }
        })
        .catch(() => null);
    navigator.serviceWorker.addEventListener?.('controllerchange', () => {
        if (window.__portalSwReloaded) return;
        window.__portalSwReloaded = true;
        window.location.reload();
    });
}
