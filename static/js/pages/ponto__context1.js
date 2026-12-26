const __page_context_ponto__context1 = JSON.parse(document.getElementById('js-context-ponto-1').dataset.values);
const __context_value_ponto__context1 = (index) => __page_context_ponto__context1[index];

const MESES_NOME = ['','janeiro','fevereiro','março','abril','maio','junho',
                    'julho','agosto','setembro','outubro','novembro','dezembro'];

let curFid, curMes, curAno;
let debounceMap = {};
let pontoDaysCache = [];
let pontoMobileSelectedDate = null;
let pendingManualAdjustmentRow = null;

// Estado de falta por turno: { 'YYYY-MM-DD': { t1: bool, t2: bool, t3: bool } }
let faltaTurnoState = {};

// ── init ──────────────────────────────────────────────────────────────────────
(function(){
    const t = new Date();
    const prefillFid = __context_value_ponto__context1(0);
    const prefillMes = __context_value_ponto__context1(1);
    const prefillAno = __context_value_ponto__context1(2);
    const prefillData = __context_value_ponto__context1(3);

    document.getElementById('sel-mes').value = prefillMes || (t.getMonth() + 1);
    document.getElementById('sel-ano').value = prefillAno || t.getFullYear();
    window.pontoTargetDate = prefillData || '';

    if (prefillFid) {
        document.getElementById('sel-func').value = prefillFid;
        loadPonto();
    }
})();

// Botão imprimir
document.getElementById('btn-imprimir').addEventListener('click', function() {
    preparePrintView();
    window.print();
});

document.getElementById('btn-pdf').addEventListener('click', function() {
    const fid = document.getElementById('sel-func').value;
    if (!fid) {
        showToast('Selecione um funcionário para gerar o PDF.', 'warning');
        return;
    }
    const mes = document.getElementById('sel-mes').value;
    const ano = document.getElementById('sel-ano').value;
    window.open(`/ponto/pdf?funcionario_id=${encodeURIComponent(fid)}&mes=${encodeURIComponent(mes)}&ano=${encodeURIComponent(ano)}`, '_blank', 'noopener');
});

window.addEventListener('beforeprint', preparePrintView);

// ── auto-load ─────────────────────────────────────────────────────────────────
['sel-func','sel-mes','sel-ano'].forEach(id => {
    document.getElementById(id).addEventListener('change', loadPonto);
});

// ── helpers ───────────────────────────────────────────────────────────────────
function toMin(v) {
    if (!v) return 0;
    const p = v.split(':');
    return parseInt(p[0]||0)*60 + parseInt(p[1]||0);
}
function normalizeTimeDisplay(v) {
    if (!v || v === '00:00:00' || v === '00:00') return '';
    const p = String(v).split(':');
    if (p.length >= 3) return `${p[0].padStart(2,'0')}:${p[1].padStart(2,'0')}:${p[2].padStart(2,'0')}`;
    if (p.length === 2) return `${p[0].padStart(2,'0')}:${p[1].padStart(2,'0')}:00`;
    return String(v);
}
function minToHm(m) {
    m = Math.max(0, Math.round(m));
    const h = Math.floor(m/60), mm = m%60;
    return String(h).padStart(2,'0')+':'+String(mm).padStart(2,'0');
}
function calcTurn(e,s){ return (e&&s) ? Math.max(0,toMin(s)-toMin(e)) : 0; }

