# Evidências — ajustes de segurança S-01/S-02/S-03 (2026-12-03)

Branch: `security/ajustes-s01-ci-bind-20261203` (base `audit/2026-12-03-auditoria-100`,
commit `490a3d0`). Dados sintéticos; nenhum `.env`, banco, backup ou serviço
operacional foi lido ou alterado.

## S-01 — `/apidocs` sem `'unsafe-inline'`

**Antes** (`nucleo/security_headers.py:175-177`):

```python
script_policy = f"script-src 'self' 'nonce-{nonce}'"
if request.path.startswith("/apidocs"):
    script_policy += " 'unsafe-inline'"
```

**Depois**: exceção removida; todo path recebe `script-src 'self' 'nonce-...'`.

Divergências encontradas e reportadas:

1. Não existe regra `/apidocs` servindo conteúdo. As rotas reais do Flasgger são
   `/api/docs` (`flasgger.apidocs`), `/apispec.json`, `/apidocs/index.html`
   (302 → `/api/docs`) e `/flasgger_static/<path>`. A exceção era, na prática,
   inalcançável para a UI.
2. A UI real (`/api/docs`) já usava os templates customizados
   `templates/flasgger/head.html:7` e `templates/flasgger/swagger.html:1` com
   `{{ csp_nonce() }}`; já era servida **sem** `'unsafe-inline'`.

Testes:

- `tests/test_d5_csp_hardening_20261201.py::test_apidocs_tambem_sem_unsafe_inline_no_script`
  (substitui o teste que exigia a exceção).
- Novo `tests/test_s01_docs_csp_20261203.py` (4 casos): matriz de paths sem
  `'unsafe-inline'`; documentação não é servida sem sessão admin; `/api/docs`
  servido com nonce em todos os `<script>`/`<style>` inline; `/apispec.json` 200
  e `/apidocs/index.html` redireciona para `/api/docs`.

Resultado: `23 passed` (`test_s01_docs_csp_20261203.py`, `test_apidocs_acesso.py`,
`test_d5_csp_hardening_20261201.py`, `test_unidade7_csp_headers.py`) + 1 passed
(`test_backup_retencao_e_upload.py::test_apidocs_exige_permissao`).

## S-02 — pip-audit + bandit no CI

- `bandit.yml` criado (exclusões de dados/dependências/artefatos; o limiar de
  severidade é aplicado na CLI com `-lll`, porque o YAML não expressa limiar).
- `requirements-dev.txt`: `pip-audit==2.10.1` e `bandit==1.9.4` pinados.
- `.github/workflows/ci.yml`: novo job `Security (pip-audit + bandit)`.
  - `pip-audit -r requirements.txt` reprova qualquer vulnerabilidade;
  - `bandit -c bandit.yml -r app.py nucleo modelos servicos rotas -lll`
    reprova apenas severidade ALTA.
- B608: 117 ocorrências MEDIUM no scan local, **nenhuma silenciada** (0 `# nosec`).
  O portão HIGH não as reprova, conforme decidido.

Saídas locais (2026-12-03):

| Comando | Resultado |
|---|---|
| `python -m bandit -c bandit.yml -r app.py nucleo modelos servicos rotas -lll -f txt` | `No issues identified`; High severity 0; exit 0 |
| `python -m pip_audit -r requirements.txt --progress-spinner off` | `No known vulnerabilities found`; exit 0 |
| Probe sintético B701 (`jinja2 autoescape=False`, HIGH) com `-lll` | exit 1 (portão reprova) |
| Mesmo probe com `--exit-zero` | exit 0 |

## S-03 — bind padrão `127.0.0.1`

**Antes** (`app.py:1342` e `app.py:1374`):

```python
os.getenv("FOLHA_PONTO_HOST", "0.0.0.0").strip() or "0.0.0.0"
```

**Depois**: `os.getenv("FOLHA_PONTO_HOST", "127.0.0.1").strip() or "127.0.0.1"`
(nos dois caminhos: HTTPS/Flask e Waitress produção).

Dependentes mapeados e ajustados para bind externo explícito:

- `Dockerfile` (ENV `FOLHA_PONTO_HOST=0.0.0.0`);
- `docker-compose.yml` (environment `FOLHA_PONTO_HOST=0.0.0.0`);
- `k8s/deployment.yaml` (env `FOLHA_PONTO_HOST=0.0.0.0`);
- `scripts/linux/folha-ponto.service.template:16` já declarava `0.0.0.0`;
- `deploy/oracle/env.production.example:6` e `provision-agent.py:161` já usavam
  `127.0.0.1` (provisioner local);
- `.env.example` já era `127.0.0.1` e recebeu comentário sobre LAN;
- `docs/CONTAINERIZACAO.md` e `docs/MIGRACAO_LINUX.md` documentam o novo padrão.

Windows: `scripts/windows/windows_service.py` não fixa o host; ele carrega o
`.env` via `load_local_env`. O `.env` de produção referencia
`FOLHA_PONTO_HOST=0.0.0.0` (CHANGELOG), portanto o serviço mantém o acesso LAN.
Sem `.env`/sem valor explícito, o serviço passa a ser local-only — comportamento
intencional e documentado. O `.env` real **não** foi aberto.

Testes novos (`tests/test_s03_bind_default_20261203.py`, 7 casos):

- Waitress sem host → `127.0.0.1`; com host → valor explícito soberano;
- caminho HTTPS sem host → `127.0.0.1`; com host → valor explícito;
- Dockerfile/compose/K8s declaram `0.0.0.0` explícito;
- `.env.example` documenta `127.0.0.1` + instrução de LAN;
- serviço Windows não fixa host no código.

Resultado: `16 passed` (`test_s03_bind_default_20261203.py` + `test_app_main_dispatch.py`).

## Estática

- `ruff check` nos arquivos alterados: `All checks passed!`
- `compileall -q` nos arquivos alterados: exit 0.

## Pendências / observações

- `README.md` e `docs/DOCUMENTACAO_GERAL.md` já tinham alterações não commitadas
  anteriores a este pedido; **não foram tocados** para não misturar escopo.
- O `.env` de produção não foi lido (regra do projeto). A afirmação de que ele
  contém `FOLHA_PONTO_HOST=0.0.0.0` vem do CHANGELOG, não de leitura direta.
- B608 permanece MEDIUM e visível; não houve silenciamento em massa.
