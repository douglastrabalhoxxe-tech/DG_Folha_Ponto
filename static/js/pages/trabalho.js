const workState = { items: [], status: 'ativas', profileRequest: null };

function workEscape(value) {
    // JS-01b (Lote E): NUNCA devolver valor sem escape. `escHtml` global
    // canônico (core/dom-safe.js -> FolhaDomSafe.htmlEscape) escapa & < > " '.
    const s = String(value ?? '');
    if (typeof escHtml === 'function') return escHtml(s);
    if (typeof FolhaDomSafe !== 'undefined' && FolhaDomSafe &&
        typeof FolhaDomSafe.htmlEscape === 'function') {
        return FolhaDomSafe.htmlEscape(s);
    }
    // Fallback mínimo idêntico ao contrato canônico; jamais retorna cru.
    return s.replace(/[&<>"']/g, (ch) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
}

function workBadge(item) {
    const map = {critica: 'danger', alta: 'warning', media: 'primary', baixa: 'success'};
    return `<span class="badge text-bg-${map[item.prioridade] || 'secondary'}">${workEscape(item.prioridade)}</span>`;
}

function workCard(item) {
    const requestId = item.tipo === 'solicitacao_cadastral'
        ? Number(String(item.evidencia || '').match(/solicitacao_id=(\d+)/)?.[1] || 0)
        : 0;
    const treatmentAction = requestId
        ? `<button type="button" class="btn btn-sm btn-outline-primary mt-3" data-profile-open="${requestId}">
               ${item.status === 'resolvida' ? 'Ver tratamento' : 'Abrir tratamento'} <i class="bi bi-arrow-right"></i>
           </button>`
        : (item.url_acao ? `<a class="btn btn-sm btn-outline-primary mt-3" href="${workEscape(item.url_acao)}">Abrir tratamento <i class="bi bi-arrow-right"></i></a>` : '');
    return `
        <article class="work-card" data-priority="${workEscape(item.prioridade)}"${requestId ? ` id="solicitacao-cadastral-${requestId}"` : ''}>
            <div>
                <div class="work-card-meta">
                    ${workBadge(item)}
                    <span class="badge text-bg-secondary">${workEscape(item.origem)}</span>
                    ${item.atrasada ? '<span class="badge text-bg-danger">Atrasada</span>' : ''}
                    ${item.status === 'resolvida' ? '<span class="badge text-bg-success">Resolvida</span>' : ''}
                </div>
                <h2>${workEscape(item.titulo)}</h2>
                <p>${workEscape(item.descricao || 'Sem descrição adicional.')}</p>
                ${item.evidencia ? `<div class="work-card-evidence text-muted mt-2">Evidência: ${workEscape(item.evidencia)}</div>` : ''}
                ${item.proximo_passo ? `<div class="mt-2"><strong>Próximo passo:</strong> ${workEscape(item.proximo_passo)}</div>` : ''}
                ${treatmentAction}
            </div>
            <div class="work-card-actions">
                <div><label class="form-label" for="work-owner-${item.id}">Responsável</label><input class="form-control form-control-sm" id="work-owner-${item.id}" value="${workEscape(item.responsavel)}"></div>
                <div><label class="form-label" for="work-deadline-${item.id}">Prazo</label><input class="form-control form-control-sm" type="datetime-local" id="work-deadline-${item.id}" value="${workEscape((item.prazo || '').slice(0, 16))}"></div>
                <div><label class="form-label" for="work-status-${item.id}">Situação</label><select class="form-select form-select-sm" id="work-status-${item.id}"><option value="aberta" ${item.status === 'aberta' ? 'selected' : ''}>Aberta</option><option value="em_andamento" ${item.status === 'em_andamento' ? 'selected' : ''}>Em andamento</option><option value="resolvida" ${item.status === 'resolvida' ? 'selected' : ''}>Resolvida</option></select></div>
                <button type="button" class="btn btn-sm btn-primary" data-work-save="${item.id}"><i class="bi bi-check2 me-1"></i>Salvar acompanhamento</button>
            </div>
        </article>`;
}

function profileText(id, value, fallback = 'Não informado') {
    const element = document.getElementById(id);
    if (element) element.textContent = String(value || fallback);
}

async function openProfileRequest(requestId) {
    const modalElement = document.getElementById('work-profile-modal');
    const feedback = document.getElementById('work-profile-feedback');
    feedback.textContent = 'Carregando solicitação...';
    try {
        const response = await fetch(`/api/v1/trabalho/solicitacoes-cadastrais/${requestId}`, {
            method: 'GET',
            silent: true,
        });
        const payload = await appReadJson(response);
        const detail = payload.data || {};
        workState.profileRequest = detail;
        profileText('work-profile-employee', detail.funcionario_nome);
        profileText('work-profile-field', detail.campo_label || detail.campo);
        profileText('work-profile-current', detail.valor_atual);
        profileText('work-profile-requested', detail.valor);
        profileText('work-profile-reason', detail.justificativa, 'Sem observação enviada.');
        profileText('work-profile-protocol', detail.protocolo);
        profileText('work-profile-opened', detail.criado_em_label || detail.criado_em);
        profileText('work-profile-owner', detail.responsavel, 'Fila do RH');
        const status = String(detail.status || 'pendente');
        const statusLabels = {pendente: 'Pendente', em_analise: 'Em análise', aprovada: 'Aprovada', recusada: 'Recusada', cancelada: 'Cancelada'};
        const statusClasses = {pendente: 'warning', em_analise: 'primary', aprovada: 'success', recusada: 'danger', cancelada: 'secondary'};
        const statusElement = document.getElementById('work-profile-status');
        statusElement.textContent = statusLabels[status] || status;
        statusElement.className = `badge text-bg-${statusClasses[status] || 'secondary'}`;
        const final = ['aprovada', 'recusada', 'cancelada'].includes(status);
        document.querySelectorAll('[data-profile-modal-decision]').forEach(button => {
            button.hidden = final;
            button.disabled = false;
        });
        feedback.textContent = final
            ? `Solicitação finalizada em ${detail.decidido_em_label || detail.atualizado_em_label || ''}.`
            : 'Confira a comparação antes de registrar a decisão.';
        bootstrap.Modal.getOrCreateInstance(modalElement).show();
    } catch (error) {
        workState.profileRequest = null;
        feedback.textContent = '';
        showToast(error.message || 'Não foi possível abrir o tratamento.', 'error');
    }
}

async function decideProfileRequest(status) {
    const detail = workState.profileRequest || {};
    const requestId = Number(detail.id || 0);
    if (!requestId) return;
    const buttons = [...document.querySelectorAll('[data-profile-modal-decision]')];
    try {
        const action = status === 'aprovada' ? 'aprovar e aplicar' : 'recusar';
        const confirmed = await showConfirm(
            `${detail.campo_label || detail.campo}: ${detail.valor || 'não informado'}\n\nDeseja ${action} esta solicitação?`,
            'Revisar alteração cadastral'
        );
        if (!confirmed) return;
        buttons.forEach(button => { button.disabled = true; });
        const response = await fetch(`/api/v1/trabalho/solicitacoes-cadastrais/${requestId}`, {
            method: 'PATCH',
            silent: true,
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({status}),
        });
        await appReadJson(response);
        bootstrap.Modal.getOrCreateInstance(document.getElementById('work-profile-modal')).hide();
        workState.profileRequest = null;
        showToast(status === 'aprovada' ? 'Solicitação aprovada e cadastro atualizado.' : 'Solicitação recusada.', 'success');
        await loadWork();
    } catch (error) {
        showToast(error.message || 'Não foi possível registrar a decisão.', 'error');
    } finally {
        buttons.forEach(button => { button.disabled = false; });
    }
}

function filteredWorkItems(status) {
    const search = document.getElementById('work-search').value.trim().toLowerCase();
    const priority = document.getElementById('work-priority-filter').value;
    const source = document.getElementById('work-source-filter').value;
    return workState.items.filter(item => {
        const statusOk = status === 'todas' || (status === 'ativas'
            ? item.status !== 'resolvida'
            : item.status === status);
        const haystack = `${item.titulo} ${item.descricao} ${item.origem} ${item.setor}`.toLowerCase();
        return statusOk && (!search || haystack.includes(search)) && (!priority || item.prioridade === priority) && (!source || item.origem === source);
    });
}

function renderWork() {
    const targets = [
        ['work-list-active', 'ativas'],
        ['work-list-open', 'aberta'],
        ['work-list-history', 'todas'],
    ];
    targets.forEach(([id, status]) => {
        const root = document.getElementById(id);
        const items = filteredWorkItems(status);
        root.innerHTML = items.length ? items.map(workCard).join('') : '<div class="work-empty"><i class="bi bi-check-circle fs-3 d-block mb-2"></i>Nenhum item nesta visão.</div>';
    });
}

function renderWorkSummary(summary) {
    document.getElementById('work-open').textContent = summary.abertas ?? 0;
    document.getElementById('work-progress').textContent = summary.em_andamento ?? 0;
    document.getElementById('work-critical').textContent = summary.criticas ?? 0;
    document.getElementById('work-late').textContent = summary.atrasadas ?? 0;
}

async function loadWork() {
    const button = document.getElementById('work-refresh');
    button.disabled = true;
    try {
        const response = await fetch('/api/v1/trabalho?status=todas', {silent: true});
        const payload = await appReadJson(response);
        workState.items = payload.data?.itens || [];
        renderWorkSummary(payload.data?.resumo || {});
        const sources = [...new Set(workState.items.map(item => item.origem))].sort();
        document.getElementById('work-source-filter').innerHTML = '<option value="">Todas</option>' + sources.map(source => `<option value="${workEscape(source)}">${workEscape(source)}</option>`).join('');
        renderWork();
    } catch (error) {
        showToast(error.message || 'Falha ao carregar a Central de Trabalho.', 'error');
    } finally {
        button.disabled = false;
    }
}

async function saveWorkItem(id) {
    const button = document.querySelector(`[data-work-save="${id}"]`);
    if (button) button.disabled = true;
    try {
        const response = await fetch(`/api/v1/trabalho/${id}`, {
            method: 'PATCH',
            silent: true,
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({
                responsavel: document.getElementById(`work-owner-${id}`).value,
                prazo: document.getElementById(`work-deadline-${id}`).value,
                status: document.getElementById(`work-status-${id}`).value,
            }),
        });
        await appReadJson(response);
        showToast('Acompanhamento atualizado.', 'success');
        await loadWork();
    } catch (error) {
        showToast(error.message || 'Não foi possível atualizar o acompanhamento.', 'error');
    } finally {
        if (button?.isConnected) button.disabled = false;
    }
}

document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('work-refresh').addEventListener('click', loadWork);
    ['work-search', 'work-priority-filter', 'work-source-filter'].forEach(id => {
        document.getElementById(id).addEventListener(id === 'work-search' ? 'input' : 'change', renderWork);
    });
    document.addEventListener('click', event => {
        const openButton = event.target.closest('[data-profile-open]');
        if (openButton) {
            openProfileRequest(Number(openButton.dataset.profileOpen));
            return;
        }
        const decision = event.target.closest('[data-profile-modal-decision]');
        if (decision) {
            decideProfileRequest(decision.dataset.profileModalDecision);
            return;
        }
        const button = event.target.closest('[data-work-save]');
        if (button) saveWorkItem(Number(button.dataset.workSave));
    });
    loadWork();
});
