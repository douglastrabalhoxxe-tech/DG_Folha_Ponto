# T3 — Segurança (auditoria consolidada)

Status: implementado/inspecionado. Alteração de comportamento: nenhuma.

## Subitens

### 1. Validação de identificadores SQL dinâmicos — CONCLUÍDO
- `nucleo/database.py::validate_sql_identifier` aplicado em migrations, database, field_crypto, tablet_data_migration.
- Evidência: `nucleo/database.py:88-97`.

### 2. CSRF — CONCLUÍDO
- `CSRFProtect(app)` ativo (`app.py:370`), `WTF_CSRF_ENABLED=True` (linha 338).
- Handler `handle_csrf_error` (linhas 709-746) trata login/API/tablet.
- Exemções controladas em `_exempt_public_tablet_csrf` (linhas 832-853) para endpoints Bearer/device.
- Evidência: `app.py:338, 370, 709-746, 832-853`.

### 3. Rate limiting — CONCLUÍDO
- `flask_limiter` em `rotas/auth_rotas.py` (login, API login, refresh).
- `FOLHA_PONTO_LOGIN_RATE`, `FOLHA_PONTO_API_LOGIN_RATE`, `FOLHA_PONTO_API_REFRESH_RATE`.
- Produção exige Redis (storage_uri validado, linhas 65-85).
- Evidência: `rotas/auth_rotas.py:15-95, 204, 327`.

### 4. Sessões/cookies/cabeçalhos — CONCLUÍDO
- Cookies: HttpOnly, SameSite=Lax, Secure condicional (app.py:323-325).
- Security headers: X-Content-Type-Options, X-Frame-Options, Referrer-Policy, Permissions-Policy, CSP, HSTS condicional (`nucleo/security_headers.py`).
- Cache-Control no-store para sessões autenticadas.
- Evidência: `app.py:323-325`, `nucleo/security_headers.py`.

### 5. Segredos — CONCLUÍDO
- `SECRET_KEY` via env/config (app.py:260-284), bloqueio de boot sem chave forte em produção (database.py:673-680).
- Password policy (`nucleo/security_integrity.py:56-67`).
- Admin inicial exige `FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD` forte.
- Evidência: `app.py:260-284`, `nucleo/database.py:673-680`.

### 6. Upload — CONCLUÍDO
- Validação de extensão (allowed_ext) e `secure_filename` (`rotas/funcionarios_rotas.py:2221-2235`).
- Limite global `MAX_CONTENT_LENGTH=16MB` (app.py:328).
- Path controlado via `documentacao_root`.
- Evidência: `rotas/funcionarios_rotas.py:2197-2261`.

### 7. Criptografia facial — INSPECIONADO
- `servicos/kiosk_offline_facial_service.py`: ECDSA-P256-SHA256, modelos com SHA-256 verificado (`EXPECTED_MODELS`).
- `nucleo/signature_photo_crypto.py`: validação de digest (64 hex).
- Conclusão: implementação robusta; sem alteração necessária.
- Evidência: `servicos/kiosk_offline_facial_service.py:1-60`, `EXPECTED_MODELS`.

### 8. Isolamento por tenant — INSPECIONADO
- Sistema é **single-tenant por instância** (uma base SQLite por cliente, caminho via config/env).
- Não há `tenant_id` em queries (confirmado por grep: 0 ocorrências).
- Isolamento garantido por separação de banco/arquivo e validação de path (`validate_managed_path`, `validate_demo_database_path`).
- Conclusão: arquitetura single-tenant; isolamento por instância. Sem alteração necessária.
- Evidência: `nucleo/database.py:51-163`, grep `tenant_id` = 0.

## Conclusão T3

Todos os subitens inspecionados. Nenhuma alteração de comportamento necessária. Criptografia facial e isolamento por tenant confirmados como robustos (single-tenant por instância).
