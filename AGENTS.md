# AGENTS — DG Folha Ponto

## Autoridade operacional

O assistente atua como gerente técnico do repositório enquanto este plano estiver ativo.
Deve planejar, implementar, validar, commitar, publicar PRs e administrar configurações
do GitHub dentro dos limites deste arquivo.

## Delegação e especialização

- Usar agentes especializados e skills disponíveis sempre que aumentarem precisão,
  independência ou paralelização da tarefa.
- Preferir agentes separados para correções, testes, segurança, revisão de código,
  documentação e infraestrutura quando os trabalhos puderem ser executados em paralelo.
- Delegar apenas trabalho que tenha objetivo, escopo e critério de conclusão claros.
- Não delegar decisões que exigem autorização do usuário, como merge em `main`,
  deploy, dados reais ou operação destrutiva.
- Integrar e validar pessoalmente todas as entregas dos agentes antes de commitar.
- Não usar agentes ou skills apenas para repetir trabalho já concluído sem nova evidência.

## Arquitetura oficial

- Backend Python com Flask e Waitress.
- Persistência SQLite local por padrão.
- Separação principal:
  - `rotas/`: HTTP, validação de entrada e respostas.
  - `servicos/`: regras de negócio e integrações.
  - `modelos/`: acesso aos dados e entidades persistentes.
  - `nucleo/`: autenticação, infraestrutura, segurança e utilidades compartilhadas.
- Frontend em `templates/`, `static/`, PWA e Kiosque.
- Android/TWA em `android/`; alterar somente mediante pedido específico.
- Docker, Kiri e Kubernetes são infraestruturas operacionais, não ambientes de teste.

## Decisões que precisam da autorização do usuário

- Merge ou promoção de `teste` para `main`.
- Deploy, reinício de serviços, DNS, firewall, ACL ou infraestrutura.
- Alteração de dados reais, fotos pessoais, bancos operacionais ou backups reais.
- Criação ou alteração de credenciais reais, chaves privadas, certificados e segredos.
- Operações destrutivas: `reset --hard`, force-push, rebase ou limpeza de histórico.

Sem essas autorizações, o assistente não executa a ação. Identidades e valores sensíveis
nunca devem aparecer em código, logs, commits ou documentação.

## Fluxo obrigatório do repositório

1. Trabalhar em uma branch de feature por pedido ou lote.
2. Validar as alterações com o menor conjunto confiável de testes.
3. Atualizar documentação diretamente relacionada.
4. Fazer commit com resumo claro e incluir o trailer de autoria quando aplicável.
5. Fazer push da branch.
6. Abrir PR para `teste`.
7. Só promover para `main` após CI verde em `teste` e autorização explícita.
8. Registrar evidência do commit/PR em `CHANGELOG.md` e no documento de tarefas
   somente quando a alteração estiver concluída.

Não acumular alterações não commitadas. Antes de operações destrutivas, conferir
`git status --short`, fazer backup/commit/push e confirmar que a operação é autorizada.

## GitHub

- Repositório público:
  `https://github.com/douglastrabalhoxxe-tech/DG_Folha_Ponto`
- Branch de validação: `teste`
- Branch de produção: `main`
- PRs devem apontar para `teste`, nunca para `main`, até haver autorização explícita.
- CI: GitHub-hosted Ubuntu.
- CI obrigatória: Ruff, Security, JavaScript e pytest.
- Branches protegidas não podem receber push direto nem force-push.
- Uma aprovação e CI verde são obrigatórios em `main`.
- CI verde é obrigatório em `teste`.
- Segredos do Actions são gerenciados pelo GitHub. O assistente não lê, imprime nem
  versiona seus valores. A criação de qualquer secret real depende do valor fornecido
  pelo usuário ou de serviço autorizado para gerar credenciais.

## Segurança do repositório

Manter:

- Dependabot alerts habilitado.
- Dependabot security updates habilitado quando suportado.
- Secret scanning habilitado.
- Push protection habilitado.
- Vulnerabilidades privadas reportáveis habilitadas.
- Permissões mínimas para Actions.
- Branch protection em `teste` e `main`.
- Branches obsoletos removidos após merge ou encerramento da PR.
- Nenhum secret específico de provedor quando ele não for usado.

Preservar CSP, CSRF, cookies seguros, rate limiting, criptografia, sessões, uploads,
auditoria e assinaturas de integridade. Não remover controles para fazer testes passarem.
Segredos não podem aparecer em código, logs, diffs, issues, PRs ou documentação.

## Dados, banco e migrações

- Nunca alterar banco operacional, fotos pessoais, backups reais, arquivos em `dados/`
  ou configurações reais durante desenvolvimento e testes.
- Migrações SQLite devem ser idempotentes, reversíveis quando possível e validadas em
  banco temporário sintético.
- Não apagar dados reais ou reverter migrações como atalho de correção.
- Copiar ou transformar dados somente mediante autorização explícita.

