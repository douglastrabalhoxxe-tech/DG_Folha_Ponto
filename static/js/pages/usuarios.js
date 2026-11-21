let modalUsuario = null;
let modalPermissoes = null;
let editingId = null;
let permissionsEditingUser = null;
let funcionariosCache = [];
let usuariosCache = [];
let permissionCatalog = [];
let permissionProfiles = [];
let permissionProfileSelected = '';
const permissionMatrix = [
    { key: 'funcionarios.manage', label: 'Funcionários' },
    { key: 'ponto.view', label: 'Ver ponto' },
    { key: 'ponto.import', label: 'Importar ponto' },
    { key: 'ponto.self_adjust', label: 'Ajustar próprio ponto' },
    { key: 'portal.ponto.register', label: 'Bater no portal' },
    { key: 'portal.month_value.hide', label: 'Ocultar valor no portal' },
    { key: 'contingencia.manage', label: 'Contingência' },
    { key: 'vales.manage', label: 'Vales' },
    { key: 'relatorios.view', label: 'Relatórios' },
    { key: 'relatorios.sign', label: 'Aceite espelho' },
    { key: 'relatorios.close', label: 'Fechamento' },
    { key: 'fechamento.manage', label: 'Fechamento guiado' },
    { key: 'analytics.view', label: 'Analytics' },
    { key: 'config.manage', label: 'Configurações' },
    { key: 'tablet.manage', label: 'Ponto facial' },
    { key: 'permissions.manage', label: 'Permissões' },
    { key: 'logs.view', label: 'Ver logs' },
    { key: 'system.metrics', label: 'Métricas' },
    { key: 'jobs.manage', label: 'Jobs' },
];

document.addEventListener("DOMContentLoaded", () => {
    modalUsuario = new bootstrap.Modal(document.getElementById('modalUsuario'));
    modalPermissoes = new bootstrap.Modal(document.getElementById('modalPermissoes'));
    loadFuncionariosList();
    loadPermissionCatalog();
    carregarSessoes();
    document.getElementById('access-scope-mode')?.addEventListener('change', syncAccessScopeFields);
});

function escUa(ua) {
    const s = String(ua || '').trim();
    if (!s) return 'Dispositivo desconhecido';
    return s.length > 90 ? s.slice(0, 87) + '...' : s;
}

function badgeCanalSessao(s) {
    const ch = String(s.channel || 'web').toLowerCase();
    const name = (s.client_name || '').trim();
    if (ch === 'api') {
        const label = name ? `API · ${name}` : 'API';
        return `<span class="badge text-bg-primary">${escHtml(label)}</span>`;
    }
    return '<span class="badge text-bg-secondary">Web</span>';
}

async function carregarSessoes() {
    const tbody = document.getElementById('tbody-sessoes');
    if (!tbody) return;
    try {
        const r = await fetch('/api/v1/sessoes');
        const data = await appReadJson(r);
        const items = data.data || [];
        if (!items.length) {
            tbody.innerHTML = '<tr><td colspan="5" class="text-center text-muted">Nenhuma sessão ativa registrada. Faça logout e login novamente para começar o controle.</td></tr>';
            return;
        }
        tbody.innerHTML = items.map(s => `
            <tr class="${s.atual ? 'table-success' : ''}">
                <td class="app-card-title app-card-detail" data-label="Aparelho / navegador">
                    ${escHtml(escUa(s.user_agent || s.client_name))}
                    ${badgeCanalSessao(s)}
                    ${s.atual ? '<span class="badge text-bg-success ms-1">Este aparelho</span>' : ''}
                </td>
                <td data-label="IP">${escHtml(s.ip || '—')}</td>
                <td class="small" data-label="Criada">${escHtml(s.created_at || '')}</td>
                <td class="small" data-label="Ultima atividade">${escHtml(s.last_seen_at || '')}</td>
                <td class="text-end app-card-actions" data-label="Acao">
                    ${s.atual
                        ? '<span class="text-muted small">atual</span>'
                        : `<button type="button" class="btn btn-sm btn-outline-danger" data-app-event="click" data-app-action="revogarSessao" data-app-args="[${Number(s.id)}]"><i class="bi bi-x-lg"></i></button>`}
                </td>
            </tr>
        `).join('');
    } catch (err) {
        tbody.innerHTML = `<tr><td colspan="5" class="text-center text-danger">${escHtml(err.message || 'Erro')}</td></tr>`;
    }
}

