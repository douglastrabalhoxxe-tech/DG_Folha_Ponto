const __page_context_vales__context1 = JSON.parse(document.getElementById('js-context-vales-1').dataset.values);
const __context_value_vales__context1 = (index) => __page_context_vales__context1[index];

/* Reavaliado aqui (nao so via set de outro block) para nunca perder editar/excluir. */
const canManageVales = __context_value_vales__context1(0);
const valesById = new Map();
let pendingEditValeId = null;

function fmtBrl(v) {
    return 'R$ ' + parseFloat(v).toLocaleString('pt-BR', {minimumFractionDigits:2, maximumFractionDigits:2});
}
function formatBrlInput(value) {
    const digits = String(value ?? '').replace(/\D/g, '');
    if (!digits) return '';
    return (Number(digits) / 100).toLocaleString('pt-BR', {
        style: 'currency',
        currency: 'BRL'
    });
}
function parseBrlInput(value) {
    const digits = String(value ?? '').replace(/\D/g, '');
    return digits ? Number(digits) / 100 : 0;
}
function bindBrlInput(input) {
    if (!input) return;
    input.addEventListener('input', () => {
        input.value = formatBrlInput(input.value);
    });
}
function fmtDate(s) {
    if (!s) return '—';
    const p = s.split('-');
    return p.length === 3 ? `${p[2]}/${p[1]}/${p[0]}` : s;
}

function fmtDateTime(s) {
    if (!s) return '';
    const match = String(s).match(/^(\d{4})-(\d{2})-(\d{2})[T\s](\d{2}):(\d{2})/);
    if (!match) return String(s);
    return `${match[3]}/${match[2]}/${match[1]} às ${match[4]}:${match[5]}`;
}

function renderCienciaVale(vale) {
    if (vale.assinado) {
        const quando = vale.assinado_em
            ? `<small class="vale-acceptance-date">${escHtml(fmtDateTime(vale.assinado_em))}</small>`
            : '';
        return `<span class="badge text-bg-success">Aceito</span>${quando}`;
    }
    if (vale.desatualizado) {
        return '<span class="badge text-bg-warning">Alterado após aceite</span>';
    }
    return '<span class="badge text-bg-secondary">Pendente</span>';
}

function renderValeActionButtons(valeId) {
    const id = Number(valeId) || 0;
    let html = `
        <button type="button" class="btn btn-outline-primary btn-xs vale-action-btn"
                data-app-event="click" data-app-action="imprimirRecibo" data-app-args="[${id}]" title="Imprimir recibo" aria-label="Imprimir">
            <i class="bi bi-printer-fill"></i><span class="vale-action-label">Imprimir</span>
        </button>`;
    if (canManageVales) {
        html += `
        <button type="button" class="btn btn-outline-warning btn-xs vale-action-btn"
                data-app-event="click" data-app-action="editVale" data-app-args="[${id}]" title="Editar vale" aria-label="Editar">
            <i class="bi bi-pencil-fill"></i><span class="vale-action-label">Editar</span>
        </button>
        <button type="button" class="btn btn-outline-danger btn-xs vale-action-btn"
                data-app-event="click" data-app-action="delVale" data-app-args="[${id}]" title="Excluir vale" aria-label="Excluir">
            <i class="bi bi-trash3-fill"></i><span class="vale-action-label">Excluir</span>
        </button>`;
    }
    return html;
}

(function init() {
    const t = new Date();
    const params = new URLSearchParams(window.location.search);
    document.getElementById('flt-mes').value = params.get('mes') || (t.getMonth() + 1);
    document.getElementById('flt-ano').value = params.get('ano') || t.getFullYear();
    if (params.get('funcionario_id')) {
        document.getElementById('flt-func').value = params.get('funcionario_id');
    }
    const editParam = params.get('edit');
    if (editParam && canManageVales) {
        pendingEditValeId = Number(editParam) || null;
    }
    if (canManageVales) {
        const addMes = document.getElementById('add-mes-desc');
        const addAno = document.getElementById('add-ano-desc');
        const addData = document.getElementById('add-data');
        if (addMes) addMes.value = t.getMonth() + 1;
        if (addAno) addAno.value = t.getFullYear();
        if (addData) addData.value = t.toISOString().slice(0,10);
        bindBrlInput(document.getElementById('add-valor'));
        bindBrlInput(document.getElementById('edit-valor'));
    }
    filtrarFuncionariosVales();
    loadVales().then(() => {
        if (pendingEditValeId) {
            editVale(pendingEditValeId);
            pendingEditValeId = null;
            // Limpa o query param sem recarregar
            try {
                const url = new URL(window.location.href);
                url.searchParams.delete('edit');
                window.history.replaceState({}, '', url.pathname + url.search);
            } catch (_) { /* ignore */ }
        }
    });
    if (canManageVales) verificarStatusFuncionario();
})();

