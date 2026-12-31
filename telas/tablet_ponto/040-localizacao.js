function setGpsStatus(label, state = '') {
    const pill = document.getElementById('gps-pill');
    pill.textContent = label;
    pill.classList.toggle('online', state === 'ok');
    pill.classList.toggle('offline', state === 'error');
}

function updateGpsMap(localizacao) {
    const latitude = Number(localizacao?.latitude);
    const longitude = Number(localizacao?.longitude);
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return;

    const coordinates = `${latitude.toFixed(6)},${longitude.toFixed(6)}`;
    const encodedCoordinates = encodeURIComponent(coordinates);
    const frame = document.getElementById('tablet-gps-map-frame');
    const placeholder = document.getElementById('tablet-gps-map-placeholder');
    const link = document.getElementById('tablet-gps-map-link');

    const standaloneShell = Boolean(window.KioskNative?.isStandaloneShell?.());
    if (frame.dataset.locationKey !== coordinates) {
        frame.src = `https://maps.google.com/maps?q=${encodedCoordinates}&z=18&t=k&output=embed`;
        frame.dataset.locationKey = coordinates;
    }
    frame.hidden = false;
    placeholder.hidden = true;
    link.href = `https://www.google.com/maps/search/?api=1&query=${encodedCoordinates}`;
    link.hidden = standaloneShell;
}

async function refreshGpsCoordinates() {
    setTerminalFeedback(isFixedGpsMode() ? 'Definindo localização fixa...' : 'Atualizando GPS...');
    const localizacao = await capturePunchLocation();
    if (localizacao.localizacao_status === 'obtida') {
        lastPunchLocation = localizacao;
        const precision = Math.max(1, Math.round(localizacao.precisao_metros));
        const portalLeaseMinutes = portalGpsLeaseMinutes(localizacao);
        setGpsStatus(
            portalLeaseMinutes
                ? `GPS compartilhado · ${portalLeaseMinutes} min`
                : `GPS pronto: ±${precision} m`,
            'ok'
        );
        setTerminalFeedback(
            isFixedGpsMode()
                ? `Localização fixa salva com precisão ±${precision} m. As próximas batidas reutilizarão este ponto.`
                : portalLeaseMinutes
                    ? `Localização da obra pronta neste aparelho por mais ${portalLeaseMinutes} minuto(s), para as próximas batidas do grupo.`
                : `GPS atualizado com precisão ±${precision} m. Agora pode bater o ponto.`,
            ''
        );
    } else {
        setTerminalFeedback(localizacao.localizacao_erro || 'Não foi possível atualizar o GPS.', 'warning');
    }
}

function geolocationFailure(error) {
    const code = Number(error?.code || 0);
    if (code === 1) {
        return {
            localizacao_status: 'permissao_negada',
            localizacao_erro: 'Permissao de localizacao negada.'
        };
    }
    if (code === 2) {
        return {
            localizacao_status: 'indisponivel',
            localizacao_erro: 'Localizacao indisponivel no aparelho.'
        };
    }
    if (code === 3) {
        return {
            localizacao_status: 'timeout',
            localizacao_erro: 'Tempo esgotado ao obter localizacao.'
        };
    }
    return {
        localizacao_status: 'erro',
        localizacao_erro: error?.message || 'Falha ao obter localizacao.'
    };
}

function normalizeGeoPosition(position) {
    return {
        latitude: Number(position.coords.latitude),
        longitude: Number(position.coords.longitude),
        precisao_metros: Number(position.coords.accuracy || 0),
        localizacao_status: 'obtida',
        localizacao_capturada_em: new Date(position.timestamp || Date.now()).toISOString(),
        localizacao_erro: ''
    };
}

function clearPortalGpsLease() {
    try {
        sessionStorage.removeItem(PORTAL_GPS_LEASE_KEY);
    } catch (_error) {
        // O navegador pode bloquear storage; nesse caso o GPS segue por batida.
    }
}

function readPortalGpsLease() {
    if (!PORTAL_PONTO_MODE) return null;
    try {
        const lease = JSON.parse(sessionStorage.getItem(PORTAL_GPS_LEASE_KEY) || 'null');
        const expiresAt = Date.parse(lease?.expira_em || '');
        const capturedAt = Date.parse(lease?.localizacao_capturada_em || '');
        const latitude = Number(lease?.latitude);
        const longitude = Number(lease?.longitude);
        if (!Number.isFinite(expiresAt) || expiresAt <= Date.now()
            || !Number.isFinite(capturedAt) || capturedAt > Date.now() + 60_000
            || !Number.isFinite(latitude) || !Number.isFinite(longitude)) {
            clearPortalGpsLease();
            return null;
        }
        return {
            latitude,
            longitude,
            precisao_metros: Number(lease.precisao_metros || 0),
            localizacao_status: 'obtida',
            localizacao_capturada_em: new Date(capturedAt).toISOString(),
            localizacao_erro: '',
            localizacao_origem: 'portal_compartilhada_10m',
            localizacao_lease_expira_em: new Date(expiresAt).toISOString()
        };
    } catch (_error) {
        clearPortalGpsLease();
        return null;
    }
}

function savePortalGpsLease(localizacao) {
    if (!PORTAL_PONTO_MODE || localizacao?.localizacao_status !== 'obtida') return localizacao;
    const capturedAt = Date.parse(localizacao.localizacao_capturada_em || '') || Date.now();
    const expiresAt = Math.min(Date.now(), capturedAt) + PORTAL_GPS_LEASE_MS;
    const lease = {
        latitude: Number(localizacao.latitude),
        longitude: Number(localizacao.longitude),
        precisao_metros: Number(localizacao.precisao_metros || 0),
        localizacao_capturada_em: new Date(capturedAt).toISOString(),
        expira_em: new Date(expiresAt).toISOString()
    };
    try {
        sessionStorage.setItem(PORTAL_GPS_LEASE_KEY, JSON.stringify(lease));
    } catch (_error) {
        return localizacao;
    }
    return {
        ...localizacao,
        localizacao_origem: 'portal_capturada_lease_10m',
        localizacao_lease_expira_em: lease.expira_em
    };
}

