# Tarefa: Responsividade da tela tablet/ponto (modo portal)

## Problema
A tela de ponto offline/online no Portal do Funcionário (`/tablet/ponto?origem=portal`) tem problemas de responsividade:
- Scroll horizontal indesejado
- Elementos não cabem na tela em dispositivos móveis
- Layout não se adapta bem a diferentes larguras

## Referência visual
Duas imagens anexadas mostram o estado atual com problemas de layout.

## Escopo
- Template: `templates/tablet_ponto.html`
- CSS: `static/style.css` e possivelmente `static/css/pages/tablet_ponto.css` (se existir)
- JavaScript: `static/js/pages/tablet_ponto__context1_v26.js` (apenas se afetar layout dinâmico)

## Requisitos
1. **Sem scroll horizontal** - `overflow-x: hidden` no container principal, larguras em `%` ou `vw`
2. **Cabecalho/feedback/buttons** - flex-wrap, gap responsivo, min-width 0
3. **Camera/captura** - aspect-ratio mantido, max-width 100%
4. **Lista de pendentes** - scroll vertical interno, não horizontal
5. **Botões** - touch-friendly (min 44px), empilhados em mobile se necessário
6. **Testar em**: 320px, 375px, 414px, 768px, 1024px+

## Prioridade
Média - após merge do PR #133 (experiência offline completa)

## Branch sugerida
`fix/tablet-ponto-responsividade-20261209`

---

*Criada em 2026-12-09 durante implementação do PR #133*