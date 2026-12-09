const __page_context_tablet_piloto_admin__context1 = JSON.parse(document.getElementById('js-context-tablet_piloto_admin-1').dataset.values);
const __context_value_tablet_piloto_admin__context1 = (index) => __page_context_tablet_piloto_admin__context1[index];

// 0 = hoje (dias=1), 1 = 3 dias, 2 = histórico completo
let mobileHistoryMode = 0;
let filtroDataBatidas = '';
let filtroFuncionarioBatidas = '';
let showPendingPunches = new URLSearchParams(window.location.search).get('pendentes') === '1';
let deviceCache = [];
let apkReleaseCache = null;
let liveRefreshTimer = null;
let liveEventRefreshTimer = null;
const LIVE_REFRESH_MS = 2 * 60 * 1000;
const LIVE_EVENT_DEBOUNCE_MS = 600;
const PILOTO_FETCH_TIMEOUT_MS = 10000;
const PILOTO_FETCH_CONCURRENCY = 3;
const PILOTO_SECTIONS = new Set(['resumo', 'funcionarios', 'biometria', 'dispositivos', 'batidas', 'apk']);
const EXPECTED_APK_VERSIONS = {
    portal: __context_value_tablet_piloto_admin__context1(0),
    ponto: __context_value_tablet_piloto_admin__context1(1),
};

function appActionAttrs(action, args = []) {
    const safeArgs = JSON.stringify(args)
        .replaceAll('&', '&amp;')
        .replaceAll("'", '&#39;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;');
    return `data-app-event="click" data-app-action="${action}" data-app-args='${safeArgs}'`;
}

function pilotoSectionFromLocation() {
    const hashSection = window.location.hash.slice(1).toLowerCase();
    if (PILOTO_SECTIONS.has(hashSection)) return hashSection;
    return showPendingPunches ? 'batidas' : 'resumo';
}

function setPilotoSection(section, {updateHash = true, focusMenu = false} = {}) {
    const selected = PILOTO_SECTIONS.has(section) ? section : 'resumo';
    document.querySelectorAll('[data-piloto-section]').forEach((element) => {
        element.hidden = element.dataset.pilotoSection !== selected
            || element.dataset.pilotoEmpty === 'true';
    });
    document.querySelectorAll('[data-piloto-menu]').forEach((button) => {
        const active = button.dataset.pilotoMenu === selected;
        button.classList.toggle('active', active);
        button.setAttribute('aria-pressed', active ? 'true' : 'false');
        button.tabIndex = active ? 0 : -1;
        if (active && focusMenu) button.focus();
    });
    if (updateHash) {
        const url = new URL(window.location.href);
        url.hash = selected;
        window.history.replaceState(null, '', url);
    }
}

function initPilotoSubnav() {
    const buttons = [...document.querySelectorAll('[data-piloto-menu]')];
    buttons.forEach((button, index) => {
        button.addEventListener('click', () => setPilotoSection(button.dataset.pilotoMenu));
        button.addEventListener('keydown', (event) => {
            if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
            event.preventDefault();
            let targetIndex = index;
            if (event.key === 'ArrowLeft') targetIndex = (index - 1 + buttons.length) % buttons.length;
            if (event.key === 'ArrowRight') targetIndex = (index + 1) % buttons.length;
            if (event.key === 'Home') targetIndex = 0;
            if (event.key === 'End') targetIndex = buttons.length - 1;
            setPilotoSection(buttons[targetIndex].dataset.pilotoMenu, {focusMenu: true});
        });
    });
    setPilotoSection(pilotoSectionFromLocation(), {updateHash: false});
}

window.addEventListener('hashchange', () => {
    setPilotoSection(pilotoSectionFromLocation(), {updateHash: false});
});

// escHtml: global canônica de core/dom-safe.js (não redeclarar — ratchet).

function showPilotoAlert(message, type = 'success') {
    document.getElementById('piloto-alert').innerHTML = `
        <div class="alert alert-${type} py-2">${escHtml(message)}</div>
    `;
    setTimeout(() => document.getElementById('piloto-alert').innerHTML = '', 5000);
}

async function readJson(response) {
    if (!response) throw new Error('Sem resposta do servidor.');
    const envelope = await response.json().catch(() => ({}));
    if (!response.ok) {
        const error = envelope.error || {};
        const detail = error.message || envelope.message || `Erro ${response.status}`;
        throw new Error(detail);
    }
    return envelope.meta?.api_version === 'v1' ? (envelope.data || {}) : envelope;
}

function statusBadge(status) {
    const value = String(status || '').toLowerCase();
    const cls = value === 'ativo' || value === 'autorizado' || value === 'aprovado' || value === 'aprovada' || value === 'sincronizado' || value === 'atualizado'
        ? 'success'
        : value === 'revogado' || value === 'rejeitado' || value === 'rejeitada'
            ? 'danger'
            : 'warning';
    return `<span class="badge text-bg-${cls}">${escHtml(status || '-')}</span>`;
}

function reviewCell(item) {
    const reviewer = String(item.revisado_por || '').trim();
    const reviewedAt = String(item.revisado_em || '').trim();
    const reviewType = String(item.revisao_tipo || '').trim();
    const detail = reviewer
        ? `${reviewType === 'automatica_kiosque_fixo' ? 'Automática' : 'Por'} ${reviewer}${reviewedAt ? ` · ${reviewedAt}` : ''}`
        : '';
    return `${statusBadge(item.status_revisao)}${detail ? `<div class="small text-muted mt-1">${escHtml(detail)}</div>` : ''}`;
}

function batidaDetailsButtons(item) {
    const fotoUrl = `/api/v1/dispositivos/biometrias/${Number(item.funcionario_id_sistema)}/foto`;
    const lat = Number(item.latitude);
    const lon = Number(item.longitude);
    const temGps = Number.isFinite(lat) && Number.isFinite(lon) && item.localizacao_status === 'obtida';
    const temFotoEvidencia = Number(item.tem_foto_evidencia) === 1;
    const fotoEvidenciaUrl = `/api/v1/dispositivos/batidas/${Number(item.id)}/foto`;
    const btnId = `batida-detail-${Number(item.id)}`;
    const localTexto = temGps
        ? `${escHtml(item.obra_local || 'Local informado')} · ${lat.toFixed(5)}, ${lon.toFixed(5)}`
        : escHtml(String(item.localizacao_status || 'sem localização').replaceAll('_', ' '));
    return `<div class="piloto-actions" id="${btnId}">
        <button type="button" class="btn btn-sm btn-outline-primary" ${appActionAttrs('mostrarFotoBatida', [fotoUrl, btnId])} title="Mostrar foto do funcionário"><i class="bi bi-camera me-1"></i>Foto</button>
        ${temFotoEvidencia ? `<button type="button" class="btn btn-sm btn-outline-success" ${appActionAttrs('mostrarFotoEvidenciaBatida', [fotoEvidenciaUrl, btnId])} title="Mostrar foto capturada na batida offline"><i class="bi bi-person-badge me-1"></i>Foto da batida</button>` : ''}
        <button type="button" class="btn btn-sm btn-outline-info" ${appActionAttrs('mostrarLocalBatida', [localTexto, btnId])} title="Mostrar localização da batida"><i class="bi bi-geo-alt me-1"></i>Local</button>
    </div>`;
}

function _batidaPopover(btnId, html, isImage, imageAlt = 'Foto do funcionário') {
    const container = document.getElementById(btnId);
    if (!container) return;
    const anterior = container.querySelector('.batida-detail-popover');
    if (anterior) { anterior.remove(); return; } // clique novamente fecha
    // Remove popovers de outras linhas para nao acumular
    document.querySelectorAll('.batida-detail-popover').forEach((p) => p.remove());
    const pop = document.createElement('div');
    pop.className = 'batida-detail-popover';
    // Posicionado ACIMA dos botoes: nao intercepta cliques nos controles.
    pop.style.cssText = 'position:absolute;bottom:calc(100% + 4px);right:0;z-index:1000;background:#fff;color:#222;padding:6px;border:1px solid #ccc;border-radius:6px;box-shadow:0 2px 8px rgba(0,0,0,.2);max-width:280px;font-size:.85rem;white-space:normal;';
    if (isImage) {
        const img = document.createElement('img');
        img.src = html;
        img.alt = imageAlt;
        img.style.cssText = 'max-width:180px;max-height:180px;display:block';
        pop.appendChild(img);
    } else {
        pop.style.whiteSpace = 'pre-wrap';
        pop.textContent = html;
    }
    container.style.position = 'relative';
    container.appendChild(pop);
}

function mostrarFotoBatida(fotoUrl, btnId) {
    _batidaPopover(btnId, fotoUrl, true);
}

function mostrarFotoEvidenciaBatida(fotoUrl, btnId) {
    _batidaPopover(btnId, fotoUrl, true, 'Foto capturada na batida');
}

function mostrarLocalBatida(localTexto, btnId) {
    _batidaPopover(btnId, localTexto, false);
}

function locationCell(item) {
    const lat = Number(item.latitude);
    const lon = Number(item.longitude);
    const obra = String(item.obra_local || '').trim();
    const justificativa = String(item.geolocalizacao_justificativa || '').trim();
    const detail = [
        obra ? `<div class="small text-muted">Obra/local: ${escHtml(obra)}</div>` : '',
        justificativa ? `<div class="small text-muted">${escHtml(justificativa)}</div>` : ''
    ].join('');
    if (Number.isFinite(lat) && Number.isFinite(lon) && item.localizacao_status === 'obtida') {
        const accuracy = Number(item.precisao_metros);
        const accuracyLabel = Number.isFinite(accuracy) ? `<div class="small text-muted">Precisão ±${Math.round(accuracy)} m</div>` : '';
        const mapUrl = `https://maps.google.com/maps?q=${encodeURIComponent(lat)},${encodeURIComponent(lon)}&z=18`;
        return `<a href="${mapUrl}" target="_blank" rel="noopener"><i class="bi bi-geo-alt-fill me-1"></i>Abrir mapa</a>${accuracyLabel}${detail}`;
    }
    const status = String(item.localizacao_status || 'nao_informada').replaceAll('_', ' ');
    return `<span class="text-muted">${escHtml(status)}</span>${detail}`;
}

