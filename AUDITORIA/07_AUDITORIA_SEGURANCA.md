# 07 — Auditoria de Segurança Geral

> **Status:** concluída (Fase 7).
> **Modelo principal (matriz):** `nvidia/nvidia/nemotron-3.5-lightning-30b-a3b` (especialista somente-leitura).
> **Verificação e consolidação:** `nvidia/stepfun-ai/step-5-preview` (coordenador).
> **Secundário (validação):** `nvidia/stepfun-ai/step-5-preview` — pendente conforme matriz.
> **Skills:** `audit-security`, `flask-security-audit`, `audit-python`.

## 0. Controle de qualidade desta fase — calibração corrigida

O especialista retornou **75 itens, todos "verificado e adequado" ou "inspecionado e
confirmado", zero achados de vulnerabilidade**. Isso é um resultado suspeito para
37,6k linhas de serviços e foi tratado da seguinte forma:

**Problema 1 — gravidade invertida.** O especialista atribuiu "CRÍTICA/ALTA" a
controles que estão **corretos** (ex.: "B-04 … CRÍTICA … Verificado e adequado").
Na rubrica definida, gravidade mede o **risco do achado**, não a importância do
controle. **Todas as classificações foram recalibradas**: controles adequados ficam
sem gravidade (são positivos); apenas riscos recebem gravidade.

**Problema 2 — ausência de achados.** A verificação independente do coordenador
(encontrada abaixo, §3) localizou enfraquecimentos reais de CSP e confirmou achados
já registrados nas Fases 2 e 6. O relatório do especialista foi **mantido como
inventário de controles**, não como conclusão de ausência de risco.

**Problema 3 — imprecisões.** Corrigidas: `servico/backup_service.py` →
`servicos/backup_service.py`; "Audiência" → "Auditoria"; afirmações sobre
`register_login_failure` (5 falhas/15 min/30 min) **não confirmadas** — apenas o
mecanismo de lockout foi confirmado; título do arquivo citado.

## 1. Controles verificados e adequados (positivos)

Verificados pelo coordenador no código, com evidência própria:

