const __page_context_analytics__dashboard_principal__context1 = JSON.parse(document.getElementById('js-context-analytics__dashboard_principal-1').dataset.values);
const __context_value_analytics__dashboard_principal__context1 = (index) => __page_context_analytics__dashboard_principal__context1[index];

(async function () {
    const ChartLib = await loadChartJs();
    if (!ChartLib) {
        console.warn('Chart.js indisponivel');
        return;
    }
    const Chart = ChartLib;
    const presencaData = __context_value_analytics__dashboard_principal__context1(0);
        const turnosData = __context_value_analytics__dashboard_principal__context1(1);

        new Chart(document.getElementById('chartPresenca').getContext('2d'), {
            type: 'line',
            data: {
                labels: presencaData.map((item) => item.data),
                datasets: [{
                    label: 'Presentes',
                    data: presencaData.map((item) => item.presentes),
                    borderColor: '#0d6efd',
                    backgroundColor: 'rgba(13, 110, 253, 0.12)',
                    tension: 0.35,
                    fill: true
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: true }
                },
                scales: {
                    y: { beginAtZero: true }
                }
            }
        });

        new Chart(document.getElementById('chartTurnos').getContext('2d'), {
            type: 'doughnut',
            data: {
                labels: turnosData.length ? turnosData.map((item) => item.turno) : ['Sem dados'],
                datasets: [{
                    data: turnosData.length ? turnosData.map((item) => item.percentual) : [100],
                    backgroundColor: turnosData.length
                        ? ['#0d6efd', '#f59e0b', '#10b981', '#ef4444']
                        : ['#d1d5db']
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { position: 'bottom' }
                }
            }
        });

})();

async function resolverAlerta(alertaId) {
    const response = await fetch(`/api/v1/analytics/alerts/${alertaId}`, {
        method: 'PATCH',
        headers: { 'X-CSRFToken': window.csrfToken }
    });

    if (response.ok) {
        showToast('Alerta resolvido com sucesso.', 'success');
        window.location.reload();
        return;
    }

    showToast('Não foi possível resolver o alerta.', 'error');
}
