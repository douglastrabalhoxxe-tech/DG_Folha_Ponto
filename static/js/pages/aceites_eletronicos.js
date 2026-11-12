function esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));
}

function badgeStatus(status, label) {
    const map = {
        bloqueado: 'text-bg-secondary',
        pendente: 'text-bg-warning',
        assinado: 'text-bg-success',
        desatualizado: 'text-bg-danger',
        registrado: 'text-bg-secondary'
    };
    const cls = map[status] || 'text-bg-secondary';
    return `<span class="badge ${cls}">${esc(label || status)}</span>`;
}

function abrirFotoAceite(url, nome) {
    const img = document.getElementById('modalFotoAceiteImg');
    const tit = document.getElementById('modalFotoAceiteTitulo');
    img.src = url;
    tit.textContent = `Foto do aceite — ${nome || ''}`;
    const el = document.getElementById('modalFotoAceite');
    if (window.bootstrap && bootstrap.Modal) {
        bootstrap.Modal.getOrCreateInstance(el).show();
    } else {
        window.open(url, '_blank');
    }
}

function atualizarEstadoCardsAceite() {
    const status = document.getElementById('filtro-status')?.value || '';
    const obrigatorios = Boolean(document.getElementById('filtro-obrigatorios')?.checked);
    document.querySelectorAll('[data-kpi-filter]').forEach(card => {
        const filtro = card.dataset.kpiFilter || '';
        const ativo = filtro === 'obrigatorios' ? obrigatorios : status === filtro;
        card.classList.toggle('is-active', ativo);
        card.setAttribute('aria-pressed', ativo ? 'true' : 'false');
    });
}

async function aplicarFiltroCardAceite(filtro) {
    const status = document.getElementById('filtro-status');
    const obrigatorios = document.getElementById('filtro-obrigatorios');
    if (!status || !obrigatorios) return;

    if (filtro === 'obrigatorios') {
        obrigatorios.checked = !obrigatorios.checked;
    } else {
        status.value = status.value === filtro ? '' : filtro;
    }
    atualizarEstadoCardsAceite();
    await carregarAceites();

    document.querySelector('[data-section-target="status"]')?.click();
    document.querySelector('[data-section-panel="status"]')?.scrollIntoView({
        behavior: 'smooth',
        block: 'start'
    });
}

