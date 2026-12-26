let chartDia = null;
let dashboardChartObserver = null;
let pendingDashboardChartData = [];

function fmtBrl(v) {
    return 'R$ ' + v.toLocaleString('pt-BR', {minimumFractionDigits:2, maximumFractionDigits:2});
}
function fmtH(v) {
    const h = Math.floor(v), m = Math.round((v - h) * 60);
    return String(h).padStart(2,'0') + 'h' + String(m).padStart(2,'0') + 'm';
}

function showDashboardSkeleton() {
    const tbody = document.getElementById('tbody-resumo');
    if (tbody) {
        tbody.innerHTML = `<tr><td colspan="6">
            <div class="app-skeleton p-2">
                <div class="app-skeleton-card"><div class="app-skeleton-line lg"></div><div class="app-skeleton-line"></div></div>
                <div class="app-skeleton-card"><div class="app-skeleton-line lg"></div><div class="app-skeleton-line"></div></div>
            </div>
        </td></tr>`;
    }
    const sk = document.getElementById('chart-dia-skeleton');
    const canvas = document.getElementById('chart-dia');
    if (sk) sk.hidden = false;
    if (canvas) canvas.hidden = true;
}

let dashLiveTimer = null;
const DASH_LIVE_REFRESH_MS = 20000;
const MESES_NOME_CURTO = ['', 'Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez'];

function formatDashLiveClock(value) {
    const raw = String(value || '');
    const match = raw.match(/(\d{2}:\d{2})(?::\d{2})?/);
    return match ? match[1] : (raw || '-');
}

function dashLiveStatusBadge(value) {
    const raw = String(value || '-').toLowerCase();
    let tone = 'secondary';
    if (['aplicado', 'aprovado', 'aprovada', 'ok'].includes(raw)) tone = 'success';
    else if (['pendente', 'pendente_aprovacao', 'horario_suspeito'].includes(raw)) tone = 'warning';
    else if (['erro', 'rejeitada', 'rejeitado'].includes(raw)) tone = 'danger';
    return `<span class="badge text-bg-${tone}">${escHtml(value || '-')}</span>`;
}

function renderDashQuemBateuHoje(payload) {
    const grid = document.getElementById('dash-live-grid');
    const badge = document.getElementById('dash-live-count');
    const updated = document.getElementById('dash-live-updated');
    const section = document.getElementById('dash-quem-bateu-hoje');
    if (!grid || !section) return;

    const pessoas = payload.pessoas || [];
    const totalPessoas = payload.total_pessoas ?? pessoas.length;
    const totalBatidas = payload.total_batidas ?? 0;
    if (badge) badge.textContent = String(totalPessoas);
    if (updated) {
        const agora = new Date();
        updated.textContent = `Atualizado às ${agora.toLocaleTimeString('pt-BR', {
            hour: '2-digit', minute: '2-digit', second: '2-digit'
        })} · ${totalBatidas} batida(s)`;
    }
    if (!pessoas.length) {
        grid.innerHTML = '<div class="dash-live-empty">Ninguém bateu ponto ainda hoje.</div>';
        return;
    }
    grid.innerHTML = pessoas.map(item => {
        const horarios = Array.isArray(item.horarios_batidas) && item.horarios_batidas.length
            ? item.horarios_batidas
            : [item.ultima_data_hora_local];
        const horariosHtml = horarios
            .map(horario => escHtml(formatDashLiveClock(horario)))
            .join(' · ');
        const suspeito = Number(item.ultimo_horario_suspeito || 0) === 1
            || String(item.ultimo_status_revisao || '').toLowerCase() === 'horario_suspeito';
        const badgeSuspeito = suspeito
            ? '<span class="badge text-bg-warning ms-1">suspeito</span>'
            : '';
        return `
        <article class="dash-live-card">
            <strong>${escHtml(item.funcionario_nome || 'Não identificado')}${badgeSuspeito}</strong>
            <div class="meta">${escHtml(item.funcionario_cargo || 'Sem cargo')} · ${escHtml(item.ultimo_dispositivo || '-')}</div>
            <div class="time">
                <i class="bi bi-clock me-1"></i>${horariosHtml}
                <span class="meta"> · ${Number(item.qtd_batidas || 1)}x</span>
            </div>
            <div class="meta">${dashLiveStatusBadge(item.ultimo_status_aplicacao || item.ultimo_validacao_status || '-')}</div>
        </article>`;
    }).join('');
}

