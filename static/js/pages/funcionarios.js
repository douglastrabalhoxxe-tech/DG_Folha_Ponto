/* global turnosPendentes, carregarTurnosPendentes, carregarTurnosFuncionario */
const bsModalFunc = new bootstrap.Modal(document.getElementById('modalFunc'));

let _todosFunc = [];
let _fotoPendenteDataUrl = '';
let _fotoRemover = false;

function analyticsGestaoEscalaUrl(funcId) {
    const hoje = new Date();
    const mes = hoje.getMonth() + 1;
    const ano = hoje.getFullYear();
    return `/analytics/gestao?mes=${mes}&ano=${ano}&funcionario_id=${encodeURIComponent(funcId)}#tab-escalas`;
}

function _funcEstaAtivo(f) {
    if (!f) return false;
    if (Number(f.ativo) === 0) return false;
    const st = String(f.status || 'Ativo').trim().toLowerCase();
    return st === 'ativo' || st === '';
}

function renderFuncs() {
    const mostrarInativos = document.getElementById('toggle-inativos').checked;
    const list = mostrarInativos ? _todosFunc : _todosFunc.filter(_funcEstaAtivo);
    const ativos   = _todosFunc.filter(_funcEstaAtivo).length;
    const inativos = _todosFunc.filter(f => !_funcEstaAtivo(f)).length;
    document.getElementById('count-func').textContent =
        mostrarInativos
            ? `${list.length} funcionário(s) — ${ativos} ativo(s), ${inativos} inativo(s)`
            : `${ativos} funcionário(s) ativo(s)${inativos > 0 ? ` (${inativos} inativo(s) oculto(s))` : ''}`;

    const tbody = document.getElementById('tbody-func');
    if (list.length === 0) {
        tbody.innerHTML = '<tr><td colspan="11" class="text-center text-muted">Nenhum funcionário encontrado.</td></tr>';
        return;
    }
    tbody.innerHTML = list.map(f => {
        const inativo = !_funcEstaAtivo(f);
        const funcId = Number(f.id) || 0;
        return `<tr class="${inativo ? 'table-secondary text-muted' : ''}">
            <td class="text-muted" data-label="#">${funcId}</td>
            <td class="font-monospace small" data-label="Relógio">${escHtml(f.relogio_id || funcId || '—')}</td>
            <td class="text-center" data-label="Foto">${Number(f.foto_cadastrada || 0) === 1 ? '<i class="bi bi-image-fill text-success" title="Foto cadastrada"></i>' : '<span class="text-muted">—</span>'}</td>
            <td class="fw-semibold ${inativo ? 'text-decoration-line-through' : ''}" data-label="Nome">${escHtml(f.nome)}${turnosPendentes.has(funcId) ? ' <span class="badge text-bg-warning">Sem turnos</span>' : ''}</td>
            <td class="font-monospace small" data-label="CPF">${escHtml(f.cpf || '—')}</td>
            <td data-label="Cargo">${escHtml(f.cargo)}</td>
            <td data-label="Setor">${escHtml(f.departamento || 'Administrativo')}</td>
            <td class="text-end" data-label="Valor/h">R$ ${parseFloat(f.valor_hora || 0).toLocaleString('pt-BR',{minimumFractionDigits:2})}</td>
            <td class="small" data-label="PIX">${escHtml(f.pix || '—')}</td>
            <td data-label="Status"><span class="badge ${inativo ? 'bg-secondary' : 'bg-success'}">${escHtml(f.status)}</span></td>
            <td class="text-center" data-label="Ações">
                <a href="/perfil/${funcId}" class="btn btn-outline-info btn-xs me-1" title="Ver Perfil">
                    <i class="bi bi-person-fill"></i>
                </a>
                <a href="${analyticsGestaoEscalaUrl(funcId)}" class="btn btn-outline-secondary btn-xs me-1" title="Jornada e escala">
                    <i class="bi bi-calendar-week"></i>
                </a>
                <button class="btn btn-outline-primary btn-xs me-1" aria-label="Editar funcionário ${escHtml(f.nome)}" data-app-event="click" data-app-action="editFunc" data-app-args="[${funcId}]">
                    <i class="bi bi-pencil-fill"></i>
                </button>
                <button class="btn ${inativo ? 'btn-outline-success' : 'btn-outline-danger'} btn-xs" data-app-event="click" data-app-action="toggleStatusFunc" data-app-args="[${funcId}]" title="${inativo ? 'Reativar' : 'Inativar'}">
                    <i class="bi ${inativo ? 'bi-person-check-fill' : 'bi-person-x-fill'}"></i>
                </button>
            </td>
        </tr>`;
    }).join('');
}