function parseDeviceDate(value) {
    const raw = String(value || '').trim();
    if (!raw) return null;
    const parsed = new Date(raw.replace(' ', 'T'));
    return Number.isNaN(parsed.getTime()) ? null : parsed;
}

function formatPunchDateTime(value) {
    const raw = String(value || '').trim();
    const match = raw.match(/^(\d{4})-(\d{2})-(\d{2})[T\s](\d{2}):(\d{2})(?::(\d{2}))?/);
    if (!match) {
        return { date: raw || '-', time: '-' };
    }
    const [, year, month, day, hour, minute, second = '00'] = match;
    return {
        date: `${day}-${month}-${year.slice(-2)}`,
        time: `${hour}:${minute}:${second}`,
    };
}

function normalizedRemoteSyncStatus(value) {
    return String(value || '')
        .trim()
        .toLowerCase()
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '');
}

function remoteSyncIsActive(syncRemoto) {
    return ['pendente', 'recebido'].includes(normalizedRemoteSyncStatus(syncRemoto?.status));
}

function remoteSyncTimestamp(syncRemoto) {
    const status = normalizedRemoteSyncStatus(syncRemoto?.status);
    if (status === 'pendente') {
        return syncRemoto?.solicitado_em || syncRemoto?.criado_em || syncRemoto?.atualizado_em || '';
    }
    if (status === 'recebido') {
        return syncRemoto?.recebido_em || syncRemoto?.atualizado_em || syncRemoto?.solicitado_em || '';
    }
    if (status === 'concluido') {
        return syncRemoto?.concluido_em || syncRemoto?.atualizado_em || syncRemoto?.recebido_em || '';
    }
    if (status === 'erro') {
        return syncRemoto?.erro_em || syncRemoto?.concluido_em || syncRemoto?.atualizado_em || '';
    }
    return syncRemoto?.atualizado_em || syncRemoto?.solicitado_em || '';
}

function remoteSyncResultSummary(syncRemoto) {
    const result = syncRemoto?.resultado;
    if (!result || typeof result !== 'object' || Array.isArray(result)) return '';

    const firstNumericValue = (...keys) => {
        const key = keys.find(candidate => Number.isFinite(Number(result[candidate])));
        return key ? Number(result[key]) : null;
    };
    const synced = firstNumericValue('batidas_sincronizadas', 'sincronizados', 'enviados');
    const pending = firstNumericValue('pendentes_restantes', 'pendentes');
    const parts = [];
    if (synced !== null) parts.push(`${synced} enviada(s)`);
    if (pending !== null) parts.push(`${pending} pendente(s)`);
    return parts.join(' · ');
}

function remoteSyncCell(syncRemoto) {
    const status = normalizedRemoteSyncStatus(syncRemoto?.status);
    if (!status) {
        return '<div class="piloto-remote-sync-state"><span class="badge text-bg-secondary">Não solicitado</span><div class="small text-muted mt-1">Nenhum comando registrado.</div></div>';
    }

    const statusMeta = {
        pendente: {label: 'Pendente', css: 'warning'},
        recebido: {label: 'Recebido', css: 'primary'},
        concluido: {label: 'Concluído', css: 'success'},
        erro: {label: 'Erro', css: 'danger'},
    }[status] || {label: 'Estado desconhecido', css: 'secondary'};
    const timestamp = remoteSyncTimestamp(syncRemoto);
    const formatted = formatPunchDateTime(timestamp);
    const timeText = timestamp ? `${formatted.date} ${formatted.time}` : 'Horário não informado';
    const summary = status === 'concluido' ? remoteSyncResultSummary(syncRemoto) : '';

    return `<div class="piloto-remote-sync-state">
        <span class="badge text-bg-${statusMeta.css}">${statusMeta.label}</span>
        <time class="small text-muted"${timestamp ? ` datetime="${escHtml(timestamp)}"` : ''}>${escHtml(timeText)}</time>
        ${summary ? `<span class="small text-muted">${escHtml(summary)}</span>` : ''}
        ${status === 'erro' ? '<span class="small text-danger">Não concluído; tente novamente.</span>' : ''}
    </div>`;
}

function deviceWithoutRecentSync(item) {
    const sync = parseDeviceDate(item.ultimo_sync_em || item.criado_em);
    if (!sync) return true;
    return (Date.now() - sync.getTime()) > 24 * 60 * 60 * 1000;
}

function normalizedOperationalAlertType(value) {
    return String(value || '')
        .trim()
        .toLowerCase()
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .replace(/[\s-]+/g, '_');
}

function blockedPendingAlerts(resumoData = {}) {
    const backendAlerts = resumoData.alertas_operacionais;
    const structuredAlerts = backendAlerts && typeof backendAlerts === 'object' && !Array.isArray(backendAlerts)
        ? backendAlerts
        : {};
    const source = [
        ...(Array.isArray(resumoData.pendencias_bloqueadas) ? resumoData.pendencias_bloqueadas : []),
        ...(Array.isArray(backendAlerts) ? backendAlerts : []),
        ...(Array.isArray(structuredAlerts.itens)
            ? structuredAlerts.itens.map(item => ({...item, pendencia_bloqueada_operacional: true}))
            : []),
    ];
    const isBlocked = (item) => {
        if (item?.pendencia_bloqueada_operacional) return true;
        const type = normalizedOperationalAlertType(
            item?.tipo || item?.codigo || item?.status || item?.categoria || item?.motivo
        );
        return type.includes('bloquead')
            || type.includes('nao_reenviavel')
            || type.includes('reenvio_interrompido')
            || type.includes('entrega_manual');
    };
    const friendlyReason = (item) => {
        const reason = String(item?.motivo_amigavel || item?.motivo_publico || item?.motivo_label || '').trim();
        if (reason) return reason;
        const type = normalizedOperationalAlertType(item?.tipo || item?.codigo || item?.status || item?.motivo);
        if (type.includes('pendencia_bloqueada')) {
            return 'O quiosque interrompeu o reenvio automático para evitar duplicidade.';
        }
        if (type.includes('rosto')) return 'A captura não pôde ser confirmada automaticamente.';
        if (type.includes('conteudo') || type.includes('diverg')) return 'A pendência precisa de conferência antes de novo envio.';
        return 'Uma validação necessária não pôde ser concluída automaticamente.';
    };
    const recommendedAction = (item) => {
        const action = String(item?.acao_recomendada || item?.acao_label || '').trim();
        return action || 'Abra as batidas pendentes e registre a revisão necessária.';
    };
    const result = source.filter(isBlocked).map((item) => ({
        total: Math.max(1, Number(item.quantidade ?? item.total ?? item.fila_pendente ?? 1) || 1),
        horario: String(item.horario || item.detectado_em || item.ocorrido_em || item.criado_em || item.atualizado_em || ''),
        motivo: friendlyReason(item),
        acao: recommendedAction(item),
    }));
    const totalFromSummary = Number(
        structuredAlerts.pendencias_bloqueadas
        ?? resumoData.pendencias_bloqueadas_total
        ?? 0
    );
    if (!result.length && totalFromSummary > 0) {
        result.push({
            total: totalFromSummary,
            horario: String(structuredAlerts.apurado_em || resumoData.pendencias_bloqueadas_em || ''),
            motivo: 'Uma validação necessária não pôde ser concluída automaticamente.',
            acao: 'Abra as batidas pendentes e registre a revisão necessária.',
        });
    }
    return result;
}

function operationalAlerts(deviceList, resumoData = {}) {
    const alerts = new Set();
    const now = Date.now();
    (deviceList || []).forEach(item => {
        const name = String(item.nome || 'Quiosque').trim();
        const monitoring = item.monitoramento || {};
        const pending = Number(
            monitoring.fila_pendente_reportada
            ?? item.fila_pendente_reportada
            ?? item.fila_pendente
            ?? 0
        );
        if (pending > 10) {
            alerts.add(`${name}: fila com ${pending} batidas aguardando envio.`);
        }
        const oldest = parseDeviceDate(
            monitoring.fila_pendente_desde
            || monitoring.fila_reportada_em
            || item.fila_pendente_desde
            || item.fila_mais_antiga_em
            || item.diagnostico_recebido_em
        );
        const queueOldBySync = Number(monitoring.ultimo_sync_idade_segundos || 0) > 5 * 60;
        if (pending > 0 && ((oldest && now - oldest.getTime() > 5 * 60 * 1000) || queueOldBySync)) {
            alerts.add(`${name}: há batida aguardando envio há mais de 5 minutos.`);
        }
        const contact = parseDeviceDate(
            item.ultimo_contato_em
            || monitoring.fila_reportada_em
            || item.diagnostico_recebido_em
            || monitoring.ultimo_sync_em
            || item.ultimo_sync_em
            || item.criado_em
        );
        if (!contact || now - contact.getTime() > 24 * 60 * 60 * 1000) {
            alerts.add(`${name}: sem contato recente com o servidor.`);
        }
    });

    const backendAlerts = Array.isArray(resumoData.alertas_operacionais)
        ? resumoData.alertas_operacionais
        : [];
    backendAlerts.forEach(item => {
        if (!item || typeof item !== 'object') return;
        const type = String(item.tipo || item.codigo || '').toLowerCase();
        if (normalizedOperationalAlertType(type).includes('bloquead')
            || normalizedOperationalAlertType(type).includes('nao_reenviavel')
            || normalizedOperationalAlertType(type).includes('reenvio_interrompido')) return;
        const name = String(item.dispositivo_nome || item.nome || 'Quiosque').trim();
        const pending = Number(item.fila_pendente ?? item.total ?? 0);
        if (type.includes('fila') && (type.includes('grande') || pending > 10)) {
            alerts.add(`${name}: fila com ${pending} batidas aguardando envio.`);
        } else if (type.includes('fila') && (type.includes('antiga') || type.includes('atras'))) {
            alerts.add(`${name}: há batida aguardando envio há mais de 5 minutos.`);
        } else if (type.includes('contato') || type.includes('offline')) {
            alerts.add(`${name}: sem contato recente com o servidor.`);
        }
    });
    if (Number(resumoData.filas_acima_limite || 0) > 0) {
        alerts.add(`${Number(resumoData.filas_acima_limite)} quiosque(s) com mais de 10 batidas na fila.`);
    }
    if (Number(resumoData.filas_antigas || 0) > 0) {
        alerts.add(`${Number(resumoData.filas_antigas)} quiosque(s) com batida aguardando há mais de 5 minutos.`);
    }
    const syncSummary = resumoData.monitoramento_sync || {};
    if (Number(syncSummary.falhas_sync_consecutivas_total || 0) > 0) {
        alerts.add('Há falhas consecutivas de sincronização que precisam de acompanhamento.');
    }
    return [...alerts];
}