async function loadDashQuemBateuHoje(silent) {
    const grid = document.getElementById('dash-live-grid');
    try {
        const r = await fetch('/api/v1/dispositivos/batidas/hoje?limit=200');
        if (r.status === 403) {
            const section = document.getElementById('dash-quem-bateu-hoje');
            if (section) section.classList.add('d-none');
            return;
        }
        const envelope = await appReadJson(r);
        const payload = envelope.data || {};
        renderDashQuemBateuHoje(payload || {});
    } catch (error) {
        if (grid && !silent) {
            grid.innerHTML = `<div class="dash-live-empty text-danger">${escHtml(error.message || 'Falha ao carregar')}</div>`;
        }
    }
}

function ensureDashLiveRefresh() {
    if (dashLiveTimer) return;
    dashLiveTimer = setInterval(() => {
        loadDashQuemBateuHoje(true).catch(() => {});
    }, DASH_LIVE_REFRESH_MS);
}

function climaToneCiencia(pct) {
    if (pct == null || pct === '') return '';
    const n = Number(pct);
    if (Number.isNaN(n)) return '';
    if (n >= 90) return 'is-ok';
    if (n >= 60) return 'is-warn';
    return 'is-danger';
}

function climaToneCount(n, warnAt = 1, dangerAt = 5) {
    const v = Number(n || 0);
    if (v >= dangerAt) return 'is-danger';
    if (v >= warnAt) return 'is-warn';
    return 'is-ok';
}

function climaKpiLink({href, tone = '', label, value, sub}) {
    return `
        <a class="dash-clima-kpi dash-clima-kpi-link ${tone}" href="${escAttr(href)}">
            <span class="lbl">${escHtml(label)}</span>
            <span class="val">${escHtml(value)}</span>
            <span class="sub">${escHtml(sub)}</span>
        </a>`;
}

function renderDashClimaMes(data, mes, ano) {
    const grid = document.getElementById('dash-clima-grid');
    const periodo = document.getElementById('dash-clima-periodo');
    const detalhe = document.getElementById('dash-clima-detalhe');
    const atalho = document.getElementById('dash-clima-shortcut');
    if (!grid) return;

    const c = data.ciencia || {};
    const p = data.ponto || {};
    const bh = data.banco_horas || {};
    const pct = c.percentual_aceito;
    const pctLabel = pct == null || pct === '' ? '—' : `${pct}%`;
    const contest = Number(data.contestacoes_abertas || 0);
    const pendCiencia = Number(c.pendentes || 0);
    const pendPonto = Number(p.funcionarios_com_pendencia || 0);
    const mesNome = MESES_NOME_CURTO[Number(mes)] || mes;
    const periodoQuery = `mes=${encodeURIComponent(mes)}&ano=${encodeURIComponent(ano)}`;

    if (periodo) periodo.textContent = `${mesNome}/${ano}`;
    const href = `/dashboard/clima-mes?${periodoQuery}`;
    if (detalhe) detalhe.href = href;
    if (atalho) atalho.href = href;

    grid.innerHTML = [
        climaKpiLink({
            href: `/aceites-eletronicos?${periodoQuery}`,
            tone: climaToneCiencia(pct),
            label: 'Ciência',
            value: pctLabel,
            sub: `${Number(c.assinados || 0)}/${Number(c.obrigatorios || 0)} aceitos`,
        }),
        climaKpiLink({
            href: `/aceites-eletronicos?${periodoQuery}&status=pendente`,
            tone: climaToneCount(pendCiencia, 1, 3),
            label: 'Pend. ciência',
            value: String(pendCiencia),
            sub: `sem bio: ${Number(c.sem_biometria || 0)}`,
        }),
        climaKpiLink({
            href: `/ponto/pendencias?${periodoQuery}`,
            tone: climaToneCount(pendPonto, 1, 5),
            label: 'Pend. ponto',
            value: String(pendPonto),
            sub: 'funcionários',
        }),
        climaKpiLink({
            href: `/relatorios/fechamento?${periodoQuery}#fechamento-pendencias`,
            tone: climaToneCount(contest, 1, 3),
            label: 'Contestações',
            value: String(contest),
            sub: 'abertas',
        }),
        climaKpiLink({
            href: `/ponto?${periodoQuery}`,
            label: 'Extras 50%',
            value: p.extras_50_fmt || '00:00',
            sub: `100%: ${p.extras_100_fmt || '00:00'}`,
        }),
        climaKpiLink({
            href: `${href}#indicadores-banco-horas`,
            tone: Number(bh.minutos_a_vencer_30d || 0) > 0 ? 'is-warn' : 'is-ok',
            label: 'BH a vencer',
            value: bh.a_vencer_30d_fmt || '00:00',
            sub: `${Number(bh.funcionarios_com_credito_a_vencer_30d || 0)} func. · 30d`,
        }),
    ].join('');
}

