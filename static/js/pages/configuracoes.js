/* ── Controle de funcionalidades online ─────────────────────────────────
   Se FOLHA_PONTO_ENABLE_ONLINE_FEATURES=false, as funções abaixo apenas
   mostram aviso e não fazem chamadas de rede. Em true (padrão), consultam o
   endpoint local, que faz a chamada externa no servidor (CSP connect-src 'self').
*/

function isOnlineFeaturesEnabled() {
    return window.FOLHA_PONTO_ENABLE_ONLINE_FEATURES === true;
}

async function buscarCNPJ() {
    const input = document.getElementById('cfg-cnpj');
    let cnpj = input.value.replace(/\D/g, '');

    if (cnpj.length !== 14) {
        showToast('Por favor, digite um CNPJ válido com 14 números.', 'warning');
        input.focus();
        return;
    }

    if (!isOnlineFeaturesEnabled()) {
        showToast('Busca de CNPJ desativada (modo local/offline). Preencha os dados manualmente.', 'info', 7000);
        return;
    }

    const dados = await consultarCadastro('/api/v1/configuracao/busca-cnpj', { cnpj: cnpj }, 'CNPJ');
    if (!dados) return;
    preencherCampos({
        'cfg-nome': dados.nome,
        'cfg-endereco': dados.endereco,
        'cfg-cidade': dados.cidade,
        'cfg-estado': dados.estado,
        'cfg-cep': dados.cep,
        'cfg-tel': dados.telefone,
        'cfg-email': dados.email,
    });
    formatarCEP(document.getElementById('cfg-cep'));
    formatarTelefone(document.getElementById('cfg-tel'));
    showToast('Dados do CNPJ preenchidos. Confira e salve.', 'success');
}

// Envia só o identificador ao endpoint local; retorna payload.data ou null.
async function consultarCadastro(url, corpo, rotulo) {
    showToast('Consultando ' + rotulo + '...', 'info', 3000);
    try {
        const r = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(corpo)
        });
        const payload = await r.json().catch(() => ({}));
        if (!r.ok || payload.ok === false) {
            showToast((payload.error && payload.error.message) || ('Falha ao consultar ' + rotulo + '.'), 'warning', 7000);
            return null;
        }
        return payload.data || (showToast('Nenhum dado encontrado para ' + rotulo + '.', 'warning', 7000), null);
    } catch (e) {
        showToast('Falha de conexão ao consultar ' + rotulo + '. Preencha manualmente.', 'error', 7000);
        return null;
    }
}

// Preenche apenas valores retornados, sem apagar o que o usuário já digitou.
function preencherCampos(mapa) {
    Object.keys(mapa).forEach(function (id) {
        const el = document.getElementById(id);
        if (el && mapa[id]) el.value = mapa[id];
    });
}

async function buscarCEP() {
    const input = document.getElementById('cfg-cep');
    let cep = input.value.replace(/\D/g, '');

    if (cep.length !== 8) {
        showToast('Por favor, digite um CEP válido com 8 números.', 'warning');
        input.focus();
        return;
    }

    if (!isOnlineFeaturesEnabled()) {
        showToast('Busca de CEP desativada (modo local/offline). Preencha endereço, cidade e estado manualmente.', 'info', 7000);
        return;
    }

    const dados = await consultarCadastro('/api/v1/configuracao/busca-cep', { cep: cep }, 'CEP');
    if (!dados) return;
    preencherCampos({
        'cfg-endereco': dados.endereco,
        'cfg-cidade': dados.cidade,
        'cfg-estado': dados.estado,
    });
    showToast('Endereço preenchido pelo CEP. Confira o número e salve.', 'success');
}

async function importarFeriadosNacionais() {
    // Em produção a importação deve funcionar sempre; o backend valida a origem.
    // A antiga mensagem "modo local/offline" era enganosa em ambiente de servidor.
    const anoInput = document.getElementById('cfg-feriados-ano');
    const ano = anoInput ? parseInt(anoInput.value, 10) : new Date().getFullYear();
    if (!ano || ano < 2000 || ano > 2100) {
        showToast('Ano inválido (2000-2100).', 'warning', 5000);
        return;
    }

    showToast('Importando feriados nacionais...', 'info', 3000);
    try {
        const r = await fetch('/api/v1/configuracao/feriados-importar', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ano: ano })
        });
        const payload = await r.json();
        if (!r.ok) {
            showToast(payload.message || payload.error || 'Falha na importação.', 'danger', 8000);
            return;
        }
        showToast(payload.message || 'Feriados importados.', 'success', 5000);
        // Recarregar lista de feriados
        if (typeof loadFeriados === 'function') loadFeriados(ano);
    } catch (e) {
        showToast('Erro de rede ao importar feriados.', 'danger', 5000);
    }
}

async function loadCfg() {
    const r = await fetch('/api/v1/configuracao/empresa');
    if (!r.ok) return;
    const payload = await r.json();
    const d = payload.data || {};
    document.getElementById('cfg-nome').value     = d.nome     || '';
    document.getElementById('cfg-cnpj').value     = d.cnpj     || '';
    document.getElementById('cfg-endereco').value = d.endereco || '';
    document.getElementById('cfg-cidade').value   = d.cidade   || '';
    document.getElementById('cfg-estado').value   = d.estado   || '';
    document.getElementById('cfg-cep').value      = d.cep      || '';
    document.getElementById('cfg-tel').value      = d.telefone || '';
    document.getElementById('cfg-email').value    = d.email    || '';
    if (d.logo_path) {
        const logoPreview = document.getElementById('logo-preview-img');
        logoPreview.src = d.logo_path;
        logoPreview.hidden = false;
        document.getElementById('logo-preview-text').hidden = true;
    }
}

function statusText(ok) {
    return ok ? 'OK' : 'Pendente';
}

function showPathsAlert(message, type = 'success') {
    const alert = document.getElementById('alert-paths');
    alert.className = `alert alert-${type}`;
    alert.innerHTML = escHtml(message);
    alert.classList.remove('d-none');
}

