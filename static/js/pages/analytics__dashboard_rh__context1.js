const __page_context_analytics__dashboard_rh__context1 = JSON.parse(document.getElementById('js-context-analytics__dashboard_rh-1').dataset.values);
const __context_value_analytics__dashboard_rh__context1 = (index) => __page_context_analytics__dashboard_rh__context1[index];

(async function () {
    const ChartLib = await loadChartJs();
    if (!ChartLib) {
        console.warn('Chart.js indisponivel');
        return;
    }
    const Chart = ChartLib;
    const deptos = __context_value_analytics__dashboard_rh__context1(0);
        const assiduidade = __context_value_analytics__dashboard_rh__context1(1);
        const atrasos = __context_value_analytics__dashboard_rh__context1(2);

        new Chart(document.getElementById('chartDepartamentos').getContext('2d'), {
            type: 'bar',
            data: {
                labels: deptos.length ? deptos : ['Sem dados'],
                datasets: [
                    {
                        label: 'Assiduidade (%)',
                        data: deptos.length ? assiduidade : [0],
                        backgroundColor: 'rgba(16, 185, 129, 0.35)',
                        borderColor: '#10b981',
                        borderWidth: 2,
                        yAxisID: 'y'
                    },
                    {
                        label: 'Atrasos',
                        data: deptos.length ? atrasos : [0],
                        backgroundColor: 'rgba(239, 68, 68, 0.35)',
                        borderColor: '#ef4444',
                        borderWidth: 2,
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
                        display: true,
                        position: 'left',
                        beginAtZero: true,
                        title: { display: true, text: 'Assiduidade (%)' }
                    },
                    y1: {
                        type: 'linear',
                        display: true,
                        position: 'right',
                        beginAtZero: true,
                        title: { display: true, text: 'Atrasos' },
                        grid: { drawOnChartArea: false }
                    }
                }
            }
        });
})();
