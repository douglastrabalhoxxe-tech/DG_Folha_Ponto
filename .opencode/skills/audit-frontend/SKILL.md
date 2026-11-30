---
name: audit-frontend
description: Audita HTML, CSS, templates Jinja, acessibilidade, responsividade, CSP e estados de UI do DG Folha Ponto; use na fase HTML/CSS/UX.
---

# Auditoria Frontend — DG Folha Ponto

## Objetivo
Avaliar semântica, acessibilidade, responsividade e consistência visual dos
templates e estilos, com evidências visuais de estados sintéticos.

## Escopo
- `templates/**` (~61 HTML), `static/css/**` (~30 CSS), `static/js/**` quando
  afetar layout, `static/*.webmanifest`, `static/sw.js`.
- Layout base, menus, formulários, tabelas, modais, painéis, páginas de erro.

## Procedimento
1. Inventarie templates por área (admin, portal, tablet, auth, erros) e o layout
   base; identifique blocos Jinja, macros e inclusões.
2. Verifique HTML semântico: `main`, `nav`, `header`, `section`, headings
   hierárquicos, `label` associado a `input`, `fieldset/legend`, `table` com
   `th`/`scope`, botões vs links.
3. Verifique acessibilidade: foco visível, ordem de tabulação, `aria-*` correto,
   contraste, texto alternativo, mensagens de erro anunciáveis, teclado.
4. Verifique CSS: duplicação, regras conflitantes, `!important`, especificidade,
   unidades, breakpoints, overflow, tabelas em telas pequenas, dark mode (se houver).
5. Verifique estados: carregando, vazio, erro, sucesso, desabilitado e permissão
   negada; não basta o caminho feliz.
6. Verifique CSP/nonce, `Cache-Control: no-store` em HTML/JS, cache de estáticos,
   integridade de assets e PWA.
7. Capture screenshots com Playwright usando sessão admin sintética e dados
   sintéticos; registre viewport desktop e mobile.

## Ferramentas
Playwright Python instalado no `.venv` (confirmar navegador). Sem Node/npm.
Registrar qualquer limitação.

## Entregáveis
`AUDITORIA/05_AUDITORIA_HTML_CSS_UX.md` com inconsistências, problemas de
acessibilidade, responsividade e recomendações. Imagens em
`AUDITORIA/evidencias/imagens/`.

## Restrições
- Não capturar dados reais, fotos pessoais ou credenciais.
- Não alterar templates/CSS nesta fase.
- Não considerar uma tela aprovada apenas por não gerar erro HTTP.