async function revogarSessao(id) {
    if (!(await showConfirm('Encerrar esta sessão no outro aparelho?'))) return;
    const r = await fetch(`/api/v1/sessoes/${id}`, {
        method: 'DELETE',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: '{}'
    });
    if (!r.ok) {
        const data = await r.json().catch(() => ({}));
        showToast(data.error?.message || data.error || 'Falha ao revogar sessão', 'error');
        return;
    }
    showToast('Sessão encerrada.', 'success');
    carregarSessoes();
}

async function revogarOutrasSessoes() {
    if (!(await showConfirm('Encerrar o acesso em todos os outros aparelhos?'))) return;
    const r = await fetch('/api/v1/sessoes?escopo=outras', {
        method: 'DELETE',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: '{}'
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
        showToast(data.error?.message || data.error || 'Falha ao encerrar sessões', 'error');
        return;
    }
    showToast(`${data.data?.revogadas || 0} sessão(ões) encerrada(s).`, 'success');
    carregarSessoes();
}

async function revogarTodasSessoes() {
    if (!(await showConfirm('Sair de TODOS os aparelhos, incluindo este? Você precisará fazer login novamente.'))) return;
    const r = await fetch('/api/v1/sessoes?escopo=todas', {
        method: 'DELETE',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: '{}'
    });
    if (r.ok) {
        window.location.href = '/login';
        return;
    }
    const data = await r.json().catch(() => ({}));
    showToast(data.error?.message || data.error || 'Falha ao encerrar sessões', 'error');
}

async function loadFuncionariosList() {
    const r = await fetch('/api/v1/funcionarios');
    if (r.ok) funcionariosCache = (await appReadJson(r)).data || [];
}

async function loadUsuarios() {
    const r = await fetch('/api/v1/usuarios');
    if (!r.ok) return;
    const usuarios = (await appReadJson(r)).data || [];
    usuariosCache = usuarios;
    const tbody = document.getElementById('tbody-usuarios');
    if (usuarios.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="text-center text-muted">Nenhum usuário encontrado.</td></tr>';
    } else {
        tbody.innerHTML = usuarios.map(u => {
            const userId = Number(u.id) || 0;
            return `
            <tr>
                <td data-label="ID">${userId}</td>
                <td class="fw-bold app-card-title" data-label="Usuario">${escHtml(u.username)}</td>
                <td data-label="Nivel de acesso">
                    ${u.role === 'admin'
                        ? '<span class="badge bg-success">Administrador</span>'
                        : '<span class="badge bg-secondary">Padrão</span>'}
                    ${u.func_nome ? `<br><small class="text-muted"><i class="bi bi-link"></i> ${escHtml(u.func_nome)}</small>` : ''}
                </td>
                <td class="app-card-detail" data-label="Permissoes dedicadas">
                    ${(u.permissions || []).length
                        ? (u.permissions || []).map(permission => `<span class="badge text-bg-light border me-1 mb-1">${escHtml(permission)}</span>`).join('')
                        : '<span class="text-muted small">Sem permissões extras</span>'}
                </td>
                <td class="text-end app-card-actions" data-label="Acoes">
                    <button class="btn btn-sm btn-primary me-1" data-app-event="click" data-app-action="abrirModalUsuarioPorId" data-app-args="[${userId}]">
                        <i class="bi bi-pencil"></i> Editar
                    </button>
                    <button class="btn btn-sm btn-outline-secondary me-1" data-app-event="click" data-app-action="abrirModalPermissoes" data-app-args="[${userId}]">
                        <i class="bi bi-shield-lock"></i> Permissões
                    </button>
                    ${u.username === 'admin' ?
                        '' : `<button class="btn btn-sm btn-danger" data-app-event="click" data-app-action="excluirUsuarioPorId" data-app-args="[${userId}]">
                                <i class="bi bi-trash"></i> Excluir
                              </button>`
                    }
                </td>
            </tr>
        `;
        }).join('');
    }
    renderPermissionsMatrix(usuarios);
}

function hasDedicatedPermission(user, permissionKey) {
    return (user.permissions || []).includes(permissionKey);
}

function permissionMatrixBadge(user, permission) {
    const bySuperAdmin = user.username === 'admin';
    const byDedicatedPermission = hasDedicatedPermission(user, permission.key);
    if (bySuperAdmin) {
        return '<span class="badge text-bg-success">Admin técnico</span>';
    }
    if (byDedicatedPermission) {
        return '<span class="badge text-bg-primary">Permitido</span>';
    }
    return '<span class="badge text-bg-light border text-muted">Não</span>';
}

function renderPermissionsMatrix(usuarios) {
    const tbody = document.getElementById('tbody-permissions-matrix');
    const mobile = document.getElementById('permissions-matrix-mobile');
    if (!tbody) return;
    if (!usuarios.length) {
        tbody.innerHTML = '<tr><td colspan="17" class="text-center text-muted">Nenhum usuário encontrado.</td></tr>';
        if (mobile) mobile.textContent = 'Nenhum usuário encontrado.';
        return;
    }

    tbody.innerHTML = usuarios.map(user => `
        <tr>
            <td>
                <div class="fw-semibold">${escHtml(user.username)}</div>
                <div class="small text-muted">${user.role === 'admin' ? 'Administrador' : 'Usuário padrão'}</div>
            </td>
            ${permissionMatrix.map(permission => `
                <td>
                    ${permissionMatrixBadge(user, permission)}
                    <div class="small text-muted mt-1"><code>${escHtml(permission.key)}</code></div>
                </td>
            `).join('')}
        </tr>
    `).join('');

    if (mobile) {
        mobile.innerHTML = usuarios.map(user => `
            <details class="permissions-user-card">
                <summary>
                    <span>
                        <strong>${escHtml(user.username)}</strong>
                        <small>${user.role === 'admin' ? 'Administrador' : 'Usuário padrão'}</small>
                    </span>
                    <span class="badge text-bg-light border">Ver acessos</span>
                </summary>
                <div class="permissions-user-grid">
                    ${permissionMatrix.map(permission => `
                        <div class="permissions-user-item">
                            <span>${escHtml(permission.label)}</span>
                            ${permissionMatrixBadge(user, permission)}
                        </div>
                    `).join('')}
                </div>
            </details>
        `).join('');
    }
}

function abrirModalUsuarioPorId(id) {
    const user = usuariosCache.find(u => Number(u.id) === Number(id));
    if (!user) return;
    abrirModalUsuario(user.id, user.username || '', user.role || 'padrao', user.funcionario_id || null);
}

function abrirModalUsuario(id = null, username = '', role = 'padrao', funcionario_id = null) {
    editingId = id;
    document.getElementById('modalUsuarioLabel').innerText = id ? 'Editar Usuário' : 'Novo Usuário';
    document.getElementById('formUsername').value = username;
    document.getElementById('formPassword').value = '';
    document.getElementById('formPassword').placeholder = id ? 'Deixe em branco para manter a senha atual' : 'Digite a senha';
    document.getElementById('formRole').value = role || 'padrao';

    // Impede edição do super admin
    if (username === 'admin') {
        document.getElementById('formRole').disabled = true;
        document.getElementById('formUsername').disabled = true;
    } else {
        document.getElementById('formRole').disabled = false;
        document.getElementById('formUsername').disabled = false;
    }

    document.getElementById('formFuncionario').innerHTML = '<option value="">-- Nenhum --</option>' +
        funcionariosCache.map(f => {
            const fid = Number(f.id) || 0;
            return `<option value="${fid}" ${fid == funcionario_id ? 'selected' : ''}>${escHtml(f.nome)}</option>`;
        }).join('');

    modalUsuario.show();
}

async function loadPermissionCatalog() {
    const [catalogResponse, profilesResponse] = await Promise.all([
        fetch('/api/v1/permissoes'),
        fetch('/api/v1/perfis-permissao')
    ]);
    if (catalogResponse.ok) permissionCatalog = (await appReadJson(catalogResponse)).data || [];
    if (profilesResponse.ok) permissionProfiles = (await appReadJson(profilesResponse)).data || [];
}

async function abrirModalPermissoes(userId) {
    if (!permissionCatalog.length) await loadPermissionCatalog();
    if (!funcionariosCache.length) await loadFuncionariosList();

    const response = await fetch(`/api/v1/usuarios/${userId}/permissoes`);
    if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        showToast(data.error?.message || data.error || 'Erro ao carregar permissões.', 'error');
        return;
    }

    const payload = await appReadJson(response);
    const data = payload.data || {};
    permissionsEditingUser = data.usuario;
    permissionProfileSelected = data.perfil || '';
    document.getElementById('modalPermissoesLabel').innerHTML =
        `<i class="bi bi-shield-check text-primary me-2"></i>Permissões dedicadas de <strong>${escHtml(data.usuario.username)}</strong>`;

    document.getElementById('permissions-grid').innerHTML = renderPermissionCatalog(data.permissoes);
    renderPermissionProfiles(data.permissoes);
    renderAccessScopes(data.escopos || []);
    bindPermissionCards();
    syncPermissionCards();

    modalPermissoes.show();
}