async function loadRuntimeConfig() {
    try {
        const r = await fetch('/api/v1/configuracao');
        if (!r.ok) throw new Error('Erro ao carregar caminhos');
        const payload = await r.json();
        const data = payload.data || {};
        document.getElementById('path-db').value = data.database.configured_path || '';
        document.getElementById('path-backup').value = data.backup.configured_path || '';
        document.getElementById('path-db-active').textContent = data.database.active_path || '-';
        document.getElementById('path-backup-active').textContent = data.backup.active_path || '-';
        document.getElementById('shortcut-startup').textContent = statusText(data.shortcuts.startup_installed);
        document.getElementById('shortcut-desktop').textContent = statusText(data.shortcuts.desktop_shortcut_exists);
        document.getElementById('shortcut-taskbar').textContent = statusText(data.shortcuts.taskbar_shortcut_exists);
    } catch (e) {
        showPathsAlert(e.message || 'Erro ao carregar caminhos.', 'danger');
    }
}

function showJornadaAlert(message, type = 'success') {
    const box = document.getElementById('alert-jornada');
    if (!box) return;
    box.className = `alert alert-${type}`;
    box.textContent = message;
    box.classList.remove('d-none');
    setTimeout(() => box.classList.add('d-none'), 3500);
}

function minutosDe(hhmm) {
    if (!hhmm || !String(hhmm).includes(':')) return null;
    const [h, m] = String(hhmm).split(':').map(Number);
    if (Number.isNaN(h) || Number.isNaN(m)) return null;
    return h * 60 + m;
}

function fmtDuracao(min) {
    if (min == null || min < 0) return '—';
    const h = Math.floor(min / 60);
    const m = min % 60;
    return `${h}h${String(m).padStart(2, '0')}`;
}

function atualizarResumoJornada() {
    const e1 = document.getElementById('jornada-entrada1')?.value || '';
    const s1 = document.getElementById('jornada-saida1')?.value || '';
    const e2 = document.getElementById('jornada-entrada2')?.value || '';
    const s2 = document.getElementById('jornada-saida2')?.value || '';
    const resumo = document.getElementById('jornada-resumo-texto');
    const intervalo = document.getElementById('jornada-resumo-intervalo');
    if (!resumo || !intervalo) return;

    const me1 = minutosDe(e1), ms1 = minutosDe(s1), me2 = minutosDe(e2), ms2 = minutosDe(s2);
    const manha = (me1 != null && ms1 != null && ms1 > me1) ? (ms1 - me1) : 0;
    const tarde = (me2 != null && ms2 != null && ms2 > me2) ? (ms2 - me2) : 0;
    const almoco = (ms1 != null && me2 != null && me2 > ms1) ? (me2 - ms1) : null;

    if (!manha && !tarde) {
        resumo.textContent = 'Preencha os horários da manhã e/ou da tarde.';
        intervalo.textContent = '';
        return;
    }
    const partes = [];
    if (manha) partes.push(`Manhã ${e1}–${s1} (${fmtDuracao(manha)})`);
    if (tarde) partes.push(`Tarde ${e2}–${s2} (${fmtDuracao(tarde)})`);
    resumo.textContent = partes.join(' · ') + ` · Total ${fmtDuracao(manha + tarde)}`;
    intervalo.textContent = almoco != null
        ? `Intervalo / almoço: ${s1}–${e2} (${fmtDuracao(almoco)})`
        : 'Intervalo: preencha saída da manhã e entrada da tarde.';
}

function aplicarModeloJornada(tipo) {
    const modelos = {
        comercial: { e1: '08:00', s1: '12:00', e2: '13:30', s2: '18:00' },
        industrial: { e1: '07:30', s1: '11:45', e2: '13:30', s2: '18:00' },
        flex: { e1: '08:00', s1: '12:00', e2: '', s2: '' }
    };
    const m = modelos[tipo] || modelos.industrial;
    document.getElementById('jornada-entrada1').value = m.e1;
    document.getElementById('jornada-saida1').value = m.s1;
    document.getElementById('jornada-entrada2').value = m.e2;
    document.getElementById('jornada-saida2').value = m.s2;
    atualizarResumoJornada();
}

async function loadJornadaConfig() {
    try {
        const response = await fetch('/api/v1/configuracao/jornada');
        const payload = await response.json().catch(() => ({}));
        const data = payload.data || {};
        if (!response.ok) throw new Error(payload.error?.message || 'Erro ao carregar jornada.');
        document.getElementById('jornada-entrada1').value = data.entrada1 || '07:30';
        document.getElementById('jornada-saida1').value = data.saida1 || '11:45';
        document.getElementById('jornada-entrada2').value = data.entrada2 || '13:30';
        document.getElementById('jornada-saida2').value = data.saida2 || '18:00';
        atualizarResumoJornada();
    } catch (e) {
        showJornadaAlert(e.message || 'Erro ao carregar jornada.', 'danger');
    }
}

document.getElementById('btn-save-jornada')?.addEventListener('click', async () => {
    try {
        const response = await fetch('/api/v1/configuracao/jornada', {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken
            },
            body: JSON.stringify({
                entrada1: document.getElementById('jornada-entrada1').value,
                saida1: document.getElementById('jornada-saida1').value,
                entrada2: document.getElementById('jornada-entrada2').value,
                saida2: document.getElementById('jornada-saida2').value
            })
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok || data.ok === false) throw new Error(data.error?.message || 'Erro ao salvar jornada.');
        showJornadaAlert('Jornada padrão salva com sucesso.', 'success');
        loadJornadaConfig();
    } catch (e) {
        showJornadaAlert(e.message || 'Erro ao salvar jornada.', 'danger');
    }
});

function showBhPoliticaAlert(msg, type) {
    const box = document.getElementById('alert-bh-politica');
    if (!box) return;
    box.className = `alert alert-${type || 'info'}`;
    box.textContent = msg || '';
    box.classList.remove('d-none');
}

async function loadPoliticaBancoHoras() {
    try {
        const r = await fetch('/api/v1/configuracao/time-bank-policy');
        const payload = await r.json().catch(() => ({}));
        const data = payload.data || {};
        if (!r.ok) throw new Error(payload.error?.message || 'Erro ao carregar política');
        const p = data.politica || {};
        const tipo = document.getElementById('bh-tipo-acordo');
        const val = document.getElementById('bh-validade-meses');
        const obs = document.getElementById('bh-observacao');
        const meta = document.getElementById('bh-politica-meta');
        if (tipo) tipo.value = p.tipo_acordo || 'individual';
        if (val) val.value = p.validade_meses || 6;
        if (obs) obs.value = p.observacao || '';
        if (meta) {
            meta.textContent = [
                p.base_legal || '',
                p.atualizado_em ? `Atualizado em ${p.atualizado_em}` : '',
                p.atualizado_por ? `por ${p.atualizado_por}` : '',
                p.alerta_legal || '',
            ].filter(Boolean).join(' · ');
        }
    } catch (e) {
        showBhPoliticaAlert(e.message || 'Erro ao carregar política de BH.', 'danger');
    }
}