async function loadDashClimaMes() {
    const mes = document.getElementById('sel-mes')?.value || (new Date().getMonth() + 1);
    const ano = document.getElementById('inp-ano')?.value || new Date().getFullYear();
    const grid = document.getElementById('dash-clima-grid');
    try {
        const r = await fetch(`/api/v1/dashboard/month-climate?mes=${encodeURIComponent(mes)}&ano=${encodeURIComponent(ano)}`);
        if (r.status === 403) {
            const section = document.getElementById('dash-clima-mes');
            if (section) section.classList.add('d-none');
            return;
        }
        if (!r.ok) {
            const data = await r.json().catch(() => ({}));
            throw new Error(data.error?.message || `Erro ${r.status}`);
        }
        const data = (await r.json()).data;
        renderDashClimaMes(data || {}, mes, ano);
    } catch (error) {
        if (grid) {
            grid.innerHTML = `<div class="dash-clima-kpi is-danger full-grid-row">
                <span class="lbl">Indicadores do mês</span>
                <span class="val text-size-13">${escHtml(error.message || 'Falha ao carregar')}</span>
            </div>`;
        }
    }
}

(function init() {
    const t = new Date();
    document.getElementById('sel-mes').value = t.getMonth() + 1;
    document.getElementById('inp-ano').value = t.getFullYear();
    load();
    loadSystemHealth();
    loadDashClimaMes();
    loadDashQuemBateuHoje().then(ensureDashLiveRefresh);
})();

document.getElementById('btn-carregar').addEventListener('click', () => {
    load();
    loadDashClimaMes();
    loadDashQuemBateuHoje();
});
const dashLiveRefreshBtn = document.getElementById('dash-live-refresh');
if (dashLiveRefreshBtn) {
    dashLiveRefreshBtn.addEventListener('click', () => loadDashQuemBateuHoje());
}