function renderOperationalAlerts(deviceList, resumoData = {}) {
    const panel = document.getElementById('piloto-alertas-operacionais');
    const list = document.getElementById('piloto-alertas-operacionais-lista');
    const count = document.getElementById('piloto-alertas-operacionais-contagem');
    const summary = document.getElementById('piloto-alertas-operacionais-resumo');
    if (!panel || !list || !count || !summary) return;
    const blocked = blockedPendingAlerts(resumoData);
    const alerts = operationalAlerts(deviceList, resumoData);
    const structuredAlerts = resumoData.alertas_operacionais;
    const reportedBlocked = Number(
        structuredAlerts && typeof structuredAlerts === 'object' && !Array.isArray(structuredAlerts)
            ? structuredAlerts.pendencias_bloqueadas
            : resumoData.pendencias_bloqueadas_total
    );
    const totalBlocked = reportedBlocked > 0
        ? reportedBlocked
        : blocked.reduce((total, item) => total + item.total, 0);
    const blockedMarkup = blocked.map((item) => {
        const timestamp = formatPunchDateTime(item.horario);
        const time = item.horario ? `${timestamp.date} às ${timestamp.time}` : 'Horário não informado';
        return `<li class="piloto-operational-alert-item">
            <div class="piloto-operational-alert-item-head">
                <strong>${item.total} ${item.total === 1 ? 'pendência bloqueada' : 'pendências bloqueadas'}</strong>
                <time class="small text-muted"${item.horario ? ` datetime="${escHtml(item.horario)}"` : ''}>${escHtml(time)}</time>
            </div>
            <div><span class="fw-semibold">Motivo:</span> ${escHtml(item.motivo)}</div>
            <div><span class="fw-semibold">Ação recomendada:</span> ${escHtml(item.acao)}</div>
            <a class="btn btn-sm btn-outline-warning mt-2" href="?pendentes=1#batidas"><i class="bi bi-clock-history me-1" aria-hidden="true"></i>Ver batidas pendentes</a>
        </li>`;
    });
    const genericMarkup = alerts.map(message => `<li>${escHtml(message)}</li>`);
    const markup = [...blockedMarkup, ...genericMarkup];
    panel.dataset.pilotoEmpty = markup.length === 0 ? 'true' : 'false';
    panel.hidden = markup.length === 0 || pilotoSectionFromLocation() !== 'resumo';
    count.hidden = totalBlocked === 0;
    count.textContent = String(totalBlocked);
    summary.hidden = totalBlocked === 0;
    summary.textContent = totalBlocked
        ? 'O reenvio automático foi interrompido para evitar duplicidade. A pendência foi preservada para revisão no painel.'
        : '';
    list.innerHTML = markup.join('');
}

async function refreshOperationalSummary() {
    const loaded = await fetchPilotoResources([
        {label: 'dispositivos', url: '/api/v1/dispositivos', fallback: {dispositivos: deviceCache}},
        {label: 'resumo e motor facial', url: '/api/v1/dispositivos/resumo', fallback: {resumo: {}}},
    ]);
    const [devices, resumo] = loaded.results;
    const deviceList = devices.dispositivos || [];
    const resumoData = resumo.resumo || {};
    deviceCache = deviceList;
    renderOperationalAlerts(deviceList, resumoData);
    renderMotorStatus(resumoData.motor_facial || {});
    const semSync = document.getElementById('kpi-sem-sync');
    if (semSync) semSync.textContent = String(deviceList.filter(deviceWithoutRecentSync).length);
}

function renderMotorStatus(motorFacial) {
    const motorStatus = document.getElementById('motor-facial-status');
    if (!motorStatus) return;
    if (motorFacial.disponivel) {
        motorStatus.className = 'alert alert-success py-2';
        motorStatus.textContent = `Motor facial online: OpenCV ${motorFacial.opencv_versao || ''} com YuNet + SFace.`;
    } else if (motorFacial.erro) {
        motorStatus.className = 'alert alert-danger py-2';
        motorStatus.textContent = 'Motor facial indisponível. Execute scripts\\windows\\instalar_modelos_reconhecimento_facial.bat e reinicie o servidor.';
    } else {
        motorStatus.className = 'alert alert-warning py-2';
        motorStatus.textContent = 'Não foi possível consultar o motor facial agora. O painel continuará tentando.';
    }
}

function deviceApkInfo(item) {
    const serverStatus = item.apk_status || {};
    if (serverStatus.status) {
        return {
            status: serverStatus.ok ? 'success' : 'warning',
            badge: apkStatusLabel(serverStatus.status),
            detail: serverStatus.detalhe || '',
            tipo: serverStatus.tipo || item.apk_tipo || 'ponto',
            sha256: serverStatus.sha256_publicado || '',
            responsavel: serverStatus.responsavel || '',
            publicadoEm: serverStatus.publicado_em || '',
        };
    }
    const tipo = String(item.apk_tipo || 'ponto').toLowerCase();
    const instalada = String(item.apk_versao || '').trim();
    const esperada = EXPECTED_APK_VERSIONS[tipo] || '';
    if (!instalada) {
        return {
            status: 'warning',
            badge: 'Não informado',
            detail: esperada ? `Esperado ${esperada}` : 'Versão esperada indisponível',
        };
    }
    if (esperada && instalada !== esperada) {
        return {
            status: 'warning',
            badge: 'Desatualizado',
            detail: `${instalada} · esperado ${esperada}`,
        };
    }
    return {
        status: 'success',
        badge: 'Atualizado',
        detail: `${tipo} · ${instalada}`,
    };
}

function apkStatusLabel(status) {
    const value = String(status || '').toLowerCase();
    if (value === 'atualizado') return 'Atualizado';
    if (value === 'desatualizado') return 'Desatualizado';
    if (value === 'publicacao_indisponivel') return 'APK indisponível';
    if (value === 'nao_informado') return 'Não informado';
    return status || '-';
}

function apkCell(item) {
    const info = deviceApkInfo(item);
    const sha = info.sha256 ? `<div class="small text-muted mt-1">SHA ${escHtml(info.sha256.slice(0, 12))}...</div>` : '';
    const resp = info.responsavel ? `<div class="small text-muted">Resp. ${escHtml(info.responsavel)}</div>` : '';
    return `${statusBadge(info.badge)}<div class="small text-muted mt-1">${escHtml(info.detail)}</div>${sha}${resp}`;
}

function isPendingPunch(item) {
    const revisao = String(item.status_revisao || '').toLowerCase();
    const aplicacao = String(item.status_aplicacao || '').toLowerCase();
    return ['pendente', 'horario_suspeito'].includes(revisao)
        || ['pendente', 'pendente_aprovacao', 'erro'].includes(aplicacao);
}

function batidasHistoryUrl() {
    const params = new URLSearchParams();
    // filtros explícitos (dia + funcionário) têm prioridade sobre o modo de histórico
    if (filtroDataBatidas) {
        params.append('data', filtroDataBatidas);
        params.append('limit', '200');
    } else if (mobileHistoryMode === 2) {
        params.append('limit', '200');
    } else if (mobileHistoryMode === 1) {
        params.append('limit', '100');
        params.append('dias', '3');
    } else {
        params.append('limit', '100');
        params.append('dias', '1');
    }
    if (filtroFuncionarioBatidas) params.append('funcionario_id', filtroFuncionarioBatidas);
    return '/api/v1/dispositivos/batidas?' + params.toString();
}

async function filtrarBatidasPiloto() {
    const dataInput = document.getElementById('piloto-filtro-data');
    const funcSelect = document.getElementById('piloto-filtro-funcionario');
    filtroDataBatidas = dataInput ? dataInput.value : '';
    filtroFuncionarioBatidas = funcSelect ? funcSelect.value : '';
    await loadPiloto();
    const title = document.getElementById('batidas-title');
    if (title) {
        title.textContent = filtroDataBatidas
            ? `Batidas de ${filtroDataBatidas}${filtroFuncionarioBatidas ? ' (filtrado)' : ''}`
            : 'Batidas de hoje';
    }
}

async function limparFiltroBatidasPiloto() {
    const dataInput = document.getElementById('piloto-filtro-data');
    const funcSelect = document.getElementById('piloto-filtro-funcionario');
    if (dataInput) dataInput.value = '';
    if (funcSelect) funcSelect.value = '';
    filtroDataBatidas = '';
    filtroFuncionarioBatidas = '';
    await loadPiloto();
    const title = document.getElementById('batidas-title');
    if (title) title.textContent = 'Batidas de hoje';
}

function batidasHistoryTitle(pending) {
    if (mobileHistoryMode === 2) {
        return pending ? 'Pendências no histórico completo' : 'Histórico completo de batidas mobile';
    }
    if (mobileHistoryMode === 1) {
        return pending ? 'Pendências de batidas mobile (3 dias)' : 'Últimas batidas mobile (3 dias)';
    }
    return pending ? 'Pendências de batidas de hoje' : 'Batidas de hoje';
}

function batidasHistoryToggleLabel() {
    if (mobileHistoryMode === 0) return 'Histórico (3 dias)';
    if (mobileHistoryMode === 1) return 'Histórico completo';
    return 'Só hoje';
}

function formatLiveClock(value) {
    const raw = String(value || '');
    const match = raw.match(/(\d{2}:\d{2})(?::\d{2})?/);
    return match ? match[1] : (raw || '-');
}

