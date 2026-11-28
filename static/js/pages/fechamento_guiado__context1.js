const __page_context_fechamento_guiado__context1 = JSON.parse(document.getElementById('js-context-fechamento_guiado-1').dataset.values);
const __context_value_fechamento_guiado__context1 = (index) => __page_context_fechamento_guiado__context1[index];

let fechamentoAtual = __context_value_fechamento_guiado__context1(0);

function escHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
}

function badgeClass(status) {
    if (status === 'ok' || status === 'conferido') return 'success';
    if (status === 'aviso') return 'warning';
    return 'danger';
}

function setFeedback(message, type = 'success') {
    const el = document.getElementById('fechamento-feedback');
    el.className = `small mt-3 text-${type}`;
    el.textContent = message;
}

function renderList(elId, items, emptyLabel, renderer) {
    const el = document.getElementById(elId);
    if (!el) return;
    if (!items || !items.length) {
        el.innerHTML = `<div class="list-group-item text-muted">${escHtml(emptyLabel)}</div>`;
        return;
    }
    el.innerHTML = items.map(renderer).join('');
}

function renderFechamento(snapshot) {
    fechamentoAtual = snapshot;
    document.getElementById('fechamento-status').textContent = snapshot.fechamento.status;
    document.getElementById('fechamento-bloqueios').textContent = `${snapshot.bloqueios.length} bloqueio(s) critico(s)`;
    document.getElementById('fechamento-pode-finalizar').textContent = snapshot.pode_finalizar ? 'sim' : 'não';
    document.getElementById('fechamento-fechado-por').textContent = snapshot.fechamento.fechado_por || '-';
    document.getElementById('fechamento-fechado-em').textContent = snapshot.fechamento.fechado_em || '';
    document.getElementById('fechamento-observacao').textContent = snapshot.fechamento.observacao || '-';
    const lockBadge = document.getElementById('fechamento-lock-badge');
    if (lockBadge) {
        lockBadge.textContent = snapshot.mes_bloqueado_edicao
            ? 'Edição de ponto/vales bloqueada'
            : 'Edição liberada';
    }
    const btnContabil = document.getElementById('btn-export-contabil');
    if (btnContabil) {
        btnContabil.href = `/api/v1/relatorios/fechamentos/exportacao-contabil?mes=${snapshot.periodo.mes}&ano=${snapshot.periodo.ano}`;
    }
    document.getElementById('fechamento-etapas-body').innerHTML = snapshot.etapas.map(etapa => `
        <tr data-etapa="${escHtml(etapa.key)}">
            <td>
                <div class="fw-semibold">${escHtml(etapa.titulo)}</div>
                <div class="small text-muted">${escHtml(etapa.categoria)}${etapa.critica ? ' · crítica' : ''}</div>
                <div class="small">${escHtml(etapa.detalhe)}</div>
            </td>
            <td>
                <span class="badge text-bg-${badgeClass(etapa.status)}">${escHtml(etapa.status)}</span>
                <div class="small text-muted">Detectado: ${escHtml(etapa.status_detectado)}</div>
            </td>
            <td>
                <div class="d-flex gap-2">
                    <select class="form-select form-select-sm js-step-status" name="status_manual" aria-label="Status manual da etapa">
                        ${['pendente', 'conferido', 'dispensado'].map(status => `<option value="${status}" ${etapa.status_manual === status ? 'selected' : ''}>${status}</option>`).join('')}
                    </select>
                    <button class="btn btn-sm btn-outline-primary js-save-step" type="button" title="Salvar etapa">
                        <i class="bi bi-check2"></i>
                    </button>
                </div>
                ${etapa.comentario ? `<div class="small text-muted mt-1">${escHtml(etapa.comentario)}</div>` : ''}
            </td>
            <td>
                <a class="btn btn-sm btn-outline-secondary" href="${escHtml(etapa.acao_href)}?mes=${snapshot.periodo.mes}&ano=${snapshot.periodo.ano}">
                    <i class="bi bi-box-arrow-up-right"></i>
                </a>
            </td>
        </tr>
    `).join('');

    const cockpit = snapshot.cockpit || {};
    renderList('cockpit-ponto', cockpit.ponto_incompleto, 'Nenhum ponto incompleto', item => `
        <a class="list-group-item list-group-item-action" href="${escHtml(item.href)}">
            <div class="fw-semibold">${escHtml(item.funcionario_nome)}</div>
            <div class="text-muted">${escHtml(item.data)} · ${escHtml(item.detalhe || '')}</div>
        </a>`);
    renderList('cockpit-assinaturas', cockpit.assinaturas_pendentes, 'Nenhuma assinatura pendente', item => `
        <a class="list-group-item list-group-item-action" href="${escHtml(item.href)}">
            <div class="fw-semibold">${escHtml(item.funcionario_nome)}</div>
            <div class="text-muted">${escHtml(item.detalhe || '')}</div>
        </a>`);
    renderList('cockpit-contestacoes', cockpit.contestacoes, 'Nenhuma contestação aberta', item => `
        <div class="list-group-item">
            <div class="d-flex justify-content-between gap-2">
                <div>
                    <div class="fw-semibold">${escHtml(item.funcionario_nome)}</div>
                    <div class="text-muted">${escHtml(item.motivo || '')}</div>
                    <div class="text-muted">${escHtml(item.status)} · ${escHtml(item.criado_em || '')}</div>
                </div>
                <div class="d-flex flex-column gap-1">
                    <a class="btn btn-sm btn-outline-secondary" href="${escHtml(item.href)}" target="_blank" rel="noopener">Espelho</a>
                    <button type="button" class="btn btn-sm btn-outline-success" data-app-event="click" data-app-action="tratarContestacao" data-app-args='[${Number(item.id)},"aceita"]'>Aceitar</button>
                    <button type="button" class="btn btn-sm btn-outline-danger" data-app-event="click" data-app-action="tratarContestacao" data-app-args='[${Number(item.id)},"recusada"]'>Recusar</button>
                </div>
            </div>
        </div>`);

    const hist = snapshot.historico_reaberturas || [];
    const histBody = document.getElementById('historico-reaberturas-body');
    if (histBody) {
        histBody.innerHTML = hist.length ? hist.map(row => `
            <tr>
                <td>${escHtml(row.reaberto_em || '')}</td>
                <td>${escHtml(row.reaberto_por || '')}</td>
                <td>${escHtml(row.status_anterior || '')}</td>
                <td>${escHtml(row.motivo || '')}</td>
            </tr>
        `).join('') : '<tr><td colspan="4" class="text-muted text-center py-3">Sem reaberturas</td></tr>';
    }
}

