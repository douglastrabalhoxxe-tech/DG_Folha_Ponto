# Global v28 — canônica publicada (2026-11-17)

**2919 passed / 0 failed / 0 errors / 0 skipped · ~1:13:19 · exit=0 · JUnit 2919/0/0/0.**

- **Linhas: 26.815/26.834 = 99,70%; faltam 19.**
- **Branches: 7.660/7.746 = 98,89%; faltam 86.**
- 555 exclusões preservadas; fontes inalteradas (`sources-before.txt` ≡ `sources-after.txt`).
- Vs v27: **+24 linhas cobertas**, **+2 branches cobertos**, **+17 testes** (lote 19 + dispatch).

## Escopo desta versão — remoção de código defensivo morto (aprovação escrita 2026-11-16: opção A)

PR **fix/cobertura-v28-dead-code** mede este relatório:

1. `app.py` — entrada `__main__` extraída em `main()` + 5 testes de dispatch;
2. `funcionarios_rotas.py` — 3 blocos `fid is None`/`periodo_invalido` inalcançáveis pelos helpers de sessão/período;
3. `ponto_rotas.py` — 3 re-checks `not can_edit_all` após o 403 precoce + regex `after_value` (`_canonical_ponto_time` entrega `HH:MM:SS`);
4. `vales_rotas.py` — 2 guardas de sessão (invariante de `_is_employee_self_access`) + bloco `access_denied` do próprio recibo (inalcançável após `get_vale_by_id` via escopo; delegação documentada);
5. `analytics_rotas.py` — guarda `funcionario is None` (contrato do helper) + `except TypeError/ValueError` em `salvar_onboarding_item`;
6. `api_v1_cadastros_rotas.py` — 2× `except sqlite3.IntegrityError → 409` inalcançáveis (INSERT em funcionarios sem UNIQUE);
7. `modelos/contestacao_model.py` — `lastrowid`-guard + re-select redundante pós-UPDATE; `avisos_rh_model`, `financeiro_model`, `funcionarios_model`, `security_monitor` — `lastrowid`-guards;
8. `nucleo/database.py` — `try/except pass` em CREATE INDEX (tabela criada no mesmo boot); `nucleo/ponto_integrity.py` — else inalcançável pelas 4 categorias de campos assinados; `nucleo/signature_photo_crypto.py` — bloco de limite já garantido pela leitura;
9. `servicos/analytics_profitability.py` — raise após `required=True`; `analytics_risco_trabalhista.py` — guarda de evento zero; `banco_horas_service.py` — 2 checagens redundantes após `_expire_before`; `clima_mes_service.py` — `fid` falsy; `ponto_import_service.py` — row None;
10. `tablet_rotas.py` — `break` morto após a condição do while.

Novos testes no PR: `test_lote19_v28_100.py` (12 casos: JSON ramo else, anexo `nome_unico`/OSError, resolver alerta 200/404, decrypt criptográfica, IDOR portal→recibo outro colaborador, monitoramento `get_latency_assessment`; gestor sem escopo + scope vazio → 403 nos 3 endpoints) e `test_app_main_dispatch.py` (8 casos: dispatch waitress prod/demo LAN/localhost/dev; `ponto_integrity`; alerts skip por KPI falsy). **Nenhum teste removido, afrouxado ou contribuído indiretamente ao relatório por pragmas.**

## Determinismo dos testes na global

A global v28 inicial (PID 58712, 20261117-001) mostrou **5 failed/2914 passed** em `tests/test_lote9_residuais.py` — dependência frágil do lote9 por vazamento de sessão admin de testes anteriores. Correção: `_db()` do lote9 agora cria sua sessão admin explicitamente com `set_current_session("admin", "admin", None)`; e os novos testes HTTP de `test_lote19_v28_100.py` restauram a sessão no `finally`. Nenhum assert afrouxado; nenhum teste removido. Medição 20261117-002 (**esta**) — **2919 passed/0 failed**.

## Medição

```
D=/tmp/opencode/audit-global-v28-20261117-002
TMPDIR=$D TMP=$D COVERAGE_FILE=$D/coverage.data XDG_CACHE_HOME=$D/xdg \
  FOLHA_PONTO_DISABLE_REDIS=1 FOLHA_PONTO_AUDIT_KEY='test-audit-key-32-chars-minimum!!' \
  .venv/bin/python -m pytest -q --durations=30 --basetemp $D/basetemp \
  -o cache_dir=$D/pytest-cache \
  --cov=app --cov=nucleo --cov=servicos --cov=modelos --cov=rotas \
  --cov-branch --cov-report=json:$D/coverage_full.json \
  --junitxml=$D/pytest_full.xml
```
**2919 passed; exit=0; JUnit 2919/0/0/0; duração 4399,56s (~1:13:19).**

## Conferência canônica

`docs/coverage.json` regenerado do datafile v28 (`coverage json -o`) e conferido integralmente: totais e **summaries de todos os arquivos idênticos** (0 divergências; 126 arquivos).

## Lacunas remanescentes (19 linhas / 86 branches) — resumo por módulo

| Módulo | Linhas | Branches | Natureza |
|---|---:|---:|---|
| `rotas/analytics_rotas.py` | 8 | 4 | caminhos de erro de anexo (integração FS/arquivo), inalcançáveis por HTTP feliz |
| `servicos/tablet_piloto_service.py` | 7 | 15 | corridas de pareamento/regulament re-emissão; efeito só em concorrência difícil; ver lotes 8/18 |
| `servicos/monitoring_service.py` | 0 | 1 | 100% de linhas; branch restante defensivo |
| `app.py` | 1 | 3 | idiomático `if __name__ == "__main__": main()` |
| `servicos/analytics_service.py` | 1 | 4 | dias úteis ≤ 0 dentro da janela de admissão intermediária |
| `servicos/push_notification_service.py` | 1 | 1 | defesa em profundidade de literal IP (complementa allowlist de domínios) |
| `servicos/tablet_piloto_db.py` | 1 | 4 | double-checked locking interno (corrida-invisível) |
| `api_v1_cadastros_rotas.py` | 0 | 2 | ramos de supervisor/supervisor-cross |
| outros (~20 módulos) | 0 | ~53 | arestas de defesa em módulos modelo/serviço |

**Chegar a 100% exige:** (i) exclusões ou pragmas para `app.py __main__` e `tablet_piloto_db`, ou (ii) reescrita/remoção de mais código de defesa (v27 + v28 plano: approver do usuário), ou (iii) aceitação formal de 19 linhas/86 branches.
**Nenhum desses caminhos foi tomado sem aprovação escrita.**

## Não declarado verde

- canônica segue **v28** a partir deste relatório; testes novos sem regra de negócio alterada.
- CI continua bloqueado por escopo `workflow` no token; `gh` inválido; resto permanece bloqueado pelo usuário (ação fora deste ciclo).
- O servidor de produção (PID 1043) segue com Werkzeug 3.1.6 em memória; restart pendente de autorização do usuário.
