# Tarefas — correções de UX e funcionamento (2026-11-29 → 2026-11-30)

Origem: relatos do usuário com evidências visuais (páginas reais em
`https://ponto.tail4df93c.ts.net`). Nenhuma tarefa abaixo autorizou tocar dados
operacionais fora do que o usuário pediu explicitamente (retenção de backups).

## P0 — Bloqueiam o uso da tela de Configurações

| # | Tarefa | Status | Evidência |
|---|---|---|---|
| 1 | Botão **Salvar configurações** não envia nada | CORRIGIDO + VERIFICADO | `configuracoes.js` tinha `SyntaxError` (função `loadBackupEvents` sem cabeçalho). Restaurado e validado no browser: alerta "Configurações salvas com sucesso!" |
| 2 | **Logo da empresa** não carrega nem salva | CORRIGIDO + VERIFICADO | Preview visível com `naturalWidth=804`, `logo_path` real preservado |
| 3 | **Criar Full Backup** e lista em "Carregando..." | CORRIGIDO + VERIFICADO | Lista retorna itens; resumo mostra último pacote, tamanho e nome |
| 4 | **Botão Restaurar** de full backup não aparece | CORRIGIDO + VERIFICADO | Além do JS, **não existia CSS para `.btn-restore-full`** (só `.btn-restore`); regra adicionada em `static/style.css` (botão 110×33 px medido no browser) |
| 5 | **Enfileirar Backup** não funciona | CORRIGIDO + VERIFICADO | Mesmo `SyntaxError` global do arquivo |
| 6 | **Histórico de backup** em "Carregando histórico..." | CORRIGIDO + VERIFICADO | `backup_events_loading=false` no browser |
| 7 | Restauração de full backup sempre falhava (`destination_exists`) | CORRIGIDO + VERIFICADO | Fluxo novo: preparar → reiniciar → aplicar. Verificado na UI até o cancelamento |
| 8 | **Logs do Sistema** vazios com limite ≥ 50 | CORRIGIDO + VERIFICADO | `get_logs_recent` quebrava ao descriptografar uma linha legada com chave antiga e devolvia lista vazia. Agora a linha afetada cai para `details={}` e as demais aparecem (82 registros com `limit=100`) |

## P1 — Novos pedidos do usuário (2026-11-30)

| # | Tarefa | Status | Evidência |
|---|---|---|---|
| 9 | **Escolher qual backup restaurar**, inclusive arquivo de fora (dois tipos) | IMPLEMENTADO + VERIFICADO | Blocos "Restaurar de um arquivo" com **upload do PC** e **caminho no servidor** para backup simples e full backup. Upload real de 5,8 MB validado na UI |
| 10 | **Retenção: só os 3 últimos backups e no máximo 3 dias** | IMPLEMENTADO + VERIFICADO | `clean_old_backups(days, keep, preserve_latest)` + `enforce_retention()` no pacote completo. Medido: 5 pacotes → 3 após nova criação; arquivos enviados pelo usuário não são apagados |
| 11 | **Cancelar** uma restauração preparada (antes era aplicada no próximo restart sem saída) | IMPLEMENTADO + VERIFICADO | `POST /full-backup/restore/cancel` + aviso amarelo na UI com "Reiniciar e aplicar agora" / "Cancelar restauração" |
| 12 | Restauração não pode **reverter código** nem deixar sem nenhum backup | IMPLEMENTADO + TESTADO | `RESTORE_ROOTS` aplica só dados/segredos; `app.py` permanece na versão instalada. Cópia de segurança em `runtime/restore_safety/<ts>/`. Retenção preserva sempre a cópia mais recente |
| 13 | Reiniciar aplicação pela UI sem derrubar o serviço Windows | IMPLEMENTADO + VERIFICADO | Antes o endpoint chamava `winsw restart` e **o serviço ficava parado**. Agora grava `runtime/restart_requested` e o supervisor reinicia só a aplicação (log: "Reinicio da aplicacao solicitado pela interface") |
| 14 | Saída de emergência para staging com ACL privada | IMPLEMENTADO + VERIFICADO | `runtime/discard_restore_requested` faz o supervisor descartar a restauração pendente (log "Nenhum dado foi alterado") |

## P1b — Correções de 2026-11-30 (pós-feedback do usuário)