| # | Controle | Arquivo:linha | Verificação |
|---|---|---|---|
| V-01 | Hash de senha com werkzeug (`generate_password_hash`/`check_password_hash`) + **hash sentinela** para login de usuário inexistente (mitiga timing attack) | `modelos/usuarios_model.py:302, 314, 328` | confirmado |
| V-02 | Lockout de login com `LoginBlockedError` (fail-closed; não revela se usuário existe) | `modelos/usuarios_model.py:321-326, 346-349` | confirmado (mecanismo; parâmetros não confirmados) |
| V-03 | `_load_verified_user_row` valida integridade anti-tamper antes de hidratar sessão | `nucleo/auth.py:124-139` | confirmado |
| V-04 | `try_authenticate_bearer`: sem header Bearer não bloqueia rota cookie (fallback correto) | `nucleo/auth.py:213-260` | confirmado |
| V-05 | `login_required`: Bearer tem prioridade; valida sessão server-side; timeout por `last_activity` | `nucleo/auth.py:384-486` | confirmado |
| V-06 | `is_super_admin` exige `username == "admin"` reservado | `nucleo/auth.py:508-513` | confirmado (ver S-05) |
| V-07 | `can_delegate_permissions`: gestor **não** delegа `permissions.manage`; portal employee nunca delega | `nucleo/auth.py:534-559` | confirmado |
| V-08 | `enforce_portal_employee_isolation` em `before_request`: bloqueia `/dashboard` e allowlist explícita | `nucleo/auth.py:720-753, 677-717` | confirmado |
| V-09 | `has_permission`/`has_current_permission`: portal employee só acessa `PORTAL_EMPLOYEE_PERMISSIONS` | `nucleo/auth.py:785-804` | confirmado |
| V-10 | `create_session`: token `secrets.token_urlsafe(32)`; persistido como SHA-256; `hmac.compare_digest` | `modelos/sessoes_model.py:45-52, 72-165` | confirmado |
| V-11 | Cookie: `HttpOnly=True`, `SameSite=Lax`, `Secure` adaptativo por contexto/proxy | `app.py:447-450, 375-377, 483` | confirmado |
| V-12 | `WTF_CSRF_ENABLED: True` | `app.py:468` | confirmado |
| V-13 | `_resolve_secret` **recusa boot** com secret vazio ou placeholder `sua_chave_secreta_aqui` | `app.py:332` | confirmado |
| V-14 | `validate_sql_identifier` (regex `^[A-Za-z_][A-Za-z0-9_]*$`) usado em migrations, field_crypto e database | `nucleo/database.py:100-108`; `nucleo/migrations.py:48-60` | confirmado |
| V-15 | Rate limiting em login (8/min), API login (8/min), refresh (20/min); **produção exige Redis** ou flag explícita (fail-closed) | `rotas/auth_rotas.py:99-108, 114, 240, 363` | confirmado |
| V-16 | Headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`, COOP/CORP `same-origin` | `nucleo/security_headers.py:126-131` | confirmado |
| V-17 | CSP com `nonce` por requisição, `default-src 'self'`, `object-src 'none'`, `base-uri 'self'`, `form-action 'self'`, **`frame-ancestors 'self'`** | `nucleo/security_headers.py:180-194` | confirmado |
| V-18 | `Clear-Site-Data` em rotas de logout (`cache`, `cookies`, `storage`) sem tocar na sessão server-side | `nucleo/security_headers.py:25-35, 169` | confirmado |
| V-19 | HSTS condicional a `request_is_secure()` **e** `FOLHA_PONTO_FORCE_HSTS` (opt-in explícito) | `nucleo/security_headers.py:199-204` | confirmado |
| V-20 | Backup: staging `mode=0o700`, manifesto SHA-256, `integrity_check` + `foreign_key_check` antes de publicar, `tempfile.mkstemp` | `servicos/backup_service.py:106-112, 163-174, 321-324` | confirmado (Fase 3) |
| V-21 | Upload facial: validação de formato, dimensões e comparação de hash entre fotos do par | `servicos/reconhecimento_facial_service.py` | inspecionado (linhas exatas não reverificadas) |
| V-22 | Integridade de usuário/permissão via HMAC com domínio versionado | `nucleo/security_integrity.py` | inspecionado (prefixos `user_integrity:v2`/`permission_integrity:v1` não reverificados integralmente) |
| V-23 | `deny_privilege_change`: nega **e** audita; auditoria indisponível ⇒ operação bloqueada (503) | `nucleo/auth.py:560-617` | confirmado (Fase 2) |

## 2. Isolamento multi-tenant — verificado e adequado
Combinado de V-08, V-09 e `get_validated_portal_funcionario_id`
(`nucleo/auth.py:890-967`, que revalida sid, expiração, vínculo do funcionário e
`role != admin` contra o banco). **Nenhum bypass de isolamento foi encontrado.**

## 3. Achados de segurança (riscos reais)

### ACHADO S-01 — `/apidocs` recebe `script-src 'unsafe-inline'` (MÉDIA)
- **Arquivo:** `nucleo/security_headers.py:176-177`
- **Descrição:** `if request.path.startswith("/apidocs"): script_policy += " 'unsafe-inline'"`.
  A CSP forte do projeto (nonce, sem `unsafe-inline`) é **desligada** para a documentação
  Swagger.
- **Impacto:** qualquer XSS em `/apidocs` (inclusive via parâmetro refletido na UI do
  Flasgger) executa script inline sem precisar de nonce. Como `/apidocs` é servido na
  mesma origem, um payload persiste no mesmo contexto de cookies.
- **Recomendação:** restringir `/apidocs` a perfil admin (hoje a rota é pública? —
  **verificar em `nucleo/openapi_sretirement.py`/`app.py`**), ou substituir o
  `unsafe-inline` por nonce também no Flasgger (`Flasgger(..., )` aceita
  configuração de template). Se não for possível, isolar em subdomínio.
- **Status:** inspecionado. **Confiança:** alta. **Esforço:** médio.

### ACHADO S-02 — `style-src-attr 'unsafe-inline'` irrestrito (BAIXA)
- **Arquivo:** `nucleo/security_headers.py:190`
- **Descrição:** atributos `style="..."` são permitidos em **todas** as respostas.
- **Impacto:** vetor limitado (exfiltração por `background:url()` em CSS, spoofing de
  UI/clickjacking interno). Não permite execução de script.
- **Recomendação:** remover quando os templates não usarem `style=` inline; hoje
  `static/js` e templates usam classes. Auditoria prévia necessária.
- **Status:** inspecionado. **Confiança:** alta. **Esforço:** baixo se não houver uso.

### ACHADO S-03 — `wasm-unsafe-eval` em `/tablet/ponto` (INFORMATIVO)
- **Arquivo:** `nucleo/security_headers.py:178-179`
- **Descrição:** necessário para ONNX Runtime Web (inferência facial offline no
  quiosque). É o mínimo necessário para a funcionalidade.
- **Recomendação:** manter; documentar que a exceção é exclusiva dessa rota e depende
  do `isTrustedWebViewContext` do app Android (Fase 6, J-01).
- **Status:** inspecionado. Aceitável com ressalva.

### ACHADO S-04 — `frame-src` permite Google Maps (BAIXA)
- **Arquivo:** `nucleo/security_headers.py:193`
- **Descrição:** `frame-src 'self' https://maps.google.com https://www.google.com`.
  `frame-ancestors 'self'` já protege contra framing do site; abrir iframe do Google
  é necessário para a funcionalidade de mapa.
