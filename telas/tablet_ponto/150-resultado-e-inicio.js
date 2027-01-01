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
        .then(() => navigator.serviceWorker.ready)
        .then(registration => registration.active?.postMessage({type: 'PREPARAR_OFFLINE'}))
        .catch(() => null);
}