async function tratarContestacao(id, status) {
    const parecerInformado = await window.showPrompt(status === 'aceita'
        ? 'Parecer do RH (aceite / correção):'
        : 'Parecer do RH (motivo da recusa):', '');
    if (parecerInformado === null) return;
    const parecer = parecerInformado || '';
    if (parecer.trim().length < 3) {
        setFeedback('Informe o parecer do RH.', 'danger');
        return;
    }
    try {
        const response = await fetch(`/api/v1/relatorios/contestacoes/${id}`, {
            method: 'PATCH',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({ status, parecer_rh: parecer })
        });
        await appReadJson(response);
        await carregarFechamento();
        setFeedback(`Contestação ${status}.`);
    } catch (err) {
        setFeedback(err.message, 'danger');
    }
}

async function carregarFechamento() {
    const mes = document.getElementById('fechamento-mes').value;
    const ano = document.getElementById('fechamento-ano').value;
    const response = await fetch(`/api/v1/relatorios/fechamentos/guiado?mes=${encodeURIComponent(mes)}&ano=${encodeURIComponent(ano)}`);
    const envelope = await appReadJson(response);
    const data = envelope.data || {};
    renderFechamento(data.fechamento);
}

function trocarPeriodo() {
    const mes = document.getElementById('fechamento-mes').value;
    const ano = document.getElementById('fechamento-ano').value;
    window.location.href = `/relatorios/fechamento?mes=${encodeURIComponent(mes)}&ano=${encodeURIComponent(ano)}`;
}

document.getElementById('fechamento-etapas-body').addEventListener('click', async event => {
    const button = event.target.closest('.js-save-step');
    if (!button) return;
    const row = button.closest('tr');
    const etapaKey = row.dataset.etapa;
    const status = row.querySelector('.js-step-status').value;
    const comentarioInformado = await window.showPrompt('Comentário da conferência:', '');
    if (comentarioInformado === null) return;
    const comentario = comentarioInformado || '';
    try {
        const response = await fetch('/api/v1/relatorios/fechamentos/guiado/etapas', {
            method: 'PUT',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({
                mes: fechamentoAtual.periodo.mes,
                ano: fechamentoAtual.periodo.ano,
                etapa_key: etapaKey,
                status,
                comentario
            })
        });
        const envelope = await appReadJson(response);
        const data = envelope.data || {};
        renderFechamento(data.fechamento);
        setFeedback('Etapa atualizada.');
    } catch (err) {
        setFeedback(err.message, 'danger');
    }
});

async function finalizarFechamento() {
    if (!await window.showConfirm('Finalizar o fechamento mensal deste período?')) return;
    const observacaoInformada = await window.showPrompt('Observação do fechamento:', '');
    if (observacaoInformada === null) return;
    const observacao = observacaoInformada || '';
    try {
        const response = await fetch('/api/v1/relatorios/fechamentos/guiado/finalizacao', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({
                mes: fechamentoAtual.periodo.mes,
                ano: fechamentoAtual.periodo.ano,
                observacao
            })
        });
        const envelope = await appReadJson(response);
        const data = envelope.data || {};
        renderFechamento(data.fechamento);
        setFeedback('Fechamento finalizado.');
    } catch (err) {
        setFeedback(err.message, 'danger');
    }
}

async function reabrirFechamento() {
    if (!await window.showConfirm('Reabrir o fechamento mensal deste período?')) return;
    const observacaoInformada = await window.showPrompt('Motivo da reabertura (obrigatório, mín. 8 caracteres):', '');
    if (observacaoInformada === null) return;
    const observacao = observacaoInformada || '';
    try {
        const response = await fetch('/api/v1/relatorios/fechamentos/guiado/reabertura', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({
                mes: fechamentoAtual.periodo.mes,
                ano: fechamentoAtual.periodo.ano,
                observacao
            })
        });
        const envelope = await appReadJson(response);
        const data = envelope.data || {};
        renderFechamento(data.fechamento);
        setFeedback('Fechamento reaberto.');
    } catch (err) {
        setFeedback(err.message, 'danger');
    }
}
document.addEventListener('DOMContentLoaded', () => { if (fechamentoAtual) renderFechamento(fechamentoAtual); });
