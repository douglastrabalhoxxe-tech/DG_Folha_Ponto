/* ═══════════════════════════════════════════════════════════════════════════
   GLOBAL UTILITIES — Toast, Confirm, Escape HTML, Validations
   ═══════════════════════════════════════════════════════════════════════════ */

// ── OFFLINE BANNER (fetch global em static/js/app-core.js) ───────────────
function updateOfflineBanner() {
    const banner = document.getElementById('app-offline-banner');
    if (!banner) return;
    banner.classList.toggle('is-visible', !navigator.onLine);
}

window.addEventListener('online', () => {
    updateOfflineBanner();
    showToast('Conexão restabelecida.', 'success', 2500);
});
window.addEventListener('offline', () => {
    updateOfflineBanner();
    showToast('Você está offline.', 'warning', 4000);
});
updateOfflineBanner();

function mostrarToast(message, type) { showToast(message, type); }

function appEmptyState(title, detail = '', icon = 'bi-inbox') {
    return `
        <div class="app-empty-state">
            <div class="app-empty-icon"><i class="bi ${escHtml(icon)}"></i></div>
            <div>
                <div class="app-empty-title">${escHtml(title)}</div>
                ${detail ? `<div class="app-empty-detail">${escHtml(detail)}</div>` : ''}
            </div>
        </div>
    `;
}

// ── HTML ESCAPE (anti-XSS) ───────────────────────────────────────────────
// A global `escHtml` vem de core/dom-safe.js (incluído no <head> de base.html).
// Antes havia aqui uma variante `textContent -> innerHTML` que NÃO escapava
// aspas e permitia injeção quando o valor ia para dentro de atributos (N-01).
// Não redeclarar: a ratchet tests/test_escape_html_ratchet.py exige a
// implementação canônica única.

// ── SESSION TIMEOUT ──────────────────────────────────────────────────────
const SESSION_TIMEOUT_MINUTES = 10;
const WARNING_BEFORE_TIMEOUT = 1;

let inactivityTimer;
let warningTimer;
let warningShown = false;

function resetInactivityTimer() {
    clearTimeout(inactivityTimer);
    clearTimeout(warningTimer);
    warningShown = false;

    warningTimer = setTimeout(() => {
        if (!warningShown) showTimeoutWarning();
    }, (SESSION_TIMEOUT_MINUTES - WARNING_BEFORE_TIMEOUT) * 60 * 1000);

    inactivityTimer = setTimeout(() => {
        const csrfToken = window.csrfToken ||
            document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '';
        fetch('/logout', {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
                'X-CSRFToken': csrfToken,
                'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8'
            },
            body: new URLSearchParams({csrf_token: csrfToken}),
            redirect: 'follow'
        }).then((response) => {
            window.location.assign(response.url || '/login');
        }).catch(() => {
            // Fallback to a native POST if fetch is unavailable/offline.
            const form = document.createElement('form');
            form.method = 'post';
            form.action = '/logout';
            const token = document.createElement('input');
            token.type = 'hidden';
            token.name = 'csrf_token';
            token.value = csrfToken;
            form.appendChild(token);
            document.body.appendChild(form);
            form.submit();
        });
    }, SESSION_TIMEOUT_MINUTES * 60 * 1000);
}

function showTimeoutWarning() {
    warningShown = true;
    showToast(`Sessão expira em ${WARNING_BEFORE_TIMEOUT} minuto(s) por inatividade. Clique em qualquer lugar para continuar.`, 'warning', 10000);
    document.addEventListener('click', function rmWarning() {
        resetInactivityTimer();
        document.removeEventListener('click', rmWarning);
    }, { once: true });
}

['click', 'mousemove', 'keypress', 'scroll', 'touchstart'].forEach(event => {
    document.addEventListener(event, resetInactivityTimer, true);
});
resetInactivityTimer();

