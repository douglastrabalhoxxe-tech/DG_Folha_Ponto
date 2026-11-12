const __page_context_analytics__dashboard_financeiro__context1 = JSON.parse(document.getElementById('js-context-analytics__dashboard_financeiro-1').dataset.values);
const __context_value_analytics__dashboard_financeiro__context1 = (index) => __page_context_analytics__dashboard_financeiro__context1[index];

(async function () {
    const ChartLib = await loadChartJs();
    if (!ChartLib) {
        console.warn('Chart.js indisponivel');
        return;
    }
    const Chart = ChartLib;
    const deptos = __context_value_analytics__dashboard_financeiro__context1(0);
        const horas = __context_value_analytics__dashboard_financeiro__context1(1);
        const custosDepartamento = __context_value_analytics__dashboard_financeiro__context1(2);

        new Chart(document.getElementById('chartHEDept').getContext('2d'), {
            type: 'bar',
            data: {
                labels: deptos.length ? deptos : ['Sem dados'],
                datasets: [{
                    label: 'Custo estimado',
                    data: deptos.length ? custosDepartamento : [0],
                    backgroundColor: 'rgba(13, 110, 253, 0.45)',
                    borderColor: '#0d6efd',
                    borderWidth: 2
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: { y: { beginAtZero: true } }
            }
        });

        new Chart(document.getElementById('chartHEDeptBar').getContext('2d'), {
            type: 'bar',
            data: {
                labels: deptos.length ? deptos : ['Sem dados'],
                datasets: [{
                    label: 'Horas extras',
                    data: deptos.length ? horas : [0],
                    backgroundColor: 'rgba(245, 158, 11, 0.45)',
                    borderColor: '#f59e0b',
                    borderWidth: 2
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: { y: { beginAtZero: true } }
            }
        });

        new Chart(document.getElementById('chartCusto').getContext('2d'), {
            type: 'doughnut',
            data: {
                labels: deptos.length ? deptos : ['Sem dados'],
                datasets: [{
                    data: deptos.length ? custosDepartamento : [100],
                    backgroundColor: deptos.length
                        ? ['#ef4444', '#0d6efd', '#f59e0b', '#10b981', '#8b5cf6']
                        : ['#d1d5db']
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { position: 'bottom' } }
            }
        });
})();
