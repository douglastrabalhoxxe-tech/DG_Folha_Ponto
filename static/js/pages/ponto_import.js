const state = {
    items: [],
    funcionarios: [],
    meta: null,
};

function notifyImport(message, type = 'info') {
    showToast(message, type);
}

function setButtonLoading(button, loading) {
    if (!button) return;
    button.disabled = loading;
    button.dataset.originalHtml = button.dataset.originalHtml || button.innerHTML;
    button.innerHTML = loading
        ? '<span class="spinner-border spinner-border-sm me-2"></span>Processando'
        : button.dataset.originalHtml;
}

async function readJsonResponse(response) {
    const envelope = await appReadJson(response);
    return envelope && envelope.meta?.api_version === 'v1'
        ? (envelope.data || {})
        : envelope;
}

function funcionarioOptionLabel(func) {
    const status = func.status ? ` - ${func.status}` : '';
    return `${func.id} - ${func.nome}${status}`;
}

function renderFuncionarioSelect(item, index) {
    const select = document.createElement('select');
    select.className = 'form-select form-select-sm';
    select.dataset.index = index;

    const empty = document.createElement('option');
    empty.value = '';
    empty.textContent = 'Selecionar funcionário';
    select.appendChild(empty);

    state.funcionarios.forEach(func => {
        const option = document.createElement('option');
        option.value = String(func.id);
        option.textContent = funcionarioOptionLabel(func);
        if (String(item.funcionario_id || '') === String(func.id)) {
            option.selected = true;
        }
        select.appendChild(option);
    });

    select.addEventListener('change', () => {
        const selected = state.funcionarios.find(func => String(func.id) === select.value);
        item.funcionario_id = selected ? selected.id : '';
        item.funcionario_nome = selected ? selected.nome : '';
        item.funcionario_status = selected ? selected.status : '';
        item.match_status = selected ? 'ok' : 'unmatched';
        item.match_message = selected ? 'Selecionado manualmente.' : 'Funcionário não selecionado.';
        renderPreview();
    });

    return select;
}

function statusBadge(item) {
    if (item.funcionario_id) {
        return '<span class="badge text-bg-success border"><i class="bi bi-check-circle me-1"></i>OK</span>';
    }
    if (item.match_status === 'inactive') {
        return '<span class="badge text-bg-secondary border"><i class="bi bi-person-dash me-1"></i>Inativo</span>';
    }
    if (item.match_status === 'ambiguous') {
        return '<span class="badge text-bg-warning border"><i class="bi bi-exclamation-triangle me-1"></i>Ambíguo</span>';
    }
    return '<span class="badge text-bg-warning border"><i class="bi bi-exclamation-circle me-1"></i>Pendente</span>';
}

function updateStats() {
    const matched = state.items.filter(item => item.funcionario_id).length;
    const pending = state.items.length - matched;
    document.getElementById('stat-registros').textContent = state.items.length;
    document.getElementById('stat-marcacoes').textContent = state.meta?.total_marks || 0;
    document.getElementById('stat-reconhecidos').textContent = matched;
    document.getElementById('stat-pendentes').textContent = pending;
    document.getElementById('import-source').textContent = state.meta?.source ? `Origem: ${state.meta.source}` : '';
    const quality = document.getElementById('import-quality');
    if (state.meta && state.items.length) {
        const horarios = state.meta.horarios_esperados || {};
        quality.classList.remove('d-none');
        quality.innerHTML = `
            <div class="d-grid gap-1">
                <span><i class="bi bi-fingerprint me-1 text-success"></i>${escHtml(state.meta.matched_by_clock_id || 0)} por ID do relógio</span>
                <span><i class="bi bi-person-check me-1 text-info"></i>${escHtml(state.meta.matched_by_name || 0)} por nome</span>
                <span><i class="bi bi-arrow-repeat me-1 text-warning"></i>${escHtml(state.meta.existing || 0)} dia(s) já existente(s)</span>
                <span><i class="bi bi-clock-history me-1 text-secondary"></i>Horários esperados: ${escHtml(horarios.entrada1 || '07:30')}-${escHtml(horarios.saida1 || '11:45')} / ${escHtml(horarios.entrada2 || '13:30')}-${escHtml(horarios.saida2 || '18:00')}</span>
            </div>
        `;
    } else {
        quality.classList.add('d-none');
        quality.innerHTML = '';
    }
    document.getElementById('apply-btn').disabled = matched === 0;
    document.getElementById('remove-pending-btn').disabled = pending === 0;
}