function renderQuemBateuHoje(payload) {
    const grid = document.getElementById('live-hoje-grid');
    const badge = document.getElementById('live-count-badge');
    const updated = document.getElementById('live-updated-at');
    const pessoas = payload.pessoas || [];
    const totalPessoas = payload.total_pessoas ?? pessoas.length;
    const totalBatidas = payload.total_batidas ?? 0;
    if (badge) badge.textContent = String(totalPessoas);
    const kpiPessoas = document.getElementById('kpi-pessoas-hoje');
    const kpiBatidasHoje = document.getElementById('kpi-batidas-hoje');
    if (kpiPessoas) kpiPessoas.textContent = String(totalPessoas);
    if (kpiBatidasHoje) kpiBatidasHoje.textContent = String(totalBatidas);
    if (updated) {
        const agora = new Date();
        updated.textContent = `Atualizado às ${agora.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit', second: '2-digit' })} · ${totalBatidas} batida(s)`;
    }
    if (!grid) return;
    if (!pessoas.length) {
        grid.innerHTML = '<div class="piloto-live-empty">Ninguém bateu ponto ainda hoje.</div>';
        return;
    }
    grid.innerHTML = pessoas.map(item => {
        const horarios = Array.isArray(item.horarios_batidas) && item.horarios_batidas.length
            ? item.horarios_batidas
            : [item.ultima_data_hora_local];
        const horariosHtml = horarios
            .map(horario => escHtml(formatLiveClock(horario)))
            .join(' · ');
        const suspeito = Number(item.ultimo_horario_suspeito || 0) === 1
            || String(item.ultimo_status_revisao || '').toLowerCase() === 'horario_suspeito';
        const badgeSuspeito = suspeito
            ? '<span class="badge text-bg-warning ms-1">suspeito</span>'
            : '';
        return `
        <article class="piloto-live-card">
            <strong>${escHtml(item.funcionario_nome || 'Não identificado')}${badgeSuspeito}</strong>
            <div class="meta">${escHtml(item.funcionario_cargo || 'Sem cargo')} · ${escHtml(item.ultimo_dispositivo || '-')}</div>
            <div class="time">
                <i class="bi bi-clock me-1"></i>${horariosHtml}
                <span class="meta"> · ${Number(item.qtd_batidas || 1)}x</span>
            </div>
            <div class="meta">${statusBadge(item.ultimo_status_aplicacao || item.ultimo_validacao_status || '-')}</div>
        </article>`;
    }).join('');
}

async function loadQuemBateuHoje(silent) {
    try {
        const payload = await fetch('/api/v1/dispositivos/batidas/hoje?limit=200').then(readJson);
        renderQuemBateuHoje(payload || {});
    } catch (error) {
        const grid = document.getElementById('live-hoje-grid');
        if (grid && !silent) {
            grid.innerHTML = `<div class="piloto-live-empty text-danger">${escHtml(error.message || 'Falha ao carregar')}</div>`;
        }
    }
}

function scheduleLiveEventRefresh() {
    if (document.hidden) return;
    if (liveEventRefreshTimer) clearTimeout(liveEventRefreshTimer);
    liveEventRefreshTimer = setTimeout(async () => {
        liveEventRefreshTimer = null;
        await loadQuemBateuHoje(true);
        const currentSection = pilotoSectionFromLocation();
        if (currentSection === 'batidas') {
            await loadPiloto().catch(() => null);
        } else if (currentSection === 'resumo') {
            await refreshOperationalSummary().catch(() => null);
        }
    }, LIVE_EVENT_DEBOUNCE_MS);
}

function startLiveUpdates() {
    if (document.hidden) return;
    if (liveRefreshTimer) return;
    liveRefreshTimer = setInterval(() => {
        if (!document.hidden) {
            loadQuemBateuHoje(true).catch(() => {});
            refreshOperationalSummary().catch(() => {});
        }
    }, LIVE_REFRESH_MS);
}

function stopLiveUpdates() {
    if (liveRefreshTimer) clearInterval(liveRefreshTimer);
    liveRefreshTimer = null;
    if (liveEventRefreshTimer) clearTimeout(liveEventRefreshTimer);
    liveEventRefreshTimer = null;
}

document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
        stopLiveUpdates();
    } else {
        startLiveUpdates();
        scheduleLiveEventRefresh();
    }
});
window.addEventListener('beforeunload', stopLiveUpdates);

function deviceIdentityCell(item) {
    return `<code>${escHtml(item.identificador_unico)}</code>
        ${item.codigo_pareamento
            ? `<div class="small text-muted mt-1">Pareamento: <code>${escHtml(item.codigo_pareamento)}</code></div>`
            : '<div class="small text-warning mt-1">Código antigo não recuperável. Gere um novo se precisar reinstalar.</div>'}`;
}

function deviceGpsCell(item) {
    if (item.gps_modo !== 'fixo') {
        return '<span class="badge text-bg-secondary">A cada batida</span>';
    }
    const detail = item.gps_latitude_fixa !== null && item.gps_longitude_fixa !== null
        ? 'Localização salva'
        : 'Captura inicial pendente';
    return `<span class="badge text-bg-info">Fixo</span><div class="small text-muted mt-1">${detail}</div>`;
}

function deviceActions(item) {
    return `<div class="piloto-actions">
        ${item.gps_modo === 'fixo'
            ? `<button class="btn btn-sm btn-outline-secondary" ${appActionAttrs('setDeviceGpsMode', [Number(item.id), 'sempre'])} title="Voltar para GPS a cada batida" aria-label="Voltar para GPS a cada batida"><i class="bi bi-geo-alt" aria-hidden="true"></i></button>
               ${item.gps_latitude_fixa !== null && item.gps_longitude_fixa !== null ? `<button class="btn btn-sm btn-outline-info" ${appActionAttrs('setDeviceGpsMode', [Number(item.id), 'fixo', true])} title="Redefinir GPS fixo" aria-label="Redefinir GPS fixo"><i class="bi bi-crosshair" aria-hidden="true"></i></button>` : ''}`
            : `<button class="btn btn-sm btn-outline-info" ${appActionAttrs('setDeviceGpsMode', [Number(item.id), 'fixo'])} title="Usar GPS fixo" aria-label="Usar GPS fixo"><i class="bi bi-pin-map" aria-hidden="true"></i></button>`}
        <button class="btn btn-sm ${item.modo_kiosk ? 'btn-outline-secondary' : 'btn-outline-primary'}" ${appActionAttrs('setDeviceTerminalMode', [Number(item.id), !item.modo_kiosk])} title="${item.modo_kiosk ? 'Desativar terminal exclusivo' : 'Ativar terminal exclusivo'}" aria-label="${item.modo_kiosk ? 'Desativar terminal exclusivo' : 'Ativar terminal exclusivo'}"><i class="bi ${item.modo_kiosk ? 'bi-fullscreen-exit' : 'bi-fullscreen'}" aria-hidden="true"></i></button>
        <button class="btn btn-sm btn-outline-secondary" ${appActionAttrs('renameDevice', [Number(item.id)])} title="Renomear" aria-label="Renomear"><i class="bi bi-pencil" aria-hidden="true"></i></button>
        <button class="btn btn-sm btn-outline-info" ${appActionAttrs('regenerateDeviceCode', [Number(item.id)])} title="Gerar código de pareamento" aria-label="Gerar código de pareamento"><i class="bi bi-key" aria-hidden="true"></i></button>
        <button class="btn btn-sm btn-outline-warning" ${appActionAttrs('revokeDevice', [Number(item.id)])} title="Revogar" aria-label="Revogar"><i class="bi bi-slash-circle" aria-hidden="true"></i></button>
        <button class="btn btn-sm btn-outline-danger" ${appActionAttrs('deleteDevice', [Number(item.id)])} title="Excluir" aria-label="Excluir"><i class="bi bi-trash3" aria-hidden="true"></i></button>
    </div>`;
}

function kioskDeviceRow(item) {
    return `<tr>
        <td data-label="Nome" class="fw-semibold">${escHtml(item.nome)}</td>
        <td data-label="Identificador">${deviceIdentityCell(item)}</td>
        <td data-label="Status">${statusBadge(item.status)}</td>
        <td data-label="GPS">${deviceGpsCell(item)}</td>
        <td data-label="APK">${apkCell(item)}</td>
        <td data-label="Último sync">${escHtml(item.ultimo_sync_em || '-')}</td>
        <td data-label="Solicitação remota">
            ${remoteSyncCell(item.sync_remoto)}
            <button type="button"
                    class="btn btn-sm btn-outline-success piloto-remote-sync-button"
                    ${appActionAttrs('requestDeviceSync', [Number(item.id)])}
                    data-sync-device-id="${Number(item.id)}"
                    ${remoteSyncIsActive(item.sync_remoto) ? 'disabled aria-disabled="true"' : ''}>
                <i class="bi bi-cloud-arrow-up me-1" aria-hidden="true"></i>
                ${remoteSyncIsActive(item.sync_remoto) ? 'Solicitação ativa' : 'Solicitar sincronização'}
            </button>
        </td>
        <td data-label="Local">${escHtml(item.local_instalacao || '-')}</td>
        <td data-label="Ação" class="text-end">${deviceActions(item)}</td>
    </tr>`;
}

function commonDeviceRow(item) {
    return `<tr>
        <td data-label="Nome" class="fw-semibold">${escHtml(item.nome)}</td>
        <td data-label="Identificador">${deviceIdentityCell(item)}</td>
        <td data-label="Status">${statusBadge(item.status)}</td>
        <td data-label="GPS">${deviceGpsCell(item)}</td>
        <td data-label="Local">${escHtml(item.local_instalacao || '-')}</td>
        <td data-label="Ação" class="text-end">${deviceActions(item)}</td>
    </tr>`;
}

