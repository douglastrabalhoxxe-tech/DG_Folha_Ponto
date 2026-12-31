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