- **Risco:** terceiro confiável, mas amplifya superfície (política do Google pode mudar).
- **Recomendação:** restringir a `https://maps.google.com/maps` (path) se suportado.

### ACHADO S-05 — Superadmin identificado por username literal `admin` (MÉDIA)
- **Arquivo:** `nucleo/auth.py:508-513, 662-663` — **herdado da Fase 2 (P-06)**
- **Descrição:** `is_super_admin()` depende de `username == "admin"`. Qualquer
  renomeação/remoção do admin técnico altera silenciosamente o controle de troca de
  senha obrigatória e o `redirect_after_login`.
- **Recomendação:** regressão que o username reservado não pode ser renomeado/removido
  por caminhos administrativos.
- **Status:** inspecionado. **Confiança:** alta.

### ACHADO S-06 — Timezone inconsistente em `last_seen_at` causa falso 503 (MÉDIA)
- **Arquivo:** `nucleo/auth.py:861, 950-951` — **herdado da Fase 2 (P-05)**
- **Descrição:** `require_validated_session_permission` usa
  `datetime.now(last_seen.tzinfo) - last_seen` enquanto `last_seen_at` é gravado
  **naive-local** (`sessoes_model._now_naive`). O `TypeError` resultante é capturado e
  convertido em 503 "sessao_indisponivel".
- **Impacto:** não é bypass (falha-fechada), mas gera falso-positivo de indisponibilidade
  em sessões administrativas válidas.
- **Recomendação:** unificar a leitura/comparação de `last_seen_at`.
- **Status:** inspecionado. **Confiança:** média-alta.

### ACHADO S-07 — Redação de params de slow-query depende de regex (MÉDIA)
- **Arquivo:** `nucleo/database.py:355-431` — **herdado da Fase 2 (P-07)**
- **Descrição:** `_slow_query_param_keys` infere nomes de coluna por regex de
  `INSERT INTO (...)` e `ident = ?`. Params posicionais em queries complexas recebem
  `key=""` e só são redigidos se `_redact_log_value` reconhecer o valor.
- **Impacto:** possibilidade de log de param sensível sem `[REDACTED]`.
- **Recomendação:** falhar fechado — sem chave inferida, redigir o valor.
- **Status:** inspecionado.

### ACHADO S-08 — `MIXED_CONTENT_ALWAYS_ALLOW` + `usesCleartextTraffic` no kiosque (ALTA)
- **Arquivo:** `android/folha-ponto-terminal-apk/.../LauncherActivity.java:396` + manifest
- **Descrição:** ver Fase 6, J-01. A ponte JS nativa (`KioskNative`) exige origem
  confiada, mas `activeBaseUrl` pode ser `http://10.0.0.199:5000` (`LOCAL_DEFAULT:89`),
  o que reduz a proteção em modo local.
