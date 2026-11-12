function escPref(s) {
    return String(s || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

function setPortalTheme(mode) {
    const root = document.documentElement;
    if (mode === 'system') {
        localStorage.removeItem('theme');
        const dark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
        if (dark) root.setAttribute('data-theme', 'dark');
        else root.removeAttribute('data-theme');
    } else if (mode === 'dark') {
        localStorage.setItem('theme', 'dark');
        root.setAttribute('data-theme', 'dark');
    } else {
        localStorage.setItem('theme', 'light');
        root.removeAttribute('data-theme');
    }
    updateThemeButtons();
}

function updateThemeButtons() {
    const stored = localStorage.getItem('theme');
    const mode = stored === 'dark' ? 'dark' : (stored === 'light' ? 'light' : 'system');
    const labels = { light: 'Tema claro', dark: 'Tema escuro', system: 'Seguir o sistema' };
    const lab = document.getElementById('pref-theme-label');
    if (lab) lab.textContent = labels[mode] || mode;
    ['light', 'dark', 'system'].forEach((m) => {
        const btn = document.getElementById('pref-theme-' + m);
        if (!btn) return;
        btn.classList.toggle('active', m === mode);
    });
}

/** Nome legivel a partir do User-Agent (evita string Mozilla/5.0...) */
function deviceLabel(ua, clientName) {
    if (clientName && String(clientName).trim()) {
        return String(clientName).trim().slice(0, 48);
    }
    const s = String(ua || '');
    if (!s.trim()) return 'Dispositivo desconhecido';
    const low = s.toLowerCase();
    let os = 'Navegador';
    if (/android/i.test(s)) os = 'Android';
    else if (/iphone|ipad|ipod/i.test(s)) os = 'iOS';
    else if (/windows/i.test(s)) os = 'Windows';
    else if (/mac os|macintosh/i.test(s)) os = 'Mac';
    else if (/linux/i.test(s)) os = 'Linux';

    let browser = '';
    if (/edg\//i.test(s)) browser = 'Edge';
    else if (/chrome|crios/i.test(s) && !/edg/i.test(s)) browser = 'Chrome';
    else if (/safari/i.test(s) && !/chrome|crios|android/i.test(low)) browser = 'Safari';
    else if (/firefox|fxios/i.test(s)) browser = 'Firefox';
    else if (/samsungbrowser/i.test(s)) browser = 'Samsung Internet';

    if (browser) return `${browser} · ${os}`;
    return os.length > 40 ? os.slice(0, 37) + '…' : os;
}

function fmtWhen(iso) {
    const raw = String(iso || '').trim();
    if (!raw) return '';
    try {
        const d = new Date(raw.includes('T') ? raw : raw.replace(' ', 'T'));
        if (Number.isNaN(d.getTime())) return raw.slice(0, 16).replace('T', ' ');
        return d.toLocaleString('pt-BR', {
            day: '2-digit', month: '2-digit', year: 'numeric',
            hour: '2-digit', minute: '2-digit',
        });
    } catch (_) {
        return raw.slice(0, 16).replace('T', ' ');
    }
}

async function portalCarregarSessoes() {
    const box = document.getElementById('pref-sessoes-list');
    if (!box) return;
    try {
        const r = await fetch('/api/v1/sessoes');
        const data = await appReadJson(r);
        const items = data.data || [];
        if (!items.length) {
            box.innerHTML = '<div class="fa-pref-empty">Nenhuma sessão registrada.<br>Faça logout e login de novo.</div>';
            return;
        }
        box.innerHTML = items.map((s) => {
            const title = deviceLabel(s.user_agent, s.client_name);
            const ch = String(s.channel || 'web').toLowerCase();
            const canal = ch === 'api'
                ? `<span class="badge text-bg-primary">API</span>`
                : `<span class="badge text-bg-secondary">Web</span>`;
            const atual = s.atual
                ? `<span class="badge text-bg-success">Este aparelho</span>`
                : '';
            const when = fmtWhen(s.last_seen_at || s.created_at);
            const ip = s.ip ? ` · IP ${escPref(s.ip)}` : '';
            const action = s.atual
                ? ''
                : `<button type="button" class="btn btn-sm btn-outline-danger flex-shrink-0" data-app-event="click" data-app-action="portalRevogarSessao" data-app-args="[${Number(s.id)}]" title="Encerrar">Encerrar</button>`;
            return `
            <article class="fa-pref-sess ${s.atual ? 'atual' : ''}">
                <div class="fa-pref-sess-top">
                    <div class="fa-pref-sess-title">${escPref(title)}</div>
                    ${action}
                </div>
                <div class="fa-pref-sess-meta">${when ? 'Último acesso: ' + escPref(when) : ''}${ip}</div>
                <div class="fa-pref-sess-badges">${canal}${atual}</div>
            </article>`;
        }).join('');
    } catch (err) {
        box.innerHTML = `<div class="fa-pref-empty text-danger">${escPref(err.message || 'Erro')}</div>`;
    }
}

async function portalRevogarSessao(id) {
    if (!await window.showConfirm('Encerrar esta sessão no outro aparelho?')) return;
    const r = await fetch(`/api/v1/sessoes/${id}`, {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken || '' },
        body: '{}',
    });
    if (!r.ok) {
        const data = await r.json().catch(() => ({}));
        showToast(data.error?.message || data.message || data.error || 'Falha ao revogar', 'error');
        return;
    }
    portalCarregarSessoes();
}

async function portalRevogarOutras() {
    if (!await window.showConfirm('Encerrar o acesso em todos os outros aparelhos?')) return;
    const r = await fetch('/api/v1/sessoes?escopo=outras', {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken || '' },
        body: '{}',
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
        showToast(data.error?.message || data.message || data.error || 'Falha', 'error');
        return;
    }
    portalCarregarSessoes();
}

function updatePushPrefStatus() {
    const el = document.getElementById('pref-push-status');
    const btn = document.getElementById('pref-push-btn');
    if (!el) return;
    if (!('Notification' in window) || !('serviceWorker' in navigator)) {
        el.textContent = 'Este aparelho não suporta Web Push.';
        if (btn) btn.disabled = true;
        return;
    }
    const perm = Notification.permission;
    if (perm === 'granted') {
        el.textContent = 'Notificações permitidas neste aparelho.';
        if (btn) {
            btn.innerHTML = '<i class="bi bi-bell-fill me-1"></i>Reativar / atualizar';
        }
    } else if (perm === 'denied') {
        el.textContent = 'Bloqueadas nas configurações do navegador/sistema.';
        if (btn) btn.disabled = true;
    } else {
        el.textContent = 'Ainda não ativadas. Toque em Ativar push.';
        if (btn) {
            btn.innerHTML = '<i class="bi bi-bell-fill me-1"></i>Ativar push';
        }
    }
}

document.addEventListener('DOMContentLoaded', () => {
    updateThemeButtons();
    updatePushPrefStatus();
    portalCarregarSessoes();
});