function filtrarFuncionariosVales() {
    const statusFiltro = document.getElementById('flt-status').value;
    const selectFunc = document.getElementById('flt-func');

    Array.from(selectFunc.options).forEach(option => {
        if (!option.value) return; // Ignora o placeholder "Todos funcionários"

        const isInativo = option.text.includes('(Inativo)');
        const statusDoFuncionario = isInativo ? 'Inativo' : 'Ativo';

        if (statusFiltro === 'Todos' || statusFiltro === statusDoFuncionario) {
            option.hidden = false;
            option.disabled = false;
        } else {
            option.hidden = true;
            option.disabled = true;
        }
    });

    if (selectFunc.selectedIndex >= 0 && selectFunc.options[selectFunc.selectedIndex].hidden) {
        selectFunc.value = '';
    }
}

function verificarStatusFuncionario() {
    const selectFunc = document.getElementById('add-func');
    const btnNovoVale = document.getElementById('btn-add-vale');
    if (!selectFunc || !btnNovoVale) return;

    if (selectFunc.selectedIndex >= 0) {
        const textoSelecionado = selectFunc.options[selectFunc.selectedIndex].text;
        if (textoSelecionado.includes('(Inativo)')) {
            btnNovoVale.hidden = true;
        } else {
            btnNovoVale.hidden = false;
        }
    }
}

async function loadVales() {
    const fid = document.getElementById('flt-func').value;
    const mes = document.getElementById('flt-mes').value;
    const ano = document.getElementById('flt-ano').value;
    let url = '/api/v1/vales?';
    if (fid) url += `funcionario_id=${fid}&`;
    if (mes && ano) url += `mes=${mes}&ano=${ano}`;
    const r = await fetch(url);
    const payload = await appReadJson(r);
    const list = payload.data || [];
    const tbody = document.getElementById('tbody-vales');
    if (list.length === 0) {
        tbody.innerHTML = `<tr><td colspan="7" class="vale-empty-state"><i class="bi bi-inbox"></i><span>Nenhum vale encontrado para os filtros selecionados.</span></td></tr>`;
        document.getElementById('total-vales').textContent = 'R$ 0,00';
        document.getElementById('vale-count').textContent = '0';
        return;
    }
    valesById.clear();
    list.forEach(v => valesById.set(Number(v.id), v));
    tbody.innerHTML = list.map(v => {
        const valeId = Number(v.id) || 0;
        return `<tr>
        <td class="app-card-title vale-employee-name" data-label="Funcionário">${escHtml(v.func_nome)}</td>
        <td class="vale-date" data-label="Data"><time datetime="${escHtml(v.data || '')}">${escHtml(fmtDate(v.data))}</time></td>
        <td class="vale-period" data-label="Desconto em"><span>${String(v.mes_desconto).padStart(2, '0')}/${escHtml(v.ano_desconto)}</span></td>
        <td class="vale-amount" data-label="Valor">${fmtBrl(v.valor)}</td>
        <td class="vale-description" data-label="Descrição">${escHtml(v.descricao || 'Sem descrição')}</td>
        <td class="vale-acceptance" data-label="Ciência">${renderCienciaVale(v)}</td>
        <td class="app-card-actions vale-actions-cell" data-label="Ações">
            <div class="vale-actions-group">
                ${renderValeActionButtons(valeId)}
            </div>
        </td>
    </tr>`;
    }).join('');
    const total = Number(payload.meta?.total || 0);
    document.getElementById('total-vales').textContent = fmtBrl(total);
    document.getElementById('vale-count').textContent = String(list.length);
}

document.getElementById('btn-flt').addEventListener('click', loadVales);

const btnAddVale = document.getElementById('btn-add-vale');
if (btnAddVale) btnAddVale.addEventListener('click', async () => {
    const fid   = document.getElementById('add-func').value;
    const data  = document.getElementById('add-data').value;
    const valor = parseBrlInput(document.getElementById('add-valor').value);
    const desc  = document.getElementById('add-desc').value.trim();
    const mes_desc = document.getElementById('add-mes-desc').value;
    const ano_desc = document.getElementById('add-ano-desc').value;

    if (!fid) { showToast('Selecione um funcionário.', 'warning'); return; }
    if (!data) { showToast('Informe a data.', 'warning'); return; }
    if (!valor || valor <= 0) { showToast('Informe um valor válido.', 'warning'); return; }
    if (!mes_desc) { showToast('Selecione o mês de desconto.', 'warning'); return; }
    if (!ano_desc) { showToast('Informe o ano de desconto.', 'warning'); return; }

    const r = await fetch('/api/v1/vales', {
        method: 'POST',
        headers: {
            'Content-Type':'application/json',
            'X-CSRFToken': window.csrfToken
        },
        body: JSON.stringify({
            funcionario_id: fid,
            data,
            valor,
            descricao: desc,
            mes_desconto: parseInt(mes_desc),
            ano_desconto: parseInt(ano_desc)
        })
    });
    if (r.ok) {
        document.getElementById('add-valor').value = '';
        document.getElementById('add-desc').value = '';
        loadVales();
    } else {
        const err = await r.json().catch(() => ({}));
        showToast(err.error?.message || err.error || 'Erro ao lançar vale.', 'error');
    }
});

