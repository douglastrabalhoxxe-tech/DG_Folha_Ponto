function isKioskDevice() {
    return Boolean(getDevice()?.dispositivo?.modo_kiosk);
}

function serverAvailable() {
    try {
        if (window.KioskNative?.hasServerConnection) {
            return Boolean(window.KioskNative.hasServerConnection());
        }
    } catch (error) {
        return false;
    }
    return navigator.onLine;
}

function serverConnectionLabel() {
    try {
        const mode = String(window.KioskNative?.connectionMode?.() || '');
        if (mode === 'local') return 'Online pela rede local';
        if (mode === 'public') return 'Online pela internet';
    } catch (error) {
        // O navegador comum nao possui a ponte nativa.
    }
    return serverAvailable() ? 'Online' : 'Offline: batidas salvas no aparelho';
}

function isInstalledDisplayMode() {
    return window.matchMedia('(display-mode: fullscreen)').matches
        || window.matchMedia('(display-mode: standalone)').matches
        || window.navigator.standalone === true;
}

function isNativeKioskApp() {
    return typeof window.KioskNative?.isLocalMode === 'function';
}

function isFullscreenActive() {
    return isNativeKioskApp()
        || Boolean(document.fullscreenElement)
        || isInstalledDisplayMode();
}

function isPortraitOrientation() {
    return window.matchMedia('(orientation: portrait)').matches;
}

function updateTerminalModeUi() {
    const kiosk = isKioskDevice();
    const gate = document.getElementById('terminal-mode-gate');
    const message = document.getElementById('terminal-mode-message');
    const button = document.getElementById('btn-ativar-terminal');
    document.body.classList.toggle('kiosk-device', kiosk);
    if (!kiosk) {
        gate.classList.remove('active');
        return;
    }
    const fullscreen = isFullscreenActive();
    const portrait = isPortraitOrientation();
    gate.classList.toggle('active', !fullscreen || !portrait);
    if (!portrait) {
        message.textContent = 'Gire o aparelho para a posicao vertical. O terminal foi configurado somente para retrato.';
        button.textContent = fullscreen ? 'Tentar manter vertical' : 'Ativar tela cheia e vertical';
    } else {
        message.textContent = 'Toque abaixo para remover as barras do navegador e manter o terminal em tela cheia.';
        button.textContent = 'Ativar tela cheia';
    }
}

async function enterTerminalMode() {
    if (!isKioskDevice()) return true;
    try {
        if (!isFullscreenActive() && document.documentElement.requestFullscreen) {
            await document.documentElement.requestFullscreen({navigationUI: 'hide'});
        }
    } catch (error) {
        // O navegador pode exigir novo toque; o painel permanece visivel.
    }
    try {
        if (screen.orientation?.lock) {
            await screen.orientation.lock('portrait-primary');
        }
    } catch (error) {
        // Android aplica o bloqueio no PWA/APK; no navegador orientamos o giro.
    }
    updateTerminalModeUi();
    return isFullscreenActive() && isPortraitOrientation();
}

function stopSuccessAutoReturn() {
    if (successReturnInterval) clearInterval(successReturnInterval);
    if (successReturnTimeout) clearTimeout(successReturnTimeout);
    successReturnInterval = null;
    successReturnTimeout = null;
    successReturnDeadline = 0;
}

function updateSuccessCountdown() {
    const countdown = document.getElementById('success-countdown');
    if (!countdown || !successReturnDeadline) return;
    const remaining = Math.max(
        0,
        Math.ceil((successReturnDeadline - Date.now()) / 1000)
    );
    countdown.textContent = String(remaining);
    if (remaining === 0) resetHome();
}

function startSuccessAutoReturn() {
    stopSuccessAutoReturn();
    successReturnDeadline = Date.now() + SUCCESS_AUTO_RETURN_MS;
    updateSuccessCountdown();
    successReturnInterval = setInterval(updateSuccessCountdown, 250);
    successReturnTimeout = setTimeout(resetHome, SUCCESS_AUTO_RETURN_MS);
}

function showView(viewId) {
    if (PORTAL_PONTO_MODE && viewId === 'view-pairing') viewId = 'view-home';
    if (viewId !== 'view-success') stopSuccessAutoReturn();
    document.getElementById('terminal-card').hidden = false;
    document.getElementById('camera-shell').classList.remove('active');
    document.querySelectorAll('.tablet-view').forEach(view => {
        view.classList.toggle('active', view.id === viewId);
    });
}

function hasActiveResultView() {
    return Boolean(
        document.getElementById('view-success')?.classList.contains('active')
        || document.getElementById('view-failure')?.classList.contains('active')
        || document.getElementById('view-confirm-exit')?.classList.contains('active')
    );
}

function showHomeUnlessResultActive() {
    if (!hasActiveResultView()) showView('view-home');
}

function showCamera() {
    document.getElementById('terminal-card').hidden = true;
    document.getElementById('camera-shell').classList.add('active');
}

function updateTabletClock() {
    const now = new Date();
    document.getElementById('tablet-time').textContent = now.toLocaleTimeString('pt-BR', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit'
    });
    document.getElementById('tablet-date').textContent = now.toLocaleDateString('pt-BR', {
        weekday: 'long',
        day: '2-digit',
        month: 'long',
        year: 'numeric'
    });
}

function updateNetworkStatus() {
    const pill = document.getElementById('network-pill');
    const online = serverAvailable();
    pill.classList.toggle('online', online);
    pill.classList.toggle('offline', !online);
    pill.textContent = serverConnectionLabel();
}

