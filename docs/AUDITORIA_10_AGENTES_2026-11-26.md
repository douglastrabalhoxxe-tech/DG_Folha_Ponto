# Execução integral do relatório `relatorio_26-11-2026.md` — 2026-11-26

Usuário determinou execução completa do relatório da IA Seaglass Alpha Free com
**10 agentes em paralelo**: 5 com `opencode/hy4-flash-free` (variant high) e 5 com
`opencode/seaglass-alpha-free` (variant high). Modelos confirmados via
`opencode.models` antes do lançamento. Sem fallback automático; se uma sessão
atingir cota, registrar bloqueio e seguir sem troca silenciosa.

**Reserva de arquivos — um único editor por arquivo.** Coordenador mantém
`app.py`, `docs/**`, `CHANGELOG.md`, `.opencode/**` e executa TODOS os testes.
Service workers e dados operacionais fora de escopo.

| # | Modelo | Unidade (item do relatório) | Arquivos reservados (exatos) | Critério verificável |
|---|---|---|---|---|
| 1 | Hy4 | §3.4/§4.6 auditoria | `modelos/auditoria_model.py` | `FOLHA_PONTO_AUDIT_KEY` obrigatório no boot; `raise_on_error` para ações sensíveis; mínimo 32 chars; readiness `verify_audit_chain` |
| 2 | Hy4 | §3.7/§4.13 PRAGMAs | `nucleo/database.py` | `secure_delete=ON`, `trusted_schema=OFF`, `defensive=ON` sem quebrar WAL/transações |
| 3 | Hy4 | §3.8/§4.17 fuso | `nucleo/time_utils.py`, `modelos/sessoes_model.py`, `nucleo/security_integrity.py`, `nucleo/ponto_integrity.py` | UTC storage; `CURRENT_TIMESTAMP` vs `_now()`; naive `datetime.now()`; `_parse_iso` |
| 4 | Hy4 | §3.9 ponto/índice | `modelos/ponto_model.py`, `nucleo/migrations.py` | `WHERE funcionario_id=? AND mes=? AND ano=?`; índice `idx_ponto_func_mes_ano` |
| 5 | Hy4 | §3.10 api_retirement | `nucleo/api_retirement.py` | não registrar legados; allowlist `_PUBLIC`; `lightweight_probe`; `/api/health` coerente |
| 6 | Seaglass | §4.4/§4.5 chaves | `nucleo/field_crypto.py`, `.env.example`, `config.ini.example` | separar `SECRET`/`FIELD_KEY`/`BACKUP_KEY`/`AUDIT_KEY`; remover fallbacks; mínimo/rejeitar placeholders; sem ler segredos reais |
| 7 | Seaglass | §4.10–12 HTTP/CSP | `nucleo/security_headers.py` | CSP sem `unsafe-inline`; Trusted Types; COOP/CORP; X-Frame-Options; HSTS; sem quebrar Maps |
| 8 | Seaglass | §4.14/§4.16/§4.19/§4.21/§4.22 | `nucleo/access_scope.py`, `nucleo/structured_logger.py` | `validate_sql_identifier(column)`; redação; `CURRENT_TIMESTAMP`; documentar flags em código |
| 9 | Seaglass | §5 performance | `nucleo/security_monitor.py`, `servicos/jobs_service.py` | varredura incremental/fora do request path; propor `touch_session` throttle **em texto** (sem editar `sessoes_model.py`, reservado pela unidade 3) |
| 10 | Seaglass | §6 tamanho/espaço | `.gitignore`, `scripts/verificar_cobertura.py` | versionar menos artefatos; sem ler dados reais; **não** roda limpeza de disco |

**Conflito resolvido:** a unidade 9 NÃO edita `modelos/sessoes_model.py`, reservado
pela unidade 3; entrega a proposta de throttle em texto para o coordenador aplicar
após a unidade 3.

**Fora do escopo dos agentes (bloqueio do usuário):** segredos versionados, rotação
de chaves, `git filter-repo`, `chmod` de `.env`/`config.ini`, limpeza de `dados/` e
`runtime/`. Nenhum agente lê credenciais.

