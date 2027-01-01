# DG Folha Ponto — instruções para agentes

## Gestão do GitHub

Leia este AGENTS.md antes de iniciar qualquer tarefa. O Codex é responsável pela gestão do repositório e decide a organização de branches, commits, PRs, issues e validações. Conduza as tarefas até a entrega e informe resultados e bloqueios. Use as ferramentas e os especialistas disponíveis. Quando faltar uma capacidade, procure uma integração ou skill adequada, instale-a quando autorizado ou crie um recurso reutilizável quando necessário.

Crie branches de trabalho a partir de teste e dirija os PRs a teste. Integre alterações validadas nessa branch dentro do escopo autorizado. A empresa Teste, na porta 5002, é o ambiente de validação. Qualquer envio, merge ou intervenção em main ou na produção da porta 5001 exige autorização explícita prévia do usuário.

## Ambientes e dados

- **Produção — `main`, porta 5001.** Nunca acesse, altere ou reinicie a instância sem aprovação explícita prévia do usuário. A autorização para testes não inclui produção.
- **Empresa Teste — `teste`, porta 5002.** Direcione as verificações locais do serviço exclusivamente a essa instância. Confirme a porta, a pasta da empresa (`FOLHA_PONTO_HOME`) e o banco antes de acessar o serviço. O usuário autoriza reiniciar apenas o serviço da empresa Teste quando necessário. Confirme a identidade do serviço antes e verifique a saúde da 5002 após o reinício. Nunca reinicie um serviço compartilhado com produção.
- Prefira dados sintéticos e bancos temporários. A autorização para consultar dados reais na 5002 não permite alterá-los ou exportá-los. O repositório é público: nunca comite dados reais, credenciais, chaves, fotos pessoais ou backups, nem os envie a relatórios ou serviços externos.
- Trate deploy, alterações de infraestrutura, permissões, segredos e dados operacionais como etapas separadas, sujeitas a autorização específica. Só altere Android/TWA quando estiver no escopo solicitado.

### Pastas locais e acesso

- Produção, desenvolvimento e Empresa Teste usam pastas diferentes. Descubra a pasta, a branch e a porta no próprio serviço antes de agir; não suponha o caminho.
- Não desenvolva na pasta da produção, não troque a branch dela sem autorização e preserve alterações que encontrar.
- Alterar a publicação na internet (`tailscale serve`, `funnel` ou outro túnel) exige autorização.
- O repositório é público: não escreva endereço do servidor, caminho de computador, nome de usuário ou onde ficam as cópias.

## Branches

- Só `main` (5001) e `teste` (5002) são permanentes. As demais são temporárias, criadas a partir de `teste` e apagadas depois do merge, após conferir que não têm trabalho pendente.
- Mudança só de documentação não precisa da conferência na `teste` nem da suíte completa. Use branch e PR; publicar direto na `main` ainda depende da autorização do usuário.

## LGPD

- Considere a LGPD em todo trabalho que toque dados de pessoas: colete o mínimo, limite quem vê, cifre o que for sensível, registre o acesso e defina quando descartar. Veja [Privacidade](docs/PRIVACIDADE.md).
- Não declare o sistema totalmente conforme nem trate as minutas de `docs/juridico/` como aprovadas. A validação é da empresa e do advogado.
- Não publique falha de segurança aberta nem diga onde houve chave exposta.

## Regras do sistema que não podem ser quebradas

