document.getElementById('jus-data').value = new Date().toISOString().slice(0, 10);

document.addEventListener('DOMContentLoaded', () => {
    const params = new URLSearchParams(window.location.search);
    const funcionarioId = params.get('funcionario_id');
    if (funcionarioId) {
        ['esc-funcionario', 'jus-funcionario'].forEach((id) => {
            const select = document.getElementById(id);
            if (select) select.value = funcionarioId;
        });
    }
    if (window.activateBootstrapTabFromHash) window.activateBootstrapTabFromHash();
});

function exportarGestao(basePath) {
    window.location.href = construirUrlAnalytics(basePath);
}

function validarFuncionarioSelecionado(selectId) {
    const select = document.getElementById(selectId);
    if (!select || !select.value) {
        showToast('Selecione um funcionário antes de salvar.', 'warning');
        return false;
    }
    return true;
}

function aplicarEscalaPadrao() {
    const escala = document.getElementById('reg-escala-padrao').value;
    const presets = {
        '6x1': { limite_diario_horas: 7.33, limite_extra_diaria_horas: 2, limite_semanal_horas: 44, cenario_semanal_horas: 44, dsr_max_dias_consecutivos: 6 },
        '5x2': { limite_diario_horas: 8, limite_extra_diaria_horas: 2, limite_semanal_horas: 40, cenario_semanal_horas: 40, dsr_max_dias_consecutivos: 5 },
        '12x36': { limite_diario_horas: 12, limite_extra_diaria_horas: 2, limite_semanal_horas: 36, cenario_semanal_horas: 36, dsr_max_dias_consecutivos: 3 }
    };
    const preset = presets[escala];
    if (!preset) return;
    document.getElementById('reg-limite-diario').value = preset.limite_diario_horas;
    document.getElementById('reg-limite-extra').value = preset.limite_extra_diaria_horas;
    document.getElementById('reg-limite-semanal').value = preset.limite_semanal_horas;
    document.getElementById('reg-cenario-semanal').value = preset.cenario_semanal_horas;
    document.getElementById('reg-dsr').value = preset.dsr_max_dias_consecutivos;
}

async function salvarRegras() {
    const payload = {
        limite_diario_horas: Number(document.getElementById('reg-limite-diario').value),
        limite_extra_diaria_horas: Number(document.getElementById('reg-limite-extra').value),
        limite_semanal_horas: Number(document.getElementById('reg-limite-semanal').value),
        cenario_semanal_horas: Number(document.getElementById('reg-cenario-semanal').value),
        adicional_extra_50: Number(document.getElementById('reg-adicional-he').value),
        adicional_domingo_feriado: Number(document.getElementById('reg-adicional-feriado').value),
        intervalo_min_maior_6h: Number(document.getElementById('reg-intervalo-6').value),
        intervalo_min_4h_6h: Number(document.getElementById('reg-intervalo-4').value),
        interjornada_min_horas: Number(document.getElementById('reg-interjornada').value),
        dsr_max_dias_consecutivos: Number(document.getElementById('reg-dsr').value),
        tolerancia_atraso_min: Number(document.getElementById('reg-tolerancia').value)
    };
    const response = await fetch('/api/v1/analytics/labor-rules', {
        method: 'PUT',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: JSON.stringify(payload)
    });
    showToast(response.ok ? 'Regras salvas.' : 'Erro ao salvar regras.', response.ok ? 'success' : 'error');
}

async function salvarEscala() {
    if (!validarFuncionarioSelecionado('esc-funcionario')) return;
    const tipo = document.getElementById('esc-tipo').value;
    const payload = {
        funcionario_id: Number(document.getElementById('esc-funcionario').value),
        nome: tipo,
        tipo,
        hora_entrada: document.getElementById('esc-entrada').value,
        hora_saida: document.getElementById('esc-saida').value,
        intervalo_min: Number(document.getElementById('esc-intervalo').value),
        carga_diaria_horas: Number(document.getElementById('esc-carga-dia').value),
        carga_semanal_horas: Number(document.getElementById('esc-carga-semana').value),
        dias_semana: document.getElementById('esc-dias').value,
        observacao: document.getElementById('esc-observacao').value,
        ativo: 1
    };
    const response = await fetch('/api/v1/analytics/scales', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: JSON.stringify(payload)
    });
    const data = await response.json().catch(() => ({}));
    showToast(response.ok ? 'Escala registrada.' : (data.error?.message || 'Erro ao registrar escala.'), response.ok ? 'success' : 'error');
    if (response.ok) window.location.reload();
}

async function salvarJustificativa() {
    if (!validarFuncionarioSelecionado('jus-funcionario')) return;
    if (!document.getElementById('jus-data').value) {
        showToast('Informe a data da justificativa.', 'warning');
        return;
    }
    const formData = new FormData();
    formData.append('funcionario_id', document.getElementById('jus-funcionario').value);
    formData.append('data', document.getElementById('jus-data').value);
    formData.append('tipo', document.getElementById('jus-tipo').value);
    formData.append('status', document.getElementById('jus-status').value);
    formData.append('descricao', document.getElementById('jus-descricao').value);
    formData.append('anexo_path', document.getElementById('jus-anexo').value);
    const arquivo = document.getElementById('jus-arquivo').files[0];
    if (arquivo) formData.append('anexo', arquivo);
    const response = await fetch('/api/v1/analytics/justifications', {
        method: 'POST',
        headers: {'X-CSRFToken': window.csrfToken},
        body: formData
    });
    const data = await response.json().catch(() => ({}));
    showToast(response.ok ? 'Justificativa registrada.' : (data.error?.message || 'Erro ao registrar justificativa.'), response.ok ? 'success' : 'error');
    if (response.ok) window.location.reload();
}

async function atualizarJustificativa(id, status) {
    const label = status === 'aprovado' ? 'aprovar' : 'recusar';
    const ok = await showConfirm(`Deseja ${label} esta justificativa?`, 'Resolver justificativa');
    if (!ok) return;
    const response = await fetch(`/api/v1/analytics/justifications/${id}`, {
        method: 'PATCH',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: JSON.stringify({status})
    });
    const data = await response.json().catch(() => ({}));
    showToast(response.ok ? 'Justificativa atualizada.' : (data.error?.message || 'Erro ao atualizar justificativa.'), response.ok ? 'success' : 'error');
    if (response.ok) window.location.reload();
}