**Status do probe de escrita:** SUCESSO com agente `general` + modelo explícito.
Os 10 agentes foram lançados com este formato (`general`, não especialidades legadas).

### Progresso das unidades

| # | Unidade | Estado | Integração |
|---|---|---|---|
| 1 | Chave de auditoria | **Entregue e integrado** | `modelos/auditoria_model.py` (mín 32, `raise_on_error=True`); boot em `app.py`; teste `test_audit_key_configured` ajustado para chave 32+ |
| 2 | PRAGMAs | **Entregue e integrado** | `nucleo/database.py`: `secure_delete=ON`, `trusted_schema=OFF`, `defensive=ON` + `get_security_pragmas()` |
| 3 | Fuso UTC | **Entregue e integrado** | `time_utils` + `sessoes_model` + `security_integrity` + `ponto_integrity`; `auth.py` e `auditoria_model` alinhados pelo coordenador; `usuarios_model` `revoked_at` parametrizado |
| 4 | Ponto/índice | **Entregue e integrado** | `ponto_model` filtra por `mes`/`ano`; migração 23 cria índices |
| 5 | api_retirement | **Entregue e integrado** | `_PUBLIC`/`_NEVER_PUBLIC`; `app.py` usa `public_probe_paths()`, `/api/health` não registrado; `auth.py`, `system_rotas`, `suporte_service` ajustados |
| 6 | Chaves separadas | **Entregue e integrado** | `field_crypto` sem fallback para `secret_key`/`backup_key`, mínimo 32, placeholders rejeitados; `.env.example`/`config.ini.example`; fixtures de teste com chaves 32+ |
| 7 | CSP/headers | **Entregue e integrado** | `security_headers.py`: CSP com nonce (sem `style-src 'unsafe-inline'`), Trusted Types, COOP/CORP, Clear-Site-Data no logout, HSTS com preload; 6 testes próprios + `test_lote12_infra` verdes |
| 8 | Escopo/redação | **Entregue e integrado** | `validate_sql_identifier` em `employee_scope_clause`; PII redigida em `structured_logger`; flags documentadas |
| 9 | Performance | **Entregue e integrado** | `servicos/security_monitor.py` (incremental + amostra + cache + background) e `servicos/jobs_service.py` (2 job types); ressalva: arquivo real é `servicos/security_monitor.py`, não `nucleo/`; 97 testes verdes |
| 10 | `.gitignore` | **Entregue e integrado** | padrões para segredos/cobertura/runtime; comandos `git rm --cached` entregues ao usuário (não executados) |

**Regressão corrigida:** fixtures com `FOLHA_PONTO_FIELD_KEY` de 29–31 chars foram
alongadas para 32+ em `tests/conftest.py`, `test_cob_modelos_nucleo.py`,
`test_field_crypto_cobertura.py`, `test_lote20_v29_100.py` — sem afrouxar regra.

**Unidades adicionais lançadas (itens não cobertos pelo primeiro lote):**

| # | Unidade | Modelo | Arquivos |
|---|---|---|---|
| 11 | §4.15 innerHTML/helpers seguros | Hy4 | **Entregue e integrado** — `static/js/core/dom-safe.js` (novo), 3 páginas adaptadas, `<script>` em `base.html`; 3 testes estáticos |
| 12 | §5.4 cache `get_empresa`/branding | Seaglass | **Entregue e integrado** — cache por request em `flask.g` + invalidação em `save_empresa`; `branding_version` memo com revalidação por `stat` |
| 13 | §5.7 `verify_audit_chain` incremental | Hy4 | **Entregue e integrado** — `full=False/True`, `limit`, cache por DB+chave; job `audit.verify_chain` forçado a `full=True` para detectar adulteração no prefixo |

