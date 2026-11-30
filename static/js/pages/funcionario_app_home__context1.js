const __page_context_funcionario_app_home__context1 = JSON.parse(document.getElementById('js-context-funcionario_app_home-1').dataset.values);
const __context_value_funcionario_app_home__context1 = (index) => __page_context_funcionario_app_home__context1[index];

const EMPLOYEE_CARD_DETAILS = __context_value_funcionario_app_home__context1(0);
const DETAIL_PAGE_SIZE = 4;
const DETAIL_MONTH_NAMES = ['', 'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro'];
const DETAIL_WEEKDAY_NAMES = ['Dom', 'Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb'];
let detailKind = '';
let detailPage = 0;
let detailMode = 'list';
let detailCalendarPage = 0;

// escHtml: global canônica de core/dom-safe.js, incluído em
// funcionario_app_base.html (não redeclarar — ratchet). A variante anterior
// (textContent -> innerHTML) não escapava aspas em atributos (N-01).

function createDetailItem(item) {
    const row = document.createElement('article');
    row.className = 'employee-detail-item';
    const text = document.createElement('div');
    const title = document.createElement('div');
    title.className = 'employee-detail-item-title';
    title.textContent = item.titulo || '-';
    const meta = document.createElement('div');
    meta.className = 'employee-detail-item-meta';
    meta.textContent = [
        item.detalhe || '',
        item.desconto_label ? `Desconto em ${item.desconto_label}` : ''
    ].filter(Boolean).join(' · ');
    const value = document.createElement('div');
    value.className = 'employee-detail-item-value';
    value.textContent = item.valor || '-';
    text.append(title, meta);
    row.append(text, value);
    return row;
}

function formatDetailMoney(value) {
    const number = Number(value || 0);
    return number.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}

function parseDetailIsoDate(value) {
    const match = String(value || '').match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (!match) return null;
    return {
        ano: Number(match[1]),
        mes: Number(match[2]),
        dia: Number(match[3])
    };
}

function getValeReference(data) {
    const mes = Number(data.mes_referencia || 0);
    const ano = Number(data.ano_referencia || 0);
    if (mes < 1 || mes > 12 || !ano) return null;
    return { mes, ano, label: `${DETAIL_MONTH_NAMES[mes]}/${ano}` };
}

function getValeCalendarMonths(items, reference) {
    const months = new Map();
    // O mes do resumo entra mesmo sem vales, para abrir nele (e nao no
    // historico inteiro) e mostrar "nenhum vale neste mes" quando for o caso.
    if (reference) {
        const key = `${reference.ano}-${String(reference.mes).padStart(2, '0')}`;
        months.set(key, {
            ano: reference.ano,
            mes: reference.mes,
            label: reference.label,
            total: 0,
            count: 0,
            byDay: {},
            allItems: []
        });
    }
    (items || []).forEach(item => {
        const parsed = parseDetailIsoDate(item.data_iso);
        if (!parsed) return;
        const key = `${parsed.ano}-${String(parsed.mes).padStart(2, '0')}`;
        if (!months.has(key)) {
            months.set(key, {
                ano: parsed.ano,
                mes: parsed.mes,
                label: `${DETAIL_MONTH_NAMES[parsed.mes]}/${parsed.ano}`,
                total: 0,
                count: 0,
                byDay: {},
                allItems: []
            });
        }
        const month = months.get(key);
        month.allItems.push(item);
        const dayKey = String(parsed.dia);
        if (!month.byDay[dayKey]) month.byDay[dayKey] = { total: 0, count: 0, items: [] };
        const value = Number(item.valor_num || 0);
        month.total += value;
        month.count += 1;
        month.byDay[dayKey].total += value;
        month.byDay[dayKey].count += 1;
        month.byDay[dayKey].items.push(item);
    });

    return Array.from(months.values()).sort((a, b) => (b.ano - a.ano) || (b.mes - a.mes));
}

function buildDetailCalendarCells(ano, mes) {
    const firstWeekday = new Date(ano, mes - 1, 1).getDay();
    const daysInMonth = new Date(ano, mes, 0).getDate();
    const cells = [];
    for (let i = 0; i < firstWeekday; i += 1) cells.push(null);
    for (let day = 1; day <= daysInMonth; day += 1) cells.push({ day });
    while (cells.length % 7 !== 0) cells.push(null);
    return cells;
}

function getValeMonthsFor(data) {
    return getValeCalendarMonths(data.itens || [], getValeReference(data));
}

function getSelectedValeMonth(months) {
    if (!months.length) return null;
    detailCalendarPage = Math.min(Math.max(0, detailCalendarPage), months.length - 1);
    return months[detailCalendarPage];
}

