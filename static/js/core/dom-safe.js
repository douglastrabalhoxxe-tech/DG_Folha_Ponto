/**
 * dom-safe.js — política central de inserção de HTML no DG Folha Ponto.
 *
 * Objetivo: um único lugar para escapar texto e compor HTML, sem CDN e sem
 * dependências externas. Nenhuma função desta arquitetura altera contratos de
 * API, IDs, data-app-action ou o despacho global de eventos.
 *
 * API pública (exposta em window.FolhaDomSafe):
 *
 *   htmlEscape(valor)  -> string  Escapa & < > " ' exatamente como o escHtml
 *                                 global atual (textContent -> innerHTML).
 *                                 null/undefined resultam em ''.
 *   setText(elemento, valor)      Escreve somente texto (textContent).
 *                                 Retorna o próprio elemento para encadeamento.
 *   safeHtml`...${valor}...`      Template tag: escapa TODA interpolação.
 *   safeHtml.trust(html)          Marca explicitamente um fragmento já seguro
 *                                 (ex.: saída de outro template safeHtml).
 *   safeHtml.escape(valor)        Alias de htmlEscape, para conveniência.
 *
 * Regra de ouro: TODO dado vindo de fetch/API/banco/formulário entra em um
 * template safeHtml e é escapado por padrão. HTML cru só entra via trust(),
 * e somente quando o conteúdo foi produzido pelo próprio safeHtml ou é um
 * literal estático do código-fonte. NUNCA use trust() em dados da API.
 *
 * Integração (responsabilidade do coordenador — templates não fazem parte
 * deste lote): carregar ANTES dos scripts de página, junto a app-core.js:
 *
 *   <script src="{{ url_for('static', filename='js/core/dom-safe.js') }}?v={{ static_asset_version('js/core/dom-safe.js') }}"></script>
 *
 * Enquanto o script acima não é adicionado, cada página adoptante usa um
 * shim mínimo e equivalente que delega ao escHtml global existente; não há
 * mudança de comportamento nem janela em que o dado fique sem escape.
 *
 * Não há sanitizador (DOMPurify) vendorizado neste arquivo. Ver proposta de
 * vendorização no relatório de auditoria; introduzir sanitização de HTML rico
 * exige revisão separada, pois hoje a aplicação não aceita HTML do usuário.
 */
(function (global) {
    'use strict';

    // WeakSet não pode ser forjado por JSON da API: só trust() cria o wrapper.
    const trustedWrappers = new WeakSet();

    const ESCAPES = {
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    };

    /**
     * Escapa texto para uso dentro de HTML **e de atributos HTML**.
     *
     * Implementação canônica (N-01/JS-01): sempre pelo mapa de caracteres.
     * A variante `textContent -> innerHTML` NÃO escapa aspas e, por isso, era
     * insegura quando o valor ia para dentro de um atributo (`title="${...}"`).
     * O mapa também funciona em Node (testes), sem depender de document.
     */
    function htmlEscape(value) {
        if (value === null || value === undefined) return '';
        return String(value).replace(/[&<>"']/g, char => ESCAPES[char]);
    }

    // Global canônica usada pelas páginas legadas (layout__main.js e demais).
    // Declarada UMA vez aqui: as páginas não devem redeclará-la (ratchet
    // tests/test_escape_html_ratchet.py). Como este arquivo é incluído no
    // <head> de base.html/funcionario_app_base.html, ela já existe quando os
    // demais scripts rodam. Não sobrescreve uma global já presente (JS-04).
    if (typeof global.escHtml !== 'function') {
        global.escHtml = htmlEscape;
    }

    /** Escreve texto puro em um elemento. Não interpreta marcação. */
    function setText(element, value) {
        if (!element) return element;
        element.textContent = value === null || value === undefined ? '' : String(value);
        return element;
    }

    /** Marca um fragmento como HTML já seguro (produzido em código, não em dados). */
    function trust(html) {
        const wrapper = Object.freeze({ html: String(html === null || html === undefined ? '' : html) });
        trustedWrappers.add(wrapper);
        return wrapper;
    }

    function isTrusted(value) {
        return trustedWrappers.has(value);
    }

    /**
     * Template tag de composição segura.
     *
     *     safeHtml`<td>${nome}</td>`                  // nome escapado
     *     safeHtml`<td>${trust(badgeHtml)}</td>`      // fragmento já seguro
     *
     * Valores alias são escapados; objetos simples também (nunca são
     * interpretados como HTML). Arrays são escapados item a item e unidos
     * sem Pretty-print, preservando a formatação visual existente.
     */
    function safeHtml(strings, ...values) {
        // Forma de template tag: safeHtml`...`.
        if (Array.isArray(strings) && Array.isArray(strings.raw)) {
            let out = '';
            for (let index = 0; index < strings.length; index += 1) {
                out += strings[index];
                if (index < values.length) {
                    const value = values[index];
                    out += isTrusted(value) ? value.html : htmlEscape(value);
                }
            }
            return out;
        }
        // Forma funcional: safeHtml(['<b>', '</b>'], [valor]) — uso raro,
        // mantida apenas para interoperabilidade com geradores de template.
        if (Array.isArray(strings)) {
            const parts = Array.isArray(values[0]) ? values[0] : values;
            return safeHtml(Object.assign([], strings, { raw: strings }), ...parts);
        }
        return htmlEscape(strings);
    }

    safeHtml.escape = htmlEscape;
    safeHtml.trust = trust;

    const api = Object.freeze({
        htmlEscape,
        setText,
        safeHtml,
        trust,
        isTrusted
    });

    // Não sobrescreve uma instância já carregada (integração idempotente).
    if (!global.FolhaDomSafe) {
        global.FolhaDomSafe = api;
    }

    // Aliases globais explícitos pedidos pelo plano de auditoria §4.15.
    // window.setText é deliberadamente evitado (nome genérico demais);
    // as páginas leem window.FolhaDomSafe.setText.
    if (typeof global.htmlEscape !== 'function') {
        global.htmlEscape = api.htmlEscape;
    }
    if (typeof global.safeHtml !== 'function') {
        global.safeHtml = api.safeHtml;
    }
})(typeof window !== 'undefined' ? window : globalThis);
