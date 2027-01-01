# Evidências — Agente 1, Lotes A e B (2026-12-02)

Branch: `audit/agent1-lote-a-b`. Dados **sempre sintéticos** (tmp_path /
`set_db_path_for_testing` + `init_db` + `create_app({"TESTING": True})`). Nada
em `dados/folha_ponto.db`, backups, serviços, firewall, Cloudflare ou Oracle
foi tocado.

## Referência
- Relatório: `AUDITORIA/RELATORIO_CONSOLIDADO_AUDITORIA.md` (72 achados, 7 lotes A–G).
- Plano: `docs/PLANO_AUDITORIA_CONSOLIDADO_2026-11-30.md`.

---

## LOTE A — Testes

### A1. Catraca de asserções fracas (T-01/T-02)
- `tools/__init__.py` (vazio) — presente.
- `tools/audit_weak_asserts.py` — detector **AST** (não regex): pega
  `assert x.status_code != 500`, `not in (500,)`, `in (True, False)` /
  `[False, True]` / `{True, False}`, e informa o teste que contém cada ocorrência.
- `tests/test_qualidade_assertions_ratchet.py` — catraca: só aceita diminuir
  contra `tests/_weak_asserts_baseline.json`.
- Baseline inicial registrado na auditoria: **144** `!= 500` em ~25 arquivos +
  **21** tautologias em 8 arquivos.
- Estado atual: scanner `status != 500 : 0`, `tautologias : 0`.
- `tests/_weak_asserts_baseline.json` regenerado **menor** (totals 0/0; by_file {}),
  conforme instrução "commite o baseline menor".
- **Catraca impede regressão**: `test_assertions_fracas_nao_aumentam` reprova
  se `n > allowed` (allowed=0). Falhas de sintaxe viram `kind=syntax_error`,
  não derrubam a varredura.

**Execução:** `.venv\Scripts\python.exe -m pytest -q tests/test_qualidade_assertions_ratchet.py` → **1 passed**.
**Scanner:** `.venv\Scripts\python.exe tools/audit_weak_asserts.py` → `status != 500 : 0`, `tautologias : 0`.

### A2. Conversão `assert x.status_code != 500` → status real
- Scanner final: **0** ocorrências em 0 arquivos. (Os 144 já haviam sido
  convertidos para `== <status observado>` no lote; re-verificado agora.)

### A3. Conversão tautologias `in (True, False)` → asserções reais
- Scanner final: **0** ocorrências em 0 arquivos. (Os 21 já convertidos para
  asserções do comportamento real; re-verificado agora.)

### A4. `sid_real()` / `_chamar()` — sessão real persistida (não cookie forjado)
- `tests/_cob_helpers.py::sid_real` — cria sessão **server-side** real
  (`modelos.sessoes_model.create_session`, insere em `sessoes_ativas`) e agora
  **verifica** `is_session_active(sid)` antes de devolver; retorna `""` se o
  usuário não existir ou a sessão não ficar ativa. Nunca confia em cookie
  forjado. `sid_real_strict` falha alto se sid vazio.
- `sessao_admin(app, ..., strict=True)` (padrão) usa `sid_real_strict`; `role`,
  `must_change_password=0`, `sign_user(conn, uid)`, `sid` real. `strict=False`
  é opt-out documentado só para testes que trocam banco no meio.
- `tests/test_cob_todas_views.py::_chamar` — após `preparar_sessao(app)`,
  **exige** `session["sid"]` não vazio + `is_session_active(sid)`, fora do
  `try/except` que tolera erros de negócio da view; cookie forjado sem sid
  real reprova. (A separação bug vs negócio permanece em
  `tests/test_cob_bastao_modulos.py::_chamar`.)
- `must_change_password=0` + `sign_user` no admin sintético.
- **Aceite de espelho = self-service do funcionário** (admin não assina) —
  preservado; nada alterado.

**Execução:**
- `tests/test_sessao_real_obrigatoria.py` → **4 passed**
  (cookie forjado sem sid não autoriza; sid_real_strict; opt-out; `_chamar`).
- `tests/test_cob_todas_views.py` → **2 passed** (`test_todas_views_registradas`,
  `test_views_por_rota_do_mapa`).

---

## LOTE B — Segurança (deploy/kiosque/backup)

