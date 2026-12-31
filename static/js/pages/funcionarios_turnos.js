/* global renderFuncs */
// Turnos de cada funcionário CLT: cadastro individual e conferência das sugestões.
const DIAS_TURNO = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'];
const CAMPOS_TURNO = ['entrada1', 'saida1', 'entrada2', 'saida2'];
const ROTULOS_TURNO = ['Entra', 'Sai', 'Volta', 'Sai'];
const turnosPendentes = new Map();
let turnosFuncionario = null;
let linhasTurno = 0;

function minutosDoTurno(entrada, saida) {
    if (!entrada || !saida) return 0;
    const [e, s] = [entrada, saida].map(hora => Number(hora.slice(0, 2)) * 60 + Number(hora.slice(3, 5)));
    return (s - e + 1440) % 1440;
}

function totalDoHorario(grupo) {
    return minutosDoTurno(grupo.entrada1, grupo.saida1) + minutosDoTurno(grupo.entrada2, grupo.saida2);
}

function duracaoTexto(minutos) {
    return `${Math.floor(minutos / 60)}h${String(minutos % 60).padStart(2, '0')}`;
}

function horarioTexto(grupo) {
    const segundo = grupo.entrada2 ? ` e ${grupo.entrada2} às ${grupo.saida2}` : '';
    return `${grupo.dias.map(dia => DIAS_TURNO[dia]).join(', ')}: ${grupo.entrada1} às ${grupo.saida1}${segundo} (${duracaoTexto(totalDoHorario(grupo))})`;
}

async function gravarTurnos(funcId, inicio, turnos) {
    const r = await fetch(`/api/v1/funcionarios/${Number(funcId)}/turnos`, {
        method: 'PUT',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
        body: JSON.stringify({inicio, turnos})
    });
    const dados = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(dados.error?.message || 'Erro ao salvar os turnos.');
    turnosPendentes.delete(Number(funcId));
    mostrarAvisoTurnos();
    return dados.data;
}

function mostrarAvisoTurnos() {
    const total = turnosPendentes.size;
    document.getElementById('turnos-aviso').hidden = total === 0;
    document.getElementById('turnos-aviso-texto').textContent =
        `${total} funcionário(s) CLT sem turnos. Sem eles, a falta em um turno é calculada pelo total do dia.`;
}

async function carregarTurnosPendentes() {
    const r = await fetch('/api/v1/funcionarios/turnos/pendentes');
    if (!r.ok) return;
    const dados = (await r.json()).data;
    turnosPendentes.clear();
    dados.funcionarios.forEach(item => turnosPendentes.set(Number(item.funcionario_id), item));
    document.getElementById('turnos-pendentes-inicio').value = dados.inicio_sugerido;
    mostrarAvisoTurnos();
}

window.abrirTurnosPendentes = function() {
    const itens = [...turnosPendentes.values()];
    document.getElementById('turnos-pendentes-lista').innerHTML = itens.map(item => {
        const id = Number(item.funcionario_id);
        const carga = `Jornada no cadastro: ${duracaoTexto(item.carga_min)}`;
        if (!item.sugestao.length) {
            return `<div class="border-bottom py-2"><div class="fw-semibold">${escHtml(item.nome)}</div>
                <div class="small text-muted">Poucas batidas completas para sugerir. ${carga}.</div></div>`;
        }
        const confere = item.sugestao.every(grupo => Math.abs(totalDoHorario(grupo) - item.carga_min) <= 10);
        return `<div class="form-check border-bottom py-2">
            <input class="form-check-input" type="checkbox" id="turno-pendente-${id}" value="${id}" ${confere ? 'checked' : ''}>
            <label class="form-check-label" for="turno-pendente-${id}"><span class="fw-semibold">${escHtml(item.nome)}</span>
                ${item.sugestao.map(grupo => `<span class="d-block small">${escHtml(horarioTexto(grupo))}</span>`).join('')}
                <span class="d-block small text-muted">${carga}${confere ? '' : ', diferente das batidas. Confira antes de marcar'}.</span>
            </label></div>`;
    }).join('');
    bootstrap.Modal.getOrCreateInstance(document.getElementById('modalTurnos')).show();
};

window.confirmarTurnosPendentes = async function() {
    const marcados = [...document.querySelectorAll('#turnos-pendentes-lista input:checked')].map(el => Number(el.value));
    const inicio = document.getElementById('turnos-pendentes-inicio').value;
    if (!marcados.length) { showToast('Marque pelo menos um funcionário.', 'warning'); return; }
    const botao = document.getElementById('btn-turnos-confirmar');
    botao.disabled = true;
    let salvos = 0;
    try {
        for (const id of marcados) {
            await gravarTurnos(id, inicio, turnosPendentes.get(id).sugestao);
            salvos += 1;
        }
        showToast(`Turnos de ${salvos} funcionário(s) salvos.`, 'success');
        bootstrap.Modal.getInstance(document.getElementById('modalTurnos')).hide();
    } catch (erro) {
        showToast(`${salvos} salvo(s). ${erro.message}`, 'error');
        window.abrirTurnosPendentes();
    } finally {
        botao.disabled = false;
        renderFuncs();
    }
};