function renderPreview() {
    const empty = document.getElementById('empty-preview');
    const wrap = document.getElementById('preview-wrap');
    const tbody = document.getElementById('preview-body');

    tbody.innerHTML = '';
    if (!state.items.length) {
        empty.classList.remove('d-none');
        wrap.classList.add('d-none');
        updateStats();
        return;
    }

    empty.classList.add('d-none');
    wrap.classList.remove('d-none');

    state.items.forEach((item, index) => {
        const tr = document.createElement('tr');
        if (!item.funcionario_id || item.already_exists) {
            tr.classList.add('table-warning');
        }

        const status = document.createElement('td');
        status.innerHTML = `
            ${statusBadge(item)}
            ${item.already_exists ? '<span class="badge text-bg-warning border ms-1">Já existe: será complementado</span>' : ''}
            <div class="small text-muted mt-1">${escHtml(item.match_message || '')}</div>
        `;
        tr.appendChild(status);

        const funcionario = document.createElement('td');
        funcionario.appendChild(renderFuncionarioSelect(item, index));
        tr.appendChild(funcionario);

        const relogio = document.createElement('td');
        relogio.innerHTML = `<strong>${escHtml(item.nome_relogio)}</strong><div class="small text-muted">ID ${escHtml(item.relogio_id)}</div>`;
        tr.appendChild(relogio);

        const data = document.createElement('td');
        data.textContent = item.data;
        tr.appendChild(data);

        const times = document.createElement('td');
        times.innerHTML = (item.times || [])
            .map(time => `<span class="badge text-bg-light border me-1 mb-1 font-monospace">${escHtml(time)}</span>`)
            .join('');
        tr.appendChild(times);

        const action = document.createElement('td');
        action.className = 'text-end';
        const remove = document.createElement('button');
        remove.type = 'button';
        remove.className = 'btn btn-outline-danger btn-sm';
        remove.title = 'Excluir este registro da importação';
        remove.innerHTML = '<i class="bi bi-trash"></i>';
        remove.addEventListener('click', () => {
            state.items.splice(index, 1);
            renderPreview();
        });
        action.appendChild(remove);
        tr.appendChild(action);

        tbody.appendChild(tr);
    });

    updateStats();
}

function setPreviewData(data) {
    state.items = data.proposal || [];
    state.funcionarios = data.funcionarios || [];
    state.meta = data.meta || {};
    document.getElementById('import-results').classList.add('d-none');
    document.getElementById('import-results').innerHTML = '';
    renderPreview();
    notifyImport(`${state.items.length} dias encontrados no arquivo.`, 'success');
}