// ── DARK MODE ────────────────────────────────────────────────────────────
const _btnDark = document.getElementById('btn-dark-mode');
if (_btnDark) {
    function updateDarkIcon() {
        const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
        _btnDark.innerHTML = isDark ? '<i class="bi bi-sun"></i>' : '<i class="bi bi-moon"></i>';
    }
    updateDarkIcon();

    _btnDark.addEventListener('click', function() {
        const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
        if (isDark) {
            document.documentElement.removeAttribute('data-theme');
            localStorage.setItem('theme', 'light');
        } else {
            document.documentElement.setAttribute('data-theme', 'dark');
            localStorage.setItem('theme', 'dark');
        }
        updateDarkIcon();
    });
}

// ── FORM VALIDATIONS ─────────────────────────────────────────────────────
function validarEmail(email) {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
}

function validarCPF(cpf) {
    cpf = cpf.replace(/[^\d]/g, '');
    if (cpf.length !== 11 || /^(\d)\1+$/.test(cpf)) return false;
    let soma = 0;
    for (let i = 0; i < 9; i++) soma += parseInt(cpf[i]) * (10 - i);
    let resto = (soma * 10) % 11;
    if (resto === 10) resto = 0;
    if (resto !== parseInt(cpf[9])) return false;
    soma = 0;
    for (let i = 0; i < 10; i++) soma += parseInt(cpf[i]) * (11 - i);
    resto = (soma * 10) % 11;
    if (resto === 10) resto = 0;
    return resto === parseInt(cpf[10]);
}

function validarValorMonetario(valor) {
    const num = parseFloat(valor.replace(',', '.'));
    return !isNaN(num) && num >= 0;
}

// ── KEYBOARD SHORTCUTS ───────────────────────────────────────────────────
document.addEventListener('keydown', function(e) {
    if (e.ctrlKey && e.key === '/') {
        e.preventDefault();
        const btn = document.getElementById('btn-dark-mode');
        if (btn) btn.click();
    }
    if (e.ctrlKey && e.key === 'b') {
        e.preventDefault();
        const btn = document.getElementById('btn-backup');
        if (btn) btn.click();
    }
    if (e.key === 'Escape') {
        const modais = document.querySelectorAll('.modal.show');
        modais.forEach(modal => {
            const bsModal = bootstrap.Modal.getInstance(modal);
            if (bsModal) bsModal.hide();
        });
    }
});

// ── GLOBAL SEARCH ────────────────────────────────────────────────────────
let _funcCache = null;
const _buscaInput = document.getElementById('busca-global');
const _buscaDropdown = document.getElementById('busca-dropdown');
const _layoutContextElement = document.getElementById('layout-js-context');
const _layoutContext = _layoutContextElement.dataset;
const _globalPages = [..._layoutContextElement.querySelectorAll('[data-global-page]')]
    .map((element) => ({...element.dataset}));
const _globalSearchAccess = {
    ponto: _layoutContext.ponto === 'true',
    vales: _layoutContext.vales === 'true',
    analytics: _layoutContext.analytics === 'true'
};

function analyticsQueryAtual() {
    if (window.location.pathname.startsWith('/analytics/')) {
        const query = window.location.search || '';
        if (query) sessionStorage.setItem('analytics:lastQuery', query);
        return query || sessionStorage.getItem('analytics:lastQuery') || '';
    }
    return sessionStorage.getItem('analytics:lastQuery') || '';
}

function aplicarQueryAnalytics(href) {
    if (!href.startsWith('/analytics/')) return href;
    const query = analyticsQueryAtual();
    if (!query) return href;
    const [path, hrefQuery = ''] = href.split('?');
    const params = new URLSearchParams(query);
    const explicit = new URLSearchParams(hrefQuery);
    explicit.forEach((value, key) => params.set(key, value));
    const finalQuery = params.toString();
    return finalQuery ? `${path}?${finalQuery}` : path;
}