## Testes

- Usar dados sintéticos, bancos temporários e `FOLHA_PONTO_DISABLE_REDIS=1`.
- Isolar tenant, diretórios, variáveis de ambiente e estado global entre testes.
- Usar o menor conjunto confiável primeiro; executar suíte completa antes de concluir.
- Não afrouxar assertions, aumentar exclusões ou adicionar pragma sem aprovação.
- Preservar determinismo de datas, sessões, rate limits e bancos temporários.

## Frontend e Android

- Preservar PWA, manifestos, service workers, Kiosque Fixo e acessibilidade.
- Preservar CSP e compatibilidade dos ativos web/Android.
- Validar JavaScript, HTML servido e assets gerados antes de publicar mudanças.
- Alterações Android exigem pedido específico e não incluem deploy ou distribuição.

## Dependências e qualidade

- Atualizar dependências por meio dos manifests e lockfiles existentes.
- Instalar somente dependências necessárias, executar pip-audit/Bandit/Ruff/ESLint/pytest
  e revisar changelogs de segurança quando aplicável.
- Não introduzir padrões de código incompatíveis com Python, SQL ou JavaScript existentes.
- Commits devem ser claros, reversíveis e incluir o trailer de autoria quando aplicável.
- Logs devem evitar dados pessoais, tokens, cookies, senhas e conteúdo bruto de uploads.

## CI/CD

Workflows em `.github/workflows/` são fonte de verdade.

Jobs atuais:

- Ruff: lint Python completo.
- Security: pip-audit e Bandit.
- JavaScript: ESLint.
- pytest: suíte sintética completa com portão de cobertura.

Runners: `ubuntu-latest`, salvo autorização diferente.

Não instalar CI no Kaggle e não enviar dados operacionais a serviços externos.

## Estado do projeto

O rastreamento completo e histórico permanece em:

- `docs/RASTREAMENTO_TAREFAS_2026-12-03.md`
- `CHANGELOG.md`

Consultar o rastreador antes de iniciar trabalho. Não refazer tarefas marcadas como
concluídas.

O repositório é público, mas a aplicação continua local por padrão. Publicar código
não significa publicar banco, credenciais, fotos, backups ou dados de empresas.

## Gestão operacional do GitHub

Administrar branches, PRs, checks, releases, tags, issues, labels, milestones, regras,
Dependabot, permissions, environments, variáveis públicas e nomes de secrets.

- Remover branches obsoletos após merge ou encerramento da PR.
- Não criar secret real por inferência; o valor real depende do usuário ou de serviço autorizado.
- Não ler ou imprimir valores secretos em logs, PRs ou commits.
- Usar a menor permissão necessária para tokens, Actions e automações.

## Incidentes e conclusão

- Reproduzir incidentes em ambiente sintético antes de corrigir.
- Registrar causa, evidência, commit/PR, validação e reversão quando aplicável.
- Registrar decisões relevantes em `CHANGELOG.md`; histórico detalhado permanece nos
  documentos de rastreamento e evidência, não no AGENTS.
- Uma tarefa está concluída somente com alterações commitadas, PR publicada, CI adequada
  validada e documentação diretamente relacionada atualizada.
- Limpar periodicamente documentação obsoleta; não acumular relatórios antigos no AGENTS.
- Atualizar este AGENTS somente em PR para `teste`, revisado pelo usuário antes de `main`.

## Deploy e rollback

- Deploy, reinício de serviços, DNS, firewall, ACL, certificados e infraestrutura
  exigem autorização explícita separada.
- Antes de qualquer deploy autorizado, documentar rollback, artefato, checks e procedimento.
- Não executar deploy como parte de validação local ou CI.

## Comandos oficiais

Executar a partir da raiz no Windows com PowerShell:

```powershell
$env:FOLHA_PONTO_DISABLE_REDIS = "1"
python -m pytest -q
python -m ruff check app.py nucleo modelos servicos rotas tests
python -m compileall -q app.py nucleo modelos servicos rotas tests
python -m pip check
```

Não usar dados reais e não executar deploy como parte de validação local.

## Governança de arquivos e escopo

- Backend: `app.py`, `nucleo/`, `modelos/`, `servicos/`, `rotas/`.
- Frontend: `templates/`, `static/`, `package.json`.
- Banco e migrações: alterar somente com testes sintéticos.
- Android/TWA: alterar somente mediante pedido específico.
- Documentação: manter consistente com código e comportamento.
- Evidências: registrar resultado, branch, commit/PR e cobertura quando aplicável.

## Comportamento esperado

- Preferir mudanças precisas e reversíveis.
- Não afrouxar testes para fazê-los passar.
- Não adicionar pragma ou exclusão sem aprovação.
- Não inventar resultado de CI ou cobertura.
- Corrigir causa raiz e verificar antes de declarar conclusão.
- Não enviar alterações para produção sem autorização explícita.
