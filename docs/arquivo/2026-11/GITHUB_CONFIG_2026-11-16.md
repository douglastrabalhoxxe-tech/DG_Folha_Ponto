# GitHub — diagnóstico e correção (2026-11-16)

## O que foi verificado

| Item | Resultado |
|---|---|
| `.opencode/opencode.json` (permissões bash) | **Bloqueio encontrado e corrigido** |
| `.git/config` (remote) | `origin` = `https://github.com/douglastrabalhoxxe-tech/DG_Folha_Ponto.git`; válido na forma |
| MCP server `github` (leituras: PR, commits, issues, arquivo raiz) | **404 "Not Found" em tudo**, inclusive nomes alternativos (`dg-folha-ponto`, etc.) |
| Token/scope do MCP | Não acessível a partir do projeto; o 404 em repo privado indica token sem acesso/escopo `repo` a esse repositório |
| Push de workflow CI | Já documentado como bloqueado por escopo `workflow` ausente no token (`docs/STATUS_ATUAL.md`) |

O shell negou `git *`/`gh *` porque o `opencode.json` carregado nesta sessão
tinha `"git *": "deny"` e `"gh *": "deny"` (restrição criada na auditoria).
A chamada ao shell com qualquer comando `git`/`gh` era recusada antes de
executar — por isso parecia "pau nas config do GitHub".

## O que foi corrigido

1. `.opencode/opencode.json` — removidos os dois denies de `git`/`gh`; mantidos
   `sudo`, `systemctl`, `docker` como deny; adicionados (conservador):
   `git push --force*`, `git push -f*`, `git reset --hard*` como deny.
   Backup íntegro (hashes conferidos):
   `.opencode/safety/github-config-2026-11-16/opencode.json`
2. `.opencode/agent/folha-coordenador.md` — o agente primário **também**
   negava `git *`/`gh *` no bloco `permission.bash`; removidos, mesmos
   guards de force-push/`reset --hard`, descrição e texto alinhados à
   reautorização. Backup: `.opencode/safety/github-config-2026-11-16/folha-coordenador.md`
3. `.opencode/WORKFLOW_AUDITORIA.md` e `.opencode/skills/code-review/SKILL.md` —
   política atualizada (Git/GitHub só para PRs e merges; segredos e arquivos
   de terceiros continuam proibidos).
4. `AGENTS.md` — nova seção datada 2026-11-16 no topo com a decisão e o escopo
   (mergear PRs #2–#6 e subir o trabalho local pós-v24 para `main` em commits
   por lote/PRs separados; cobertura 100% fora deste ciclo).
5. `docs/RETOMADA_2026-11-16.md` — plano de execução da retomada.

**A permissão nova só vale após reiniciar a sessão/OpenCode** (config carrega
no início). Nesta sessão `git`/`gh` seguem bloqueados — comportamento esperado,
não é falha.

## O que NÃO é corrigível de dentro do projeto

1. **MCP GitHub 404**: preciso que o token usado pelo servidor `github` MCP
   tenha acesso ao repositório (classic PAT com `repo` + `workflow`, ou
   fine-grained token com Contents/Pull requests/Issues leitura/escrita nesse
   repo). Depois de ajustar o token, reiniciar o OpenCode.
2. **CI workflow (`.github/workflows/ci.yml`)**: push recusado por escopo
   `workflow` ausente. Saída documentada: `gh auth refresh -h github.com -s workflow`
   (autorização por navegador, só você consegue).
3. **`gh auth login`/tokens OAuth**: exigem ação/autoriza ção sua no navegador;
   não lido nem alterado nenhum artefato de credencial durante esta revisão.

## PRs em aberto (snapshot de 2026-11-12, STATUS_ATUAL.md)

#2 cleanup/duplicate-logos; #3 chore/scripts-parameterizacao;
#4 chore/developer-setup; #5 feature/cobertura-100; #6 cleanup/coverage-history.
O estado real atual não foi lido (shell + MCP bloqueados) — confirmar após
reiniciar a sessão.

## Trabalho local não commitado (alto volume)

Lotes 6–15 pós-v24 (testes novos, docs/evidências) foram produzidos com a
restrição "Git fora do escopo" — provavelmente há muitos arquivos fora de
commit/push. Antes de qualquer PR, é preciso decidir como organizar isso.

## Regra antiga que muda por decisão do usuário (2026-11-16)

AGENTS.md e `.opencode/WORKFLOW_AUDITORIA.md` proíbem uso de Git/GitHub na
auditoria. O usuário determinou em 2026-11-16 que o GitHub volte a ser usado
para PRs e merges. Esses documentos precisam ser atualizados para não ficar
contradição entre config e protocolo — aguardando confirmação de escopo.
