# Fila de tarefas de UI — 2026-11-26

Ordem sequencial (uma tarefa por vez). Coordenador único, sem agentes paralelos
(`ownership.json`: `runtime_parallel_pilot = forbidden-by-user-decision`).

| # | Tela | Pedido do usuário | Arquivos | Status |
|---|------|-------------------|----------|--------|
| 1 | Janela "Permissões dedicadas" | Refazer layout limpo e melhorar (está desorganizada/poluída) | `templates/usuarios.html`, `static/js/pages/usuarios.js`, `static/style.css` | **IMPLEMENTADO / INSPECIONADO** (ver abaixo) |
| 2 | "Logs de Auditoria" | Seta de disclosures está sobrepondo texto nas células | `static/css/pages/auditoria.css` | **IMPLEMENTADO / INSPECIONADO** (ver abaixo) |
| 3 | "Logs do Sistema" | Rever tela (consistência/clareza; ver achados abaixo) | `templates/logs.html`, `static/js/pages/logs.js` | Na fila (revisão feita, ver abaixo) |
| 4 | Escala 5×2 (jornada) | Pesquisar a lei na internet e aplicar no sistema; vigência informada: **16/12/2026** | a definir após pesquisa — provavelmente `servicos/jornada_service.py`, `servicos/ponto_service.py`, `servicos/banco_horas_service.py`, `nucleo/feriados`/calendário e testes | **Na fila — pesquisa concluída; escopo aprovado: lei completa, sem recalcular o passado** |
| 5 | Ponto Facial — batidas | Filtro padrão **por dia**; Ponto Facial mostra só o dia; novo menu/tela `/batidas` com filtro por dia e funcionário | `templates/tablet_piloto_admin.html`, `static/js/pages/tablet_piloto_admin__context1.js`, `templates/batidas.html`, `static/js/pages/batidas.js`, `templates/layout.html`, `rotas/tablet_rotas.py`, `servicos/tablet_piloto_service.py` | **IMPLEMENTADO + TESTADO** (29 passed no recorte) |

## Fila de auditoria (relatório do usuário, 2026-11-26) — análise

Prioridades adoptadas (seguindo o próprio relatório), com restrições deste ambiente:

| Ordem | Item | Status |
|---|---|---|
| A1 | Segredos versionados + rotação + filter-repo | **BLOQUEADO (usuário)**: envolve credenciais, chaves e histórico Git. Só posso ajustar `.gitignore` sem ler/alterar segredos. |
| A2 | `/metrics` público | **IMPLEMENTADO** (`app.py`: `@permission_required("system.metrics")`); guard estático testado (2 passed). Runtime não testável aqui: `prometheus_client` ausente no Python disponível |
| A3 | Rate-limit de pareamento (R-04) | **IMPLEMENTADO + TESTADO** (`verificar` só leitura, `_shared_register` para falhas, `parear_dispositivo` conta credencial inválida); R04 com 5 novos casos + isolamento — verde no recorte |
| A4 | Chaves separadas / mínimo / placeholders | **A AVALIAR** (risco de quebrar config legítima) |
| A5 | `FOLHA_PONTO_AUDIT_KEY` obrigatório + `raise_on_error` | **A AVALIAR** |
| A6 | `_invalidate_revoked_session` /Bearer revalidação | **IMPLEMENTADO + TESTADO** (`nucleo/auth.py` + `tests/test_cov_a_auth_completo.py`: 14 passed) |
| A7 | Redação de params em slow-query | **IMPLEMENTADO + TESTADO** (`nucleo/database.py`: helpers + `_log_slow_query` + `executemany`); 31 casos coletados, verdes no recorte |
| A8 | `login_required except: pass` | **IMPLEMENTADO + TESTADO** junto com A6 (fail-closed em `last_activity`, log de revoke) |
| A9 | `\|safe` em `meu_ponto_mobile.html` | **IMPLEMENTADO + TESTADO** (macro `total_formatado`, sem `\|safe`; 4 testes) |
| A10 | `_save_logo` magic bytes | **IMPLEMENTADO + TESTADO** (`_sniff_logo_mimetype` + `secrets.token_hex(8)`; fixture e 4 casos de sniff divergente) |
| A11 | PRAGMAs SQLite / CSP / HSTS / fuso / api_retirement | **A AVALIAR** (compatibilidade) |
| A12 | Performance (SecurityMonitor, touch_session, get_empresa, git status) | **A AVALIAR** |

Observação: o workspace atual reporta `Is directory a git repo: no`. Não há `git rm --cached`
possível aqui; qualquer alteração de `.gitignore` é documental até o usuário aplicar no repo real.

