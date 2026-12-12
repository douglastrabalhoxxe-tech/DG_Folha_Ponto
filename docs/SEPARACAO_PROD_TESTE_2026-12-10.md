# Separação Produção × Teste (2026-12-10)

## Diagnóstico de notificações push (2026-12-10 ~14:56, ambiente teste 5002)

Pergunta do usuário: push funcionava até dias atrás e funciona na 5001 — por que
falha na 5002? **Prova de que o servidor de teste está são:**

- `push_subscriptions` tinha 2 linhas: id 1 (2026-12-09, last_seen 12-09 17:35) e
  id 14 (criada 12-09 19:21, **last_seen 2026-12-10 11:48** — o celular fez subscribe
  e POST de inscrição com sucesso hoje de manhã).
- Envio de diagnóstico via `notify_funcionario(1, tipo='aviso_rh', ...)` às 14:56:
  - id 14 → **FCM respondeu `410 Gone: push subscription has unsubscribed or expired`**
    (o navegador já havia desinscrito essa subscription; o servidor removeu a linha —
    tabela ficou só com a id 1). Notificação criada na caixa: `notificacoes_portal` id 1.
  - id 1 → **enviada com sucesso (`push_sent: 1`)** — entrega do servidor 5002 OK agora.
- Header do servidor **não bloqueia notificações**: `Permissions-Policy` enviado é
  `geolocation=(), microphone=(), camera=(), payment=()` (sem `notifications=()`).
- Conclusão: a falha é a **permissão de notificações da ORIGEM do teste no navegador
  do celular** (print mostra "Gerenciadas por Empresa Demonstração" = política do
  perfil gerenciado do Chrome no aparelho; permissões são por origem, por isso a 5001
  continua funcionando). Quando a permissão é revogada, o Chrome invalida a
  subscription no FCM (daí o 410) e não deixa fazer subscribe novo — nenhum código
  do site muda isso. Solução está no aparelho: liberar a permissão do site do teste
  (Configurações do site → Notificações → Permitir, ou remover o bloqueio da política
  "Empresa Demonstração" para essa origem) e tocar em "Ativar notificações" de novo —
  o código novo (PR #152) re-inscreve e o toast/console (`[push] …`) diz o motivo
  exato de qualquer falha remanescente.
- **Aprovação do usuário (2026-12-10 ~17:30)**: todas as implementações do branch
  `teste` testadas e aprovadas no celular (offline abre direto em Bater ponto,
  batida offline aplica na sync — saida1 17:19:47 aplicada às 17:20:38; push
  ativado e entregue `push_sent: 2/2`; tabela de batidas responsiva com GPS
  colapsado). Autorizado deploy para `main` / porta 5001.
- **Limpeza de PRs (2026-12-10 ~18:10)**: por decisão do usuário, fechados **sem
  merge** os PRs abertos antigos com base `teste`: **#132**
  (`feat/offline-pwa-foto-gps-20261209` — parte foto+GPS offline supersedida pelo
  fluxo do shell quiosque; janela tardia 7d/evidência 30d/rota RH não
  implementados) e **#146** (`feat/logs-erros-l2-l3` — só o L1 entrou na main).
  Nenhum PR aberto resta no repositório.
- **Deploy Efetuado (2026-12-10 ~18:05)**: PR #163 (`deploy/main-20261210` →
  `main`, merge `29000bb`; conteúdo idêntico ao branch `teste` aprovado — o PR
  direto teste→main tinha conflito só no `assets-manifest.json` do kiosk,
  resolvido mantendo o bundle regenerado do teste). Produção `D:\DG_Folha_Ponto`
  em `29000bb` via `merge --ff-only` (working tree local preservado),
  `Restart-Service FolhaPontoService`, `/health` 200, `/login` 200, SW v17 e CSS
  novo servidos na 5001; 5002 (teste) segue 200. 147 passed no recorte final.
- **Confirmação (15:55–15:57)**: após liberar a permissão da origem no navegador,
  3 cliques em Ativar gravaram `diagnostico_resultado` motivo `ok`
  (`permission: granted`, `swController: activated`, `standalone: true`);
  nova inscrição salva (`push_subscriptions` id 33, 15:55:38) e push real de
  teste entregue nas 2 inscrições (`push_sent: 2/2`, sem 410) às 15:57 —
  **push da 5002 funcionando de ponta a ponta**. A rota
  `POST /api/v1/portal/push/diagnostico` (PR #155) registra no servidor o
  motivo de qualquer falha futura, sem endpoint nem chaves.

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

## Fix 2026-12-10 (2) — Portal offline salva a batida de verdade (foto na fila + validação na sync)

O relato persistia porque, sem internet, o PWA tentava o reconhecimento local
(que exige modelos ONNX cacheados) e, ao falhar, **não enfileirava nada**.
Agora, no Portal offline, a batida é salva na fila cifrada **com a foto**,
GPS e prova do dispositivo; ao reconectar, o cliente chama
`/api/v1/portal/ponto/reconhecimento` com a foto e envia a batida com o token
— o servidor valida a face na sync (entrega tardia segue classificada como
horário suspeito, regra inalterada). Se o pacote facial local estiver pronto,
a prova assinada `aprovado_offline` é usada (igual ao quiosque). SW v13
(`funcionario-app-v13-portal-offline-foto-sync`).

## Fix 2026-12-10 — sessão expirada não derruba o offline do Portal (teste)

Relato no teste (5002): "acesso negado para essa sessão", "ainda tem sincronização
pendente" e, com wifi desligado, o botão não enfileirava. Causa: o cliente limpava
o contexto persistido do Portal ao receber 401 e o servidor exigia sessão válida
até para reenviar a fila. Correção no `teste`: a prova assinada do dispositivo
(`portal-web-*`) volta a autorizar as rotas `/api/v1/portal/ponto/*` quando a
sessão expira (a face continua identificando o funcionário na prova da batida);
o cliente mantém `portalPontoDeviceV1` no 401 e enfileira offline; 503
`ponto_principal_indisponivel` com `batida_registrada` sai da fila local em vez
de ficar "1 pendente" para sempre; diagnósticos do Portal usam
`/api/v1/portal/ponto/diagnosticos`; SW do funcionário sobe para
`funcionario-app-v12-portal-session-offline`. Produção (5001) permanece em
`de2e497` e não recebe esse código.
