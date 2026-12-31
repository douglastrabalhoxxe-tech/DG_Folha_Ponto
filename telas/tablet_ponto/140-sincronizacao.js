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