async function load() {
    const mes = document.getElementById('sel-mes').value;
    const ano = document.getElementById('inp-ano').value;
    showDashboardSkeleton();
    const r = await appFetch(`/api/v1/dashboard?mes=${mes}&ano=${ano}`);
    if (!r || !r.ok) {
        document.getElementById('tbody-resumo').innerHTML =
            `<tr><td colspan="6">${appEmptyState('Não foi possível carregar o dashboard', 'Verifique a conexão e tente de novo.', 'bi-wifi-off')}</td></tr>`;
        return;
    }
    const d = (await r.json()).data || {};

    // Cards
    document.getElementById('card-horas').textContent  = fmtH(d.totais.total_horas);
    document.getElementById('card-pagar').textContent  = fmtBrl(d.totais.total_pagar);
    document.getElementById('card-vales').textContent  = fmtBrl(d.totais.total_vales);
    document.getElementById('card-ativos').textContent = d.totais.ativos;
    renderExecutiveSummary(d);

    renderPedidosPendentes(d.pedidos_pendentes);
    renderAlertasPonto(d.alertas_ponto_incompleto || []);
    renderAlertasBatidasExternas(d.alertas_batidas_externas || []);

    // Table
    const tbody = document.getElementById('tbody-resumo');
    if (d.resumo.length === 0) {
        tbody.innerHTML = `<tr><td colspan="6">${appEmptyState('Nenhum dado neste período', 'Ajuste o mês ou selecione outro ano para consultar a operação.', 'bi-calendar-x')}</td></tr>`;
    } else {
        tbody.innerHTML = d.resumo.map(r => `<tr>
            <td class="app-card-title" data-label="Funcionário"><a href="/perfil/${Number(r.id) || 0}" class="text-decoration-none fw-semibold" title="Ver perfil do funcionário">${escHtml(r.nome)}</a></td>
            <td class="text-end" data-label="Horas">${fmtH(r.total_horas)}</td>
            <td class="text-end" data-label="Valor/h">${fmtBrl(r.valor_hora)}</td>
            <td class="text-end" data-label="Bruto">${fmtBrl(r.valor_bruto)}</td>
            <td class="text-end text-danger" data-label="Vales">${fmtBrl(r.total_vales)}</td>
            <td class="text-end fw-bold text-success" data-label="Final">${fmtBrl(r.valor_final)}</td>
        </tr>`).join('');
    }

    // Chart - dias: baixa Chart.js apenas quando o card entra no viewport.
    scheduleDashboardChart(d.horas_dia || []);

    // Calendário
    renderCalendario(d.horas_dia, mes, ano);
}

function scheduleDashboardChart(horasDia) {
    pendingDashboardChartData = horasDia;
    const card = document.getElementById('chart-dia-card');
    if (!card || typeof IntersectionObserver === 'undefined') {
        renderDashboardChart(pendingDashboardChartData);
        return;
    }
    if (dashboardChartObserver) dashboardChartObserver.disconnect();
    dashboardChartObserver = new IntersectionObserver(entries => {
        if (!entries.some(entry => entry.isIntersecting)) return;
        dashboardChartObserver.disconnect();
        dashboardChartObserver = null;
        renderDashboardChart(pendingDashboardChartData);
    }, {rootMargin: '160px 0px'});
    dashboardChartObserver.observe(card);
}

async function renderDashboardChart(horasDia) {
    const sk = document.getElementById('chart-dia-skeleton');
    const canvas = document.getElementById('chart-dia');
    const labelsD = horasDia.map(x => x.data.slice(8));
    const dataD   = horasDia.map(x => parseFloat(Number(x.total_horas).toFixed(2)));

    const ChartLib = await loadChartJs();
    if (!ChartLib || !canvas) {
        if (sk) sk.innerHTML = '<div class="text-muted small">Gráfico indisponível.</div>';
        return;
    }

    const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
    const lightBarColors = dataD.map(() => '#0f62fe');
    const lightBarHoverColors = dataD.map(() => '#0043ce');
    if (chartDia) chartDia.destroy();
    if (sk) sk.hidden = true;
    canvas.hidden = false;
    chartDia = new ChartLib(canvas, {
        type: 'bar',
        data: {
            labels: labelsD,
            datasets: [{
                label: 'Horas',
                data: dataD,
                backgroundColor: isDark ? '#ffffff' : lightBarColors,
                hoverBackgroundColor: isDark ? '#e4e4e7' : lightBarHoverColors,
                borderColor: isDark ? '#ffffff' : '#0043ce',
                borderWidth: 1,
                borderRadius: 4,
            }]
        },
        options: {
            responsive: true,
            plugins: { legend: { display: false } },
            scales: {
                x: {
                    grid: { color: isDark ? 'rgba(255,255,255,0.08)' : 'rgba(22,22,22,0.08)' },
                    ticks: { color: isDark ? '#d4d4d8' : '#525252' }
                },
                y: {
                    beginAtZero: true,
                    grid: { color: isDark ? 'rgba(255,255,255,0.10)' : 'rgba(22,22,22,0.12)' },
                    ticks: { color: isDark ? '#d4d4d8' : '#525252' }
                }
            }
        }
    });
}

