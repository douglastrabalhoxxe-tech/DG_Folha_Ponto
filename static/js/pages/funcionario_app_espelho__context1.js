const __page_context_funcionario_app_espelho__context1 = JSON.parse(document.getElementById('js-context-funcionario_app_espelho-1').dataset.values);
const __context_value_funcionario_app_espelho__context1 = (index) => __page_context_funcionario_app_espelho__context1[index];

const ESPELHO_FID = __context_value_funcionario_app_espelho__context1(0);
const ESPELHO_MES = __context_value_funcionario_app_espelho__context1(1);
const ESPELHO_ANO = __context_value_funcionario_app_espelho__context1(2);
const AUTO_ACEITAR = __context_value_funcionario_app_espelho__context1(3);
const TERMO_CIENCIA = __context_value_funcionario_app_espelho__context1(4);
const PODE_ASSINAR = __context_value_funcionario_app_espelho__context1(5);
const ESPELHO_RETORNO_URL = __context_value_funcionario_app_espelho__context1(6);

function setEspelhoFeedback(msg, type) {
    const el = document.getElementById('espelho-feedback');
    if (!el) return;
    const map = { muted: 'var(--text-secondary)', success: 'var(--success)', danger: 'var(--danger)', warning: 'var(--warning)' };
    el.style.color = map[type] || map.muted;
    el.textContent = msg || '';
}

function atualizarBotaoAceite() {
    const btn = document.getElementById('btn-aceitar-espelho');
    const ck = document.getElementById('termo-ciencia-check');
    if (!btn) return;
    if (!PODE_ASSINAR) {
        btn.disabled = true;
        return;
    }
    // Sem checkbox (termo nao renderizado): libera; com checkbox: exige marcado
    btn.disabled = !!(ck && !ck.checked);
}

function coletarInfoDispositivo() {
    const nav = window.navigator || {};
    const scr = window.screen || {};
    const uaData = nav.userAgentData || {};
    return {
        plataforma: nav.platform || '',
        idioma: nav.language || '',
        modelo: uaData.model || '',
        fabricante: uaData.brands && uaData.brands.length ? uaData.brands[0].brand : '',
        user_agent: (nav.userAgent || '').slice(0, 400),
        online: !!nav.onLine,
        touch: !!(nav.maxTouchPoints || 0),
        tela: { largura: scr.width || 0, altura: scr.height || 0, pixel_ratio: window.devicePixelRatio || 1 },
        fuso: (Intl.DateTimeFormat().resolvedOptions().timeZone || ''),
        horario_cliente: new Date().toISOString(),
        url: String(window.location && window.location.href || '').slice(0, 300),
        origem: 'portal_apk'
    };
}

function capturarPosicaoAtual() {
    if (!navigator.geolocation) {
        return Promise.resolve({ disponivel: false, erro: 'geolocation_unsupported' });
    }
    return new Promise(resolve => {
        navigator.geolocation.getCurrentPosition(
            position => {
                resolve({
                    disponivel: true,
                    latitude: Number(position.coords.latitude.toFixed(6)),
                    longitude: Number(position.coords.longitude.toFixed(6)),
                    precisao_m: Number(position.coords.accuracy.toFixed(1)),
                    capturado_em: new Date(position.timestamp || Date.now()).toISOString(),
                });
            },
            error => {
                resolve({
                    disponivel: false,
                    erro: error && error.code ? `geolocation_${error.code}` : 'geolocation_unavailable',
                    mensagem: error && error.message ? String(error.message).slice(0, 200) : '',
                });
            },
            { enableHighAccuracy: true, timeout: 8000, maximumAge: 0 }
        );
    });
}

async function carregarChallengeAssinatura() {
    const response = await fetch(`/api/v1/relatorios/${ESPELHO_FID}/${ESPELHO_MES}/${ESPELHO_ANO}/assinatura/challenge`, {
        headers: { 'X-CSRFToken': window.csrfToken || '' }
    });
    const envelope = await appReadJson(response);
    return envelope.data || {};
}

function capturarFotoFacialAssinatura() {
    if (typeof window.capturarFotoFacialAceite !== 'function') {
        return Promise.reject(new Error('Componente de câmera não carregou. Atualize a página e tente de novo.'));
    }
    return window.capturarFotoFacialAceite({
        title: 'Ciência do espelho',
        subtitle: 'Foto facial para auditoria'
    });
}

