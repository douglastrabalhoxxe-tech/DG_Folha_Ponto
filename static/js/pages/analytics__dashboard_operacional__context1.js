const __page_context_analytics__dashboard_operacional__context1 = JSON.parse(document.getElementById('js-context-analytics__dashboard_operacional-1').dataset.values);
const __context_value_analytics__dashboard_operacional__context1 = (index) => __page_context_analytics__dashboard_operacional__context1[index];

(async function () {
    const ChartLib = await loadChartJs();
    if (!ChartLib) {
        console.warn('Chart.js indisponivel');
        return;
    }
    const Chart = ChartLib;
    const turnos = __context_value_analytics__dashboard_operacional__context1(0);
        const turnosData = __context_value_analytics__dashboard_operacional__context1(1);
        const presencaData = __context_value_analytics__dashboard_operacional__context1(2);
        const horarios = __context_value_analytics__dashboard_operacional__context1(3);
        const horariosFreq = __context_value_analytics__dashboard_operacional__context1(4);

        new Chart(document.getElementById('chartTurnos').getContext('2d'), {
            type: 'pie',
            data: {
                labels: turnos.length ? turnos : ['Sem dados'],
                datasets: [{
                    data: turnos.length ? turnosData : [100],
                    backgroundColor: turnos.length
                        ? ['#0d6efd', '#f59e0b', '#10b981', '#ef4444']
                        : ['#d1d5db']
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { position: 'bottom' } }
            }
        });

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
                    fill: true,
                    pointRadius: 3
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    y: { beginAtZero: true }
                }
            }
        });

        new Chart(document.getElementById('chartHorarios').getContext('2d'), {
            type: 'bar',
            data: {
                labels: horarios.length ? horarios : ['Sem dados'],
                datasets: [{
                    label: 'Ocorrências',
                    data: horarios.length ? horariosFreq : [0],
                    backgroundColor: 'rgba(59, 130, 246, 0.35)',
                    borderColor: '#3b82f6',
                    borderWidth: 2
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: { y: { beginAtZero: true } }
            }
        });
})();