- **Recomendação:** `MIXED_CONTENT_COMPATIBILITY_MODE` para origens HTTPS;
  `networkSecurityConfig` restrito à faixa local.
- **Status:** inspecionado. **Confiança:** alta.

### ACHADO S-09 — Derivação fraca de chave de backup (MÉDIA)
- **Arquivo:** `servicos/backup_service.py:78-83` — **herdado da Fase 3 (DB-06)**
- **Descrição:** chave não-Fernet é derivada por `sha256` **sem KDF lenta e sem salt**.
- **Recomendação:** exigir chave Fernet válida ou usar scrypt/PBKDF2 com salt e custo.

## 4. Superfície de rede — verificado
- `/apidocs` e `/apispec.json` acessíveis? A autorização de documentação para não-admin
  está em `app.py:738-783` (inspecionado na Fase 2). **Ação para S-01:** confirmar se
  `/apidocs` exige permissão; se for público, S-01 sobe para ALTA.
- `/health`, `/live`, `/ready` são probes públicos — esperado.
- `/metrics` exige `system.metrics` (Fase 2, confirmado).

## 5. Achados consolidados
| ID | Gravidade | Arquivo:linha | Descrição | Status |
|---|---|---|---|---|
| S-01 | MÉDIA | nucleo/security_headers.py:176-177 | `/apidocs` com `unsafe-inline` | inspecionado |
| S-02 | BAIXA | nucleo/security_headers.py:190 | `style-src-attr` irrestrito | inspecionado |
| S-03 | INFORMATIVO | nucleo/security_headers.py:178-179 | `wasm-unsafe-eval` no quiosque | inspecionado |
| S-04 | BAIXA | nucleo/security_headers.py:193 | `frame-src` amplo para Google | inspecionado |
| S-05 | MÉDIA | nucleo/auth.py:508-513 | superadmin por username literal (=P-06) | inspecionado |
| S-06 | MÉDIA | nucleo/auth.py:861,950-951 | timezone de `last_seen_at` (=P-05) | inspecionado |
| S-07 | MÉDIA | nucleo/database.py:355-431 | redação por regex (=P-07) | inspecionado |
| S-08 | ALTA | LauncherActivity.java:396 | mixed content + cleartext (=J-01) | inspecionado |
| S-09 | MÉDIA | servicos/backup_service.py:78-83 | derivação fraca de chave (=DB-06) | inspecionado |

**Total de achados de risco: 9** (1 ALTA, 5 MÉDIA, 2 BAIXA, 1 INFORMATIVO).
**Nenhum bypass de autenticação/autorização ou vazamento cross-tenant encontrado.**

## 6. Limitações
- Sem execução: nenhum teste de intrusão, scanner (Bandit ausente), payload real ou
  exploração. Análise estática exclusivamente.
- Sem `pip-audit`: CVEs de dependências **não** verificados; apenas inventário de versões.
- Parâmetros do lockout (contagem/janela/tempo) **não confirmados** — apenas o mecanismo.
- `nucleo/security_integrity.py` e `servicos/reconhecimento_facial_service.py` lidos de
  forma indireta (grep); leitura integral pendente.
- `field_crypto.py`: modos de operação (GCM vs CBC+HMAC) e tratamento de IV/nonce
  **não inspecionados** — lacuna real, requer fase dedicada.
- O especialista não teve acesso a shell; todas as citações foram reverificadas.

## 7. Evidências
- grep `SESSION_COOKIE_*|WTF_CSRF_ENABLED|sua_chave_secreta_aqui` em `app.py` → 9 hits.
- grep `setdefault\(|X-Frame|X-Content-Type|Referrer|Cross-Origin|HSTS` em `nucleo/security_headers.py` → 15 hits.
- grep `Limiter|storage_uri|RATELIMIT` em `rotas/auth_rotas.py` → 13 hits.
- grep `locked_until|failed_login|_DUMMY_PASSWORD_HASH` em `modelos/usuarios_model.py` → 9 hits.
- Leitura de `nucleo/security_headers.py:178-202`, `modelos/usuarios_model.py:316-355`.
- Retorno integral do especialista (75 itens) arquivado como inventário de controles.