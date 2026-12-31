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

