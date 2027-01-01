# Evidências — lote dashboard_rotas (2026-11-12)

Módulo do pedido: `rotas/dashboard_rotas.py`. Trabalho coordenado, sequencial,
sem agentes. Dados, sessões e usuários sintéticos.

## Implementado

- `tests/test_dashboard_rotas_cobertura.py` (**42 casos**) cobrindo:
  `/` e redirects (mobile/tablet sem login), `/dashboard`, `/api/dashboard`
  (admin, portal restrito, não-admin, parâmetros inválidos, erro interno),
  `/dashboard/clima-mes` e `/api/dashboard/clima-mes` (admin, portal employee,
  permissão `relatorios.view`, restrição portal), `/api/notificacoes` (admin
  completo com APK/backup/job/assinatura/alerta de integridade, faltas,
  turnos incompletos, vales do mês atual, isolamento portal), dispensar
  notificações (computed/alert, id inválido, não-admin 403, CSRF),
  helpers de turno/alerta verificados via HTTP, e `_start_response_timings`
  no nível de módulo.
- Descobertas durante o lote (corrigidas no teste, não na aplicação):
  1. `create_app` já registra as rotas do dashboard (`rotas/__init__.py`) —
     chamar `init_dashboard_routes` de novo duplica endpoints.
  2. `usuario_permissoes` exige assinatura de integridade; `grant_permission`
     é o caminho oficial (INSERT cru é rejeitado).
  3. Vale resolve mês de desconto para o primeiro mês em aberto
     (`primeiro_mes_aberto`); com o mês corrente 'pago' o vale vai para o
     mês seguinte — o fechamento do fixture foi movido para mês passado.
  4. CSRF de login é recriado na sessão; rotas de cookie exigem token novo
     (`/dashboard` após login).
  5. Usuário padrao sem permissões tem a sessão limpa por
     `redirect_after_login` — `relatorios.view` via `grant_permission`
     dá destino válido.
  6. A rota `/api/notificacoes` limita a 10 notificações; o seed de faltas
     foi reduzido para não empurrar a notificação de assinatura para fora.
  7. `/api/dashboard` exige `is_admin()`; `analytics.view` não abre acesso
     (contrato documentado no teste).

## Testado (coordenador, sequencial)

- Standalone final (`audit-dashboard-final-20261112`): **42/42 passed**,
  189,15s. `rotas/dashboard_rotas.py` mediu **302/372 linhas (77,04%)**,
  **94/142 branches (66,20%)** no recorte.
- Combinado com `test_cov_a_dashboard_rotas.py`, `test_cob_dashboard.py` e
  `test_cob_banco_horas_dashboard.py` (`audit-dashboard-combined-20261112`):
  **54 passed, 248,71s**; `rotas/dashboard_rotas.py` mediu **305/372 linhas (78,21%)**,
  **97/142 branches (68,31%)**.
- Ruff (após correções) e compileall do arquivo de teste: **aprovados**.
- JUnit/JSON copiados para esta pasta com `SHA256SUMS.txt`.

## Não iniciado (dos sete módulos do pedido)

`tablet_rotas.py`, `relatorios_rotas.py`, `config_rotas.py`,
`monitoring_service.py`, `funcionarios_rotas.py`, `app.py`.

## Limites e ressalvas

- Recorte ≠ global. Canônica segue **v17** (89,1028% linhas/78,7910% branches).
- Sem agentes, Git, produção; dados sintéticos.