function groupPermissionCatalog() {
    const order = ['Funcionários', 'Ponto', 'Financeiro', 'Analytics', 'Logs', 'Sistema', 'Jobs', 'Permissões'];
    const groups = new Map();
    permissionCatalog.forEach(permission => {
        const category = permission.category || 'Outras';
        if (!groups.has(category)) groups.set(category, []);
        groups.get(category).push(permission);
    });

    return [...groups.entries()].sort((a, b) => {
        const indexA = order.indexOf(a[0]);
        const indexB = order.indexOf(b[0]);
        return (indexA === -1 ? 99 : indexA) - (indexB === -1 ? 99 : indexB);
    });
}

function getSelectedPermissionValues() {
    return [...document.querySelectorAll('.permission-checkbox:checked')]
        .map(item => item.value);
}

function profileMatches(profile, selectedPermissions) {
    const selected = [...(selectedPermissions || [])].sort();
    const permissions = [...(profile.permissions || [])].sort();
    return selected.length === permissions.length && selected.every((value, index) => value === permissions[index]);
}

function renderPermissionProfiles(selectedPermissions) {
    const container = document.getElementById('permission-profiles');
    if (!container) return;
    if (!permissionProfiles.length) {
        container.innerHTML = '<span class="text-muted small">Nenhum perfil cadastrado.</span>';
        return;
    }
    container.innerHTML = permissionProfiles.map(profile => {
        const active = permissionProfileSelected
            ? profile.key === permissionProfileSelected
            : profileMatches(profile, selectedPermissions);
        return `
            <button type="button"
                    class="btn btn-sm ${active ? 'btn-primary' : 'btn-outline-primary'}"
                    data-profile-key="${escHtml(profile.key)}"
                    title="${escHtml(profile.description || '')}">
                ${escHtml(profile.label)}
            </button>
        `;
    }).join('');
    container.querySelectorAll('[data-profile-key]').forEach(button => {
        button.addEventListener('click', () => aplicarPerfilPermissao(button.dataset.profileKey));
    });
}

