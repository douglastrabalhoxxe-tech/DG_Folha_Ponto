// Tela exclusiva de consulta de batidas — filtros por dia (padrão) e funcionário.
(function () {
    const dataInput = document.getElementById('filtro-data');
    const funcionarioSelect = document.getElementById('filtro-funcionario');
    const limiteSelect = document.getElementById('filtro-limite');
    const tbody = document.getElementById('tbody-batidas');
    const contador = document.getElementById('contador-batidas');

    // Ponte de compatibilidade (§4.15): usa o helper central de
    // static/js/core/dom-safe.js quando ele estiver carregado. Ate la,
    // delega ao escHtml global existente — mesmo escape, sem janela de risco.
    function resolverDomSafe() {
        if (window.FolhaDomSafe) return window.FolhaDomSafe;
        const marcados = new WeakSet();
        const escape = value => {
            if (value === null || value === undefined) return '';
            // Nao delegar a escHtml (alias desta funcao) para evitar recursao infinita.
            const mapa = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
            return String(value).replace(/[&<>"']/g, char => mapa[char]);
        };
        const trust = html => {
            const caixa = Object.freeze({ html: String(html === null || html === undefined ? '' : html) });
            marcados.add(caixa);
            return caixa;
        };
        const tag = (strings, ...values) => {
            let out = '';
            for (let i = 0; i < strings.length; i += 1) {
                out += strings[i];
                if (i < values.length) out += marcados.has(values[i]) ? values[i].html : escape(values[i]);
            }
            return out;
        };
        tag.escape = escape;
        tag.trust = trust;
        return {
            htmlEscape: escape,
            setText: (el, value) => {
                if (el) el.textContent = value === null || value === undefined ? '' : String(value);
                return el;
            },
            safeHtml: tag,
            trust
        };
    }
    const domBatidas = resolverDomSafe();
    const { htmlEscape, setText, safeHtml, trust } = domBatidas;

    function hojeIso() {
        const agora = new Date();
        const offset = agora.getTimezoneOffset() * 60000;
        return new Date(agora.getTime() - offset).toISOString().slice(0, 10);
    }

    function texto(value, fallback = '-') {
        const s = String(value ?? '').trim();
        return s ? htmlEscape(s) : htmlEscape(fallback);
    }

    function badge(value) {
        const raw = String(value || '').toLowerCase();
        if (!raw) return '<span class="badge text-bg-light border">-</span>';
        const mapa = {
            aprovada: 'success', aprovado: 'success', aplicado: 'success',
            pendente: 'warning', horario_suspeito: 'warning',
            rejeitada: 'danger', erro: 'danger'
        };
        return safeHtml`<span class="badge text-bg-${mapa[raw] || 'secondary'}">${trust(texto(value))}</span>`;
    }

    async function carregarFuncionarios() {
        try {
            const r = await fetch('/api/v1/dispositivos/funcionarios');
            if (!r.ok) return;
            const payload = await r.json();
            const itens = payload.data?.funcionarios || payload.funcionarios || [];
            funcionarioSelect.innerHTML = '<option value="">Todos os funcionários</option>' +
                itens.map(item => {
                    const fid = Number(item.funcionario_id_sistema);
                    if (!fid) return '';
                    return safeHtml`<option value="${fid}">${trust(texto(item.nome, `ID ${fid}`))}</option>`;
                }).join('');
        } catch (e) {
            // A consulta de batidas continua disponível sem o filtro de funcionário.
        }
    }

    async function carregarBatidas() {
        const params = new URLSearchParams();
        params.append('limit', limiteSelect.value || '100');
        if (dataInput.value) params.append('data', dataInput.value);
        if (funcionarioSelect.value) params.append('funcionario_id', funcionarioSelect.value);

        tbody.innerHTML = '<tr><td colspan="7" class="text-center text-muted py-4">Carregando...</td></tr>';
        try {
            const r = await fetch('/api/v1/dispositivos/batidas?' + params.toString());
            const payload = await r.json().catch(() => ({}));
            if (!r.ok) {
                throw new Error(payload.error?.message || payload.error || 'Falha ao consultar batidas.');
            }
            const itens = payload.data?.batidas || payload.batidas || [];
            setText(contador, itens.length);
            tbody.innerHTML = itens.length ? itens.map(item => {
                const hora = String(item.data_hora_local || item.data_hora_servidor || '');
                const dataHora = hora.replace('T', ' ').slice(0, 19);
                const local = item.localizacao_descricao || item.obra_local || '';
                const gps = local || (item.latitude != null && item.longitude != null
                    ? `${item.latitude}, ${item.longitude}` : '-');
                return safeHtml`<tr>
                    <td data-label="Data/Hora" class="text-nowrap">${trust(texto(dataHora))}</td>
                    <td data-label="Funcionário" class="fw-semibold">${trust(texto(item.funcionario_nome, 'Não identificado'))}</td>
                    <td data-label="Dispositivo">${trust(texto(item.dispositivo_nome || item.identificador_unico))}</td>
                    <td data-label="Validação">${trust(badge(item.validacao_status))}</td>
                    <td data-label="Revisão">${trust(badge(item.status_revisao))}</td>
                    <td data-label="Aplicação">${trust(badge(item.status_aplicacao))}</td>
                    <td data-label="Localização">${trust(texto(gps))}</td>
                </tr>`;
            }).join('') : '<tr><td colspan="7" class="text-center text-muted py-4">Nenhuma batida encontrada para o filtro selecionado.</td></tr>';
        } catch (e) {
            setText(contador, '0');
            tbody.innerHTML = safeHtml`<tr><td colspan="7" class="text-center text-danger py-4">${trust(texto(e.message))}</td></tr>`;
        }
    }

    document.addEventListener('DOMContentLoaded', () => {
        dataInput.value = hojeIso();
        Promise.all([carregarFuncionarios(), carregarBatidas()]);
        document.getElementById('btn-filtrar-batidas').addEventListener('click', carregarBatidas);
        document.getElementById('btn-limpar-batidas').addEventListener('click', () => {
            dataInput.value = hojeIso();
            funcionarioSelect.value = '';
            limiteSelect.value = '100';
            carregarBatidas();
        });
        dataInput.addEventListener('keydown', event => {
            if (event.key === 'Enter') carregarBatidas();
        });
    });
})();
