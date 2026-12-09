/* Portal do Funcionario — captura de ponto offline (PWA).
 *
 * Sem internet, o service worker entrega esta pagina estatica (sem dados
 * pessoais em cache). A batida e capturada como no modo online: localizacao
 * GPS de alta precisao e foto frontal, guardadas na mesma fila cifrada
 * (IndexedDB + AES-GCM) usada pela tela /tablet/ponto do Portal.
 *
 * Garantias:
 * - o GPS e obrigatorio: sem localizacao obtida, nada e salvo;
 * - a foto e obrigatoria para registrar a batida (identifica quem bateu);
 * - a fila local e cifrada com a mesma chave estavel do modo online, entao a
 *   tela online consegue sincronizar o que ficou aqui;
 * - um registro so sai da fila depois do ack do servidor (idempotencia por
 *   uuid_batida);
 * - a foto e enviada como evidencia; o servidor a cifra por 30 dias para o RH.
 */

const OFFLINE_DRAFTS_KEY = 'portalPontoOfflineDraftsV1';
const OFFLINE_CONTEXT_KEY = 'portalPontoDeviceV1';
const OFFLINE_SELF_KEY = 'portalPontoSelfV1';
const OFFLINE_LAST_SERVER_TIME_KEY = 'tabletPilotoLastServerTime';
const OFFLINE_RECOGNITION_URL = '/api/v1/portal/ponto/reconhecimento';
const OFFLINE_PUNCH_URL = '/api/v1/portal/ponto/batidas';
const OFFLINE_SYNC_INTERVAL_MS = 30 * 1000;

const TABLET_DB_NAME = 'folhaPontoTabletPiloto';
// Deve acompanhar tablet_ponto_bootstrap.js para reutilizar a mesma fila.
const TABLET_DB_VERSION = Number(window.FOLHA_PONTO_TABLET_DB_VERSION || 4);
const QUEUE_STORE = 'offlinePunches';
const KIOSK_KEY_STORE = 'kioskSecrets';
const KIOSK_SECURE_STORE = 'kioskSecure';
const DIAGNOSTIC_STORE = 'kioskDiagnostics';
const TABLET_QUEUE_KEY_ID = 'tablet-queue-key:v2';
const TABLET_QUEUE_ENCRYPTION_V2 = 'tablet-aes-gcm-v2';

const MAX_CAPTURE_DIMENSION = 960;
const CAPTURE_JPEG_QUALITY = 0.82;
const GPS_TARGET_ACCURACY_METERS = 20;
const GPS_MAX_WAIT_MS = 25000;

let offlineSyncInFlight = false;
let cameraStream = null;
let punchBusy = false;
let pendingCapture = '';
let pendingLocation = null;
let pendingUuid = '';

/* ------------------------------------------------------------------ */
/* Armazenamento simples (contexto/sessao; nunca a fila de batidas)    */
/* ------------------------------------------------------------------ */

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

function readLastServerTime() {
    try {
        return String(localStorage.getItem(OFFLINE_LAST_SERVER_TIME_KEY) || '');
    } catch (error) {
        return '';
    }
}

function rememberServerTime(value) {
    const raw = String(value || '').trim();
    if (!raw) return;
    try {
        localStorage.setItem(OFFLINE_LAST_SERVER_TIME_KEY, raw);
    } catch (error) {
        // Sem storage: o horario do servidor e apenas uma referencia.
    }
}

/* ------------------------------------------------------------------ */
/* IndexedDB: mesma fila cifrada do modo online                        */
/* ------------------------------------------------------------------ */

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
        request.onerror = () => reject(request.error || new Error('Erro ao abrir o armazenamento.'));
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
            tx.onabort = () => reject(tx.error || new Error('Operacao da fila cancelada.'));
        });
    } finally {
        db.close();
    }
}

function withQueueStore(mode, callback) {
    return withTabletStore(QUEUE_STORE, mode, callback);
}

function storeRecord(storeName, id) {
    return withTabletStore(storeName, 'readonly', store => new Promise((resolve, reject) => {
        const request = store.get(id);
        request.onsuccess = () => resolve(request.result || null);
        request.onerror = () => reject(request.error || new Error('Erro ao ler o armazenamento seguro.'));
    }));
}