function renderPermissionCatalog(selectedPermissions) {
    const selected = selectedPermissions || [];
    return groupPermissionCatalog().map(([category, permissions]) => `
        <div class="col-12">
            <div class="permission-group-title">${escHtml(category)}</div>
        </div>
        ${permissions.map(permission => `
        <div class="col-md-6">
            <div
                class="permission-card border rounded p-3 h-100 cursor-pointer"
                role="button"
                tabindex="0"
                data-permission-key="${escHtml(permission.key)}"
            >
                <div class="form-check">
                    <input
                        class="form-check-input permission-checkbox"
                        type="checkbox"
                        value="${escHtml(permission.key)}"
                        ${selected.includes(permission.key) ? 'checked' : ''}
                    >
                    <span class="fw-semibold">${escHtml(permission.label)}</span>
                </div>
                <div class="small text-muted mt-2">${escHtml(permission.description)}</div>
                <div class="small text-secondary mt-1"><code>${escHtml(permission.key)}</code></div>
            </div>
        </div>
        `).join('')}
    `).join('');
}

function bindPermissionCards() {
    document.querySelectorAll('.permission-card').forEach(card => {
        const checkbox = card.querySelector('.permission-checkbox');
        if (!checkbox) return;

        checkbox.addEventListener('click', event => {
            event.stopPropagation();
        });
        checkbox.addEventListener('change', syncPermissionCards);

        card.addEventListener('click', event => {
            if (event.target === checkbox) return;
            checkbox.checked = !checkbox.checked;
            checkbox.dispatchEvent(new Event('change', { bubbles: true }));
        });

        card.addEventListener('keydown', event => {
            if (event.key !== 'Enter' && event.key !== ' ') return;
            event.preventDefault();
            checkbox.checked = !checkbox.checked;
            checkbox.dispatchEvent(new Event('change', { bubbles: true }));
        });
    });
}