function updateValeSummary(data, month) {
    const label = document.getElementById('employee-detail-summary-label');
    const value = document.getElementById('employee-detail-summary');
    if (!month) {
        label.textContent = data.summary_label || 'Mês';
        value.textContent = data.resumo || '0 vale(s)';
        return;
    }
    label.textContent = month.label;
    value.textContent = `${month.count} vale(s) · ${formatDetailMoney(month.total)}`;
}

function updateValePager(months, month) {
    document.getElementById('employee-detail-page').textContent = month
        ? `${month.label} · ${detailCalendarPage + 1} / ${months.length}`
        : '0 / 0';
    document.getElementById('employee-detail-prev').disabled = detailCalendarPage <= 0;
    document.getElementById('employee-detail-next').disabled = detailCalendarPage >= months.length - 1;
}

function renderValeCalendar(data) {
    const list = document.getElementById('employee-detail-list');
    const months = getValeMonthsFor(data);
    const month = getSelectedValeMonth(months);
    list.classList.add('is-calendar');
    updateValeSummary(data, month);
    updateValePager(months, month);

    if (!month) {
        list.innerHTML = `<div class="employee-detail-empty">${data.vazio || 'Nenhum registro.'}</div>`;
        return;
    }

    const cells = buildDetailCalendarCells(month.ano, month.mes);
    list.innerHTML = `
        <div class="employee-detail-calendar">
            <div class="employee-detail-calendar-head">
                <strong>${escHtml(month.label)}</strong>
                <span>${escHtml(formatDetailMoney(month.total))} · ${month.count} vale(s)</span>
            </div>
            <div class="employee-detail-calendar-week">
                ${DETAIL_WEEKDAY_NAMES.map(day => `<span>${escHtml(day)}</span>`).join('')}
            </div>
            <div class="employee-detail-calendar-grid">
                ${cells.map(cell => {
                    if (!cell) return '<div class="employee-detail-calendar-day is-empty"></div>';
                    const info = month.byDay[String(cell.day)];
                    return `
                        ${info ? `<button type="button" class="employee-detail-calendar-day has-value" data-vale-day="${cell.day}" aria-label="Ver vales de ${cell.day} de ${escHtml(month.label)}">
                            <em>${cell.day}</em>
                            <strong>${escHtml(formatDetailMoney(info.total))}</strong><small>${info.count} vale(s)</small>
                        </button>` : `<div class="employee-detail-calendar-day"><em>${cell.day}</em></div>`}
                    `;
                }).join('')}
            </div>
            <section class="employee-detail-vale-day" id="employee-detail-vale-day" aria-live="polite" hidden></section>
        </div>
        ${month.count === 0 ? `<div class="employee-detail-empty">${data.vazio || 'Nenhum vale neste mês.'}</div>` : ''}
    `;
    list.querySelectorAll('[data-vale-day]').forEach(button => {
        button.addEventListener('click', () => renderValeDayCard(month, Number(button.dataset.valeDay), button));
    });
}

