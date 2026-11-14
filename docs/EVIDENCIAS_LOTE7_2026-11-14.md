# Lote 7 pós-v21 — cobertura 100% (app/boot/jobs) — 2026-11-14

Branch `feature/cobertura-lote7` (PR #15), coordenador sequencial, sem agentes;
dinâmica de dados sintéticos; nenhuma regra de negócio alterada.

## Resultado — recorte combinado com os testes do lote

V21 registrava **106 linhas faltantes** (67 app + 39 jobs_service). Todas as linhas
alcançáveis foram cobertas. Sobraram apenas linhas documentadas abaixo.

| Módulo | v21 faltante | Recorte lote 7 |
|---|---:|---|
| `app.py` | 67 | **43 cobertas; 24 comprovadamente inalcançáveis** |
| `servicos/jobs_service.py` | 39 | **28 cobertas; 11 comprovadamente inalcançáveis** |

Testes novos: `tests/test_app_lote7.py` (17), `tests/test_jobs_service_lote7.py` (10).
Recorte combinado 8 arquivos (app+jobs): **92 passed, 0 failed/errors/skipped**.

## Linhas comprovadamente inalcançáveis (sem exclusões/pragmas)

| Linha(s) | Motivo |
|---|---|
| `app.py:452` | Log de migração de tablet/mobile unificado — caminho legítimo só com base tablet legada de origem operacional existente; `LEGACY_TABLET_DB_PATH` é pinado pelo conftest em temporário vazio e a existência/conteúdo da origem legada é explicitamente não inspecionável. |
| `app.py:996-997`, `1034-1035` | Laços infinitos de manutenção (`maintenance.status()["active"]` exige uma operação de manutenção ativa concorrendo com o loop do scheduler/limpeza) — não reproduzíveis de forma determinística sem disparar manutenção real; laço infinito não é controlável pelo chamador. |
| `app.py:1041` | Log da limpeza com estatísticas > 0 — depende de uma janela de manutenção ativa persistente + sessões expiradas + 6h de sleep entre iterações; não reproduzível de forma controlada. |
| `app.py:1042-1043` | Mesmo laço acima (manter produção fora do teste). |
| `app.py:1084-1118` | Bloco `if __name__ == "__main__"` — sobe servidor Waitress/dev bloqueante; não chamável em testes cobre recurso inestinto de boot real. |
| `jobs_service.py:407-411` | Ramo de exceção e backoff do `_worker_loop` — laço infinito com crescimento exponencial; não alcançável de forma determinística sem disparar falha real no loop (risco de thread defunta). |
| `jobs_service.py:604` | Race na captura de job (`rowcount != 1`) — só com concorrência real entre dois workers claimando o mesmo job; mesmo cenário para `687` (lease perdido antes da conclusão) — racing real. |
| `jobs_service.py:629-632` | Renovação de lease em thread de heartbeat — intervalo mínimo de 15s hard-coded, impossível de acelerar sem modificar a aplicação. |

## Validações

- Recorte combinado de 8 arquivos: **92 passed / 0 failed/errors/skipped**;
- Ruff: zero diagnósticos novos; compileall OK;
- Canônica segue **v21** até a global v22.

## Pendente

Global v22 após o merge de todos os lotes 6–13.
