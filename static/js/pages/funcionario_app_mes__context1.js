const __page_context_funcionario_app_mes__context1 = JSON.parse(document.getElementById('js-context-funcionario_app_mes-1').dataset.values);
const __context_value_funcionario_app_mes__context1 = (index) => __page_context_funcionario_app_mes__context1[index];

async function registrarCienciaValePortal(valeId, mes, ano) {
    const ck = document.getElementById(`ciencia-vale-check-${valeId}`);
    const msg = document.getElementById(`ciencia-vale-msg-${valeId}`);
    if (ck && !ck.checked) {
        if (msg) msg.textContent = 'Marque a declaração antes de confirmar.';
        return;
    }
    const btn = document.getElementById(`btn-ciencia-vale-${valeId}`);
    if (btn) btn.disabled = true;
    try {
        const r = await fetch('/api/v1/portal/vales/ciencia', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken || ''
            },
            body: JSON.stringify({
                vale_id: valeId,
                mes,
                ano,
                aceito: true,
                termo_versao: 'vale-2.0'
            })
        });
        const envelope = await appReadJson(r);
        const data = envelope.data || {};
        if (msg) {
            msg.style.color = 'var(--success)';
            msg.textContent = data.message || 'Ciência registrada.';
        }
        setTimeout(() => window.location.reload(), 700);
    } catch (e) {
        if (msg) {
            msg.style.color = 'var(--danger)';
            msg.textContent = e.message || 'Erro';
        }
        if (btn) btn.disabled = false;
    }
}

// O envio fica na tela Justificativas; aqui so o calendario mostra o status.
async function marcarDiasComPedido() {
    const mes = __context_value_funcionario_app_mes__context1(0);
    const ano = __context_value_funcionario_app_mes__context1(1);
    try {
        const r = await fetch(`/api/v1/portal/justificativas?mes=${mes}&ano=${ano}`);
        const envelope = await appReadJson(r);
        const items = (envelope.data || {}).justificativas || [];
        document.querySelectorAll('[data-day-date]').forEach(day => {
            const item = items.find(candidate => String(candidate.data || '') === day.dataset.dayDate);
            const state = day.querySelector('.fa-day-request-state');
            if (!state) return;
            state.hidden = !item;
            state.textContent = item ? String(item.status || 'pendente') : '';
            if (item) day.title = `${day.title} · Solicitação ${item.status || 'pendente'}`;
        });
    } catch (_) {
        // sem o status o calendario continua utilizavel
    }
}

document.addEventListener('DOMContentLoaded', () => {
    if (document.querySelector('[data-day-date]')) marcarDiasComPedido();
});
