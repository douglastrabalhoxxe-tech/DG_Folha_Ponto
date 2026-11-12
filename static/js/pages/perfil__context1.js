const __page_context_perfil__context1 = JSON.parse(document.getElementById('js-context-perfil-1').dataset.values);
const __context_value_perfil__context1 = (index) => __page_context_perfil__context1[index];

let modalValesObj = null;
let modalAddValeObj = null;
let modalEditPerfilObj = null;
/* Reavaliado aqui (nao so via set de outro block) para nunca perder editar/excluir. */
const canManageValesPerfil = __context_value_perfil__context1(0);
const PERFIL_FUNC_ID = __context_value_perfil__context1(1);
const PERFIL_BH_ATIVO = __context_value_perfil__context1(2);

function formatBrlInputPerfil(value) {
    const digits = String(value ?? '').replace(/\D/g, '');
    if (!digits) return '';
    return (Number(digits) / 100).toLocaleString('pt-BR', {
        style: 'currency',
        currency: 'BRL'
    });
}

function parseBrlInputPerfil(value) {
    const digits = String(value ?? '').replace(/\D/g, '');
    return digits ? Number(digits) / 100 : 0;
}

async function carregarBancoHorasPerfil(fid) {
    const box = document.getElementById('perfil-bh-resumo');
    if (!box) return;
    const now = new Date();
    const mesEl = document.getElementById('perfil-bh-mes');
    const anoEl = document.getElementById('perfil-bh-ano');
    if (mesEl && !mesEl.value) mesEl.value = now.getMonth() + 1;
    if (anoEl && !anoEl.value) anoEl.value = now.getFullYear();
    const mes = Number(mesEl?.value || (now.getMonth() + 1));
    const ano = Number(anoEl?.value || now.getFullYear());
    try {
        const r = await fetch(`/api/v1/funcionarios/${fid}/time-bank?mes=${mes}&ano=${ano}`);
        const envelope = await appReadJson(r);
        const bh = envelope.data?.banco_horas || {};
        if (!bh.ativo) {
            box.textContent = 'Banco de horas inativo para este funcionário.';
            return;
        }
        box.innerHTML = `<strong class="text-body">Saldo acumulado: ${bh.saldo_acumulado_fmt || '00:00'}</strong>`
            + `<div class="text-muted">Mês ${mes}/${ano}: ${bh.saldo_mes_fmt || '00:00'} · a vencer 30d: ${bh.a_vencer_30_dias_fmt || '00:00'}</div>`;
    } catch (e) {
        box.textContent = e.message || 'Erro ao carregar BH';
    }
}

async function salvarAjusteBancoHorasPerfil(fid) {
    const msg = document.getElementById('perfil-bh-msg');
    const minutos = Number(document.getElementById('perfil-bh-minutos')?.value || 0);
    const mes = Number(document.getElementById('perfil-bh-mes')?.value || 0);
    const ano = Number(document.getElementById('perfil-bh-ano')?.value || 0);
    const tipo = document.getElementById('perfil-bh-tipo')?.value || 'ajuste_rh';
    const descricao = document.getElementById('perfil-bh-desc')?.value || '';
    if (!minutos) {
        if (msg) msg.textContent = 'Informe minutos diferentes de zero.';
        return;
    }
    try {
        const r = await fetch(`/api/v1/funcionarios/${fid}/time-bank-adjustments`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken || '' },
            body: JSON.stringify({ minutos, mes, ano, tipo, descricao })
        });
        const data = await appReadJson(r);
        if (msg) {
            msg.className = 'small mt-2 text-success';
            msg.textContent = data.message || data.data?.message || 'Ajuste lançado.';
        }
        document.getElementById('perfil-bh-minutos').value = '';
        document.getElementById('perfil-bh-desc').value = '';
        carregarBancoHorasPerfil(fid);
    } catch (e) {
        if (msg) {
            msg.className = 'small mt-2 text-danger';
            msg.textContent = e.message || 'Erro';
        }
    }
}

if (PERFIL_BH_ATIVO && PERFIL_FUNC_ID) {
    document.addEventListener('DOMContentLoaded', () => carregarBancoHorasPerfil(PERFIL_FUNC_ID));
}
const timelineFuncionarioId = __context_value_perfil__context1(3);