function escAttr(str) {
    return escHtml(str).replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function preparePrintView() {
    const nome = document.getElementById('emp-name').textContent || 'Funcionario';
    const mes = MESES_NOME[parseInt(document.getElementById('sel-mes').value)] || '';
    const ano = document.getElementById('sel-ano').value || '';

    document.getElementById('print-subtitulo').textContent = `${nome} - ${mes} de ${ano}`;

    document.querySelectorAll('#tbody-ponto tr').forEach(row => {
        const status = row.querySelector('.status-sel');
        const statusCell = row.querySelector('.td-status');
        if (status && statusCell) statusCell.dataset.printStatus = status.value || '';

        const obs = row.querySelector('.obs-input');
        const obsCell = row.querySelector('.td-obs');
        if (obs && obsCell) obsCell.dataset.printObs = obs.value || '';

        row.querySelectorAll('.td-falta-turno').forEach(cell => {
            const btn = cell.querySelector('.btn-falta-turno');
            cell.dataset.printFalta = btn && btn.classList.contains('active') ? 'F' : '';
        });
    });
}

function showBadge(state, msg) {
    const b = document.getElementById('save-badge');
    b.className = 'save-badge ' + state;
    b.textContent = msg;
    clearTimeout(b._t);
    if (state !== 'saving') b._t = setTimeout(() => { b.className='save-badge'; }, 2200);
}

function cancelScheduledSaves() {
    Object.values(debounceMap).forEach(timer => clearTimeout(timer));
    debounceMap = {};
}

function setManualAdjustmentDialogActive(active) {
    const pontoWrap = document.querySelector('.ponto-wrap');
    if (pontoWrap) pontoWrap.inert = Boolean(active);
}

function closeManualAdjustmentDialog(reloadFromServer = false) {
    const overlay = document.getElementById('ponto-adjustment-overlay');
    overlay.hidden = true;
    setManualAdjustmentDialogActive(false);
    cancelScheduledSaves();
    pendingManualAdjustmentRow = null;
    document.getElementById('ponto-adjustment-reason').value = '';
    document.getElementById('ponto-adjustment-error').textContent = '';
    if (reloadFromServer) loadPonto();
}

function openManualAdjustmentDialog(rowId, changes) {
    const overlay = document.getElementById('ponto-adjustment-overlay');
    if (!overlay.hidden && pendingManualAdjustmentRow !== rowId) return false;
    cancelScheduledSaves();
    pendingManualAdjustmentRow = rowId;
    const fields = document.getElementById('ponto-adjustment-fields');
    const labels = (changes || [])
        .map(item => item && (item.label || item.campo))
        .filter(Boolean);
    document.getElementById('ponto-adjustment-context').textContent =
        `Registro de ${rowId}: informe o motivo do lançamento ou da alteração manual.`;
    fields.replaceChildren();
    (labels.length ? labels : ['Horário ou status']).forEach(label => {
        const item = document.createElement('li');
        item.textContent = String(label);
        fields.appendChild(item);
    });
    document.getElementById('ponto-adjustment-reason').value = '';
    document.getElementById('ponto-adjustment-error').textContent = '';
    overlay.hidden = false;
    setManualAdjustmentDialogActive(true);
    document.getElementById('ponto-adjustment-reason').focus();
    return true;
}

document.getElementById('ponto-adjustment-cancel').addEventListener('click', () => {
    closeManualAdjustmentDialog(true);
});
document.getElementById('ponto-adjustment-confirm').addEventListener('click', async () => {
    const reason = document.getElementById('ponto-adjustment-reason').value.trim();
    const error = document.getElementById('ponto-adjustment-error');
    if (reason.length < 8) {
        error.textContent = 'Informe uma justificativa com pelo menos 8 caracteres.';
        return;
    }
    const rowId = pendingManualAdjustmentRow;
    if (!rowId) return;
    const button = document.getElementById('ponto-adjustment-confirm');
    button.disabled = true;
    const saved = await saveRow(rowId, reason);
    button.disabled = false;
    if (saved) closeManualAdjustmentDialog(true);
    else if (!document.getElementById('ponto-adjustment-overlay').hidden) {
        error.textContent = 'A alteração não foi salva. Revise os dados e tente novamente.';
    }
});
document.addEventListener('keydown', event => {
    const overlay = document.getElementById('ponto-adjustment-overlay');
    if (event.key === 'Escape' && !overlay.hidden) {
        closeManualAdjustmentDialog(true);
    }
});

// ── load ──────────────────────────────────────────────────────────────────────
async function loadPonto() {
    cancelScheduledSaves();
    const adjustmentOverlay = document.getElementById('ponto-adjustment-overlay');
    if (!adjustmentOverlay.hidden) closeManualAdjustmentDialog(false);
    const fid = document.getElementById('sel-func').value;
    const mes = parseInt(document.getElementById('sel-mes').value);
    const ano = parseInt(document.getElementById('sel-ano').value);

    if (!fid) {
        document.getElementById('emp-header').hidden = true;
        document.getElementById('total-footer').hidden = true;
        document.getElementById('tbody-ponto').innerHTML =
            '<tr><td colspan="19" class="empty-table-message">Selecione um funcionário.</td></tr>';
        pontoDaysCache = [];
        pontoMobileSelectedDate = null;
        const mobileList = document.getElementById('ponto-mobile-list');
        const mobileDetail = document.getElementById('ponto-mobile-detail');
        if (mobileDetail) mobileDetail.hidden = true;
        if (mobileList) {
            mobileList.hidden = false;
            mobileList.innerHTML = `<div class="app-empty-state empty-state-spacious">
                <div class="app-empty-title">Selecione um funcionário</div>
                <div class="app-empty-detail">O calendário do mês aparece aqui no celular.</div>
            </div>`;
        }
        return;
    }
    curFid = fid; curMes = mes; curAno = ano;
    faltaTurnoState = {};

    const resp = await fetch(`/api/v1/ponto?funcionario_id=${fid}&mes=${mes}&ano=${ano}`);
    if (!resp.ok) { showToast('Erro ao carregar dados.', 'error'); return; }
    const envelope = await appReadJson(resp);
    const data = envelope.data || {};

    // employee header
    const hdr = document.getElementById('emp-header');
    hdr.hidden = false;
    document.getElementById('emp-name').textContent = data.func_nome || '';
    document.getElementById('emp-sub').textContent  =
        (data.func_cargo||'') + ' — ' + MESES_NOME[mes] + ' ' + ano;

    // Restaurar estado de falta por turno do backend
    data.days.forEach(d => {
        if (d.falta_t1 || d.falta_t2 || d.falta_t3) {
            faltaTurnoState[d.data] = { t1: !!d.falta_t1, t2: !!d.falta_t2, t3: !!d.falta_t3 };
        }
    });

    renderTable(data.days, data.totais, data.tipo_pagamento);
    focusTargetDate();
}

// Dia passado com turno só com entrada ou só com saída (mesma regra do aviso da tela inicial).
function turnoIncompleto(dateStr, marcas) {
    const hoje = new Date().toLocaleDateString('sv-SE');
    if (dateStr >= hoje) return false;
    const fs = faltaTurnoState[dateStr] || {};
    return [1, 2, 3].some(n => !fs[`t${n}`]
        && Boolean(normalizeTimeDisplay(marcas[`e${n}`])) !== Boolean(normalizeTimeDisplay(marcas[`s${n}`])));
}

// ── render ────────────────────────────────────────────────────────────────────
function renderTable(days, totais, tipo_pagamento) {
    const table = document.getElementById('tabela-ponto');
    if (tipo_pagamento === 'hora') {
        table.classList.add('hide-extras');
        document.getElementById('tf-extras-label').classList.add('hide-extras-tf');
        document.getElementById('tf-extras').classList.add('hide-extras-tf');
        document.getElementById('tf-faltas-label').classList.add('hide-extras-tf');
        document.getElementById('tf-faltas').classList.add('hide-extras-tf');
    } else {
        table.classList.remove('hide-extras');
        document.getElementById('tf-extras-label').classList.remove('hide-extras-tf');
        document.getElementById('tf-extras').classList.remove('hide-extras-tf');
        document.getElementById('tf-faltas-label').classList.remove('hide-extras-tf');
        document.getElementById('tf-faltas').classList.remove('hide-extras-tf');
    }

    let html = '';
    days.forEach(d => {
        const wkClass = d.is_weekend ? ' wknd' : '';
        const fs = faltaTurnoState[d.data] || { t1: false, t2: false, t3: false };

        const erroClass = turnoIncompleto(d.data, d) ? ' pt-row-incompleto' : '';

        html += `<tr class="pt-row${wkClass}${erroClass}" id="row-${d.data}" data-date="${d.data}">`;

        // Day cell
        html += `<td class="td-day">
            <span class="dn">${String(d.dia).padStart(2,'0')}</span>
            <span class="ds">${d.dia_sem}</span>
        </td>`;

        // Status cell
        const statusClass = d.status_dia !== 'Trabalho' ? 'status-sel status-warning' : 'status-sel status-normal';
        html += `<td class="td-status" data-print-status="${escAttr(d.status_dia || 'Trabalho')}">
            <select class="${statusClass}" data-row="${d.data}" data-app-event="change" data-app-action="saveRow" data-app-args='["${escAttr(d.data)}"]'>
                <option value="Trabalho" ${d.status_dia==='Trabalho'?'selected':''}>Trabalho</option>
                <option value="Falta"    ${d.status_dia==='Falta'?'selected':''}>Falta</option>
                <option value="Férias"   ${d.status_dia==='Férias'?'selected':''}>Férias</option>
                <option value="Atestado" ${d.status_dia==='Atestado'?'selected':''}>Atestado</option>
                <option value="Feriado"  ${d.status_dia==='Feriado'?'selected':''}>Feriado</option>
                <option value="Folga"    ${d.status_dia==='Folga'?'selected':''}>Folga</option>
            </select>
        </td>`;

        // Turno 1
        html += faltaBtnCell(d.data, 't1', fs.t1);
        html += timeCell(d.data, 'e1', d.e1, fs.t1, d.origens?.entrada1);
        html += timeCell(d.data, 's1', d.s1, fs.t1, d.origens?.saida1);
        html += `<td class="td-tot sep" id="t1-${d.data}">${totSpan(fs.t1 ? 'FALTA' : d.t1, 'v-t1', fs.t1)}</td>`;

        // Turno 2
        html += faltaBtnCell(d.data, 't2', fs.t2);
        html += timeCell(d.data, 'e2', d.e2, fs.t2, d.origens?.entrada2);
        html += timeCell(d.data, 's2', d.s2, fs.t2, d.origens?.saida2);
        html += `<td class="td-tot sep" id="t2-${d.data}">${totSpan(fs.t2 ? 'FALTA' : d.t2, 'v-t2', fs.t2)}</td>`;

        // Turno 3
        html += faltaBtnCell(d.data, 't3', fs.t3);
        html += timeCell(d.data, 'e3', d.e3, fs.t3, d.origens?.entrada3);
        html += timeCell(d.data, 's3', d.s3, fs.t3, d.origens?.saida3);
        html += `<td class="td-tot sep" id="t3-${d.data}">${totSpan(fs.t3 ? 'FALTA' : d.t3, 'v-t3', fs.t3)}</td>`;

        // Total
        html += `<td class="td-tot" id="tot-${d.data}">${totSpan(d.total,'v-total')}</td>`;

        // Extras & Faltas
        html += `<td class="td-tot td-ext50 td-ext50-border" id="ext50-${d.data}">${totSpan(d.extras_50,'v-ext50')}</td>`;
        html += `<td class="td-tot td-ext100" id="ext100-${d.data}">${totSpan(d.extras_100,'v-ext100')}</td>`;
        html += `<td class="td-tot td-falta"  id="falta-${d.data}">${totSpan(d.faltas,'v-falta')}</td>`;

        // Observação
        html += `<td class="td-obs" data-print-obs="${escAttr(d.observacao || '')}"><input type="text" class="form-control form-control-sm obs-input" data-row="${escAttr(d.data)}" value="${escAttr(d.observacao || '')}" placeholder="Justificativa da correção" title="Justificativa ou observação da correção"></td>`;

        html += `</tr>`;
    });
    document.getElementById('tbody-ponto').innerHTML = html;
    pontoDaysCache = days;
    renderMobilePontoList(days);

    // footer
    document.getElementById('total-footer').hidden = false;
    document.getElementById('tf-total').textContent = totais.total || '00:00';
    const e50 = toMin(totais.extras_50), e100 = toMin(totais.extras_100);
    document.getElementById('tf-extras').textContent = minToHm(e50 + e100);
    document.getElementById('tf-faltas').textContent = totais.faltas || '00:00';

    bindEditing();
    bindFaltaButtons();
    bindObsInputs();
}

function formatTimeShort(val) {
    if (!val || val === '00:00:00' || val === '00:00') return '—';
    const parts = String(val).split(':');
    if (parts.length >= 2) return `${parts[0]}:${parts[1]}`;
    return val;
}

function renderMobilePontoList(days) {
    const list = document.getElementById('ponto-mobile-list');
    const detail = document.getElementById('ponto-mobile-detail');
    if (!list || !detail) return;

    if (!days || !days.length) {
        list.hidden = false;
        detail.hidden = true;
        list.innerHTML = `<div class="app-empty-state empty-state-spacious">
            <div class="app-empty-title">Sem dias no período</div>
        </div>`;
        return;
    }

    // Se havia detalhe aberto, reabre no mesmo dia apos save/reload
    if (pontoMobileSelectedDate && days.some(d => d.data === pontoMobileSelectedDate)) {
        openMobilePontoDay(pontoMobileSelectedDate);
        return;
    }

    pontoMobileSelectedDate = null;
    detail.hidden = true;
    list.hidden = false;
    list.innerHTML = days.map(d => {
        const fs = faltaTurnoState[d.data] || { t1: false, t2: false, t3: false };
        const t1 = fs.t1 ? 'Falta' : `${formatTimeShort(d.e1)}-${formatTimeShort(d.s1)}`;
        const t2 = fs.t2 ? 'Falta' : `${formatTimeShort(d.e2)}-${formatTimeShort(d.s2)}`;
        const times = `1º ${t1} · 2º ${t2}`;
        return `
            <button type="button" class="ponto-day-card${d.is_weekend ? ' wknd' : ''}${turnoIncompleto(d.data, d) ? ' incompleto' : ''}" data-date="${escAttr(d.data)}">
                <div>
                    <span class="dn">${String(d.dia).padStart(2,'0')}</span>
                    <span class="ds">${escHtml(d.dia_sem || '')}</span>
                </div>
                <div class="meta">
                    <div class="status">${escHtml(d.status_dia || 'Trabalho')}${turnoIncompleto(d.data, d) ? ' · turno incompleto' : ''}</div>
                    <div class="times">${escHtml(times)}</div>
                </div>
                <div class="total">${escHtml(d.total || '00:00')}</div>
            </button>
        `;
    }).join('');

    list.querySelectorAll('.ponto-day-card').forEach(btn => {
        btn.addEventListener('click', () => openMobilePontoDay(btn.dataset.date));
    });
}

function openMobilePontoDay(dateStr) {
    const list = document.getElementById('ponto-mobile-list');
    const detail = document.getElementById('ponto-mobile-detail');
    const day = pontoDaysCache.find(d => d.data === dateStr);
    if (!list || !detail || !day) return;

    pontoMobileSelectedDate = dateStr;
    list.hidden = true;
    detail.hidden = false;

    const fs = faltaTurnoState[dateStr] || { t1: false, t2: false, t3: false };
    const turnos = [
        { key: 't1', e: 'e1', s: 's1', label: '1º Turno', falta: fs.t1, ev: day.e1, sv: day.s1, eo: day.origens?.entrada1, so: day.origens?.saida1 },
        { key: 't2', e: 'e2', s: 's2', label: '2º Turno', falta: fs.t2, ev: day.e2, sv: day.s2, eo: day.origens?.entrada2, so: day.origens?.saida2 },
        { key: 't3', e: 'e3', s: 's3', label: '3º Turno', falta: fs.t3, ev: day.e3, sv: day.s3, eo: day.origens?.entrada3, so: day.origens?.saida3 }
    ];

    detail.innerHTML = `
        <div class="ponto-mobile-detail-header">
            <div>
                <h3>${String(day.dia).padStart(2,'0')} · ${escHtml(day.dia_sem || '')}</h3>
                <div class="text-muted small">${escHtml(dateStr)}</div>
            </div>
            <button type="button" class="btn btn-outline-secondary btn-sm" id="ponto-mobile-back">
                <i class="bi bi-arrow-left me-1"></i>Mês
            </button>
        </div>
        <div class="ponto-mobile-field">
            <label for="mob-status-${escAttr(dateStr)}">Status do dia</label>
            <select id="mob-status-${escAttr(dateStr)}" class="form-select" data-mobile-status="${escAttr(dateStr)}">
                ${['Trabalho','Falta','Férias','Atestado','Feriado','Folga'].map(st =>
                    `<option value="${st}" ${day.status_dia===st?'selected':''}>${st}</option>`
                ).join('')}
            </select>
        </div>
        <div class="ponto-mobile-turnos">
            ${turnos.map(t => `
                <div class="ponto-mobile-turno">
                    <div class="ponto-mobile-turno-title">
                        <span>${t.label}</span>
                        <button type="button" class="btn-falta-turno-mobile${t.falta?' active':''}"
                                data-mobile-falta="${escAttr(dateStr)}" data-turno="${t.key}">Falta</button>
                    </div>
                    <div class="ponto-mobile-turno-grid">
                        <div class="ponto-mobile-field mb-0">
                            <label>Entrada ${mobileOriginButton(dateStr, t.e, t.eo)}</label>
                            <input type="time" step="1" class="form-control"
                                   data-mobile-time="${escAttr(dateStr)}" data-field="${t.e}"
                                   value="${t.falta ? '' : escAttr(normalizeTimeDisplay(t.ev) || '')}"
                                   ${t.falta ? 'disabled' : ''}>
                        </div>
                        <div class="ponto-mobile-field mb-0">
                            <label>Saída ${mobileOriginButton(dateStr, t.s, t.so)}</label>
                            <input type="time" step="1" class="form-control"
                                   data-mobile-time="${escAttr(dateStr)}" data-field="${t.s}"
                                   value="${t.falta ? '' : escAttr(normalizeTimeDisplay(t.sv) || '')}"
                                   ${t.falta ? 'disabled' : ''}>
                        </div>
                    </div>
                </div>
            `).join('')}
        </div>
        <div class="ponto-mobile-field mt-3">
            <label for="mob-obs-${escAttr(dateStr)}">Justificativa</label>
            <input type="text" id="mob-obs-${escAttr(dateStr)}" class="form-control"
                   data-mobile-obs="${escAttr(dateStr)}"
                   value="${escAttr(day.observacao || '')}"
                   placeholder="Justificativa da correção">
        </div>
        <div class="small text-muted">Total do dia: <strong>${escHtml(day.total || '00:00')}</strong></div>
    `;

    detail.querySelector('#ponto-mobile-back').addEventListener('click', () => {
        pontoMobileSelectedDate = null;
        detail.hidden = true;
        list.hidden = false;
        renderMobilePontoList(pontoDaysCache);
    });

    const statusSel = detail.querySelector(`[data-mobile-status="${dateStr}"]`);
    if (statusSel) {
        statusSel.addEventListener('change', () => {
            const desk = document.querySelector(`select.status-sel[data-row="${dateStr}"]`);
            if (desk) {
                desk.value = statusSel.value;
                desk.dispatchEvent(new Event('change'));
            } else {
                saveRow(dateStr);
            }
            day.status_dia = statusSel.value;
        });
    }

    detail.querySelectorAll('[data-mobile-falta]').forEach(btn => {
        btn.addEventListener('click', () => {
            const deskBtn = document.querySelector(
                `.btn-falta-turno[data-row="${dateStr}"][data-turno="${btn.dataset.turno}"]`
            );
            if (deskBtn) deskBtn.click();
            // Reabre detalhe com estado atualizado apos toggle visual
            setTimeout(() => openMobilePontoDay(dateStr), 0);
        });
    });

    detail.querySelectorAll('[data-mobile-time]').forEach(inp => {
        inp.addEventListener('change', () => {
            const deskInp = document.querySelector(
                `.time-inp[data-row="${dateStr}"][data-field="${inp.dataset.field}"]`
            );
            if (deskInp) {
                deskInp.value = inp.value;
                deskInp.classList.add('active');
                commitCell(deskInp);
            }
            day[inp.dataset.field] = inp.value;
        });
    });

    const obs = detail.querySelector(`[data-mobile-obs="${dateStr}"]`);
    if (obs) {
        obs.addEventListener('change', () => {
            const deskObs = document.querySelector(`.obs-input[data-row="${dateStr}"]`);
            if (deskObs) {
                deskObs.value = obs.value;
                deskObs.dispatchEvent(new Event('change'));
            } else {
                schedSave(dateStr);
            }
            day.observacao = obs.value;
        });
    }
}

function focusTargetDate() {
    const targetDate = window.pontoTargetDate;
    if (!targetDate) return;
    const row = document.getElementById(`row-${targetDate}`);
    if (!row) return;
    // No celular a tabela fica escondida: abre direto o dia.
    if (!row.offsetParent) {
        window.pontoTargetDate = '';
        openMobilePontoDay(targetDate);
        document.getElementById('ponto-mobile-detail')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
        return;
    }
    row.classList.add('pt-row-target');
    row.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
    setTimeout(() => row.classList.remove('pt-row-target'), 9000);
    window.pontoTargetDate = '';
}

// ── Botão de falta por turno ──────────────────────────────────────────────────
function faltaBtnCell(rowId, turno, isActive) {
    return `<td class="td-tot td-falta-turno ponto-falta-cell" data-print-falta="${isActive ? 'F' : ''}">
        <button class="btn-falta-turno${isActive?' active':''}"
                data-row="${rowId}" data-turno="${turno}"
                title="Marcar/desmarcar falta neste turno">F</button>
    </td>`;
}

function bindObsInputs() {
    document.querySelectorAll('.obs-input').forEach(inp => {
        inp.addEventListener('change', function() {
            schedSave(this.dataset.row);
        });
    });
}

function bindFaltaButtons() {
    document.querySelectorAll('.btn-falta-turno').forEach(btn => {
        btn.addEventListener('click', function() {
            const rowId = this.dataset.row;
            const turno = this.dataset.turno;
            if (!faltaTurnoState[rowId]) faltaTurnoState[rowId] = { t1: false, t2: false, t3: false };
            faltaTurnoState[rowId][turno] = !faltaTurnoState[rowId][turno];
            const isNowFalta = faltaTurnoState[rowId][turno];
            this.classList.toggle('active', isNowFalta);
            const fieldE = turno === 't1' ? 'e1' : turno === 't2' ? 'e2' : 'e3';
            const fieldS = turno === 't1' ? 's1' : turno === 't2' ? 's2' : 's3';
            setTurnoFaltaVisual(rowId, fieldE, fieldS, turno, isNowFalta);
            schedSave(rowId);
        });
    });
}

function setTurnoFaltaVisual(rowId, fieldE, fieldS, turno, isFalta) {
    [fieldE, fieldS].forEach(field => {
        const inp  = document.querySelector(`.time-inp[data-row="${rowId}"][data-field="${field}"]`);
        const span = document.querySelector(`.time-val[data-row="${rowId}"][data-field="${field}"]`);
        if (!inp || !span) return;
        inp.disabled = isFalta;
        if (isFalta) {
            span.textContent = 'FALTA';
            span.classList.remove('empty');
            span.classList.add('falta-mode');
        } else {
            const v = inp.value;
            span.textContent = normalizeTimeDisplay(v) || '—:—:—';
            if (!v) span.classList.add('empty');
            span.classList.remove('falta-mode');
        }
    });
    // Total do turno
    const totId = turno.replace('t','t') + '-' + rowId; // ex: t1-2024-01-01
    const totEl = document.getElementById(`${turno.replace('t1','t1').replace('t2','t2').replace('t3','t3')}-${rowId}`);
    // mapear turno -> id prefix
    const prefMap = { t1: 't1', t2: 't2', t3: 't3' };
    const totElById = document.getElementById(`${prefMap[turno]}-${rowId}`);
    if (totElById) {
        totElById.innerHTML = isFalta
            ? `<span class="v-falta text-size-10">FALTA</span>`
            : `<span class="v-zero">00:00</span>`;
    }
}

function originFieldName(field) {
    return ({e1:'entrada1',s1:'saida1',e2:'entrada2',s2:'saida2',e3:'entrada3',s3:'saida3'})[field] || field;
}

function originButton(rowId, field, origin, extraClass = '') {
    if (!origin) return '';
    const title = [origin.campo_label, origin.origem_label, origin.dispositivo_nome, origin.obra_local]
        .filter(Boolean).join(' - ');
    return `<button type="button" class="time-origin-btn origin-${escAttr(origin.origem || '')} ${extraClass}"
        title="${escAttr(title)}" aria-label="Ver origem de ${escAttr(origin.campo_label || field)}"
        data-app-event="click" data-app-action="openOriginHistory" data-app-stop-propagation="true" data-app-args='["${escAttr(rowId)}","${escAttr(originFieldName(field))}"]'>
        <i class="bi bi-${escAttr(origin.icone || 'question-circle')}"></i>
    </button>`;
}

function mobileOriginButton(rowId, field, origin) {
    if (!origin) return '';
    return originButton(rowId, field, origin, 'position-static d-inline-block ms-1');
}

async function openOriginHistory(rowId, field) {
    const overlay = document.getElementById('ponto-origin-overlay');
    const body = document.getElementById('ponto-origin-history');
    const day = pontoDaysCache.find(item => item.data === rowId);
    const current = day?.origens?.[field];
    document.getElementById('ponto-origin-title').textContent = current?.campo_label || 'Histórico da marcação';
    document.getElementById('ponto-origin-context').textContent = `${rowId} · ${current?.origem_label || 'Origem'}`;
    body.innerHTML = '<div class="text-muted">Carregando histórico...</div>';
    overlay.hidden = false;
    try {
        const params = new URLSearchParams({funcionario_id: curFid, data: rowId, campo: field});
        const response = await fetch(`/api/v1/ponto/marcacoes/historico?${params}`);
        const envelope = await appReadJson(response);
        const payload = envelope.data || {};
        body.innerHTML = payload.historico.length ? payload.historico.map(item => {
            const before = item.horario_anterior || 'vazio';
            const after = item.horario_novo || 'vazio';
            const origin = item.origem_nova_label || item.origem_anterior_label || 'Origem removida';
            return `<div class="ponto-origin-event">
                <strong>${escHtml(before)} → ${escHtml(after)} · ${escHtml(origin)}</strong>
                ${item.justificativa ? `<small>Justificativa: ${escHtml(item.justificativa)}</small>` : ''}
                <small>${escHtml(item.usuario || 'sistema')} · ${escHtml(item.criado_em || '')}</small>
            </div>`;
        }).join('') : '<div class="text-muted">Não há eventos anteriores para esta marcação.</div>';
    } catch (error) {
        body.innerHTML = `<div class="text-danger">${escHtml(error.message)}</div>`;
    }
}

document.getElementById('ponto-origin-close').addEventListener('click', () => {
    document.getElementById('ponto-origin-overlay').hidden = true;
});

function timeCell(rowId, field, val, isFalta, origin) {
    const normalized = normalizeTimeDisplay(val);
    const disp = isFalta ? 'FALTA' : (normalized || '—:—:—');
    const isEmpty = !isFalta && (!val || val === '00:00:00' || val === '00:00');
    const faltaClass = isFalta ? ' falta-mode' : '';
    const emptyClass = isEmpty ? ' empty' : '';
    const disabledAttr = isFalta ? 'disabled' : '';
    return `<td class="td-time" data-row="${rowId}" data-field="${field}">
        <span class="time-val${emptyClass}${faltaClass}" data-row="${rowId}" data-field="${field}">${disp}</span>
        ${originButton(rowId, field, origin)}
        <input type="time" class="time-inp" data-row="${rowId}" data-field="${field}"
               step="1" value="${(isFalta||isEmpty)?'':normalized}" ${disabledAttr}>
    </td>`;
}

function totSpan(val, cls, isFalta) {
    if (isFalta) return `<span class="v-falta text-size-10">FALTA</span>`;
    if (!val || val === '00:00:00' || val === '00:00') return `<span class="v-zero">00:00</span>`;
    return `<span class="${cls}">${val}</span>`;
}

// ── inline editing ────────────────────────────────────────────────────────────
function bindEditing() {
    document.querySelectorAll('.time-val').forEach(span => {
        span.addEventListener('click', function() {
            if (this.classList.contains('falta-mode')) return; // Bloqueado quando é falta de turno
            const td   = this.closest('td.td-time');
            const inp  = td.querySelector('.time-inp');
            if (inp && inp.disabled) return;
            this.classList.add('editing');
            inp.classList.add('active');
            inp.focus();
            inp.select();
        });
    });

    document.querySelectorAll('.time-inp').forEach(inp => {
        inp.addEventListener('blur', function() { if (!this.disabled) commitCell(this); });
        inp.addEventListener('keydown', function(e) {
            if (e.key === 'Enter') {
                e.preventDefault();
                this.blur();
                const tds = [...document.querySelectorAll('td.td-time')];
                const myTd = this.closest('td');
                const idx = tds.indexOf(myTd);
                if (idx >= 0 && idx + 1 < tds.length) {
                    const nextSpan = tds[idx+1].querySelector('.time-val');
                    if (nextSpan && !nextSpan.classList.contains('falta-mode')) nextSpan.click();
                }
            }
            if (e.key === 'Escape') {
                const span = this.closest('td').querySelector('.time-val');
                this.classList.remove('active');
                span.classList.remove('editing');
            }
            if (e.key === 'Tab') {
                e.preventDefault();
                this.blur();
            }
        });
        inp.addEventListener('input', function() {
            recalcRow(this.dataset.row);
        });
    });
}

function commitCell(inp) {
    const td   = inp.closest('td.td-time');
    const span = td.querySelector('.time-val');
    const val  = inp.value;
    inp.classList.remove('active');
    span.classList.remove('editing');
    if (val) {
        span.textContent = normalizeTimeDisplay(val);
        span.classList.remove('empty');
    } else {
        span.textContent = '—:—:—';
        span.classList.add('empty');
    }
    recalcRow(inp.dataset.row);
    schedSave(inp.dataset.row);
}

function getVal(rowId, field) {
    const inp = document.querySelector(`.time-inp[data-row="${rowId}"][data-field="${field}"]`);
    return inp ? inp.value : '';
}

function getFaltaTurno(rowId, turno) {
    return !!(faltaTurnoState[rowId] && faltaTurnoState[rowId][turno]);
}

function recalcRow(rowId) {
    const ft = faltaTurnoState[rowId] || {};
    const e1 = ft.t1 ? '' : getVal(rowId,'e1'), s1 = ft.t1 ? '' : getVal(rowId,'s1');
    const e2 = ft.t2 ? '' : getVal(rowId,'e2'), s2 = ft.t2 ? '' : getVal(rowId,'s2');
    const e3 = ft.t3 ? '' : getVal(rowId,'e3'), s3 = ft.t3 ? '' : getVal(rowId,'s3');
    const t1 = calcTurn(e1,s1), t2 = calcTurn(e2,s2), t3 = calcTurn(e3,s3);
    const tot = t1+t2+t3;
    document.getElementById('row-' + rowId)?.classList.toggle(
        'pt-row-incompleto', turnoIncompleto(rowId, {e1, s1, e2, s2, e3, s3}));
    if (!ft.t1) setTot('t1-'+rowId, t1, 'v-t1');
    if (!ft.t2) setTot('t2-'+rowId, t2, 'v-t2');
    if (!ft.t3) setTot('t3-'+rowId, t3, 'v-t3');

    const statEl = document.querySelector(`.status-sel[data-row="${rowId}"]`);
    if (statEl && statEl.value !== 'Trabalho') {
        statEl.style.color = '';
        statEl.style.fontWeight = '';
        statEl.classList.add('status-warning');
        statEl.classList.remove('status-normal');
    } else if (statEl) {
        statEl.style.color = '';
        statEl.style.fontWeight = '';
        statEl.classList.remove('status-warning');
        statEl.classList.add('status-normal');
        setTot('tot-'+rowId, tot, 'v-total');
    }
}

function setTot(id, min, cls) {
    const td = document.getElementById(id);
    if (!td) return;
    td.innerHTML = min > 0
        ? `<span class="${cls}">${minToHm(min)}</span>`
        : `<span class="v-zero">00:00</span>`;
}

function schedSave(rowId) {
    if (!document.getElementById('ponto-adjustment-overlay').hidden) return;
    clearTimeout(debounceMap[rowId]);
    debounceMap[rowId] = setTimeout(() => saveRow(rowId), 1800);
}

async function saveRow(rowId, justificativaAlteracao = '') {
    clearTimeout(debounceMap[rowId]);
    delete debounceMap[rowId];
    showBadge('saving', '💾 Salvando...');
    const statEl = document.querySelector(`.status-sel[data-row="${rowId}"]`);
    const status_dia = statEl ? statEl.value : 'Trabalho';
    const ft = faltaTurnoState[rowId] || {};
    const obsInput = document.querySelector(`.obs-input[data-row="${rowId}"]`);
    const cachedDay = pontoDaysCache.find(day => day.data === rowId);
    const body = {
        funcionario_id: curFid,
        data: rowId,
        e1: getVal(rowId,'e1'), s1: getVal(rowId,'s1'),
        e2: getVal(rowId,'e2'), s2: getVal(rowId,'s2'),
        e3: getVal(rowId,'e3'), s3: getVal(rowId,'s3'),
        status_dia: status_dia,
        falta_t1: !!ft.t1,
        falta_t2: !!ft.t2,
        falta_t3: !!ft.t3,
        observacao: obsInput ? obsInput.value : '',
        justificativa_alteracao: justificativaAlteracao,
        versao_esperada: cachedDay ? (cachedDay.versao || '') : ''
    };
    try {
        const r = await fetch('/api/v1/ponto', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken
            },
            body: JSON.stringify(body)
        });
        const envelope = await r.json().catch(() => ({}));
        const responseData = envelope.data || {};
        const responseError = envelope.error || {};
        if (r.ok) {
            if (obsInput && Object.prototype.hasOwnProperty.call(responseData, 'observacao')) {
                obsInput.value = responseData.observacao || '';
                if (cachedDay) cachedDay.observacao = obsInput.value;
            }
            if (cachedDay && Object.prototype.hasOwnProperty.call(responseData, 'versao')) {
                cachedDay.versao = responseData.versao || '';
                if (responseData.removido) cachedDay.tem_registro = false;
                else if (responseData.alterado) cachedDay.tem_registro = true;
            }
            showBadge('saved', responseData.alterado === false ? '✓ Sem alterações' : '✓ Salvo');
            updateFooterTotal();
            recalcRow(rowId);
            return true;
        } else {
            if (responseError.code === 'justificativa_alteracao_obrigatoria') {
                showBadge('error', 'Justificativa obrigatória');
                openManualAdjustmentDialog(rowId, responseData.alteracoes || []);
                return false;
            }
            if (
                responseError.code === 'registro_ponto_desatualizado'
                || responseError.code === 'versao_ponto_obrigatoria'
            ) {
                cancelScheduledSaves();
                closeManualAdjustmentDialog(false);
                await loadPonto();
                showBadge('error', 'Registro atualizado por outra origem');
                showToast(
                    'Chegou uma nova batida ou alteração. Recarregamos o dia para não sobrescrever o registro.',
                    'warning'
                );
                return false;
            }
            const errMsg = responseError.message || `Erro ao salvar (${r.status})`;
            showBadge('error', `✗ ${errMsg}`);
            return false;
        }
    } catch (err) {
        showBadge('error', '✗ Sem conexão');
        return false;
    }
}

