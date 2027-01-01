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