async function loadFuncs() {
    // todos=1: carrega ativos e inativos para o toggle "Exibir inativos"
    const r = await fetch('/api/v1/funcionarios?todos=1');
    _todosFunc = r.ok ? (await appReadJson(r)).data : [];
    if (!Array.isArray(_todosFunc)) _todosFunc = [];
    renderFuncs();
    carregarTurnosPendentes().then(renderFuncs);
    const editId = new URLSearchParams(window.location.search).get('edit');
    if (editId) {
        editFunc(Number(editId));
    }
}

document.getElementById('toggle-inativos').addEventListener('change', renderFuncs);

document.getElementById('mf-criar-login').addEventListener('change', function() {
    document.getElementById('mf-login-fields').hidden = !this.checked;
});

function setFotoPreview(url, statusText = '') {
    const img = document.getElementById('mf-foto-preview');
    const placeholder = document.getElementById('mf-foto-placeholder');
    const status = document.getElementById('mf-foto-status');
    if (url) {
        img.src = url;
        img.hidden = false;
        placeholder.hidden = true;
        status.textContent = statusText || 'Foto carregada';
    } else {
        img.hidden = true;
        img.removeAttribute('src');
        placeholder.hidden = false;
        status.textContent = statusText || 'Nenhuma foto selecionada';
    }
}

function resetFotoForm(f = null) {
    _fotoPendenteDataUrl = '';
    _fotoRemover = false;
    document.getElementById('mf-foto-file').value = '';
    const url = f && f.foto_url ? `${f.foto_url}?v=${Date.now()}` : '';
    setFotoPreview(url, url ? 'Foto atual cadastrada' : 'Nenhuma foto cadastrada');
}

function fotoFileToDataUrl(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(new Error('Erro ao ler a foto.'));
        reader.readAsDataURL(file);
    });
}

/** Reduz a foto para caber no limite de 2,5 MB e acelerar o upload (tunel/mobile). */
async function compressFotoDataUrl(dataUrl, maxSide = 1280, quality = 0.82) {
    if (!dataUrl || typeof dataUrl !== 'string') return dataUrl;
    return new Promise((resolve) => {
        const img = new Image();
        img.onload = () => {
            try {
                let { width, height } = img;
                const scale = Math.min(1, maxSide / Math.max(width, height));
                width = Math.max(1, Math.round(width * scale));
                height = Math.max(1, Math.round(height * scale));
                const canvas = document.createElement('canvas');
                canvas.width = width;
                canvas.height = height;
                const ctx = canvas.getContext('2d');
                ctx.drawImage(img, 0, 0, width, height);
                resolve(canvas.toDataURL('image/jpeg', quality));
            } catch (_err) {
                resolve(dataUrl);
            }
        };
        img.onerror = () => resolve(dataUrl);
        img.src = dataUrl;
    });
}