async function salvarPoliticaBancoHoras() {
    try {
        const r = await fetch('/api/v1/configuracao/time-bank-policy', {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken
            },
            body: JSON.stringify({
                tipo_acordo: document.getElementById('bh-tipo-acordo')?.value || 'individual',
                validade_meses: Number(document.getElementById('bh-validade-meses')?.value || 6),
                observacao: document.getElementById('bh-observacao')?.value || ''
            })
        });
        const payload = await r.json().catch(() => ({}));
        const data = payload.data || {};
        if (!r.ok) throw new Error(payload.error?.message || 'Erro ao salvar');
        showBhPoliticaAlert(data.message || 'Política salva.', 'success');
        loadPoliticaBancoHoras();
    } catch (e) {
        showBhPoliticaAlert(e.message || 'Erro ao salvar política.', 'danger');
    }
}

document.getElementById('bh-tipo-acordo')?.addEventListener('change', (ev) => {
    const val = document.getElementById('bh-validade-meses');
    if (!val) return;
    val.value = ev.target.value === 'coletivo' ? 12 : 6;
});

document.getElementById('btn-save-paths').addEventListener('click', async () => {
    try {
        const response = await fetch('/api/v1/configuracao/caminhos', {
            method: 'PATCH',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken
            },
            body: JSON.stringify({
                database_path: document.getElementById('path-db').value.trim(),
                backup_path: document.getElementById('path-backup').value.trim()
            })
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error?.message || 'Erro ao salvar caminhos');
        showPathsAlert(data.message || 'Caminhos salvos. Reinicie o servidor para aplicar.', 'success');
        loadRuntimeConfig();
    } catch (e) {
        showPathsAlert(e.message || 'Erro ao salvar caminhos.', 'danger');
    }
});

async function shortcutAction(action) {
    try {
        const response = await fetch('/api/v1/configuracao/atalhos', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken
            },
            body: JSON.stringify({action})
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok || data.ok === false) throw new Error(data.error?.message || data.data?.stderr || 'Erro ao executar ação');
        showPathsAlert('Ação executada com sucesso.', 'success');
        loadRuntimeConfig();
    } catch (e) {
        showPathsAlert(e.message || 'Erro ao executar ação.', 'danger');
    }
}

async function apagarLogo() {
    { const _ok = await showConfirm('Deseja remover a logo da empresa?'); if (!_ok) return; }
    const fd = new FormData();
    fd.append('nome',      document.getElementById('cfg-nome').value.trim());
    fd.append('cnpj',      document.getElementById('cfg-cnpj').value.trim());
    fd.append('endereco',  document.getElementById('cfg-endereco').value.trim());
    fd.append('cidade',    document.getElementById('cfg-cidade').value.trim());
    fd.append('estado',    document.getElementById('cfg-estado').value);
    fd.append('cep',       document.getElementById('cfg-cep').value.trim());
    fd.append('telefone',  document.getElementById('cfg-tel').value.trim());
    fd.append('email',     document.getElementById('cfg-email').value.trim());
    fd.append('remover_logo', '1');
    fetch('/api/v1/configuracao/empresa', { method: 'PUT', headers: { 'X-CSRFToken': window.csrfToken }, body: fd }).then(r => {
        if (r.ok) {
            const logoPreview = document.getElementById('logo-preview-img');
            document.getElementById('cfg-logo').value = '';
            logoPreview.removeAttribute('src');
            logoPreview.hidden = true;
            document.getElementById('logo-preview-text').hidden = false;
        }
    });
}

async function loadBackups() {
    try {
        const r = await fetch('/api/v1/configuracao/backups');
        if (!r.ok) throw new Error('Erro ao carregar backups');
        const payload = await r.json();
        const backups = payload.data || [];
        const container = document.getElementById('backup-list');

        if (backups.length === 0) {
            container.innerHTML = '<div class="text-center text-muted py-3"><i class="bi bi-info-circle me-1"></i>Nenhum backup encontrado</div>';
            document.getElementById('backup-summary').textContent = 'Último backup: nenhum backup encontrado.';
            return;
        }

        let html = '';
        backups.forEach(b => {
            html += `
            <div class="backup-item">
                <div class="backup-info">
                    <div class="backup-name">${escHtml(b.filename)}</div>
                    <div class="backup-meta">${escHtml(b.datetime)} • ${escHtml(b.size_kb)} KB • ${b.encrypted ? 'criptografado' : 'SQLite'}</div>
                </div>
                <div class="backup-actions d-flex gap-2">
                    <a class="btn btn-sm btn-outline-secondary" href="/api/v1/configuracao/backups/${encodeURIComponent(b.filename)}/download" title="Baixar backup">
                        <i class="bi bi-download"></i>
                    </a>
                    <button class="btn-restore" data-filename="${escHtml(b.filename)}">
                        <i class="bi bi-arrow-counterclockwise"></i> Restaurar
                    </button>
                </div>
            </div>`;
        });
        container.innerHTML = html;
        const latest = backups[0];
        document.getElementById('backup-summary').innerHTML =
            `Último backup: <strong>${escHtml(latest.datetime)}</strong> • ${escHtml(latest.size_kb)} KB • <code>${escHtml(latest.filename)}</code>`;
        container.querySelectorAll('.btn-restore').forEach(btn => {
            btn.addEventListener('click', () => restoreBackup(btn.dataset.filename || ''));
        });
    } catch (e) {
        console.error(e);
        document.getElementById('backup-list').innerHTML = '<div class="alert alert-danger">Erro ao carregar backups</div>';
    }
}

function renderPendingRestore(pending) {
    const box = document.getElementById('full-backup-pending');
    if (!box) return;
    if (!pending) {
        box.classList.add('d-none');
        return;
    }
    const detail = document.getElementById('full-backup-pending-detail');
    if (detail) {
        const bases = (pending.databases || []).join(', ') || 'banco principal';
        detail.textContent = `Preparada em ${pending.created || '-'} • inclui: ${bases}${pending.env ? ' + .env (chaves)' : ''}`;
    }
    box.classList.remove('d-none');
}