async function fetchPilotoResources(resources) {
    const results = new Array(resources.length);
    const failures = [];
    let nextIndex = 0;

    async function worker() {
        while (nextIndex < resources.length) {
            const index = nextIndex++;
            const resource = resources[index];
            try {
                results[index] = await fetch(resource.url, {
                    timeoutMs: PILOTO_FETCH_TIMEOUT_MS,
                    retries: 0,
                    silent: true,
                }).then(readJson);
            } catch (error) {
                results[index] = resource.fallback;
                failures.push({resource, error});
            }
        }
    }

    const workers = Array.from(
        {length: Math.min(PILOTO_FETCH_CONCURRENCY, resources.length)},
        () => worker()
    );
    await Promise.all(workers);
    return {results, failures};
}

async function loadPiloto() {
    const batidasUrl = batidasHistoryUrl();
    const resources = [
        {label: 'dispositivos', url: '/api/v1/dispositivos', fallback: {dispositivos: []}},
        {label: 'funcionários autorizados', url: '/api/v1/dispositivos/funcionarios', fallback: {funcionarios: []}},
        {label: 'batidas', url: batidasUrl, fallback: {batidas: []}},
        {label: 'biometrias', url: '/api/v1/dispositivos/biometrias', fallback: {biometrias: []}},
        {label: 'resumo e motor facial', url: '/api/v1/dispositivos/resumo', fallback: {resumo: {}}},
        {label: 'sincronizações', url: '/api/v1/dispositivos/sincronizacoes/logs?limit=20', fallback: {sync_logs: []}},
        {label: 'diagnósticos', url: '/api/v1/dispositivos/diagnosticos?limit=100', fallback: {diagnosticos: []}},
        {label: 'histórico de APK', url: '/api/v1/dispositivos/apks/historico?limit=20', fallback: {historico: []}},
        {label: 'release de APK', url: '/api/v1/dispositivos/apks/release', fallback: {release: {}}},
        {label: 'funcionários', url: '/api/v1/funcionarios', fallback: []},
        {label: 'batidas de hoje', url: '/api/v1/dispositivos/batidas/hoje?limit=200', fallback: {pessoas: []}},
        {label: 'divergências', url: '/api/v1/dispositivos/divergencias-mapeamento?limit=100', fallback: {divergencias: []}},
    ];
    const loaded = await fetchPilotoResources(resources);
    const [devices, funcs, batidas, biometrias, resumo, syncLogs, diagnosticos, apkHistory, apkRelease, todosFuncionarios, batidasHoje, divergencias] = loaded.results;
    if (loaded.failures.length) {
        const failedLabels = loaded.failures.map(item => item.resource.label).join(', ');
        showPilotoAlert(
            `Parte do painel não respondeu: ${failedLabels}. Os demais dados continuam disponíveis.`,
            'warning'
        );
    }

    const deviceList = (devices.dispositivos || []).filter(item =>
        String(item.status || '').toLowerCase() === 'ativo'
    );
    deviceCache = deviceList;
    const funcList = funcs.funcionarios || [];
    // Popular o filtro de funcionário do painel de batidas
    const filtroFunc = document.getElementById('piloto-filtro-funcionario');
    if (filtroFunc) {
        const atual = filtroFunc.value;
        filtroFunc.innerHTML = '<option value="">Todos os funcionários</option>' + funcList.map(item => {
            const fid = Number(item.funcionario_id_sistema);
            if (!fid) return '';
            return `<option value="${fid}">${escHtml(item.nome || `ID ${fid}`)}</option>`;
        }).join('');
        filtroFunc.value = atual;
    }
    const batidaListRaw = batidas.batidas || [];
    const batidaList = showPendingPunches ? batidaListRaw.filter(isPendingPunch) : batidaListRaw;
    const biometriaListRaw = biometrias.biometrias || [];
    const resumoData = resumo.resumo || {};
    const divergenciaList = divergencias.divergencias || [];
    apkReleaseCache = apkRelease.release || {};
    renderApkRelease(apkReleaseCache);
    renderQuemBateuHoje(batidasHoje || {});
    startLiveUpdates();
    renderMotorStatus(resumoData.motor_facial || {});
    const syncList = syncLogs.sync_logs || [];
    const diagnosticList = diagnosticos.diagnosticos || [];
    const apkHistoryList = apkHistory.historico || [];
    const funcionariosAutorizados = funcList.filter(item =>
        Number(item.autorizado_piloto || 0) === 1
        && String(item.status || '').toLowerCase() === 'ativo'
    );
    const autorizados = new Set(
        funcionariosAutorizados.map(item => Number(item.funcionario_id_sistema))
    );
    const biometriaList = biometriaListRaw.filter(item =>
        String(item.status || '').toLowerCase() === 'ativo'
        && autorizados.has(Number(item.funcionario_id_sistema))
    );
    const disponiveis = (Array.isArray(todosFuncionarios) ? todosFuncionarios : [])
        .filter(item => String(item.status || '').toLowerCase() === 'ativo')
        .filter(item => !autorizados.has(Number(item.id)));

    document.getElementById('kpi-dispositivos').textContent = resumoData.dispositivos_ativos ?? deviceList.length;
    document.getElementById('kpi-funcionarios').textContent = resumoData.funcionarios ?? funcList.length;
    document.getElementById('kpi-batidas').textContent = resumoData.batidas ?? batidaList.length;
    document.getElementById('kpi-biometrias').textContent = resumoData.biometrias ?? biometriaList.length;
    document.getElementById('kpi-suspeitas').textContent = resumoData.horario_suspeito ?? 0;
    document.getElementById('kpi-revisao').textContent = resumoData.pendentes_revisao ?? 0;
    document.getElementById('kpi-sem-sync').textContent = deviceList.filter(deviceWithoutRecentSync).length;
    document.getElementById('kpi-apk-atencao').textContent = resumoData.apk_atencao ?? deviceList.filter(item => deviceApkInfo(item).status !== 'success').length;
    renderOperationalAlerts(deviceList, resumoData);
    if (resumoData.pessoas_hoje != null) {
        document.getElementById('kpi-pessoas-hoje').textContent = resumoData.pessoas_hoje;
    }
    if (resumoData.batidas_hoje != null) {
        document.getElementById('kpi-batidas-hoje').textContent = resumoData.batidas_hoje;
    }
    document.getElementById('batidas-title').textContent = batidasHistoryTitle(showPendingPunches);
    document.getElementById('btn-toggle-batidas').textContent = batidasHistoryToggleLabel();
    document.getElementById('btn-toggle-pendentes').classList.toggle('btn-warning', showPendingPunches);
    document.getElementById('btn-toggle-pendentes').classList.toggle('btn-outline-warning', !showPendingPunches);
    document.getElementById('btn-toggle-pendentes').textContent = showPendingPunches ? 'Mostrar todas' : 'Só pendentes';
    document.getElementById('divergencias-count').textContent = divergenciaList.length;
    document.getElementById('tbody-divergencias').innerHTML = divergenciaList.length ? divergenciaList.map(item => {
        const fields = [
            ['entrada1', 'Entrada 1'], ['saida1', 'Saída 1'],
            ['entrada2', 'Entrada 2'], ['saida2', 'Saída 2'],
            ['entrada3', 'Entrada 3'], ['saida3', 'Saída 3'],
        ];
        const options = fields.map(([field, label]) => {
            const value = item.campos_oficiais?.[field] || '';
            return `<option value="${field}">${label}${value ? ` (${String(value).slice(0,5)} ocupado)` : ' (livre)'}</option>`;
        }).join('');
        const dateTime = formatPunchDateTime(item.data_hora_local);
        return `<tr>
            <td data-label="Data" class="text-nowrap">${escHtml(dateTime.date)}</td>
            <td data-label="Hora" class="text-nowrap fw-semibold">${escHtml(dateTime.time)}</td>
            <td data-label="Funcionário" class="fw-semibold">${escHtml(item.funcionario_nome || 'Não identificado')}</td>
            <td data-label="Dispositivo/local">${escHtml(item.dispositivo_nome || item.identificador_unico || '-')}<div class="small text-muted">${escHtml(item.obra_local || '-')}</div></td>
            <td data-label="Motivo" class="small text-warning">${escHtml(item.mapeamento_observacao || item.erro_aplicacao || 'Sem correspondência automática')}</td>
            <td data-label="Vincular a"><select class="form-select form-select-sm" id="divergencia-campo-${Number(item.id)}">${options}</select></td>
            <td data-label="Ação" class="text-end"><button class="btn btn-sm btn-outline-primary" ${appActionAttrs('resolveMappingDivergence', [Number(item.id)])}><i class="bi bi-link-45deg me-1"></i>Vincular</button></td>
        </tr>`;
    }).join('') : '<tr><td colspan="7" class="piloto-empty">Nenhuma divergência de marcação.</td></tr>';

    const kioskDevices = deviceList.filter(item => Boolean(item.modo_kiosk));
    const commonDevices = deviceList.filter(item => !item.modo_kiosk);
    document.getElementById('devices-kiosk-count').textContent = String(kioskDevices.length);
    document.getElementById('devices-common-count').textContent = String(commonDevices.length);
    document.getElementById('tbody-devices-kiosk').innerHTML = kioskDevices.length
        ? kioskDevices.map(kioskDeviceRow).join('')
        : '<tr><td colspan="9" class="piloto-empty">Nenhum terminal fixo ativo cadastrado.</td></tr>';
    document.getElementById('tbody-devices-common').innerHTML = commonDevices.length
        ? commonDevices.map(commonDeviceRow).join('')
        : '<tr><td colspan="6" class="piloto-empty">Nenhum dispositivo de uso comum ativo cadastrado.</td></tr>';

    document.getElementById('tbody-apk-history').innerHTML = apkHistoryList.length ? apkHistoryList.map(item => `
        <tr>
            <td data-label="Data">${escHtml(item.criado_em || '-')}</td>
            <td data-label="Dispositivo">${escHtml(item.dispositivo_nome || item.identificador_unico || '-')}</td>
            <td data-label="Tipo">${escHtml(item.apk_tipo || '-')}</td>
            <td data-label="Anterior">${escHtml(item.versao_anterior || '-')}</td>
            <td data-label="Nova">${escHtml(item.versao_nova || '-')}</td>
            <td data-label="Publicada">
                ${escHtml(item.versao_publicada || '-')}
                ${item.sha256_publicado ? `<div class="small text-muted apk-hash">SHA ${escHtml(String(item.sha256_publicado).slice(0, 18))}...</div>` : ''}
            </td>
            <td data-label="Status">${statusBadge(apkStatusLabel(item.status))}</td>
            <td data-label="Responsavel">${escHtml(item.responsavel || '-')}</td>
        </tr>
    `).join('') : '<tr><td colspan="8" class="piloto-empty">Nenhuma atualização de APK registrada.</td></tr>';

    document.getElementById('tbody-funcs').innerHTML = funcionariosAutorizados.length ? funcionariosAutorizados.map(item => `
        <tr>
            <td data-label="Nome" class="fw-semibold">${escHtml(item.nome)}</td>
            <td data-label="Cargo">${escHtml(item.cargo || '-')}</td>
            <td data-label="Departamento">${escHtml(item.departamento || '-')}</td>
            <td data-label="Status">${statusBadge('Autorizado')}</td>
            <td data-label="Ação" class="text-end">
                <button type="button" class="btn btn-sm btn-outline-danger" ${appActionAttrs('revokeFuncionario', [Number(item.funcionario_id_sistema), item.nome || ''])} title="Revogar acesso e invalidar biometria" aria-label="Revogar acesso de ${escHtml(item.nome || '')}"><i class="bi bi-person-x me-1"></i>Revogar</button>
            </td>
        </tr>
    `).join('') : '<tr><td colspan="5" class="piloto-empty">Nenhum funcionário autorizado.</td></tr>';

    document.getElementById('face-funcionario').innerHTML = funcionariosAutorizados.length
        ? funcionariosAutorizados.map(item => `<option value="${Number(item.funcionario_id_sistema)}">${escHtml(item.nome)} - ${escHtml(item.cargo || 'Sem cargo')}</option>`).join('')
        : '<option value="">Autorize um funcionário primeiro</option>';

    document.getElementById('funcionario-id').innerHTML = disponiveis.length
        ? '<option value="">Selecione pelo nome do funcionário</option>' + disponiveis.map(item => `
            <option value="${Number(item.id)}">${escHtml(item.nome)} - ${escHtml(item.cargo || 'Sem cargo')}</option>
        `).join('')
        : '<option value="">Todos os funcionários ativos já foram autorizados</option>';

    renderRecadastroPlano(funcionariosAutorizados, biometriaList);

    document.getElementById('tbody-biometrias').innerHTML = biometriaList.length ? biometriaList.map(item => `
        <tr>
            <td data-label="Funcionário" class="fw-semibold">${escHtml(item.nome)}</td>
            <td data-label="Cargo">${escHtml(item.cargo || '-')}</td>
            <td data-label="Status">${statusBadge(item.status)}</td>
            <td data-label="Atualizado em">${escHtml(item.atualizado_em || '-')}</td>
            <td data-label="Ação" class="text-end">
                <div class="piloto-actions">
                    ${autorizados.has(Number(item.funcionario_id_sistema))
                        ? `<button type="button" class="btn btn-sm btn-outline-primary" ${appActionAttrs('abrirRecadastroFacial', [Number(item.funcionario_id_sistema)])} title="Recadastrar foto facial" aria-label="Recadastrar"><i class="bi bi-camera"></i></button>`
                        : '<span class="badge text-bg-secondary">Reautorize primeiro</span>'}
                    ${item.foto_url ? `<a class="btn btn-sm btn-outline-secondary" href="${escHtml(item.foto_url)}" target="_blank" rel="noopener" title="Ver foto biométrica cadastrada" aria-label="Ver foto biométrica de ${escHtml(item.nome || '')}"><i class="bi bi-image me-1"></i>Ver foto biométrica</a>` : ''}
                    ${String(item.status || '').toLowerCase() === 'ativo' ? `<button type="button" class="btn btn-sm btn-outline-danger" ${appActionAttrs('deleteFace', [Number(item.funcionario_id_sistema)])} title="Excluir biometria" aria-label="Excluir biometria"><i class="bi bi-trash3"></i></button>` : ''}
                </div>
            </td>
        </tr>
    `).join('') : '<tr><td colspan="5" class="piloto-empty">Nenhuma biometria cadastrada.</td></tr>';

    document.getElementById('tbody-batidas').innerHTML = batidaList.length ? batidaList.map(item => {
        const dateTime = formatPunchDateTime(item.data_hora_local || item.data_hora_servidor);
        return `
            <tr>
                <td data-label="Data" class="text-nowrap">${escHtml(dateTime.date)}</td>
                <td data-label="Hora" class="text-nowrap fw-semibold">${escHtml(dateTime.time)}</td>
                <td data-label="Funcionário" class="fw-semibold">${escHtml(item.funcionario_nome || 'Não identificado')}</td>
                <td data-label="Dispositivo">${escHtml(item.dispositivo_nome || item.identificador_unico || '-')}</td>
                <td data-label="Validação">${statusBadge(item.validacao_status)}</td>
                <td data-label="GPS">${locationCell(item)}</td>
                <td data-label="Revisão">${reviewCell(item)}</td>
                <td data-label="Aplicação">${statusBadge(item.status_aplicacao)}</td>
                <td data-label="Detalhes" class="text-end text-nowrap">${batidaDetailsButtons(item)}</td>
                <td data-label="Ação" class="text-end text-nowrap">
                    <div class="piloto-actions">
                        <button class="btn btn-sm btn-outline-success" ${appActionAttrs('reviewBatida', [Number(item.id), 'aprovada'])} title="Aprovar e aplicar no ponto" aria-label="Aprovar e aplicar no ponto"><i class="bi bi-check2"></i></button>
                        <button class="btn btn-sm btn-outline-warning" ${appActionAttrs('reviewBatida', [Number(item.id), 'rejeitada'])} title="Rejeitar" aria-label="Rejeitar"><i class="bi bi-x-lg"></i></button>
                        <button class="btn btn-sm btn-outline-danger" ${appActionAttrs('deleteBatida', [Number(item.id), item.status_revisao || ''])} title="Excluir" aria-label="Excluir"><i class="bi bi-trash3"></i></button>
                    </div>
                </td>
            </tr>
        `;
    }).join('') : `<tr><td colspan="9" class="piloto-empty">${
        mobileHistoryMode === 0
            ? 'Nenhuma batida registrada hoje.'
            : 'Nenhuma batida registrada no período.'
    }</td></tr>`;

    document.getElementById('tbody-sync').innerHTML = syncList.length ? syncList.map(item => `
        <tr>
            <td data-label="Fim">${escHtml(item.fim_em || item.inicio_em || '-')}</td>
            <td data-label="Dispositivo">${escHtml(item.dispositivo_nome || item.identificador_unico || '-')}</td>
            <td data-label="Enviado">${Number(item.total_enviado || 0)}</td>
            <td data-label="Aceito">${Number(item.total_aceito || 0)}</td>
            <td data-label="Rejeitado">${Number(item.total_rejeitado || 0)}</td>
            <td data-label="IP">${escHtml(item.ip_origem || '-')}</td>
            <td data-label="Erro">${escHtml(item.erro || '-')}</td>
        </tr>
    `).join('') : '<tr><td colspan="7" class="piloto-empty">Nenhuma sincronização registrada.</td></tr>';

    document.getElementById('tbody-diagnosticos').innerHTML = diagnosticList.length ? diagnosticList.map(item => {
        const details = item.detalhes || {};
        const detailText = details.mensagem || details.erro || details.status
            || Object.entries(details).map(([key, value]) => `${key}: ${value}`).join(' | ')
            || '-';
        return `<tr>
            <td data-label="Data">${escHtml(item.criado_dispositivo_em || item.recebido_em || '-')}</td>
            <td data-label="Dispositivo">${escHtml(item.dispositivo_nome || item.identificador_unico || '-')}<div class="small text-muted">${escHtml(item.app_versao || '-')}</div></td>
            <td data-label="Nível">${statusBadge(item.nivel || 'info')}</td>
            <td data-label="Evento"><code>${escHtml(item.evento || '-')}</code></td>
            <td data-label="UUID"><code>${escHtml(item.uuid_batida || '-')}</code></td>
            <td data-label="Fila">${item.fila_pendente == null ? '-' : Number(item.fila_pendente)}</td>
            <td data-label="Conexão">${escHtml(item.modo_conexao || '-')}</td>
            <td data-label="Detalhes" class="small">${escHtml(detailText)}</td>
        </tr>`;
    }).join('') : '<tr><td colspan="8" class="piloto-empty">Nenhum diagnóstico recebido dos quiosques.</td></tr>';
}

