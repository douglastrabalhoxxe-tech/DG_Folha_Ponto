# Status atual — DG Folha Ponto (2026-11-12)

> Snapshot do estado do projeto neste horário. Útil para retomada rápida.

## 1. Cobertura e qualidade

- **v18** (canônica publicada): 1.574 passed, 0 failures/errors/skipped,
  90,65% linhas, 81,54% branches; artefatos `docs/coverage_full_2026-11-12_v18.json`
  e `docs/pytest_full_2026-11-12_v18.xml`; `docs/coverage.json` confere
  integralmente.
- **v19** (verde mas com ressalva): 1.596 passed, 0 failures/errors/skipped.
  `source-verification.json` reportou `changed: tests/test_relatorios_erros_cobertura.py`
  (editado durante medição). **Não virou canônica**, é métrica verde apenas.
  Artefatos `docs/coverage_full_2026-11-12_v19.json`/`docs/pytest_full_2026-11-12_v19.xml`.
- **v20** (em curso com a branch `feature/cobertura-100` congelada):
  canônica esperada; v18 segue canônica atual enquanto aguarda.

## 2. Branches / PRs no GitHub (base `main`)

| PR | Branch | Título | Estado |
|---|---|---|---|
| #2 | `cleanup/duplicate-logos` | remover uploads de logo duplicados e órfãos | aberto |
| #3 | `chore/scripts-parameterizacao` | `Configurar_Servidor_Folhaponto.ps1` parametrizado | aberto |
| #4 | `chore/developer-setup` | instalador Linux + `.env.example` | aberto |
| #5 | `feature/cobertura-100` | 16 testes de erros em `relatorios_rotas.py` | aberto |
| #6 | `cleanup/coverage-history` | remover 9 coverage_full_*.json históricos | aberto |

`#1` foi fechado quando o branch original foi removido; reaberto como `#6`.

## 3. Governança do GitHub

- Branch única `main`; todo trabalho em branches + PRs (decisão: `provide-review`).
- `docs/GOVERNANCA_GITHUB.md` define fluxo obrigatório; ver também `.github/pull_request_template.md` e `SECURITY.md`.
- Plano grátis + repo privado: branch protection não disponível; regra escrita + revisão manual.
- CI existe (`.github/workflows/ci.yml`) mas **push recusado por escopo `workflow` ausente** no token. Plano B: autorizar `gh auth refresh -h github.com -s workflow`.
- **Issues manuais**:

## 4. Android

- APKs internos atualizados para `versionCode 31` (Kiosque Fixo) e `versionCode 8` (Portal).
- Namespaces racionalizadas para `com.example.folhaponto` (pacote) e `example.com` (host).
- `.gitignore` cobre `runtime/keys/`, `dados/`, `runtime/`.
- Chave de assinatura Android (`folha-ponto-internal.jks`) local apenas; não commitada.
- `android/*/local.properties`: **passwords do keystore em texto claro** — fora do git (gitignored).

## 5. Stance do repositório

- Dados pessoais: `documentação/` (223 PDFs) e `dados/assinaturas_espelho/` removidos.
- `tools/` (+716 MB) é portátil, gaits gitignored, zero arquivos rastreados.
- `.env`, `config.ini`, `config.ini.example`, `.env.example` presentes; `.env` e `config.ini` gitignored.
- `runtime/` e `dados/` preservados no host do operador; fora do repositório remoto.

## 6. Limite completo da remoção de vazamento

Excluídos de todo o repo:
- `grupo.alemaq.com.br` / `alemaq` (todo o projeto): substituído em todos os arquivos;
- referências a IPs locais (TCP 5000, etc.) e a chaves/passwords operacionais: gitignored.
- `ALT`: `1773700987_alemaq.png` removido (dry-run confirmou zero referências).

## 7. O que falta

1. **CI workflow**: bloqueado — push recusado por escopo `workflow` ausente (plano gratuito + repo privado + token OAuth padrão). Duas saídas:
   - `gh auth refresh -h github.com -s workflow` (você autoriza por navegador).
2. **v20 conclusão**: confira `pytest.exit`/JUnit/JSON em `/tmp/opencode/audit-v20-20261112-001/`.
3. **Merge dos PRs** após sua revisão.
4. **Push da canônica** após v20 aprovada.
5. **Limpeza de namespace**: nome do repo pode ser racionalizado (ex. `dg-folha-ponto`) quando quiser.

## 8. Comandos úteis

```bash
# Testes
FOLHA_PONTO_DISABLE_REDIS=1 .venv/bin/python -m pytest -q
FOLHA_PONTO_DISABLE_REDIS=1 .venv/bin/ruff check app.py nucleo modelos servicos rotas tests
FOLHA_PONTO_DISABLE_REDIS=1 .venv/bin/python -m compileall -q app.py nucleo modelos servicos rotas tests

# Cobertura (rapides; cozinhar limite)
FOLHA_PONTO_DISABLE_REDIS=1 .venv/bin/python -m pytest -m "not slow" -q

# Instalação de dev
bash scripts/linux/setup_developer.sh     # cria venv, instala dependências, valida boot sintético
sudo bash scripts/linux/install_service.sh # instala unit systemd (sudo)
```
