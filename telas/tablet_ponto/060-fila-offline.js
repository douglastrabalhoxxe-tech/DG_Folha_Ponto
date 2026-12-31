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