document.addEventListener("DOMContentLoaded", () => {
    modalValesObj = new bootstrap.Modal(document.getElementById('modalValesDetalhes'));
    const modalAddValeEl = document.getElementById('modalAddValePerfil');
    if (modalAddValeEl) modalAddValeObj = new bootstrap.Modal(modalAddValeEl);
    const valorValeEl = document.getElementById('perfil-vale-valor');
    if (valorValeEl) {
        valorValeEl.addEventListener('input', () => {
            valorValeEl.value = formatBrlInputPerfil(valorValeEl.value);
        });
    }
    modalEditPerfilObj = new bootstrap.Modal(document.getElementById('modalEditPerfil'));

    // Inicializar jornada diária
    const cargaDecimal = __context_value_perfil__context1(4);
    document.getElementById('ep-carga-horaria').value = decimalToHHMM(cargaDecimal);
    toggleTipoPagamentoPerfil();
    if (document.getElementById('funcionario-timeline-card')) {
        carregarTimelineFuncionario();
    }
});

function timelineCategoriaIcone(categoria) {
    return {
        cadastro: 'bi-person-vcard',
        ponto: 'bi-clock-history',
        justificativa: 'bi-file-earmark-text',
        documento: 'bi-folder-check',
        biometria: 'bi-fingerprint',
        aprovacao: 'bi-check2-circle',
        financeiro: 'bi-cash-coin',
        auditoria: 'bi-shield-lock'
    }[categoria] || 'bi-activity';
}

function timelineCategoriaLabel(categoria) {
    return {
        cadastro: 'Cadastro',
        ponto: 'Ponto',
        justificativa: 'Justificativa',
        documento: 'Documento',
        biometria: 'Biometria',
        aprovacao: 'Aprovação',
        financeiro: 'Financeiro',
        auditoria: 'Auditoria'
    }[categoria] || 'Evento';
}

function timelineMetaEvento(item) {
    const usuario = String(item.usuario || '').trim();
    const origem = String(item.origem || '').trim();
    const partes = [];

    if (usuario) {
        partes.push(`Responsável: ${usuario}`);
    }
    if (origem && origem !== usuario) {
        partes.push(`Fonte: ${origem}`);
    }

    return partes.join(' | ');
}

function timelineSeveridadeClasse(severidade) {
    return {
        success: 'text-bg-success',
        warning: 'text-bg-warning',
        danger: 'text-bg-danger',
        info: 'text-bg-info'
    }[severidade] || 'text-bg-secondary';
}

function formatarQuandoTimeline(value) {
    const text = String(value || '');
    if (/^\d{4}-\d{2}-\d{2}$/.test(text)) {
        const [ano, mes, dia] = text.split('-');
        return `${dia}/${mes}/${ano}`;
    }
    const dt = new Date(text);
    if (Number.isNaN(dt.getTime())) return text || 'Sem data';
    return dt.toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
}

async function carregarTimelineFuncionario() {
    const card = document.getElementById('funcionario-timeline-card');
    if (!card) return;
    const resumoEl = document.getElementById('funcionario-timeline-resumo');
    const listaEl = document.getElementById('funcionario-timeline-lista');
    const mes = document.getElementById('timeline-mes').value;
    const ano = document.getElementById('timeline-ano').value;
    const params = new URLSearchParams({ limite: '120', limite_meses: '1' });
    if (mes) {
        params.set('mes', mes);
        params.set('ano', ano);
    }

    resumoEl.innerHTML = '<span class="text-muted small">Carregando...</span>';
    listaEl.innerHTML = '<div class="list-group-item text-center text-muted py-4"><span class="spinner-border spinner-border-sm me-2" role="status"></span>Carregando eventos...</div>';

    try {
        const response = await fetch(`/api/v1/funcionarios/${timelineFuncionarioId}/timeline?${params.toString()}`);
        const data = (await appReadJson(response)).data || {};

        const categorias = data.resumo?.por_categoria || {};
        const badges = Object.entries(categorias).map(([categoria, total]) => `
            <span class="badge rounded-pill text-bg-light border text-body">
                <i class="bi ${timelineCategoriaIcone(categoria)} me-1"></i>${escHtml(timelineCategoriaLabel(categoria))}: ${Number(total) || 0}
            </span>
        `).join('');
        resumoEl.innerHTML = `
            <div class="d-flex flex-wrap align-items-center gap-2">
                <span class="badge rounded-pill text-bg-primary">${Number(data.resumo?.total) || 0} registros</span>
                <span class="text-muted small">${escHtml(data.periodo?.label || '')}</span>
                ${badges}
            </div>
        `;

        const eventos = data.eventos || [];
        if (!eventos.length) {
            listaEl.innerHTML = '<div class="list-group-item text-center text-muted py-4">Nenhum registro operacional no período.</div>';
            return;
        }
        listaEl.innerHTML = eventos.map((item) => `
            <div class="list-group-item">
                <div class="d-flex justify-content-between align-items-start gap-3">
                    <div class="d-flex gap-2">
                        <div class="text-secondary pt-1"><i class="bi ${timelineCategoriaIcone(item.categoria)}"></i></div>
                        <div>
                            <div class="fw-semibold">${escHtml(item.titulo || 'Evento')}</div>
                            <div class="text-muted small">${escHtml(item.detalhe || '')}</div>
                            ${timelineMetaEvento(item) ? `<div class="text-muted small mt-1">${escHtml(timelineMetaEvento(item))}</div>` : ''}
                        </div>
                    </div>
                    <div class="text-end flex-shrink-0">
                        <div class="font-monospace small">${escHtml(formatarQuandoTimeline(item.quando))}</div>
                        <span class="badge ${timelineSeveridadeClasse(item.severidade)}">${escHtml(timelineCategoriaLabel(item.categoria))}</span>
                    </div>
                </div>
            </div>
        `).join('');
    } catch (error) {
        resumoEl.innerHTML = '<span class="text-danger small">Falha ao carregar linha do tempo.</span>';
        listaEl.innerHTML = `<div class="list-group-item text-center text-danger py-4">${escHtml(error.message || 'Erro ao carregar dados.')}</div>`;
    }
}

