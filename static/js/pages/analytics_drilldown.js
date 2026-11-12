/** Navegacao progressiva dos KPIs para a area que explica o indicador. */
(function () {
    'use strict';

    const destinations = [
        [/frescor|registro operacional|sincroniza[cç][aã]o|cache|qualidade|cobertura/i, '/analytics/resumo-sistema'],
        [/assiduidade|absente[ií]smo|atraso|falta|disciplina/i, '/analytics/rh'],
        [/hora extra|\bhe\b|folha|custo|vale|saldo|pagamento|financeir/i, '/analytics/financeiro'],
        [/risco|passivo|anomalia|concentra[cç][aã]o|\bpj\b|ajuste manual/i, '/analytics/impactos'],
        [/impacto|intervalo/i, '/analytics/impactos'],
        [/contrato|lucratividade|margem|receita|precifica[cç][aã]o/i, '/analytics/gestao-avancada'],
        [/calend[aá]rio/i, '/analytics/gestao-avancada'],
        [/dispositivo|batida|jornada|turno|presen[cç]a|registro de ponto/i, '/analytics/operacional'],
        [/forecast|previs[aã]o|meta|cen[aá]rio|evid[eê]ncia/i, '/analytics/estrategico'],
        [/alerta|exporta[cç][aã]o|dono/i, '/analytics/gestao'],
    ];

    function currentQuery() {
        const params = new URLSearchParams(window.location.search);
        return params.toString() ? `?${params.toString()}` : '';
    }

    function destinationFor(card) {
        const explicit = card.dataset.analyticsDrilldown;
        if (explicit) return explicit;
        const title = card.querySelector('.card-title, .analytics-mini-stat-label');
        const label = (title ? title.textContent : card.textContent || '').replace(/\s+/g, ' ').trim();
        const match = destinations.find(function (item) { return item[0].test(label); });
        return match ? `${match[1]}${currentQuery()}` : '';
    }

    function isNestedControl(target) {
        return Boolean(target.closest('a, button, input, select, textarea, [role="button"]'));
    }

    function activate(card) {
        const destination = destinationFor(card);
        if (!destination) return;
        const title = card.querySelector('.card-title, .analytics-mini-stat-label');
        const label = (title ? title.textContent : 'indicador').replace(/\s+/g, ' ').trim();
        card.dataset.analyticsDrilldown = destination;
        card.setAttribute('role', 'link');
        card.setAttribute('tabindex', '0');
        card.setAttribute('aria-label', `${label}: abrir detalhes`);
        card.addEventListener('click', function (event) {
            if (!isNestedControl(event.target)) window.location.assign(destination);
        });
        card.addEventListener('keydown', function (event) {
            if ((event.key === 'Enter' || event.key === ' ') && !isNestedControl(event.target)) {
                event.preventDefault();
                window.location.assign(destination);
            }
        });
    }

    function boot() {
        document.querySelectorAll('.analytics-page .analytics-kpi-card').forEach(activate);
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
    else boot();
})();
