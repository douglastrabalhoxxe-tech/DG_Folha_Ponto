const __page_context_analytics__gestao_avancada__context1 = JSON.parse(document.getElementById('js-context-analytics__gestao_avancada-1').dataset.values);
const __context_value_analytics__gestao_avancada__context1 = (index) => __page_context_analytics__gestao_avancada__context1[index];

async function salvarDecisaoAlerta(btn) {
    const row = btn.closest('tr');
    const payload = {
        alert_key: row.dataset.alertKey,
        tipo: row.dataset.alertTipo,
        titulo: row.dataset.alertTitulo,
        funcionario_id: row.dataset.funcionarioId || null,
        mes: __context_value_analytics__gestao_avancada__context1(0),
        ano: __context_value_analytics__gestao_avancada__context1(1),
        status: row.querySelector('.alerta-status').value,
        prioridade: row.querySelector('.alerta-prioridade').value,
        responsavel: row.querySelector('.alerta-responsavel').value,
        vencimento: row.querySelector('.alerta-vencimento').value,
        sla_horas: Number(row.querySelector('.alerta-sla').value || 0),
        impacto_financeiro: Number(row.querySelector('.alerta-impacto').value || 0),
        evidencia: row.querySelector('.alerta-evidencia').value,
        proximo_passo: row.querySelector('.alerta-proximo-passo').value,
        comentario: row.querySelector('.alerta-comentario').value,
        tratado_manualmente: row.querySelector('.alerta-tratado').checked
    };
    const response = await fetch(`/api/v1/analytics/alert-decisions/${encodeURIComponent(payload.alert_key)}`, {
        method: 'PUT',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: JSON.stringify(payload)
    });
    showToast(response.ok ? 'Decisão registrada.' : 'Erro ao registrar decisão.', response.ok ? 'success' : 'error');
}

function toggleAlertasSelecionados(master) {
    document.querySelectorAll('#tab-alertas .alerta-check').forEach(check => {
        check.checked = master.checked;
    });
}

async function salvarAlertasEmLote() {
    const selecionados = [...document.querySelectorAll('#tab-alertas .alerta-check:checked')];
    if (!selecionados.length) {
        showToast('Selecione pelo menos um alerta.', 'warning');
        return;
    }
    const status = document.getElementById('alerta-lote-status').value;
    const comentario = document.getElementById('alerta-lote-comentario').value;
    const tratado = document.getElementById('alerta-lote-tratado').checked;
    const ok = await showConfirm(`Aplicar a decisão "${status}" em ${selecionados.length} alerta(s)?`, 'Confirmar lote');
    if (!ok) return;

    let falhas = 0;
    for (const check of selecionados) {
        const row = check.closest('tr');
        row.querySelector('.alerta-status').value = status;
        row.querySelector('.alerta-comentario').value = comentario;
        row.querySelector('.alerta-tratado').checked = tratado;
        const payload = {
            alert_key: row.dataset.alertKey,
            tipo: row.dataset.alertTipo,
            titulo: row.dataset.alertTitulo,
            funcionario_id: row.dataset.funcionarioId || null,
            mes: __context_value_analytics__gestao_avancada__context1(2),
            ano: __context_value_analytics__gestao_avancada__context1(3),
            status,
            comentario,
            tratado_manualmente: tratado
        };
        const response = await fetch(`/api/v1/analytics/alert-decisions/${encodeURIComponent(payload.alert_key)}`, {
            method: 'PUT',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify(payload)
        });
        if (!response.ok) falhas += 1;
    }
    showToast(falhas ? `${falhas} alerta(s) não foram atualizados.` : 'Alertas atualizados em lote.', falhas ? 'warning' : 'success');
}

