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

A suíte roda exclusivamente no Kaggle privado. Use a CLI autenticada ou o MCP
oficial no VS Code. Confira as [regras de testes e limpeza](AGENTS.md) antes de
enviar o código. Use bancos sintéticos e desative o acesso à internet no notebook.

Para testes faciais, confira as somas SHA-256 dos modelos ONNX no [fluxo de CI](.github/workflows/ci.yml).
Ao terminar, registre o resultado, exclua o notebook e os dados temporários do
Kaggle e limpe a subpasta da tarefa em `D:\temp`.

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

- Versão: arquivo `VERSION` (3.3.9)

[Regras para agentes](AGENTS.md) · [Histórico de versões](CHANGELOG.md) · [Arquivo de novembro](docs/arquivo/2026-11/)

Consulte a [política de segurança](SECURITY.md) antes de trabalhar com dados de uma empresa.