/* ------------------------------------------------------------------ */
/* Criptografia da fila (identica a tablet-aes-gcm-v2)                 */
/* ------------------------------------------------------------------ */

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

function queueAad(uuidBatida) {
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

function queueRawRecords() {
    return withQueueStore('readonly', store => new Promise((resolve, reject) => {
        const request = store.getAll();
        request.onsuccess = () => resolve(request.result || []);
        request.onerror = () => reject(request.error || new Error('Erro ao ler a fila segura.'));
    }));
}

async function queueHasV2Records() {
    const records = await queueRawRecords();
    return records.some(record => record?.encrypted === TABLET_QUEUE_ENCRYPTION_V2);
}

async function loadOrCreateStableQueueKey(options = {}) {
    const existing = await storeRecord(KIOSK_KEY_STORE, TABLET_QUEUE_KEY_ID);
    if (validStableQueueKey(existing?.aesKey)) return existing.aesKey;
    if (existing || await queueHasV2Records()) {
        throw new Error('Chave segura da fila ausente ou invalida. Preserve os dados e procure o RH.');
    }
    if (options.create === false) {
        throw new Error('A chave segura da fila ainda nao foi criada.');
    }
    if (!window.crypto?.subtle) {
        throw new Error('Criptografia segura indisponivel neste aparelho.');
    }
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
    const persisted = await storeRecord(KIOSK_KEY_STORE, TABLET_QUEUE_KEY_ID);
    if (!validStableQueueKey(persisted?.aesKey)) {
        throw new Error('O aparelho nao preservou a chave segura da fila.');
    }
    return persisted.aesKey;
}

async function encryptQueueRecord(payload) {
    if (!payload?.uuid_batida) throw new Error('Batida local sem identificador seguro.');
    const key = await loadOrCreateStableQueueKey();
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const encoded = new TextEncoder().encode(JSON.stringify(payload));
    const cipher = await crypto.subtle.encrypt(
        {name: 'AES-GCM', iv, additionalData: queueAad(payload.uuid_batida), tagLength: 128},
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

async function decryptQueueRecord(record) {
    if (record?.encrypted !== TABLET_QUEUE_ENCRYPTION_V2) {
        throw new Error('Registro de fila em formato desconhecido. Procure o RH.');
    }
    const key = await loadOrCreateStableQueueKey({create: false});
    const plain = await crypto.subtle.decrypt(
        {
            name: 'AES-GCM',
            iv: b64ToBytes(record.iv),
            additionalData: queueAad(record.uuid_batida),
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

async function storePunch(payload) {
    const record = await encryptQueueRecord(payload);
    await withQueueStore('readwrite', store => store.put(record));
    const persisted = await storeRecord(QUEUE_STORE, payload.uuid_batida);
    if (!persisted || persisted.encrypted !== TABLET_QUEUE_ENCRYPTION_V2) {
        throw new Error('O aparelho nao confirmou a gravacao da batida.');
    }
    const confirmed = await decryptQueueRecord(persisted);
    if (String(confirmed?.uuid_batida || '') !== String(payload.uuid_batida || '')) {
        throw new Error('A confirmacao da batida ficou inconsistente. Tente novamente.');
    }
}

function deleteQueueRecord(uuidBatida) {
    return withQueueStore('readwrite', store => store.delete(String(uuidBatida || '')));
}

async function listQueueEntries() {
    const records = await queueRawRecords();
    records.sort((a, b) => String(a?.created_at || '').localeCompare(String(b?.created_at || '')));
    const entries = [];
    for (const record of records) {
        try {
            entries.push({record, payload: await decryptQueueRecord(record)});
        } catch (error) {
            entries.push({record, payload: null, error});
        }
    }
    return entries;
}

/* ------------------------------------------------------------------ */
/* GPS (mesma politica do modo online: sem GPS nao ha batida)          */
/* ------------------------------------------------------------------ */

function geolocationFailure(error) {
    const code = Number(error?.code || 0);
    if (code === 1) {
        return {localizacao_status: 'permissao_negada', localizacao_erro: 'Permissao de localizacao negada.'};
    }
    if (code === 2) {
        return {localizacao_status: 'indisponivel', localizacao_erro: 'Localizacao indisponivel no aparelho.'};
    }
    if (code === 3) {
        return {localizacao_status: 'timeout', localizacao_erro: 'Tempo esgotado ao obter localizacao.'};
    }
    return {localizacao_status: 'erro', localizacao_erro: error?.message || 'Falha ao obter localizacao.'};
}

function normalizeGeoPosition(position) {
    const latitude = Number(position?.coords?.latitude);
    const longitude = Number(position?.coords?.longitude);
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
        return {localizacao_status: 'erro', localizacao_erro: 'Coordenadas invalidas recebidas do aparelho.'};
    }
    return {
        localizacao_status: 'obtida',
        latitude,
        longitude,
        precisao_metros: Math.round(Number(position?.coords?.accuracy || 0)),
        localizacao_capturada_em: new Date(position?.timestamp || Date.now()).toISOString(),
        localizacao_erro: ''
    };
}

function getBestHighAccuracyPosition() {
    const geo = navigator.geolocation;
    if (!geo?.getCurrentPosition || !geo?.watchPosition) {
        return Promise.resolve({
            localizacao_status: 'indisponivel',
            localizacao_erro: 'Localizacao indisponivel no aparelho.'
        });
    }
    return new Promise((resolve) => {
        let best = null;
        let watchId = null;
        let finished = false;
        let timer = null;
        const finish = (fallback) => {
            if (finished) return;
            finished = true;
            if (watchId !== null) {
                try { geo.clearWatch(watchId); } catch (error) { /* ja encerrado */ }
            }
            if (timer !== null) clearTimeout(timer);
            resolve(best || fallback);
        };
        const handle = (position) => {
            if (finished) return;
            const item = normalizeGeoPosition(position);
            if (item.localizacao_status !== 'obtida') return;
            if (!best || item.precisao_metros < best.precisao_metros) best = item;
            if (item.precisao_metros <= GPS_TARGET_ACCURACY_METERS) finish(null);
        };
        timer = setTimeout(() => finish({
            localizacao_status: 'timeout',
            localizacao_erro: 'Tempo esgotado ao obter localizacao.'
        }), GPS_MAX_WAIT_MS);
        try {
            watchId = geo.watchPosition(
                handle,
                (error) => {
                    if (!best) finish(geolocationFailure(error));
                },
                {enableHighAccuracy: true, maximumAge: 0, timeout: GPS_MAX_WAIT_MS}
            );
        } catch (error) {
            finish(geolocationFailure(error));
        }
    });
}

/* ------------------------------------------------------------------ */
/* Camera frontal e captura (mesma tecnica do modo online)             */
/* ------------------------------------------------------------------ */

function cameraSupported() {
    return Boolean(navigator.mediaDevices?.getUserMedia);
}

function startCameraStream() {
    return navigator.mediaDevices.getUserMedia({
        audio: false,
        video: {
            facingMode: {ideal: 'user'},
            width: {ideal: 1280},
            height: {ideal: 1920}
        }
    });
}

function stopCamera() {
    if (!cameraStream) return;
    cameraStream.getTracks().forEach(track => track.stop());
    cameraStream = null;
}

function attachCameraStream(stream) {
    cameraStream = stream;
    const video = document.getElementById('offline-video');
    if (video) video.srcObject = stream;
}

function captureCurrentFrame() {
    const video = document.getElementById('offline-video');
    if (!video?.videoWidth || !video?.videoHeight) return '';
    const canvas = document.getElementById('offline-capture-canvas');
    if (!canvas) return '';
    const scale = Math.min(
        1,
        MAX_CAPTURE_DIMENSION / Math.max(video.videoWidth, video.videoHeight)
    );
    canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
    canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
    const ctx = canvas.getContext('2d');
    if (!ctx) return '';
    ctx.translate(canvas.width, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL('image/jpeg', CAPTURE_JPEG_QUALITY);
}

/* ------------------------------------------------------------------ */
/* Interface                                                           */
/* ------------------------------------------------------------------ */

function offlineFeedback(message, level = 'info') {
    const target = document.getElementById('offline-feedback');
    if (!target) return;
    target.textContent = String(message || '');
    target.dataset.level = String(level || 'info');
}

function setGpsStatus(message, level = 'info') {
    const target = document.getElementById('offline-gps');
    if (!target) return;
    target.hidden = !message;
    target.textContent = String(message || '');
    target.dataset.level = String(level || 'info');
}

function setCameraStatus(message, level = 'info') {
    const target = document.getElementById('offline-camera-status');
    if (!target) return;
    target.textContent = String(message || '');
    target.dataset.level = String(level || 'info');
}

function formatOfflineMoment(value) {
    const parsed = Date.parse(String(value || ''));
    if (!Number.isFinite(parsed)) return String(value || '');
    return new Date(parsed).toLocaleString('pt-BR');
}

function newPunchUuid() {
    if (typeof crypto?.randomUUID === 'function') return crypto.randomUUID();
    return `offline-${Date.now()}-${Math.floor(Math.random() * 1000000)}`;
}

function setPunchBusy(busy) {
    punchBusy = busy;
    const button = document.getElementById('btn-punch-offline');
    if (button) button.disabled = busy;
}

function renderPendingList(entries) {
    const count = document.getElementById('offline-pending-count');
    if (count) count.textContent = String(entries.length);
    const list = document.getElementById('offline-pending');
    if (!list) return;
    list.replaceChildren();
    entries.forEach(({payload, error}) => {
        const item = document.createElement('li');
        const when = document.createElement('strong');
        const detail = document.createElement('span');
        if (payload) {
            when.textContent = formatOfflineMoment(payload.data_hora_local);
            const obra = String(payload.obra_local || '').trim();
            const pendente = String(payload.validacao_status || '') !== 'aprovado';
            detail.textContent = [obra, pendente ? 'pendente de envio/conferencia' : 'enviando']
                .filter(Boolean).join(' — ');
        } else {
            when.textContent = 'Registro protegido';
            detail.textContent = error?.message || 'Nao foi possivel abrir este registro.';
        }
        item.append(when, detail);
        list.append(item);
    });
}

async function refreshPendingList() {
    try {
        const entries = await listQueueEntries();
        renderPendingList(entries);
        return entries;
    } catch (error) {
        offlineFeedback(
            `Nao foi possivel ler a fila segura: ${error.message || 'erro desconhecido'}.`,
            'error'
        );
        return [];
    }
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
    setPunchBusy(punchBusy);
    void refreshPendingList();
}

/* ------------------------------------------------------------------ */
/* Fluxo de captura                                                    */
/* ------------------------------------------------------------------ */

function showCameraModal() {
    const section = document.getElementById('offline-camera');
    if (section) section.hidden = false;
    const video = document.getElementById('offline-video');
    const photo = document.getElementById('offline-photo');
    if (video) video.hidden = false;
    if (photo) {
        photo.hidden = true;
        photo.removeAttribute('src');
    }
    toggleCameraButtons({capture: true});
}

function closeCameraModal() {
    stopCamera();
    const video = document.getElementById('offline-video');
    if (video) {
        video.hidden = false;
        video.srcObject = null;
    }
    const section = document.getElementById('offline-camera');
    if (section) section.hidden = true;
    setGpsStatus('');
    setCameraStatus('');
    pendingCapture = '';
    pendingLocation = null;
    pendingUuid = '';
}

function toggleCameraButtons({capture = false, save = false} = {}) {
    const captureButton = document.getElementById('offline-capture');
    const retakeButton = document.getElementById('offline-retake');
    const saveButton = document.getElementById('offline-save');
    if (captureButton) captureButton.hidden = !capture;
    if (retakeButton) retakeButton.hidden = !save;
    if (saveButton) saveButton.hidden = !save;
}

async function beginOfflinePunch() {
    if (punchBusy) return;
    const context = loadOfflineContext();
    const self = loadOfflineSelf();
    if (!context) {
        offlineFeedback(
            'Este navegador ainda não foi autorizado. Abra "Bater ponto" com internet uma vez.',
            'warning'
        );
        return;
    }
    if (!self) {
        offlineFeedback(
            'Não foi possível identificar o funcionário neste aparelho. Abra "Bater ponto" com internet uma vez.',
            'warning'
        );
        return;
    }
    if (!cameraSupported()) {
        offlineFeedback(
            'Câmera indisponível neste navegador. Use HTTPS e permita a câmera para bater ponto.',
            'error'
        );
        return;
    }
    setPunchBusy(true);
    pendingCapture = '';
    pendingUuid = newPunchUuid();
    showCameraModal();
    setCameraStatus('Abrindo câmera frontal...');
    // getUserMedia precisa ser chamado diretamente no gesto do usuário; a
    // promise inicia antes de qualquer await.
    const streamPromise = startCameraStream();
    setGpsStatus('Obtendo localização...');
    const locationPromise = getBestHighAccuracyPosition();
    let stream;
    try {
        stream = await streamPromise;
    } catch (error) {
        setCameraStatus('Não foi possível acessar a câmera. Verifique a permissão do navegador.', 'error');
        offlineFeedback('A batida não foi salva porque a câmera não abriu.', 'error');
        closeCameraModal();
        setPunchBusy(false);
        return;
    }
    attachCameraStream(stream);
    setCameraStatus('Enquadre o rosto e toque em "Capturar foto".');
    const location = await locationPromise;
    if (location?.localizacao_status !== 'obtida') {
        setGpsStatus(
            `Localização obrigatória: ${location?.localizacao_erro || 'não obtida'}.`,
            'error'
        );
        offlineFeedback('Ative a localização do celular para registrar o ponto. A batida não foi salva.', 'error');
        closeCameraModal();
        setPunchBusy(false);
        return;
    }
    pendingLocation = location;
    setGpsStatus(`Localização obtida (±${Math.round(location.precisao_metros || 0)} m).`);
}

function handleCapturePhoto() {
    if (!cameraStream) {
        setCameraStatus('Aguarde a câmera iniciar para capturar.', 'warning');
        return;
    }
    const dataUrl = captureCurrentFrame();
    if (!dataUrl) {
        setCameraStatus('A câmera ainda não está pronta. Tente novamente.', 'warning');
        return;
    }
    pendingCapture = dataUrl;
    stopCamera();
    const video = document.getElementById('offline-video');
    const photo = document.getElementById('offline-photo');
    if (video) video.hidden = true;
    if (photo) {
        photo.src = dataUrl;
        photo.hidden = false;
    }
    setCameraStatus('Confira a foto: ela identifica quem está batendo o ponto.');
    toggleCameraButtons({save: true});
}

async function handleRetakePhoto() {
    if (punchBusy === false) setPunchBusy(true);
    pendingCapture = '';
    const photo = document.getElementById('offline-photo');
    if (photo) {
        photo.hidden = true;
        photo.removeAttribute('src');
    }
    const video = document.getElementById('offline-video');
    if (video) video.hidden = false;
    setCameraStatus('Abrindo câmera frontal...');
    toggleCameraButtons({capture: true});
    try {
        const stream = await startCameraStream();
        attachCameraStream(stream);
        setCameraStatus('Enquadre o rosto e toque em "Capturar foto".');
    } catch (error) {
        setCameraStatus('Não foi possível reabrir a câmera.', 'error');
    }
}

function buildPunchPayload(context, self) {
    const obraInput = document.getElementById('offline-obra');
    const obraLocal = String(obraInput?.value || '').trim().slice(0, 120);
    return {
        uuid_batida: pendingUuid || newPunchUuid(),
        funcionario_id_sistema: Number(self.funcionario_id_sistema),
        data_hora_local: new Date().toISOString(),
        timezone_dispositivo: Intl.DateTimeFormat().resolvedOptions().timeZone || '',
        ultima_hora_servidor_conhecida: readLastServerTime(),
        identificador_unico: context.identificador_unico,
        chave: context.chave,
        tipo_sugerido: 'auto',
        validacao_status: 'pendente',
        modo: 'offline',
        origem: 'portal',
        status_revisao: 'pendente',
        obra_local: obraLocal,
        observacao: 'Batida offline no Portal do Funcionário com foto e localização; aguardando conferência do servidor.',
        localizacao_status: 'obtida',
        latitude: pendingLocation.latitude,
        longitude: pendingLocation.longitude,
        precisao_metros: pendingLocation.precisao_metros,
        localizacao_capturada_em: pendingLocation.localizacao_capturada_em,
        localizacao_erro: '',
        foto_evidencia_data_url: pendingCapture
    };
}

async function handleSavePunch() {
    const context = loadOfflineContext();
    const self = loadOfflineSelf();
    if (!context || !self) {
        offlineFeedback('Autorização deste aparelho não encontrada. Abra "Bater ponto" com internet uma vez.', 'error');
        closeCameraModal();
        setPunchBusy(false);
        return;
    }
    if (!pendingCapture || !pendingLocation || pendingLocation.localizacao_status !== 'obtida') {
        offlineFeedback('Foto e localização são obrigatórias para salvar a batida.', 'error');
        return;
    }
    let payload;
    try {
        payload = buildPunchPayload(context, self);
    } catch (error) {
        offlineFeedback(`Não foi possível montar a batida: ${error.message || 'erro desconhecido'}.`, 'error');
        return;
    }
    if (!payload.data_hora_local || !payload.funcionario_id_sistema) {
        offlineFeedback('Dados da batida incompletos. Tente novamente.', 'error');
        return;
    }
    try {
        await storePunch(payload);
    } catch (error) {
        offlineFeedback(
            `Não foi possível salvar a batida neste aparelho: ${error.message || 'armazenamento indisponível'}.`,
            'error'
        );
        return;
    }
    closeCameraModal();
    setPunchBusy(false);
    offlineFeedback('Batida salva com foto e localização. Ela será enviada quando houver conexão.', 'info');
    renderOfflineState();
    if (navigator.onLine) void syncOfflineQueue();
}

/* ------------------------------------------------------------------ */
/* Sincronizacao                                                       */
/* ------------------------------------------------------------------ */

function fetchOfflineCsrfToken() {
    const self = loadOfflineSelf();
    const fid = self?.funcionario_id_sistema;
    const candidates = [];
    if (fid) candidates.push(`/app/funcionario?fid=${encodeURIComponent(fid)}`);
    candidates.push('/app/funcionario', '/login');
    return (async () => {
        for (const candidate of candidates) {
            try {
                const response = await fetch(candidate, {credentials: 'same-origin', cache: 'no-store'});
                if (!response.ok) continue;
                const html = await response.text();
                const match = html.match(/name="csrf-token"\s+content="([^"]+)"/);
                if (match && match[1]) return match[1];
            } catch (error) {
                // Sem conexao: tenta o proximo endereco.
            }
        }
        return '';
    })();
}

async function recognizeForSync(payload, csrfToken) {
    if (!String(payload.foto_evidencia_data_url || '').startsWith('data:image/')) {
        return {status: 'ok', result: null};
    }
    const body = {
        identificador_unico: payload.identificador_unico,
        chave: payload.chave,
        foto_data_url: payload.foto_evidencia_data_url,
        uuid_batida: payload.uuid_batida,
        data_hora_local: payload.data_hora_local
    };
    let response;
    try {
        response = await fetch(OFFLINE_RECOGNITION_URL, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrfToken},
            body: JSON.stringify(body)
        });
    } catch (error) {
        return {status: 'retry', message: 'Falha de rede ao validar a foto.'};
    }
    if (response.status === 401 || response.status === 403) {
        return {status: 'retry', message: 'Sessão expirada. Entre novamente no Portal.'};
    }
    const data = await response.json().catch(() => null);
    if (!response.ok || !data?.ok) {
        if (response.status >= 500) {
            return {status: 'retry', message: 'Servidor indisponível para validar a foto.'};
        }
        return {
            status: 'rejected',
            message: String(data?.error || 'Não foi possível validar a foto da batida.')
        };
    }
    const result = data.resultado || {};
    if (String(result.uuid_batida || '') !== String(payload.uuid_batida || '')
        || String(result.data_hora_local || '') !== String(payload.data_hora_local || '')) {
        return {status: 'rejected', message: 'O servidor não confirmou o vínculo da foto com a batida.'};
    }
    if (result.servidor_hora) rememberServerTime(result.servidor_hora);
    return {status: 'ok', result};
}

function appendNote(note, extra) {
    const base = String(note || '').trim();
    const addition = String(extra || '').trim();
    if (!addition) return base;
    return base ? `${base} ${addition}` : addition;
}

function buildSyncPayload(payload, recognition) {
    const result = {...payload, modo: 'offline'};
    if (!recognition) return result;
    if (recognition.aprovado) {
        const recognizedId = Number(recognition.funcionario_id_sistema || 0);
        if (recognizedId) {
            if (Number(payload.funcionario_id_sistema) !== recognizedId) {
                result.observacao = appendNote(
                    result.observacao,
                    'Rosto reconhecido de outro funcionário neste aparelho; prevalece a foto.'
                );
            }
            result.funcionario_id_sistema = recognizedId;
        }
        const token = String(recognition.reconhecimento_token || '');
        if (token) {
            result.validacao_status = 'aprovado';
            result.reconhecimento_token = token;
            result.confianca = Number(recognition.confianca || 0);
            result.observacao = appendNote(
                result.observacao,
                recognition.reconhecimento_tardio
                    ? 'Foto conferida no servidor; entrega tardia segura dentro da janela automática.'
                    : 'Foto conferida no servidor na entrega.'
            );
            return result;
        }
        result.observacao = appendNote(
            result.observacao,
            'Rosto reconhecido, mas a batida ficou fora da janela automática; o RH confere a foto.'
        );
        return result;
    }
    result.observacao = appendNote(
        result.observacao,
        `Foto não reconhecida automaticamente (${recognition.motivo || 'sem correspondência'}); o RH confere a foto.`
    );
    return result;
}

async function sendPunch(payload, csrfToken) {
    let response;
    try {
        response = await fetch(OFFLINE_PUNCH_URL, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrfToken},
            body: JSON.stringify(payload)
        });
    } catch (error) {
        return {status: 'retry', message: 'Falha de rede ao enviar a batida.'};
    }
    if (response.status === 401 || response.status === 403) {
        return {status: 'retry', message: 'Sessão expirada. Entre novamente no Portal.'};
    }
    const data = await response.json().catch(() => null);
    if (response.ok && data?.ok) {
        rememberServerTime(data?.batida?.data_hora_servidor);
        return {status: 'synced'};
    }
    const code = String(data?.code || '');
    if (response.status === 409 && code === 'batida_recente') {
        // Duas capturas do mesmo toque: o servidor ja tem uma batida proxima.
        return {status: 'synced', duplicate: true};
    }
    if (response.status >= 500) {
        return {status: 'retry', message: 'Servidor indisponível; a batida continua salva aqui.'};
    }
    return {
        status: 'rejected',
        message: String(data?.error || `O servidor recusou a batida (${response.status}).`)
    };
}

async function syncOnePunch(payload, csrfToken) {
    const recognition = await recognizeForSync(payload, csrfToken);
    if (recognition.status !== 'ok') {
        return recognition;
    }
    return sendPunch(buildSyncPayload(payload, recognition.result), csrfToken);
}

async function syncOfflineQueue() {
    if (offlineSyncInFlight) return;
    if (!navigator.onLine) {
        offlineFeedback('Sem conexão: as batidas continuam salvas neste aparelho.', 'warning');
        renderOfflineState();
        return;
    }
    const context = loadOfflineContext();
    if (!context) {
        offlineFeedback(
            'Este navegador ainda não foi autorizado. Abra "Bater ponto" com internet uma vez.',
            'warning'
        );
        renderOfflineState();
        return;
    }
    offlineSyncInFlight = true;
    let synced = 0;
    let remaining = 0;
    let failure = '';
    let stop = false;
    try {
        const entries = await listQueueEntries();
        if (!entries.length) {
            offlineFeedback('Nenhuma batida pendente neste aparelho.', 'info');
            return;
        }
        const csrfToken = await fetchOfflineCsrfToken();
        if (!csrfToken) {
            offlineFeedback('Sessão/CSRF indisponível. Entre novamente no Portal para sincronizar.', 'error');
            return;
        }
        for (const entry of entries) {
            if (!entry.payload) {
                remaining += 1;
                failure = entry.error?.message || 'Registro protegido ilegível.';
                continue;
            }
            if (stop) {
                remaining += 1;
                continue;
            }
            const outcome = await syncOnePunch(entry.payload, csrfToken);
            if (outcome.status === 'synced') {
                await deleteQueueRecord(entry.record.uuid_batida);
                synced += 1;
                continue;
            }
            remaining += 1;
            failure = outcome.message || failure;
            if (outcome.status === 'retry') stop = true;
            else stop = true;
        }
    } catch (error) {
        failure = error.message || 'Erro inesperado ao sincronizar.';
    } finally {
        offlineSyncInFlight = false;
        renderOfflineState();
    }
    if (failure && !synced) {
        offlineFeedback(`Não foi possível sincronizar: ${failure}`, 'error');
    } else if (remaining) {
        offlineFeedback(
            `${synced} batida(s) sincronizada(s); ${remaining} continuam salvas neste aparelho.`,
            'warning'
        );
    } else {
        offlineFeedback('Batidas sincronizadas com o servidor.', 'info');
    }
}

/* Compatibilidade: rascunhos antigos (localStorage) migram para a fila cifrada. */
async function migrateLegacyDrafts() {
    const drafts = readStorageJson(OFFLINE_DRAFTS_KEY, []);
    if (!Array.isArray(drafts) || !drafts.length) return;
    const remaining = [];
    let migrated = 0;
    for (const draft of drafts) {
        if (!draft?.uuid_batida) continue;
        try {
            await storePunch(draft);
            migrated += 1;
        } catch (error) {
            remaining.push(draft);
        }
    }
    writeStorageJson(OFFLINE_DRAFTS_KEY, remaining);
    if (migrated) {
        offlineFeedback(`${migrated} batida(s) antiga(s) foram protegidas na fila deste aparelho.`, 'info');
    }
}

/* ------------------------------------------------------------------ */
/* Inicializacao                                                       */
/* ------------------------------------------------------------------ */

function initOfflinePage() {
    const time = document.getElementById('offline-time');
    if (time) time.textContent = new Date().toLocaleString('pt-BR');
    const retry = document.getElementById('offline-retry');
    if (retry) retry.addEventListener('click', () => window.location.reload());
    const punch = document.getElementById('btn-punch-offline');
    if (punch) punch.addEventListener('click', () => void beginOfflinePunch());
    const sync = document.getElementById('btn-sync');
    if (sync) sync.addEventListener('click', () => void syncOfflineQueue());
    const capture = document.getElementById('offline-capture');
    if (capture) capture.addEventListener('click', handleCapturePhoto);
    const retake = document.getElementById('offline-retake');
    if (retake) retake.addEventListener('click', () => void handleRetakePhoto());
    const save = document.getElementById('offline-save');
    if (save) save.addEventListener('click', () => void handleSavePunch());
    const cancel = document.getElementById('offline-cancel-camera');
    if (cancel) {
        cancel.addEventListener('click', () => {
            closeCameraModal();
            setPunchBusy(false);
            offlineFeedback('Captura cancelada. Nenhuma batida foi salva.', 'info');
        });
    }
    window.addEventListener('online', () => {
        renderOfflineState();
        void syncOfflineQueue();
    });
    window.addEventListener('offline', renderOfflineState);
    window.setInterval(() => {
        if (navigator.onLine) void syncOfflineQueue();
    }, OFFLINE_SYNC_INTERVAL_MS);
    renderOfflineState();
    void migrateLegacyDrafts().then(() => {
        renderOfflineState();
        if (navigator.onLine) void syncOfflineQueue();
    });
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initOfflinePage, {once: true});
} else {
    initOfflinePage();
}
