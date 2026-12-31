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

