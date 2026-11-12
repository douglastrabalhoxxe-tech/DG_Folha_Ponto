const __page_context_contingencia__context1 = JSON.parse(document.getElementById('js-context-contingencia-1').dataset.values);
const __context_value_contingencia__context1 = (index) => __page_context_contingencia__context1[index];

const contingenciaFeedback = document.getElementById('contingencia-feedback');
const contingenciaTableBody = document.getElementById('contingencia-table-body');
const contingenciaAbertas = document.getElementById('contingencia-abertas');

function escHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
}

function readFormData(form) {
    const data = new FormData(form);
    return Object.fromEntries(data.entries());
}

function renderContingencias(items) {
    if (!items.length) {
        contingenciaTableBody.innerHTML = '<tr><td colspan="4" class="text-center text-muted py-4">Nenhuma contingência registrada.</td></tr>';
        return;
    }
    const statuses = __context_value_contingencia__context1(0);
    contingenciaTableBody.innerHTML = items.map(item => `
        <tr data-contingencia-id="${item.id}">
            <td>
                <div class="fw-semibold">${escHtml(item.data_ocorrencia)} ${escHtml(item.hora_ocorrencia || '')}</div>
                <div class="small text-muted">${escHtml(item.cenario)} · ${escHtml(item.severidade)}</div>
                <div class="small">${escHtml(item.descricao)}</div>
            </td>
            <td>
                ${item.funcionario && item.funcionario.nome
                    ? `<div class="fw-semibold">${escHtml(item.funcionario.nome)}</div><div class="small text-muted">${escHtml(item.funcionario.departamento)}</div>`
                    : '<span class="text-muted">Sem vínculo</span>'}
            </td>
            <td><span class="badge text-bg-secondary">${escHtml(item.status)}</span></td>
            <td>
                <div class="d-flex gap-2">
                    <select class="form-select form-select-sm js-status">
                        ${statuses.map(status => `<option value="${status}" ${item.status === status ? 'selected' : ''}>${status}</option>`).join('')}
                    </select>
                    <button class="btn btn-sm btn-outline-primary js-review" type="button" title="Salvar revisão">
                        <i class="bi bi-check2"></i>
                    </button>
                </div>
            </td>
        </tr>
    `).join('');
}

async function refreshContingencias() {
    const status = document.getElementById('contingencia-status-filter').value;
    const response = await fetch(`/api/v1/system/contingencies${status ? `?status=${encodeURIComponent(status)}` : ''}`);
    const envelope = await appReadJson(response);
    const data = envelope.data || {};
    contingenciaAbertas.textContent = data.resumo.abertas;
    renderContingencias(data.contingencias || []);
}

document.getElementById('contingencia-form').addEventListener('submit', async event => {
    event.preventDefault();
    contingenciaFeedback.textContent = '';
    try {
        const response = await fetch('/api/v1/system/contingencies', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify(readFormData(event.currentTarget))
        });
        await appReadJson(response);
        event.currentTarget.reset();
        contingenciaFeedback.className = 'small text-success';
        contingenciaFeedback.textContent = 'Ocorrência registrada.';
        await refreshContingencias();
    } catch (err) {
        contingenciaFeedback.className = 'small text-danger';
        contingenciaFeedback.textContent = err.message;
    }
});

document.getElementById('contingencia-status-filter').addEventListener('change', refreshContingencias);

contingenciaTableBody.addEventListener('click', async event => {
    const button = event.target.closest('.js-review');
    if (!button) return;
    const row = button.closest('tr');
    const id = row.dataset.contingenciaId;
    const status = row.querySelector('.js-status').value;
    try {
        const parecer = await window.showPrompt('Parecer de revisão ou justificativa:', '');
        if (parecer === null) return;
        const response = await fetch(`/api/v1/system/contingencies/${id}`, {
            method: 'PATCH',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({status, parecer_revisao: parecer || ''})
        });
        await appReadJson(response);
        await refreshContingencias();
    } catch (err) {
        showToast(err.message, 'error');
    }
});
