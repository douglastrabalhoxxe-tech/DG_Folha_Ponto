# Lote 10 pós-v21 — rotas admin/portal — 2026-11-14

Coordenador sequencial, sem agentes; dados sintéticos; **nenhuma regra de
negócio alterada e nenhum arquivo de aplicação editado**. Working tree local;
sem commit/push (Git/GitHub fora do escopo desta auditoria).

## Escopo

`rotas/portal_ponto_rotas.py`, `rotas/trabalho_rotas.py`,
`rotas/api_v1_relatorios_rotas.py`, `rotas/ponto_rotas.py`,
`rotas/auth_rotas.py`, `rotas/auditoria_rotas.py`, `rotas/logs_rotas.py`.

V21 registrava **118 linhas + 70 branches** faltantes nestes 7 arquivos.

## Resultado — recorte combinado do lote

(`--cov=rotas --cov-branch`; diretório exclusivo
`/tmp/opencode/audit-lote10-20261114-010/`.)

| Resultado | Valor |
|---|---|
| Passed | **45 / 0 failed/errors/skipped** |
| Duração | ~145s (informa, não certifica global) |

| Módulo | Restante v21 no recorte |
|---|---|
| `portal_ponto_rotas.py` | **0 linhas; 0 branches** |
| `trabalho_rotas.py` | **0 linhas; 0 branches** |
| `api_v1_relatorios_rotas.py` | **0 linhas; 0 branches** |
| `auditoria_rotas.py` | **0 linhas; 0 branches** |
| `logs_rotas.py` | **0 linhas; 0 branches** |
| `ponto_rotas.py` | 120, 509, 516, 593; arcos (119,120),(508,509),(515,516),(592,593) — **inalcançáveis** |
| `auth_rotas.py` | 736; arco (735,736) — **inalcançável** |

**Todos os residuais do lote 10 foram fechados no recorte, exceto os 5+1
inalcançáveis comprovados abaixo.** Métricas de recorte **não** são globais; a
canônica segue **v21** (93,23% linhas; 25.470/26.906; 88,29% branches; 6.894/7.808).

## Testes (`tests/test_lote10_admin_portal.py`, 45)

- **ponto_rotas:** exclusão de registro Falta via ajuste manual com só status
  (arco 691→689 do laço de horários) — registros de horário inalterados e
  `removido=True`; registro apagado (COUNT=0).
- **auth_rotas:** POST `/logout` sem sessão (302); portal employee em
  `/usuarios` e `/conta/sessoes` (302 → portal, via chamada direta `__wrapped__`
  porque o guard before_request preempta o caminho HTTP); `/api/v1/auth/logout`
  com refresh inexistente (200) e com refresh apontando para sessão inexistente
  (200 via orphan row semeada com PRAGMA FK OFF); PUT
  `/api/usuarios/<id>/permission-profile` para outro usuário e para si mesmo
  (200, sequência `can_delegate_permissions` validada com perfil `gestor_setor`
  e gestor delegado `ponto.view/import/contingencia.manage`).
- **trabalho_rotas:** home HTTP do gestor (render_template com perfil); filtro
  `status=aberta` (itens não-abertos excluídos — importante: refresh
  auto-resolve itens não produzidos pelas origens; semear com
  `ativo_na_origem=0`); sem perfil → 403 (HTTP); PATCH 200 (em_andamento) e
  403 fora_do_escopo; PATCH portal employee → 403 portal_isolado; PATCH sem
  perfil → 403; solicitações cadastrais GET/PATCH GET 200, PATCH 200, PATCH
  fora de escopo 403; portal employee GET solicitação → 403; views dos 3
  endpoints com sessão portal ativa via chamada direta `__wrapped__`
  (`trabalho_home` 302, `api_v1_work_center` 403 portal_isolado,
  `api_v1_work_item` 403 portal_isolado, `api_v1_work_profile_request` 403).
- **api_v1_relatorios_rotas:** transform `versionar_urls_aceite` exercitado de
  verdade — `application_handler` monkeypatchado retorna handler fixo com
  envelope v1 (`publish_handler_result` permanece real); items com url_foto de
  prefixo antigo upgraded, outros intactos; item não-dict; payload `data`
  não-dict passthrough inalterado (linha 22).
- **auditoria_rotas:** seed de `auditoria_log` com `registros_ponto`
  (id `{fid}_2026-01-05`), detalhes dict aninhado com e sem funcionario_id,
  detalhes inválido, detalhes não-JSON scalar; rota HTTP 200 com pagina=1 para
  pagina=-5, limite=999999→100 e limite=abc→100; filtro sem fid → logs=[];
  enriquecimento com `funcionario_nome` presente; usuário sem `logs.view` →
  403 (HTTP).
- **logs_rotas:** `/api/logs/export` com tabela vazia → 200 CSV vazio e log
  EXPORT gravado (arco 217→228); CSV com logs (dict e string details — arco
  224→226); `/api/logs` com `get_logs_recent` levantando → 500 (v1 e legado);
  `/api/logs/export` com `get_logs_recent` levantando → 500 (v1 e legado);
  `/api/logs/stats` com `get_logs_count` levantando → 500 (v1 e legado).
