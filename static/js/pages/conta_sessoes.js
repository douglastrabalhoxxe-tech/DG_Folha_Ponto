function escUa(ua) {
    const s = String(ua || '').trim();
    if (!s) return 'Dispositivo desconhecido';
    return s.length > 90 ? s.slice(0, 87) + '...' : s;
}

function badgeCanal(s) {
    const ch = String(s.channel || 'web').toLowerCase();
    const name = (s.client_name || '').trim();
    if (ch === 'api') {
        const label = name ? `API · ${name}` : 'API';
        return `<span class="badge text-bg-primary" title="Sessão via token (app/API)">${escHtml(label)}</span>`;
    }
    return '<span class="badge text-bg-secondary" title="Navegador / TWA">Web</span>';
}

async function carregarSessoes() {
    const tbody = document.getElementById('tbody-sessoes');
    try {
        const r = await fetch('/api/v1/sessoes');
        const data = await appReadJson(r);
        const items = data.data || [];
        if (!items.length) {
            tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">Nenhuma sessão ativa registrada. Faça logout e login novamente.</td></tr>';
            return;
        }
        tbody.innerHTML = items.map(s => `
            <tr class="${s.atual ? 'table-success' : ''}">
                <td class="app-card-title app-card-detail" data-label="Aparelho / navegador">
                    ${escHtml(escUa(s.user_agent || s.client_name))}
                    ${s.atual ? '<span class="badge text-bg-success ms-1">Este aparelho</span>' : ''}
                </td>
                <td data-label="Canal">${badgeCanal(s)}</td>
                <td data-label="IP">${escHtml(s.ip || '—')}</td>
                <td class="small" data-label="Criada">${escHtml(s.created_at || '')}</td>
                <td class="small" data-label="Ultima atividade">${escHtml(s.last_seen_at || '')}</td>
                <td class="text-end app-card-actions" data-label="Acao">
                    ${s.atual
                        ? '<span class="text-muted small">atual</span>'
                        : `<button type="button" class="btn btn-sm btn-outline-danger" data-app-event="click" data-app-action="revogarSessao" data-app-args="[${Number(s.id)}]"><i class="bi bi-x-lg"></i></button>`}
                </td>
            </tr>
        `).join('');
    } catch (err) {
        tbody.innerHTML = `<tr><td colspan="6" class="text-center text-danger">${escHtml(err.message || 'Erro')}</td></tr>`;
    }
}

async function revogarSessao(id) {
    if (!(await showConfirm('Encerrar esta sessão no outro aparelho?'))) return;
    const r = await fetch(`/api/v1/sessoes/${id}`, {
        method: 'DELETE',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: '{}'
    });
    if (!r.ok) {
        const data = await r.json().catch(() => ({}));
        showToast(data.error?.message || data.error || 'Falha ao revogar sessão', 'error');
        return;
    }
    showToast('Sessão encerrada.', 'success');
    carregarSessoes();
}

async function revogarOutrasSessoes() {
    if (!(await showConfirm('Encerrar o acesso em todos os outros aparelhos?'))) return;
    const r = await fetch('/api/v1/sessoes?escopo=outras', {
        method: 'DELETE',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: '{}'
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
        showToast(data.error?.message || data.error || 'Falha ao encerrar sessões', 'error');
        return;
    }
    showToast(`${data.data?.revogadas || 0} sessão(ões) encerrada(s).`, 'success');
    carregarSessoes();
}

async function revogarTodasSessoes() {
    if (!(await showConfirm('Sair de TODOS os aparelhos, incluindo este?'))) return;
    const r = await fetch('/api/v1/sessoes?escopo=todas', {
        method: 'DELETE',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: '{}'
    });
    if (r.ok) {
        window.location.href = '/login';
        return;
    }
    const data = await r.json().catch(() => ({}));
    showToast(data.error?.message || data.error || 'Falha ao encerrar sessões', 'error');
}

document.addEventListener('DOMContentLoaded', carregarSessoes);