async function salvarRevisaoAnomalia(btn) {
    const row = btn.closest('tr');
    const resultado = row.querySelector('.anomalia-resultado').value;
    const payload = {
        alert_key: row.dataset.alertKey,
        tipo: 'anomalia',
        titulo: row.dataset.alertTitulo,
        funcionario_id: row.dataset.funcionarioId || null,
        mes: __context_value_analytics__gestao_avancada__context1(0),
        ano: __context_value_analytics__gestao_avancada__context1(1),
        resultado_revisao: resultado,
        responsavel: row.querySelector('.anomalia-responsavel').value,
        comentario: row.querySelector('.anomalia-comentario').value,
        evidencia: row.querySelector('td:nth-child(4)').textContent.trim(),
        prioridade: Number(row.querySelector('td:nth-child(5)').textContent.trim() || 0) >= 75 ? 'critica' : 'alta'
    };
    btn.disabled = true;
    try {
        const response = await fetch(`/api/v1/analytics/alert-decisions/${encodeURIComponent(payload.alert_key)}`, {
            method: 'PUT',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify(payload)
        });
        const body = await response.json();
        if (!response.ok) {
            showToast(body?.error?.message || 'Erro ao registrar revisão.', 'error');
            return;
        }
        const decisao = (body.data || []).find(item => item.alert_key === payload.alert_key) || {};
        const auditoria = row.querySelector('.anomalia-auditoria');
        auditoria.textContent = decisao.revisado_por
            ? `Revisado por ${decisao.revisado_por} em ${decisao.revisado_em}`
            : 'Aguardando classificação auditável.';
        showToast(resultado ? 'Revisão de anomalia registrada.' : 'Revisão devolvida para pendência.', 'success');
    } catch (_) {
        showToast('Erro ao registrar revisão.', 'error');
    } finally {
        btn.disabled = false;
    }
}

async function mensagemErroReceita(response) {
    try {
        const body = await response.json();
        return body?.error?.message || body?.message || 'Não foi possível concluir a operação.';
    } catch (_) {
        return 'Não foi possível concluir a operação.';
    }
}

function atualizarCamposModeloReceita() {
    const modelo = document.getElementById('receita-contrato-modelo')?.value;
    const receita = document.getElementById('receita-contrato-receita');
    const valorHora = document.getElementById('receita-contrato-valor-hora');
    const horas = document.getElementById('receita-contrato-horas');
    if (!receita || !valorHora || !horas) return;
    receita.disabled = modelo === 'hora';
    valorHora.disabled = modelo !== 'hora';
    horas.disabled = modelo !== 'hora';
}

function limparFormularioContratoReceita() {
    const form = document.getElementById('receita-contrato-form');
    if (!form) return;
    form.reset();
    document.getElementById('receita-contrato-id').value = '';
    document.getElementById('receita-contrato-inicio').value = `${__context_value_analytics__gestao_avancada__context1(1)}-${String(__context_value_analytics__gestao_avancada__context1(0)).padStart(2, '0')}-01`;
    document.getElementById('receita-contrato-form-title').textContent = 'Novo contrato de receita';
    document.getElementById('receita-contrato-cancelar').classList.add('d-none');
    atualizarCamposModeloReceita();
}

function editarContratoReceita(contract) {
    document.getElementById('receita-contrato-id').value = contract.id;
    document.getElementById('receita-contrato-cliente').value = contract.cliente_id;
    document.getElementById('receita-contrato-nome').value = contract.nome || '';
    document.getElementById('receita-contrato-codigo').value = contract.codigo || '';
    document.getElementById('receita-contrato-inicio').value = contract.vigencia_inicio || '';
    document.getElementById('receita-contrato-fim').value = contract.vigencia_fim || '';
    document.getElementById('receita-contrato-modelo').value = contract.modelo_receita || 'mensal';
    document.getElementById('receita-contrato-receita').value = contract.receita_mensal || 0;
    document.getElementById('receita-contrato-valor-hora').value = contract.valor_hora || 0;
    document.getElementById('receita-contrato-horas').value = contract.horas_vendidas || 0;
    document.getElementById('receita-contrato-centro-custo').value = contract.centro_custo || '';
    document.getElementById('receita-contrato-departamento').value = contract.departamento || '';
    document.getElementById('receita-contrato-observacao').value = contract.observacao || '';
    document.getElementById('receita-contrato-form-title').textContent = 'Editar contrato de receita';
    document.getElementById('receita-contrato-cancelar').classList.remove('d-none');
    atualizarCamposModeloReceita();
    document.getElementById('receita-contrato-form').scrollIntoView({behavior: 'smooth', block: 'center'});
}

