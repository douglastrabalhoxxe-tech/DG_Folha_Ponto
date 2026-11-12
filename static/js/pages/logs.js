// Estado global
let currentPage = 0;
let currentLimit = 100;
let totalRecords = 0;
let renderedLogs = [];

const eventTypeIcons = {
    'AUTH': 'bi-shield-lock',
    'CREATE': 'bi-plus-circle',
    'READ': 'bi-eye',
    'UPDATE': 'bi-pencil-square',
    'DELETE': 'bi-trash',
    'ERROR': 'bi-exclamation-triangle',
    'EXPORT': 'bi-box-arrow-up',
    'CONFIG': 'bi-gear',
};

const statusBadges = {
    'success': '<span class="badge bg-success"><i class="bi bi-check-circle me-1"></i>Sucesso</span>',
    'failure': '<span class="badge bg-danger"><i class="bi bi-x-circle me-1"></i>Falha</span>',
    'warning': '<span class="badge bg-warning text-dark"><i class="bi bi-exclamation-triangle me-1"></i>Aviso</span>',
};

async function loadLogs() {
    currentPage = 0;
    fetchLogs();
}

async function fetchLogs() {
    const username = document.getElementById('filterUsername').value;
    const eventType = document.getElementById('filterEventType').value;
    const status = document.getElementById('filterStatus').value;
    currentLimit = parseInt(document.getElementById('filterLimit').value);

    const params = new URLSearchParams();
    params.append('limit', currentLimit);
    params.append('offset', currentPage * currentLimit);
    if (username) params.append('username', username);
    if (eventType) params.append('event_type', eventType);
    if (status) params.append('status', status);

    try {
        const response = await fetch(`/api/v1/logs?${params}`);
        const payload = await response.json();
        const data = {
            logs: payload.data || [],
            total: payload.meta?.total || 0,
            limit: payload.meta?.limit || 100,
            offset: payload.meta?.offset || 0,
            has_more: payload.meta?.has_more || false
        };

        if (!response.ok) {
            showToast(`Erro ao carregar logs: ${payload.error?.message || 'falha inesperada'}`, 'error');
            return;
        }

        totalRecords = data.total;
        renderLogs(data.logs);
        updatePagination(data);
        loadStats();

    } catch (error) {
        console.error('Erro:', error);
        showToast('Erro ao carregar logs.', 'error');
    }
}

function renderLogs(logs) {
    const tbody = document.getElementById('logsBody');

    if (logs.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="7">${appEmptyState('Nenhum log encontrado', 'Revise os filtros ou aumente o limite de registros.', 'bi-search')}</td>
            </tr>
        `;
        return;
    }

    renderedLogs = logs;
    tbody.innerHTML = logs.map((log, index) => {
        const timestamp = new Date(log.timestamp).toLocaleString('pt-BR');
        const icon = eventTypeIcons[log.event_type] || 'bi-dot';
        const badge = statusBadges[log.status] || '';

        return `
            <tr>
                <td data-label="Data/Hora"><small class="text-muted">${escHtml(timestamp)}</small></td>
                <td class="app-card-title" data-label="Usuário"><strong>${escHtml(log.username)}</strong></td>
                <td data-label="Tipo"><span class="badge text-bg-light border"><i class="bi ${icon} me-1"></i>${escHtml(log.event_type)}</span></td>
                <td data-label="Recurso"><code class="text-muted">${escHtml(log.resource)}</code></td>
                <td data-label="Ação"><code class="small">${escHtml(log.action)}</code></td>
                <td data-label="Status">${badge}</td>
                <td class="app-card-actions" data-label="Detalhe">
                    <button class="btn btn-sm btn-outline-primary btn-icon-only"
                            data-app-event="click" data-app-action="showDetailsByIndex" data-app-args="[${index}]"
                            title="Ver detalhes">
                        <i class="bi bi-eye"></i>
                    </button>
                </td>
            </tr>
        `;
    }).join('');
}

function parseDetails(details) {
    if (!details) return {};
    if (typeof details !== 'string') return details;
    try {
        return JSON.parse(details);
    } catch (error) {
        return { texto: details };
    }
}

function showDetailsByIndex(index) {
    const log = renderedLogs[index];
    if (!log) return;
    const detailsBody = document.getElementById('detailsBody');

    const details = parseDetails(log.details);
    const timestamp = new Date(log.timestamp).toLocaleString('pt-BR');

    detailsBody.innerHTML = `
        <div class="row mb-3">
            <div class="col-md-6">
                <p><strong>Usuário:</strong> ${escHtml(log.username)}</p>
                <p><strong>Tipo:</strong> ${escHtml(log.event_type)}</p>
                <p><strong>Recurso:</strong> ${escHtml(log.resource)}</p>
            </div>
            <div class="col-md-6">
                <p><strong>Ação:</strong> ${escHtml(log.action)}</p>
                <p><strong>Status:</strong> ${escHtml(log.status)}</p>
                <p><strong>Data/Hora:</strong> ${escHtml(timestamp)}</p>
            </div>
        </div>

        <hr/>

        <h6>Detalhes:</h6>
        <pre class="bg-light p-3 rounded">${escHtml(JSON.stringify(details, null, 2))}</pre>

        ${log.error ? `<div class="alert alert-danger"><strong>Erro:</strong> ${escHtml(log.error)}</div>` : ''}
    `;

    new bootstrap.Modal(document.getElementById('detailsModal')).show();
}

function updatePagination(data) {
    const totalPages = Math.ceil(data.total / currentLimit);
    const currentDisplayPage = currentPage + 1;

    document.getElementById('paginationInfo').textContent =
        `Página ${currentDisplayPage} de ${totalPages || 1} (${data.total} registros)`;

    document.getElementById('btnPrev').disabled = currentPage === 0;
    document.getElementById('btnNext').disabled = !data.has_more;
}

function previousPage() {
    if (currentPage > 0) {
        currentPage--;
        fetchLogs();
    }
}

function nextPage() {
    currentPage++;
    fetchLogs();
}

async function loadStats() {
    try {
        const response = await fetch('/api/v1/logs/estatisticas');
        const payload = await response.json();
        const data = payload.data || {};

        if (response.ok) {
            document.getElementById('statTotal').textContent = data.total_events;
            document.getElementById('statErrors').textContent = data.recent_errors;
            document.getElementById('statUsers').innerHTML =
                data.top_users.map(u => `<span class="badge bg-secondary me-2">${escHtml(u)}</span>`).join('');
            document.getElementById('statsRow').hidden = false;
        }
    } catch (error) {
        console.error('Erro ao carregar stats:', error);
    }
}

function exportLogs() {
    const username = document.getElementById('filterUsername').value;
    const eventType = document.getElementById('filterEventType').value;

    let url = '/api/v1/logs/exportacao.csv';
    const params = [];
    if (username) params.push(`username=${encodeURIComponent(username)}`);
    if (eventType) params.push(`event_type=${encodeURIComponent(eventType)}`);

    if (params.length > 0) {
        url += '?' + params.join('&');
    }

    window.location.href = url;
}

// Carregar logs ao abrir página
document.addEventListener('DOMContentLoaded', () => {
    loadLogs();

    // Auto-refresh a cada 30 segundos
    setInterval(() => {
        if (document.hidden === false) {
            fetchLogs();
        }
    }, 30000);
});

// Permitir buscar com Enter
document.getElementById('filterUsername')?.addEventListener('keypress', (e) => {
    if (e.key === 'Enter') loadLogs();
});
