function toggleDestinoAviso() {
    const dest = document.getElementById('aviso-destinatario').value;
    document.getElementById('aviso-func-wrap').hidden = dest !== 'funcionario';
}

async function carregarFuncionariosAviso() {
    const sel = document.getElementById('aviso-funcionario');
    try {
        const r = await fetch('/api/v1/funcionarios');
        const list = r.ok ? await appReadJson(r) : {};
        const items = list.data || [];
        sel.innerHTML = '<option value="">-- Selecione --</option>' + items.map(f =>
            `<option value="${Number(f.id) || 0}">${escHtml(f.nome || ('#' + f.id))}</option>`
        ).join('');
    } catch (_e) {
        sel.innerHTML = '<option value="">Falha ao carregar</option>';
    }
}

async function carregarAvisos() {
    const tbody = document.getElementById('tbody-avisos');
    try {
        const r = await fetch('/api/v1/portal/admin/notices');
        const envelope = await appReadJson(r);
        const items = envelope.data?.avisos || [];
        if (!items.length) {
            tbody.innerHTML = '<tr><td colspan="5" class="text-center text-muted">Nenhum aviso publicado.</td></tr>';
            return;
        }
        tbody.innerHTML = items.map(a => {
            const ativo = Number(a.ativo) === 1;
            const dest = (a.destinatario === 'funcionario' && a.funcionario_id)
                ? escHtml(a.funcionario_nome || ('Funcionário #' + a.funcionario_id))
                : 'Todos';
            const periodo = `${escHtml(a.data_inicio || '—')} → ${escHtml(a.data_fim || '—')}`;
            return `<tr>
                <td>
                    <div class="fw-semibold">${escHtml(a.titulo || '')}</div>
                    <div class="small text-muted">${escHtml(a.corpo || '')}</div>
                    <div class="small text-muted">${escHtml((a.criado_em || '').slice(0,16).replace('T',' '))} · ${escHtml(a.criado_por || '')}</div>
                </td>
                <td>${dest}</td>
                <td class="small">${periodo}</td>
                <td><span class="badge text-bg-${ativo ? 'success' : 'secondary'}">${ativo ? 'Ativo' : 'Inativo'}</span></td>
                <td class="text-end text-nowrap">
                    <button type="button" class="btn btn-sm btn-outline-${ativo ? 'warning' : 'success'}" data-app-event="click" data-app-action="toggleAviso" data-app-args="[${Number(a.id)},${ativo ? 'false' : 'true'}]">${ativo ? 'Desativar' : 'Ativar'}</button>
                    <button type="button" class="btn btn-sm btn-outline-danger" data-app-event="click" data-app-action="excluirAviso" data-app-args="[${Number(a.id)}]"><i class="bi bi-trash"></i></button>
                </td>
            </tr>`;
        }).join('');
    } catch (err) {
        tbody.innerHTML = `<tr><td colspan="5" class="text-center text-danger">${escHtml(err.message || 'Erro')}</td></tr>`;
    }
}

async function publicarAviso() {
    const titulo = (document.getElementById('aviso-titulo').value || '').trim();
    const corpo = (document.getElementById('aviso-corpo').value || '').trim();
    const destinatario = document.getElementById('aviso-destinatario').value;
    const funcionario_id = document.getElementById('aviso-funcionario').value;
    const data_inicio = document.getElementById('aviso-inicio').value || '';
    const data_fim = document.getElementById('aviso-fim').value || '';
    if (titulo.length < 3 || corpo.length < 3) {
        showToast('Informe título e mensagem.', 'warning');
        return;
    }
    if (destinatario === 'funcionario' && !funcionario_id) {
        showToast('Selecione o funcionário.', 'warning');
        return;
    }
    const r = await fetch('/api/v1/portal/admin/notices', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: JSON.stringify({
            titulo, corpo, destinatario,
            funcionario_id: destinatario === 'funcionario' ? Number(funcionario_id) : null,
            data_inicio, data_fim, ativo: true
        })
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
        showToast(data.error?.message || 'Falha ao publicar', 'error');
        return;
    }
    document.getElementById('aviso-titulo').value = '';
    document.getElementById('aviso-corpo').value = '';
    showToast('Aviso publicado.', 'success');
    carregarAvisos();
}

async function toggleAviso(id, ativo) {
    const r = await fetch(`/api/v1/portal/admin/notices/${id}`, {
        method: 'PATCH',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: JSON.stringify({ ativo })
    });
    if (!r.ok) {
        const data = await r.json().catch(() => ({}));
        showToast(data.error?.message || 'Falha ao atualizar', 'error');
        return;
    }
    carregarAvisos();
}

async function excluirAviso(id) {
    if (!(await showConfirm('Excluir este aviso?'))) return;
    const r = await fetch(`/api/v1/portal/admin/notices/${id}`, {
        method: 'DELETE',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: '{}'
    });
    if (!r.ok) {
        const data = await r.json().catch(() => ({}));
        showToast(data.error?.message || 'Falha ao excluir', 'error');
        return;
    }
    carregarAvisos();
}

document.addEventListener('DOMContentLoaded', () => {
    carregarFuncionariosAviso();
    carregarAvisos();
});