- **portal_ponto_rotas:** wrappers `_portal_authorized` exercitados HTTP com
  sessão portal real (+grant `portal.ponto.register`) e boundary injection nos
  serviços (serviços testados em outros lotes): 401 sessão revogada, 403 sem
  permissão, 400 payload array(400), endpoints de contexto/reconhecimento/
  batida/lote/recibos/foto com `preparar_payload_portal`, `registrar_batida`,
  `registrar_lote_batidas`, `obter_recibo_batida`, `funcionario_autorizado_piloto`,
  `ler_foto_funcionario/biometria` injetados; retentativa em UNIQUE IntegrityError
  (2ª chamada bem-sucedida → 200); IntegrityError não-UNIQUE → 500 global →
  500 `erro_interno`; 503 com `AplicacaoPontoPrincipalError` (Retry-After 3) e
  `SincronizacaoTemporariamenteIndisponivelError`; OperationalError locked → 503;
  disk I/O → 500 global; lote 413; item 503 em `resultados` (Retry-After=3) e
  lote sem 503 (sem Retry-After); recibos 404/200; foto 200 com fallback de
  biometria e 404 quando ambas ausentes; fotos substituindo entregas
  (mimetype via duplos sintéticos).

## Linhas comprovadamente inalcançáveis (sem exclusões/pragmas)

| Linha(s) | Motivo |
|---|---|
| `ponto_rotas.py:120` e arco (119,120) | `_canonical_ponto_time` produz sempre `HH:MM:SS` (len≥8) ou FALTA; `after_value` de hora nunca fullmatch `\d{2}:\d{2}`. |
| `ponto_rotas.py:509` e arco (508,509) | `can_edit_all = _can_import_ponto()` é checado com 403 obrigatório (linhas 465–477) antes de alcançar 508. Sequência: `has_permission("ponto.import")` ou o 403 é retornado — nunca `not can_edit_all` neste ponto. |
| `ponto_rotas.py:516` e arco (515,516) | Mesma invariante (linha 515 com `can_edit_all` constante no request). |
| `ponto_rotas.py:593` e arco (592,593) | Mesma invariante (linha 592 dentro do mesmo request). |
| `auth_rotas.py:736` e arco (735,736) | `if not username:` após `change_own_password` bem-sucedido é inalcançável: com username falsy o `change_own_password` levanta ValueError antes de alcançar a verificação (a consulta `SELECT ... WHERE username=''` nunca encontra usuário). Arco (735,741) também inalcançável pelo mesmo motivo. |

Arcos inimigos verificados **fechados**: (691,689) coberto pelo teste de
exclusão com mudança só de status.

## Comandos

```text
AUD=/tmp/opencode/audit-lote10-20261114-010
TMPDIR="$AUD/tmp" COVERAGE_FILE="$AUD/tmp/coverage.data" \
  .venv/bin/python -m pytest -q \
  --basetemp="$AUD/pytest-basetemp" -o cache_dir="$AUD/pytest-cache" \
  --cov=rotas --cov-branch \
  --cov-report=json:"$AUD/coverage.json" \
  tests/test_lote10_admin_portal.py
# 45 passed / 0 failed/errors/skipped, ~145s

.venv/bin/ruff check tests/test_lote10_admin_portal.py   # OK
.venv/bin/python -m compileall -q tests/test_lote10_admin_portal.py  # OK
```

## Separação implementado ≠ inspecionado ≠ testado

- **Implementado:** 45 testes novos; nenhuma alteração de aplicação/configuração;
  banco/chaves só sintéticos; `set_db_path_for_testing` + `init_db()` por teste;
  assinaturas HMAC/sessões percorridas onde aplicável.
- **Inspecionado:** código lido integralmente nos trechos relevantes
  (portal_ponto_rotas 1–174; trabalho_rotas 1–122;
  api_v1_relatorios_rotas 1–40; ponto_rotas 42–131, 430–700; auth_rotas
  111–231, 440–500, 690–760, 990–1019; auditoria_rotas 1–132;
  logs_rotas 1–316).
- **Testado:** recorte acima (45/45 verde); residuais v21 intersectados por
  script — só inalcançáveis documentados acima permanecem.

## Riscos / ressalvas

- Métricas de recorte **não** somam à global; canônica segue **v21**.
- As views portal-employee nas 3 rotas destinadas a portal são, por desenho,
  preempted pelo `before_request` global (`enforce_portal_employee_isolation`);
  os ramos correspondentes só são exercitáveis chamando as views diretamente
  (`__wrapped__`) com sessão portal ativa — o código da app não foi alterado
  para viabilizar os testes.
- CSRF verificado em POST/PATCH/PUT (double-submit com cookies do test client);
  botas de teste usam `ENABLE_RETIRED_API_INTERNAL_ROUTES=True` para alcançar
  rotas legadas (`/api/ponto`, `/api/logs/...` etc).
- Rate limit de login elevado por env var no arquivo de testes
  (`FOLHA_PONTO_LOGIN_RATE`/`FOLHA_PONTO_PORTAL_LOGIN_RATE`), sem mudar produção;
  limites default continuam não testados.
- Login_required valida sessão real (`sessoes_ativas`); teste de sessão revogada
  passa por `DELETE FROM sessoes_ativas` e espera 401.

## Pendente

Global v22 — **não iniciar sem autorização**. Lote 11 (modelos) ainda não
iniciado.
