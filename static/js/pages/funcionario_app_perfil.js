function setProfileMessage(element, text, tone = '') {
    if (!element) return;
    element.textContent = text;
    element.dataset.tone = tone;
}

async function togglePortalPrivacy() {
    const button = document.getElementById('portal-privacy-toggle');
    const panel = document.getElementById('portal-privacy-auth');
    if (!button || !panel) return;
    if (button.dataset.unlocked === '1') {
        await fetch('/api/v1/portal/privacidade', {
            method: 'DELETE',
            headers: {'X-CSRFToken': window.csrfToken || ''},
        }).then(appReadJson);
        window.location.reload();
        return;
    }
    panel.hidden = !panel.hidden;
    button.setAttribute('aria-expanded', String(!panel.hidden));
    if (!panel.hidden) document.getElementById('portal-privacy-password')?.focus();
}

async function unlockPortalPrivacy() {
    const input = document.getElementById('portal-privacy-password');
    const message = document.getElementById('portal-privacy-message');
    const button = document.getElementById('portal-privacy-confirm');
    if (!input?.value) {
        setProfileMessage(message, 'Informe sua senha.', 'error');
        return;
    }
    button.disabled = true;
    try {
        const response = await fetch('/api/v1/portal/privacidade', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken || ''},
            body: JSON.stringify({senha: input.value}),
        });
        await appReadJson(response);
        input.value = '';
        window.location.reload();
    } catch (error) {
        input.value = '';
        setProfileMessage(message, error.message || 'Não foi possível confirmar sua identidade.', 'error');
        input.focus();
    } finally {
        button.disabled = false;
    }
}

function toggleProfilePanel(button) {
    const target = document.getElementById(button.dataset.profilePanel || '');
    if (!target) return;
    document.querySelectorAll('.fa-profile-hub-panel').forEach(panel => {
        panel.hidden = panel !== target || !target.hidden;
    });
    document.querySelectorAll('[data-profile-panel]').forEach(item => {
        item.setAttribute('aria-expanded', String(!target.hidden && item === button));
    });
    if (!target.hidden) target.querySelector('h3')?.focus?.();
}

async function sendProfileRequest() {
    const field = document.getElementById('profile-request-field');
    const value = document.getElementById('profile-request-value');
    const reason = document.getElementById('profile-request-reason');
    const button = document.getElementById('profile-request-send');
    const message = document.getElementById('profile-request-message');
    if (!value?.value.trim()) {
        setProfileMessage(message, 'Informe o novo valor.', 'error');
        value?.focus();
        return;
    }
    button.disabled = true;
    try {
        const response = await fetch('/api/v1/portal/solicitacoes-cadastrais', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken || ''},
            body: JSON.stringify({
                campo: field.value,
                valor: value.value.trim(),
                justificativa: reason.value.trim(),
            }),
        });
        const payload = await appReadJson(response);
        setProfileMessage(message, `${payload.message || 'Solicitação enviada.'} Protocolo ${payload.data?.protocolo || ''}`, 'success');
        value.value = '';
        reason.value = '';
        window.setTimeout(() => window.location.reload(), 1200);
    } catch (error) {
        setProfileMessage(message, error.message || 'Não foi possível enviar.', 'error');
    } finally {
        button.disabled = false;
    }
}

document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('portal-privacy-toggle')?.addEventListener('click', togglePortalPrivacy);
    document.getElementById('portal-privacy-auth')?.addEventListener('submit', event => {
        event.preventDefault();
        unlockPortalPrivacy();
    });
    document.querySelectorAll('[data-profile-panel]').forEach(button => {
        button.setAttribute('aria-controls', button.dataset.profilePanel);
        button.setAttribute('aria-expanded', 'false');
        button.addEventListener('click', () => toggleProfilePanel(button));
    });
    document.getElementById('profile-request-send')?.addEventListener('click', sendProfileRequest);
});
