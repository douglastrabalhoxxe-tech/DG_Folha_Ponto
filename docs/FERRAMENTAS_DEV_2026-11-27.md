# Ferramentas de desenvolvimento — 2026-11-27

## Objetivo

Instalar e configurar as ferramentas de validação solicitadas, sem alterar regras
de negócio, dados operacionais, cobertura de testes, deploy ou serviços.

## Ambiente instalado

| Ferramenta | Versão | Origem |
|---|---:|---|
| Python | 3.12.10 | winget `Python.Python.3.12` |
| Node.js | 26.13.1 | winget `OpenJS.NodeJS.LTS` |
| npm | 11.20.0 | incluído no Node.js |
| PowerShell 7 | 7.7.0 | winget `Microsoft.PowerShell` |
| Java (Temurin) | 21.0.13.1 | winget `EclipseAdoptium.Temurin.21.JDK` |
| SQLite CLI | 3.54.1 | winget `SQLite.SQLite` |
| Gradle | 8.11.1 | wrapper dos projetos Android (checksum validado) |
| Pyright | 1.1.414 | `.venv` (`requirements-dev.txt`) |
| Bandit | 1.9.4 | `.venv` (`requirements-dev.txt`) |
| pip-audit | 2.10.1 | `.venv` (`requirements-dev.txt`) |
| ESLint | 10.16.0 | `package.json` (`devDependencies`) |
| PSScriptAnalyzer | 1.25.0 | módulo `CurrentUser` do PowerShell 7 |
| OpenCode Dynamic Context Pruning | instalado globalmente | `opencode plugin add @tarquinen/opencode-dcp@latest` |

## Configuração criada/alterada

- `requirements-dev.txt`: adicionados `pyright==1.1.414`, `bandit==1.9.4`,
  `pip-audit==2.10.1`.
- `pyrightconfig.json`: `pythonVersion` alterado de `3.14` para `3.12`, alinhado
  ao Python instalado e ao CI (Python 3.12).
- `bandit.yml`: escopo de análise e exclusão apenas de diretórios gerados/vendor.
- `PSScriptAnalyzerSettings.psd1`: nenhuma regra excluída.
- `eslint.config.mjs`: configuração flat para `static/**/*.js`, com globals de
  navegador/service worker e convenção de prefixo `_` para variáveis não usadas.
- `package.json` e `package-lock.json`: scripts `npm run lint` e
  `npm run lint:fix`.
- `scripts/dev/verify-dev-tools.ps1`: verificação somente leitura das ferramentas.
- `scripts/dev/lint-all.ps1`: execução sequencial das validações estáticas.
- `AGENTS.md`: comandos oficiais atualizados.
- `android/folha-ponto-apk/gradle/wrapper/gradle-wrapper.properties`: corrigida a
  URL de distribuição de `gradle-9.7.1` para `gradle-8.11.1`, mantendo o hash
  já pinado (`f397b287023acdba1e9f6fc5ea72d22dd63669d59ed4a289a29b1a76eee151c6`).
  O hash baixado de `gradle-9.7.1-bin.zip` é
  `acd53f1edaf02f1a8ff99879f8a34b302661a057d9b063ae9e35b552f804d20a`; a
  correção alinha o primeiro módulo Android ao módulo terminal e ao Gradle já
  usado por ele.

## Backups

Cópias somente de código/configuração sem segredos foram salvas em
`.opencode/safety/dev-tools-20261127/`, com manifesto SHA-256. Nenhum segredo,
banco, backup operacional, foto ou chaveiro foi copiado.

## Baseline inicial (2026-11-27)

- Ruff: 5 erros preexistentes em `tests/test_cob_ponto_notif_jobs.py`
  (`I001`, `F823`, `E731`).
- Pyright (modo strict): 419 erros e 1 aviso.
- Bandit: 180 achados — 54 baixo, 125 médio, 1 alto; 48 de alta confiança.
- ESLint: 149 erros (após honrar prefixo `_` em parâmetros, variáveis e erros
  capturados).
- PSScriptAnalyzer: 113 diagnósticos, principalmente `PSAvoidUsingWriteHost` (82).
- pip-audit: nenhuma vulnerabilidade conhecida.
- Gradle wrapper: ambos os projetos Android respondem `Gradle 8.11.1`.

## Comandos oficiais

```powershell
# Verificacao de versoes (somente leitura)
pwsh -NoProfile -File scripts/dev/verify-dev-tools.ps1

# Validacao estatica sequencial
pwsh -NoProfile -File scripts/dev/lint-all.ps1

# Comandos individuais
.venv\Scripts\python -m ruff check app.py nucleo modelos servicos rotas tests
.venv\Scripts\python -m pyright
.venv\Scripts\python -m bandit -c bandit.yml -r app.py nucleo modelos servicos rotas scripts
.venv\Scripts\python -m pip_audit -r requirements.txt -r requirements-dev.txt
npm run lint
```

## Limites e ressalvas

- Este lote não executa pytest nem altera cobertura.
- O baseline do Pyright e do Bandit não foi zerado; os achados permanecem para
  tratamento futuro, sem supressão global.
- O PSScriptAnalyzer não teve regras excluídas; os avisos existentes são reais.
- A instalação do plugin OpenCode Dynamic Context Pruning é global ao OpenCode e
  não altera este repositório.
- Nenhum dado real, foto pessoal, credencial ou serviço operacional foi usado.
```