document.querySelectorAll('a[data-preserve-filters="analytics"]').forEach(link => {
    link.addEventListener('click', function(e) {
        const href = this.getAttribute('href') || '';
        const novoHref = aplicarQueryAnalytics(href);
        if (novoHref !== href) {
            e.preventDefault();
            window.location.href = novoHref;
        }
    });
});

async function carregarFuncionarios() {
    if (!_funcCache) {
        const r = await fetch('/api/v1/funcionarios', {
            headers: {'X-CSRFToken': window.csrfToken},
            silent: true
        });
        _funcCache = r && r.ok ? (await appReadJson(r)).data || [] : [];
        if (!Array.isArray(_funcCache)) _funcCache = [];
    }
    return _funcCache;
}

if (_buscaInput) {
    let buscaTimeout;
    let buscaActiveIndex = -1;

    function buscaOptions() {
        return [..._buscaDropdown.querySelectorAll('.global-search-option')];
    }

    function setBuscaOpen(open) {
        _buscaDropdown.hidden = !open;
        _buscaInput.setAttribute('aria-expanded', open ? 'true' : 'false');
        if (!open) {
            buscaActiveIndex = -1;
            _buscaInput.removeAttribute('aria-activedescendant');
        }
    }

    function selectBuscaOption(index) {
        const options = buscaOptions();
        if (!options.length) return;
        buscaActiveIndex = (index + options.length) % options.length;
        options.forEach((option, optionIndex) => {
            const active = optionIndex === buscaActiveIndex;
            option.classList.toggle('active', active);
            option.setAttribute('aria-selected', active ? 'true' : 'false');
        });
        const activeOption = options[buscaActiveIndex];
        _buscaInput.setAttribute('aria-activedescendant', activeOption.id);
        activeOption.scrollIntoView({block: 'nearest'});
    }

    _buscaInput.addEventListener('input', function() {
        clearTimeout(buscaTimeout);
        const q = this.value.trim().toLowerCase();

        if (q.length < 2) {
            setBuscaOpen(false);
            return;
        }

        buscaTimeout = setTimeout(async () => {
            const funcs = await carregarFuncionarios();
            const filtrados = funcs.filter(f =>
                f.nome.toLowerCase().includes(q) ||
                (f.cargo || '').toLowerCase().includes(q) ||
                (f.departamento || '').toLowerCase().includes(q) ||
                (f.cpf || '').includes(q.replace(/[^\d]/g, ''))
            ).slice(0, 8);
            const paginas = _globalPages.filter(p =>
                p.titulo.toLowerCase().includes(q) || p.subtitulo.toLowerCase().includes(q)
            ).slice(0, 5);

            if (filtrados.length === 0 && paginas.length === 0) {
                _buscaDropdown.innerHTML = '<div class="dropdown-item text-muted" role="status">Nenhum resultado encontrado</div>';
            } else {
                let optionIndex = 0;
                const optionAttrs = () => {
                    const id = `global-search-option-${optionIndex++}`;
                    return `id="${id}" role="option" aria-selected="false" tabindex="-1"`;
                };
                const funcionariosHtml = filtrados.map(f => `
                    <div class="dropdown-item global-search-item">
                        <div class="me-2">
                            <i class="bi bi-person-circle text-primary"></i>
                        </div>
                        <div class="flex-grow-1">
                            <div class="fw-semibold">${escHtml(f.nome)}</div>
                            <small class="text-muted">${escHtml(f.cargo || 'Sem cargo')} ${f.departamento ? '• ' + escHtml(f.departamento) : ''}</small>
                        </div>
                        <div class="global-search-actions">
                            <a ${optionAttrs()} class="global-search-option" href="/perfil/${f.id}" title="Abrir perfil de ${escHtml(f.nome)}"><i class="bi bi-person"></i></a>
                            ${_globalSearchAccess.ponto ? `<a ${optionAttrs()} class="global-search-option" href="/ponto?fid=${f.id}" title="Abrir ponto de ${escHtml(f.nome)}"><i class="bi bi-calendar2-check"></i></a>` : ''}
                            ${_globalSearchAccess.vales ? `<a ${optionAttrs()} class="global-search-option" href="/vales?funcionario_id=${f.id}" title="Abrir vales de ${escHtml(f.nome)}"><i class="bi bi-wallet2"></i></a>` : ''}
                            ${_globalSearchAccess.analytics ? `<a ${optionAttrs()} class="global-search-option" href="${aplicarQueryAnalytics(`/analytics/estrategico?funcionario_id=${f.id}`)}" title="Abrir Analytics de ${escHtml(f.nome)}"><i class="bi bi-bar-chart"></i></a>` : ''}
                        </div>
                    </div>
                `).join('');
                const paginasHtml = paginas.map(p => `
                    <a ${optionAttrs()} class="dropdown-item d-flex align-items-center global-search-option" href="${aplicarQueryAnalytics(p.href)}">
                        <div class="me-2"><i class="bi ${escHtml(p.icone)} text-secondary"></i></div>
                        <div class="flex-grow-1">
                            <div class="fw-semibold">${escHtml(p.titulo)}</div>
                            <small class="text-muted">${escHtml(p.subtitulo)}</small>
                        </div>
                        <i class="bi bi-chevron-right text-muted"></i>
                    </a>
                `).join('');
                _buscaDropdown.innerHTML = `${funcionariosHtml}${paginasHtml}`;
            }
            buscaActiveIndex = -1;
            setBuscaOpen(true);
        }, 300);
    });

    _buscaInput.addEventListener('keydown', function(e) {
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            if (!_buscaDropdown.hidden && buscaOptions().length) {
                e.preventDefault();
                selectBuscaOption(buscaActiveIndex + (e.key === 'ArrowDown' ? 1 : -1));
            }
            return;
        }
        if (e.key === 'Enter' && buscaActiveIndex >= 0) {
            const option = buscaOptions()[buscaActiveIndex];
            if (option) {
                e.preventDefault();
                option.click();
            }
            return;
        }
        if (e.key === 'Escape') {
            setBuscaOpen(false);
            this.blur();
        }
    });

    _buscaDropdown.addEventListener('mousemove', function(e) {
        const option = e.target.closest('.global-search-option');
        const options = buscaOptions();
        const index = options.indexOf(option);
        if (index >= 0) selectBuscaOption(index);
    });

    document.addEventListener('click', function(e) {
        if (!_buscaInput.contains(e.target) && !_buscaDropdown.contains(e.target)) {
            setBuscaOpen(false);
        }
    });
}