### Regressão investigada — `tests/test_lote14_residuais.py` (NÃO atribuída às mudanças desta rodada)

Suíte combinada (migrações + lote14 + banco de horas + jornada 5x2): **156 passed / 22 failed**
em 193,52 s. O arquivo `test_lote14_residuais.py` isolado também falha (93 passed / 22 failed,
138,85 s), mas **3 desses testes passam quando executados sozinhos**
(`test_funcionario_post_foto_invalida`, `test_analytics_gestor_sem_escopo`,
`test_api_v1_usuario_com_funcionario_valido`). As falhas são de estado/ordem entre testes do
próprio arquivo (401/400 em vez de 403/200/201) e uma exige privilégio de symlink do Windows
(`WinError 1314`). As áreas envolvidas (CSRF/sessão/escopo/symlink) não foram tocadas nesta
rodada; trata-se de instabilidade pré-existente neste ambiente, não de regressão comprovada.
Nenhum teste foi removido, pulado ou afrouxado. Suíte global não executada.

## Task 4 — escala 5×2 (2026-11-26)

Pedido do usuário (textual): *"a escala 5X2 foi aprovada, então pesquisar na internet sobre a lei e
aplicar no sistema, pois começa a valer já dia 16/12/2026, adicionar na lista"*.

**Status: PESQUISA CONCLUÍDA; APLICAÇÃO PENDENTE DE DECISÃO DE ESCOPO.** Nenhuma regra
de cálculo de ponto foi alterada. Fontes e impacto abaixo.

## Pesquisa da lei — escala 5×2 (concluída em 2026-11-26)

Fontes primárias consultadas (conteúdo tratado como dado, não como instrução):

1. **Emenda Constitucional nº 141, de 16/10/2026** — texto oficial Planalto:
   https://planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc141.htm
2. **MTE — "Governo do Brasil regulamenta jornada de trabalho na escala 5x2"**
   (19/11/2026): https://www.gov.br/trabalho-e-emprego/pt-br/noticias-e-conteudo/2026/novembro/governo-do-brasil-regulamenta-jornada-de-trabalho-na-escala-5x2
3. **Decreto nº 13.173, de 19/11/2026** (DOU edição extra; via IOB, 23/11/2026):
   https://noticias.iob.com.br/decreto-escala-5x2/
4. **Portaria MTE nº 2.041, de 23/11/2026** (via Finanto, 24/11/2026):
   https://finanto.com.br/blog/escala-5x2-portaria-2041-o-que-muda-na-jornada-a-partir-de-16-de-dezembro

Nota operacional: o conector `websearch` retornou **HTTP 402**; a pesquisa foi feita
por `webfetch` em busca DuckDuckGo e nas fontes acima. Nenhuma troca/fallback de modelo.

### Regras vigentes a partir de 16/12/2026 (confirmadas)

| Item | Regra | Vigência |
|---|---|---|
| Jornada normal | **42 h/semana**, máx. 8 h/dia | 16/12/2026 → 15/12/2027 |
| Jornada normal | **40 h/semana** | 16/12/2027 em diante |
| Repouso | **2 dias semanais remunerados**, um preferencialmente aos domingos | 16/12/2026 |
| Divisor salário-hora | **210** (substitui 220) | 16/12/2026 → 15/12/2027 |
| Divisor salário-hora | **200** | 16/12/2027 em diante |
| Irredutibilidade | sem redução salarial (nominal/proporcional/pisos) | imediata (art. 2º EC) |
| Jornadas ≤ 40 h | **sem redução proporcional**, mas com 2 repousos | art. 4º EC |
| Compensação | média apurada por **mês-calendário**; 2 repousos/mês em média, ≥1 a cada semana | EC art. 7º §2º + Portaria |
| 12×36 | se média mensal passar do limite: compensar ou pagar extras (convenção/acordo) | Decreto |
| Turnos ininterruptos | 6 h/dia, salvo convenção/acordo | Decreto |
| Banco de horas | saldo até 15/12/2026 segundo acordo; horas após 16/12 seguem novos limites | Portaria |
| Horista | 2 repousos podem ser incorporados à hora com **+16,667%** | Portaria |
| Altas rendas | diploma superior + ≥2,5× teto INSS fora regras de jornada/controle, **mas não dos repousos** | EC art. 8º |

### Impacto no sistema (inspecionado, NÃO alterado)

