# Separação Produção × Teste (2026-12-10)

Decisão do usuário em 2026-12-10: a empresa **DG Projetos (produção, porta 5001)** não pode
ficar suscetível a experimentos. A partir desta data:

## Branches

- **`main`** = produção, **congelado**. Voltou ao estado estável de 2026-12-09 ~17:29 BRT
  (árvore de `de2e497`, PR #147). Nada entra no `main` sem PR revisado **e confirmação do
  usuário de que funcionou no teste**.
- **`teste`** = branch de experimentos (facial offline no Portal, logs L2/L3, etc.).
  PRs de trabalho aberta têm base `teste` (ex.: #132, #146).
- Quando o usuário confirmar que algo funcionou: PR `teste` → `main` + deploy na 5001.

## Instâncias em execução

| Instância | Porta | Código servido de | Branch | Flag `FOLHA_PONTO_PORTAL_OFFLINE_FACIAL` |
|---|---|---|---|---|
| Produção (DG Projetos) | 5001 | `D:\DG_Folha_Ponto` | `main` (congelado, == `de2e497`) | **off** (ausente no `.env`) |
| Teste (empresa Teste) | 5002 | `D:\DG_Folha_Ponto_dev` (worktree) | `teste` | **on** (só em `D:\DG_Folha_Ponto_tenants\teste\demo.env`) |

- `D:\DG_Folha_Ponto_tenants\teste\demo_supervisor.py` aponta `PROJECT_ROOT` para
  `D:\DG_Folha_Ponto_dev`. **Nunca** alterar `D:\DG_Folha_Ponto` para testar — é a produção.
- Deploy de teste: commit/push no branch de feature → merge no `teste` →
  `git -C D:\DG_Folha_Ponto_dev pull` → `Restart-Service FolhaPontoDemoTeste -Force`.
  **Nunca** dar restart/merge em `D:\DG_Folha_Ponto` (5001) durante testes.

## Regras operacionais

- Produção deve bater ponto às 7:30 normalmente (online já basta como garantía).
- Limpeza de vestígios: após cada rodada, remover artefatos de teste de
  `%TEMP%\opencode` e worktrees órfãos em
  `C:\Users\<user>\.local\share\opencode\worktree\` (verificar `git worktree list`;
  nunca remover o worktree da sessão ativa).
- Backups de segurança de código ficam em `.opencode/safety/` (texto pequeno, manter).