async function verDetalhesVales(fid, mes, ano, mesNome) {
    document.getElementById('modalValesMesAno').textContent = `${mesNome}/${ano}`;
    document.getElementById('tbody-vales-detalhes').innerHTML = `<tr><td colspan="4" class="text-center text-muted py-4"><div class="spinner-border spinner-border-sm me-2" role="status"></div> Buscando vales...</td></tr>`;
    document.getElementById('modalValesTotal').textContent = 'Calculando...';

    modalValesObj.show();

    try {
        const r = await fetch(`/api/v1/vales?funcionario_id=${fid}&mes=${mes}&ano=${ano}`);
        if (!r || !r.ok) throw new Error('Erro ao buscar vales');
        const payload = await appReadJson(r);
        const vales = payload.data || [];

        const tbody = document.getElementById('tbody-vales-detalhes');
        if (vales.length === 0) {
            tbody.innerHTML = `<tr><td colspan="4" class="text-center text-muted py-4">Nenhum vale encontrado para este mês.</td></tr>`;
            document.getElementById('modalValesTotal').textContent = 'R$ 0,00';
            return;
        }

        let total = 0;
        tbody.innerHTML = vales.map(v => {
            total += parseFloat(v.valor);
            const dataFmt = v.data ? v.data.split('-').reverse().join('/') : '—';
            const valeId = Number(v.id) || 0;
            let actionBtns = `
                <button type="button" class="btn btn-sm btn-outline-primary py-0 px-2 vale-action-btn"
                        data-app-event="click" data-app-action="imprimirReciboPerfil" data-app-args="[${valeId}]" title="Imprimir recibo" aria-label="Imprimir">
                    <i class="bi bi-printer-fill"></i><span class="vale-action-label">Imprimir</span>
                </button>`;
            if (canManageValesPerfil) {
                actionBtns += `
                <button type="button" class="btn btn-sm btn-outline-warning py-0 px-2 vale-action-btn"
                        data-app-event="click" data-app-action="editarValePerfil" data-app-args="[${valeId},${Number(fid)},${Number(mes)},${Number(ano)}]" title="Editar vale" aria-label="Editar">
                    <i class="bi bi-pencil-fill"></i><span class="vale-action-label">Editar</span>
                </button>
                <button type="button" class="btn btn-sm btn-outline-danger py-0 px-2 vale-action-btn"
                        data-app-event="click" data-app-action="excluirValePerfil" data-app-args="[${valeId}]" title="Excluir vale" aria-label="Excluir">
                    <i class="bi bi-trash"></i><span class="vale-action-label">Excluir</span>
                </button>`;
            }
            return `<tr>
                <td>${escHtml(dataFmt)}</td>
                <td class="text-muted small">${escHtml(v.descricao || 'Adiantamento')}</td>
                <td class="text-end fw-semibold text-danger">R$ ${parseFloat(v.valor).toLocaleString('pt-BR', {minimumFractionDigits:2, maximumFractionDigits:2})}</td>
                <td class="text-end vale-actions-cell">
                    <div class="vale-actions-group justify-content-end">
                        ${actionBtns}
                    </div>
                </td>
            </tr>`;
        }).join('');

        document.getElementById('modalValesTotal').textContent = `R$ ${total.toLocaleString('pt-BR', {minimumFractionDigits:2, maximumFractionDigits:2})}`;
    } catch (e) {
        document.getElementById('tbody-vales-detalhes').innerHTML = `<tr><td colspan="4" class="text-center text-danger py-4"><i class="bi bi-exclamation-triangle-fill me-2"></i>Erro ao carregar dados.</td></tr>`;
    }
}

