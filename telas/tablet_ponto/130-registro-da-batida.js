async function saveSignedOfflinePunch(funcionario, reconhecimento, basePayload) {
    const device = getDevice();
    const portalOffline = PORTAL_PONTO_MODE && String(device?.identificador_unico || '').startsWith('portal-web-');
    if ((!isKioskDevice() && !portalOffline) || !window.KioskOfflineFace) {
        return {
            modo: 'rejeitado',
            mensagem: 'A contingência facial local está disponível somente no quiosque fixo ou no Portal autorizado.'
        };
    }
    const payload = {
        ...basePayload,
        validacao_status: 'aprovado_offline',
        confianca: reconhecimento.confianca ?? basePayload.confianca,
        reconhecimento_token: '',
        modo: 'offline',
        observacao: 'Reconhecimento facial local do quiosque fixo; prova revalidada no servidor.',
        foto_data_url: reconhecimento.frontalDataUrl
    };
    payload.offline_pacote = await window.KioskOfflineFace.buildSignedProof(
        device,
        reconhecimento,
        payload
    );
    await queuePunch(payload);
    setSyncFlowState(serverAvailable() ? 'salvo_localmente' : 'aguardando_conexao', {pending: 1});
    void updatePendingQueueStatus().catch(() => {
        setTerminalFeedback('Batida salva. O envio automático continuará em segundo plano.', 'warning');
    });
    setPunchCooldown(funcionario);
    void logKioskEvent(
        'batida_local_confirmada_no_aparelho',
        {mensagem: 'Registro cifrado relido e confirmado no IndexedDB.'},
        {uuid_batida: payload.uuid_batida}
    );
    schedulePendingQueueSync({resetBackoff: true});
    return {
        modo: 'salvo-localmente',
        uuid_batida: payload.uuid_batida,
        mensagem: 'Ponto salvo neste aparelho. O envio automático será retomado em poucos segundos.'
    };
}

function askExitConfirmation(message) {
    document.getElementById('confirm-exit-message').textContent = message;
    showView('view-confirm-exit');
    const noButton = document.getElementById('btn-confirm-exit-no');
    const yesButton = document.getElementById('btn-confirm-exit-yes');
    noButton.focus();
    return new Promise(resolve => {
        // Quiosque compartilhado: sem resposta, nada é registrado.
        const timer = setTimeout(() => answer(false), CONFIRM_EXIT_TIMEOUT_MS);
        const answer = value => {
            clearTimeout(timer);
            noButton.onclick = null;
            yesButton.onclick = null;
            resolve(value);
        };
        noButton.onclick = () => answer(false);
        yesButton.onclick = () => answer(true);
    });
}

