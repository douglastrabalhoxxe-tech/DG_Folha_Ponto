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