function imprimirReciboPerfil(id) {
    if (!id) return;
    window.open(`/recibo/vale/${id}`, '_blank', 'noopener,width=700,height=500');
}

function editarValePerfil(valeId, fid, mes, ano) {
    if (!canManageValesPerfil || !valeId) return;
    // Abre a tela de vales ja filtrada para editar o lancamento
    window.location.href = `/vales?funcionario_id=${encodeURIComponent(fid)}&mes=${encodeURIComponent(mes)}&ano=${encodeURIComponent(ano)}&edit=${encodeURIComponent(valeId)}`;
}

async function excluirValePerfil(vid) {
    if (!canManageValesPerfil) return;
    { const _ok = await showConfirm('Deseja realmente excluir este vale? Essa ação não pode ser desfeita.'); if (!_ok) return; }

    try {
        const r = await fetch(`/api/v1/vales/${vid}`, {
            method: 'DELETE',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken
            }
        });
        if (r.ok) {
            window.location.reload(); // Recarrega a página para atualizar todos os totais do histórico
        } else {
            showToast('Erro ao excluir vale. Verifique suas permissões.', 'error');
        }
    } catch (e) {
        showToast('Erro de conexão ao tentar excluir.', 'error');
    }
}

function abrirModalAddVale() {
    if (!canManageValesPerfil || !modalAddValeObj) return;
    const t = new Date();
    document.getElementById('perfil-vale-data').value = t.toISOString().slice(0,10);
    document.getElementById('perfil-vale-mes').value = t.getMonth() + 1;
    document.getElementById('perfil-vale-ano').value = t.getFullYear();
    document.getElementById('perfil-vale-valor').value = '';
    document.getElementById('perfil-vale-desc').value = '';
    modalAddValeObj.show();
}

async function salvarNovoValePerfil(fid) {
    if (!canManageValesPerfil) return;
    const data = document.getElementById('perfil-vale-data').value;
    const valor = parseBrlInputPerfil(document.getElementById('perfil-vale-valor').value);
    const desc = document.getElementById('perfil-vale-desc').value.trim();
    const mes_desc = document.getElementById('perfil-vale-mes').value;
    const ano_desc = document.getElementById('perfil-vale-ano').value;

    if (!data) { showToast('Informe a data do vale.', 'warning'); return; }
    if (!valor || valor <= 0) {
        showToast('Informe um valor maior que zero.', 'warning');
        document.getElementById('perfil-vale-valor').focus();
        return;
    }
    if (!mes_desc || !ano_desc) { showToast('Informe o mês e ano de desconto.', 'warning'); return; }

    // UX: Estado de carregamento no botão
    const btn = document.getElementById('btn-salvar-novo-vale');
    const originalHtml = btn.innerHTML;
    btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>Salvando...';
    btn.disabled = true;

    try {
        const r = await fetch('/api/v1/vales', {
            method: 'POST',
            headers: {
                'Content-Type':'application/json',
                'X-CSRFToken': window.csrfToken
            },
            body: JSON.stringify({
                funcionario_id: fid, data, valor,
                descricao: desc, mes_desconto: parseInt(mes_desc), ano_desconto: parseInt(ano_desc)
            })
        });

        if (r.ok) {
            window.location.reload();
        } else {
            const err = await r.json().catch(() => ({}));
            showToast(err.error?.message || err.error || 'Erro ao lançar vale. Verifique suas permissões.', 'error');
            btn.innerHTML = originalHtml;
            btn.disabled = false;
        }
    } catch (e) {
        showToast('Erro de conexão ao tentar lançar o vale.', 'error');
        btn.innerHTML = originalHtml;
        btn.disabled = false;
    }
}