// ── NOTIFICATIONS ────────────────────────────────────────────────────────
async function carregarNotificacoes() {
    try {
        const r = await fetch('/api/v1/notifications', {
            headers: {'X-CSRFToken': window.csrfToken},
            silent: true,
            retries: 0
        });
        if (!r || !r.ok) return;
        const notifs = (await r.json()).data || [];
        const badge = document.getElementById('notif-badge');
        const list = document.getElementById('notif-list');
        const button = document.getElementById('btn-notif');
        if (button) {
            button.setAttribute('aria-label', `Abrir notificações, ${notifs.length} não lidas`);
        }

        if (notifs.length > 0) {
            badge.textContent = notifs.length;
            badge.hidden = false;
            list.innerHTML = notifs.map((n, idx) => `
                <li class="dropdown-item">
                    <div class="d-flex align-items-start gap-2">
                        <i class="bi ${escHtml(n.icone)} me-2 ${escHtml(n.cor)}"></i>
                        ${n.href ? `<a class="flex-grow-1 text-decoration-none text-reset notif-link" href="${escHtml(n.href)}">` : '<div class="flex-grow-1">'}
                            <div class="fw-semibold small">${escHtml(n.titulo)}</div>
                            <div class="text-muted small">${escHtml(n.mensagem)}</div>
                        ${n.href ? '</a>' : '</div>'}
                        ${n.dismissible ? `
                            <button type="button"
                                    class="btn btn-sm btn-outline-success py-0 px-2 notif-ok"
                                    data-index="${idx}"
                                    title="Marcar como verificado">
                                OK
                            </button>
                        ` : ''}
                    </div>
                </li>
            `).join('');
            list.querySelectorAll('.notif-ok').forEach(btn => {
                btn.addEventListener('click', async (event) => {
                    event.preventDefault();
                    event.stopPropagation();
                    const notif = notifs[Number(btn.dataset.index)];
                    if (!notif) return;
                    btn.disabled = true;
                    btn.textContent = '...';
                    try {
                        const response = await fetch('/api/v1/notifications/dismiss', {
                            method: 'POST',
                            headers: {
                                'Content-Type': 'application/json',
                                'X-CSRFToken': window.csrfToken
                            },
                            body: JSON.stringify({
                                key: notif.key,
                                kind: notif.kind || 'computed',
                                alert_id: notif.alert_id || null,
                                titulo: notif.titulo || ''
                            })
                        });
                        if (!response.ok) throw new Error('Falha ao verificar notificação');
                        carregarNotificacoes();
                    } catch (e) {
                        btn.disabled = false;
                        btn.textContent = 'OK';
                        showToast('Não foi possível ocultar este alerta.', 'error');
                    }
                });
            });
        } else {
            badge.hidden = true;
            list.innerHTML = '<li class="dropdown-item text-muted text-center">Nenhuma notificação</li>';
        }
    } catch (e) {}
}