function renderExecutiveSummary(d) {
    const executivo = d.executivo || {};
    const alertas = Number(executivo.alertas_abertos || 0);
    const pendencias = Number(executivo.pendencias_ponto || 0);
    document.getElementById('exec-alertas').textContent = alertas;
    document.getElementById('exec-pendencias').textContent = pendencias;
    document.getElementById('exec-ativos').textContent = d.totais.ativos;

}

async function loadSystemHealth() {
    const chip = document.getElementById('exec-health-chip');
    const label = document.getElementById('exec-health');
    try {
        const response = await fetch('/api/v1/system/health', { silent: true, retries: 0 });
        if (!response) return;
        const data = await response.json();
        const ok = response.ok && data.data?.status === 'ok';
        chip.classList.toggle('status-ok', ok);
        chip.classList.toggle('status-warning', false);
        chip.classList.toggle('status-danger', !ok);
        label.textContent = ok ? 'Saúde OK' : 'Atenção';
    } catch (error) {
        chip.classList.remove('status-ok', 'status-danger');
        chip.classList.add('status-warning');
        label.textContent = 'Indisponível';
    }
}

const ALERTA_PONTO_CIENTE_KEY = 'folhaPonto.alertaPontoCiente';
let alertaPontoAssinatura = '';

// Identifica o conjunto exato de turnos incompletos exibidos (sem nomes).
function assinaturaAlertasPonto(alertas) {
    return alertas
        .map(item => `${item.funcionario_id}:${(item.dias || []).map(dia => `${dia.data}=${(dia.detalhes || []).join('|')}`).join(',')}`)
        .sort()
        .join(';');
}

function alertaPontoCienteSalvo() {
    try {
        return localStorage.getItem(ALERTA_PONTO_CIENTE_KEY) || '';
    } catch (error) {
        return '';
    }
}