async function aceitarEspelhoNoApp() {
    const ck = document.getElementById('termo-ciencia-check');
    if (ck && !ck.checked) {
        setEspelhoFeedback('Marque o termo de ciência antes de continuar.', 'warning');
        document.getElementById('fa-termo-box')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
        return;
    }
    if (!await showConfirm(
        'Confirmar aceite deste espelho?\n\n' +
        'Você declara ter lido o termo de ciência.\n' +
        'Na próxima tela a câmera confere SEU rosto com a biometria cadastrada.\n' +
        'Se for outra pessoa, o aceite é rejeitado.'
    )) return;
    const btn = document.getElementById('btn-aceitar-espelho');
    if (btn) btn.disabled = true;
    setEspelhoFeedback('Abra a câmera na tela seguinte e permita o uso...', 'muted');
    try {
        const foto = await capturarFotoFacialAssinatura();
        setEspelhoFeedback('Enviando aceite...', 'muted');
        const challenge = await carregarChallengeAssinatura();
        const dispositivo = coletarInfoDispositivo();
        dispositivo.gps = await capturarPosicaoAtual();
        const response = await fetch(`/api/v1/relatorios/${ESPELHO_FID}/${ESPELHO_MES}/${ESPELHO_ANO}/assinatura`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken || ''
            },
            body: JSON.stringify({
                autenticacao_aparelho: {
                    type: 'session_challenge',
                    tipo: 'session_challenge',
                    challenge: challenge.challenge,
                    motivo: 'portal_in_app_foto'
                },
                foto_data_url: foto,
                dispositivo,
                observacao: 'Aceite no portal com foto facial e termo de ciência.',
                termo_aceito: true,
                termo_versao: (TERMO_CIENCIA && TERMO_CIENCIA.versao) || ''
            })
        });
        await appReadJson(response);
        setEspelhoFeedback('Espelho aceito e registrado na auditoria.', 'success');
        setTimeout(() => { window.location.href = ESPELHO_RETORNO_URL; }, 900);
    } catch (error) {
        setEspelhoFeedback(String((error && error.message) || error || 'Aceite cancelado.'), 'danger');
        atualizarBotaoAceite();
    }
}

window.addEventListener('load', () => {
    atualizarBotaoAceite();
    if (AUTO_ACEITAR) {
        const btn = document.getElementById('btn-aceitar-espelho');
        if (btn) {
            btn.style.boxShadow = '0 0 0 3px rgba(25,135,84,.45)';
            setEspelhoFeedback('Leia o termo, marque o aceite e toque em Aceitar com foto.', 'muted');
            document.getElementById('fa-termo-box')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }
    }
});

/** Ajusta a area de scroll full-width entre header real e barra inferior. */
function layoutEspelhoScroll() {
    const shell = document.querySelector('.func-app.fa-espelho-shell') || document.querySelector('.func-app');
    const scroll = document.getElementById('fa-espelho-scroll');
    const header = document.querySelector('.fa-header');
    const nav = document.querySelector('.fa-bottom-nav');
    const banner = document.getElementById('portal-push-banner');
    if (!scroll) return;

    if (shell && !shell.classList.contains('fa-espelho-shell')) {
        shell.classList.add('fa-espelho-shell');
    }

    const headerH = header ? Math.ceil(header.getBoundingClientRect().height) : 112;
    let bannerH = 0;
    if (banner && !banner.hidden && banner.offsetParent !== null) {
        bannerH = Math.ceil(banner.getBoundingClientRect().height + 12); /* mt-3 approx */
        shell && shell.classList.add('has-push-banner');
    } else {
        shell && shell.classList.remove('has-push-banner');
    }
    const navH = nav ? Math.ceil(nav.getBoundingClientRect().height) : 76;

    document.documentElement.style.setProperty('--fa-header-h', headerH + 'px');
    document.documentElement.style.setProperty('--fa-push-banner-h', bannerH + 'px');
    document.documentElement.style.setProperty('--fa-bottom-nav-h', navH + 'px');

    // Top/bottom em px garantem hit-area full screen no APK (independe de CSS var cache)
    scroll.style.top = (headerH + bannerH) + 'px';
    scroll.style.bottom = navH + 'px';
    scroll.style.left = '0';
    scroll.style.right = '0';
}

window.addEventListener('load', layoutEspelhoScroll);
window.addEventListener('resize', layoutEspelhoScroll);
window.addEventListener('orientationchange', () => setTimeout(layoutEspelhoScroll, 120));
// Banner de push pode aparecer depois
setTimeout(layoutEspelhoScroll, 300);
setTimeout(layoutEspelhoScroll, 1500);
