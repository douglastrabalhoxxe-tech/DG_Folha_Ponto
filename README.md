# DG Folha Ponto

Sistema de registro de jornada e gestão de ponto. O funcionário registra horários
no terminal ou no portal e consulta seus documentos. A equipe de gestão acompanha
marcações, trata justificativas, confere o banco de horas e fecha o período.

## Por onde começar

| Preciso de… | Consulte |
| --- | --- |
| Usar o portal ou o painel de gestão | [Manual do usuário](docs/MANUAL_USUARIO_FOLHA_PONTO.html) |
| Preparar o terminal Android | [Modo quiosque](docs/PROCEDIMENTO_MODO_QUIOSQUE_TERMINAL.md) e [atualização e reversão do APK](docs/PROCEDIMENTO_ATUALIZACAO_ROLLBACK_APK.md) |
| Integrar outro sistema | [Catálogo da API v1](docs/API_CATALOGO_ATUAL.md) |
| Entender a arquitetura | [Documentação geral](docs/DOCUMENTACAO_GERAL.md) |

Para visualizar o manual com as imagens, abra o HTML localmente e mantenha a
pasta `docs/manual_usuario_assets/` ao lado dele.

## Desenvolvimento e testes

Use uma cópia de trabalho separada, criada a partir de `teste`. Para consultar o
serviço da empresa Teste, confirme a porta **5002**, o diretório
`FOLHA_PONTO_HOME` e o banco da empresa. A produção (`main`, porta **5001**)
exige autorização explícita prévia para qualquer acesso ou intervenção.

Na raiz da cópia de desenvolvimento, use Python 3.12 e PowerShell. Estes comandos
preparam o ambiente e executam um teste de isolamento do SQLite com dados
sintéticos. Não é necessário iniciar o servidor nem copiar dados de uma empresa.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
$env:FOLHA_PONTO_DISABLE_REDIS = "1"
.\.venv\Scripts\python.exe -m pytest -q -n 0 tests/test_sqlite_isolation.py
```

No Linux, use `python3.12 -m venv .venv`, execute os módulos com
`.venv/bin/python` e defina `export FOLHA_PONTO_DISABLE_REDIS=1` antes dos testes.
O [script de preparação](scripts/linux/setup_developer.sh) automatiza a configuração local.

Para verificar o código e executar a suíte completa, use o mesmo ambiente.
Os testes faciais dependem dos modelos ONNX. Consulte o [fluxo de CI](.github/workflows/ci.yml)
para obter os arquivos e verificar as somas SHA-256.

```powershell
.\.venv\Scripts\python.exe -m ruff check app.py nucleo modelos servicos rotas tests
.\.venv\Scripts\python.exe -m pytest -q
```

## Onde encontrar o código

- [app.py](app.py) inicializa o Flask. [rotas](rotas/) recebe as requisições da interface e da API.
- [servicos](servicos/) reúne as regras da jornada, fechamento, relatórios e backups.
- [modelos](modelos/) acessa os dados. [nucleo](nucleo/) concentra autenticação, banco e migrações.
- [templates](templates/) e [static](static/) formam a interface web. [android](android/) contém os aplicativos.
- [tests](tests/) reúne os testes e as [proteções de isolamento](tests/conftest.py).

## Operação e recuperação

Consulte os exemplos de [ambiente](.env.example) e [configuração](config.ini.example).
Mantenha configurações privadas, bancos, documentos, fotos, biometria e chaves fora
do Git e de serviços externos de teste. Veja [proteção de segredos](docs/SEGURANCA_SEGREDOS.md).

- **Windows** — [instalador do serviço](scripts/windows/instalar_servico_windows.ps1). O painel local `dist\FolhaPontoTray.exe` gerencia os serviços.
- **Linux** — [migração e instalação](docs/MIGRACAO_LINUX.md) e [controle do serviço](scripts/linux/folha_ponto_ctl.py). Confira se a unidade do systemd pertence ao usuário ou ao sistema.
- **Backup** — o [serviço automático](servicos/backup_service.py) gera cópias cifradas do banco. O [backup completo](scripts/windows/backup_sistema.ps1) usa `FOLHA_PONTO_FULL_BACKUP_KEY`. Guarde a chave separada do pacote e valide a [restauração](scripts/full_backup_package.py) em um diretório novo e isolado.

## Referências

- Versão: arquivo `VERSION` (3.3.4)

[Regras para agentes](AGENTS.md) · [Histórico de versões](CHANGELOG.md) · [Arquivo de novembro](docs/arquivo/2026-11/)

Consulte a [política de segurança](SECURITY.md) antes de trabalhar com dados de uma empresa.