function renderAlertasPonto(alertas) {
    const wrap = document.getElementById('ponto-alertas-wrap');
    alertaPontoAssinatura = alertas.length ? assinaturaAlertasPonto(alertas) : '';
    if (!alertas.length || alertaPontoAssinatura === alertaPontoCienteSalvo()) {
        wrap.classList.add('d-none');
        wrap.innerHTML = '';
        return;
    }

    const totalFuncionarios = alertas.length;
    const totalDias = alertas.reduce((acc, item) => acc + Number(item.total_dias || 0), 0);
    const resumo = totalFuncionarios === 1
        ? `${escHtml(alertas[0].nome)} está com erro no ponto em ${Number(alertas[0].total_dias || 0)} dia(s).`
        : `${totalFuncionarios} funcionários estão com erro no ponto em ${totalDias} dia(s).`;

    wrap.classList.remove('d-none');
    wrap.innerHTML = `
        <div class="alert alert-danger border border-danger border-2 shadow-sm mb-0" role="alert">
            <div class="d-flex flex-column flex-lg-row gap-3 justify-content-between align-items-lg-start">
                <div>
                    <div class="d-flex align-items-center gap-2 mb-2">
                        <i class="bi bi-exclamation-octagon-fill fs-1"></i>
                        <div>
                            <div class="fw-bold text-uppercase small">Correção urgente de ponto</div>
                            <div class="fs-4 fw-bold lh-sm">${resumo}</div>
                        </div>
                    </div>
                    <div class="fw-semibold">Favor corrigir o ponto do funcionário. Ao marcar Ciente, o aviso some neste aparelho até surgir um turno incompleto novo; ele some de vez quando os turnos forem corrigidos.</div>
                </div>
                <div class="d-flex gap-2 flex-shrink-0 flex-wrap">
                    <a class="btn btn-danger fw-bold" href="${escAttr(alertas[0].href || '/ponto')}">
                        <i class="bi bi-calendar2-check me-1"></i>Corrigir agora
                    </a>
                    <button type="button" class="btn btn-outline-secondary" onclick="dispensarAlertaPonto()" aria-label="Marcar como ciente">
                        <i class="bi bi-check-circle me-1"></i>Ciente
                    </button>
                </div>
            </div>
            <div class="mt-3">
                ${alertas.slice(0, 6).map(item => `
                    <div class="border-top border-danger-subtle py-2">
                        <div class="d-flex flex-column flex-md-row justify-content-between gap-2">
                            <div>
                                <div class="fw-bold">${escHtml(item.nome)} - ${Number(item.total_dias || 0)} dia(s) com turno incompleto</div>
                                <div class="small">${(item.dias || []).slice(0, 4).map(dia => `<a class="alert-link" href="${escAttr(dia.href || item.href || '/ponto')}">${escHtml(dia.data_fmt)}</a>: ${escHtml((dia.detalhes || []).join(', '))}`).join(' | ')}</div>
                            </div>
                            <a class="btn btn-outline-danger btn-sm fw-semibold align-self-md-center" href="${escAttr(item.href || '/ponto')}">Abrir ponto</a>
                        </div>
                    </div>
                `).join('')}
            </div>
        </div>
    `;
}

// Dispensar alerta de integridade de ponto (botão "Ciente")
// Grava a assinatura dos turnos reconhecidos: o aviso só volta se o conjunto mudar.
function dispensarAlertaPonto() {
    const wrap = document.getElementById('ponto-alertas-wrap');
    if (!wrap) return;
    try {
        localStorage.setItem(ALERTA_PONTO_CIENTE_KEY, alertaPontoAssinatura);
    } catch (error) {
        // Sem armazenamento local: o aviso fica oculto só até o próximo carregamento.
    }
    wrap.classList.add('d-none');
    wrap.innerHTML = '';
}

function renderAlertasBatidasExternas(alertas) {
    const wrap = document.getElementById('mobile-alertas-wrap');
    if (!alertas.length) {
        wrap.classList.add('d-none');
        wrap.innerHTML = '';
        return;
    }

    const total = alertas.length;
    wrap.classList.remove('d-none');
    wrap.innerHTML = `
        <div class="alert alert-warning border border-warning border-2 shadow-sm mb-0" role="alert">
            <div class="d-flex flex-column flex-lg-row gap-3 justify-content-between align-items-lg-start">
                <div>
                    <div class="d-flex align-items-center gap-2 mb-2">
                        <i class="bi bi-phone-vibrate-fill fs-1"></i>
                        <div>
                            <div class="fw-bold text-uppercase small">Aprovação de ponto externo</div>
                            <div class="fs-4 fw-bold lh-sm">${total} batida(s) feita(s) fora do terminal fixo aguardam aprovação.</div>
                        </div>
                    </div>
                    <div class="fw-semibold">Aprove somente registros conferidos. Batidas no telefone fixo da empresa entram direto.</div>
                </div>
                <a class="btn btn-warning fw-bold flex-shrink-0" href="/tablet/piloto?pendentes=1">
                    <i class="bi bi-list-check me-1"></i>Abrir painel
                </a>
            </div>
            <div class="mt-3">
                ${alertas.slice(0, 6).map(item => `
                    <div class="border-top border-warning-subtle py-2">
                        <div class="d-flex flex-column flex-lg-row justify-content-between gap-2">
                            <div>
                                <div class="fw-bold">${escHtml(item.funcionario_nome)} · ${escHtml(item.data_hora_fmt)}</div>
                                <div class="small">Dispositivo: ${escHtml(item.dispositivo_nome)} · Aplicação: ${escHtml(item.status_aplicacao)}</div>
                            </div>
                            <div class="d-flex gap-2 align-self-lg-center">
                                <button class="btn btn-success btn-sm fw-semibold" data-app-event="click" data-app-action="reviewExternalPunch" data-app-args='[${Number(item.id)},"aprovada"]'>Aprovar</button>
                                <button class="btn btn-outline-danger btn-sm fw-semibold" data-app-event="click" data-app-action="reviewExternalPunch" data-app-args='[${Number(item.id)},"rejeitada"]'>Rejeitar</button>
                            </div>
                        </div>
                    </div>
                `).join('')}
            </div>
        </div>
    `;
}