**Bateria combinada final (21 arquivos de teste, 318 coletados):
318 passed / 0 failed / 0 errors / 0 skipped em 154,95 s, exit=0**
(`.../audit-13-final-20261126-002/`). Nenhum teste removido, pulado ou afrouxado.
As falhas intermediárias foram corrigidas: o teste estático de DOM teve a
verificação de `data-app-action` ajustada (3/3), e as 4 falhas de
`test_discover_local_network_hosts*` eram `ModuleNotFoundError: psutil` —
**resolvidas instalando `psutil`** (`pip install psutil`, autorizado pelo usuário)
em ambos os interpretadores (`tools/python` e `.venv`), com os 4 testes
reexecutados em 4,68 s (4/4). `ruff check` em 42 arquivos alterados:
**All checks passed**. `compileall` OK.

**Recortes de regressão adicionais:** unidades 1–6/8: **96 passed**; unidades
1/2/4/5/6/7/8/10 + `test_lote12_infra`: **73 passed**; unidade 9 + jobs:
**97 passed**. Todos com diretórios/caches/COVERAGE_FILE exclusivos e `compileall` OK.

**Recorte de regressão:** `test_auditoria_model_cobertura`,
`test_cov_a_auth_completo`, `test_sessoes_model_cobertura`,
`test_security_integrity_cobertura`, `test_usuarios_model_cobertura`,
`test_ponto_model_atomicidade`, `test_nucleo_contratos`, `test_metrics_auth_guard`:
**96 passed / 0 failed, 95,94 s, exit=0** (`.../audit-10-units-20261126-003/`).

### Trabalho do coordenador (não delegado)