function portalGpsLeaseMinutes(localizacao) {
    const expiresAt = Date.parse(localizacao?.localizacao_lease_expira_em || '');
    if (!Number.isFinite(expiresAt)) return 0;
    return Math.max(1, Math.ceil((expiresAt - Date.now()) / 60_000));
}

function getBestHighAccuracyPosition() {
    return new Promise(resolve => {
        let bestPosition = null;
        let resolved = false;
        let fallbackTimer = null;
        let maxTimer = null;
        let watchId = null;

        const finish = (result) => {
            if (resolved) return;
            resolved = true;
            if (watchId !== null) navigator.geolocation.clearWatch(watchId);
            clearTimeout(fallbackTimer);
            clearTimeout(maxTimer);
            resolve(result);
        };

        const rememberBest = (position) => {
            if (!bestPosition || Number(position.coords.accuracy || Infinity) < Number(bestPosition.coords.accuracy || Infinity)) {
                bestPosition = position;
                const accuracy = Math.round(Number(position.coords.accuracy || 0));
                setGpsStatus(`Buscando GPS de alta precisão · melhor ±${accuracy} m`);
            }
            if (Number(position.coords.accuracy || Infinity) <= GPS_TARGET_ACCURACY_METERS) {
                finish({position});
            }
        };

        fallbackTimer = setTimeout(() => {
            if (bestPosition) finish({position: bestPosition});
        }, GPS_FALLBACK_WAIT_MS);

        maxTimer = setTimeout(() => {
            finish(bestPosition
                ? {position: bestPosition}
                : {error: {code: 3, message: 'Tempo esgotado ao obter localizacao de alta precisao.'}});
        }, GPS_MAX_WAIT_MS);

        try {
            watchId = navigator.geolocation.watchPosition(
                rememberBest,
                error => finish({error}),
                {
                    enableHighAccuracy: true,
                    timeout: GPS_MAX_WAIT_MS,
                    maximumAge: 0
                }
            );
        } catch (error) {
            finish({error});
        }
    });
}

async function capturePunchLocation() {
    const localizacaoFixa = getSavedFixedLocation();
    if (localizacaoFixa) {
        setGpsStatus('GPS fixo salvo', 'ok');
        updateGpsMap(localizacaoFixa);
        return localizacaoFixa;
    }
    const portalLease = readPortalGpsLease();
    if (portalLease) {
        const remaining = portalGpsLeaseMinutes(portalLease);
        setGpsStatus(`GPS compartilhado · ${remaining} min`, 'ok');
        setTerminalFeedback(
            `Localizacao da obra reutilizada neste aparelho. Valida por mais ${remaining} minuto(s).`
        );
        updateGpsMap(portalLease);
        return portalLease;
    }
    setGpsStatus('Obtendo GPS...');
    if (!window.isSecureContext && !['localhost', '127.0.0.1'].includes(window.location.hostname)) {
        const result = {
            localizacao_status: 'contexto_inseguro',
            localizacao_erro: 'GPS exige acesso HTTPS no celular.'
        };
        setGpsStatus('GPS exige HTTPS', 'error');
        return result;
    }
    if (!navigator.geolocation) {
        const result = {
            localizacao_status: 'indisponivel',
            localizacao_erro: 'Geolocalizacao nao suportada pelo navegador.'
        };
        setGpsStatus('GPS indisponível', 'error');
        return result;
    }

    if (navigator.permissions && navigator.permissions.query) {
        try {
            const status = await navigator.permissions.query({name: 'geolocation'});
            if (status.state === 'denied') {
                setGpsStatus('GPS negado', 'error');
                return {
                    localizacao_status: 'permissao_negada',
                    localizacao_erro: 'Permissao de localizacao negada.'
                };
            }
        } catch (ignore) {
            // permissions API não disponível / não suportada
        }
    }

    const best = await getBestHighAccuracyPosition();
    if (best.position) {
        let result = normalizeGeoPosition(best.position);
        result = savePortalGpsLease(result);
        const accuracy = Math.round(result.precisao_metros);
        if (isFixedGpsMode()) cacheFixedLocation(result);
        setGpsStatus(
            PORTAL_PONTO_MODE
                ? `GPS da obra · 10 min · ±${accuracy} m`
                : `GPS alta precisão · ±${accuracy} m`,
            'ok'
        );
        updateGpsMap(result);
        return result;
    }
    const result = geolocationFailure(best.error);
    setGpsStatus(result.localizacao_erro || 'GPS não autorizado', 'error');
    return result;
}

async function ensureLocationBeforeCamera() {
    setTerminalFeedback('Atualizando GPS antes da foto...');
    const localizacao = await capturePunchLocation();
    if (localizacao.localizacao_status !== 'obtida') {
        showFailure(
            `Atualize a localização do dispositivo antes de capturar a foto. ${localizacao.localizacao_erro || ''}`.trim(),
            'GPS OBRIGATÓRIO',
            false
        );
        return false;
    }
    lastPunchLocation = localizacao;
    if (!validateObraLocalRequirement(localizacao)) {
        return false;
    }
    return true;
}

function clearLastPunchLocation() {
    lastPunchLocation = null;
}

