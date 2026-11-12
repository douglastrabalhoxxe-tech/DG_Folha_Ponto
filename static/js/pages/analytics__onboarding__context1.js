const __page_context_analytics__onboarding__context1 = JSON.parse(document.getElementById('js-context-analytics__onboarding-1').dataset.values);
const __context_value_analytics__onboarding__context1 = (index) => __page_context_analytics__onboarding__context1[index];

async function salvarOnboarding(btn) {
    const row = btn.closest('tr');
    const payload = {
        chave: row.dataset.chave,
        titulo: row.dataset.titulo,
        categoria: row.dataset.categoria,
        status: row.querySelector('.onboarding-status').value,
        comentario: row.querySelector('.onboarding-comentario').value,
        funcionario_id: row.dataset.funcionarioId || null,
        tipo: row.dataset.tipo || null,
        confirmavel: row.dataset.confirmavel === '1',
        mes: __context_value_analytics__onboarding__context1(0),
        ano: __context_value_analytics__onboarding__context1(1)
    };
    const response = await fetch(`/api/v1/analytics/onboarding/${encodeURIComponent(payload.chave)}`, {
        method: 'PUT',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: JSON.stringify(payload)
    });
    showToast(response.ok ? 'Etapa atualizada.' : 'Erro ao atualizar etapa.', response.ok ? 'success' : 'error');
    if (response.ok && payload.confirmavel && payload.status === 'concluido') {
        window.location.reload();
    }
}