function payloadContratoReceita() {
    return {
        cliente_id: Number(document.getElementById('receita-contrato-cliente').value || 0),
        nome: document.getElementById('receita-contrato-nome').value.trim(),
        codigo: document.getElementById('receita-contrato-codigo').value.trim(),
        vigencia_inicio: document.getElementById('receita-contrato-inicio').value,
        vigencia_fim: document.getElementById('receita-contrato-fim').value || null,
        modelo_receita: document.getElementById('receita-contrato-modelo').value,
        receita_mensal: Number(document.getElementById('receita-contrato-receita').value || 0),
        valor_hora: Number(document.getElementById('receita-contrato-valor-hora').value || 0),
        horas_vendidas: Number(document.getElementById('receita-contrato-horas').value || 0),
        centro_custo: document.getElementById('receita-contrato-centro-custo').value.trim(),
        departamento: document.getElementById('receita-contrato-departamento').value,
        observacao: document.getElementById('receita-contrato-observacao').value.trim(),
        ativo: true
    };
}

document.addEventListener('DOMContentLoaded', () => {
    const clientForm = document.getElementById('receita-cliente-form');
    const contractForm = document.getElementById('receita-contrato-form');
    if (!clientForm || !contractForm) return;

    document.getElementById('receita-contrato-modelo').addEventListener('change', atualizarCamposModeloReceita);
    document.getElementById('receita-contrato-cancelar').addEventListener('click', limparFormularioContratoReceita);
    atualizarCamposModeloReceita();

    clientForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        const response = await fetch('/api/v1/analytics/revenue/clients', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({
                nome: document.getElementById('receita-cliente-nome').value.trim(),
                codigo: document.getElementById('receita-cliente-codigo').value.trim(),
                observacao: document.getElementById('receita-cliente-observacao').value.trim()
            })
        });
        if (!response.ok) {
            showToast(await mensagemErroReceita(response), 'error');
            return;
        }
        showToast('Cliente criado.', 'success');
        window.location.reload();
    });

    contractForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        const id = document.getElementById('receita-contrato-id').value;
        const response = await fetch(id ? `/api/v1/analytics/revenue/contracts/${id}` : '/api/v1/analytics/revenue/contracts', {
            method: id ? 'PUT' : 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify(payloadContratoReceita())
        });
        if (!response.ok) {
            showToast(await mensagemErroReceita(response), 'error');
            return;
        }
        showToast(id ? 'Contrato atualizado.' : 'Contrato criado.', 'success');
        window.location.reload();
    });

    document.querySelectorAll('.receita-contrato-editar').forEach(button => {
        button.addEventListener('click', () => editarContratoReceita(JSON.parse(button.dataset.contrato)));
    });
    document.querySelectorAll('.receita-contrato-desativar').forEach(button => {
        button.addEventListener('click', async () => {
            const confirmed = await showConfirm(`Desativar o contrato "${button.dataset.contratoNome}"?`, 'Desativar contrato');
            if (!confirmed) return;
            const response = await fetch(`/api/v1/analytics/revenue/contracts/${button.dataset.contratoId}`, {
                method: 'DELETE',
                headers: {'X-CSRFToken': window.csrfToken}
            });
            if (!response.ok) {
                showToast(await mensagemErroReceita(response), 'error');
                return;
            }
            showToast('Contrato desativado.', 'success');
            window.location.reload();
        });
    });
});