document.getElementById('mf-foto-file').addEventListener('change', async function() {
    const file = this.files[0];
    if (!file) return;
    if (!['image/png', 'image/jpeg'].includes(file.type)) {
        showToast('Use uma foto em PNG ou JPG.', 'warning');
        this.value = '';
        return;
    }
    // Aceita ate 12 MB no arquivo original; a compressao reduz antes de enviar.
    if (file.size > 12_000_000) {
        showToast('Foto muito grande. Use imagem ate 12 MB.', 'warning');
        this.value = '';
        return;
    }
    try {
        const raw = await fotoFileToDataUrl(file);
        _fotoPendenteDataUrl = await compressFotoDataUrl(raw);
        _fotoRemover = false;
        setFotoPreview(_fotoPendenteDataUrl, file.name || 'Nova foto selecionada');
    } catch (error) {
        showToast(error.message || 'Erro ao carregar a foto.', 'error');
    }
});

document.getElementById('btn-mf-remove-foto').addEventListener('click', () => {
    _fotoPendenteDataUrl = '';
    _fotoRemover = true;
    document.getElementById('mf-foto-file').value = '';
    setFotoPreview('', 'Foto marcada para remover ao salvar');
});

async function syncFotoFuncionario(funcId) {
    if (!funcId) return;
    if (!_fotoRemover && !_fotoPendenteDataUrl) return;
    if (_fotoRemover) {
        const r = await fetch(`/api/v1/funcionarios/${encodeURIComponent(funcId)}/foto`, {
            method: 'DELETE',
            headers: {'X-CSRFToken': window.csrfToken},
            timeoutMs: 60000
        });
        if (!r || !r.ok) {
            const err = r ? await r.json().catch(() => ({})) : {};
            throw new Error(err.error?.message || err.error || 'Erro ao remover foto.');
        }
    }
    if (_fotoPendenteDataUrl) {
        const r = await fetch(`/api/v1/funcionarios/${encodeURIComponent(funcId)}/foto`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.csrfToken
            },
            body: JSON.stringify({foto_data_url: _fotoPendenteDataUrl}),
            timeoutMs: 60000
        });
        if (!r || !r.ok) {
            const err = r ? await r.json().catch(() => ({})) : {};
            throw new Error(err.error?.message || err.error || 'Erro ao salvar foto.');
        }
    }
    _fotoPendenteDataUrl = '';
    _fotoRemover = false;
}

document.getElementById('btn-novo').addEventListener('click', () => {
    document.getElementById('modalFuncTitle').innerHTML = '<i class="bi bi-person-plus-fill me-2"></i>Novo Funcionário';
    document.getElementById('mf-id').value = '';
    resetFotoForm();
    ['mf-nome','mf-cargo','mf-cpf','mf-cnpj','mf-pix','mf-admissao','mf-relogio-id'].forEach(id => document.getElementById(id).value = '');
    document.getElementById('mf-departamento').value = 'Administrativo';
    document.getElementById('mf-valor-hora').value = '0';
    document.getElementById('mf-salario-mensal').value = '0';
    document.getElementById('mf-carga-horaria-mensal').value = '220';
    document.getElementById('mf-carga-horaria').value = '08:45';
    document.getElementById('mf-tipo-pagamento').value = 'hora';
    toggleTipoPagamento();
    document.getElementById('mf-status').value = 'Ativo';
    document.getElementById('mf-assinatura-digital').checked = false;
    document.getElementById('mf-banco-horas').checked = false;
    document.getElementById('mf-jornada-section').hidden = true;
    document.getElementById('mf-criar-login').checked = false;
    document.getElementById('mf-login-fields').hidden = true;
    document.getElementById('mf-login-username').value = '';
    document.getElementById('mf-login-password').value = '';
    document.getElementById('mf-login-role').value = 'padrao';
    document.getElementById('mf-login-section').hidden = false;
    bsModalFunc.show();
});

