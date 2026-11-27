# Auditoria DG Folha Ponto — bugs + melhorias (segurança, desempenho, tamanho, espaço)

## 0. Resumo executivo

Sistema **Flask 3.1.3 + Werkzeug 3.1.9 + Flask-WTF + Flask-Limiter + SQLite (WAL) + `cryptography`**, app único `app.py` (~1.360 linhas), **126 arquivos Python no núcleo (~64k linhas)**, 224 arquivos de teste (~2,4 MB), ~3,8 GB árvore. Baseline muito forte (100% linhas/branches na v30 + CI). Em segurança o projeto **já faz muito certo** (ver §2). Há, porém, **4 achados altos** + vários médios/baixos.

### Prioridades (P0 → P3)

| # | Achado | Sev. | Categoria |
|---|---|---|---|
| 1 | **Segredos de produção versionados no git**: `config/segredos/fotos_faciais.keys.json`, `config/segredos/tablet_dados.keys.json` (AES-256-GCM), `config/cloudflared/<uuid>.json` (`TunnelSecret`,`AccountTag`,`TunnelID`,`Endpoint`), `config/cloudflared/config.yml`, `config.yml.backup-*`. `.gitignore` **não** cobre `config/segredos/`/`config/cloudflared/`; contradiz `SECURITY.md` e `docs/SEGURANCA_SEGREDOS.md`. | **CRÍTICO** | Segredos |
| 2 | **`/metrics` (Prometheus) público** em produção: `app.py` `@app.route("/metrics")`, sem `login_required`, `is_retired_api_path('/metrics')=False`, `register_access_guards` não bloqueia anônimo; só a `/api/v1/system/metrics` exige `permission_required("system.metrics")`. Confirmei `200` sem auth (não-TESTING). | **ALTO** | Segurança |
| 3 | **Rate-limit de pareamento inoperante** (`R-04`): `_pairing_rate_failure` nunca é chamado; `nucleo.limite_pareamento.verificar` usa `_shared_count` que **incrementa** (`cliente.incr`); `registrar_falha` só é chamado por `_pairing_rate_failure`. **Sem Redis, falhas de pareamento não são contadas** (`_local_count` só tem entradas de `_local_register`, só via `registrar_falha`); `_pairing_rate_success` limpa. `parear_dispositivo` chama `_pairing_rate_check` + `_pairing_rate_success`, nunca `_pairing_rate_failure`. Brute-force de `codigo` no `/api/tablet-piloto/parear` sem limite efetivo. | **ALTO** | Segurança |
| 4 | **`secret_key` sem mínimo + placeholders não rejeitados + reuso de chave**: `_resolve_secret` só rejeita vazio/`"sua_chave_secreta_aqui"`, sem tamanho; `.env.example` usa `<gere-um-segredo-forte-aqui>`/`<gere-uma-chave-estavel-de-campos-aqui>`; `nucleo.field_crypto._load_key_material` só rejeita 2 placeholders; **`secret_key` (Flask session) == fallback Fernet + `keyed_hmac`** (`FOLHA_PONTO_SECRET`/`secret_key`); `FOLHA_PONTO_FIELD_KEY`→`FOLHA_PONTO_BACKUP_KEY`→`secret_key`; `FOLHA_PONTO_BACKUP_KEY` também é chave Fernet de campos **e** de backup. | **ALTO→MÉDIO** | Segredos |
| 5 | **`_invalidate_revoked_session` / `try_authenticate_bearer` não revalidam `verify_user_integrity` nem `row.username==session.username`, não re-sincronizam `role`/`permissions`**; `is_admin()`/`is_super_admin()` confiam no `role`/`username` assinado no cookie; só `authz_version`+`is_session_active`. `nucleo.auth.require_validated_session_permission` (usado em admin de tablet) **já** faz as verificações. | **MÉDIO** | Autorização |
| 6 | **`FOLHA_PONTO_AUDIT_KEY` opcional + `log_acao` silenciosamente retorna `False`**: `_insert_log` `raise RuntimeError` se `_audit_secret()` vazio → rollback; `log_acao` captura `Exception` e retorna `False` (não `raise_on_error`); app não exige a chave; `verify_audit_chain` `audit_key_missing`. Trilha de auditoria pode ficar **vazia sem falha visível**; `_audit_secret` sem mínimo. `nucleo.auth.deny_privilege_change` usa `raise_on_error=True`, mas o resto não. | **MÉDIO** | Auditoria |
| 7 | **`_LoggingConnection._log_slow_query` loga `Params`** (`nucleo.database`): SQL lento com params (username, `password=?`, `funcionario_id`, `detalhes`, etc.). `nucleo.structured_logger` redige, **mas este logger não**. Recomendar `redact`. No Windows `"nucleo/database.py" not in filename` falha (`\`). | **MÉDIO** | Logs/PII |
| 8 | **Senha `demo` emitida em log**: `app.py` `logger.warning("Credencial demo temporaria ... senha=%s ...", demo_activation["password"], ...)`. `servicos.demo_service` gera `Demo-<token>-A9!`. Só demo, mas log persiste. | **BAIXO-MÉDIO** | Logs |
| 9 | **CSP `style-src 'unsafe-inline'`** + sem `require-trusted-types-for 'script'` + `frame-src` Google Maps; `X-Frame-Options SAMEORIGIN`; **HSTS só se `FOLHA_PONTO_FORCE_HSTS=1`**; `SESSION_COOKIE_SECURE` depende de config (`.env` local `FOLHA_PONTO_COOKIE_SECURE=0`,`FORCE_HTTPS=0`,`FORCE_HSTS=0`,`TRUST_PROXY=1`); `script-src 'self'`. `nucleo.security_headers`. | **BAIXO-MÉDIO** | Web |
| 10 | **`innerHTML` amplo** (≈40+ sites) — a maioria escapa `escHtml`, mas **`templates/meu_ponto_mobile.html` `{{ dia.total.replace(':','h<br>')|safe }}`** (×2) e `style-src unsafe-inline`. Sem `Trusted Types`. `app-core.js`, `auditoria.js`, etc. usam `escHtml`. `render_template_string` só em testes. `|safe` só esse. `nucleo.ponto_service` usa `html.escape`. | **BAIXO** | XSS |
| 11 | **Upload de logo `_save_logo` (tenant_provisioning) só checa extensão**, não magic-bytes (`nucleo.anexos_seguranca.validar_conteudo` e `rotas.config_rotas._sniff_logo_mimetype` fazem); `stored_name=f"{int(time.time())}_{filename}"` (colisão 1s; sem `nome_unico`). `branding_rotas.tenant_logo` `send_file` + `nosniff`, `relative_to`, `resolve`; **`/tenant-logo/` serve qualquer extensão** em `branding_root`. | **BAIXO** | Upload |
| 12 | **`nucleo.auth.login_required` `except Exception: pass`** em `last_activity` (`datetime.fromisoformat` falha ⇒ **sem timeout**) e `revoke_session`; `if last_activity:`. `_invalidate_revoked_session` server-side `is_session_active`, `touch_session`, `authz_version`. `require_validated_session_permission` usa `last_seen_at` server-side. | **BAIXO-MÉDIO** | Bug |
| 13 | **`_apply...` no: `PRAGMA secure_delete`/`trusted_schema=OFF`/`defensive` não setados**; `PRAGMA synchronous=NORMAL`, `journal_mode=WAL`, `busy_timeout`, `foreign_keys=ON`. `PRAGMA` em `nucleo.database`. | **INFO/BAIXO** | SQLite |
| 14 | **Fuso misto**: `nucleo.time_utils` (UTC+SP) vs `datetime.now()` naive em `nucleo.security_integrity`, `modelos.sessoes_model`, `nucleo.ponto_integrity`, `nucleo.auth`, `_invalidate_authorization` `CURRENT_TIMESTAMP` (UTC) vs `_now()` local, `nucleo.auditoria_model`. Risco DST/borda; `_parse_iso`. Recomendar padronizar `utc_now`. | **BAIXO** | Bug robustez |
| 15 | **`nucleo.api_retirement`**: app registra `/api/health` e `/api/system/metrics`, depois `retire_legacy_api_routes` **remove** (`is_retired_api_path=True`); `/api/health` →404 (teste confirma), `/api/v1/system/metrics` sobrevive; `lightweight_probe` e `_path_allowed_for_portal_employee` referenciam `/api/health`. Confuso; não quebra. | **INFO** | Bug |
| 16 | `_read_git_worktree_state` `subprocess.run(["git","status"...])` no import (expõe `app_worktree_state`); `app.py` formatação `not local_health_probe            and...`. | **INFO** | Perf/estilo |

---

## 1. Escopo e método

- **Somente leitura.** Não alterei nada. Não sou autorizado a implementar (modo Plan). Para aplicar, mude de agente.
- **Cobri**: `app.py`, `nucleo/` (28 módulos), `modelos/`, `servicos/`, `rotas/`, `templates/`, `static/js`, `nucleo/migrations.py`, `servicos/backup_service.py`, `nucleo/tablet_data_crypto.py`, `nucleo/signature_photo_crypto.py`, `nucleo/field_crypto.py`, `nucleo/ponto_integrity.py`, `modelos/auditoria_model.py`, `modelos/sessoes_model.py`, `modelos/usuarios_model.py`, `modelos/ponto_model.py`, `nucleo/access_scope.py`, `nucleo/anexos_seguranca.py`, `nucleo/documentos_vinculo.py`, `nucleo/security_*`, `nucleo/structured_logger.py`, `nucleo/api_*`, `nucleo/api_retirement.py`, `nucleo/limite_pareamento.py`, `nucleo/jobs...`, `servicos/jobs_service.py`, `nucleo/domain_outbox.py`, `nucleo/maintenance.py`, `rotas/*`, `requirements*.txt`, `pyproject.toml`, `.gitignore`, `.env(.example)`, `config.ini(.example)`, `SECURITY.md`, `docs/SEGURANCA_SEGREDOS.md`, `Dockerfile`, `docker-compose.yml`, `deploy/`, `scripts/`, `windows_service.py`, `_verify_logo.py`, `.github/workflows/ci.yml`.
- **Varreduras**: `eval/exec/pickle/shell=True/os.system/subprocess`, `f-string SQL`, `render_template_string`, `|safe`/`autoescape`, `md5/sha1`, `random` vs `secrets`, `verify=False`, `hmac`, `LIKE` concat, `innerHTML`/`document.write`, `send_file/send_from_directory`, `open(...request...)`, `..`, `request.args`→SQL, `except:`/`except Exception: pass`.
- **Verificações executadas**: `python -m compileall` (OK); `nucleo.api_retirement.is_retired_api_path`; smoke `create_app()` em **banco temporário** + `GET /metrics` (200 não-auth em produção; 404 em TESTING); `git ls-files`, `git check-ignore`, `git status`, `git remote`. **Não rodei pytest** (regra do projeto). **Não imprimi valores de segredos.**
- **Honestidade**: não re-derivei a lógica trabalhista (CLT/INSS/IRRF/jornada) nem cada regra de ponto; há 100% de cobertura + ~2995 testes, mas eu não a re-executei. "confirmado" = li o código e/ou testei; "inspecionado" = li sem executar. Bugs de **lógica de negócio** profundos não podem ser descartados só por leitura. **Não removi exclusões/pragmas; não toquei em `docs/coverage`.**
- **Segredos**: o `.env` local e `config.ini` existem no disco (não versionados) com chaves reais + `REDIS_URL`; permissões de arquivo não verificadas. **`.env.example`/`config.ini.example` OK.**

---

## 2. O que já está bem feito (não reinventar)

**Autenticação/autorização**
- `modelos.usuarios_model.verificar_login`: `check_password_hash` (Werkzeug `generate_password_hash`), `_DUMMY_PASSWORD_HASH` contra enumeração temporal, `_assert_user_integrity`, `is_user_locked`, `is_login_origin_locked`, `register_login_failure`/`register_login_success` com `login_failure_buckets`, `LoginBlockedError`, `_demo_credential_expired`.
- `validate_password_policy` (≥8 + letra + dígito + bloqueio comuns), `must_change_password`, `_enforce_password_change`, `_assert_safe_admin_username`, `_normalize_role`, `is_reserved_admin_username`, `can_change_privileged_role`, `can_delegate_permissions`, `deny_privilege_change` (+auditoria `raise_on_error`, **503 se auditoria falha**), `_invalidate_authorization` (`authz_version`+revoke sessões+refresh na mesma transação).
- `nucleo.access_scope`: `EmployeeScope`, `resolve_employee_scope`, `employee_scope_clause` (placeholders; `1=0` fail-closed; `gestor_setor` fail-closed), `can_access_employee`, `can_manage_department`, `_normalize_scope`, `replace_user_scopes`. `modelos.ponto_model` `get_registros*` aplica escopo + `can_access_employee`. `nucleo.auth` `is_portal_employee`, `enforce_portal_employee_isolation`, `_path_allowed_for_portal_employee`, `PORTAL_EMPLOYEE_PERMISSIONS`, `has_current_permission`, `_invalidate_revoked_session`, `require_validated_session_permission` (+`verify_user_integrity`, `touch_session`, `authz_version`, `last_seen_at`, **Bearer inválido nunca cai no cookie**).
- `modelos.sessoes_model`: `secrets.token_urlsafe(32/48)`, `_hash_token` sha256, `hmac.compare_digest`, `authz_version`, `access_expires_at`, `revoked_at`, `revoke_session`, `revoke_all_sessions`, `_revoke_refresh_for_session`, `cleanup_expired_sessions`, `with_refresh`, `ACCESS_TTL_SECONDS`, `REFRESH_TTL_SECONDS`, `_stored_token_matches`. `nucleo.migrations` 13 retira session tokens plaintext.
- `modelos.ponto_model`: `PONTO_SIGNED_FIELDS`, `_assert_not_tampered`, `_assert_expected_version` `hmac.compare_digest`, `PontoVersionConflict`, `assert_periodo_editavel`, `record_ponto_integrity_event`, `record_analytics_invalidation`, `ON CONFLICT`, `BEGIN`, rollback, `_assert_user_integrity`... `nucleo.ponto_integrity` `keyed_hmac`, `encrypt_json`, `encrypted_observacao`, **`ponto_integridade_log` hash chain** `previous_chain_hash/chain_hash`. `nucleo.fechamento...`.

**CSRF**: `CSRFProtect(app)`, `WTF_CSRF_ENABLED`, `handle_csrf_error`, `_csrf_presente_e_valido` (R-06), `_exempt_public_tablet_csrf` (tablet **device-auth** + `api_auth_*`; `_device_csrf_exempt`; `_DEVICE_AUTH_ENDPOINTS`); `SESSION_COOKIE_SAMESITE=Lax`, `HTTPONLY`, `Secure`, `SESSION_REFRESH_EACH_REQUEST=False`, `session.clear()` no login, `_AdaptiveSecureCookieSessionInterface`. `nucleo.auth.require_validated_session_permission`.

**Cookies/HTTPS**: `_resolve_cookie_secure`, `FOLHA_PONTO_COOKIE_SECURE`, `production`, `force_https`, `_request_is_secure`, `CF-Visitor` só após `g.proxy_origin_trusted`, `ProxyFix`, **ordem: proxy confiável validado antes de consumir headers** (`sync_db_session`), `_request_has_forwarded_headers`, `_request_is_direct_lan`, `FOLHA_PONTO_TRUST_PROXY`, `TRUSTED_PROXY_IPS`, `_resolve_trusted_hosts`, `TRUSTED_HOSTS`, `_discover_local_network_hosts`, Tailscale CGNAT, `FORCE_HTTPS`, `_request_is_direct_lan`.

**Rate limit**: `Flask-Limiter`, `RATELIMIT_STORAGE_URI`, `REDIS_URL`, `memory://`, **produção exige persistente** (`init_auth_routes` `RuntimeError`, `FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT`), `swallow_errors`/`in_memory_fallback`, `FOLHA_PONTO_LOGIN_RATE`/`API_LOGIN_RATE`/`API_REFRESH_RATE`, `_limiter.limit`, `get_remote_address`. Login throttle `nucleo.security_integrity`. `nucleo.limite_pareamento` R-04 (ver bug #3).

**Criptografia**
- `nucleo.field_crypto`: `Fernet` (AES-128-CBC+HMAC), `ENC_PREFIX`, `_key_bytes=sha256`, `encrypt_text/decrypt_text` (+normaliza base64; `InvalidToken`→`RuntimeError`), `encrypt_decimal`, `encrypt_json`, `keyed_hmac`, `blind_index`, `encrypt_funcionario_payload`, `encrypt_empresa_payload`, `encrypt_vale_payload`, `migrate_sensitive_fields`, `_keep_or_encrypt*`, `decrypt_funcionario/empresa/vale`, `validate_sql_identifier`. CPF/nome/CNPJ/PIX/email/empresa/vales **cifrados + blind index**; **`decrypt_text` repassa plaintext legado** (migração) — risco baixo.
- `nucleo.signature_photo_crypto`: **AES-256-GCM** `ENVELOPE`, `_PURPOSE`, `_KEY_CHECK_CONTEXT`, keyring (`fotos_faciais.keys.json`, `FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE`, `_load_keyring` `hmac.compare_digest`, `provision_signature_photo_keyring` `O_EXCL`,`fsync`,`chmod 0o600`, `MAX_*`, `_validate_digest`, `_detect_image_mimetype`, `_external_context` (funcionario/mes/ano/foto_hash/logical_path), `_authenticated_data`, atômico `tempfile+os.rename`, **readback+verify**, `read_signature_photo_file` `fstat`/`nosniff`...).
- `nucleo.tablet_data_crypto`: **AES-256-GCM**, keyring **separado** (`tablet_dados.keys.json`, `FOLHA_PONTO_TABLET_DATA_KEY_FILE`), `_KEY_CHECK`, `_context` (tabela/registro/campo/purpose), `MAX_PLAINTEXT_BYTES`, `provision_tablet_data_keyring`, `tablet_data_mac`.
- `nucleo.tablet_data_migration_service`, `assinatura_foto_migration_service`.
- **Tablet/kiosk**: `servicos.tablet_piloto_service`, `kiosk_offline_facial_service`, `nucleo.limite_pareamento`, ECDSA P-256 provision, **nonce anti-replay**, GPS, `nucleo.tablet_data_crypto`, `nucleo.signature_photo_crypto`.
- `nucleo.security_integrity`: `keyed_hmac`, `hmac.compare_digest`, `canonical_*`, `sign_user/sign_permission`, `verify_user/permission_integrity`, `migrate_security_integrity`, `PasswordPolicyError`.
- **`modelos.auditoria_model`**: `auditoria_log` **hash chain** (`hash_anterior`/`hash_registro` `hmac` `FOLHA_PONTO_AUDIT_KEY`), `encrypted_details`, `verify_audit_chain`, `log_acao`, scope, `_redact`. `nucleo.structured_logger` `logs_auditoria` + `_SENSITIVE_DETAIL_KEYS` redact + `_BEARER_RE`/`_TOKEN_RE` + `encrypt_json` + `_redact_log_value`.

**SQL injection**: parametrizado; `validate_sql_identifier`; `_SQL_IDENTIFIER_RE`; `validate_managed_path`; `LIMIT ? OFFSET ?`; `placeholders`. `nucleo.migrations`. `_execute_script`. `_add_column`. `PRAGMA` + `safe_table`. `nucleo.kpi_service`. `nucleo.analytics_*`.

**Path traversal / file upload**: `nucleo.anexos_seguranca` (`secrets`, `xb`, `0o600`, magic bytes, `_TEXT_EXTENSIONS`, `nome_unico`); `nucleo.documentos_vinculo` (`_slug_*`, `secure_filename`, `_caminho_dentro`, `relative_to`, `_slug_documento_unico`, `vinculo_registrado`, `anexo_pertenece_ao_funcionario`, R-01); `validate_managed_path` (UNC/device/`..`/absolute/`_approved_path_roots`/`FOLHA_PONTO_ALLOWED_PATH_ROOTS`); `nucleo.path_utils`; `rotas.config_rotas._resolve_backup_restore_path` + `_sniff_logo_mimetype` + `ALLOWED_LOGO_EXTENSIONS` + `MAX_LOGO_BYTES`; `rotas.branding_rotas`; `rotas.api_v1_portal_rotas`; `rotas.funcionarios_rotas`; `nucleo.anexos_seguranca.permissao_restrita`. `MAX_CONTENT_LENGTH`, `MAX_FORM_*`, `nucleo.anexos`.

**Segurança HTTP**: `nucleo.security_headers` `nosniff`,`X-Frame-Options SAMEORIGIN`,`Referrer-Policy`,`Permissions-Policy`,**CSP**,`HSTS`,`Cache-Control no-store private`, static cache; `app._limit_response_body`, `_compress_static_response`, `MAX_RESPONSE_CONTENT_LENGTH`, `MAX_CONTENT_LENGTH`. `handle_generic_exception` (`app.debug`→msg só se debug; API 500 sem stack), `HTTPException`, `api_v1_error`, `handle_csrf_error`. **`nucleo.api_retirement`** 196 legados removidos. `nucleo.api_response` `_normalize_error_code`, limits. `nucleo.api_contract`. `nucleo.openapi_inventory`, Flasgger só admin (`_is_documentation_path`). **`nucleo.structured_logger`.** `nucleo.maintenance`.

**SQLite/transações**: `nucleo.database._open_connection` `busy_timeout`,`foreign_keys`,`synchronous=NORMAL`,`journal_mode=WAL`,`check_same_thread=False`, per-thread + `_thread_local_lock`, **não fecha conexão de thread viva (SIGSEGV)**, `_close_thread_connection`, `close_all_connections`, `close_db`, `init_app`, `_LoggingConnection` commit/rollback `__exit__`, `PRAGMA foreign_keys` reafirma, `_prepare_connection`, `get_conn`, `get_db`, `_ensure_parent_dir`, `validate_managed_path`. `BEGIN IMMEDIATE`, `_retry_locked`, `SAVEPOINT`, atomic migrations `nucleo.migrations` (+`_retry_locked` bookkeeping), `_invalidate_authorization`, `modelos.ponto_model`, `nucleo.domain_outbox`, `servicos.jobs_service` (lease/heartbeat/timeout/idempotency/`BEGIN IMMEDIATE`), `nucleo.facial_cleanup_service`, `nucleo.maintenance`. `nucleo.database._migrate`.

**Backup**: `servicos.backup_service` `src.backup`, staging `0o700`, `mkstemp`, atomic `os.replace`, `fsync`, `_validate_sqlite_file` `integrity_check`+`foreign_key_check`+`_REQUIRED_TABLES`, `_sha256_file`, manifest + `hmac.compare_digest`, **`FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP` exige opt-in**, **bloqueado sem chave**, `FOLHA_PONTO_ALLOW_LEGACY_BACKUP_RESTORE`, `_prepare_restore_source`, `_copy_database`, `run_migrations`, `log_acao(RESTORE_DATABASE, raise_on_error)`, `registrar_backup_evento`, **pre-restore backup + rollback**, `maintenance_window`, `_restore_lock`, `clean_old_backups`, `_normalize...`. `nucleo.maintenance`. `modelos.backup_model`.

**Reconhecimento facial**: `servicos.reconhecimento_facial_service` ONNX YuNet+SFace, `DEFAULT_COSINE_THRESHOLD=0.45`,`AMBIGUITY_MARGIN`,`MAX_FACE_IMAGE_*`,`_FACE_SLOTS` semaphore,`_ENGINE_LOCK`,`_opencv_threads`,`status cache`,`recovery`, `nucleo.signature_photo_crypto`, embeddings `embedding_criptografado`, `nucleo.structured_logger` redação biométrica, `nucleo.facial_cleanup_service` outbox, `servicos.tablet_piloto_service.revogar_funcionario_piloto`. `nucleo.database`. **Não usa dados reais em testes** (sintéticos).

**Outros**: `nucleo.money` Decimal `ROUND_HALF_UP`; `nucleo.utils.validar_cpf/cnpj`; `nucleo.time_utils`; `nucleo.jornada`; `nucleo.api_response`; `nucleo.maintenance`; `nucleo.application_handlers` `freeze_application_handlers` + `MappingProxyType`; `nucleo.structured_logger`. `servicos.cache_service`. `nucleo.domain_outbox`. `nucleo.security_monitor`.

---

## 3. Bugs de código (correção, não só segurança)

1. **`nucleo.limite_pareamento`** (#3). `_shared_count` incrementa + `verificar` usa `_shared_count` + `registrar_falha` não chamado + `_pairing_rate_failure` morto + `_pairing_rate_success` limpa + sem Redis não conta. → fazer `verificar` só **ler** (`GET`/`ZRANGE`, não `INCR`); `parear_dispositivo` chamar `_pairing_rate_failure` no caminho de credencial inválida (e não `_pairing_rate_success`); só `_pairing_rate_success` em sucesso; testar com e sem Redis.
2. **`nucleo.auth.login_required`** `except Exception: pass` em `last_activity`. `datetime.fromisoformat` falha ⇒ sem timeout; `revoke_session` `except: pass`. → validar `last_activity`; se ausente/inválida tratar como expirado; logar; não engolir `revoke_session`. Nota: `_invalidate_revoked_session` server-side + `require_validated_session_permission` já protegem, mas o timeout por cookie é contornável sem quebrar assinatura só no caso `last_activity` ausente (não possível sem `secret_key`, mas defesa).
3. **`_invalidate_revoked_session` / `try_authenticate_bearer`** (#5). → `row = get_session_row_by_token(...)`; `row.username == session.username`; `verify_user_integrity`; re-sincronizar `session.role/permissions/profile_key/must_change_password` do banco (não confiar em `role` assinado); reusar `_hydrate_session_from_server_row`; exigir `is_access_token_valid`. Já existe `require_validated_session_permission`.
4. **`nucleo.auditoria_model.log_acao`** (#6). → exigir `FOLHA_PONTO_AUDIT_KEY` no boot (`RuntimeError`), `audit_key_configured`, `verify_audit_chain` na readiness, propagar falha (`raise_on_error` default `True` para ações sensíveis / `ponto`, `permissao`, `config`, `backup`); mínimo 32 chars; métrica/alerta `audit_chain`.
5. **`_LoggingConnection._log_slow_query`** (#7). → redact params; `...`; Windows `os.sep`; `Path(filename)`.
6. **`app.py`** `logger.warning(... demo_activation["password"] ...)` (#8). → não logar senha; uma vez; canal seguro.
7. **`nucleo.database._LoggingConnection`** `_apply`. `PRAGMA secure_delete=ON`, `trusted_schema=OFF`, `defensive=ON`.
8. **`nucleo.time_utils`** (#14). → UTC storage; `CURRENT_TIMESTAMP` vs `_now()`; naive `datetime.now()`; `_parse_iso`.
9. **`modelos.ponto_model.get_registros_mes/get_registros`** `strftime('%m',data)`. → `WHERE funcionario_id=? AND mes=? AND ano=?` usar `idx_ponto_func_mes_ano`; `mes/ano` populados. `f"{mes:02d}"`.
10. **`nucleo.api_retirement`** (#15). `/api/health`,`/api/system/metrics` registra+remove. → não registrar legados; `_PUBLIC` allowlist; `lightweight_probe`; `/api/health`.
11. **`_save_logo` tenant** (#11). → `nucleo.anexos_seguranca`; `nome_unico`; `secure_filename`+content sniff; reject `..`. `/tenant-logo/` extension allowlist.
12. **`templates/meu_ponto_mobile.html`** `|safe`. → remover `|safe`, `<span>h</span>`.
13. `_read_git_worktree_state`. `nucleo.api_retirement`. `app.py`. formatting.
14. `nucleo.database._migrate` `_ensure_default_permissions`. `contextlib.suppress`. `_retry_locked`.

**`nucleo.field_crypto.decrypt_text` plaintext passthrough** — proposital (migração) mas risco: `_migrate` suppress `DatabaseError`; se chave errada → `RuntimeError`. Considerar `strict`. **`_resolve_secret`**.

---

## 4. Melhorias de segurança (recomendações)

### P0 — fazer já
1. **Tirar segredos do git**: `git rm --cached config/segredos/fotos_faciais.keys.json config/segredos/tablet_dados.keys.json config/cloudflared/*`; `.gitignore` += `config/segredos/`, `config/cloudflared/`, `*.keys.json`, `config/cloudflared/`; **`.gitignore` `secrets*/` não cobre `segredos`**; `git filter-repo`/BFG limpar histórico + `git gc`; **rotacionar**: chaves de campo/tablet-fotos, `TunnelSecret` cloudflared, `secret_key`, `backup_key`, `field_key`, `FOLHA_PONTO_AUDIT_KEY`, `REDIS_URL`, `FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE`, `FOLHA_PONTO_TABLET_DATA_KEY_FILE`; `chmod 600`. Ajustar `SECURITY.md`/`docs/SEGURANCA_SEGREDOS.md`.
2. **`/metrics`**: `@permission_required("system.metrics")` (ou `is_admin`, ou só `127.0.0.1`, ou `METRICS_TOKEN`); `sync_db_session`. `nucleo.api_retirement`.
3. **Pareamento R-04.** (#3).

### P1
4. **Separar chaves**: `FOLHA_PONTO_SECRET` (Flask session) **≠** `FOLHA_PONTO_FIELD_KEY` ≠ `FOLHA_PONTO_BACKUP_KEY` ≠ `FOLHA_PONTO_AUDIT_KEY` ≠ keyrings tablet/foto. Remover `field_key`→`backup_key`→`secret_key` fallback (`nucleo.field_crypto._load_key_material`); não usar `secret_key` como Fernet. `keyed_hmac` com chave dedicada.
5. **`_resolve_secret`**: exigir `secret_key`/`FOLHA_PONTO_SECRET` **≥32 chars** `secrets.token_urlsafe(48)`, `FOLHA_PONTO_SECRET`…; rejeitar `<gere-...>`, `<...>`, `changeme`, `pytest-secret-key` em produção; `nucleo.field_crypto._load_key_material` idem; `FOLHA_PONTO_AUDIT_KEY` exigir +32; `FOLHA_PONTO_BACKUP_KEY`. `.env.example` não `FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT=1`.
6. **`FOLHA_PONTO_AUDIT_KEY` exigir + `raise_on_error`.** (#6).
7. **Slow-query redaction.** (#7).
8. **`.env`/`config.ini` perms `0o600`.** `keyring`.
9. **`_invalidate_revoked_session`.** (#5).

### P2
10. **CSP**: remover `style-src 'unsafe-inline'` (nonce/externo); `require-trusted-types-for 'script'` + `trusted-types`; `X-Frame-Options DENY` se não precisa `SAMEORIGIN`; `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Resource-Policy`, `Permissions-Policy`, `Clear-Site-Data` logout.
11. **HSTS**: ligar `FOLHA_PONTO_FORCE_HSTS=1` em produção HTTPS + `preload`.
12. **`FOLHA_PONTO_COOKIE_SECURE=1/auto`, `FORCE_HTTPS=1`.**
13. **`PRAGMA`.**
14. **`employee_scope_clause` `validate_sql_identifier(column)`.** `nucleo.access_scope`.
15. **`innerHTML`**: lint `no-innerHTML` + `escHtml`/`textContent` + `DOMPurify` + `data-*`.
16. **`nucleo.anexos_seguranca`.**
17. **`nucleo.time_utils`.**
18. **`nucleo.api_retirement`.**
19. **`nucleo.structured_logger`.**
20. **`session` fixation/`last_activity`.**
21. **`modelos.sessoes_model` `CURRENT_TIMESTAMP` vs `_now`.**
22. `FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP`/`FOLHA_PONTO_ALLOW_LEGACY_BACKUP_RESTORE`/`FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT` documentar.

---

## 5. Melhorias de desempenho

1. **`SecurityMonitor.scan_integrity_violations`**: full scan `registros_ponto`,`usuarios`,`usuario_permissoes` + HMAC recompute cada 120s + `conn.commit`, chamado por `sync_db_session`. → background `jobs_service`, incremental (`integridade_atualizada_em`/id>last), amostra, só mudanças, cache, não no request path. `maybe_scan`.
2. **`touch_session`** `UPDATE last_seen_at` + `commit` **toda request** + `is_session_active` + `get_session_row_by_token`. SQLite single-writer + WAL. → throttle (ex: 30–60s), sem commit separado, batch, `last_seen_at` threshold `WHERE last_seen_at < ?`.
3. **`_invalidate_revoked_session`** já `is_session_active`+`touch_session`; `has_permission`/`get_user_permissions`. `has_current_permission`.
4. **`get_empresa()`** `inject_empresa_global` + `decrypt_empresa` por request + `branding_version` mtime + `is_demo_mode_enabled` + `inject_asset_version` + `_read_git_worktree_state`. → `g`/`functools.lru_cache` + invalidação `save_empresa`, cache `branding`, `_read_git...` once, `asset_version` precompute. `nucleo.field_crypto._key_bytes_cache`,`_fernet_instance`.
5. **`_read_git_worktree_state`** `subprocess git status`.
6. **`strftime('%m',data)`.** (#9). `mes`,`ano`. `idx_ponto_func_mes_ano`. `idx_ponto_func_data`. `nucleo.migrations`.
7. **`verify_audit_chain`** full re-scan `auditoria_log` (`/api/system/metrics`). → background/`jobs`, `LIMIT`, `checked`. `nucleo.auditoria_model`.
8. **`modelos.auditoria_model._insert_log`** `SELECT hash_registro ... ORDER BY id DESC LIMIT 1` + `BEGIN IMMEDIATE`.
9. **`nucleo.database._migrate` + `migrate_*` + `migrations.run_migrations`** em `init_db`.
10. **`servicos.analytics_service`** 289KB; `analytics_cache`; `dominio_outbox`; `jobs_service.enqueue_analytics_refresh`. → confirmar cache + rebuild incremental.
11. **SQLite single-writer**: `BEGIN IMMEDIATE`, `busy_timeout=5000`, `timeout=20`, `synchronous=NORMAL`, WAL. `_LoggingConnection`. → `busy_timeout`, `wal_autocheckpoint`, `PRAGMA mmap_size`, read replicas, `PRAGMA optimize`, `ANALYZE`, `_migrate`.
12. **`_LoggingConnection._log_slow_query`.**
13. **`nucleo.database`** `_apply`.
14. **`nucleo.limite_pareamento`.**
15. **`nucleo.field_crypto`.**
16. **`_compress_static_response`.** `nucleo.database`.

---

## 6. Melhorias de tamanho / espaço (código + disco)

### Código
- Core ~126 py ~**64.369 linhas** ~**2,48 MB**; tests ~**2,36 MB**; templates 60 ~0,7MB; static 114 ~16MB.
- **Maiores**: `servicos/analytics_service.py` **289KB**, `servicos/tablet_piloto_service.py` **203KB**, `rotas/funcionarios_rotas.py` **139KB**, `rotas/analytics_rotas.py` 78KB, `nucleo/database.py` 74,7KB, `rotas/tablet_rotas.py` 49KB, `nucleo/migrations.py` 49KB, `servicos/kiosk_offline_facial_service.py` 47,5KB, `app.py` 47KB, `servicos/assinatura_foto_migration_service.py` 45KB, `modelos/analytics_model.py` 40,5KB...
- **Recomendação**: split `analytics_service` (por domínio `analytics_*`), `tablet_piloto_service`, `funcionarios_rotas`, `nucleo.database`, `nucleo.migrations`, `modelos.usuarios_model`; `nucleo.api_*`. Já há `servicos/analytics_*`. `app.py`.
- `nucleo.migrations`. `_migrate`.
- `nucleo.database`.
- `_verify_logo.py`. `folha_pagamento_app/`. `docs/EVIDENCIAS_*`. `docs/AGENTS_OUTRO.md`.

### Disco (não-versionado mas ocupa; vários versionados)
- ~**3,8 GB** total. `.venv` **650 MB**; `tools/` **557 MB** (vendorizado; gitignored; `.gitignore` diz 716MB); `dados/` **755 MB** (+`dados/backup` **151MB** + `dados/backup_dg_projetos` **554MB** + `modelos_face` 37MB + `tablet_biometria` 2,8MB + fotos; gitignored mas **dados reais/biometria em disco**); `runtime/` **1,5 GB** (APK, keystore `folha-ponto-internal.jks`, `tenant_uploads`, demo, `_secure...`; gitignored); `.opencode/` **79 MB** (`safety/` backups); `.git/` **68 MB**; `android/` 55MB; `dist/` 26MB; `docs/` 37MB + `docs/coverage_html` **22MB** + `docs/coverage*` + `docs/EVIDENCIAS_*` + `docs/manual_usuario_assets` 6MB; `__pycache__`.
- **Recomendações**: `.gitignore` + `git rm --cached` para `config/segredos`,`config/cloudflared`; `docs/coverage*` artefatos não versionar (`.gitignore` diz mas `git ls-files docs` mostra `docs/coverage_*`); `docs/coverage_html` não versionar; **`dados/` backups**: `clean_old_backups`, `backup_dg_projetos` separar/rotacionar/mover volume; `FOLHA_PONTO_BACKUP_DIR`; `dados/modelos_face` externo; `tools/`,`dist/`,`runtime/`,`.venv`,`.opencode/safety`,`android/*/build` não versionar + não empacotar; `.gitignore`; `documentação/`.
- **`git status`**: muitas alterações não-commitadas + deleções (`AGENTS_OUTRO`, `docs/coverage_*`, `DG.png`, `RELATORIO_*`, `deploy/...`, `.opencode/agent/...`, `docs/...`); revisar antes de `git add -A`. `docs/SEGURANCA_SEGREDOS.md` checklist. `git ls-files`.

---

## 7. Boas práticas já presentes — manter

- Não usar `pickle`/`eval`/`exec`/`shell=True`/`os.system`; `subprocess` lista + `timeout`.
- `render_template` (não `render_template_string`); Jinja autoescape; `escHtml`.
- `hmac.compare_digest`, `secrets`, `Fernet`,`AES-256-GCM`, keyrings.
- `validate_sql_identifier`, `validate_managed_path`, `secure_filename`, `nucleo.anexos_seguranca`, `nucleo.documentos_vinculo`.
- `CSRF`,`SameSite`,`HttpOnly`,`Secure`,`CSP`,`nosniff`,`X-Frame-Options`,`Referrer-Policy`,`Permissions-Policy`,`TRUSTED_HOSTS`,`ProxyFix` + trusted.
- `authz_version`, `verify_user_integrity`, `verify_permission_integrity`, `verify_ponto_integrity`, `verify_audit_chain`, `sign_user`, `_invalidate_authorization`.
- `nucleo.maintenance`, `nucleo.domain_outbox`, `nucleo.migrations`, `nucleo.facial_cleanup_service`.
- 100% cobertura + CI + Ruff + `compileall`, `FOLHA_PONTO_DISABLE_REDIS`, `FOLHA_PONTO_ALLOWED_PATH_ROOTS`.
- `nucleo.structured_logger` redação.
- `nucleo.money`, `nucleo.utils`.

---

## 8. Plano sugerido (sem executar; precisa mudar de agente)

1. **P0 segredos**: `git rm --cached` + `.gitignore` + rotação + `filter-repo` + `chmod`.
2. **`/metrics`.**
3. **pareamento R-04.**
4. **chaves separadas + `_resolve_secret` mínimo + rejeitar placeholders.**
5. **`FOLHA_PONTO_AUDIT_KEY` exigir + `raise_on_error`.**
6. **`_invalidate_revoked_session`.**
7. **slow-query redaction + demo log.**
8. **`login_required` `except` + `nucleo.time_utils`.**
9. **`_save_logo`.**
10. **CSP/HSTS/Cookie.**
11. **`PRAGMA`.**
12. **perf `SecurityMonitor`,`touch_session`,`get_empresa`,`_read_git`,`strftime`,`verify_audit_chain`,backup streaming,`analytics`.**
13. **tamanho/espaço.**
14. rodar `pytest` + Ruff + `compileall` + `scripts/verificar_cobertura.py`, cobertura 100, **sem remover exclusões/testes**.

**Confirmação de honestidade**: não modifiquei arquivos; não rodei `pytest`; não imprimi valores de `.env`/`config.ini`/keyrings; os "200 unauthenticated" foi em banco temporário; `compileall` OK. Bugs listados como "confirmado" foram verificados no código (+ `git`, + `is_retired_api_path`, + smoke). Lógica de negócio/trabalhista não re-derivada; não descarto bugs lá.
