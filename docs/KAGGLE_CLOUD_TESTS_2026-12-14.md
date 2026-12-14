# Testes na nuvem com Kaggle — DG Folha Ponto (2026-12-14)

Objetivo: executar no Kaggle **toda** a bateria que hoje roda localmente/CI,
sem ocupar disco/CPU do PC e sem enviar dados reais ou segredos.

## Estado consolidado

| Item | Estado | Evidência |
|---|---|---|
| Kaggle CLI | ✅ Instalado e autenticado | `kaggle 2.2.5`; `kaggle config view` → `username: douglasgonzaga`, `auth_method: ACCESS_TOKEN` |
| Credencial local | ✅ Configurada fora do repo | `%USERPROFILE%\.kaggle\access_token` + variável de usuário `KAGGLE_API_TOKEN` |
| MCP do Kaggle no OpenCode | ✅ Conectado no escopo global | `C:\Users\Douglas-Casa\.config\opencode\opencode.json` → endpoint `https://www.kaggle.com/mcp`, `oauth: false`, header `Authorization: Bearer {env:KAGGLE_API_TOKEN}`; `opencode mcp list` → `✓ kaggle connected`; ferramenta real `get_user_profile` respondeu ao usuário `douglasgonzaga` |
| Dataset privado | ✅ Criado | `https://www.kaggle.com/datasets/douglasgonzaga/dg-folha-ponto-src` |
| Kernel privado | ✅ Publicado e disparado | `https://www.kaggle.com/code/douglasgonzaga/dg-folha-ponto-tests` |
| Pacote de código | ✅ Verificado | 1.207 arquivos, 56,0 MiB; nenhum `.env`, banco, backup, `dados/`, `runtime/`, chave ou token no zip |
| Metadata JSON | ✅ Corrigido | gravado via Python com `encoding="utf-8"` (sem BOM — o Kaggle rejeitava BOM) |
| Execução completa da bateria | 🔄 Em andamento no kernel (v2) | v1 falhou no `venv` do Python 3.13 do Kaggle; v2 usa Python 3.12.16 portátil pinado do CI. Acompanhamento em `%TEMP%\dgfp-kaggle\artifacts` |

> O token **não** está versionado. Se ele foi colado no chat, revogue/rotacione em
> <https://www.kaggle.com/settings> e atualize a variável de usuário e o arquivo
> `access_token`.

