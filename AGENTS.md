# DG Folha Ponto — instruções para agentes

## Ambientes e dados

- **Produção — `main`, porta 5001.** Nunca acesse, altere ou reinicie a instância sem aprovação explícita prévia do usuário. A autorização para testes não inclui produção.
- **Empresa Teste — `teste`, porta 5002.** Direcione as verificações locais do serviço exclusivamente a essa instância. Confirme a porta, a pasta da empresa (`FOLHA_PONTO_HOME`) e o banco antes de acessar o serviço. O usuário autoriza reiniciar apenas o serviço da empresa Teste quando necessário. Confirme a identidade do serviço antes e verifique a saúde da 5002 após o reinício. Nunca reinicie um serviço compartilhado com produção.
- Prefira dados sintéticos e bancos temporários. A autorização para consultar dados reais na 5002 não permite alterá-los ou exportá-los. Nunca envie dados reais, credenciais ou fotos pessoais ao Kaggle, ao Git ou a relatórios.
- Trate deploy, alterações de infraestrutura, permissões, segredos e dados operacionais como etapas separadas, sujeitas a autorização específica. Só altere Android/TWA quando estiver no escopo solicitado.

## Fluxo de trabalho

1. Consulte o [registro de tarefas](docs/RASTREAMENTO_TAREFAS_2026-12-03.md) antes de começar para evitar retrabalho. Confirme a branch, a pasta de trabalho e as alterações locais com `git status -sb`.
2. Trabalhe em uma tarefa por vez. Para a empresa Teste, crie uma branch a partir de `teste` e direcione o PR a `teste`. Preserve alterações de terceiros em uma cópia de trabalho separada.
3. Antes de qualquer limpeza, reescrita de histórico, `rebase`, `reset` ou troca que sobrescreva arquivos, execute `git status --short`. Salve as alterações da tarefa em commit e publique a branch antes de prosseguir. Não opere sobre uma árvore suja. São proibidos push forçado e `git reset --hard`.
4. A cada pedido com alterações, revise o diff, adicione apenas os arquivos da tarefa, faça commit e push e abra ou atualize o PR. Registre o commit e o PR em `CHANGELOG.md` e no registro de tarefas. Publique também esses registros antes de iniciar a suíte global ou reescrever o histórico.
5. Informe o que foi inspecionado, alterado e efetivamente testado, com evidências e limitações. Mantenha relatórios, resultados e pendências fora deste arquivo.

## Versão e publicação

Cada alteração integrada à main deve entregar uma nova versão. O fluxo .github/workflows/version-bump.yml incrementa o patch uma vez por PR para main ou teste. Antes do merge, compare com a base atualizada e confira o check bump, VERSION, CHANGELOG.md, README.md e k8s/deployment.yaml. Reserve o formato de título de versão com número de PR no changelog ao script. Se o Actions estiver indisponível, use python scripts/bump_version.py --part patch --pr N --title "Título do PR" na branch sincronizada e publique o resultado. Não replique uma versão já integrada.

## Kaggle

Use notebooks privados com internet desativada e dados sintéticos para testes independentes. No VS Code, use o MCP oficial https://www.kaggle.com/mcp com autenticação protegida. A CLI oficial autenticada também permite executar e consultar os testes. Não coloque tokens no repositório. Confira a versão e a saída da execução antes de relatar aprovação. Separe o resultado do Kaggle das verificações locais da 5002.

## Validação

- Investigue e corrija toda falha encontrada, inclusive as preexistentes. Reproduza o erro, confirme o contrato e repita o teste afetado e o conjunto relacionado após a correção. Não pule testes, mascare erros ou enfraqueça asserções. Se houver bloqueio externo, registre a causa e mantenha a validação pendente.
- Ao consolidar testes redundantes, compare linhas e ramos executados antes e depois. Preserve a independência dos cenários e só retire casos se a cobertura dos arquivos afetados permanecer igual.

- Execute testes somente com autorização explícita, respeitando o escopo já autorizado. Para pytest, use o ambiente virtual, o isolamento de `tests/conftest.py` e `FOLHA_PONTO_DISABLE_REDIS=1`. Não reutilize bancos operacionais nem contorne a proteção do SQLite.
- Comece pelos testes afetados com `python -m pytest -q tests/arquivo.py`, substituindo o caminho pelo arquivo real. Para a suíte completa, use `python -m pytest -q`.
- Na raiz do projeto, valide o escopo Python com `python -m ruff check app.py nucleo modelos servicos rotas tests`, `python -m compileall -q app.py nucleo modelos servicos rotas tests` e `python -m pip check`.
- Respeite a configuração de `pyproject.toml` e o portão de cobertura da CI. Não aumente exclusões nem adicione pragmas para esconder lacunas de cobertura. Diferencie resultados parciais dos globais.

## Terminal e portabilidade

- Identifique o sistema e o shell antes de executar comandos. No Windows, use PowerShell e seus comandos nativos. Não cole sintaxe Bash no PowerShell. Se o Git estiver fora do PATH, use `& 'C:\Program Files\Git\bin\git.exe'`.
- Prefira APIs portáveis de arquivos e caminhos. Evite dependências de shell na lógica da aplicação. Em caso de erro, verifique a causa, adapte o comando e confira o resultado antes de continuar.

## Agentes do OpenCode

Se um agente falhar por cota, limite ou modelo indisponível, consulte `opencode.models` apenas nos provedores `opencode` e `nvidia`. Repita a tarefa com o mesmo prompt em outro modelo com `cost.input == 0` e `cost.output == 0`. Registre o bloqueio e a substituição em `.opencode/ownership.json` e no registro de tarefas. Se as opções gratuitas se esgotarem, o coordenador assume a tarefa diretamente.