function linhaDeTurno(grupo) {
    const n = ++linhasTurno;
    const dias = DIAS_TURNO.map((nome, dia) => `<div class="form-check form-check-inline me-2">
        <input class="form-check-input" type="checkbox" id="turno-${n}-dia-${dia}" value="${dia}" ${grupo.dias.includes(dia) ? 'checked' : ''}>
        <label class="form-check-label small" for="turno-${n}-dia-${dia}">${nome}</label></div>`).join('');
    const horas = CAMPOS_TURNO.map((campo, i) => `<div class="col-6 col-md-3">
        <label class="form-label small mb-1" for="turno-${n}-${campo}">${ROTULOS_TURNO[i]}</label>
        <input type="time" class="form-control form-control-sm" id="turno-${n}-${campo}" data-campo="${campo}" value="${escHtml(grupo[campo] || '')}"></div>`).join('');
    return `<div class="border rounded p-2 mb-2" data-linha-turno="${n}">
        <div class="d-flex flex-wrap align-items-center">${dias}
            <button type="button" class="btn btn-outline-danger btn-xs ms-auto" data-app-event="click" data-app-action="removerHorarioTurno" data-app-args="[${n}]" aria-label="Remover este horário"><i class="bi bi-trash"></i></button>
        </div><div class="row g-2 mt-0">${horas}</div></div>`;
}

function mostrarTurnos(grupos) {
    const vazio = {dias: [0, 1, 2, 3, 4]};
    document.getElementById('mf-turnos-linhas').innerHTML = (grupos.length ? grupos : [vazio]).map(linhaDeTurno).join('');
}

window.adicionarHorarioTurno = function() {
    document.getElementById('mf-turnos-linhas').insertAdjacentHTML('beforeend', linhaDeTurno({dias: []}));
};

window.removerHorarioTurno = function(n) {
    document.querySelector(`[data-linha-turno="${Number(n)}"]`)?.remove();
};

window.usarSugestaoTurnos = function() {
    mostrarTurnos(turnosFuncionario.sugestao);
};

async function carregarTurnosFuncionario(func) {
    const clt = func.tipo_pagamento === 'mensal' && !func.cnpj_terceirizado;
    const painel = document.getElementById('mf-turnos');
    const ajuda = document.getElementById('mf-turnos-ajuda');
    painel.hidden = true;
    turnosFuncionario = null;
    ajuda.textContent = clt ? 'Carregando...' : 'Só para CLT mensalista.';
    if (!clt) return;
    const r = await fetch(`/api/v1/funcionarios/${Number(func.id)}/turnos`);
    if (document.getElementById('mf-id').value !== String(func.id)) return;
    if (!r.ok) { ajuda.textContent = 'Não foi possível carregar os turnos.'; return; }
    turnosFuncionario = (await r.json()).data;
    preencherTurnos();
}

function preencherTurnos() {
    const dados = turnosFuncionario;
    document.getElementById('mf-turnos-ajuda').textContent = dados.inicio
        ? `Valem desde ${dados.inicio.split('-').reverse().join('/')}. Para quem tem um turno só, deixe Volta e o segundo Sai em branco.`
        : 'Sem turnos cadastrados: a falta em um turno é calculada pelo total do dia. Para quem tem um turno só, deixe Volta e o segundo Sai em branco.';
    document.getElementById('mf-turnos-inicio').value = dados.inicio_sugerido;
    document.getElementById('mf-turnos-sugerir').hidden = dados.sugestao.length === 0;
    mostrarTurnos(dados.turnos);
    document.getElementById('mf-turnos').hidden = false;
}

window.salvarTurnosFuncionario = async function() {
    const turnos = [...document.querySelectorAll('[data-linha-turno]')].map(linha => ({
        dias: [...linha.querySelectorAll('input[type="checkbox"]:checked')].map(el => Number(el.value)),
        ...Object.fromEntries([...linha.querySelectorAll('[data-campo]')].map(el => [el.dataset.campo, el.value]))
    }));
    const inicio = document.getElementById('mf-turnos-inicio').value;
    try {
        turnosFuncionario = await gravarTurnos(turnosFuncionario.funcionario_id, inicio, turnos);
        preencherTurnos();
        renderFuncs();
        showToast('Turnos salvos.', 'success');
    } catch (erro) {
        showToast(erro.message, 'error');
    }
};
