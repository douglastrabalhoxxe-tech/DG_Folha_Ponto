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
    const seconds = totalSeconds % 60;
    // Por extenso: "2:30" era lido como horario.
    return [minutes && `${minutes} min`, seconds && `${seconds} s`].filter(Boolean).join(' ');
}

function cooldownMessage(funcionario) {
    const remaining = getPunchCooldownRemainingMs(funcionario);
    if (!remaining) return '';
    const registradoEm = new Date(Date.now() - (LOCAL_PUNCH_COOLDOWN_MS - remaining))
        .toLocaleTimeString('pt-BR', {hour: '2-digit', minute: '2-digit'});
    return `Ponto já registrado às ${registradoEm}. Aguarde ${formatCooldown(remaining)} ou dirija-se ao RH para informar o motivo de bater novamente.`;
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