function renderValeDayCard(month, day, selectedButton) {
    const info = month.byDay[String(day)];
    const card = document.getElementById('employee-detail-vale-day');
    if (!info || !card) return;
    document.querySelectorAll('[data-vale-day]').forEach(button => {
        const selected = button === selectedButton;
        button.classList.toggle('is-selected', selected);
        button.setAttribute('aria-pressed', selected ? 'true' : 'false');
    });
    card.hidden = false;
    card.innerHTML = `
        <div class="employee-detail-vale-day-header">
            <strong>Vales de ${String(day).padStart(2, '0')}/${String(month.mes).padStart(2, '0')}/${month.ano}</strong>
            <span>${info.count} lançamento(s) · ${escHtml(formatDetailMoney(info.total))}</span>
        </div>
        ${info.items.map(item => `
            <article class="employee-detail-vale-entry">
                <div>
                    <strong>${escHtml(item.detalhe || 'Vale sem descrição')}</strong>
                    <small>Recebido em ${escHtml(item.data_label || '-')}</small>
                </div>
                <div class="employee-detail-vale-entry-value">
                    <strong>${escHtml(item.valor || formatDetailMoney(item.valor_num))}</strong>
                    <span>Desconto em ${escHtml(item.desconto_label || '-')}</span>
                </div>
            </article>
        `).join('')}
    `;
    card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function updateDetailModeControls() {
    const mode = document.getElementById('employee-detail-mode');
    const isVales = detailKind === 'vales';
    mode.classList.toggle('is-visible', isVales);
    mode.querySelectorAll('[data-detail-mode]').forEach(button => {
        button.classList.toggle('active', isVales && button.dataset.detailMode === detailMode);
    });
}

function renderValeList(data) {
    const months = getValeMonthsFor(data);
    const month = getSelectedValeMonth(months);
    const list = document.getElementById('employee-detail-list');
    list.replaceChildren();
    list.classList.remove('is-calendar');
    updateValeSummary(data, month);
    updateValePager(months, month);

    const items = month ? month.allItems : [];
    if (!items.length) {
        const empty = document.createElement('div');
        empty.className = 'employee-detail-empty';
        empty.textContent = data.vazio || 'Nenhum vale neste mês.';
        list.appendChild(empty);
        return;
    }
    items.forEach(item => list.appendChild(createDetailItem(item)));
}

function renderEmployeeDetails() {
    const data = EMPLOYEE_CARD_DETAILS[detailKind] || {itens: []};
    document.getElementById('employee-detail-title').textContent = data.titulo || 'Detalhes';
    updateDetailModeControls();

    if (detailKind === 'vales') {
        if (detailMode === 'calendar') renderValeCalendar(data);
        else renderValeList(data);
        return;
    }

    const items = data.itens || [];
    const pages = Math.max(1, Math.ceil(items.length / DETAIL_PAGE_SIZE));
    detailPage = Math.min(Math.max(0, detailPage), pages - 1);
    document.getElementById('employee-detail-summary-label').textContent = data.summary_label || 'Total do mês';
    document.getElementById('employee-detail-summary').textContent = data.resumo || '0';
    const list = document.getElementById('employee-detail-list');
    list.replaceChildren();
    list.classList.remove('is-calendar');

    const current = items.slice(detailPage * DETAIL_PAGE_SIZE, (detailPage + 1) * DETAIL_PAGE_SIZE);
    if (!current.length) {
        const empty = document.createElement('div');
        empty.className = 'employee-detail-empty';
        empty.textContent = data.vazio || 'Nenhum registro.';
        list.appendChild(empty);
    } else {
        current.forEach(item => list.appendChild(createDetailItem(item)));
    }
    document.getElementById('employee-detail-page').textContent = `${detailPage + 1} / ${pages}`;
    document.getElementById('employee-detail-prev').disabled = detailPage === 0;
    document.getElementById('employee-detail-next').disabled = detailPage >= pages - 1;
}

function openEmployeeDetails(kind) {
    detailKind = kind;
    detailPage = 0;
    detailCalendarPage = 0;
    detailMode = kind === 'vales' ? 'calendar' : 'list';
    if (kind === 'vales') {
        // Abre no mes do resumo; as setas permitem ver os demais meses.
        const data = EMPLOYEE_CARD_DETAILS.vales || {};
        const reference = getValeReference(data);
        const months = getValeMonthsFor(data);
        const index = months.findIndex(
            month => reference && month.mes === reference.mes && month.ano === reference.ano
        );
        detailCalendarPage = index >= 0 ? index : 0;
    }
    renderEmployeeDetails();
    document.getElementById('employee-detail-overlay').classList.add('open');
    document.getElementById('employee-detail-close').focus();
}

function closeEmployeeDetails() {
    document.getElementById('employee-detail-overlay').classList.remove('open');
}

document.querySelectorAll('[data-detail-card]').forEach(button => {
    button.addEventListener('click', () => openEmployeeDetails(button.dataset.detailCard));
});
document.querySelectorAll('[data-detail-mode]').forEach(button => {
    button.addEventListener('click', () => {
        detailMode = button.dataset.detailMode;
        detailPage = 0;
        // Mantem o mes escolhido ao alternar entre Calendario e Lista.
        renderEmployeeDetails();
    });
});
document.getElementById('employee-detail-close').addEventListener('click', closeEmployeeDetails);
document.getElementById('employee-detail-prev').addEventListener('click', () => {
    // Em vales as setas mudam o MES (nos dois modos); nos demais cards, a pagina.
    if (detailKind === 'vales') detailCalendarPage -= 1;
    else detailPage -= 1;
    renderEmployeeDetails();
});
document.getElementById('employee-detail-next').addEventListener('click', () => {
    if (detailKind === 'vales') detailCalendarPage += 1;
    else detailPage += 1;
    renderEmployeeDetails();
});
document.getElementById('employee-detail-overlay').addEventListener('click', event => {
    if (event.target.id === 'employee-detail-overlay') closeEmployeeDetails();
});
document.addEventListener('keydown', event => {
    if (event.key === 'Escape') closeEmployeeDetails();
});