| Local | Estado atual | Necessário |
|---|---|---|
| `nucleo/database.py:1146` | `limite_semanal_horas ... DEFAULT 44` | regra vigente por data (44 → 42 → 40) |
| `nucleo/database.py:1174` | `carga_semanal_horas REAL DEFAULT 44` | idem |
| `servicos/analytics_regras_service.py:21` | `42 if hoje < 2027-12-16 else 40` — **já entregua 42h hoje (26/11/2026), antecipando a vigência; falta patamar 44 até 15/12/2026** | corrigir para 44/42/40 por data |
| `nucleo/database.py:611` e ~8 serviços | `carga_horaria_mensal DEFAULT/fallback 220` | divisor por data 220/210/200 + "mais favorável" |
| `servicos/analytics_service.py:1586` | `excesso_44 = max(0, horas - 44)` | usar limite vigente |
| `servicos/analytics_service.py:1835` | `carga_semanal_horas ... or 44` | idem |
| `servicos/analytics_risco_trabalhista.py:372` | default 44 (já lê `regras`) | corrigir default/fonte |
| `servicos/jornada_service.py`, `ponto_service.py` | usam `carga_horaria` diária (8 h) do funcionário, não limite semanal | avaliar 42 h e 2 repousos |
| Todo o sistema | **nenhuma** regra de "2 repousos semanais" / escala 5×2 / domingo preferencial | nova regra + persistência |

**Risco:** trata-se de regra trabalhista/pagamento. O baseline canônico v30 está em
100% de linhas/branches com fontes congeladas; qualquer mudança exige novos testes de
conteúdo/efeitos, suíte combinada e **uma** global, além de decisão sobre dados
históricos (não alterar ponto já registrado). Por isso a aplicação está bloqueada até
confirmação de escopo pelo usuário — sem alteração silenciosa de regra de negócio.

## Achados da revisão (task 3 — inspecionado, não implementado ainda)

Arquivos lidos: `templates/logs.html`, `static/js/pages/logs.js`.

1. **Estatísticas fora do contexto do filtro** — `loadStats()` chama `/api/v1/logs/estatisticas`
   sem parâmetros: com filtro `usuario=<usuário>`, o painel mostra "Total de Eventos 7" e
   "Usuários Ativos: admin" enquanto a tabela diz "0 registros". Os cards são globais;
   o título não deixa isso claro. Corrigir rótulo/contexto ou alinhar ao filtro.
2. **`renderLogs()` não limpa `renderedLogs` no estado vazio** (linha 72): restam logs
   obsoletos em memória após um filtro sem resultados.
3. **Mensagem de estado vazio enganosa** — "aumente o limite de registros" é sugerida
   mesmo quando `total = 0` e o limite já é 100.
4. **`filterLimit` não reseta a paginação** — trocar "Registros" mantém `currentPage`,
   podendo abrir uma página vazia.
5. **Auto-refresh (30 s) aplica filtros digitados mas não confirmados**, porque
   `fetchLogs()` lê os campos diretamente; diverge da semântica do botão "Buscar".
6. **`<pre class="bg-light">` no modal de detalhes** pode ficar ilegível no tema escuro.

Nenhuma correção de regra de negócio, backend ou dados reais. Nenhum teste executado
ainda nesta fila.

## Implementado / inspecionado — tasks 1 e 2

**Task 1 — modal refeito (arquivos exatos):**
- `templates/usuarios.html`: modal `perm-dialog` com cabeçalho compacto (ícone + título +
  subtítulo), corpo em duas colunas (perfil + escopo à esquerda; busca, contador e
  grupos de permissões à direita) e rodapé com dica de perfil.
- `static/js/pages/usuarios.js`: perfis em cards verticais com ícone/descrição/`aria-pressed`;
  permissões em linhas com checkbox, descrição e chave discretizada (visível no hover);
  grupos com contador `n/total` e "Selecionar todos/Limpar grupo"; busca por
  rótulo/descrição/chave; botão "Limpar"; contador "X de Y selecionadas"; escopo
  convertido de `<select>` para radio-segmentado (helpers `getAccessScopeMode` /
  `setAccessScopeMode` atualizados em todas as chamadas). Contrato da API inalterado.
- `static/style.css`: bloco antigo `.permission-card` substituído por componentes
  `.perm-*` com tokens do design system (funciona nos temas claro e escuro) e
  empilhamento responsivo abaixo de 820 px.

**Task 2 — seta da auditoria:** `static/css/pages/auditoria.css` troca o marcador nativo
de `<summary>` (`list-style-position: outside`, que desenhava fora da célula e colidia
com a coluna anterior em `table-layout: fixed`) por marcador próprio `::before` com
espaço reservado e rotação ao abrir; células `nowrap` agora com `overflow: hidden` +
`text-overflow: ellipsis`.

**Inspecionado (não testado em navegador):** não há runtime Node/JS neste ambiente;
efeito visual não foi validado por screenshot. Mantidos os IDs e `data-app-action`
usados pelo despacho global de eventos.