window.editFunc = async function(id) {
    const f = _todosFunc.find(x => Number(x.id) === Number(id));
    if (!f) return;
    document.getElementById('modalFuncTitle').innerHTML = '<i class="bi bi-pencil-fill me-2"></i>Editar Funcionário';
    document.getElementById('mf-id').value          = f.id;
    resetFotoForm(f);
    document.getElementById('mf-nome').value         = f.nome || '';
    document.getElementById('mf-relogio-id').value   = f.relogio_id || f.id || '';
    document.getElementById('mf-cargo').value        = f.cargo || '';
    document.getElementById('mf-departamento').value = f.departamento || 'Administrativo';
    document.getElementById('mf-cpf').value          = f.cpf || '';
    document.getElementById('mf-cnpj').value         = f.cnpj_terceirizado || '';
    document.getElementById('mf-pix').value          = f.pix || '';
    document.getElementById('mf-tipo-pagamento').value = f.tipo_pagamento || 'hora';
    document.getElementById('mf-valor-hora').value   = f.valor_hora || 0;
    document.getElementById('mf-salario-mensal').value = f.salario_mensal || 0;
    document.getElementById('mf-carga-horaria-mensal').value = f.carga_horaria_mensal || 220;
    document.getElementById('mf-carga-horaria').value = decimalToHHMM(f.carga_horaria || 8.75);
    toggleTipoPagamento();
    document.getElementById('mf-admissao').value     = f.data_admissao || '';
    document.getElementById('mf-status').value       = f.status || 'Ativo';
    document.getElementById('mf-assinatura-digital').checked = Number(f.assinatura_digital_ativa || 0) === 1;
    document.getElementById('mf-banco-horas').checked = Number(f.banco_horas_ativo || 0) === 1;
    document.getElementById('mf-jornada-section').hidden = false;
    document.getElementById('mf-link-escala').href = analyticsGestaoEscalaUrl(f.id);
    carregarTurnosFuncionario(f);

    document.getElementById('mf-login-novo').hidden = true;
    document.getElementById('mf-login-editar').hidden = false;
    document.getElementById('mf-login-section').hidden = false;

    const lr = await fetch(`/api/v1/funcionarios/${id}/login`);
    const login = (await appReadJson(lr)).data || {};
    const container = document.getElementById('mf-login-existente');
    if (login && login.id) {
        container.innerHTML = `
            <div class="col-md-4">
                <label class="form-label fw-semibold">Usuário</label>
                <input type="text" class="form-control form-control-sm" id="mf-edit-username" value="${escHtml(login.username)}">
                <input type="hidden" id="mf-edit-uid" value="${escHtml(login.id)}">
            </div>
            <div class="col-md-4">
                <label class="form-label fw-semibold">Nova Senha</label>
                <input type="password" class="form-control form-control-sm" id="mf-edit-password" placeholder="Deixe em branco para manter" autocomplete="new-password">
            </div>
            <div class="col-md-4">
                <label class="form-label fw-semibold">Perfil</label>
                <select class="form-select form-select-sm" id="mf-edit-role">
                    <option value="padrao" ${login.role === 'padrao' ? 'selected' : ''}>Padrão</option>
                    <option value="admin"  ${login.role === 'admin'  ? 'selected' : ''}>Administrador</option>
                </select>
            </div>`;
    } else {
        container.innerHTML = `
            <div class="col-12">
                <span class="text-muted small">Nenhum acesso criado para este funcionário.</span>
                <button type="button" class="btn btn-sm btn-outline-success ms-2" data-app-event="click" data-app-action="mostrarCriarLoginEditar" data-app-args="[]">
                    <i class="bi bi-plus-lg"></i> Criar acesso
                </button>
            </div>
            <div id="mf-login-criar-no-edit" class="row g-2 mt-1" hidden>
                <div class="col-md-4">
                    <label class="form-label fw-semibold">Usuário *</label>
                    <input type="text" class="form-control form-control-sm" id="mf-login-username" autocomplete="off">
                </div>
                <div class="col-md-4">
                    <label class="form-label fw-semibold">Senha *</label>
                    <input type="password" class="form-control form-control-sm" id="mf-login-password" autocomplete="new-password">
                </div>
                <div class="col-md-4">
                    <label class="form-label fw-semibold">Perfil</label>
                    <select class="form-select form-select-sm" id="mf-login-role">
                        <option value="padrao">Padrão</option>
                        <option value="admin">Administrador</option>
                    </select>
                </div>
            </div>`;
    }
    bsModalFunc.show();
};