async function restartService() {
    const r = await fetch('/api/v1/configuracao/servico/reiniciar', {
        method: 'POST',
        headers: {'X-CSRFToken': window.csrfToken}
    });
    if (!r.ok) throw new Error('Não foi possível solicitar o reinício.');
    showToast('Reiniciando... aguarde alguns segundos e recarregue a página.', 'info');
}

async function applyPendingRestoreNow() {
    const ok = await showConfirm('Reiniciar a aplicação agora para aplicar a restauração preparada?\n\nA página ficará indisponível por alguns segundos.');
    if (!ok) return;
    try {
        await restartService();
    } catch (e) {
        showToast(e.message, 'danger');
    }
}

async function cancelPendingRestore() {
    const ok = await showConfirm('Cancelar a restauração preparada?\n\nNenhum dado será alterado e o pacote continuará disponível na lista.');
    if (!ok) return;
    try {
        const r = await fetch('/api/v1/configuracao/full-backup/restore/cancel', {
            method: 'POST',
            headers: {'X-CSRFToken': window.csrfToken}
        });
        const payload = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(payload.error?.message || 'Erro ao cancelar restauração');
        showToast(payload.message || 'Restauração cancelada.', 'success');
        renderPendingRestore(null);
        loadFullBackups();
    } catch (e) {
        showToast(e.message, 'danger');
    }
}

async function loadFullBackups() {
    try {
        const r = await fetch('/api/v1/configuracao/full-backup/list');
        if (!r.ok) throw new Error('Erro ao carregar full backups');
        const payload = await r.json();
        const backups = payload.data || [];
        renderPendingRestore(payload.meta ? payload.meta.pending : null);
        const container = document.getElementById('full-backup-list');
        if (!container) return;

        if (backups.length === 0) {
            container.innerHTML = '<div class="text-center text-muted py-3"><i class="bi bi-info-circle me-1"></i>Nenhum full backup encontrado</div>';
            document.getElementById('full-backup-summary').textContent = 'Último full backup: nenhum encontrado.';
            return;
        }

        let html = '';
        backups.forEach(b => {
            html += `
            <div class="backup-item">
                <div class="backup-info">
                    <div class="backup-name">${escHtml(b.filename)}${b.uploaded ? ' <span class="badge text-bg-info ms-1">enviado por você</span>' : ''}</div>
                    <div class="backup-meta">${escHtml(b.mtime)} • ${escHtml(b.size_mb)} MB</div>
                </div>
                <div class="backup-actions d-flex gap-2">
                    <a class="btn btn-sm btn-outline-secondary" href="/api/v1/configuracao/full-backup/download/${encodeURIComponent(b.filename)}" title="Baixar full backup">
                        <i class="bi bi-download"></i>
                    </a>
                    <button class="btn-restore-full" data-filename="${escHtml(b.filename)}">
                        <i class="bi bi-arrow-counterclockwise"></i> Restaurar
                    </button>
                </div>
            </div>`;
        });
        container.innerHTML = html;
        const latest = backups[0];
        document.getElementById('full-backup-summary').innerHTML =
            `Último full backup: <strong>${escHtml(latest.mtime)}</strong> • ${escHtml(latest.size_mb)} MB • <code>${escHtml(latest.filename)}</code>`;
        container.querySelectorAll('.btn-restore-full').forEach(btn => {
            btn.addEventListener('click', () => restoreFullBackup(btn.dataset.filename || ''));
        });
    } catch (e) {
        console.error(e);
        const container = document.getElementById('full-backup-list');
        if (container) container.innerHTML = '<div class="alert alert-danger">Erro ao carregar full backups</div>';
    }
}

async function createFullBackup() {
    const btn = document.getElementById('btn-fazer-full-backup');
    if (!btn) return;
    btn.disabled = true;
    btn.innerHTML = '<i class="bi bi-hourglass-split"></i> Criando...';

    try {
        const r = await fetch('/api/v1/configuracao/full-backup/create', {
            method: 'POST',
            headers: {'X-CSRFToken': window.csrfToken}
        });
        if (!r.ok) throw new Error('Erro ao criar full backup');
        const payload = await r.json();
        const d = {...(payload.data || {}), message: payload.message || ''};

        const alert = document.getElementById('alert-backup');
        alert.className = 'alert alert-success';
        alert.innerHTML = `<i class="bi bi-check-circle-fill me-2"></i>${escHtml(d.message)}<br><small>Arquivo: <code>${escHtml(d.filename)}</code></small>`;
        alert.classList.remove('d-none');

        setTimeout(() => {
            alert.classList.add('d-none');
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-box-seam me-2"></i>Criar Full Backup';
        }, 5000);

        loadFullBackups();
    } catch (e) {
        const alert = document.getElementById('alert-backup');
        alert.className = 'alert alert-danger';
        alert.innerHTML = `<i class="bi bi-exclamation-circle-fill me-2"></i>${escHtml(e.message)}`;
        alert.classList.remove('d-none');
        btn.disabled = false;
        btn.innerHTML = '<i class="bi bi-box-seam me-2"></i>Criar Full Backup';
    }
}

async function restoreFullBackup(filename) {
    const ok = await showConfirm(`Deseja preparar a restauração do FULL BACKUP "${filename}"?\n\nSerão restaurados banco, chaves e configurações.\nO código do sistema NÃO é alterado.\nO estado atual será guardado em runtime/restore_safety/.\n\nNada muda até você confirmar o reinício (e você pode cancelar depois).`);
    if (!ok) return;

    try {
        const r = await fetch('/api/v1/configuracao/full-backup/restore', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
            body: JSON.stringify({filename})
        });

        const payload = await r.json().catch(() => ({}));
        if (!r.ok) {
            throw new Error(payload.error?.message || payload.error || 'Erro ao restaurar full backup');
        }

        const alert = document.getElementById('alert-backup');
        alert.className = 'alert alert-success';
        alert.innerHTML = `<i class="bi bi-check-circle-fill me-2"></i>${escHtml(payload.message || 'Restauração preparada. Reinicie o serviço para aplicar.')}`;
        alert.classList.remove('d-none');

        setTimeout(() => alert.classList.add('d-none'), 8000);
        loadFullBackups();

        if (payload.data && payload.data.pending) {
            const reiniciar = await showConfirm(
                'Restauração preparada. Reiniciar a aplicação agora para aplicar?\n\nA página ficará indisponível por alguns segundos.\nSe escolher "não", ela ficará pendente e poderá ser cancelada.'
            );
            if (reiniciar) {
                await restartService();
            }
        }
    } catch (e) {
        const alert = document.getElementById('alert-backup');
        alert.className = 'alert alert-danger';
        alert.innerHTML = `<i class="bi bi-exclamation-circle-fill me-2"></i>${escHtml(e.message)}`;
        alert.classList.remove('d-none');
    }
}