function releaseBoolBadge(value) {
    return value
        ? '<span class="badge text-bg-success">ok</span>'
        : '<span class="badge text-bg-warning">pendente</span>';
}

function renderApkRelease(release) {
    const container = document.getElementById('apk-release-control');
    if (!container) return;
    const criterios = release.criterios || {};
    const rollback = release.rollback || {};
    const aceites = release.aceites || {};
    const simulacoes = release.simulacoes || [];
    const pendencias = release.pendencias || [];
    const criterioHtml = Object.entries(criterios).map(([key, value]) => `
        <div class="d-flex justify-content-between gap-2 border-bottom py-1">
            <span class="small">${escHtml(key.replaceAll('_', ' '))}</span>
            ${releaseBoolBadge(value)}
        </div>
    `).join('');
    const aceiteHtml = Object.values(aceites).map(item => `
        <div class="border rounded p-2">
            <div class="d-flex justify-content-between gap-2">
                <span class="fw-semibold small">${escHtml(item.area || '')}</span>
                <span class="badge text-bg-${item.status === 'aprovado' ? 'success' : (item.status === 'reprovado' ? 'danger' : 'warning')}">${escHtml(item.status || 'pendente')}</span>
            </div>
            <div class="small text-muted">${escHtml(item.responsavel || 'Sem responsável')}</div>
            ${item.status !== 'aprovado' ? `<button class="btn btn-outline-primary btn-sm mt-2" ${appActionAttrs('registrarApkAceite', [item.area || ''])}>Registrar aceite</button>` : ''}
        </div>
    `).join('');
    container.innerHTML = `
        <div class="col-lg-4">
            <div class="border rounded p-3 h-100">
                <div class="d-flex justify-content-between align-items-center mb-2">
                    <div class="fw-bold">Status da publicação</div>
                    <span class="badge text-bg-${release.status === 'ok' ? 'success' : 'warning'}">${escHtml(release.status || 'pendente')}</span>
                </div>
                ${criterioHtml}
                ${pendencias.length ? `<div class="small text-warning mt-2">Pendências: ${escHtml(pendencias.join(', '))}</div>` : ''}
            </div>
        </div>
        <div class="col-lg-4">
            <div class="border rounded p-3 h-100">
                <div class="fw-bold mb-2">Rollback preservado</div>
                <div class="small text-muted mb-2">Portal: ${(rollback.portal || []).length} arquivo(s) anterior(es)</div>
                <div class="small text-muted mb-2">Ponto: ${(rollback.ponto || []).length} arquivo(s) anterior(es)</div>
                <div class="fw-bold mt-3 mb-2">Simulações</div>
                <div class="small text-muted">${simulacoes.length ? `${simulacoes.length} registro(s)` : 'Nenhuma simulação registrada'}</div>
            </div>
        </div>
        <div class="col-lg-4">
            <div class="border rounded p-3 h-100">
                <div class="fw-bold mb-2">Aceites</div>
                <div class="d-flex flex-column gap-2">${aceiteHtml || '<div class="text-muted small">Sem áreas configuradas.</div>'}</div>
            </div>
        </div>
    `;
}

