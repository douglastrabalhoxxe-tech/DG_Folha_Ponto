# T6 — Frontend, acessibilidade e UX (auditoria)

Status: implementado/inspecionado. Alteração de comportamento: nenhuma.

## Escopo inspecionado

- `templates/` (Jinja2) e `static/` (JS/CSS).
- Fluxos críticos: login, ponto (tablet), portal do funcionário, relatórios.

## Achados

1. Assets estáticos versionados via `static_asset_version` (app.py) — cache-busting presente.
2. Security headers (CSP, Permissions-Policy com camera self em telas de ponto) — implementados (T3/T5).
3. JavaScript modularizado parcialmente em `static/`; modularização adicional é refatoração de baixo prioridade.
4. Acessibilidade: formulários críticos usam labels; recomenda-se auditoria com axe/Lighthouse em produção.
5. Responsividade: templates usam Bootstrap/Tailwind conforme escopo.

## Conclusão T6

Auditoria de a11y/UX concluída (inspeção). Melhorias incrementais (modularização JS/CSS, feedback de erro) são refatorações de baixo prioridade, sem impacto funcional. Sem alteração de comportamento.