async function toggleStatusPerfil(id, nome, currentStatus) {
    const novoStatus = currentStatus === 'Ativo' ? 'Inativo' : 'Ativo';
    const acao = currentStatus === 'Ativo' ? 'inativar' : 'reativar';

    { const _ok = await showConfirm(`Deseja ${acao} o funcionário "${nome}"?`); if (!_ok) return; }

    try {
        // Puxa os dados completos do funcionário para enviar na atualização
        const rFunc = await fetch('/api/v1/funcionarios?todos=1');
        const funcs = (await appReadJson(rFunc)).data || [];
        const f = funcs.find(x => x.id === id);

        if (!f) throw new Error('Dados não encontrados');
        const r = await fetch(`/api/v1/funcionarios/${id}`, {
            method: 'PATCH',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken
            },
            body: JSON.stringify({status: novoStatus})
        });

        if (r.ok) window.location.reload();
        else showToast(`Erro ao ${acao} funcionário. Verifique suas permissões.`, 'error');
    } catch (e) { showToast('Erro de conexão ao tentar alterar o status.', 'error'); }
}

function abrirModalEditPerfil() {
    modalEditPerfilObj.show();
}

function toggleTipoPagamentoPerfil() {
    const tipo = document.getElementById('ep-tipo-pagamento').value;
    document.getElementById('ep-campo-valor-hora').hidden = tipo !== 'hora';
    document.getElementById('ep-campo-salario-mensal').hidden = tipo !== 'mensal';
    document.getElementById('ep-campo-carga-mensal').hidden = tipo !== 'mensal';
    document.getElementById('ep-campo-carga-diaria').hidden = tipo !== 'mensal';
}

function decimalToHHMM(decimal) {
    const h = Math.floor(decimal);
    const m = Math.round((decimal - h) * 60);
    return String(h).padStart(2, '0') + ':' + String(m).padStart(2, '0');
}

function hhmmToDecimal(hhmm) {
    if (!hhmm) return 8.75;
    const parts = hhmm.split(':');
    const h = parseInt(parts[0]) || 0;
    const m = parseInt(parts[1]) || 0;
    return h + m / 60;
}

function formatarCPF_EP(campo) {
    let v = campo.value.replace(/\D/g, '').substring(0, 11);
    v = v.replace(/(\d{3})(\d)/, '$1.$2');
    v = v.replace(/(\d{3})(\d)/, '$1.$2');
    v = v.replace(/(\d{3})(\d{1,2})$/, '$1-$2');
    campo.value = v;
}

function formatarCNPJ_EP(campo) {
    let v = campo.value.replace(/\D/g, '').substring(0, 14);
    v = v.replace(/(\d{2})(\d)/, '$1.$2');
    v = v.replace(/(\d{3})(\d)/, '$1.$2');
    v = v.replace(/(\d{3})(\d)/, '$1/$2');
    v = v.replace(/(\d{4})(\d{1,2})$/, '$1-$2');
    campo.value = v;
}

async function salvarEdicaoPerfil(fid) {
    const body = {
        id: fid,
        nome: document.getElementById('ep-nome').value.trim(),
        cargo: document.getElementById('ep-cargo').value.trim(),
        cpf: document.getElementById('ep-cpf').value.trim(),
        cnpj_terceirizado: document.getElementById('ep-cnpj').value.trim(),
        pix: document.getElementById('ep-pix').value.trim(),
        tipo_pagamento: document.getElementById('ep-tipo-pagamento').value,
        valor_hora: parseFloat(document.getElementById('ep-valor-hora').value) || 0,
        salario_mensal: parseFloat(document.getElementById('ep-salario-mensal').value) || 0,
        carga_horaria_mensal: parseFloat(document.getElementById('ep-carga-horaria-mensal').value) || 220,
        carga_horaria: hhmmToDecimal(document.getElementById('ep-carga-horaria').value),
        data_admissao: document.getElementById('ep-admissao').value,
        status: __context_value_perfil__context1(5)
    };

    if (!body.nome || !body.cargo) { showToast('Nome e Cargo são obrigats.', 'warning'); return; }

    try {
        const r = await fetch(`/api/v1/funcionarios/${fid}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken },
            body: JSON.stringify(Object.fromEntries(Object.entries(body).filter(([key]) => key !== 'id')))
        });
        if (r.ok) window.location.reload();
        else showToast('Erro ao salvar alterações.', 'error');
    } catch (e) { showToast('Erro de conexão ao tentar salvar.', 'error'); }
}