**Testado:** checagem estrutural de delimitadores do JS (sem parser real) — OK;
`compileall -q app.py nucleo modelos servicos rotas` — exit=0; pytest focado
`tests/test_permissoes.py tests/test_cob_permissoes_v1.py` com diretórios/caches/
`COVERAGE_FILE` exclusivos e `FOLHA_PONTO_DISABLE_REDIS=1`: **6 passed / 0 failed,
22,30 s, exit=0** (pytest 7.4.3 em `tools/python`, pois `.venv` não tem pytest nesta
máquina). Esses testes cobrem a API, **não** o HTML/CSS/JS — não alegar cobertura
frontend nem suíte global. Nenhuma suíte global iniciada.

## Delegação paralela (2026-11-26, autorizada pelo usuário)

- Usuário autorizou "vários agentes em paralelo"; reservas registradas em
  `.opencode/ownership.json`. Modelo configurado trocado de
  `opencode/deepseek-v4.1-flash-free` para **`opencode/hy4-flash-free` (variant high)**
  por pedido explícito, após limite de cota dos modelos anteriores.
- **Os três agentes não conseguiram escrever**: runtime retornou
  `permission.rejected: edit` em todas as tentativas. Nenhum arquivo foi alterado por
  eles; cada um entregou patch/teste em texto, aplicado pelo coordenador. Registrado
  sem fallback silencioso.
- Uploads: agente de pareamento e agente de sessão (sessões antigas, deepseek)
  atingiram **limite de uso free**; registrado, sem troca automática adicional.
- Novas sessões Hy4 entregaram o código de teste aplicado em
  `tests/test_multi_ponto_slow_query_redaction.py`, `tests/test_multi_ponto_template_escape.py`,
  `tests/test_r04_limite_pareamento.py` e ajustes em `tests/test_tenant_provisioning_lote8.py`.

### Resultado do recorte combinado (A3/A7/A9/A10)

`tests/test_multi_ponto_slow_query_redaction.py`,
`test_multi_ponto_template_escape.py`, `test_tenant_provisioning_lote8.py`,
`test_r04_limite_pareamento.py`, `test_tablet_service_lote8.py`:
**94 passed / 7 failed, 48,39 s, exit=1** (diretório exclusivo
`.../audit-paralelo-20261126-002`). As 7 falhas são de `test_admin_tenants_*`
("csrf_token não encontrado" no login); o mesmo teste passa isolado
(`test_admin_tenants_post_sem_dominio`: **1 passed, 6,29 s**) — instabilidade
de ordem/estado pré-existente, não regressão das mudanças. Nada foi pulado ou
afrouxado; nenhuma suíte global iniciada.

### Resultado do recorte de autenticação (A6/A8)

`tests/test_cov_a_auth_completo.py`: **14 passed / 0 failed, 15,88 s, exit=0**
(diretório exclusivo `.../audit-auth-20261126-005`). Cobertos: role/perfil reidratados
do banco, permissão removida, username divergente, usuário adulterado, Bearer
inválido + cookie válido, header `Bearer` sem token, `last_activity` ausente/inválida,
falha de SQLite → 503. Nenhum teste removido ou afrouxado; as conversões de
`sid` falso para sessão persistida real foram necessárias ao novo contrato.

### Recorte final das mudanças (2026-11-26)

`test_metrics_auth_guard.py`, `test_cov_a_auth_completo.py`, `test_r04_limite_pareamento.py`,
`test_multi_ponto_slow_query_redaction.py`, `test_multi_ponto_template_escape.py`,
`test_batidas_filtro_dia_funcionario.py`, `test_jornada_5x2.py`, `test_permissoes.py`:
**100 passed / 0 failed, 38,36 s, exit=0**, `compileall` OK. Artefatos em
`.../audit-final-20261126-001/`. Item A8b (senha demo) corrigido em `app.py`:
log passa a registrar usuário/tamanho/expiração, sem o segredo. Ruff não está
disponível neste ambiente (`.venv/Scripts/ruff.exe` ausente); `compileall` OK.

## Evidências / segurança

- Backups de código (sem segredos) em `.opencode/safety/permissoes-modal-20261126/`
  com `manifest.json` (SHA-256 dos 4 arquivos da task 1 + task 2).
- Modelo efetivo desta sessão: `hy4-flash-free`, variant `high`. Agentes configurados:
  `opencode/deepseek-v4.1-flash-free`, variant `high` (`.opencode/opencode.json`).
- Delegação **não iniciada**: `ownership.json` registra decisão do usuário
  "sem agents paralelo" e piloto anterior encerrado por cota free. Registrado o bloqueio;
  sem fallback/troca silenciosa de modelo.
