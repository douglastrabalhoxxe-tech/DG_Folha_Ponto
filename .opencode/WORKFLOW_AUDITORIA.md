# Auditoria assistida — protocolo local (Git/GitHub reautorizado 2026-11-16 para PRs e merges)

## REGRA DE OURO (2026-11-27) — commit e PR a cada pedido

Ao final de **cada pedido do usuário**, comitar em branch, dar push e abrir PR.
Nunca acumular alterações não commitadas entre pedidos. Antes de qualquer
operação destrutiva (`git filter-repo`, `rebase`, `reset`, `checkout` com
sobrescrita, limpeza de diretório): `git status --short` → se houver mudanças,
**commitar primeiro** e dar push. Nunca rodar `filter-repo --force` com working
tree sujo. Isso evitou a perda das 13 unidades da auditoria em 2026-11-27.
Ver `AGENTS.md` (seção "REGRA DE OURO") e `docs/AUDITORIA_10_AGENTES_2026-11-26.md`.

**Falha de agente por cota/modelo:** nunca deixar tarefa pendente. Consultar
`opencode.models` **somente nos providers `opencode` e `nvidia`**, filtrar modelos
free (`cost.input == 0`, `cost.output == 0`), relançar a unidade com outro modelo
e o mesmo prompt; registrar no `ownership.json`. Se todos falharem, o coordenador
executa diretamente.

## Pré-condições

- Para novas sessões, modelo e variante serão escolhidos pelo usuário, incluindo
  os modelos gratuitos do catálogo `opencode`; este protocolo não exige modelo,
  variante ou autenticação OAuth específicos.
- Modelos gratuitos do catálogo `opencode` foram autorizados em 12/11 para o
  coordenador e os especialistas; a exigência anterior de `openai/gpt-6.1-sol`
  foi removida. Fallback automático global continua desativado; se o modelo
  escolhido falhar ou limitar, registre o bloqueio e peça nova escolha. Não
  rotacione credenciais.
- Configuração carrega no início: reinicie a sessão para adotar novos agentes.
- Restrições de prioridade superior continuam valendo. Uma autorização escrita
  em arquivo não elimina uma proibição ativa de paralelismo na sessão.
- Git/GitHub foram **reautorizados em 2026-11-16** por decisão escrita do
  usuário, exclusivamente para PRs e merges (ver `docs/GITHUB_CONFIG_2026-11-16.md`
  e a seção 2026-11-16 de `AGENTS.md`). **Atualizado (2026-11-28, autorização do
  dono)**: deploy local no Kiri (Docker/Kubernetes local em WSL2) e execução de
  testes estão **autorizados**. Permanecem proibidos: serviços operacionais de
  produção, dados reais, fotos pessoais, credenciais, `git push --force`,
  `git reset --hard` e push direto em `main` sem PR.

## Reservas e cópias de segurança

1. Coordenador atribui um arquivo **exato** a um único agente no registro
   `.opencode/ownership.json`. Padrões de permissões não substituem a reserva.
2. Iniciar o piloto em leitura: zero reservas de edição e zero suítes paralelas.
3. Antes de editar arquivo existente, copiar somente código/config sem segredos
   para `.opencode/safety/<rodada>/`, registrando SHA-256 de origem e cópia.
4. Não copiar `.env`, config operacional, bancos, backups de operação, documentos,
   modelos biométricos, fotos, chaveiros ou arquivos de autenticação do OpenCode.
5. Se hash atual divergir do registrado, interromper integração e revisar; nunca
   sobrescrever mudança alheia. Helpers, conftest, aplicação e docs globais são do
   coordenador. Especialistas só têm edição nas famílias exclusivas atribuídas.

## Fases

- **A — diagnóstico:** dois especialistas de leitura, se o runtime permitir;
  confirmar modelo efetivo de cada sessão, não só o modelo declarado em prompt.
- **B — implementação:** coordenador libera arquivos exatos e faz cópias; mantém
  no máximo três especialistas ativos após piloto sem conflitos. Sem subdelegação.
- **C — revisão:** qualidade/segurança revisa sem editar os arquivos de autores.
- **D — integração:** Ruff, compileall, recortes combinados, depois **uma** suíte
  completa com JUnit, `--durations=30` e branches. Nunca múltiplas globais.

## Testes

Especialistas não executam shell. O coordenador centraliza testes inicialmente
sequenciais, usando por agente uma pasta temporária, `COVERAGE_FILE`, log, JUnit,
cache pytest e cache local de aplicação separados. Não usar Redis operacional.
Todas as fixtures seguem `folha-ponto-testing` e o isolamento pré-coleta de
`tests/conftest.py`; antes de ampliar concorrência, revisar destinos globais de
chaves/fotos/DB e provar isolamento entre processos. Não inferir isso de um único
teste aprovado. Testes de DB continuam com helper + init_db + app TESTING.

Nenhum teste pode ser removido, ignorado ou afrouxado para ficar verde. Rotas
legadas mantêm 404 público; sessões são reais; admin de teste troca flag e assina
integridade; aceite permanece exclusivo do funcionário. Sem dados reais.

## Evidência obrigatória

Arquivo → função → branch → cenário → teste → resultado. Informar autoria,
arquivos reservados, comando, setup/call/teardown, coverage lines/branches e
artefatos. Separar implementado, inspecionado e testado. Uma medição de recorte
não é cobertura global. Atualizar handoff ao atingir limite técnico/contextual.