async function updateFooterTotal() {
    const resp = await fetch(`/api/v1/ponto?funcionario_id=${curFid}&mes=${curMes}&ano=${curAno}`);
    if (!resp.ok) return;
    const envelope = await appReadJson(resp);
    const data = envelope.data || {};
    document.getElementById('tf-total').textContent = data.totais.total || '00:00';
    const e50 = toMin(data.totais.extras_50), e100 = toMin(data.totais.extras_100);
    document.getElementById('tf-extras').textContent = minToHm(e50 + e100);
    document.getElementById('tf-faltas').textContent = data.totais.faltas || '00:00';

    data.days.forEach(d => {
        setTot('tot-'+d.data, d.total_min, 'v-total');
        setTot('ext50-'+d.data, d.extras_50_min, 'v-ext50');
        setTot('ext100-'+d.data, d.extras_100_min, 'v-ext100');
        setTot('falta-'+d.data, d.faltas_min, 'v-falta');
    });
}

// ── Dark Mode & Responsividade ──────────────────────────────────────────────
(function() {
    // Detectar e aplicar preferência de dark mode salva
    const savedTheme = localStorage.getItem('theme');
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
    const shouldBeDark = savedTheme === 'dark' || (savedTheme === null && prefersDark);

    if (shouldBeDark) {
        document.documentElement.setAttribute('data-theme', 'dark');
    }

    // Adicionar classe para indicar suporte a touch
    if ('ontouchstart' in window || navigator.maxTouchPoints > 0) {
        document.documentElement.classList.add('is-touch');
    }

    // Indicar quando há scroll horizontal
    const tableWrapper = document.querySelector('.table-wrapper');
    if (tableWrapper) {
        tableWrapper.addEventListener('scroll', function() {
            if (this.scrollLeft > 0) {
                this.classList.add('scrolled-right');
            } else {
                this.classList.remove('scrolled-right');
            }

            if (this.scrollLeft + this.clientWidth < this.scrollWidth) {
                this.classList.add('can-scroll-more');
            } else {
                this.classList.remove('can-scroll-more');
            }
        }, { passive: true });

        // Check on load and resize
        setTimeout(() => tableWrapper.dispatchEvent(new Event('scroll')), 100);
        window.addEventListener('resize', () => tableWrapper.dispatchEvent(new Event('scroll')));
    }

    // Melhorias para telas pequenas: adaptar fonte base dinamicamente
    function adjustFontSize() {
        const width = window.innerWidth;
        if (width < 768) {
            document.documentElement.style.fontSize = '13px';
        } else if (width < 1024) {
            document.documentElement.style.fontSize = '14px';
        } else {
            document.documentElement.style.fontSize = '16px';
        }
    }

    adjustFontSize();
    window.addEventListener('resize', adjustFontSize);

    // Adicionar visual feedback ao clicar em linhas da tabela em telas touch
    if ('ontouchstart' in window) {
        document.addEventListener('touchstart', function(e) {
            const row = e.target.closest('tr');
            if (row && row.closest('tbody') === document.getElementById('tbody-ponto')) {
                row.style.opacity = '0.7';
            }
        }, { passive: true });

        document.addEventListener('touchend', function(e) {
            const rows = document.querySelectorAll('#tbody-ponto tr');
            rows.forEach(r => r.style.opacity = '1');
        }, { passive: true });
    }
})();