### B1. J-01 — política de confiança do kiosque exige HTTPS
- `android/folha-ponto-terminal-apk/.../ponto/LauncherActivity.java::isTrustedOrigin`
  agora delega a `KioskTrustPolicy.allowsSensitiveBridge(origin)` (nível
  **HTTPS**) em vez de `allowsBasicBridge`.
- **Não aceita `http://<endereço interno>:5000`** (nem em debug `allowLanHttp`); só
  origem HTTPS (host = SHELL_HOST ou mesma origem da base ativa) recebe
  permissão de câmera/geolocalização. `null`, `javascript:`, `user@host`,
  sufixo de domínio, outra porta → NONE.
- `saveDeviceConfig` (credencial de pareamento) já exigia
  `allowsSensitiveBridge`; inalterado. `KioskTrustPolicy` inalterada.

**Execução (Java puro, sem Android):**
`javac` + `KioskTrustPolicyTest` → **TODOS OK** (17/17 casos).
`isTrustedOrigin` referencia `allowsSensitiveBridge`, que `KioskTrustPolicy`
expõe. (Sem Android SDK neste ambiente, `LauncherActivity` não é compilada por
Gradle; a mudança é mínima e usa método existente.)

### B2. KDF de backup (não chave estática)
- `servicos/backup_crypto.py` (o KDF de backup deste repo; não há
  `backups_service.py`):
  - Chave Fernet válida (44 chars b64) usada direto (já aleatória).
  - Frase → **scrypt** (`n=2**15, r=8, p=1, length=32`) com **salt aleatório
    de 16 bytes por arquivo**, cabeçalho `FPB2` + salt + token Fernet.
  - **Não é chave estática**: salt por arquivo + KDF; dois backups da mesma
    frase têm salt diferente. (scrypt é KDF; cumpre o requisito de não usar
    chave estática / SHA-256 puro.)
  - Falha fechada: frase < 16 caracteres recusada (`validar_chave_backup`).
  - Leitura retrocompatível: blob sem `FPB2` tratado como formato antigo
    SHA-256, somente leitura.
- Backup gerado/validado por `servicos/backup_service.py`, que chama
  `encrypt_backup`/`decrypt_backup`. Sem mudança nesta etapa (já atende).

**Execução:** `tests/test_backup_crypto.py` + `test_backup_service_cobertura.py`
+ `test_backup_extra.py` → **46 passed**.

### B3. PowerShell hardening
- `scripts/dev/lint-all.ps1` (novo): `[CmdletBinding(SupportsShouldProcess=$true,
  ConfirmImpact='Low')]`, `$ErrorActionPreference='Stop'`, `Set-StrictMode`,
  roda ruff + compileall + catraca de weak-asserts + ESLint; **nenhuma `catch {}`
  vazia** (`catch { Write-Error ...; throw }`; limpeza em `finally`). `-WhatIf`
  respeitado via `$PSCmdlet.ShouldProcess(...)`.
- `scripts/dev/verify-dev-tools.ps1` (novo): `[CmdletBinding(SupportsShouldProcess=$true)]`,
  verifica Python/venv/pytest/ruff/Git/PowerShell/Node/npm; `-RequireJavaScript`;
  **nenhuma `catch {}` vazia** (catch registra `Write-Verbose`/`Write-Warning`
  + `Write-Error` + `throw`; outer `try/catch { Write-Error; throw }`).
- Sintaxe validada por `[System.Management.Automation.Language.Parser]::ParseFile`
  → `lint-all.ps1 sintaxe OK`, `verify-dev-tools.ps1 sintaxe OK`.
- `verify-dev-tools.ps1` real → **OK** (Python 3.14.3, pytest 9.2.0, ruff 0.17.4,
  git 2.56.1, pwsh 7.7.0, node v26.13.1, npm 11.20.0); `-WhatIf` → OK.

---

## Validação estática
- `ruff check` nos arquivos alterados → **All checks passed!**
- `compileall -q` nos arquivos alterados → **exit 0**.
- Escopo comitado completo `ruff check app.py nucleo modelos servicos rotas tests`
  → **All checks passed!** (excluindo arquivo não-comitado pré-existente
  `tests/test_gap_config_rotas_20261202.py`, que NÃO é deste lote).

## Regra de ouro respeitada
Nenhum teste removido/afrouxado; nenhum `skip`; dados sintéticos; sem tocar
dados operacionais; sem tocar serviços/firewall/Cloudflare/Oracle.