document.getElementById('btn-fazer-full-backup')?.addEventListener('click', createFullBackup);
document.getElementById('btn-aplicar-restore')?.addEventListener('click', applyPendingRestoreNow);
document.getElementById('btn-cancelar-restore')?.addEventListener('click', cancelPendingRestore);
document.getElementById('btn-upload-backup')?.addEventListener('click', () => submitBackupUpload('db'));
document.getElementById('btn-upload-full-backup')?.addEventListener('click', () => submitBackupUpload('full'));

async function loadBackupEvents() {
    try {
        const r = await fetch('/api/v1/configuracao/backup-events?limit=30');
        if (!r.ok) throw new Error('Erro ao carregar histórico');
        const payload = await r.json();
        const events = payload.data || [];
        const container = document.getElementById('backup-events');
        if (!events.length) {
            container.innerHTML = '<div class="text-center text-muted py-3"><i class="bi bi-info-circle me-1"></i>Nenhum evento registrado ainda.</div>';
            return;
        }
        container.innerHTML = events.map(ev => {
            const badge = ev.status === 'ok' ? 'success' : (ev.status === 'queued' ? 'primary' : 'danger');
            const detail = ev.arquivo
                ? `Arquivo: <code>${escHtml(ev.arquivo)}</code>`
                : 'Sem arquivo associado';
            const previous = ev.arquivo_anterior
                ? ` • Anterior: <code>${escHtml(ev.arquivo_anterior)}</code>`
                : '';
            return `
                <div class="backup-item">
                    <div class="backup-info">
                        <div class="backup-name">
                            ${escHtml(ev.tipo)}
                            <span class="badge text-bg-${badge} ms-2">${escHtml(ev.status)}</span>
                        </div>
                        <div class="backup-meta">
                            ${escHtml(ev.criado_em || '')} • ${escHtml(ev.usuario || 'system')} • ${escHtml(ev.origem || 'system')}
                        </div>
                        <div class="backup-meta">${detail}${previous}</div>
                    </div>
                </div>
            `;
        }).join('');
    } catch (e) {
        document.getElementById('backup-events').innerHTML = '<div class="alert alert-danger">Erro ao carregar histórico de backup</div>';
    }
}

document.getElementById('cfg-logo').addEventListener('change', function() {
    const file = this.files[0];
    if (file) {
        const reader = new FileReader();
        reader.onload = e => {
            const logoPreview = document.getElementById('logo-preview-img');
            logoPreview.src = e.target.result;
            logoPreview.hidden = false;
            document.getElementById('logo-preview-text').hidden = true;
        };
        reader.readAsDataURL(file);
    }
});

document.getElementById('btn-save-cfg').addEventListener('click', async () => {
    const nome = document.getElementById('cfg-nome').value.trim();
    if (!nome) { showToast('O nome da empresa é obrigat.', 'warning'); return; }
    const fd = new FormData();
    fd.append('nome',      nome);
    fd.append('cnpj',      document.getElementById('cfg-cnpj').value.trim());
    fd.append('endereco',  document.getElementById('cfg-endereco').value.trim());
    fd.append('cidade',    document.getElementById('cfg-cidade').value.trim());
    fd.append('estado',    document.getElementById('cfg-estado').value);
    fd.append('cep',       document.getElementById('cfg-cep').value.trim());
    fd.append('telefone',  document.getElementById('cfg-tel').value.trim());
    fd.append('email',     document.getElementById('cfg-email').value.trim());
    const logoFile = document.getElementById('cfg-logo').files[0];
    if (logoFile) fd.append('logo', logoFile);
    const r = await fetch('/api/v1/configuracao/empresa', { method: 'PUT', headers: { 'X-CSRFToken': window.csrfToken }, body: fd });
    if (r.ok) {
        const alert = document.getElementById('alert-cfg');
        alert.classList.remove('d-none');
        window.scrollTo({ top: 0, behavior: 'smooth' }); // Sobe a tela para ver o alerta
        setTimeout(() => alert.classList.add('d-none'), 4000);
    } else {
        const err = await r.json().catch(() => ({}));
        showToast(err.error?.message || 'Erro ao salvar configurações.', 'error');
    }
});

document.getElementById('btn-fazer-backup').addEventListener('click', async () => {
    const btn = document.getElementById('btn-fazer-backup');
    btn.disabled = true;
    btn.innerHTML = '<i class="bi bi-hourglass-split"></i> Enfileirando...';

    try {
        const r = await fetch('/api/v1/configuracao/backups', { method: 'POST', headers: { 'X-CSRFToken': window.csrfToken } });
        if (!r.ok) throw new Error('Erro ao enfileirar backup');
        const payload = await r.json();
        const d = {...(payload.data || {}), message: payload.message || ''};

        const alert = document.getElementById('alert-backup');
        alert.className = 'alert alert-success';
        const jobDescription = d.created === false ? 'já estava pendente ou em execução' : 'criado para processamento assíncrono';
        alert.innerHTML = `<i class="bi bi-check-circle-fill me-2"></i>${escHtml(d.message)}<br><small>Job #${escHtml(d.job_id)} ${jobDescription}.</small>`;
        alert.classList.remove('d-none');

        setTimeout(() => {
            alert.classList.add('d-none');
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-cloud-plus-fill me-2"></i>Enfileirar Backup';
        }, 3000);

        loadBackups();
        loadBackupEvents();
        loadJobs();
        loadOperationalStatus();
    } catch (e) {
        const alert = document.getElementById('alert-backup');
        alert.className = 'alert alert-danger';
        alert.innerHTML = `<i class="bi bi-exclamation-circle-fill me-2"></i>${escHtml(e.message)}`;
        alert.classList.remove('d-none');
        btn.disabled = false;
        btn.innerHTML = '<i class="bi bi-cloud-plus-fill me-2"></i>Enfileirar Backup';
    }
});