function syncPermissionCards() {
    document.querySelectorAll('.permission-card').forEach(card => {
        const checkbox = card.querySelector('.permission-checkbox');
        const checked = Boolean(checkbox && checkbox.checked);
        card.classList.toggle('border-primary', checked);
        card.classList.toggle('bg-primary-subtle', checked);
    });
    const matched = permissionProfiles.find(profile => profileMatches(profile, getSelectedPermissionValues()));
    if (!matched || matched.key !== permissionProfileSelected) permissionProfileSelected = matched?.key || '';
    renderPermissionProfiles(getSelectedPermissionValues());
}

function availableSectors() {
    return [...new Set(funcionariosCache
        .map(item => String(item.departamento || item.setor || '').trim())
        .filter(Boolean))]
        .sort((a, b) => a.localeCompare(b, 'pt-BR'));
}

function renderAccessScopes(scopes) {
    const sectorSelect = document.getElementById('access-scope-sectors');
    const selectedSectors = new Set((scopes || [])
        .filter(item => item.tipo === 'setor')
        .map(item => String(item.valor || '')));
    sectorSelect.innerHTML = availableSectors().map(sector =>
        `<option value="${escHtml(sector)}" ${selectedSectors.has(sector) ? 'selected' : ''}>${escHtml(sector)}</option>`
    ).join('');
    document.getElementById('access-scope-mode').value = selectedSectors.size ? 'setor' : 'global';
    syncAccessScopeFields();
}

function syncAccessScopeFields() {
    const mode = document.getElementById('access-scope-mode')?.value || 'global';
    const fields = document.getElementById('access-sector-fields');
    const badge = document.getElementById('access-scope-badge');
    if (fields) fields.hidden = mode !== 'setor';
    if (badge) {
        badge.textContent = mode === 'setor' ? 'Restrito por setor' : 'Global';
        badge.className = `badge ${mode === 'setor' ? 'text-bg-primary' : 'text-bg-light border'}`;
    }
}

function getSelectedAccessScopes() {
    const mode = document.getElementById('access-scope-mode')?.value || 'global';
    if (mode === 'global') return [{tipo: 'global', valor: '*'}];
    return [...(document.getElementById('access-scope-sectors')?.selectedOptions || [])]
        .map(option => ({tipo: 'setor', valor: option.value}));
}

function aplicarPerfilPermissao(profileKey) {
    const profile = permissionProfiles.find(item => item.key === profileKey);
    if (!profile) return;
    const permissions = new Set(profile.permissions || []);
    permissionProfileSelected = profile.key;
    document.querySelectorAll('.permission-checkbox').forEach(checkbox => {
        checkbox.checked = permissions.has(checkbox.value);
    });
    syncPermissionCards();
    if (profile.key === 'gestor_setor') {
        document.getElementById('access-scope-mode').value = 'setor';
        syncAccessScopeFields();
    }
    showToast(`Perfil ${profile.label} aplicado. Clique em Salvar Permissões para confirmar.`, 'info');
}

