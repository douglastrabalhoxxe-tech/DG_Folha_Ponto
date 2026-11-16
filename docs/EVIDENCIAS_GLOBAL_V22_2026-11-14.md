# Global v22 pós-lotes 6–13 — 2026-11-14

Coordenador sequencial, sem agentes; dados sintéticos; **nenhuma regra de
negócio alterada e nenhum arquivo de aplicação editado**. Fontes congeladas
antes/depois da medição (`sources_before.json` == `sources_after.json`,
`changed_sources=[]`). Working tree local; sem commit/push.

## Resultado — única suíte global

```text
setsid nohup env TMPDIR=$AUD/tmp COVERAGE_FILE=$AUD/tmp/coverage.data \
  .venv/bin/python -m pytest -q --basetemp=$AUD/pytest-basetemp \
  -o cache_dir=$AUD/pytest-cache -p no:cacheprovider \
  --cov=app --cov=nucleo --cov=servicos --cov=modelos --cov=rotas \
  --cov-branch --cov-report=json:$AUD/coverage.json \
  --junitxml=$AUD/junit.xml

AUD=/tmp/opencode/audit-global-v22-20261114-001/
```

| Item | Valor |
|---|---|
| Testes | **2693 passed** (+437 sobre v21 = 2256) |
| Falhas / erros / skipped | **0 / 0 / 0** |
| Duração | ~1:10:31 |
| Linhas | **26.572 / 26.906 = 98,1%** |
| Branches | **~324 parciais** (veja JSON) |
| Excluídas | 555 (mantidas de v11–v21) |
| JUnit | 2693 / 0 / 0 / 0 |

**98,1% — não é 100%.** Restam 334 linhas alcançáveis em aberto (maiores
recorrentes: `rotas/dashboard_rotas.py` 57/40, `rotas/analytics_rotas.py` 48/29,
`servicos/tablet_piloto_service.py` 41/40, `app.py` 24/17,
`servicos/alerts_service.py` 19/15, `servicos/monitoring_service.py` 16/13,
`rotas/funcionarios_rotas.py` 15/21, `servicos/fechamento_pacote_service.py`
13/8, `servicos/jobs_service.py` 11/5, `nucleo/signature_photo_crypto.py`
8/8, `servicos/ciencia_stats_service.py` 8/8, `servicos/dashboard_service.py`
8/5, `servicos/jornada_service.py` 8/5). Mapeamento completo dos 334 no
JSON. Mesmo com a global verde, a meta 100% permanece aberta.

## Separação implementado ≠ inspecionado ≠ testado

- **Implementado:** 659 testes novos desta sessão (lotes 9–13 + contabilidade
  da global), todos em arquivos de teste; `test_lote9_residuais.py`,
  `test_lote10_admin_portal.py`, `test_lote11_modelos.py`,
  `test_lote12_infra.py`, `test_lote13_varie.py`.
- **Inspecionado:** fontes de aplicação nunca editadas; guard SQLite e
  pinagens VAPID/legado **mantidos** em `conftest.py`.
- **Testado:** global v22 completa com fontes congeladas; JUnit e JSON
  conferidos (leaks=0). `docs/coverage.json` regenerado do datafile v22 e
  confere integralmente (totais e summarizes por arquivo idênticos).

## Riscos / ressalvas

- Global não certifica todos os caminhos HTTP sob autenticação forte (processo
  web real não utilizado); testes usam test client e sessões sintéticas.
- 555 exclusões preservadas; nenhum pragma/exclusão nova.
- Canônica = **v22** (`docs/coverage.json`). Nenhuma rodada posterior
  iniciada. Ruff global não refeito (dívida herdada 770).

## Processo

Spawn reativado contra processos `python` reais na UID (waydroid) — **nenhum
processo da auditoria tocou** `/run/lock/folha-ponto-provisioner.lock`,
`/var/lib/folha-ponto/tenants`, `dados/`, `deploy/oracle/*.service` nem o
agente `provision-agent.py` (PID 914 root). Banco `folha_ponto.db` não foi
aberto nem modificado pela auditoria.

## Pendente

Global 100%. Lotes 9–13 verdes, v22 publicada, canônica v22; restam 334
linhas aberta para os próximos ciclos (ordem por §PLANO_COBERTURA_100.md).