- **Meses finalizados não mudam.** PJ e horista não recebem adicional noturno. Veja [Regras de cálculo](docs/REGRAS_DE_CALCULO.md).
- Batida repetida da mesma pessoa em até 3 minutos é recusada em qualquer aparelho.
- O ponto facial usa uma só foto cadastrada, sem etapas extras no cadastro ou na batida.
- O Kiosque Fixo não pede obra nem local e tem um único acesso nativo às configurações, fora da área do relógio e da página.
- Atualizar as referências faciais sempre informa a quantidade ou o erro. Primeiro valida, grava e relê o pacote; o motor facial só é carregado na captura. Cada operação tem `operation_id`, e respostas atrasadas ou canceladas são ignoradas.
- O APK procura atualização sempre na origem pública fixa configurada na compilação, qualquer que seja o servidor escolhido para o ponto.
- Batida só conta como entregue com o recibo oficial: `status_aplicacao=aplicado`, `registro_ponto_id` e `campo_ponto`.
- A fila do quiosque é cifrada (AES-GCM v2), não repete evento (UUID) e nunca expira. Uma credencial nova só substitui a atual depois de migrar e conferir toda a fila.
- O token facial v2 do portal vale para a mesma batida, pessoa, aparelho e horário original, mesmo quando entregue depois.
- Aparelho com histórico protegido não pode ser excluído. Revogar bloqueia o uso novo e preserva as provas.
- O modo de demonstração fica separado dos dados reais e não deve ser removido sem pedido.
- O projeto separado de folha, cancelado em 30/10/2026, não deve ser retomado. A folha atual é o módulo descrito em [Folha CLT](docs/FOLHA_CLT.md), desligado até o contador aprovar.
- Regra legal, contábil ou fiscal precisa de fonte, vigência e validação humana. Não transmita eSocial, DCTFWeb ou FGTS Digital nem faça pagamentos sem autorização específica.

## Fluxo de trabalho

1. Consulte o [registro de tarefas](docs/RASTREAMENTO_TAREFAS_2026-12-03.md) antes de começar para evitar retrabalho. Confirme a branch, a pasta de trabalho e as alterações locais com `git status -sb`.
2. Trabalhe em uma tarefa por vez. Para a empresa Teste, crie uma branch a partir de `teste` e direcione o PR a `teste`. Preserve alterações de terceiros em uma cópia de trabalho separada.
3. Antes de qualquer limpeza, reescrita de histórico, `rebase`, `reset` ou troca que sobrescreva arquivos, execute `git status --short`. Salve as alterações da tarefa em commit e publique a branch antes de prosseguir. Não opere sobre uma árvore suja. São proibidos push forçado e `git reset --hard`.
4. A cada pedido com alterações, revise o diff, adicione apenas os arquivos da tarefa, faça commit e push e abra ou atualize o PR. Registre o commit e o PR em `CHANGELOG.md` e no registro de tarefas. Publique também esses registros antes de iniciar a suíte global ou reescrever o histórico.
5. Informe o que foi inspecionado, alterado e efetivamente testado, com evidências e limitações. Mantenha relatórios, resultados e pendências fora deste arquivo.
6. Cada arquivo tem um único responsável por vez, mesmo com vários agentes.

## Graphify

- Use sempre o Graphify (repositório `douglastrabalhoxxe-tech/DG_Folha_Ponto`) para entender o código antes de alterar: onde está cada símbolo, quem o chama, impacto da mudança e testes ligados. A busca direta nos arquivos complementa.
- Mantenha o índice atualizado. Ele reindexa sozinho a cada envio à branch padrão (`main`): depois de um merge, confira em `list_repositories` se está pronto e, se estiver parado ou com falha, use `index_repository`.
- Compare o `commitSha` das respostas com o `HEAD` local. O índice é da `main`, então o que só existe em `teste` ou na branch de trabalho deve ser lido nos arquivos. Informe o usuário quando o índice estiver desatualizado.

## Versão e publicação

Cada alteração integrada à main deve entregar uma nova versão. O fluxo .github/workflows/version-bump.yml incrementa o patch uma vez por PR para main ou teste. Antes do merge, compare com a base atualizada e confira o check bump, VERSION, CHANGELOG.md, README.md e k8s/deployment.yaml. Reserve o formato de título de versão com número de PR no changelog ao script. Se o Actions estiver indisponível, use python scripts/bump_version.py --part patch --pr N --title "Título do PR" na branch sincronizada e publique o resultado. Não replique uma versão já integrada.

## Testes e CI no GitHub Actions

