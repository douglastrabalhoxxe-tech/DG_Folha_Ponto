# Versionamento automático por PR — login, /health e imagens Kiri/k8s (2026-12-13)

## Diagnóstico de 2026-12-13 (antes desta mudança)

- **PR 169 aberta e NÃO mergeada**: head `feat/facial-online-portal-offline-kiosk` @
  `c85dbb164`, base `main` @ `02609ab`. Remoto: `main` == `teste` == `02609ab`.
- Portas 5001/5002 servidas pelo **Kiri**: containers `kiri_folha-ponto`
  (`folha-ponto:kiri-latest`, build de `D:\DG_Folha_Ponto`) e
  `kiri_folha-ponto-tenants` (`folha-ponto-tenants:kiri-latest`, build de
  `D:\DG_Folha_Ponto_dev` + `Dockerfile.kiri`). Serviços Windows parados.
- **A 5002 NÃO estava com a PR 169**: sha1 dos arquivos alterados pela PR dentro
  dos containers não bate com `c85dbb1` nem com `02609ab` (as imagens foram
  buildadas do *working tree*, não de um commit limpo).
- **Por que o login travava em `v3.3.1` sem commit**: `.dockerignore` exclui
  `.git/`, então dentro do container `_read_git_commit_short()` retornava "" e
  o rodapé mostrava só a versão do arquivo `VERSION` (nunca bumpado).

## Novo fluxo (a partir desta PR)

1. **Toda PR aberta/atualizada em `main` ou `teste`** dispara
   `.github/workflows/version-bump.yml`, que roda `scripts/bump_version.py --pr N`
   e commita no próprio branch do PR: `VERSION` sobe (patch), e `CHANGELOG.md`,
   `README.md` e `k8s/deployment.yaml` (label `app.kubernetes.io/version` +
   imagem `folha-ponto:vX.Y.Z`) são sincronizados. Idempotente por nº da PR.
   Ao mergear, `main` e `teste` já carregam a nova versão.
2. **Login mostra `vX.Y.Z · branch · commit`** (`templates/login.html` +
   `nucleo/build_info.py`). Em checkout local lê `.git` (inclusive worktree,
   onde `.git` é arquivo `gitdir:`); no container lê `.build_info.json` gravado
   no build da imagem.
3. **`GET /api/v1/system/health`** agora devolve `version`, `commit`, `branch`
   além de `status` — compare as duas portas na hora:
   - `http://127.0.0.1:5001/api/v1/system/health` (DG Projetos, produção)
   - `http://127.0.0.1:5002/api/v1/system/health` (empresa Teste)
   Se `commit`/`branch` forem iguais, o que você testou na 5002 já está na 5001.
4. **Build da imagem (Docker/Kiri/k8s)** passa a embutir build info:
   `Dockerfile` aceita `ARG APP_VERSION/GIT_COMMIT/APP_BRANCH`, grava
   `/app/.build_info.json` (version vem do `VERSION` do contexto se o arg
   estiver vazio) e expõe `LABEL org.opencontainers.image.*`.

   Build manual no Kiri (faça a partir de um checkout LIMPO no commit desejado,
   nunca de working tree sujo):

   ```powershell
   # produção (5001)
   Set-Location D:\DG_Folha_Ponto
   git fetch origin; git checkout main; git pull --ff-only
   $env:GIT_COMMIT = (git rev-parse --short HEAD)
   $env:APP_BRANCH = (git branch --show-current)
   docker --context kiri compose -f docker-compose.kiri.yml build --no-cache
   docker --context kiri compose -f docker-compose.kiri.yml up -d

   # teste (5002) — análogo em D:\DG_Folha_Ponto_tenants com branch teste
   # (adicione os mesmos build args no Dockerfile.kiri de D:\DG_Folha_Ponto_dev)
   ```

   No k8s, a imagem já é versionada: `k8s/deployment.yaml` usa
   `folha-ponto:vX.Y.Z` (atualizado pelo bump).

## Regras que continuam valendo

- Nada entra em `main` (5001) sem teste aprovado na 5002 (ver
  `docs/SEPARACAO_PROD_TESTE_2026-12-10.md`).
- Nunca buildar/deployar a 5001 a partir de working tree sujo — o build info
  (commit/branch) passa a ser a prova visível disso no login e no /health.
- Sem push direto em `main`, sem force-push; PRs e merges apenas.
