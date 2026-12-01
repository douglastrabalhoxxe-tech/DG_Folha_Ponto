let paginaAtual = 1;

// Adoção do helper central de DOM seguro (§4.15). Fallback equivalente caso o
// script canônico ainda não esteja carregado.
const FolhaDomSafe = window.FolhaDomSafe || (function () {
    const marcados = new WeakSet();
    const escape = (value) => {
        if (value === null || value === undefined) return '';
        // Nao delegar a escHtml aqui: escHtml e alias desta funcao (htmlEscape),
        // o que causaria recursao infinita quando o helper canonical nao foi carregado.
        const mapa = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
        return String(value).replace(/[&<>"']/g, (char) => mapa[char]);
    };
    const trust = (html) => {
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
    return { htmlEscape: escape, setText: (el, value) => { if (el) el.textContent = value === null || value === undefined ? '' : String(value); return el; }, safeHtml: tag, trust };
})();
const { htmlEscape, setText, safeHtml, trust } = FolhaDomSafe;
// escHtml ja e definido globalmente por layout__main.js (carregado antes).
// Nao redeclarar aqui: 'const escHtml' colidiria com essa declaracao global
// e causaria SyntaxError, impedindo a definicao de carregarLogs.

async function carregarLogs(pagina = 1) {
    paginaAtual = pagina;
    const usuario = document.getElementById('filtro-usuario').value;
    const acao = document.getElementById('filtro-acao').value;
    const tabela = document.getElementById('filtro-tabela').value;
    const limite = document.getElementById('filtro-limite').value;

    const params = new URLSearchParams();
    if (usuario) params.append('usuario', usuario);
    if (acao) params.append('acao', acao);
    if (tabela) params.append('tabela', tabela);
    params.append('limite', limite);
    params.append('pagina', pagina);

    try {
        const r = await fetch('/api/v1/auditoria?' + params.toString(), {
            headers: {'X-CSRFToken': window.csrfToken}
        });
        const payload = await appReadJson(r);
        const data = {
            logs: payload.data || [],
            pagina: payload.meta?.pagina || 1,
            total_paginas: payload.meta?.total_paginas || 0,
            total: payload.meta?.total || 0
        };

        const tbody = document.getElementById('tbody-logs');
        if (data.logs.length === 0) {
            tbody.innerHTML = safeHtml`<tr><td colspan="6">${trust(appEmptyState('Nenhum log encontrado', 'Revise usuário, ação, tabela ou limite de registros.', 'bi-search'))}</td></tr>`;
            document.getElementById('paginacao-container').hidden = true;
            return;
        }

        tbody.innerHTML = data.logs.map(log => {
            const dataFormatada = new Date(log.data_hora).toLocaleString('pt-BR');
            let detalhes = '-';
            try {
                detalhes = log.detalhes ? formatarDetalhesAuditoria(JSON.parse(log.detalhes), log) : '-';
            } catch (e) {
                detalhes = log.detalhes || '-';
            }
            return `
                <tr>
                    <td data-label="Data/Hora">${escHtml(dataFormatada)}</td>
                    <td class="app-card-title" data-label="Usuário"><span class="badge bg-secondary">${escHtml(log.usuario)}</span></td>
                    <td data-label="Ação"><span class="badge ${getAcaoBadgeClass(log.acao)}">${escHtml(getAcaoLabel(log.acao))}</span></td>
                    <td data-label="Área">${escHtml(getTabelaLabel(log.tabela))}</td>
                    <td data-label="Registro">${escHtml(log.registro_id || '-')}</td>
                    <td class="app-card-detail" data-label="Resumo">${renderDetalhesAuditoria(detalhes)}</td>
                </tr>
            `;
        }).join('');

        // Atualizar paginação
        atualizarPaginacao(data.pagina, data.total_paginas, data.total);

    } catch (e) {
        showToast('Erro ao carregar logs: ' + e.message, 'error');
    }
}

function atualizarPaginacao(pagina, totalPaginas, total) {
    document.getElementById('pagina-atual').textContent = pagina;
    document.getElementById('total-paginas').textContent = totalPaginas;
    document.getElementById('total-registros').textContent = total;

    const paginacao = document.getElementById('paginacao');
    paginacao.innerHTML = '';

    if (totalPaginas <= 1) {
        document.getElementById('paginacao-container').hidden = true;
        return;
    }

    document.getElementById('paginacao-container').hidden = false;

    // Anterior
    const prevLi = document.createElement('li');
    prevLi.className = `page-item ${pagina === 1 ? 'disabled' : ''}`;
    prevLi.innerHTML = `<button class="page-link" type="button" data-app-event="click" data-app-action="carregarLogs" data-app-args="[${pagina - 1}]">Anterior</button>`;
    paginacao.appendChild(prevLi);

    // Páginas
    const start = Math.max(1, pagina - 2);
    const end = Math.min(totalPaginas, pagina + 2);

    if (start > 1) {
        const li = document.createElement('li');
        li.className = 'page-item';
        li.innerHTML = `<button class="page-link" type="button" data-app-event="click" data-app-action="carregarLogs" data-app-args="[1]">1</button>`;
        paginacao.appendChild(li);
        if (start > 2) {
            const li = document.createElement('li');
            li.className = 'page-item disabled';
            li.innerHTML = '<span class="page-link">...</span>';
            paginacao.appendChild(li);
        }
    }

    for (let i = start; i <= end; i++) {
        const li = document.createElement('li');
        li.className = `page-item ${i === pagina ? 'active' : ''}`;
        li.innerHTML = `<button class="page-link" type="button" data-app-event="click" data-app-action="carregarLogs" data-app-args="[${i}]">${i}</button>`;
        paginacao.appendChild(li);
    }

    if (end < totalPaginas) {
        if (end < totalPaginas - 1) {
            const li = document.createElement('li');
            li.className = 'page-item disabled';
            li.innerHTML = '<span class="page-link">...</span>';
            paginacao.appendChild(li);
        }
        const li = document.createElement('li');
        li.className = 'page-item';
        li.innerHTML = `<button class="page-link" type="button" data-app-event="click" data-app-action="carregarLogs" data-app-args="[${totalPaginas}]">${totalPaginas}</button>`;
        paginacao.appendChild(li);
    }

    // Próximo
    const nextLi = document.createElement('li');
    nextLi.className = `page-item ${pagina === totalPaginas ? 'disabled' : ''}`;
    nextLi.innerHTML = `<button class="page-link" type="button" data-app-event="click" data-app-action="carregarLogs" data-app-args="[${pagina + 1}]">Próximo</button>`;
    paginacao.appendChild(nextLi);
}

function getAcaoBadgeClass(acao) {
    switch (acao) {
        case 'LOGIN': return 'bg-success';
        case 'LOGOUT': return 'bg-info';
        case 'INSERT': return 'bg-primary';
        case 'UPDATE': return 'bg-warning';
        case 'AJUSTE_MANUAL': return 'bg-warning';
        case 'DELETE': return 'bg-danger';
        default: return 'bg-secondary';
    }
}

function getAcaoLabel(acao) {
    const labels = {
        LOGIN: 'Login',
        LOGOUT: 'Logout',
        INSERT: 'Criou',
        UPDATE: 'Editou',
        AJUSTE_MANUAL: 'Ajuste manual',
        DELETE: 'Excluiu',
        UPDATE_PERMISSIONS: 'Permissões',
        APPLY_PERMISSION_PROFILE: 'Perfil',
        FECHAMENTO_PAGO: 'Pago',
        FECHAMENTO_TRANSFERIDO: 'Transferiu',
        ASSINATURA_ESPELHO: 'Assinou',
        FECHAMENTO_GUIADO_ETAPA: 'Etapa',
        FECHAMENTO_GUIADO_FINALIZADO: 'Finalizou',
        FECHAMENTO_GUIADO_REABERTO: 'Reabriu',
        FECHAMENTO_ACEITE_LIBERADO: 'Liberou aceite',
        FECHAMENTO_ACEITE_REVOGADO: 'Desfez liberação',
        CONTINGENCIA_CRIADA: 'Contingência',
        CONTINGENCIA_REVISADA: 'Revisão'
    };
    return labels[acao] || acao || '-';
}

function getTabelaLabel(tabela) {
    const labels = {
        registros_ponto: 'Ponto',
        tablet_batidas: 'Ponto móvel',
        vales: 'Vales',
        usuarios: 'Usuários',
        funcionarios: 'Funcionários',
        fechamentos_mensais: 'Fechamento',
        assinaturas_espelho_ponto: 'Assinatura',
        fechamento_mensal_etapas: 'Fechamento guiado',
        fechamento_mensal_guiado: 'Fechamento guiado',
        contingencia_operacional: 'Contingência'
    };
    return labels[tabela] || tabela || '-';
}

function renderDetalhesAuditoria(detalhes) {
    const linhas = String(detalhes || '-')
        .split('\n')
        .map(linha => linha.trim())
        .filter(Boolean);

    if (!linhas.length) {
        return '<div class="audit-detail-text text-muted">-</div>';
    }

    if (linhas.length === 1) {
        return `<div class="audit-detail-text audit-detail-main">${escHtml(linhas[0])}</div>`;
    }

    return `
        <details class="audit-detail-text audit-detail-disclosure">
            <summary>${escHtml(linhas[0])}</summary>
            ${linhas.slice(1).map(linha => `
                <div class="audit-detail-line">${escHtml(linha)}</div>
            `).join('')}
        </details>
    `;
}

function formatarDetalhesAuditoria(detalhes, log) {
    if (!detalhes || typeof detalhes !== 'object') {
        return formatarValorAuditoria(detalhes);
    }

    if (log.acao === 'LOGIN') {
        return detalhes.ip
            ? `Login realizado.\nIP: ${detalhes.ip}`
            : 'Login realizado.';
    }

    if (log.acao === 'LOGOUT') {
        return 'Logout realizado.';
    }

    if (log.tabela === 'registros_ponto') {
        return formatarDetalhesPonto(detalhes, log);
    }

    if (log.tabela === 'vales') {
        return formatarDetalhesVale(detalhes, log);
    }

    if (log.tabela === 'usuarios') {
        return formatarDetalhesUsuario(detalhes, log);
    }

    if (log.tabela === 'funcionarios') {
        return formatarDetalhesFuncionario(detalhes, log);
    }

    return formatarDetalhesGenericos(detalhes, log);
}

function formatarDetalhesPonto(detalhes, log) {
    const alteracoes = Array.isArray(detalhes.alteracoes) ? detalhes.alteracoes : [];
    const funcionario = detalhes.funcionario_nome || detalhes.funcionario_id || detalhes.depois?.funcionario_id || detalhes.antes?.funcionario_id;
    const data = detalhes.data || detalhes.depois?.data || detalhes.antes?.data;
    const contexto = formatarContextoFuncionarioData(funcionario, data);
    const exclusaoManual = log.acao === 'AJUSTE_MANUAL' && detalhes.operacao_manual === 'exclusao';
    let titulo;
    if (log.acao === 'AJUSTE_MANUAL') {
        titulo = exclusaoManual
            ? `Ponto excluído manualmente${contexto}.`
            : `Ponto editado manualmente${contexto}.`;
    } else if (log.acao === 'INSERT') {
        titulo = `Ponto criado${contexto}.`;
    } else if (log.acao === 'DELETE') {
        titulo = `Ponto excluído${contexto}.`;
    } else if (log.acao === 'IMPORT_PONTO') {
        titulo = `Ponto importado${contexto}.`;
    } else {
        titulo = `Ponto editado${contexto}.`;
    }

    const linhas = [titulo];

    if (alteracoes.length) {
        alteracoes.forEach(item => {
            const label = labelCampoAuditoria(item.label || item.campo);
            const antes = formatarValorAuditoria(item.antes);
            const depois = formatarValorAuditoria(item.depois);
            if (antes === depois && antes !== 'vazio') {
                linhas.push(`${label}: mantido como ${depois} (ajuste de formato)`);
            } else {
                linhas.push(`${label}: ${antes} -> ${depois}`);
            }
        });
    } else {
        const batidas = formatarBatidasPonto(detalhes);
        const status = detalhes.status || detalhes.status_dia || detalhes.depois?.status || detalhes.depois?.status_dia;
        if (status) linhas.push(`Status: ${formatarValorAuditoria(status)}`);
        linhas.push(batidas ? `Batidas: ${batidas}` : 'Batidas: sem horários informados');
    }

    if (detalhes.observacao) {
        linhas.push(`Obs.: ${formatarValorAuditoria(detalhes.observacao)}`);
    }
    if (detalhes.justificativa_alteracao) {
        linhas.push(`Justificativa da alteração: ${formatarValorAuditoria(detalhes.justificativa_alteracao)}`);
    }

    return linhas.join('\n');
}

function formatarDetalhesVale(detalhes, log) {
    const funcionario = detalhes.funcionario_nome || detalhes.funcionario_id;
    const contexto = funcionario ? ` do funcionário ${funcionario}` : '';

    if (log.acao === 'UPDATE') {
        const antigo = formatarMoedaAuditoria(detalhes.valor_antigo);
        const novo = formatarMoedaAuditoria(detalhes.valor_novo);
        const linhas = [`Vale editado${contexto}.`, `Valor: ${antigo} -> ${novo}`];
        if (detalhes.data) linhas.push(`Data: ${formatarDataAuditoria(detalhes.data)}`);
        return linhas.join('\n');
    }

    const acao = log.acao === 'DELETE' ? 'Vale excluído' : 'Vale criado';
    const linhas = [`${acao}${contexto}.`];
    if (detalhes.valor !== undefined) linhas.push(`Valor: ${formatarMoedaAuditoria(detalhes.valor)}`);
    if (detalhes.data) linhas.push(`Data: ${formatarDataAuditoria(detalhes.data)}`);
    return linhas.join('\n');
}

function formatarDetalhesUsuario(detalhes, log) {
    if (log.acao === 'UPDATE_PERMISSIONS') {
        const permissoes = Array.isArray(detalhes.permissions) ? detalhes.permissions : [];
        const alvo = detalhes.target_user || 'usuário';
        const resumo = permissoes.length
            ? `${permissoes.length} permissão(ões): ${resumirLista(permissoes, 5)}`
            : 'Sem permissões dedicadas';
        return `Permissões atualizadas para ${alvo}.\n${resumo}`;
    }

    if (log.acao === 'APPLY_PERMISSION_PROFILE') {
        const alvo = detalhes.target_user || 'usuário';
        const perfil = detalhes.profile_key || 'perfil não informado';
        const total = Array.isArray(detalhes.permissions) ? detalhes.permissions.length : 0;
        return `Perfil aplicado para ${alvo}.\nPerfil: ${perfil}. Permissões: ${total}`;
    }

    return formatarDetalhesGenericos(detalhes, log);
}

function formatarDetalhesFuncionario(detalhes, log) {
    const funcionario = detalhes.funcionario_id || log.registro_id;
    const contexto = funcionario ? ` ${funcionario}` : '';

    if (Array.isArray(detalhes.campos_alterados) && detalhes.campos_alterados.length) {
        return `Funcionário${contexto} editado.\nCampos alterados: ${detalhes.campos_alterados.map(labelCampoAuditoria).join(', ')}`;
    }

    if (Array.isArray(detalhes.campos) && detalhes.campos.length) {
        const acao = log.acao === 'DELETE' ? 'excluído/inativado' : 'criado';
        return `Funcionário${contexto} ${acao}.\nCampos registrados: ${detalhes.campos.map(labelCampoAuditoria).join(', ')}`;
    }

    return formatarDetalhesGenericos(detalhes, log);
}

function formatarDetalhesGenericos(detalhes, log) {
    const area = getTabelaLabel(log.tabela);
    const acao = getAcaoLabel(log.acao);
    const ignorar = new Set(['antes', 'depois', 'alteracoes']);
    const linhas = [`${acao} em ${area}.`];

    Object.entries(detalhes)
        .filter(([campo]) => !ignorar.has(campo))
        .slice(0, 6)
        .forEach(([campo, valor]) => {
            linhas.push(`${labelCampoAuditoria(campo)}: ${formatarValorAuditoria(valor)}`);
        });

    return linhas.join('\n');
}

function formatarContextoFuncionarioData(funcionario, data) {
    const partes = [];
    if (funcionario) partes.push(`funcionário ${funcionario}`);
    if (data) partes.push(formatarDataAuditoria(data));
    return partes.length ? ` (${partes.join(', ')})` : '';
}

function formatarBatidasPonto(detalhes) {
    const origem = detalhes.depois || detalhes;
    const campos = [
        ['entrada1', 'Entrada 1'],
        ['saida1', 'Saída 1'],
        ['entrada2', 'Entrada 2'],
        ['saida2', 'Saída 2'],
        ['entrada3', 'Entrada 3'],
        ['saida3', 'Saída 3']
    ];

    return campos
        .map(([campo, label]) => {
            const valor = formatarValorAuditoria(origem[campo]);
            return valor !== 'vazio' ? `${label} ${valor}` : '';
        })
        .filter(Boolean)
        .join('; ');
}

function labelCampoAuditoria(campo) {
    const raw = String(campo || '').trim();
    const key = raw
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .toLowerCase()
        .replace(/[\s_]+/g, '');
    const labels = {
        funcionarioid: 'Funcionário',
        funcionarionome: 'Funcionário',
        data: 'Data',
        status: 'Status',
        statusdia: 'Status',
        entrada1: 'Entrada 1',
        saida1: 'Saída 1',
        entrada2: 'Entrada 2',
        saida2: 'Saída 2',
        entrada3: 'Entrada 3',
        saida3: 'Saída 3',
        observacao: 'Observação',
        valor: 'Valor',
        valorantigo: 'Valor antigo',
        valornovo: 'Valor novo',
        valorliquido: 'Valor líquido',
        mes: 'Mês',
        ano: 'Ano',
        mesdesconto: 'Mês de desconto',
        anodesconto: 'Ano de desconto',
        targetuser: 'Usuário alterado',
        permissions: 'Permissões',
        profilekey: 'Perfil',
        camposalterados: 'Campos alterados',
        campossensiveis: 'Campos sensíveis',
        etapakey: 'Etapa',
        cenario: 'Cenário',
        parecer: 'Parecer'
    };

    if (labels[key]) return labels[key];
    if (!raw) return 'Campo';
    return raw.replace(/_/g, ' ').replace(/\b\w/g, letra => letra.toUpperCase());
}

function formatarValorAuditoria(valor) {
    if (valor === null || valor === undefined || valor === '') return 'vazio';
    if (Array.isArray(valor)) return valor.length ? resumirLista(valor, 6) : 'nenhum';
    if (typeof valor === 'object') {
        const pares = Object.entries(valor)
            .filter(([, itemValor]) => itemValor !== null && itemValor !== undefined && itemValor !== '')
            .slice(0, 4)
            .map(([campo, itemValor]) => `${labelCampoAuditoria(campo)} ${formatarValorAuditoria(itemValor)}`);
        return pares.length ? pares.join(', ') : 'vazio';
    }

    const texto = String(valor).trim();
    if (!texto) return 'vazio';
    if (/^\d{4}-\d{2}-\d{2}$/.test(texto)) return formatarDataAuditoria(texto);
    if (/^\d{2}:\d{2}:00$/.test(texto)) return texto.slice(0, 5);
    return texto;
}

function formatarDataAuditoria(valor) {
    const texto = String(valor || '').trim();
    const match = texto.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (!match) return texto || 'vazio';
    return `${match[3]}/${match[2]}/${match[1]}`;
}

function formatarMoedaAuditoria(valor) {
    if (valor === null || valor === undefined || valor === '') return 'vazio';
    const numero = Number(String(valor).replace(',', '.'));
    if (!Number.isFinite(numero)) return formatarValorAuditoria(valor);
    return numero.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}

function resumirLista(lista, limite) {
    const itens = lista.map(item => formatarValorAuditoria(item));
    if (itens.length <= limite) return itens.join(', ');
    return `${itens.slice(0, limite).join(', ')} +${itens.length - limite}`;
}

// Expor explicitamente ao window para o despachante de data-app-action (app-events.js)
window.carregarLogs = carregarLogs;

// Carregar logs ao abrir a página
carregarLogs();
