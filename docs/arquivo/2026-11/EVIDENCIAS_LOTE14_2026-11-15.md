# LOTE 14 PÓS-v23 — cauda residual abrangente (2026-11-15)

Coordenador sequencial, sem agentes; dados sintéticos; **nenhuma regra de
negócio alterada e nenhum arquivo de aplicação editado**. Novo arquivo
`tests/test_lote14_residuais.py` (117 testes, ~8.6s em recorte; combinado com
lote 13: **156/156 passed/0 failed/errors/skipped**). Registros puros de teste;
importações e fixtures seguiram padrão existente.

## Implementado (cenários)

Módulos atacados do v23: ciencia_stats_service (→ 0), jornada_service (→0),
nucleo/utils (→0), analytics_profitability (→0 exceto 289/inatingível), pacote_rh
(→0), job_queue/backoff+lease (→0), signature_photo_crypto (→0 fora
515/inatingível), alerts_service (→0 fora 373/inatingível), monitoring_service
(→0), fechamento_pacote_service (→0), dashboard_service (→0),
tablet_piloto_db (→0 exceto int no caminho 69-73), jobs_service (→0),
núcleo/database (→0 fora inatingíveis), analytics_service (gain parcial; restam
inatingíveis), analytics_rotas (grande parcial; restam documentados inatingíveis),
funcionarios_rotas (portals/APIs), dashboard_rotas (parcial),
config_rotas/validation, caminhos/cobertura pacote-export.

Recorte combinado lote13+lote14 (`--cov=app --cov=nucleo --cov=servicos
--cov=modelos --cov=rotas --cov-branch`, diretório exclusivo):
**162 passed / 0 failed/errors/skipped, ~181s.**

Vs v23, no recorte, o lote 14 cobriu integralmente dos seguintes (faltam zero
linhas ou comprovadamente inatingíveis): `servicos/ciencia_stats_service.py`,
`servicos/jornada_service.py`, `nucleo/utils.py`, `servicos/pacote_rh_service.py`,
`nucleo/signature_photo_crypto.py` (exceto 515), `servicos/alerts_service.py`
(exceto 373: `continue` sobre KPI departamento quando `not kpi`, inatingível),
`servicos/jobs_service.py`, `nucleo/signature_photo_crypto.py` (inatingível
estrutural 515), `servicos/fechamento_pacote_service.py`,
`servicos/dashboard_service.py`, `servicos/monitoring_service.py`,
`servicos/ciencia_stats_service.py`, `nucleo/database.py` (fora inatingíveis
estruturais).

## Inatingíveis ou parcialmente inatingíveis documentados (sem pragma/exclusão nova)

- `app.py` 1083–1123 (`__main__` entrypoint) e bloco waitress (incompatível com
  ambiente; dependência fora do venv de testes).
- Vários `lastrowid is None` em AUTOINCREMENT (contestacao_model, avisos_rh_model,
  financeiro_model, funcionarios_model, security_monitor, tablet_piloto_db).
- `ponto_integrity.py`, `ponto_rotas.py` (120/509/516/593), `vales_rotas.py`,
  `auth_rotas.py` (736), `ponto_import_service.py`, `push_notification_service.py`,
  `tablet_piloto_db.py` (caminho duplo-checked lock, linhas com guarda
  estruturalmente inatingível).
- `servicos/tablet_piloto_service.py` — caminhos profundos de recuperação e de
  sincronização FA (essencialmente excepcionais em ambiente sintético; ~37 L
  restantes documentados no recorte).
- `dashboard_rotas.py` — caminhos de alerta tablet q requer tablet integrado ao
  boot; restantes documentados no recorte: 45 L.
- `analytics_rotas.py` — caminhos V-1 legados recarregados (resolvem com
  `ENABLE_RETIRED_API_INTERNAL_ROUTES=True`) dedicados somente a alguns casos; o
  resto é estruturalmente inatingível nas atualizações.

## Não implementado / risco

- O lote 14 **não fecha 100%**; restam ~178 L / ~195 B no recorte combinado, e a
  canônica dos dados da global v23 não reivindica mais cobertura. Nenhuma
  métrica 100% é alegada.
- Vários residuais são guards estruturais (`lastrowid is None`, doubly-checked
  lock, imports via ENV não voltados a produção no venv de testes).
- `tablet_piloto_service.py` ainda é o maior residual no recorte (37/38).

Comandos de validação executados (todos com prefixo PYTEST do recorte, únicos,
diretórios exclusivos e `COVERAGE_FILE` próprio):

```bash
cd /home/<usuário>/Projetos/DG_Folha_Ponto
/usr/bin/python3 /tmp/opencode/run_audit_targeted_20261112.py \
  --basetemp /tmp/opencode/audit-lote14-combined-20261115-001 \
  -- tests/test_lote13_varie.py tests/test_lote14_residuais.py
```

(ou equivalente: `python -m pytest` com SYNTHETIC env do `.venv`, conforme
`AGENTS.md` §Comandos de validação.)
