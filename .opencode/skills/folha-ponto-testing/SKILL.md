---
name: folha-ponto-testing
description: Teste pytest, boot de app Flask, DB temporário, Sessões, migrações, enriquecimento de fixtures e cobertura de 100% para o DG Folha Ponto. Use ao escrever, reorganizar ou corrigir testes, ao ampliar cobertura, ou ao depurar falhas de pytest.
---

# Skill: Testes do DG Folha Ponto (cobertura 100%)

## Ambiente

```bash
cd /home/douglas/Projetos/DG_Folha_Ponto
# Rodar suíte
FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD='<senha-admin-de-teste>' FOLHA_PONTO_AUDIT_KEY='test-audit-key-32-chars-minimum!!' FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP=1 .venv/bin/python -m pytest -q
# Cobertura (background, ~16–20 min, NUNCA timeout curto)
setsid nohup env FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD='<senha-admin-de-teste>' FOLHA_PONTO_AUDIT_KEY='test-audit-key-32-chars-minimum!!' FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP=1 .venv/bin/python -m pytest -q --cov=app --cov=nucleo --cov=servicos --cov=modelos --cov=rotas --cov-report=json:docs/coverage.json > /tmp/opencode/covNN.log 2>&1 < /dev/null & disown
```

## Fixture base (DB temporário)

```python
import tempfile
from nucleo.database import set_db_path_for_testing, init_db

d = tempfile.mkdtemp()
set_db_path_for_testing(d + "/t.db")
init_db()
```

`set_db_path_for_testing` **para** jobs/telemetry antes de trocar de banco. Nunca use `dados/folha_ponto.db` de verdade.

## Sessão correta (sid real)

```python
from tests._cob_helpers import sessao_admin
with app.test_request_context("/rota"):
    sessao_admin(app)
    app.view_functions["nome"]()
```

`sessao_admin` cria sid em `sessoes_model`. Sem sid, guards rejeitam a requisição.

## Admin de teste

```bash
FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD='<senha-admin-de-teste>' FOLHA_PONTO_AUDIT_KEY='test-audit-key-32-chars-minimum!!' FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP=1
```

Depois de `init_db()`: `UPDATE usuarios SET must_change_password=0 WHERE username='admin'` + `nucleo.security_integrity.sign_user(conn, uid)`.

## Armadilhas (ver HANDOFF para detalhes)

- Rotas legadas `/api/*` (sem `/api/v1/*`, sem `/api/docs`) são **aposentadas** (404). Usar `create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})` ou `view_functions` diretamente.
- `get_funcionarios()` com papel ≠ admin retorna vazio — `set_current_session("admin","admin",None)` quando o cenário exige admin.
- auditoria exige `FOLHA_PONTO_AUDIT_KEY`.
- `"database is locked"` transitório → retry legítimo, nunca `skip`.
- `203.0.113.10` é TEST-NET-3 considerado privado pelo Python — use `8.8.8.8` para "IP público".
- Rostos sintéticos não são detectados pelo YuNet (threshold 0.90) — fotos sintéticas retornam zero faces; ramos "rosto detectado" exigem foto real (proibido).

## Medição

`docs/coverage.json` é a fonte da verdade; `missing_lines` por arquivo; `*percent_covered*` global. HTML em `docs/coverage_html/`.

## Regra absoluta

Nenhum teste é pulado. Cobertura 100% obrigatória (ou justificativa por linha inalcançável). Evidência sempre separada: implementado ≠ inspecionado ≠ testado.