async function submitBackupUpload(kind) {
    const isFull = kind === 'full';
    const prefix = isFull ? 'full-backup' : 'backup';
    const fileInput = document.getElementById(`${prefix}-file`);
    const pathInput = document.getElementById(`${prefix}-server-path`);
    const status = document.getElementById(`${prefix}-upload-status`);
    const btn = document.getElementById(isFull ? 'btn-upload-full-backup' : 'btn-upload-backup');
    const file = fileInput && fileInput.files ? fileInput.files[0] : null;
    const serverPath = pathInput ? pathInput.value.trim() : '';

    if (!file && !serverPath) {
        status.textContent = 'Escolha um arquivo do computador ou informe o caminho no servidor.';
        status.className = 'small mt-0 text-warning';
        return;
    }

    const form = new FormData();
    if (file) form.append('file', file);
    else form.append('server_path', serverPath);

    btn.disabled = true;
    status.className = 'small mt-0 text-muted';
    status.textContent = file
        ? `Enviando ${file.name} (${(file.size / (1024 * 1024)).toFixed(1)} MB)... aguarde.`
        : 'Copiando e validando o arquivo informado...';

    try {
        const url = isFull
            ? '/api/v1/configuracao/full-backup/upload'
            : '/api/v1/configuracao/backup/upload';
        const r = await fetch(url, {
            method: 'POST',
            headers: {'X-CSRFToken': window.csrfToken},
            body: form
        });
        const payload = await r.json().catch(() => ({}));
        if (!r.ok) {
            throw new Error((payload.error && payload.error.message) || 'Falha ao enviar o backup.');
        }
        const filename = payload.data && payload.data.filename;
        status.className = 'small mt-0 text-success';
        status.textContent = `Arquivo validado: ${filename}`;
        if (fileInput) fileInput.value = '';
        if (pathInput) pathInput.value = '';

        if (isFull) {
            await restoreFullBackup(filename);
        } else {
            await restoreBackup(filename);
        }
        loadBackups();
        loadFullBackups();
    } catch (e) {
        status.className = 'small mt-0 text-danger';
        status.textContent = e.message;
    } finally {
        btn.disabled = false;
    }
}

async function restoreBackup(filename) {
    { const _ok = await showConfirm(`Deseja restaurar o backup "${filename}"?\n\nBanco de dados atual será mantido como backup de segurança.`); if (!_ok) return; }

    try {
        const r = await fetch(`/api/v1/configuracao/backups/${encodeURIComponent(filename)}/restore`, {
            method: 'POST',
            headers: {'X-CSRFToken': window.csrfToken}
        });

        if (!r.ok) throw new Error('Erro ao restaurar backup');
        const payload = await r.json();
        const d = {...(payload.data || {}), message: payload.message || ''};

        const alert = document.getElementById('alert-backup');
        alert.className = 'alert alert-success';
        alert.innerHTML = `<i class="bi bi-check-circle-fill me-2"></i>${escHtml(d.message)}<br><small>Backup anterior: <code>${escHtml(d.previous_backup)}</code></small>`;
        alert.classList.remove('d-none');

        setTimeout(() => alert.classList.add('d-none'), 5000);
        loadBackups();
        loadBackupEvents();
    } catch (e) {
        const alert = document.getElementById('alert-backup');
        alert.className = 'alert alert-danger';
        alert.innerHTML = `<i class="bi bi-exclamation-circle-fill me-2"></i>${escHtml(e.message)}`;
        alert.classList.remove('d-none');
    }
}

function badgeForStatus(status) {
    if (status === 'completed' || status === 'ok') return 'success';
    if (status === 'running') return 'primary';
    if (status === 'pending') return 'warning';
    if (status === 'failed' || status === 'degraded') return 'danger';
    return 'secondary';
}

function badgeForOperationalStatus(status) {
    if (status === 'ok') return 'success';
    if (status === 'warning') return 'warning';
    if (status === 'error') return 'danger';
    return 'secondary';
}

function labelForOperationalStatus(status) {
    if (status === 'ok') return 'OK';
    if (status === 'warning') return 'Atenção';
    if (status === 'error') return 'Falha';
    return 'Indisponível';
}

function checkById(checks, id) {
    return (checks || []).find(item => item.id === id) || null;
}

function setOperationalCard(idPrefix, check, fallbackDetail) {
    const statusEl = document.getElementById(`${idPrefix}-status`);
    const detailEl = document.getElementById(`${idPrefix}-detail`);
    if (!statusEl || !detailEl) return;
    const status = check ? check.status : 'unknown';
    statusEl.textContent = labelForOperationalStatus(status);
    statusEl.className = `fw-bold fs-6 text-${badgeForOperationalStatus(status)}`;
    detailEl.textContent = check && check.detail ? check.detail : fallbackDetail;
}

function operationalMetaText(check) {
    const meta = check.meta || {};
    if (check.id === 'database' || check.id === 'tablet_database') {
        return `${meta.size_mb || 0} MB • ${meta.path || ''}`;
    }
    if (check.id === 'backup') {
        const latest = meta.latest || {};
        const encrypted = meta.encryption_configured ? 'criptografia configurada' : 'sem chave de criptografia';
        return latest.filename
            ? `${meta.count || 0} arquivo(s) • último: ${latest.filename} • ${encrypted}`
            : `${meta.count || 0} arquivo(s) • ${encrypted}`;
    }
    if (check.id === 'android_apks') {
        return (meta.apks || [])
            .map(apk => `${apk.label} ${apk.version}: ${apk.exists ? 'OK' : 'ausente'}`)
            .join(' | ');
    }
    if (check.id === 'android_signing_key') {
        return (meta.key || {}).path || '';
    }
    if (check.id === 'jobs') {
        const counts = meta.counts || {};
        return `${counts.pending || 0} pendentes • ${counts.running || 0} em execução`;
    }
    if (check.id === 'route_latency') {
        const summary = meta.summary || {};
        const assessment = meta.assessment || {};
        const minutes = Math.round((assessment.window_seconds || summary.window_seconds || 900) / 60);
        return `${summary.total_requests || 0} requisições recentes • ${summary.tracked_routes || 0} rotas • janela ${minutes} min`;
    }
    if (check.id === 'restore_test') {
        const event = meta.event || {};
        return meta.registered
            ? `${event.tipo || 'restore'} • ${event.criado_em || ''}`
            : 'Registre um restore testado no histórico antes de mudanças críticas';
    }
    if (check.id === 'recent_errors') {
        const items = meta.items || [];
        return items.length
            ? items.slice(0, 3).map(item => `${item.timestamp || ''} ${item.resource || ''}/${item.action || ''}`).join(' | ')
            : 'Nenhum erro estruturado recente';
    }
    return '';
}