function renderImportResults(results) {
    const box = document.getElementById('import-results');
    const errors = results.errors || [];
    const items = results.items || [];
    const incompletos = results.turnos_incompletos || [];
    const preservados = items.filter(item => item.status === 'existing_skipped').length;
    box.classList.remove('d-none');
    box.innerHTML = `
        <div class="d-flex justify-content-between align-items-center mb-2">
            <h6 class="fw-bold mb-0"><i class="bi bi-clipboard-check me-2"></i>Resultado da importação</h6>
            <span class="badge text-bg-${errors.length ? 'warning' : 'success'}">${errors.length ? 'Com avisos' : 'Concluída'}</span>
        </div>
        <div class="row g-2 mb-3 text-center">
            <div class="col-4"><div class="border rounded p-2"><div class="fw-bold">${escHtml(results.processed || 0)}</div><div class="small text-muted">Gravados</div></div></div>
            <div class="col-4"><div class="border rounded p-2"><div class="fw-bold text-info">${escHtml(preservados)}</div><div class="small text-muted">Já existiam</div></div></div>
            <div class="col-4"><div class="border rounded p-2"><div class="fw-bold text-danger">${escHtml((results.skipped || 0) + errors.length)}</div><div class="small text-muted">Pendências</div></div></div>
        </div>
        <div class="small scroll-y-220">
            ${items.slice(0, 30).map(item => `
                <div class="d-flex justify-content-between border-bottom py-1">
                    <span>${escHtml(item.funcionario_nome || item.nome_relogio || 'Sem funcionário')} • ${escHtml(item.data || '')}${item.motivo ? `<span class="text-muted"> — ${escHtml(item.motivo)}</span>` : ''}</span>
                    <span class="badge text-bg-${['skipped', 'existing_skipped'].includes(item.status) ? 'warning' : 'success'}">${escHtml(importStatusLabel(item.status))}</span>
                </div>
            `).join('') || '<div class="text-muted">Nenhum item retornado.</div>'}
            ${errors.map(err => `<div class="text-danger border-bottom py-1">${escHtml(err.error || 'Erro')}</div>`).join('')}
        </div>
        <div class="mt-3">
            <h6 class="fw-bold mb-2"><i class="bi bi-exclamation-triangle me-2"></i>Correções necessárias</h6>
            ${incompletos.length ? `
                <div class="small border rounded scroll-y-180">
                    ${incompletos.slice(0, 40).map(item => `
                        <div class="border-bottom py-2 px-2">
                            <strong>${escHtml(item.funcionario_nome || 'Funcionário')}</strong> • ${escHtml(item.data || '')}:
                            ${escHtml(item.turno || '')} sem ${escHtml(item.campo_faltando || '')}
                            ${item.marcacao ? `<span class="text-muted">(batida: ${escHtml(item.marcacao)})</span>` : ''}
                        </div>
                    `).join('')}
                </div>
            ` : '<div class="text-success small">Nenhum turno incompleto encontrado nos registros importados.</div>'}
        </div>
    `;
}

function importStatusLabel(status) {
    const labels = {
        created: 'Gravado',
        skipped: 'Ignorado',
        existing_skipped: 'Já existia',
        merged_facial: 'Complementado',
        turno_noturno: 'Turno noturno'
    };
    return labels[status] || status || '-';
}

async function removePendingItems(confirmFirst = true) {
    const pendingItems = state.items.filter(item => !item.funcionario_id);
    if (!pendingItems.length) {
        notifyImport('Nenhum pendente ou inativo para excluir.', 'info');
        return true;
    }
    if (confirmFirst) {
        const confirmed = await showConfirm(
            `Excluir ${pendingItems.length} registro(s) pendente(s)/inativo(s) da prévia?`,
            'Excluir pendentes/inativos'
        );
        if (!confirmed) return false;
    }
    state.items = state.items.filter(item => item.funcionario_id);
    renderPreview();
    notifyImport(`${pendingItems.length} registro(s) removido(s) da importação.`, 'success');
    return true;
}

async function uploadPreview(event) {
    event.preventDefault();
    const button = event.submitter;
    const file = document.getElementById('file').files[0];
    if (!file) {
        notifyImport('Selecione um arquivo .txt.', 'warning');
        return;
    }

    const body = new FormData();
    body.append('file', file);
    setButtonLoading(button, true);
    try {
        const response = await fetch('/api/v1/ponto/importacoes/preview', {
            method: 'POST',
            headers: { 'X-CSRFToken': window.csrfToken },
            body
        });
        setPreviewData(await readJsonResponse(response));
    } catch (error) {
        notifyImport(error.message, 'error');
    } finally {
        setButtonLoading(button, false);
    }
}