if (document.getElementById('btn-notif')) {
    carregarNotificacoes();
    setInterval(carregarNotificacoes, 300000);
}

// ── ANALYTICS MENU TOGGLE ───────────────────────────────────────────────
const analyticsToggle = document.getElementById('analytics-toggle');
const analyticsSubmenu = document.getElementById('analytics-submenu');

if (analyticsToggle && analyticsSubmenu) {
    function setAnalyticsMenuOpen(isOpen) {
        analyticsSubmenu.hidden = !isOpen;
        analyticsToggle.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
        const chevron = analyticsToggle.querySelector('.bi-chevron-down');
        if (chevron) {
            chevron.style.transform = isOpen ? 'rotate(180deg)' : 'rotate(0deg)';
            chevron.style.transition = 'transform 0.3s ease';
        }
    }

    if (window.location.pathname.startsWith('/analytics/')) {
        analyticsSubmenu.querySelectorAll('a').forEach(link => {
            if ((link.getAttribute('href') || '').split('?')[0] === window.location.pathname) {
                link.classList.add('active');
            }
        });
    }

    analyticsToggle.addEventListener('click', function(e) {
        e.preventDefault();
        const isOpen = !analyticsSubmenu.hidden;
        setAnalyticsMenuOpen(!isOpen);
    });

    // Fechar submenu ao clicar em um link
    analyticsSubmenu.querySelectorAll('a').forEach(link => {
        link.addEventListener('click', function() {
            analyticsSubmenu.hidden = true;
        });
    });
}

// ── CONFIG MENU TOGGLE ──────────────────────────────────────────────────
const configToggle = document.getElementById('config-toggle');
const configSubmenu = document.getElementById('config-submenu');

if (configToggle && configSubmenu) {
    function setConfigMenuOpen(isOpen) {
        configSubmenu.hidden = !isOpen;
        configToggle.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
        const chevron = configToggle.querySelector('.bi-chevron-down');
        if (chevron) {
            chevron.style.transform = isOpen ? 'rotate(180deg)' : 'rotate(0deg)';
            chevron.style.transition = 'transform 0.3s ease';
        }
    }

    configToggle.addEventListener('click', function(e) {
        e.preventDefault();
        const isOpen = !configSubmenu.hidden;
        setConfigMenuOpen(!isOpen);
    });
}