function renderOperationalChecks(checks) {
    const container = document.getElementById('ops-checks-list');
    if (!container) return;
    if (!checks || !checks.length) {
        container.innerHTML = '<div class="text-muted small">Nenhum check retornado pela API.</div>';
        return;
    }
    container.innerHTML = checks.map(check => {
        const badge = badgeForOperationalStatus(check.status);
        const meta = operationalMetaText(check);
        return `
            <div class="py-2 border-bottom">
                <div class="d-flex justify-content-between align-items-start gap-2">
                    <div>
                        <div class="fw-semibold small">${escHtml(check.title || check.id)}</div>
                        <div class="text-muted small">${escHtml(check.detail || '')}</div>
                        ${meta ? `<div class="text-muted small text-break">${escHtml(meta)}</div>` : ''}
                    </div>
                    <span class="badge text-bg-${badge}">${escHtml(labelForOperationalStatus(check.status))}</span>
                </div>
            </div>
        `;
    }).join('');
}

async function loadJobs() {
    try {
        const response = await fetch('/api/v1/configuracao/jobs?limit=12');
        if (!response.ok) throw new Error('Erro ao carregar jobs');
        const payload = await response.json();
        const data = payload.data || {items: [], stats: {}};
        const container = document.getElementById('jobs-list');

        if (!data.items.length) {
            container.innerHTML = '<div class="text-center text-muted py-3"><i class="bi bi-info-circle me-1"></i>Nenhum job na fila.</div>';
            return;
        }

        container.innerHTML = data.items.map(job => `
            <div class="job-card border rounded p-3 mb-2">
                <div class="d-flex justify-content-between align-items-start gap-2">
                    <div>
                        <div class="fw-bold">${escHtml(job.job_type)}</div>
                        <div class="small text-muted">Job #${escHtml(job.id)} • criado em ${escHtml(job.created_at)}</div>
                    </div>
                    <span class="badge text-bg-${badgeForStatus(job.status)}">${escHtml(job.status)}</span>
                </div>
                <div class="small text-muted mt-2">
                    origem: ${escHtml(job.created_by || 'sistema')} |
                    tentativas: ${escHtml(job.attempts)}/${escHtml(job.max_attempts)}
                </div>
                ${job.last_error ? `<div class="small text-danger mt-2">${escHtml(job.last_error)}</div>` : ''}
                ${job.result && Object.keys(job.result).length ? `<div class="small text-success mt-2">${escHtml(JSON.stringify(job.result))}</div>` : ''}
                ${job.status === 'failed' && !job.resolved_at ? `
                    <button type="button" class="btn btn-sm btn-outline-primary mt-2"
                            data-requeue-job="${Number(job.id)}">
                        <i class="bi bi-arrow-repeat me-1"></i>Reprocessar
                    </button>
                ` : ''}
            </div>
        `).join('');
        container.querySelectorAll('[data-requeue-job]').forEach(button => {
            button.addEventListener('click', () => requeueJob(Number(button.dataset.requeueJob)));
        });
    } catch (e) {
        document.getElementById('jobs-list').innerHTML = '<div class="alert alert-danger">Erro ao carregar jobs</div>';
    }
}

async function requeueJob(jobId) {
    if (!Number.isInteger(jobId) || jobId <= 0) return;
    try {
        const response = await fetch('/api/v1/configuracao/jobs', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken
            },
            body: JSON.stringify({ action: 'requeue', job_id: jobId })
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(payload.error?.message || 'Erro ao reprocessar job');
        showToast(`Job #${jobId} reenfileirado.`, 'success');
        await loadJobs();
        await loadOperationalStatus();
    } catch (error) {
        showToast(error.message || 'Erro ao reprocessar job.', 'error');
    }
}

async function enqueueJob(jobType) {
    try {
        const response = await fetch('/api/v1/configuracao/jobs', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken
            },
            body: JSON.stringify({ job_type: jobType })
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error?.message || 'Erro ao enfileirar job');
        showToast(`Job #${data.data?.job_id} enfileirado com sucesso.`, 'success');
        loadJobs();
        loadOperationalStatus();
    } catch (e) {
        showToast(e.message || 'Erro ao enfileirar job.', 'error');
    }
}

async function loadOperationalStatus() {
    try {
        const response = await fetch('/api/v1/system/metrics');
        if (!response.ok) throw new Error('Erro ao carregar métricas operacionais');
        const payload = await response.json();
        const data = payload.data || {};

        const operations = data.operations || {};
        const checks = operations.checks || [];
        const dbCheck = checkById(checks, 'database');
        const backupCheck = checkById(checks, 'backup');
        const apksCheck = checkById(checks, 'android_apks');
        const keyCheck = checkById(checks, 'android_signing_key');
        const androidCheck = keyCheck && keyCheck.status === 'error' ? keyCheck : apksCheck;
        const cache = data.dependencies.cache || {};
        const jobs = data.dependencies.jobs || {};
        const routeLatency = data.route_latency || {};
        const slowest = (routeLatency.top_slowest || [])[0];

        setOperationalCard('ops-db', dbCheck, 'Não foi possível ler o banco.');
        setOperationalCard('ops-backup', backupCheck, 'Não foi possível ler backups.');
        setOperationalCard('ops-android', androidCheck, 'Não foi possível ler APK/chave.');
        renderOperationalChecks(checks);

        document.getElementById('ops-cache-status').textContent =
            cache.enabled ? 'Redis ativo' : (cache.configured ? 'Fallback ativo' : 'Sem Redis configurado');
        document.getElementById('ops-cache-detail').textContent =
            cache.enabled
                ? `${cache.keyspace_size || 0} chaves, ${cache.cache_hits || 0} hits`
                : 'Cache em modo degradado';

        document.getElementById('ops-jobs-status').textContent =
            jobs.worker_alive ? 'Worker online' : 'Worker parado';
        document.getElementById('ops-jobs-detail').textContent =
            `${jobs.counts.pending || 0} pendentes, ${jobs.counts.running || 0} em execução`;

        document.getElementById('ops-latency-status').textContent =
            slowest ? `${slowest.avg_ms} ms` : 'Sem dados';
        document.getElementById('ops-latency-detail').textContent =
            slowest ? `${slowest.route} • p95 ${slowest.p95_ms} ms • ${slowest.count} amostras` : 'As rotas aparecerão após uso real.';

        const alertsBox = document.getElementById('ops-alerts');
        const operationalAlerts = checks
            .filter(check => check.status && check.status !== 'ok')
            .map(check => `${check.title}: ${check.detail}`);
        const alerts = [...(data.alerts || []), ...operationalAlerts];
        if (alerts.length) {
            alertsBox.hidden = false;
            alertsBox.innerHTML = `
                <div class="d-flex align-items-start gap-2">
                    <i class="bi bi-exclamation-triangle mt-1"></i>
                    <ul class="ops-alert-list">
                        ${alerts.slice(0, 5).map(alert => `<li>${escHtml(alert)}</li>`).join('')}
                    </ul>
                </div>
            `;
        } else {
            alertsBox.hidden = true;
            alertsBox.innerHTML = '';
        }
    } catch (e) {
        ['ops-db', 'ops-backup', 'ops-android'].forEach(prefix => {
            setOperationalCard(prefix, null, 'Não foi possível ler métricas agora.');
        });
        document.getElementById('ops-cache-status').textContent = 'Indisponível';
        document.getElementById('ops-cache-detail').textContent = 'Não foi possível ler métricas agora.';
        renderOperationalChecks([]);
    }
}

