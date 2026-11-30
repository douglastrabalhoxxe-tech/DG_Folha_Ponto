---
name: audit-ux-ui
description: Avalia navegação, hierarquia visual, legibilidade, contraste, responsividade e estados de UI do DG Folha Ponto com evidências visuais; use na fase HTML/CSS/UX.
---

# Auditoria UX/UI — DG Folha Ponto

## Objetivo
Avaliar a experiência real do usuário com telas sintéticas, identificando
barreiras de navegação, acessibilidade e feedback, sem usar dados pessoais.

## Escopo
- Dashboard admin, ponto, pendências, funcionários, vales, relatórios,
  analytics, tablet/piloto, batidas, configurações, auditoria, logs, saúde,
  suporte, trabalho, contingência, aceites, conta/segurança e sessões.
- Formulários, tabelas, modais, menus, submenus, estados vazio/erro/carregando.
- Desktop e viewport móvel; teclado e leitor de tela (inspeção de marcação).

## Procedimento
1. Liste páginas e fluxos principais; defina roteiro de navegação por perfil
   (admin, gestor, funcionário/portal, tablet) com dados sintéticos.
2. Abra cada página com Playwright e sessão real sintética; registre título,
   HTTP, console, pageerror e requisições 4xx/5xx.
3. Avalie hierarquia: propósito da página, ação primária, agrupamento, densidade,
   consistência de rótulos e posição de navegação.
4. Avalie legibilidade/contraste, tamanho de alvo, foco visível, tabulação,
   `label`, `aria`, mensagens de erro e confirmação de ações.
5. Avalie estados: carregando, vazio, erro, sucesso, desabilitado, permissão
   negada e timeout; verifique se o usuário recebe feedback.
6. Avalie responsividade: tabelas, menus, modais e formulários em 360–430 px.
7. Capture screenshots antes/depois quando houver correção; nunca de dados reais.

## Entregáveis
`AUDITORIA/05_AUDITORIA_HTML_CSS_UX.md` com inconsistências, problemas de
acessibilidade, responsividade e recomendações. Imagens em
`AUDITORIA/evidencias/imagens/`.

## Restrições
- Não usar fotos, nomes, documentos ou credenciais reais.
- Não executar ações irreversíveis (excluir, fechar, enviar) em base real.
- Não considerar aprovado apenas por a página abrir.