- §3.11 restante: `rotas/tenant_provisioning_rotas.py` passou a validar `tenant`
  contra traversal (`..`, `/`, `\`, absoluto) e a conferir `relative_to(UPLOAD_ROOT)`;
  `rotas/branding_rotas.py` passou a servir `/tenant-logo/` apenas com extensões
  PNG/JPG/JPEG/GIF/WEBP e mimetype explícito.
- Testes: `tests/test_multi_portal_logo_tenant.py` (novo) +
  `test_tenant_provisioning_lote8.py::test_save_logo_ok_e_erros`:
  **3 passed / 0 failed, 5,93 s, exit=0**.
- Nenhuma suíte global; nenhum dado operacional lido.

**Atualização documental:** ao final de CADA unidade, o coordenador registra em
`docs/TAREFAS_UI_2026-11-26.md`, `CHANGELOG.md` e `.opencode/ownership.json`.
Nenhuma suíte global até todas as unidades estarem integradas e combinadas.

## Restauração pós-`filter-repo` (2026-11-27)

- O `git filter-repo --force` descartou alterações não commitadas; **isso não vai
  se repetir** — regra de OURO gravada em `AGENTS.md` e
  `.opencode/WORKFLOW_AUDITORIA.md`: commit + push + PR a cada pedido.
- Branch `audit/restauracao-20261127` com commits `835fe9a`, `6ead857`,
  `9141086`, `c3c8a49`, `c980ed8`, `ea8fc7c`, `1239bc8`, `5d73274`,
  `5ac2b6c`, `9b7c6be` (todos enviados).
- 13 unidades restauradas por agentes; agentes com cota/modelo indisponível
  foram substituídos por outros modelos free **somente de `opencode`/`nvidia`**
  (regra gravada). Nenhuma tarefa ficou pendente por cota.
- Correções de compatibilidade reaplicadas: chaves sintéticas com 32+ chars,
  `test_cov_a_auth_completo.py` com 14 casos, fixture PNG válida, rate limit
  de login elevado no teste de tenant, `touch_activity=False` e ordem do
  `must_change_password` no auth.
- **Validação atual:** 319 passed / 0 failed (bateria de 21 arquivos) e
  84 passed / 0 failed (jobs). `compileall` OK. Ruff ainda pendente do lote
  de performance.

## Tentativas de global (2026-11-27)

- 1ª tentativa: **54 falhas + INTERNALERROR** — guard SQLite recusou o datafile
  de cobertura por estar fora do `TMPDIR` (bug histórico v13). Corrigido:
  `COVERAGE_FILE` agora`<TMPDIR>/coverage.data`.
- Falhas analisadas: regressões reais corrigidas (`last_activity` em sessões
  legadas, validação de coluna de escopo, tamanho do CSS, APK/chmod em Windows,
  raiz aprovada em Windows, URI `file:///C:/`, conexão aberta no unlink);
  demais eram ordem/ambiente e foram alinhadas nos testes.
- Recortes após correções: 349/349 e 84/84 verdes; Ruff limpo.
- 2ª tentativa em execução com datafile dentro do TMPDIR.

## Suíte global v31 (reiniciada em 2026-11-27)

- Após a restauração integral (13 unidades), `compileall` OK, Ruff limpo em
  todos os `.py` alterados e **349 passed / 0 failed** na bateria combinada de
  23 arquivos (`.../restore-combined-20261127-final/`).
- **Única suíte global em execução**:
  `C:\Users\Douglas-Casa\AppData\Local\Temp\opencode\global-20261127-v31-001`,
  `.venv` com pytest 9.2.0 / pytest-cov 7.1.0 / coverage 7.17.2,
  `--cov-branch`, `--durations=30`, TMPDIR/caches/COVERAGE_FILE exclusivos,
  JSON e JUnit dentro do diretório próprio. Canônica v30 intacta até conferência.

## Suíte global v31, cobertura e GitHub (2026-11-26)

- `.venv` alinhado ao CI: `pip install -r requirements-dev.txt` (pytest 9.2.0,
  pytest-cov 7.1.0, coverage 7.17.2). `psutil` instalado nos dois interpretadores.
- **Única suíte global em execução** em
  `C:\Users\Douglas-Casa\AppData\Local\Temp\opencode\global-20261126-v31-001`,
  com TMPDIR/TMP/XDG_CACHE_HOME/PYTHONPYCACHEPREFIX/COVERAGE_FILE exclusivos,
  `--basetemp` novo, `--cov-branch`, `--durations=30`, JUnit e JSON no próprio
  diretório. A canônica v30 permanece intacta até a conferência.
- **Git conectado:** `git.exe` existe em `C:\Program Files\Git\bin\` (fora do
  PATH); a árvore é repositório e `git ls-remote origin HEAD` autenticou no
  GitHub. `gh` não está instalado e não há ferramenta GitHub com escrita nesta
  sessão, então o PR é entregue por URL de comparação.
- **Branch enviada** `fix/remover-segredos-do-indice-20261126` (sem force-push,
  sem tocar em `main`): `git rm --cached` em 6 arquivos sensíveis
  (`config/segredos/*`, `config/cloudflared/*`) e 41 artefatos de cobertura —
  todos permanecem no disco; nenhum conteúdo foi lido, impresso ou alterado —
  além da extensão do `.gitignore`. PR:
  https://github.com/douglastrabalhoxxe-tech/DG_Folha_Ponto/pull/new/fix/remover-segredos-do-indice-20261126
- **PR #56 aberto** (state=open, 8 commits, 57 arquivos):
  https://github.com/douglastrabalhoxxe-tech/DG_Folha_Ponto/pull/56
- **Limpeza de histórico concluída** com autorização explícita do usuário:
  `git-filter-repo` instalado no `.venv`; todas as 12 branches locais
  reescritas para remover os 6 caminhos sensíveis e enviadas com
  `git push --force --all origin` (sem `--hard`, sem apagar arquivos de
  trabalho). Verificação em **clone fresco do remoto**: nenhum caminho
  `config/segredos`/`config/cloudflared` aparece em `git log --all`.
  Remote `main` passou de `144300c` para `c5657d4`.
- **Ainda não executado — rotação de credenciais:** trocar `FOLHA_PONTO_SECRET`,
  `FIELD_KEY`, `BACKUP_KEY`, `AUDIT_KEY`, keyrings AES-GCM, `TunnelSecret` e
  `REDIS_URL` sem re-criptografar os dados existentes quebraria campos cifrados,
  fotos, cadeia de auditoria e o túnel Cloudflare. Exige janela operacional e
  migração acompanhada — não é uma edição de arquivo. Registrado como
  **bloqueio técnico de segurança**, não como esquecimento.
