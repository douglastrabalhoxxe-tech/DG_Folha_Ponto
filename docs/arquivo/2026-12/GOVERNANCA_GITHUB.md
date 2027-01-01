# Governança do GitHub — DG Folha Ponto

> Este documento define **como toda alteração neste repositório deve acontecer**.
> É o contrato permanente do projeto: qualquer pessoa (ou assistente) que tocar
> no código tem de seguir estas regras.

## 1. Regras permanentes

1. **Nada entra na `main` por `git push` direto.** Toda mudança nasce numa
   branch de trabalho, vira um Pull Request (PR) com descrição
   (o quê + por quê + contexto) e só depois é mesclada.
2. **Toda mudança vem no mesmo PR com atualização:**
   - `CHANGELOG.md` — o que mudou, por quê, e a versão;
   - este documento, se o fluxo mudar;
   - `docs/` quando afetar operação (instalação, backup, VPS).
3. **Commits claros.** Cada commit responde: o que mudou e por quê, em uma
   linha de assunto (≤ 72 chars) e corpo explicativo quando necessário.
   Proibido commit genérico "update", "fix", "ajuste".
4. **Revisão por quem autorizou a mudança.** Neste momento é o responsável
   do projeto; ele aprova o PR no GitHub.
5. **Branches de trabalho:** `feature/<slug>`, `fix/<slug>`, `docs/<slug>`,
   `chore/<slug>`. Exemplo: `feature/linux-tray`, `fix/batidas-lote-portal`.
   Branch nasce da `main`, PR para a `main`, delete a branch após o merge.
6. **Releases.** Produção avança por **tag** + release (`vX.Y.Z`), não por
   "deploy manual" no meio de uma branch. Versão formal vive em `VERSION` e
   `CHANGELOG.md`.

## 2. Dois modos de entrega aceitos (por enquanto)

- **Modo A — SSH manual para a VPS** (como hoje):
  o responsável atualiza o servidor via `git pull`/`scp` seguindo o
  `CHANGELOG.md` e confirma no host. Mudança nenhuma vai para a `main` sem
  antes ser aprovada e documentada.
- **Modo B — GitHub Actions (quando existir):**
  o workflow faz o deploy para a VPS somente quando um PR é mesclado na
  `main` **e** a tag de release é criada. O workflow roda a suíte v18
  (ou a versão canônica) e só publica se passar.

A escolha entre A e B será feita quando a VPS estiver provisionada; ambas as
formas seguem esta governança.

## 3. O que NUNCA pode entrar no repositório

- Segredos: `.env`, `config.ini` (versão real), `runtime/keys/`, credenciais
  do keystore, tokens de CI.
- Dados pessoais: `dados/` completo (`folha_ponto.db`, fotos de biometria,
  assinaturas, backups `.db.enc`).
- Artefatos de build e caches (`android/*/build`, `tools/`, `dist/`,
  `.venv/`), arquivos de configuração de editor.
- Mudanças grandes no mesmo PR: **uma mudança = um PR**.

O `.gitignore` é parte da política: se um arquivo não estiver nele, ele não
existe para o Git.

## 4. Fluxo de uma mudança (padrão)

1. Agendar o que será feito e o que NÃO será.
2. `git checkout -b feature/<slug>` a partir da `main`.
3. Implementar **uma** mudança com testes; rodar a suíte canônica indicada
   no `AGENTS.md`.
4. Atualizar `CHANGELOG.md` e `docs/` afetados.
5. `git push -u origin feature/<slug>` e abrir o PR com descrição clara.
6. Revisor aprova no GitHub; squash/merge no GitHub; delete a branch.
7. Para publicar: tag `vX.Y.Z` → release no GitHub → deploy (modo A ou B).
8. Registrar o resultado (o que foi feito, quando, quem aprovou) no PR.

## 5. Pull Requests (modelo)

Todo PR usa a descrição:

```text
## O quê
- resumo de uma linha

## Por quê
- contexto e motivação

## Como foi validado
- testes/rodadas/homologação

## Risco
- o que pode quebrar e como reverter

## Checklist
- [ ] CHANGELOG.md atualizado
- [ ] suíte canônica verde (comandos exatos e resultado)
- [ ] nenhum segredo/dado incluído
- [ ] docs afetados atualizados
```

## 6. Changelog

- Formato por data, conforme `CHANGELOG.md`.
- Cada PR mesclado na `main` **deve** incluir o bloco correspondente.
- Páginas de evidências de teste continuam em `docs/EVIDENCIAS_*`.

## 7. Segurança da governança

- O repositório no GitHub é **privado** neste momento.
- Tentativa de ativar proteção de branch: `403 — Upgrade to GitHub Pro or make
  this repository public`. Plano gratuito + repo privado **não** permitem
  branch protection. Enquanto o plano não mudar, o contrato é mantido por
  esta regra e pela prática de todos os contribuidores. Se o repositório se
  tornar público, ativar proteção de branch com 1 aprovação obrigatória.
- Qualquer violação (PR direto na `main`, segredo commitado) é revertida
  e documentada como incidente.

## 8. Referências

- `CHANGELOG.md` — histórico de todas as liberações
- `docs/SEGURANCA_SEGREDOS.md` — proteção de segredos e dados
- `docs/DOCUMENTACAO_GERAL.md` — documentação do sistema
- `AGENTS.md` — estado atual da auditoria e lotes