// ── FERIADOS ──────────────────────────────────────────────────────────
document.getElementById('feriado-ano').value = new Date().getFullYear();

async function loadFeriados() {
    const ano = document.getElementById('feriado-ano').value;
    const r = await fetch(`/api/v1/configuracao/feriados/${ano}`);
    if (!r.ok) return;
    const payload = await r.json();
    const feriados = payload.data || [];

    const tbody = document.getElementById('tbody-feriados');
    if (feriados.length === 0) {
        tbody.innerHTML = '<tr><td colspan="3" class="text-center text-muted py-3">Nenhum feriado cadastrado para este ano.</td></tr>';
        return;
    }

    let html = '';
    feriados.forEach(f => {
        const parts = f.data.split('-');
        const dataFmt = `${parts[2]}/${parts[1]}/${parts[0]}`;
        html += `<tr>
            <td class="table-col-w-100"><strong>${escHtml(dataFmt)}</strong></td>
            <td>${escHtml(f.descricao)}</td>
            <td class="text-end">
                <button class="btn btn-sm btn-outline-danger py-0 px-2" data-app-event="click" data-app-action="delFeriado" data-app-args='["${escHtml(f.data)}"]'><i class="bi bi-trash"></i></button>
            </td>
        </tr>`;
    });
    tbody.innerHTML = html;
}

async function addFeriado() {
    const data = document.getElementById('feriado-data').value;
    const desc = document.getElementById('feriado-desc').value.trim();
    if (!data || !desc) { showToast('Preencha a data e a descrição.', 'warning'); return; }

    const r = await fetch('/api/v1/configuracao/feriados', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': window.csrfToken
        },
        body: JSON.stringify({data: data, descricao: desc})
    });
    if (r.ok) {
        document.getElementById('feriado-data').value = '';
        document.getElementById('feriado-desc').value = '';
        document.getElementById('feriado-ano').value = data.split('-')[0];
        loadFeriados();
    } else { showToast('Erro ao salvar feriado.', 'error'); }
}

async function delFeriado(data) {
    { const _ok = await showConfirm('Excluir este feriado?'); if (!_ok) return; }
    const r = await fetch(`/api/v1/configuracao/feriados/${encodeURIComponent(data)}`, {
        method: 'DELETE',
        headers: {
            'X-CSRFToken': window.csrfToken
        }
    });
    if (r.ok) loadFeriados();
}

loadCfg();
loadRuntimeConfig();
loadJornadaConfig();
loadPoliticaBancoHoras();
loadBackups();
loadBackupEvents();
loadFullBackups();
loadFeriados();
loadJobs();
loadOperationalStatus();
setInterval(() => {
    loadJobs();
    loadOperationalStatus();
}, 15000);

function formatarCNPJ(campo) {
    let v = campo.value.replace(/\D/g, '').substring(0, 14);
    v = v.replace(/(\d{2})(\d)/, '$1.$2');
    v = v.replace(/(\d{3})(\d)/, '$1.$2');
    v = v.replace(/(\d{3})(\d)/, '$1/$2');
    v = v.replace(/(\d{4})(\d{1,2})$/, '$1-$2');
    campo.value = v;
}

function formatarCEP(campo) {
    let v = campo.value.replace(/\D/g, '').substring(0, 8);
    v = v.replace(/^(\d{5})(\d)/, '$1-$2');
    campo.value = v;
}

function formatarTelefone(campo) {
    let v = campo.value.replace(/\D/g, '').substring(0, 11);
    v = v.replace(/^(\d{2})(\d)/g, '($1) $2');
    v = v.replace(/(\d)(\d{4})$/, '$1-$2');
    campo.value = v;
}

// Expor explicitamente ao window para o despachante de data-app-action (app-events.js).
// Funcoes top-level em scripts normais ja vao ao window, mas isso garante
// compatibilidade caso o script passe a ser carregado como modulo.
Object.assign(window, {
    importarFeriadosNacionais,
    addFeriado,
    delFeriado,
    loadFeriados,
    buscarCEP,
    buscarCNPJ,
    formatarCEP,
    formatarCNPJ,
    formatarTelefone,
    loadCfg,
    loadRuntimeConfig,
    loadJornadaConfig,
    atualizarResumoJornada,
    aplicarModeloJornada,
    loadPoliticaBancoHoras,
    salvarPoliticaBancoHoras,
    shortcutAction,
    apagarLogo,
    loadJobs,
    requeueJob,
    enqueueJob,
    loadBackups,
    loadBackupEvents,
    restoreBackup,
    loadFullBackups,
    createFullBackup,
    restoreFullBackup,
    cancelPendingRestore,
    applyPendingRestoreNow,
    restartService,
    submitBackupUpload
});
