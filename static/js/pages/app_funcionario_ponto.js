const days = {};

document.querySelectorAll('.clickable-day').forEach((element) => {
    let observacao = '';
    try {
        observacao = JSON.parse(element.dataset.observacao || '""');
    } catch (_error) {
        observacao = element.dataset.observacao || '';
    }
    days[element.dataset.date] = {
        e1: element.dataset.e1 || '',
        s1: element.dataset.s1 || '',
        e2: element.dataset.e2 || '',
        s2: element.dataset.s2 || '',
        e3: element.dataset.e3 || '',
        s3: element.dataset.s3 || '',
        total: element.dataset.total || '',
        status_dia: element.dataset.statusDia || '',
        observacao,
    };
});

function formatDayHours(day) {
    const parts = [];
    if (day.e1 || day.s1) parts.push(`${day.e1 || '--:--'} - ${day.s1 || '--:--'}`);
    if (day.e2 || day.s2) parts.push(`${day.e2 || '--:--'} - ${day.s2 || '--:--'}`);
    if (day.e3 || day.s3) parts.push(`${day.e3 || '--:--'} - ${day.s3 || '--:--'}`);
    return parts.join(' / ') || 'Sem batidas';
}

function renderDayDetails(date, day) {
    const container = document.getElementById('day-details');
    container.innerHTML = `
        <div class="mb-2"><strong>${date}</strong></div>
        <div class="mb-2">${formatDayHours(day)}</div>
        <div class="mb-2"><strong>Total:</strong> ${day.total}</div>
        <div class="mb-2"><strong>Status:</strong> ${day.status_dia}</div>
        ${day.observacao ? `<div><strong>Observação:</strong> ${day.observacao}</div>` : ''}
    `;
}

document.querySelectorAll('.clickable-day').forEach((element) => {
    element.addEventListener('click', () => {
        const date = element.dataset.date;
        if (days[date]) renderDayDetails(date, days[date]);
    });
});