async function registerPunch(funcionario, reconhecimento = {}) {
    if (pairingRefreshInFlight) await pairingRefreshInFlight;
    if (!portalAccessReady()) return {modo: 'rejeitado', mensagem: portalAccessMessage};
    const device = getDevice();
    const offlineFacial = reconhecimento.status === 'aprovado_offline';
    const attempt = ensurePunchAttempt();
    if (
        (reconhecimento.uuid_batida && String(reconhecimento.uuid_batida) !== attempt.uuid_batida)
        || (reconhecimento.data_hora_local
            && String(reconhecimento.data_hora_local) !== attempt.data_hora_local)
    ) {
        return {
            modo: 'rejeitado',
            mensagem: 'A captura facial nao pertence a esta tentativa de batida. Tire uma nova foto.'
        };
    }
    const localCooldown = cooldownMessage(funcionario);
    if (localCooldown) {
        return {modo: 'rejeitado', mensagem: localCooldown};
    }
    let localizacao = lastPunchLocation;
    if (!localizacao || localizacao.localizacao_status !== 'obtida') {
        localizacao = await capturePunchLocation();
    }
    if ((PORTAL_PONTO_MODE || isMobileOrTablet()) && localizacao.localizacao_status !== 'obtida') {
        return {
            modo: 'rejeitado',
            mensagem: 'Ative a localização do celular para registrar o ponto. O GPS é obrigatório na batida mobile.'
        };
    }
    if (!validateObraLocalRequirement(localizacao)) {
        return {
            modo: 'rejeitado',
            mensagem: 'Informe a obra/local antes de bater ponto fora do quiosque fixo.'
        };
    }
    const obraLocal = document.getElementById('obra-local').value.trim();
    const portalGpsLease = PORTAL_PONTO_MODE
        && ['portal_capturada_lease_10m', 'portal_compartilhada_10m'].includes(
            String(localizacao.localizacao_origem || '')
        );
    const payload = {
        identificador_unico: device.identificador_unico,
        chave: device.chave,
        uuid_batida: attempt.uuid_batida,
        funcionario_id_sistema: funcionario.funcionario_id_sistema,
        data_hora_local: attempt.data_hora_local,
        timezone_dispositivo: attempt.timezone_dispositivo,
        ultima_hora_servidor_conhecida: localStorage.getItem(LAST_SERVER_TIME_KEY) || '',
        tipo_sugerido: 'auto',
        validacao_status: reconhecimento.status || 'aprovado',
        confianca: reconhecimento.confianca ?? 0.92,
        reconhecimento_token: reconhecimento.reconhecimento_token || '',
        modo: offlineFacial || !serverAvailable() ? 'offline' : 'online',
        status_revisao: 'pendente',
        obra_local: obraLocal,
        observacao: offlineFacial
            ? 'Reconhecimento facial local do quiosque fixo, validado pela foto cadastrada.'
            : (serverAvailable() ? 'Batida mobile online.' : 'Batida mobile offline.'),
        geolocalizacao_justificativa: portalGpsLease
            ? `Localizacao da obra valida por 10 minutos neste aparelho; capturada em ${localizacao.localizacao_capturada_em}.`
            : isFixedGpsMode()
            ? 'Localização fixa do tablet reutilizada; sem rastreamento contínuo.'
            : requiresObraLocalForExternalPunch(localizacao)
                ? `Obra/local informado: ${obraLocal}.`
            : '',
        ...localizacao,
        // Portal offline: a foto segue cifrada na fila para o servidor validar
        // o rosto na sincronizacao (fluxo online do reconhecimento, atrasado).
        ...(PORTAL_PONTO_MODE && !serverAvailable() && capturedImageData
            ? {foto_data_url: capturedImageData}
            : {})
    };
    if (offlineFacial) {
        return saveSignedOfflinePunch(funcionario, reconhecimento, payload);
    }
    if (!serverAvailable()) {
        if (isKioskDevice() && !offlineFacial) {
            return {
                modo: 'rejeitado',
                mensagem: 'Sem internet, o quiosque aceita somente batida facial validada pela contingência segura.'
            };
        }
        await queuePunch(payload);
        setSyncFlowState('aguardando_conexao', {pending: 1});
        void updatePendingQueueStatus().catch(error => {
            setTerminalFeedback('Batida salva com segurança. O envio automático continuará em segundo plano.', 'warning');
        });
        setPunchCooldown(funcionario);
        await logKioskEvent(
            'batida_offline_confirmada_no_aparelho',
            {mensagem: 'Registro cifrado relido e confirmado no IndexedDB.'},
            {uuid_batida: payload.uuid_batida}
        );
        schedulePendingQueueSync({resetBackoff: true});
        return {
            modo: 'offline',
            uuid_batida: payload.uuid_batida,
            mensagem: 'Ponto salvo neste aparelho. O envio ao servidor ocorrerá em poucos segundos quando houver conexão.'
        };
    }
    try {
        setSyncFlowState('enviando');
        const sendPunch = extra => fetchSyncApi(pontoApiPath('batidas'), {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({...payload, ...extra})
        }).then(readJson);
        let data;
        try {
            // Página antiga em cache não tem a tela da pergunta.
            data = await sendPunch({
                aceita_confirmacao: Boolean(document.getElementById('view-confirm-exit'))
            });
        } catch (error) {
            if (error.status !== 409 || error.code !== 'confirmar_saida') throw error;
            if (!await askExitConfirmation(error.message)) {
                setSyncFlowState('sincronizado');
                return {
                    modo: 'rejeitado',
                    mensagem: 'Saída não registrada. A sua entrada continua valendo.'
                };
            }
            data = await sendPunch({});
        }
        if (data.batida && data.batida.data_hora_servidor) {
            localStorage.setItem(LAST_SERVER_TIME_KEY, data.batida.data_hora_servidor);
        }
        if (isFixedGpsMode() && data.batida?.latitude !== null && data.batida?.longitude !== null) {
            cacheFixedLocation({
                latitude: data.batida.latitude,
                longitude: data.batida.longitude,
                precisao_metros: data.batida.precisao_metros,
                localizacao_capturada_em: data.batida.localizacao_capturada_em
            });
        }
        const statusAplicacao = String(data.batida?.status_aplicacao || '');
        if (!validAppliedReceipt(data.batida, payload.uuid_batida, payload.data_hora_local)) {
            await logKioskEvent(
                'batida_online_sem_recibo_aplicado',
                {status: statusAplicacao || 'ausente'},
                {nivel: 'error', uuid_batida: payload.uuid_batida}
            );
            if (!isKioskDevice()) {
                await queuePunch({
                    ...payload,
                    modo: 'offline',
                    observacao: `Aguardando recibo oficial aplicado (status: ${statusAplicacao || 'ausente'}).`
                });
                setPunchCooldown(funcionario);
                setSyncFlowState('salvo_localmente', {pending: 1});
                void updatePendingQueueStatus().catch(() => null);
                schedulePendingQueueSync({resetBackoff: true});
                return {
                    modo: 'offline',
                    uuid_batida: payload.uuid_batida,
                    recibo_aplicado: false,
                    mensagem: 'Batida preservada neste aparelho e aguardando recibo oficial aplicado.'
                };
            }
            return {
                modo: 'rejeitado',
                mensagem: `O servidor recebeu a batida ${payload.uuid_batida}, mas não confirmou a aplicação no ponto oficial. Procure o RH.`
            };
        }
        setPunchCooldown(funcionario);
        setSyncFlowState('sincronizado');
        return {
            modo: offlineFacial ? 'offline-sincronizado' : 'online',
            uuid_batida: payload.uuid_batida,
            recibo_aplicado: true,
            avisos: data.batida?.avisos || [],
            nsr: data.batida?.nsr || null,
            mensagem: offlineFacial
                ? 'Batida offline sincronizada e aplicada automaticamente no ponto oficial.'
                : reconhecimento.status === 'aprovado'
                ? (isFixedGpsMode()
                    ? 'Batida facial gravada no ponto oficial com a localização fixa do tablet.'
                    : 'Batida facial gravada no ponto oficial com localização GPS.')
                : 'Batida registrada no histórico do tablet com localização GPS.'
        };
    } catch (error) {
        // 503 com batida_registrada: o servidor ja persistiu a batida, mas ela
        // nao aplicou no ponto oficial (ex.: dia completo). Nao reenfileirar:
        // isso prendia a fila em "pendente" para sempre.
        if (error.status === 503
            && error.code === 'ponto_principal_indisponivel'
            && error.body?.batida_registrada) {
            const batida = error.body.batida || {};
            await logKioskEvent(
                'batida_registrada_sem_aplicacao',
                {
                    status_aplicacao: String(batida.status_aplicacao || ''),
                    erro_aplicacao: String(batida.erro_aplicacao || '').slice(0, 500),
                    mapeamento_observacao: String(batida.mapeamento_observacao || '').slice(0, 500)
                },
                {nivel: 'warning', uuid_batida: payload.uuid_batida}
            );
            setSyncFlowState('salvo_localmente', {pending: lastKnownPendingCount});
            return {
                modo: 'registrada_sem_aplicacao',
                uuid_batida: payload.uuid_batida,
                recibo_aplicado: false,
                mensagem: 'Esta batida já foi registrada, mas ainda não entrou no ponto oficial. Se o dia já estiver completo, procure o RH.'
            };
        }
        if (error.status && error.status < 500) {
            if (error.status === 409 && error.code === 'batida_recente') {
                setPunchCooldown(funcionario);
                return {
                    modo: 'rejeitado',
                    mensagem: error.message
                };
            }
            const serverMessage = String(error.message || '').trim();
            return {
                modo: 'rejeitado',
                mensagem: serverMessage && !/^Erro \d{3}$/.test(serverMessage)
                    ? serverMessage
                    : 'Esta batida não foi autorizada. Verifique o cadastro com o RH.'
            };
        }
        if (isKioskDevice() && !offlineFacial) {
            try {
                const receipt = await fetchPunchReceipt(
                    device,
                    payload.uuid_batida,
                    payload.data_hora_local
                );
                localStorage.setItem(LAST_SERVER_TIME_KEY, receipt.data_hora_servidor);
                setPunchCooldown(funcionario);
                setSyncFlowState('sincronizado');
                void logKioskEvent(
                    'batida_online_confirmada_por_recibo',
                    {},
                    {uuid_batida: payload.uuid_batida}
                );
                return {
                    modo: 'online',
                    uuid_batida: payload.uuid_batida,
                    recibo_aplicado: true,
                    mensagem: 'Batida confirmada no ponto oficial.'
                };
            } catch (_receiptError) {
                // Sem recibo conclusivo: salva a mesma UUID com prova facial local.
            }
            if (isFixedGpsMode() && window.KioskOfflineFace) {
                try {
                    const localRecognition = await window.KioskOfflineFace.recognizeOffline(
                        capturedImageData,
                        device
                    );
                    if (
                        Number(localRecognition.funcionario_id_sistema)
                        !== Number(funcionario.funcionario_id_sistema)
                    ) {
                        return {
                            modo: 'rejeitado',
                            mensagem: 'A validação local identificou outra pessoa. Faça uma nova captura.'
                        };
                    }
                    return await saveSignedOfflinePunch(funcionario, localRecognition, payload);
                } catch (fallbackError) {
                    return {
                        modo: 'rejeitado',
                        mensagem: friendlyEmployeeError(
                            fallbackError,
                            'O servidor não confirmou a batida e a contingência local não pôde salvá-la. Tente novamente.'
                        )
                    };
                }
            }
            return {
                modo: 'rejeitado',
                mensagem: 'O servidor não confirmou a batida. Tente novamente.'
            };
        }
        await queuePunch({...payload, modo: 'offline', observacao: `Fila offline: ${error.message}`});
        setSyncFlowState('aguardando_conexao', {pending: 1});
        void updatePendingQueueStatus().catch(statusError => {
            setTerminalFeedback(
                `Batida salva, mas a fila nao pôde ser atualizada na tela: ${statusError.message}`,
                'warning'
            );
        });
        setPunchCooldown(funcionario);
        await logKioskEvent(
            'batida_enfileirada_apos_falha_de_rede',
            {erro: error.message || 'Falha de rede.'},
            {nivel: 'warning', uuid_batida: payload.uuid_batida}
        );
        schedulePendingQueueSync({resetBackoff: true});
        return {
            modo: 'offline',
            uuid_batida: payload.uuid_batida,
            mensagem: 'Ponto salvo com segurança neste aparelho. O envio será retomado automaticamente quando houver conexão.'
        };
    }
}