window.mostrarCriarLoginEditar = function() {
    document.getElementById('mf-login-criar-no-edit').hidden = false;
};

window.toggleStatusFunc = async function(id) {
    const f = _todosFunc.find(x => Number(x.id) === Number(id));
    if (!f) return;

    const nome = f.nome || '';
    const currentStatus = f.status || 'Ativo';
    const novoStatus = currentStatus === 'Ativo' ? 'Inativo' : 'Ativo';
    const acao = currentStatus === 'Ativo' ? 'inativar' : 'reativar';

    const ok = await showConfirm(`Deseja ${acao} o funcionário "${nome}"?`, 'Alterar Status');
    if (!ok) return;

    const r = await fetch(`/api/v1/funcionarios/${id}`, {
        method: 'PATCH',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': window.csrfToken
        },
        body: JSON.stringify({status: novoStatus})
    });
    if (r.ok) {
        showToast(`Funcionário ${nome} ${novoStatus === 'Ativo' ? 'reativado' : 'inativado'} com sucesso.`, 'success');
        loadFuncs();
    } else {
        const err = await r.json().catch(() => ({}));
        showToast(err.error?.message || err.error || `Erro ao ${acao} funcionário.`, 'error');
    }
};

document.getElementById('btn-mf-save').addEventListener('click', async () => {
    const id = document.getElementById('mf-id').value;
    const body = {
        nome:              document.getElementById('mf-nome').value.trim(),
        relogio_id:        parseInt(document.getElementById('mf-relogio-id').value) || null,
        cargo:             document.getElementById('mf-cargo').value.trim(),
        cpf:               document.getElementById('mf-cpf').value.trim(),
        cnpj_terceirizado: document.getElementById('mf-cnpj').value.trim(),
        pix:               document.getElementById('mf-pix').value.trim(),
        departamento:      document.getElementById('mf-departamento').value.trim() || 'Administrativo',
        tipo_pagamento:    document.getElementById('mf-tipo-pagamento').value,
        valor_hora:        parseFloat(document.getElementById('mf-valor-hora').value) || 0,
        salario_mensal:    parseFloat(document.getElementById('mf-salario-mensal').value) || 0,
        carga_horaria_mensal: parseFloat(document.getElementById('mf-carga-horaria-mensal').value) || 220,
        carga_horaria:     hhmmToDecimal(document.getElementById('mf-carga-horaria').value),
        data_admissao:     document.getElementById('mf-admissao').value,
        status:            document.getElementById('mf-status').value,
        assinatura_digital_ativa: document.getElementById('mf-assinatura-digital').checked ? 1 : 0,
        banco_horas_ativo: document.getElementById('mf-banco-horas').checked ? 1 : 0,
    };
    if (!body.nome || !body.cargo) { showToast('Nome e Cargo são obrigatórios.', 'warning'); return; }
    // Foto no mesmo request do cadastro (evita perda se o 2o request falhar)
    if (_fotoRemover) body.foto_remover = true;
    if (_fotoPendenteDataUrl) body.foto_data_url = _fotoPendenteDataUrl;
    if (!id && document.getElementById('mf-criar-login').checked) {
        const lu = document.getElementById('mf-login-username').value.trim();
        const lp = document.getElementById('mf-login-password').value.trim();
        if (!lu || !lp) { showToast('Informe usuário e senha para o acesso.', 'warning'); return; }
        body.login_username = lu;
        body.login_password = lp;
        body.login_role     = document.getElementById('mf-login-role').value;
    }
    if (id) {
        body.id = parseInt(id);
        const uidEl = document.getElementById('mf-edit-uid');
        if (uidEl) {
            const uid = uidEl.value;
            const uname = document.getElementById('mf-edit-username').value.trim();
            const upass = document.getElementById('mf-edit-password').value.trim();
            const urole = document.getElementById('mf-edit-role').value;
            if (uid && uname) {
                body.edit_login_id       = parseInt(uid);
                body.edit_login_username = uname;
                body.edit_login_password = upass || null;
                body.edit_login_role     = urole;
            }
        } else {
            const luEl = document.getElementById('mf-login-username');
            const lpEl = document.getElementById('mf-login-password');
            const lrEl = document.getElementById('mf-login-role');
            const criarDiv = document.getElementById('mf-login-criar-no-edit');
            if (criarDiv && !criarDiv.hidden && luEl && lpEl) {
                const lu = luEl.value.trim();
                const lp = lpEl.value.trim();
                if (lu && lp) {
                    body.login_username = lu;
                    body.login_password = lp;
                    body.login_role     = lrEl ? lrEl.value : 'padrao';
                }
            }
        }
    }
    const r = await fetch('/api/v1/funcionarios/form', {
        method: id ? 'PUT' : 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': window.csrfToken
        },
        body: JSON.stringify(body),
        timeoutMs: 90000
    });
    if (r && r.ok) {
        const data = (await r.json()).data || {};
        const savedId = id ? parseInt(id) : Number(data.id || 0);
        // Fallback: se o backend nao processou a foto no body, tenta endpoint dedicado
        if (savedId && !data.foto && !data.foto_error && (_fotoPendenteDataUrl || _fotoRemover)) {
            try {
                await syncFotoFuncionario(savedId);
            } catch (error) {
                showToast(`Funcionário salvo, mas a foto não foi atualizada: ${error.message}`, 'warning');
                bsModalFunc.hide();
                loadFuncs();
                return;
            }
        }
        if (data.foto || data.foto_error === undefined) {
            _fotoPendenteDataUrl = '';
            _fotoRemover = false;
        }
        bsModalFunc.hide();
        loadFuncs();
        showToast(data.aviso || 'Funcionário salvo com sucesso!', 'success');
    } else {
        const err = r ? await r.json().catch(() => ({})) : {};
        showToast(err.error || 'Erro ao salvar funcionário.', 'error');
    }
});

