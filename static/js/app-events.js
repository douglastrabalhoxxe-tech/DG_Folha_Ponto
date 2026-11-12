(function installDeclarativePageEvents() {
    'use strict';

    const SELF_TOKEN = '__APP_EVENT_SELF__';
    const eventNames = ['click', 'change', 'input', 'submit'];

    function resolveAction(name) {
        const parts = String(name || '').split('.').filter(Boolean);
        let owner = window;
        let value = owner;
        for (const part of parts) {
            owner = value;
            value = value && value[part];
        }
        return typeof value === 'function' ? {fn: value, owner} : null;
    }

    function readArgs(element) {
        const raw = element.dataset.appArgs || '[]';
        let args;
        try {
            args = JSON.parse(raw);
        } catch (error) {
            throw new Error(`Argumentos inválidos para ${element.dataset.appAction || 'ação'}: ${error.message}`);
        }
        return args.map(value => value === SELF_TOKEN ? element : value);
    }

    function reportFailure(error) {
        const message = String(error?.message || error || 'Falha ao executar ação da página.');
        if (typeof window.showToast === 'function') {
            window.showToast(message, 'error');
        } else {
            console.error(error);
        }
    }

    function runAction(event, element) {
        if (element.dataset.appStopPropagation === 'true') event.stopPropagation();
        const name = element.dataset.appAction || '';
        if (name === 'appPreventDefault') {
            event.preventDefault();
            return;
        }
        const resolved = resolveAction(name);
        if (!resolved) {
            reportFailure(new Error(`Ação de página não encontrada: ${name}`));
            return;
        }
        try {
            const result = resolved.fn.apply(resolved.owner, readArgs(element));
            if (result === false) event.preventDefault();
            if (result && typeof result.catch === 'function') result.catch(reportFailure);
        } catch (error) {
            reportFailure(error);
        }
    }

    window.appToggleHidden = function appToggleHidden(elementId) {
        const target = document.getElementById(elementId);
        if (target) target.hidden = !target.hidden;
    };

    window.appClickSelector = function appClickSelector(selector) {
        document.querySelector(selector)?.click();
    };

    window.appDismissToast = function appDismissToast(element) {
        const toast = element.closest('.toast');
        if (!toast) return;
        toast.classList.add('hiding');
        window.setTimeout(() => toast.remove(), 200);
    };

    for (const eventName of eventNames) {
        document.addEventListener(eventName, event => {
            const selector = `[data-app-event="${eventName}"]`;
            const element = event.target.closest ? event.target.closest(selector) : null;
            if (element) runAction(event, element);
        });
    }
})();