async function applyImport() {
    const mapped = state.items.filter(item => item.funcionario_id);
    if (!mapped.length) {
        notifyImport('Nenhum registro reconhecido para aplicar.', 'warning');
        return;
    }

    const pendingItems = state.items.filter(item => !item.funcionario_id);
    if (pendingItems.length) {
        const nomesPendentes = pendingItems
            .slice(0, 5)
            .map(item => `${item.nome_relogio || 'Sem nome'} (${item.data || 'sem data'})`)
            .join(', ');
        const extra = pendingItems.length > 5 ? ` e mais ${pendingItems.length - 5}` : '';
        const removePending = await showConfirm(
            `Encontramos ${pendingItems.length} registro(s) sem funcionário ativo cadastrado no sistema: ${nomesPendentes}${extra}. Excluir esses registros da importação antes de continuar?`,
            'Excluir pendentes'
        );
        if (!removePending) return;
        await removePendingItems(false);
    }

    const existingItems = mapped.filter(item => item.already_exists);
    const existingWarning = existingItems.length
        ? ` ${existingItems.length} registro(s) já existem no ponto e serão preservados sem alteração.`
        : '';
    const confirmed = await showConfirm(
        `Aplicar ${mapped.length} registro(s) reconhecido(s)?${existingWarning}`,
        'Aplicar importação'
    );
    if (!confirmed) return;

    const button = document.getElementById('apply-btn');
    setButtonLoading(button, true);
    try {
        const response = await fetch('/api/v1/ponto/importacoes', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken
            },
            body: JSON.stringify({ items: mapped })
        });
        const data = await readJsonResponse(response);
        const results = data.results || {};
        renderImportResults(results);
        notifyImport(
            `Importação concluída: ${results.processed || 0} gravado(s), ${results.skipped || 0} ignorado(s), ${(results.errors || []).length} erro(s).`,
            (results.errors || []).length ? 'warning' : 'success'
        );
    } catch (error) {
        notifyImport(error.message, 'error');
    } finally {
        setButtonLoading(button, false);
    }
}

async function loadIssues() {
    const summary = document.getElementById('issue-summary');
    const list = document.getElementById('issue-list');
    summary.textContent = 'Carregando inconsistências...';
    list.innerHTML = '';
    try {
        const response = await fetch('/api/v1/ponto/inconsistencias');
        const data = await readJsonResponse(response);
        const s = data.summary || {};
        const total = (s.ativos_sem_ponto || 0) + (s.batidas_impares || 0) + (s.sem_id_relogio || 0);
        summary.innerHTML = total
            ? `<span class="text-warning fw-semibold">${escHtml(total)} ponto(s) de atenção neste mês.</span>`
            : '<span class="text-success fw-semibold">Nenhuma inconsistência crítica neste mês.</span>';
        const parts = [];
        if (s.ativos_sem_ponto) {
            parts.push(`<div class="mb-2"><strong>Ativos sem ponto:</strong> ${data.ativos_sem_ponto.map(x => escHtml(x.nome)).join(', ')}</div>`);
        }
        if (s.batidas_impares) {
            parts.push(`<div class="mb-2"><strong>Batidas ímpares:</strong> ${data.batidas_impares.map(x => `${escHtml(x.nome)} (${escHtml(x.data)})`).join(', ')}</div>`);
        }
        if (s.sem_id_relogio) {
            parts.push(`<div class="mb-2"><strong>Sem ID de relógio:</strong> ${data.sem_id_relogio.map(x => escHtml(x.nome)).join(', ')}</div>`);
        }
        list.innerHTML = parts.join('') || '<div class="text-muted">Tudo certo para conferir a próxima importação.</div>';
    } catch (error) {
        summary.innerHTML = '<span class="text-danger">Não foi possível carregar inconsistências.</span>';
    }
}

document.getElementById('upload-form').addEventListener('submit', uploadPreview);
document.getElementById('apply-btn').addEventListener('click', applyImport);
document.getElementById('remove-pending-btn').addEventListener('click', () => removePendingItems(true));
document.getElementById('btn-refresh-issues').addEventListener('click', loadIssues);
loadIssues();
