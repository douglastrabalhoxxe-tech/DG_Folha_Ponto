# CI no runner self-hosted — diagnóstico e setup (2026-12-05)

## Sintoma

Todos os runs `push`/`pull_request` do workflow `CI` falhavam em 2–3s com
`runner_id=0`, 0 steps e sem log (logs 404). Runs `dynamic` (dependabot,
`ubuntu-latest`) continuavam verdes.

## Causa raiz (duas, somadas)

1. **Quota de hosted runners esgotada** no repo privado (plano free):
   `runs-on: ubuntu-latest` também falhava com `runner_id=0` em 05/12.
   Último run verde em hosted: 44312040869 (18/11). Runs de 01/12 ainda
   pegavam hosted (ex.: 46712646549, runner 1000000761); de ~04/12 em diante,
   nenhum.
2. **Label em string única não casa com runner self-hosted**: o repo já tinha
   um runner self-hosted registrado (`ubuntu-dg-folha-ponto`, id 21, offline)
   com label custom `ubuntu-24.04`, e o `ci.yml` usava `runs-on: ubuntu-24.04`
   (string). Prova empírica com workflow de teste (run 47530785863,
   branch temporária apagada depois):
   - `runs-on: [self-hosted, Linux, X64, ubuntu-24.04]` → **success**, runner 22
   - `runs-on: self-hosted` → **success**, runner 22
   - `runs-on: ubuntu-24.04` (string) → failure, runner=0, 0 steps
   - `runs-on: ubuntu-latest` → failure, runner=0, 0 steps (quota hosted)

## Correções aplicadas (PR #123, branch `fix/ci-runs-on-self-hosted-array-20261205`)

1. `ci.yml`: os 4 jobs passaram para
   `runs-on: [self-hosted, Linux, X64, ubuntu-24.04]` (forma de array — a
   string única não despachava para o self-hosted).
2. `ci.yml`: fallback de Python — no WSL Ubuntu 26.04 o `actions/setup-python`
   baixa o build `linux-26.04`, que exige ISA ausente na VM e falha com
   `CPU ISA level is lower than required` (exit 127). O passo original fica
   com `continue-on-error: true` e, se falhar, um passo baixa o build portátil
   `python-3.12.16-linux-24.04-x64.tar.gz` do `actions/python-versions`
   (tag `3.12.16-40260402378`), testado manualmente no runner (funciona com
   `LD_LIBRARY_PATH=<prefix>/lib` e symlink `python -> python3`).

## Runner self-hosted ativo

- **Nome/id**: `ubuntu-dg-folha-ponto-wsl` (id 22), status **online**,
  labels `self-hosted, Linux, X64, ubuntu-24.04`.
- **Onde roda**: WSL distro `Ubuntu` (Ubuntu 26.04.1 LTS) nesta máquina Windows.
- **Versão do runner**: 2.338.2 (mais recente em 05/12/2026).
- **Instalação**: `~/actions-runner` (tar oficial linux-x64), registrado no
  repo via token de registro (endpoint `actions/runners/registration-token`;
  o novo `register-token` retorna 404 com o token atual — escopos
  `gist, repo, workflow`). Token de registro expira em 1h — só necessário
  para (re)registrar.
- **Dependência extra**: o runner precisa de `libicu`; sem sudo interativo na
  distro, foi feito `apt-get download libicu78` + `dpkg -x` em
  `~/icu-root/usr/lib/x86_64-linux-gnu` com symlinks `libicu*.so`, e
  `LD_LIBRARY_PATH` apontando para lá (ver `~/actions-runner/start-runner.sh`).
- **Start**: `~/actions-runner/start-runner.sh` (setsid/nohup sobre
  `./run.sh`).
- **Persistência após reboot/logon**:
  - linger da distro `Ubuntu` ligado via registro
    (`HKCU:\...\Lxss\{2b9d082b-...}\Linger = 1`; `wsl --manage --set-linger`
    não existe nesta build do wsl.exe);
  - tarefa agendada Windows `DG-FolhaPonto-ActionsRunner` (ONLOGON) que roda
    `C:\Users\Douglas-Casa\actions-runner-wsl.bat` →
    `wsl -d Ubuntu -e sh -c "... pgrep Runner.Listener || exec ./run.sh"`
    (idempotente; a sessão aberta também mantém a distro viva).

## Verificação

- PR #123: 4 jobs despacham para o runner 22 (`runner_id=22`) e executam
  steps reais (ESLint já passou; lint/security/pytest eram falha de
  setup-python, corrigida pelo fallback).
- Após merge na `main`, o run de push na `main` deve ficar verde.

## Limites conhecidos

- A máquina tem ~8 GB de RAM; o WSL usa o default (~4 GB). A suíte é rodada
  em 3 lotes no workflow para não estourar memória (same reason dos lotes no
  hosted). Se houver OOM, ajustar `.wslconfig` (`[wsl2] memory=...`) e
  reiniciar o runner.
- Runner antigo id 21 (`ubuntu-dg-folha-ponto`) continua offline — pode ser
  removido via API quando conveniente (requer escopo admin no token).