async function registrarApkSimulacao(acao) {
    const release = apkReleaseCache || {};
    const rollback = release.rollback || {};
    const destinoRollback = ((rollback.ponto || [])[0] || {}).version || '';
    const versaoDestino = acao === 'rollback' ? destinoRollback : EXPECTED_APK_VERSIONS.ponto;
    const observacao = await showPrompt(
        acao === 'rollback'
            ? 'Observação da simulação de rollback no aparelho autorizado:'
            : 'Observação da simulação de atualização no aparelho autorizado:',
        acao === 'rollback' ? 'Rollback validado em aparelho autorizado.' : 'Atualização validada em aparelho autorizado.'
    );
    if (observacao === null) return;
    try {
        const data = await fetch('/api/v1/dispositivos/apks/release/simulacoes', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({
                apk_tipo: 'ponto',
                acao_simulada: acao,
                resultado: 'ok',
                versao_origem: EXPECTED_APK_VERSIONS.ponto,
                versao_destino: versaoDestino,
                observacao
            })
        }).then(readJson);
        apkReleaseCache = data.release;
        renderApkRelease(apkReleaseCache);
        showPilotoAlert('Simulação de APK registrada.');
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

async function registrarApkAceite(area) {
    const responsavel = await showPrompt(`Responsável pelo aceite ${area}:`, '');
    if (responsavel === null) return;
    const observacao = await showPrompt('Observação do aceite:', 'Aceite registrado após conferência do procedimento.');
    if (observacao === null) return;
    try {
        const data = await fetch('/api/v1/dispositivos/apks/release/aceites', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({area, status: 'aprovado', responsavel, observacao})
        }).then(readJson);
        apkReleaseCache = data.release;
        renderApkRelease(apkReleaseCache);
        showPilotoAlert('Aceite registrado.');
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

async function saveDevice() {
    const body = {
        nome: document.getElementById('device-name').value.trim(),
        identificador_unico: document.getElementById('device-uid').value.trim(),
        chave: document.getElementById('device-key').value.trim(),
        local_instalacao: document.getElementById('device-local').value.trim(),
        gps_modo: document.getElementById('device-gps-fixo').checked ? 'fixo' : 'sempre',
        modo_kiosk: document.getElementById('device-modo-kiosk').checked,
    };
    try {
        const data = await fetch('/api/v1/dispositivos', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify(body)
        }).then(readJson);
        if (!body.chave && data.codigo_pareamento) {
            document.getElementById('pairing-box').classList.remove('d-none');
            document.getElementById('pairing-code').textContent = data.codigo_pareamento;
            document.getElementById('pairing-qr-payload').textContent = data.qr_payload || '';
            showPilotoAlert('Dispositivo salvo. Use o código de pareamento exibido no tablet.', 'warning');
        } else {
            document.getElementById('pairing-box').classList.add('d-none');
            showPilotoAlert('Dispositivo salvo.');
        }
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

function toggleMobileHistory() {
    // Ciclo: hoje → 3 dias → completo → hoje
    mobileHistoryMode = (Number(mobileHistoryMode || 0) + 1) % 3;
    loadPiloto().catch(error => showPilotoAlert(error.message, 'danger'));
}

function togglePendingPunches() {
    showPendingPunches = !showPendingPunches;
    loadPiloto().catch(error => showPilotoAlert(error.message, 'danger'));
}

async function renameDevice(dispositivoId) {
    const item = deviceCache.find(device => Number(device.id) === Number(dispositivoId)) || {};
    const nome = await showPrompt('Novo nome do dispositivo:', item.nome || '');
    if (nome === null) return;
    const local = await showPrompt('Local/descrição do dispositivo:', item.local_instalacao || '');
    if (local === null) return;
    try {
        await fetch(`/api/v1/dispositivos/${Number(dispositivoId)}`, {
            method: 'PATCH',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({nome: nome.trim(), local_instalacao: local.trim()})
        }).then(readJson);
        showPilotoAlert('Dispositivo atualizado.');
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

async function regenerateDeviceCode(dispositivoId) {
    if (!await showConfirm('Gerar um novo código para este dispositivo? Quem estiver pareado com o código antigo precisará parear novamente.')) return;
    try {
        const data = await fetch(`/api/v1/dispositivos/${Number(dispositivoId)}/credenciais`, {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({})
        }).then(readJson);
        document.getElementById('pairing-box').classList.remove('d-none');
        document.getElementById('pairing-code').textContent = data.codigo_pareamento || '----';
        document.getElementById('pairing-qr-payload').textContent = data.qr_payload || '';
        showPilotoAlert('Novo código gerado para o dispositivo.', 'warning');
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

async function setDeviceGpsMode(dispositivoId, gpsModo, redefinir = false) {
    const mensagem = gpsModo === 'fixo'
        ? (redefinir
            ? 'Redefinir a localização fixa? O tablet solicitará GPS novamente na próxima batida.'
            : 'Ativar GPS fixo? O tablet capturará a localização na primeira batida e a reutilizará nas próximas.')
        : 'Voltar a solicitar GPS em todas as batidas deste dispositivo?';
    if (!await showConfirm(mensagem)) return;
    try {
        await fetch(`/api/v1/dispositivos/${Number(dispositivoId)}/gps`, {
            method: 'PATCH',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({gps_modo: gpsModo, redefinir})
        }).then(readJson);
        showPilotoAlert(
            gpsModo === 'fixo'
                ? 'GPS fixo ativado. A próxima batida definirá a localização do tablet.'
                : 'GPS obrigatório em todas as batidas ativado.'
        );
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

async function setDeviceTerminalMode(dispositivoId, modoKiosk) {
    const mensagem = modoKiosk
        ? 'Ativar modo terminal exclusivo? O aparelho solicitará tela cheia e orientação vertical.'
        : 'Desativar o modo terminal exclusivo deste dispositivo?';
    if (!await showConfirm(mensagem)) return;
    try {
        await fetch(`/api/v1/dispositivos/${Number(dispositivoId)}/terminal`, {
            method: 'PATCH',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({modo_kiosk: Boolean(modoKiosk)})
        }).then(readJson);
        showPilotoAlert(modoKiosk
            ? 'Modo terminal exclusivo ativado: tela cheia e orientação vertical.'
            : 'Modo terminal exclusivo desativado.');
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

async function addFuncionario() {
    const funcionarioId = document.getElementById('funcionario-id').value;
    if (!funcionarioId) {
        showPilotoAlert('Selecione um funcionário para autorizar.', 'warning');
        return;
    }
    try {
        await fetch('/api/v1/dispositivos/funcionarios', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({funcionario_id: funcionarioId})
        }).then(readJson);
        showPilotoAlert('Funcionário autorizado no ponto mobile.');
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

async function requestDeviceSync(dispositivoId) {
    const id = Number(dispositivoId);
    const item = deviceCache.find(device => Number(device.id) === id);
    if (!Number.isInteger(id) || id <= 0) {
        showPilotoAlert('Dispositivo inválido para solicitar a sincronização.', 'danger');
        return;
    }
    if (remoteSyncIsActive(item?.sync_remoto)) {
        showPilotoAlert('Este dispositivo já possui uma solicitação de sincronização ativa.', 'warning');
        return;
    }

    const button = document.querySelector(`[data-sync-device-id="${id}"]`);
    if (button) {
        button.disabled = true;
        button.setAttribute('aria-disabled', 'true');
        button.setAttribute('aria-busy', 'true');
        button.innerHTML = '<span class="spinner-border spinner-border-sm me-1" aria-hidden="true"></span>Solicitando...';
    }

    try {
        await fetch(`/api/v1/dispositivos/${encodeURIComponent(id)}/sincronizacoes/solicitacoes`, {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken || ''},
            body: JSON.stringify({})
        }).then(readJson);
        showPilotoAlert('Sincronização solicitada. O quiosque receberá o comando quando consultar o servidor.');
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message || 'Não foi possível solicitar a sincronização.', 'danger');
        if (button && button.isConnected) {
            button.disabled = false;
            button.removeAttribute('aria-disabled');
            button.removeAttribute('aria-busy');
            button.innerHTML = '<i class="bi bi-cloud-arrow-up me-1" aria-hidden="true"></i>Solicitar sincronização';
        }
    }
}

async function revokeFuncionario(funcionarioId, nome) {
    const confirmado = await showConfirm(
        `Revogar o acesso de ${nome || 'este funcionário'} ao ponto mobile? `
        + 'A biometria atual será eliminada e uma nova autorização exigirá outro cadastro facial.'
    );
    if (!confirmado) return;
    try {
        await fetch(`/api/v1/dispositivos/funcionarios/${Number(funcionarioId)}/revogacao`, {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({})
        }).then(readJson);
        showPilotoAlert('Acesso revogado. A identidade facial deverá ser cadastrada novamente.', 'warning');
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

function fileToDataUrl(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(new Error('Erro ao ler imagem.'));
        reader.readAsDataURL(file);
    });
}

async function compressFaceDataUrl(dataUrl, maxSide = 960, quality = 0.8) {
    if (!dataUrl || typeof dataUrl !== 'string') return dataUrl;
    return new Promise((resolve) => {
        const img = new Image();
        img.onload = () => {
            try {
                let { width, height } = img;
                const scale = Math.min(1, maxSide / Math.max(width, height || 1));
                width = Math.max(1, Math.round(width * scale));
                height = Math.max(1, Math.round(height * scale));
                const canvas = document.createElement('canvas');
                canvas.width = width;
                canvas.height = height;
                canvas.getContext('2d').drawImage(img, 0, 0, width, height);
                resolve(canvas.toDataURL('image/jpeg', quality));
            } catch (_err) {
                resolve(dataUrl);
            }
        };
        img.onerror = () => resolve(dataUrl);
        img.src = dataUrl;
    });
}

function renderRecadastroPlano(funcList, biometriaList) {
    const byId = new Map((biometriaList || []).map(item => [Number(item.funcionario_id_sistema), item]));
    const rows = (funcList || []).map(item => {
        const fid = Number(item.funcionario_id_sistema);
        const bio = byId.get(fid);
        let situacao = 'Ok';
        let badge = 'text-bg-success';
        if (!bio || String(bio.status || '').toLowerCase() !== 'ativo') {
            situacao = 'Sem biometria';
            badge = 'text-bg-danger';
        }
        return {
            fid,
            nome: item.nome || `ID ${fid}`,
            cargo: item.cargo || '',
            situacao,
            badge,
            precisa: situacao !== 'Ok',
        };
    });
    const sem = rows.filter(r => r.situacao === 'Sem biometria').length;
    const ok = rows.filter(r => !r.precisa).length;
    const kpiSem = document.getElementById('kpi-recadastro-sem');
    const kpiOk = document.getElementById('kpi-recadastro-ok');
    if (kpiSem) kpiSem.textContent = String(sem);
    if (kpiOk) kpiOk.textContent = String(ok);
    const tbody = document.getElementById('tbody-recadastro');
    if (!tbody) return;
    const pendentes = rows.filter(r => r.precisa);
    tbody.innerHTML = pendentes.length
        ? pendentes.map(r => `
            <tr>
                <td data-label="Funcionário" class="fw-semibold app-card-title">${escHtml(r.nome)}
                    <div class="small text-muted">${escHtml(r.cargo || '')}</div>
                </td>
                <td data-label="Situação"><span class="badge ${r.badge}">${escHtml(r.situacao)}</span></td>
                <td data-label="Ação" class="text-end app-card-actions">
                    <button type="button" class="btn btn-sm btn-outline-primary"
                            ${appActionAttrs('abrirRecadastroFacial', [r.fid])}
                            title="Abrir recadastro">
                        <i class="bi bi-camera me-1"></i>Recadastrar
                    </button>
                </td>
            </tr>
        `).join('')
        : '<tr><td colspan="3" class="piloto-empty">Nenhum recadastro pendente entre os autorizados.</td></tr>';
}

function abrirRecadastroFacial(funcionarioId) {
    setPilotoSection('biometria');
    const select = document.getElementById('face-funcionario');
    if (select) {
        select.value = String(funcionarioId);
        if (select.value !== String(funcionarioId)) {
            // tenta casar por option value numerico
            [...select.options].forEach(opt => {
                if (Number(opt.value) === Number(funcionarioId)) select.value = opt.value;
            });
        }
        select.focus();
    }
    const panel = document.getElementById('painel-cadastro-facial');
    if (panel) panel.scrollIntoView({behavior: 'smooth', block: 'start'});
    const file = document.getElementById('face-file');
    if (file) {
        file.value = '';
        setTimeout(() => file.focus(), 200);
    }
    updateFaceFileLabels();
    showPilotoAlert('Funcionário selecionado. Escolha a foto e clique em Salvar cadastro.', 'info');
}

function updateFaceFileLabels() {
    const f1 = document.getElementById('face-file');
    const l1 = document.getElementById('face-file-label');
    if (l1) l1.textContent = f1 && f1.files[0] ? f1.files[0].name : 'Nenhum arquivo';
}

async function saveFace() {
    const funcionarioId = document.getElementById('face-funcionario').value;
    const file = document.getElementById('face-file').files[0];
    if (!funcionarioId) {
        showPilotoAlert('Selecione o funcionário na lista acima.', 'warning');
        return;
    }
    if (!file) {
        showPilotoAlert('Selecione a foto frontal do rosto.', 'warning');
        return;
    }
    const btn = document.getElementById('btn-save-face');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Salvando...';
    }
    try {
        showPilotoAlert('Processando e comprimindo a foto...', 'info');
        const fotoDataUrl = await compressFaceDataUrl(await fileToDataUrl(file));
        const response = await fetch('/api/v1/dispositivos/biometrias', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken || ''
            },
            body: JSON.stringify({
                funcionario_id: Number(funcionarioId),
                foto_data_url: fotoDataUrl
            }),
            timeoutMs: 120000
        });
        if (!response) {
            throw new Error('Falha de rede ao enviar as fotos. Tente novamente com imagens menores.');
        }
        await readJson(response);
        document.getElementById('face-file').value = '';
        updateFaceFileLabels();
        showPilotoAlert('Cadastro/recadastro facial salvo.', 'success');
        await loadPiloto();
    } catch (error) {
        const msg = error && error.message ? error.message : 'Erro ao salvar o cadastro facial.';
        showPilotoAlert(msg, 'danger');
        console.error('saveFace', error);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-person-bounding-box me-1"></i>Salvar cadastro';
        }
    }
}

async function deleteFace(funcionarioId) {
    if (!await showConfirm('Excluir definitivamente a biometria facial e o arquivo deste funcionário?')) return;
    try {
        await fetch(`/api/v1/dispositivos/biometrias/${encodeURIComponent(funcionarioId)}`, {
            method: 'DELETE',
            headers: {'X-CSRFToken': window.csrfToken}
        }).then(readJson);
        showPilotoAlert('Biometria facial excluída.');
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

async function revokeDevice(id) {
    if (!await showConfirm('Revogar este dispositivo?')) return;
    try {
        await fetch(`/api/v1/dispositivos/${encodeURIComponent(id)}/revogacao`, {
            method: 'POST',
            headers: {'X-CSRFToken': window.csrfToken}
        }).then(readJson);
        showPilotoAlert('Dispositivo revogado.');
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

async function deleteDevice(id) {
    if (!await showConfirm('Excluir este dispositivo? Se ele tiver batidas registradas, o sistema vai bloquear para preservar o histórico.')) return;
    try {
        await fetch(`/api/v1/dispositivos/${encodeURIComponent(id)}`, {
            method: 'DELETE',
            headers: {'X-CSRFToken': window.csrfToken}
        }).then(readJson);
        showPilotoAlert('Dispositivo excluído.');
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

async function reviewBatida(id, status) {
    if (status === 'aprovada' && !await showConfirm(
        'Confirmar a aprovação desta batida externa? Ela será aplicada ao registro oficial e ficará vinculada ao seu usuário.'
    )) return;
    const observacao = status === 'rejeitada'
        ? await showPrompt('Motivo da rejeição:', 'Rejeitada pelo administrador no ponto mobile.')
        : 'Aprovada pelo administrador no ponto mobile.';
    if (observacao === null) return;
    try {
        await fetch(`/api/v1/dispositivos/batidas/${encodeURIComponent(id)}/revisao`, {
            method: 'PATCH',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({
                status_revisao: status,
                motivo_rejeicao: status === 'rejeitada' ? observacao : '',
                observacao
            })
        }).then(readJson);
        showPilotoAlert('Revisão atualizada.');
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

async function deleteBatida(id, status) {
    const rejeitada = status === 'rejeitada';
    const message = rejeitada
        ? 'Excluir definitivamente esta batida rejeitada?'
        : 'Excluir definitivamente esta batida? Use rejeitar quando quiser manter historico.';
    if (!await showConfirm(message)) return;
    try {
        await fetch(`/api/v1/dispositivos/batidas/${encodeURIComponent(id)}`, {
            method: 'DELETE',
            headers: {'X-CSRFToken': window.csrfToken}
        }).then(readJson);
        showPilotoAlert('Batida excluida.');
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

async function resolveMappingDivergence(id) {
    const select = document.getElementById(`divergencia-campo-${id}`);
    if (!select) return;
    try {
        await fetch(`/api/v1/dispositivos/divergencias-mapeamento/${encodeURIComponent(id)}`, {
            method: 'PATCH',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({campo: select.value})
        }).then(readJson);
        showPilotoAlert('Batida vinculada ao campo oficial.');
        await loadPiloto();
    } catch (error) {
        showPilotoAlert(error.message, 'danger');
    }
}

document.getElementById('btn-save-device').addEventListener('click', saveDevice);
document.getElementById('btn-add-funcionario').addEventListener('click', addFuncionario);
document.getElementById('btn-save-face').addEventListener('click', (event) => {
    event.preventDefault();
    saveFace();
});
['face-file'].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener('change', updateFaceFileLabels);
});
// Expor ao window para o despachante de data-app-action (app-events.js)
Object.assign(window, {
    filtrarBatidasPiloto,
    limparFiltroBatidasPiloto,
    mostrarFotoBatida,
    mostrarFotoEvidenciaBatida,
    mostrarLocalBatida,
    loadPiloto,
    togglePendingPunches,
    toggleMobileHistory,
    reviewBatida,
    deleteBatida
});

initPilotoSubnav();
updateFaceFileLabels();
loadPiloto().catch(error => showPilotoAlert(error.message, 'danger'));