loadFuncs();

function hhmmToDecimal(hhmm) {
    if (!hhmm) return 8.75;
    const parts = hhmm.split(':');
    const h = parseInt(parts[0]) || 0;
    const m = parseInt(parts[1]) || 0;
    return h + m / 60;
}

function decimalToHHMM(decimal) {
    const h = Math.floor(decimal);
    const m = Math.round((decimal - h) * 60);
    return String(h).padStart(2, '0') + ':' + String(m).padStart(2, '0');
}

function toggleTipoPagamento() {
    const tipo = document.getElementById('mf-tipo-pagamento').value;
    document.getElementById('mf-campo-valor-hora').hidden = tipo !== 'hora';
    document.getElementById('mf-campo-salario-mensal').hidden = tipo !== 'mensal';
    document.getElementById('mf-campo-carga-mensal').hidden = tipo !== 'mensal';
    document.getElementById('mf-campo-carga-diaria').hidden = tipo !== 'mensal';
}

function formatarCPF(campo) {
    // Remove tudo o que não é dígito e limita a 11 números
    let v = campo.value.replace(/\D/g, '').substring(0, 11);

    // Adiciona a máscara
    v = v.replace(/(\d{3})(\d)/, '$1.$2');
    v = v.replace(/(\d{3})(\d)/, '$1.$2');
    v = v.replace(/(\d{3})(\d{1,2})$/, '$1-$2');
    campo.value = v;
}

function formatarCNPJ(campo) {
    // Remove tudo o que não é dígito e limita a 14 números
    let v = campo.value.replace(/\D/g, '').substring(0, 14);

    v = v.replace(/(\d{2})(\d)/, '$1.$2');
    v = v.replace(/(\d{3})(\d)/, '$1.$2');
    v = v.replace(/(\d{3})(\d)/, '$1/$2');
    v = v.replace(/(\d{4})(\d{1,2})$/, '$1-$2');
    campo.value = v;
}
