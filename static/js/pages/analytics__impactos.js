document.addEventListener('DOMContentLoaded', () => {
    if (window.activateBootstrapTabFromHash) window.activateBootstrapTabFromHash();
});

async function confirmarDocumento(btn) {
    const ok = await showConfirm(
        'Confirmar que este documento foi conferido e está guardado?',
        'Confirmar documento'
    );
    if (!ok) return;
    const payload = {
        funcionario_id: Number(btn.dataset.funcionarioId),
        tipo: btn.dataset.tipo,
        mes: Number(btn.dataset.mes),
        ano: Number(btn.dataset.ano),
        detalhe: 'Confirmado pela central de documentos.'
    };
    const response = await fetch('/api/v1/analytics/document-confirmations', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: JSON.stringify(payload)
    });
    showToast(response.ok ? 'Documento confirmado.' : 'Erro ao confirmar documento.', response.ok ? 'success' : 'error');
    if (response.ok) window.location.reload();
}

function dossieUrl(basePath) {
    const funcionarioId = document.getElementById('dossie-funcionario').value;
    if (!funcionarioId) {
        showToast('Selecione um funcionário.', 'warning');
        return null;
    }
    const url = construirUrlAnalytics(basePath);
    const sep = url.includes('?') ? '&' : '?';
    return `${url}${sep}funcionario_id=${encodeURIComponent(funcionarioId)}`;
}

function selecionarDossie(funcionarioId) {
    const select = document.getElementById('dossie-funcionario');
    if (!select) return;
    select.value = funcionarioId;
    const trigger = document.querySelector('[data-bs-target="#tab-dossie"]');
    if (trigger && window.bootstrap) {
        bootstrap.Tab.getOrCreateInstance(trigger).show();
    }
    carregarDossie();
}

function formatarHorasDossie(valor) {
    const numero = Number(valor || 0);
    if (!Number.isFinite(numero)) return '0.00';
    return numero.toFixed(2);
}

async function carregarDossie() {
    const funcionarioId = document.getElementById('dossie-funcionario').value;
    if (!funcionarioId) {
        showToast('Selecione um funcionário.', 'warning');
        return;
    }
    const url = construirUrlAnalytics(`/api/v1/analytics/employees/${funcionarioId}/dossier`);
    const box = document.getElementById('dossie-preview');
    box.innerHTML = '<div class="text-muted">Carregando dossiê...</div>';
    const response = await fetch(url, {headers: {'X-CSRFToken': window.csrfToken}});
    if (!response.ok) {
        box.innerHTML = '<div class="alert alert-danger">Não foi possível carregar o dossiê.</div>';
        return;
    }
    const payload = await response.json();
    const dados = payload && payload.data ? payload.data : payload;
    const funcionario = dados?.funcionario || {};
    const resumo = dados?.resumo || {};
    const ponto = Array.isArray(dados?.ponto) ? dados.ponto : [];
    box.innerHTML = `
        <div class="row g-3 mb-3">
            <div class="col-md-3"><div class="analytics-mini-stat"><div class="analytics-mini-stat-label">Categoria</div><div class="analytics-mini-stat-value">${escHtml(funcionario.categoria || '-')}</div></div></div>
            <div class="col-md-3"><div class="analytics-mini-stat"><div class="analytics-mini-stat-label">Horas</div><div class="analytics-mini-stat-value">${escHtml(resumo.total_horas || 0)}h</div></div></div>
            <div class="col-md-3"><div class="analytics-mini-stat"><div class="analytics-mini-stat-label">Risco CLT</div><div class="analytics-mini-stat-value">R$ ${Number(resumo.risco_clt_estimado || 0).toFixed(0)}</div></div></div>
            <div class="col-md-3"><div class="analytics-mini-stat"><div class="analytics-mini-stat-label">Intervalos</div><div class="analytics-mini-stat-value">${escHtml(resumo.ocorrencias_intervalo || 0)}</div></div></div>
        </div>
        <div class="table-responsive">
            <table class="table table-sm table-hover align-middle">
                <thead><tr><th>Data</th><th>Status</th><th>Entrada</th><th>Saída</th><th class="text-end">Total</th><th>Obs.</th></tr></thead>
                <tbody>
                    ${ponto.slice(0, 31).map(item => `
                        <tr>
                            <td>${escHtml(item.data)}</td>
                            <td>${escHtml(item.status || '')}</td>
                            <td>${escHtml(item.entrada1 || '')}</td>
                            <td>${escHtml(item.saida2 || item.saida1 || '')}</td>
                            <td class="text-end">${escHtml(formatarHorasDossie(item.total_horas))}h</td>
                            <td class="small text-muted">${escHtml(item.observacao || '')}</td>
                        </tr>
                    `).join('') || '<tr><td colspan="6" class="text-center text-muted py-3">Sem ponto no período.</td></tr>'}
                </tbody>
            </table>
        </div>
    `;
}

function exportarDossie() {
    const url = dossieUrl('/api/v1/analytics/exports/employee-dossier.xlsx');
    if (url) window.location.href = url;
}