| # | Tarefa | Status | Evidência |
|---|---|---|---|
| 19 | **"Request Entity Too Large"** ao enviar pacote de 133 MB | CORRIGIDO + VERIFICADO | O CSRF lê `request.form` **antes** da view e aplicava o limite global de 16 MB. Novo `before_request` em `app.py` eleva o teto **só nas duas rotas de upload** (2 GiB padrão, configurável) + `waitress_serve_kwargs()` com `max_request_body_size`. Reenvio real de **133 MB → HTTP 200** |
| 20 | Pacotes deveriam ficar em `dados\`, não em `runtime\full_backups` | CORRIGIDO + VERIFICADO | Novo diretório **`dados\full_backups`** (rotas + job diário) com **migração automática** dos pacotes existentes na primeira chamada. Medido: 3 pacotes movidos, `runtime\full_backups` vazio |
| 21 | "Erro ao carregar backups"/"Sessão expirada" após o 413 | VERIFICADO RESOLVIDO | Recorte na UI: 3 backups simples, 30 eventos no histórico, 5 full backups, **0 erros de console/HTTP**, sem toast de sessão expirada |
| 22 | Dados da empresa (CNPJ/telefone/e-mail) | RESOLVIDO PELO USUÁRIO | Ele informou ter redigitado os valores reais |
| 23 | **Modal "Vales recebidos" mostrava o histórico inteiro (39 vales) em vez do mês** | CORRIGIDO + VERIFICADO | O detalhe agora **abre no mês do resumo** e o contador/total são **do mês exibido**, nos modos Calendário e Lista. As setas trocam de mês nos dois modos (o histórico continua acessível). Mês sem vales mostra "Nenhum vale recebido em \<mês\>". Verificado com o JS real: Novembro → 2 vales/R$ 1.350,00; Outubro → 1 vale/R$ 150,00; zero erros de console |

## P3 — GitHub (2026-11-30)

- **PR #58 MERGED em `main`** (`aa06deb`). Antes: varredura de segredos (3 scripts
  com credenciais e `k8s/configmap.yaml`/`secrets.yaml` com chaves reais foram
  retirados do versionamento — estes dois viraram templates `.example`).
- **11 conflitos** com `origin/main` (auditoria v31) resolvidos manualmente:
  preservadas as correções desta sessão e as melhorias da `main`. Em
  `auditoria.js`, `usuarios.js` e `batidas.js` a versão da `main` reintroduziria
  a recursão/`SyntaxError` de `escHtml` — mantida a correção mais recente.
- **Hotfix pós-merge**: o CSP com `require-trusted-types-for`/`trusted-types`
  (vindo da `main`) **bloqueou todos os `innerHTML`** e zerou as listas.
  Removido de novo (já havia sido removido em 27/11 pelo mesmo motivo), com
  regressão em `test_unidade7_csp_headers.py`. UI reverificada: 85 linhas em
  Auditoria, 100 em Logs, zero erros.
- **202 passed** no recorte pós-merge; **78 passed** no recorte do hotfix.

## P2 — Verificação obrigatória (não substituível por pytest)

| # | Tarefa | Status |
|---|---|---|
| 15 | `/configuracoes`: salvar, preview de logo, lista de backups | FEITO (Playwright, screenshots em `Temp\opencode\fix-ux-20261129`) |
| 16 | `/auditoria` e `/logs` legíveis | FEITO (30 e 82 linhas; larguras 145/105/105/130/80/521 px) |
| 17 | Upload real + preparar/cancelar restauração pela UI | FEITO (`e2e_upload_ui_report.json`, zero erros de console) |
| 18 | `node --check`, `ruff`, `compileall`, pytest dos afetados | FEITO — **223 passed** no recorte, 100% das linhas novas cobertas nos módulos de aplicação (a única exceção é a linha de arranque do servidor, cuja função `waitress_serve_kwargs()` está testada) |

## Pendências que NÃO são código

- **CNPJ/telefone/e-mail da empresa** estão com valores de teste
  (`12.345.678/0001-90`, `(49) 99999-9999`, `teste@teste.com`). O usuário precisa
  digitar os valores reais em Configurações → Empresa.
- **ACL dos arquivos criados pelo serviço** (conta SYSTEM): o Explorer do usuário
  não abre `dados\backup\*.db.enc` nem `dados\folha_ponto.db`. Pela interface
  (download/caminho no servidor) funciona. Abrir esse acesso exige administrador
  e autorização explícita — não foi alterado.
- Cobertura **global** não foi re-medida nesta sessão; o resultado acima é do
  recorte dos módulos alterados.