async function reviewExternalPunch(id, status) {
    if (status === 'aprovada' && !await showConfirm(
        'Confirmar a aprovação desta batida externa? Ela será aplicada ao registro oficial e ficará vinculada ao seu usuário.'
    )) return;
    const observacao = status === 'rejeitada'
        ? await showPrompt('Motivo da rejeição:', 'Rejeitada pelo administrador na tela inicial.')
        : 'Aprovada pelo administrador na tela inicial.';
    if (observacao === null) return;
    const response = await fetch(`/api/v1/dispositivos/batidas/${encodeURIComponent(id)}/revisao`, {
        method: 'PATCH',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: JSON.stringify({
            status_revisao: status,
            motivo_rejeicao: status === 'rejeitada' ? observacao : '',
            observacao
        })
    });
    try {
        await appReadJson(response);
    } catch (error) {
        showToast(error.message || 'Erro ao revisar batida externa.', 'error');
        return;
    }
    showToast(status === 'rejeitada' ? 'Batida externa rejeitada.' : 'Batida externa aprovada.');
    await load();
}

function escAttr(value) {
    return String(value || '')
        .replace(/&/g, '&amp;')
        .replace(/"/g, '&quot;')
        .replace(/</g, '&lt;');
}

// Atualiza a cor do gráfico automaticamente se o usuário trocar entre Claro/Escuro
const observer = new MutationObserver(() => {
    if (chartDia) renderDashboardChart(pendingDashboardChartData);
});
observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });

function renderCalendario(horasDia, mes, ano) {
    const diasSemana = ['Dom', 'Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb'];
    const primeiroDia = new Date(ano, mes - 1, 1);
    const ultimoDia = new Date(ano, mes, 0);
    const diaInicio = primeiroDia.getDay();
    const totalDias = ultimoDia.getDate();

    // Mapa de horas por dia
    const horasMap = {};
    horasDia.forEach(h => {
        const dia = parseInt(h.data.slice(8));
        horasMap[dia] = h.total_horas;
    });

    let html = '<div class="calendar-grid">';

    // Cabeçalho dos dias da semana
    diasSemana.forEach(ds => {
        html += `<div class="calendar-header-cell">${ds}</div>`;
    });

    // Células vazias antes do primeiro dia
    for (let i = 0; i < diaInicio; i++) {
        html += '<div class="calendar-day-card"></div>';
    }

    // Dias do mês
    for (let dia = 1; dia <= totalDias; dia++) {
        const dataStr = `${ano}-${String(mes).padStart(2,'0')}-${String(dia).padStart(2,'0')}`;
        const dt = new Date(ano, mes - 1, dia);
        const isWeekend = dt.getDay() === 0 || dt.getDay() === 6;
        const horas = horasMap[dia] || 0;

        let cardClass = 'calendar-day-card';
        if (isWeekend) {
            cardClass += ' weekend';
        } else if (horas > 0) {
            cardClass += ' recorded';
        } else {
            cardClass += ' missing';
        }

        html += `
            <div class="${cardClass}">
                <div class="calendar-day-number">${dia}</div>
                ${horas > 0 ? `<div class="calendar-day-hours">${horas.toFixed(1)}h</div>` : ''}
            </div>
        `;
    }

    html += '</div>';
    document.getElementById('calendario-grid').innerHTML = html;
}