function activateBootstrapTabFromHash() {
    const hash = window.location.hash;
    if (!hash || !window.bootstrap) return false;
    let activated = false;

    document.querySelectorAll('[data-bs-toggle="tab"][data-bs-target]').forEach(trigger => {
        if (trigger.getAttribute('data-bs-target') === hash) {
            bootstrap.Tab.getOrCreateInstance(trigger).show();
            activated = true;
        }
    });

    return activated;
}

window.activateBootstrapTabFromHash = activateBootstrapTabFromHash;
document.addEventListener('DOMContentLoaded', activateBootstrapTabFromHash);
window.addEventListener('hashchange', activateBootstrapTabFromHash);

const pageBackButton = document.getElementById('btn-page-back');
if (pageBackButton) {
    pageBackButton.addEventListener('click', () => {
        try {
            const referrer = document.referrer ? new URL(document.referrer) : null;
            if (window.history.length > 1 && referrer?.origin === window.location.origin) {
                window.history.back();
                return;
            }
        } catch (_error) {
            // Referencia invalida: usa o destino interno seguro abaixo.
        }
        window.location.href = _layoutContext.dashboardUrl;
    });
}

// ── MOBILE NAV: botão Mais + sheet com itens secundários ─────────────────
(function setupMobileMoreNav() {
    const btnMore = document.getElementById('btn-nav-more');
    const sheet = document.getElementById('mobile-more-sheet');
    const grid = document.getElementById('mobile-more-grid');
    const backdrop = document.getElementById('mobile-more-backdrop');
    const btnClose = document.getElementById('mobile-more-close');
    const nav = document.getElementById('sidebar-nav');
    const sidebar = document.getElementById('sidebar');
    const mainContent = document.querySelector('.main-content');
    const morePanel = sheet?.querySelector('[role="dialog"]');
    let previousFocus = null;
    if (!btnMore || !sheet || !grid || !nav) return;

    // Garantia: se por CSS legado nenhum primario estiver marcado, promove os primeiros links.
    (function ensurePrimaryNav() {
        const moreItem = nav.querySelector(':scope > .nav-mobile-more-item');
        const marked = [...nav.querySelectorAll(':scope > .sidebar-item.nav-mobile-primary')]
            .filter(item => item !== moreItem);
        marked.slice(4).forEach(item => item.classList.remove('nav-mobile-primary'));
        const primaries = marked.slice(0, 4);
        if (primaries.length >= 2) {
            if (sidebar) sidebar.classList.add('mobile-nav-ready');
            return;
        }
        const candidates = [...nav.querySelectorAll(':scope > .sidebar-item')].filter(
            (el) => !el.classList.contains('nav-mobile-more-item')
        );
        candidates.slice(0, 4).forEach((el) => el.classList.add('nav-mobile-primary'));
        if (sidebar) sidebar.classList.add('mobile-nav-ready');
    })();

    function collectMoreItems() {
        const items = [];
        nav.querySelectorAll(':scope > .sidebar-item').forEach(item => {
            if (item.classList.contains('nav-mobile-primary')) return;
            if (item.classList.contains('nav-mobile-more-item')) return;

            const submenu = item.querySelector(':scope > .sidebar-submenu');
            if (submenu) {
                const parentLabel = (item.querySelector(':scope > .sidebar-link span') || {}).textContent || 'Menu';
                submenu.querySelectorAll('a.sidebar-link').forEach(link => {
                    const label = (link.querySelector('span') || link).textContent.trim();
                    const icon = link.querySelector('i');
                    items.push({
                        href: link.getAttribute('href') || '#',
                        label: label || parentLabel,
                        icon: icon ? icon.className : 'bi bi-circle',
                        preserve: link.getAttribute('data-preserve-filters') || '',
                        active: link.classList.contains('active')
                    });
                });
                return;
            }

            const logoutForm = item.querySelector(':scope > form.sidebar-logout-form');
            if (logoutForm) {
                const button = logoutForm.querySelector('button');
                if (!button) return;
                const label = (button.querySelector('span') || button).textContent.trim();
                const icon = button.querySelector('i');
                const tokenInput = logoutForm.querySelector('input[name="csrf_token"]');
                items.push({
                    action: 'logout',
                    href: logoutForm.getAttribute('action') || '/logout',
                    label,
                    icon: icon ? icon.className : 'bi bi-door-open',
                    token: tokenInput ? tokenInput.value : '',
                    danger: true
                });
                return;
            }

            const link = item.querySelector(':scope > a.sidebar-link');
            if (!link) return;
            const label = (link.querySelector('span') || link).textContent.trim();
            const icon = link.querySelector('i');
            items.push({
                href: link.getAttribute('href') || '#',
                label,
                icon: icon ? icon.className : 'bi bi-circle',
                preserve: link.getAttribute('data-preserve-filters') || '',
                active: link.classList.contains('active')
            });
        });
        return items;
    }

    function renderMoreGrid() {
        const items = collectMoreItems();
        if (!items.length) {
            grid.innerHTML = '<div class="text-muted small p-3 text-center">Nenhuma opção adicional</div>';
            return;
        }
        grid.innerHTML = items.map(item => {
            if (item.action === 'logout') {
                return `
                    <form method="post" action="${escHtml(item.href)}" class="mobile-more-logout-form">
                        <input type="hidden" name="csrf_token" value="${escHtml(item.token)}">
                        <button type="submit" class="mobile-more-link danger">
                            <i class="${escHtml(item.icon)}"></i>
                            <span>${escHtml(item.label)}</span>
                        </button>
                    </form>
                `;
            }
            const href = item.preserve === 'analytics' ? aplicarQueryAnalytics(item.href) : item.href;
            return `
                <a class="mobile-more-link${item.active ? ' active' : ''}${item.danger ? ' danger' : ''}"
                   href="${escHtml(href)}"
                   ${item.preserve ? `data-preserve-filters="${escHtml(item.preserve)}"` : ''}>
                    <i class="${escHtml(item.icon)}"></i>
                    <span>${escHtml(item.label)}</span>
                </a>
            `;
        }).join('');
    }

    function openMore() {
        previousFocus = document.activeElement;
        renderMoreGrid();
        sheet.hidden = false;
        sheet.setAttribute('aria-hidden', 'false');
        document.body.classList.add('mobile-more-open');
        btnMore.setAttribute('aria-expanded', 'true');
        btnMore.classList.add('active');
        if (mainContent) mainContent.inert = true;
        window.requestAnimationFrame(() => {
            const first = morePanel?.querySelector('button, a[href], [tabindex]:not([tabindex="-1"])');
            first?.focus();
        });
    }

    function closeMore() {
        sheet.hidden = true;
        sheet.setAttribute('aria-hidden', 'true');
        document.body.classList.remove('mobile-more-open');
        btnMore.setAttribute('aria-expanded', 'false');
        btnMore.classList.remove('active');
        if (mainContent) mainContent.inert = false;
        if (previousFocus instanceof HTMLElement) previousFocus.focus();
        previousFocus = null;
    }

    btnMore.addEventListener('click', (e) => {
        e.preventDefault();
        if (sheet.hidden) openMore();
        else closeMore();
    });
    if (backdrop) backdrop.addEventListener('click', closeMore);
    if (btnClose) btnClose.addEventListener('click', closeMore);
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && !sheet.hidden) closeMore();
        if (e.key !== 'Tab' || sheet.hidden || !morePanel) return;
        const focusable = [...morePanel.querySelectorAll(
            'button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
        )].filter(item => !item.hidden);
        if (!focusable.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first.focus();
        }
    });
})();