async function carregarAceites() {
    const mes = Number(document.getElementById('filtro-mes').value) || 1;
    const ano = Number(document.getElementById('filtro-ano').value) || new Date().getFullYear();
    const apenas = document.getElementById('filtro-obrigatorios').checked ? '1' : '0';
    const tbody = document.getElementById('tbody-aceites');
    const tlogs = document.getElementById('tbody-logs-aceite');
    tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted py-4">Carregando...</td></tr>';

    try {
        const r = await fetch(`/api/v1/relatorios/aceites-eletronicos?mes=${mes}&ano=${ano}&apenas_obrigatorios=${apenas}`);
        const envelope = await appReadJson(r);
        const data = envelope.data || {};

        const res = data.resumo || {};
        document.getElementById('kpi-pendentes').textContent = res.pendentes ?? 0;
        document.getElementById('kpi-assinados').textContent = res.assinados ?? 0;
        document.getElementById('kpi-desatualizados').textContent = res.desatualizados ?? 0;
        document.getElementById('kpi-obrigatorios').textContent = res.obrigatorios ?? 0;
        document.getElementById('label-periodo').textContent = `${String(mes).padStart(2, '0')}/${ano}`;

        let itens = data.itens || [];
        const st = (document.getElementById('filtro-status')?.value || '').trim();
        const bio = (document.getElementById('filtro-biometria')?.value || '').trim();
        const funcionarioId = Number(new URLSearchParams(window.location.search).get('funcionario_id') || 0);
        if (funcionarioId > 0) {
            itens = itens.filter(it => Number(it.funcionario_id) === funcionarioId);
        }
        if (st) {
            itens = itens.filter(it => it.status === st);
        }
        if (bio === 'ok') itens = itens.filter(it => it.tem_biometria);
        if (bio === 'faltando') itens = itens.filter(it => !it.tem_biometria);
        if (bio === 'pendente_sem_bio') {
            itens = itens.filter(it => ['bloqueado', 'pendente'].includes(it.status) && !it.tem_biometria);
        }

        const pacote = document.getElementById('btn-pacote-rh');
        if (pacote) pacote.href = `/api/v1/relatorios/fechamentos/pacote-rh?mes=${mes}&ano=${ano}`;

        if (!itens.length) {
            tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted py-4">Nenhum funcionário neste filtro.</td></tr>';
        } else {
            tbody.innerHTML = itens.map(it => {
                const fotoBtn = it.url_foto
                    ? `<button type="button" class="btn btn-sm btn-outline-secondary js-abrir-foto-aceite" data-foto-url="${esc(it.url_foto)}" data-foto-nome="${esc(it.nome)}"><i class="bi bi-camera"></i></button>`
                    : '';
                const perfilBtn = `<a class="btn btn-sm btn-outline-secondary" href="/perfil/${Number(it.funcionario_id)}" target="_blank" rel="noopener" title="Ver perfil de ${esc(it.nome)}" aria-label="Ver perfil de ${esc(it.nome)}"><i class="bi bi-person"></i></a>`;
                const espelhoBtn = `<a class="btn btn-sm btn-outline-primary" href="${esc(it.url_espelho)}" target="_blank" rel="noopener" title="Abrir espelho de ${esc(it.nome)}" aria-label="Abrir espelho de ${esc(it.nome)}"><i class="bi bi-file-earmark-text"></i></a>`;
                const bioBadge = it.tem_biometria
                    ? '<span class="badge text-bg-success">Bio OK</span>'
                    : '<span class="badge text-bg-danger">Sem bio</span>';
                return `<tr>
                    <td class="app-card-title" data-label="Funcionario">
                        <div class="fw-semibold">${esc(it.nome)}</div>
                        <div class="small text-muted">${esc(it.cargo || '')}${it.departamento ? ' · ' + esc(it.departamento) : ''}</div>
                    </td>
                    <td class="small fw-semibold text-nowrap" data-label="Período">${String(mes).padStart(2, '0')}/${ano}</td>
                    <td data-label="Status">${badgeStatus(it.status, it.status_label)}</td>
                    <td data-label="Biometria">${bioBadge}</td>
                    <td class="small" data-label="Aceito em">${esc((it.assinado_em || '').replace('T', ' ')) || '—'}</td>
                    <td class="small" data-label="Por">${esc(it.assinado_por) || '—'}</td>
                    <td class="small" data-label="Metodo">${esc(it.autenticacao_metodo) || '—'}</td>
                    <td class="text-end text-nowrap app-card-actions" data-label="Acoes">${fotoBtn} ${perfilBtn} ${espelhoBtn}</td>
                </tr>`;
            }).join('');
        }

        let logs = data.logs || [];
        if (funcionarioId > 0) {
            logs = logs.filter(l => Number(l.funcionario_id) === funcionarioId);
        }
        if (!logs.length) {
            tlogs.innerHTML = '<tr><td colspan="7" class="text-center text-muted py-3">Nenhum evento neste período.</td></tr>';
        } else {
            tlogs.innerHTML = logs.map(l => `<tr>
                <td class="small" data-label="Quando">${esc((l.assinado_em || l.criado_em || '').replace('T', ' '))}</td>
                <td class="app-card-title" data-label="Funcionario">${esc(l.nome || ('#' + l.funcionario_id))}</td>
                <td class="small" data-label="Evento">${esc(l.evento || '')}</td>
                <td class="small" data-label="Status">${esc(l.status || '')}</td>
                <td class="small app-card-detail" data-label="Motivo">${esc(l.motivo || '') || '—'}</td>
                <td class="small" data-label="Usuario">${esc(l.assinado_por || '')}</td>
                <td class="small" data-label="IP">${esc(l.ip_address || '')}</td>
            </tr>`).join('');
        }

        // Atualiza URL sem recarregar
        const u = new URL(window.location.href);
        u.searchParams.set('mes', String(mes));
        u.searchParams.set('ano', String(ano));
        if (st) u.searchParams.set('status', st);
        else u.searchParams.delete('status');
        history.replaceState({}, '', u.pathname + u.search);
        atualizarEstadoCardsAceite();
    } catch (err) {
        tbody.innerHTML = `<tr><td colspan="7" class="text-center text-danger py-4">${esc(err.message || err)}</td></tr>`;
    }
}

const aceiteParams = new URLSearchParams(window.location.search);
const aceiteStatusInicial = aceiteParams.get('status') || '';
if (['bloqueado', 'pendente', 'assinado', 'desatualizado'].includes(aceiteStatusInicial)) {
    document.getElementById('filtro-status').value = aceiteStatusInicial;
}

document.getElementById('kpis-aceites').addEventListener('click', event => {
    const card = event.target.closest('[data-kpi-filter]');
    if (!card || !event.currentTarget.contains(card)) return;
    aplicarFiltroCardAceite(card.dataset.kpiFilter || '');
});

document.getElementById('tbody-aceites').addEventListener('click', event => {
    const button = event.target.closest('.js-abrir-foto-aceite');
    if (!button || !event.currentTarget.contains(button)) return;
    abrirFotoAceite(button.dataset.fotoUrl || '', button.dataset.fotoNome || '');
});
document.getElementById('filtro-mes').addEventListener('change', carregarAceites);
document.getElementById('filtro-ano').addEventListener('change', carregarAceites);
document.getElementById('filtro-obrigatorios').addEventListener('change', carregarAceites);
document.getElementById('filtro-status').addEventListener('change', carregarAceites);
document.getElementById('filtro-biometria').addEventListener('change', carregarAceites);
window.addEventListener('load', carregarAceites);