const PEDIDO_TIPOS = {
    esquecimento: 'Esqueceu de bater', ajuste_saude: 'Ajuste por saúde', atestado: 'Atestado médico',
    falta_justificada: 'Falta justificada', abono: 'Abono', outro: 'Outro',
};
const PEDIDO_CAMPOS = {
    entrada1: 'Entrada 1', saida1: 'Saída 1', entrada2: 'Entrada 2',
    saida2: 'Saída 2', entrada3: 'Entrada 3', saida3: 'Saída 3',
};

function renderPedidosPendentes(pedidos) {
    const wrap = document.getElementById('pedidos-wrap');
    const lista = pedidos?.justificativas || [];
    const outros = [
        [pedidos?.ferias || 0, 'pedido(s) de férias', '/rh/ferias'],
        [pedidos?.documentos || 0, 'documento(s) para conferir', '/rh/documentos'],
    ].filter(([total]) => total);
    const total = lista.length + outros.reduce((soma, [quantos]) => soma + quantos, 0);
    wrap.classList.toggle('d-none', !total);
    if (!total) { wrap.innerHTML = ''; return; }

    const itens = lista.map(p => {
        const horarios = Object.entries(PEDIDO_CAMPOS)
            .filter(([campo]) => p.horarios?.[campo])
            .map(([campo, rotulo]) => `${rotulo} ${p.horarios[campo]}`).join(' · ');
        const anexo = p.tem_anexo
            ? `<a href="/api/v1/analytics/justifications/${Number(p.id)}/attachment" target="_blank" rel="noopener">Ver anexo</a>`
            : '';
        return `<div class="border-top py-2">
            <div class="fw-bold">${escHtml(p.nome)} · ${escHtml(String(p.data || '').split('-').reverse().join('/'))}</div>
            <div class="small">${escHtml(PEDIDO_TIPOS[p.tipo] || p.tipo)}: ${escHtml(p.descricao || '')}</div>
            ${horarios ? `<div class="small fw-semibold">${escHtml(horarios)}</div>` : ''}
            <div class="small">${anexo}</div>
            <div class="d-flex gap-2 mt-2">
                <button type="button" class="btn btn-success btn-sm" data-app-event="click" data-app-action="decidirPedido" data-app-args='[${Number(p.id)},"aprovado"]'>Aprovar</button>
                <button type="button" class="btn btn-outline-danger btn-sm" data-app-event="click" data-app-action="decidirPedido" data-app-args='[${Number(p.id)},"recusado"]'>Recusar</button>
            </div>
        </div>`;
    }).join('');

    wrap.innerHTML = `<div class="card border-warning border-2 shadow-sm">
        <div class="card-body">
            <h2 class="h5 mb-2"><i class="bi bi-hourglass-split me-1"></i>${total} pedido(s) esperando você</h2>
            ${itens}
            ${outros.map(([quantos, rotulo, href]) => `<div class="border-top py-2"><a class="btn btn-outline-secondary btn-sm" href="${href}">${quantos} ${rotulo}</a></div>`).join('')}
        </div>
    </div>`;
}

async function decidirPedido(id, status) {
    const acao = status === 'aprovado' ? 'aprovar' : 'recusar';
    if (!await showConfirm(`Deseja ${acao} este pedido?`, 'Pedido do funcionário')) return;
    const response = await fetch(`/api/v1/analytics/justifications/${id}`, {
        method: 'PATCH',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: JSON.stringify({status}),
    });
    const data = await response.json().catch(() => ({}));
    showToast(response.ok ? 'Pedido respondido.' : (data.error?.message || 'Não foi possível responder.'), response.ok ? 'success' : 'error');
    if (response.ok) load();
}
