function escHtmlLocal(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
}

function formatDateBr(value) {
    const parts = String(value || '').split('-');
    if (parts.length !== 3) return value || '';
    return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

async function carregarPendencias() {
    const mes = document.getElementById('sel-mes').value;
    const ano = document.getElementById('sel-ano').value;
    const tbody = document.getElementById('tbody-pendencias');
    tbody.innerHTML = '<tr><td colspan="6" class="pendencias-empty">Carregando pendências...</td></tr>';

    const response = await fetch(`/api/v1/ponto/pendencias?mes=${encodeURIComponent(mes)}&ano=${encodeURIComponent(ano)}`);
    if (!response.ok) {
        tbody.innerHTML = '<tr><td colspan="6" class="pendencias-empty text-danger">Erro ao carregar pendências.</td></tr>';
        return;
    }

    const envelope = await appReadJson(response);
    const payload = envelope.data || {};
    const summary = payload.summary || {};
    document.getElementById('kpi-total').textContent = summary.total || 0;
    document.getElementById('kpi-turnos').textContent = summary.turnos_incompletos || 0;
    document.getElementById('kpi-sem-justificativa').textContent = summary.sem_justificativa || 0;

    const itens = payload.pendencias || [];
    if (!itens.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="pendencias-empty">Nenhum turno incompleto encontrado neste período.</td></tr>';
        return;
    }

    tbody.innerHTML = itens.map(item => {
        const obs = String(item.observacao || '').trim();
        return `<tr>
            <td data-label="Data">${escHtmlLocal(formatDateBr(item.data))}</td>
            <td class="fw-semibold app-card-title" data-label="Funcionário">${escHtmlLocal(item.funcionario_nome)}</td>
            <td data-label="Pendência">
                <span class="badge text-bg-warning">${escHtmlLocal(item.descricao)}</span>
            </td>
            <td data-label="Marcação"><code>${escHtmlLocal(item.marcacao || '-')}</code></td>
            <td data-label="Justificativa">${obs ? escHtmlLocal(obs) : '<span class="text-danger fw-semibold">Sem justificativa</span>'}</td>
            <td class="text-end app-card-actions" data-label="Ação">
                <a class="btn btn-sm btn-primary" href="${escHtmlLocal(item.href)}">
                    Corrigir
                </a>
            </td>
        </tr>`;
    }).join('');
}

(function() {
    const now = new Date();
    const params = new URLSearchParams(window.location.search);
    const mesInformado = Number(params.get('mes'));
    const anoInformado = Number(params.get('ano'));
    document.getElementById('sel-mes').value = mesInformado >= 1 && mesInformado <= 12
        ? mesInformado
        : now.getMonth() + 1;
    document.getElementById('sel-ano').value = anoInformado >= 2020 && anoInformado <= 2035
        ? anoInformado
        : now.getFullYear();
    document.getElementById('btn-carregar').addEventListener('click', carregarPendencias);
    document.getElementById('sel-mes').addEventListener('change', carregarPendencias);
    document.getElementById('sel-ano').addEventListener('change', carregarPendencias);
    carregarPendencias();
})();
