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

async function carregarJustificativasPortal() {
    const box = document.getElementById('just-lista');
    if (!box) return;
    const mes = __context_value_funcionario_app_mes__context1(0);
    const ano = __context_value_funcionario_app_mes__context1(1);
    try {
        const r = await fetch(`/api/v1/portal/justificativas?mes=${mes}&ano=${ano}`);
        const envelope = await appReadJson(r);
        const data = envelope.data || {};
        const items = data.justificativas || [];
        document.querySelectorAll('[data-day-date]').forEach(day => {
            const item = items.find(candidate => String(candidate.data || '') === day.dataset.dayDate);
            const state = day.querySelector('.fa-day-request-state');
            if (!state) return;
            state.hidden = !item;
            state.textContent = item ? String(item.status || 'pendente') : '';
            if (item) day.title = `${day.title} · Solicitação ${item.status || 'pendente'}`;
        });
        if (!items.length) {
            box.innerHTML = '<p class="fa-mes-muted mb-0">Nenhuma justificativa neste mês.</p>';
            return;
        }
        box.innerHTML = items.slice(0, 8).map(j => {
            const st = j.status || 'pendente';
            const badge = st === 'aprovado' ? 'success' : (st === 'recusado' ? 'danger' : 'warning');
            return `<div class="fa-mes-list-item">
                <div class="d-flex justify-content-between gap-2">
                    <span class="title">${escJust(j.data || '')} · ${escJust(j.tipo || '')}</span>
                    <span class="badge text-bg-${badge}">${escJust(st)}</span>
                </div>
                <div class="sub">${escJust(j.descricao || '')}</div>
            </div>`;
        }).join('');
    } catch (_) {
        box.innerHTML = '';
    }
}

function escJust(s) {
    return String(s || '')
        .replace(/&/g, '&amp;').replace(/</g, '&lt;')
        .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

async function enviarJustificativaPortal() {
    const msg = document.getElementById('just-msg');
    const btn = document.getElementById('btn-just-enviar');
    const data = document.getElementById('just-data')?.value || '';
    const tipo = document.getElementById('just-tipo')?.value || 'atestado';
    const desc = document.getElementById('just-desc')?.value || '';
    const file = document.getElementById('just-anexo')?.files?.[0];
    if (!data || desc.trim().length < 5) {
        if (msg) {
            msg.style.color = 'var(--danger)';
            msg.textContent = 'Informe data e descrição (mín. 5 caracteres).';
        }
        return;
    }
    if (btn) btn.disabled = true;
    try {
        const fd = new FormData();
        fd.append('data', data);
        fd.append('tipo', tipo);
        fd.append('descricao', desc);
        if (file) fd.append('anexo', file);
        const r = await fetch('/api/v1/portal/justificativas', {
            method: 'POST',
            headers: { 'X-CSRFToken': window.csrfToken || '' },
            body: fd
        });
        const envelope = await appReadJson(r);
        const body = envelope.data || {};
        if (msg) {
            msg.style.color = 'var(--success)';
            const protocol = body.protocolo ? ` Protocolo ${body.protocolo}.` : '';
            msg.textContent = `${body.message || 'Enviado ao RH.'}${protocol}`;
        }
        document.getElementById('just-desc').value = '';
        const inp = document.getElementById('just-anexo');
        if (inp) inp.value = '';
        carregarJustificativasPortal();
    } catch (e) {
        if (msg) {
            msg.style.color = 'var(--danger)';
            msg.textContent = e.message || 'Erro';
        }
    } finally {
        if (btn) btn.disabled = false;
    }
}

document.addEventListener('DOMContentLoaded', () => {
    if (document.getElementById('just-lista')) carregarJustificativasPortal();
    document.querySelectorAll('[data-justify-date]').forEach(day => {
        day.addEventListener('click', () => {
            const dateInput = document.getElementById('just-data');
            const description = document.getElementById('just-desc');
            if (dateInput) dateInput.value = day.dataset.justifyDate || '';
            if (description && !description.value.trim()) {
                description.value = `Solicito correção do registro: ${day.dataset.justifyDetail || 'marcação incompleta'}.`;
            }
            window.setTimeout(() => description?.focus(), 0);
        });
    });
});