- A CI oficial roda no GitHub Actions (`.github/workflows/ci.yml`, runners `ubuntu-latest`): Ruff, Security (pip-audit e Bandit), JavaScript (ESLint) e pytest com portão de cobertura de 100% de linhas e ramos. Essas são as verificações obrigatórias para `teste` e `main`. O Kaggle foi descontinuado e não é mais usado.
- PR que só troca imagens (PNG, JPG, GIF, WebP, ICO) ou documentação (`.md` e imagens em `docs/`, `AUDITORIA/` e na raiz, e arquivos apagados em `docs/`) pula a suíte pytest, por decisão do usuário. A regra está em `scripts/ci_so_imagem.py`; na dúvida, roda tudo. SVG, `.opencode/` e qualquer arquivo de código ou configuração rodam tudo, e o push em `teste` ou `main` após o merge sempre roda tudo.
- A suíte roda em paralelo, um processo por núcleo, também na CI. Cada teste precisa cobrir as próprias linhas em qualquer ordem e sem internet.
- Localmente, rode a suíte sintética com `FOLHA_PONTO_DISABLE_REDIS=1`, banco temporário e dados sintéticos. Não rode testes com dados reais.
- Senhas de teste nunca são literais no repositório (ele é público). `tests/conftest.py` gera a senha admin e as senhas de usuário a cada execução e as expõe por `os.environ` (`FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD`, `FOLHA_PONTO_SENHA_TESTE`, `FOLHA_PONTO_SENHA_NOVA_TESTE`, `FOLHA_PONTO_SENHA_DEMO_TESTE`). Não escreva senhas em código, testes, CI, docs ou `.opencode/`.
- A validação manual na Empresa Teste (porta 5002) é complementar à CI e não a substitui.
- Quando precisar de arquivos temporários, use uma subpasta exclusiva na área temporária do computador. Não salve artefatos de teste na pasta do projeto. Apague os temporários ao terminar, sem tocar em recursos de outros trabalhos.

## Validação

- Investigue e corrija toda falha encontrada, inclusive as preexistentes. Reproduza o erro, confirme o contrato e repita o teste afetado e o conjunto relacionado após a correção. Não pule testes, mascare erros ou enfraqueça asserções. Se houver bloqueio externo, registre a causa e mantenha a validação pendente.
- Ao consolidar testes redundantes, compare linhas e ramos executados antes e depois. Preserve a independência dos cenários e só retire casos se a cobertura dos arquivos afetados permanecer igual.

- Nos testes, respeite o isolamento de `tests/conftest.py`, use banco temporário por teste e desative o Redis com `FOLHA_PONTO_DISABLE_REDIS=1`. Compare o recorte alterado com a referência nas mesmas condições.
- Respeite a configuração de `pyproject.toml` e o portão de cobertura da CI. Não aumente exclusões nem adicione pragmas para esconder lacunas de cobertura. Diferencie resultados parciais dos globais.

## Documentação

- O índice é [docs/README.md](docs/README.md). Atualize o documento do assunto no mesmo PR que muda o comportamento.
- Separe o que está pronto, desligado, planejado e testado.
- Nunca mencione outros aplicativos ou produtos usados como referência ou inspiração, nem em textos antigos. Bibliotecas que o sistema usa podem ser citadas.
- Escreva em português claro, com dados e telas inventados. Relatório com data vai para `docs/arquivo/`.

## Terminal e portabilidade

- Identifique o sistema e o shell antes de executar comandos. No Windows, use PowerShell e seus comandos nativos. Não cole sintaxe Bash no PowerShell. Se o Git estiver fora do PATH, use `& 'C:\Program Files\Git\bin\git.exe'`.
- Prefira APIs portáveis de arquivos e caminhos. Evite dependências de shell na lógica da aplicação. Em caso de erro, verifique a causa, adapte o comando e confira o resultado antes de continuar.

## Agentes do OpenCode

Se um agente falhar por cota, limite ou modelo indisponível, consulte `opencode.models` apenas nos provedores `opencode` e `nvidia`. Repita a tarefa com o mesmo prompt em outro modelo com `cost.input == 0` e `cost.output == 0`. Registre o bloqueio e a substituição em `.opencode/ownership.json` e no registro de tarefas. Se as opções gratuitas se esgotarem, o coordenador assume a tarefa diretamente.