window.delVale = async function(id) {
    if (!canManageVales) return;
    const deleteUrl = (forcar) => `/api/v1/vales/${id}` + (forcar ? '?force=1' : '');
    const headers = {
        'Content-Type': 'application/json',
        'X-CSRFToken': window.csrfToken
    };

    const vale = valesById.get(Number(id)) || {};
    // aceito ou desatualizado = já existe prova de aceite registrada
    const temAceite = !!vale.assinado
        || vale.status_ciencia === 'aceito'
        || vale.status_ciencia === 'desatualizado';
    let force = false;
    if (temAceite) {
        const okAceite = await showConfirm(
            'Este vale já tem aceite registrado pelo funcionário no portal. ' +
            'A prova de aceite será preservada na auditoria e o lançamento será removido. ' +
            'Deseja excluir mesmo assim?'
        );
        if (!okAceite) return;
        force = true;
    } else {
        const ok = await showConfirm('Excluir este vale?');
        if (!ok) return;
    }

    const executar = async (forcar) => fetch(deleteUrl(forcar), { method: 'DELETE', headers });
    const lerErro = async (resp) => {
        try {
            const data = await resp.json();
            return {
                code: (data && data.error && data.error.code) || '',
                message: (data && data.error && data.error.message)
                    || (data && data.message) || 'Erro ao excluir.'
            };
        } catch (e) {
            return { code: '', message: 'Erro ao excluir.' };
        }
    };

    let r = await executar(force);
    if (r.ok) {
        showToast('Vale excluído.', 'success');
        loadVales();
        return;
    }
    const primeiroErro = await lerErro(r);
    // Se o servidor recusou por causa do aceite e ainda não tentamos forçado,
    // pede confirmação explícita e refaz a exclusão preservando a prova.
    if (!force && r.status === 409 && primeiroErro.code === 'vale_com_ciencia') {
        const okForce = await showConfirm(
            primeiroErro.message + '\n\nDeseja excluir mesmo assim? ' +
            'A prova de aceite será preservada na auditoria.'
        );
        if (!okForce) return;
        r = await executar(true);
        if (r.ok) {
            showToast('Vale excluído.', 'success');
            loadVales();
            return;
        }
        const segundoErro = await lerErro(r);
        showToast(segundoErro.message, 'error');
        return;
    }
    showToast(primeiroErro.message, 'error');
};

window.editVale = function(id) {
    if (!canManageVales) return;
    const vale = valesById.get(Number(id));
    if (!vale) return;
    document.getElementById('edit-id').value        = id;
    document.getElementById('edit-data').value      = vale.data || '';
    document.getElementById('edit-valor').value     = fmtBrl(vale.valor || 0);
    document.getElementById('edit-desc').value      = vale.descricao || '';
    document.getElementById('edit-mes-desc').value  = vale.mes_desconto;
    document.getElementById('edit-ano-desc').value  = vale.ano_desconto;
    new bootstrap.Modal(document.getElementById('modalEditVale')).show();
};

const btnSalvarEdicao = document.getElementById('btn-salvar-edicao');
if (btnSalvarEdicao) btnSalvarEdicao.addEventListener('click', async () => {
    const id       = document.getElementById('edit-id').value;
    const data     = document.getElementById('edit-data').value;
    const valor = parseBrlInput(document.getElementById('edit-valor').value);
    const desc     = document.getElementById('edit-desc').value.trim();
    const mes_desc = document.getElementById('edit-mes-desc').value;
    const ano_desc = document.getElementById('edit-ano-desc').value;

    if (!data)                            { showToast('Informe a data.', 'warning'); return; }
    if (!valor || valor <= 0)               { showToast('Informe um valor válido.', 'warning'); return; }
    if (!mes_desc)                        { showToast('Selecione o mês de desconto.', 'warning'); return; }
    if (!ano_desc)                        { showToast('Informe o ano de desconto.', 'warning'); return; }

    const r = await fetch(`/api/v1/vales/${id}`, {
        method: 'PUT',
        headers: {
            'Content-Type':'application/json',
            'X-CSRFToken': window.csrfToken
        },
        body: JSON.stringify({
            data,
            valor,
            descricao:    desc,
            mes_desconto: parseInt(mes_desc),
            ano_desconto: parseInt(ano_desc)
        })
    });
    if (r.ok) {
        bootstrap.Modal.getInstance(document.getElementById('modalEditVale')).hide();
        loadVales();
    } else {
        const err = await r.json().catch(() => ({}));
        showToast(err.error?.message || err.error || 'Erro ao salvar edição.', 'error');
    }
});

window.imprimirRecibo = function(id) {
    window.open(`/recibo/vale/${id}`, '_blank', 'width=700,height=500');
};
