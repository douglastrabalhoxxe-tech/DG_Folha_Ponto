const __page_context_analytics__dashboard_executivo__context1 = JSON.parse(document.getElementById('js-context-analytics__dashboard_executivo-1').dataset.values);
const __context_value_analytics__dashboard_executivo__context1 = (index) => __page_context_analytics__dashboard_executivo__context1[index];

(async function () {
    const ChartLib = await loadChartJs();
    if (!ChartLib) {
        console.warn('Chart.js indisponivel');
        return;
    }
    const Chart = ChartLib;
    const consolidado = __context_value_analytics__dashboard_executivo__context1(0);
        const previsao = __context_value_analytics__dashboard_executivo__context1(1);

        new Chart(document.getElementById('chartConsolidado').getContext('2d'), {
            type: 'line',
            data: {
                labels: consolidado.map((item) => item.periodo),
                datasets: [
                    {
                        label: 'Assiduidade (%)',
                        data: consolidado.map((item) => item.assiduidade),
                        borderColor: '#0d6efd',
                        backgroundColor: 'rgba(13, 110, 253, 0.12)',
                        yAxisID: 'y'
                    },
                    {
                        label: 'Custo adicional monitorado',
                        data: consolidado.map((item) => item.custo_total),
                        borderColor: '#ef4444',
                        backgroundColor: 'rgba(239, 68, 68, 0.1)',
                        yAxisID: 'y1'
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    y: {
                        type: 'linear',
                        position: 'left',
                        beginAtZero: true
                    },
                    y1: {
                        type: 'linear',
                        position: 'right',
                        beginAtZero: true,
                        grid: { drawOnChartArea: false }
                    }
                }
            }
        });

        new Chart(document.getElementById('chartPrevisao').getContext('2d'), {
            type: 'bar',
            data: {
                labels: ['Absenteísmo', 'Custo'],
                datasets: [{
                    label: 'Previsão',
                    data: [previsao.forecast_absenteismo, previsao.forecast_custo_total],
                    backgroundColor: ['rgba(245, 158, 11, 0.45)', 'rgba(16, 185, 129, 0.45)'],
                    borderColor: ['#f59e0b', '#10b981'],
                    borderWidth: 2
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false }
                }
            }
        });
})();

function exportarInteligencia() {
    window.location.href = construirUrlAnalytics('/api/v1/analytics/exports/operational-intelligence.xlsx');
}

async function salvarMetaAnalytics(button) {
    const editor = button.closest('.analytics-meta-editor');
    const indicador = editor.dataset.indicador;
    const payload = {
        indicador,
        escopo_tipo: editor.dataset.escopoTipo || 'geral',
        escopo_valor: editor.dataset.escopoValor || '',
        meta: Number(editor.querySelector('.meta-valor').value),
        limite_atencao: Number(editor.querySelector('.meta-atencao').value),
        limite_critico: Number(editor.querySelector('.meta-critico').value),
        responsavel: editor.querySelector('.meta-responsavel').value,
    };
    const response = await fetch(`/api/v1/analytics/goals/${encodeURIComponent(indicador)}`, {
        method: 'PUT',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: JSON.stringify(payload),
    });
    showToast(response.ok ? 'Meta atualizada.' : 'Não foi possível atualizar a meta.', response.ok ? 'success' : 'error');
}

async function salvarRevisaoExecutiva(button) {
    const card = button.closest('[data-alert-key]');
    if (!card) return;
    button.disabled = true;
    const resultado = card.querySelector('.exec-resultado')?.value || 'confirmada';
    const payload = {
        alert_key: card.dataset.alertKey,
        tipo: card.dataset.alertTipo,
        titulo: card.dataset.alertTitulo,
        funcionario_id: card.dataset.funcionarioId || null,
        mes: card.dataset.mes,
        ano: card.dataset.ano,
        resultado_revisao: resultado,
        comentario: 'Revisado direto do cockpit executivo',
        evidencia: '',
    };
    try {
        const response = await fetch(`/api/v1/analytics/alert-decisions/${encodeURIComponent(payload.alert_key)}`, {
            method: 'PUT',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify(payload),
        });
        const body = await response.json();
        if (!response.ok) {
            showToast(body?.error?.message || 'Erro ao registrar revisão.', 'error');
            return;
        }
        showToast(resultado === 'inconclusiva'
            ? 'Ação marcada como inconclusiva e mantida na lista.'
            : 'Ação conferida e encerrada.', 'success');
        if (resultado !== 'inconclusiva') {
            window.location.reload();
        }
    } catch (_) {
        showToast('Erro ao registrar revisão.', 'error');
    } finally {
        button.disabled = false;
    }
}