async function salvarPermissoes() {
    if (!permissionsEditingUser) return;

    const permissions = getSelectedPermissionValues();
    const accessScopes = getSelectedAccessScopes();
    if (document.getElementById('access-scope-mode')?.value === 'setor' && !accessScopes.length) {
        showToast('Selecione ao menos um setor para limitar o acesso.', 'warning');
        return;
    }
    const btn = document.getElementById('btn-salvar-permissoes');
    const originalHtml = btn.innerHTML;
    btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>Salvando...';
    btn.disabled = true;

    try {
        const response = await fetch(`/api/v1/usuarios/${permissionsEditingUser.id}/permissoes`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken
            },
            body: JSON.stringify({
                permissoes: permissions,
                perfil: permissionProfileSelected,
                escopos: accessScopes
            })
        });

        if (!response.ok) {
            const data = await response.json().catch(() => ({}));
            throw new Error(data.error?.message || data.error || 'Erro ao salvar permissões.');
        }

        modalPermissoes.hide();
        loadUsuarios();
        showToast(`Permissões salvas com sucesso para ${permissionsEditingUser.username}.`, 'success');
    } catch (e) {
        showToast(e.message || 'Erro ao salvar permissões.', 'error');
    } finally {
        btn.innerHTML = originalHtml;
        btn.disabled = false;
    }
}

async function salvarUsuario() {
    const username = document.getElementById('formUsername').value.trim();
    const password = document.getElementById('formPassword').value;
    const role = document.getElementById('formRole').value;
    const fid = document.getElementById('formFuncionario').value;

    if (!username) { showToast('Por favor, preencha o nome de usuário.', 'warning'); document.getElementById('formUsername').focus(); return; }
    if (!editingId && !password) { showToast('Por favor, preencha a senha para o novo usuário.', 'warning'); document.getElementById('formPassword').focus(); return; }

    const payload = { username, role, funcionario_id: fid ? parseInt(fid) : null };
    if (password) payload.password = password;
    // Feedback visual de carregamento
    const btn = document.getElementById('btn-salvar-usuario');
    const originalHtml = btn.innerHTML;
    btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>Salvando...';
    btn.disabled = true;

    try {
        const response = await fetch(editingId ? `/api/v1/usuarios/${editingId}` : '/api/v1/usuarios', {
            method: editingId ? 'PATCH' : 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken
            },
            body: JSON.stringify(payload)
        });

        if (response.ok) {
            modalUsuario.hide();
            loadUsuarios();
            showToast(editingId ? `Usuário ${username} atualizado com sucesso.` : `Usuário ${username} criado com sucesso.`, 'success');
        } else {
            const data = await response.json();
            showToast(data.error?.message || data.error || 'Erro ao salvar usuário.', 'error');
        }
    } catch (e) {
        showToast('Erro de conexão ao tentar salvar o usuário.', 'error');
    } finally {
        btn.innerHTML = originalHtml;
        btn.disabled = false;
    }
}

async function excluirUsuario(id, username) {
    { const _ok = await showConfirm(`Tem certeza que deseja excluir permanentemente o acesso do usuário '${username}'?`); if (!_ok) return; }
    const r = await fetch(`/api/v1/usuarios/${id}`, {
        method: 'DELETE',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': window.csrfToken
        }
    });
    if (r.ok) {
        loadUsuarios();
        showToast(`Usuário ${username} excluído com sucesso.`, 'success');
    } else {
        showToast('Erro ao excluir usuário.', 'error');
    }
}

function excluirUsuarioPorId(id) {
    const user = usuariosCache.find(u => Number(u.id) === Number(id));
    if (!user) return;
    excluirUsuario(user.id, user.username || '');
}

loadUsuarios();