Commit desta entrega: `335f028` — branch
`feat/kaggle-cloud-tests-20261214` — PR
[#173](https://github.com/douglastrabalhoxxe-tech/DG_Folha_Ponto/pull/173).

## O que o kernel executa

Ordem e portões espelham `.github/workflows/ci.yml`:

1. baixa e verifica o **Python 3.12.16 portátil** usado no CI
   (`ed82eead6b80ced86c75b6c7ecaa204e2dc4cb5b780eea0475f68414595afe55`,
   build `python-build-standalone`), instala
   `requirements.txt` + `requirements-dev.txt` nesse interpretador e roda
   `pip check`. Não usa o `venv` do Python 3.13 do Kaggle: o `ensurepip` dessa
   imagem falha com `returned non-zero exit status 1`;
2. baixa os dois modelos ONNX do OpenCV Zoo nos commits fixados e valida
   SHA-256:
   - YuNet: `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`
   - SFace: `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79`
3. `ruff check app.py nucleo modelos servicos rotas tests`;
4. `python -m compileall -q app.py nucleo modelos servicos rotas tests`;
5. `pip-audit -r requirements.txt --progress-spinner off`;
6. `bandit -c bandit.yml -r app.py nucleo modelos servicos rotas -lll`;
7. garante Node 22 (instala localmente se ausente) e roda
   `npm ci` + `npm run lint:js:errors`;
8. `pytest` completo, sequencial (canonical), com as mesmas envs sintéticas do
   CI, `--cov` em `app/nucleo/servicos/modelos/rotas`, `--cov-branch`,
   `--junitxml`, `coverage.json` e `--durations=30`;
9. portão de cobertura: exige **0 linhas e 0 branches faltando**.

Nenhum teste é pulado, ignorado ou afrouxado. Não há mock de regra de negócio.

## Comandos (somente PowerShell)

Configuração inicial (já executada nesta máquina):

```powershell
python -m pip install --user kaggle --upgrade
$env:KAGGLE_API_TOKEN = "TOKEN_AQUI"
[System.Environment]::SetEnvironmentVariable('KAGGLE_API_TOKEN','TOKEN_AQUI','User')
# credencial também em: %USERPROFILE%\.kaggle\access_token
opencode mcp add kaggle --global --url https://www.kaggle.com/mcp --header 'Authorization=Bearer {env:KAGGLE_API_TOKEN}'
opencode mcp list
```

> O arquivo global de configuração usa `oauth: false` porque o Kaggle aceita o
> token por header. Não é necessário fluxo OAuth interativo.

Publicar código e disparar execução:

```powershell
python scripts/kaggle/push_cloud_tests.py
```

Acompanhar/baixar artefatos sem reenviar nada:

```powershell
python scripts/kaggle/push_cloud_tests.py --no-push --timeout 21600 --poll-interval 60
```

Apenas preparar o zip local (dry run, sem publicar):

```powershell
python scripts/kaggle/push_cloud_tests.py --no-push --no-wait
```

Opções úteis: `--skip-dataset-push` (reaproveita versão atual do dataset),
`--skip-kernel-push` (só prepara/acompanha), `--no-wait` (publica e sai).

## Arquivos versionados

- `scripts/kaggle/push_cloud_tests.py` — empacota, publica dataset/kernel,
  acompanha status e baixa artefatos.
- `scripts/kaggle/kaggle_runner.py` — copiado para o kernel como
  `run_all_tests.py`; executa a bateria completa.

## Artefatos

Após a conclusão, em `%TEMP%\dgfp-kaggle\artifacts`:

- `summary.json` — `all_ok`, `failed_steps`, duração e resultado por etapa;
- `pytest.xml` — JUnit da suíte completa;
- `coverage.json` — cobertura com linhas/branches;
- `logs/*.log` — log de cada etapa;
- saída do kernel também disponível na aba **Output** do link acima.

## Segurança e limites

- Nunca enviados: `.env*`, `config.ini`, bancos (`*.db*`), `dados/`, `runtime/`,
  `.venv/`, `.ci-venv/`, `node_modules/`, `.git/`, logs, caches,
  `.opencode/safety/`, credenciais e chaves.
- Ambiente Kaggle é Linux efêmero: não há serviços Windows, dados operacionais
  nem fotos pessoais. A suíte é sintética por construção.
- Internet do kernel precisa permanecer habilitada para deps e modelos ONNX.
- Limites típicos do Kaggle (tempo/memória) são maiores que a execução local
  conhecida; se o kernel exceder, o `summary.json` identifica a etapa.

## Diagnóstico da execução v1 (2026-12-14)

O primeiro kernel terminou em `ERROR` antes de instalar dependências. O log
baixado (`artifacts/logs/venv.log`) mostra:

```text
$ /usr/bin/python3 -m venv /kaggle/working/venv
Error: Command '['/kaggle/working/venv/bin/python3', '-m', 'ensurepip',
'--upgrade', '--default-pip']' returned non-zero exit status 1.
```

O Python do kernel é **3.13.18** e o `ensurepip` da imagem não funciona. A
correção foi tornar o runner independente do `venv` do Kaggle e usar o mesmo
runtime pinado do CI: Python **3.12.16** portátil, com download e SHA-256
verificados. A v2 do kernel foi publicada com essa correção.

## Implementado ≠ inspecionado ≠ testado

- **Implementado**: scripts versionados, metadata sem BOM, runner com portões
  idênticos ao CI, MCP global com header sem segredo inline.
- **Inspecionado**: zip sem segredos/dados; metadata válida; `ruff`/`compileall`
  dos novos scripts limpos; CLI autenticada; servidor MCP conectado.
- **Testado**: dry run de empacotamento, criação do dataset, publicação do
  kernel e chamada real ao MCP (`get_user_profile`). O resultado da suíte dentro
  do kernel será registrado neste documento quando o acompanhamento terminar.

### Nota sobre autenticação do MCP no processo atual

A variável de usuário `KAGGLE_API_TOKEN` está configurada, mas o processo do
OpenCode em execução foi iniciado antes dela e ficou sem o valor no ambiente.
O servidor MCP aparece como `connected`, porém chamadas privadas (por exemplo,
status de notebook) retornam `Unauthenticated`; ferramentas públicas ainda
respondem. Para carregar o token no MCP **sem OAuth**, reinicie o OpenCode
depois que `KAGGLE_API_TOKEN` estiver no ambiente do processo. O token continua
fora do repositório.
