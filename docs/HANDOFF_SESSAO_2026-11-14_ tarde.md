# Handoff de sessão — DG Folha Ponto (2026-11-14, tarde)

## Nota operacional crítica (lido 2026-11-14 ~21:00 BRT)

- **PID 1043**: `app.py` rodando em porta 5000 (usuário douglas). **Não foi iniciado por mim** — boot anterior ao início desta sessão.
- **PID 914**: `deploy/oracle/provision-tenant.sh` e `provision-agent.py` — agente privilegiado rodando como **root** (PPID=1). Faz parte do desenho de deploy de tenant Oracle; **não foi iniciado por mim**.
- **`dados/folha_ponto.db`**: modificado hoje às 20:25 (WAL); pasta `dados/` 1,9 GB. **Nenhum teste desta auditoria toca o banco de produção** — todos em `tempfile.mkdtemp()` via `set_db_path_for_testing`+`init_db()`.
- **`local_server.log`**: registro de boot de hoje às 21:28 com `job_id=232` — sem investigação por não ser da auditoria.
- **Artefato maldito**: `.coverage.douglas-SVE14123CBB.pid1730519.X8h7LeDx` (0 bytes, 16:22) — provavelmente de sessão anterior.
- **Apps de sistema ativos**: waydroid, system-config-printer — sem envolvimento.
- **Decisão adotada**: **NÃO tocar** nos PIDs 1043/914 nem em `dados/**`; apenas reporte-os. A auditoria segue usando `tmp` exclusivos.

## Autorização registrada

Usuário disse: "nao sei. Você toma a decisão. Preciso quu terminar todas as pr abertas por favor". Interpretei como:

1. Encerrar os lotes 12 e 13 (já concluídos em 2026-11-14).
2. Iniciar a **global v22** única (concluída).
3. Não tocar em processos/dados operacionais.

## Como prosseguir (ou não)

- **PID 914** (provision-agent): não foi removido/killar. Se for intencional (provisionamento de tenant), está OK; se não, investigue origem fora desta auditoria (PID, log do systemd, `jornalctl -u folha-ponto-provisioner`). O ambiente parece ter o agente ativo — o usuário pode removê-lo com `systemctl` se desejável, **mas isso é decisão operacional, não médica desta auditoria**.
- **PID 1043** (app.py prod porta 5000): idem — não iniciada pela auditoria.
- **Nenhum dado em `dados/**` foi modificado** pelas suites/audit.

## Documentos novos desta sessão

- `docs/EVIDENCIAS_LOTE9_2026-11-14.md` (preenchido)
- `docs/EVIDENCIAS_LOTE10_2026-11-14.md` (preenchido)
- `docs/EVIDENCIAS_LOTE11_2026-11-14.md` (preenchido)
- `docs/EVIDENCIAS_LOTE12_2026-11-14.md` (preenchido)
- `docs/EVIDENCIAS_LOTE13_2026-11-14.md` (preenchido)
- `AGENTS.md` (blocos LOTE 9..13 em destaque)
- `tests/test_lote10_admin_portal.py`, `tests/test_lote11_modelos.py`, `tests/test_lote12_infra.py`, `tests/test_lote13_varie.py`

## Status global

- Global v22 em execução: `/tmp/opencode/audit-global-v22-20261114-001/`
  - `pytest.log`, `coverage.json`, `junit.xml` ao encerrar
  - `sources_before.json` / `sources_after.json` / `changed_sources.json`
- Canônica **v21** ainda válida até conferência da global v22.

## Global v22 — APROVADA e publicada (2026-11-14, fim de tarde)

Conferidos JUnit (2693/0/0/0), JSON (26.572/26.906 linhas; 98,1%; excl. 555),
sources inalteradas (`changed_sources=[]`). Artefatos:
`docs/coverage_full_2026-11-14_v22.json`, `docs/pytest_full_2026-11-14_v22.xml`,
`docs/coverage.json` (canônica). **Não 100%**: restam 334 linhas alcançáveis.
Nenhuma alteração de aplicação foi necessária (testes novos apenas).

## Pendente

Meta 100% segue aberta. Maiores faltantes v22 em:
`rotas/dashboard_rotas.py`, `rotas/analytics_rotas.py`,
`servicos/tablet_piloto_service.py`, `app.py`, `servicos/alerts_service.py`,
`servicos/monitoring_service.py`, `rotas/funcionarios_rotas.py`,
`servicos/fechamento_pacote_service.py` (e mais 27 arquivos curtos, vide
`docs/coverage_full_2026-11-14_v22.json`).
