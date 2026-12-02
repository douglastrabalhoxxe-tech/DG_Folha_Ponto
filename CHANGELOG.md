# Histórico de versões

## 2026-12-02 - Lote G, sublote G2 (tablet): sync extraído para `servicos/tablet/`

- Novo pacote `servicos/tablet/` com `sync.py` (`registrar_sync`, listagens e
  histórico APK) e `_shared.py` com helpers puros. A fachada preserva nomes,
  assinaturas, autoridade, SQL, criptografia e efeitos; colaboradores são
  resolvidos tardiamente para evitar ciclo e manter monkeypatches.
- Os testes cobrem caracterização, autoridade, persistência, listagens, APK,
  late binding e API da fachada. Os `noqa: F401` foram substituídos por
  atribuições explícitas de reexport.
- Integração: **92 passed** nos antigos arquivos problemáticos e
  **290 passed em 382,50 s** no recorte amplo, sem shims. Ruff e compileall
  limpos. Evidência em `docs/EVIDENCIAS_G2_TABLET_SYNC_2026-12-02.md`.

## 2026-12-02 - Lote G, sublote G8: compressão e limite de respostas extraídos

- Novo `nucleo/app_responses.py` com `_compress_static_response` e
  `_limit_response_body`, reexportados por `app.py` sem alterar hooks ou a ordem
  de execução. `app.py` deixou de importar `gzip` diretamente.
- G8 + helpers/auth + streaming + snapshot + headers: **28 passed em 32,51 s**.
  Gzip, respostas 413 e streams SSE sem tamanho declarado continuam preservados.
  Ruff e compileall limpos. Evidência em `docs/EVIDENCIAS_G8_APP_RESPONSES_2026-12-02.md`.

## 2026-12-02 - Lote G, sublote G7: versionamento de assets extraído de `create_app`

- Novo `nucleo/app_assets.py::static_asset_version` com SHA-256 de conteúdo e
  fallback seguro para ausência/diretório/traversal. O `version_cache` e
  `inject_asset_version` permanecem em `create_app`, preservando isolamento por
  instância e o snapshot de context processors.
- Teste direto cobre hash, reuso/mudança de cache e recusas; todos os contratos
  E3, snapshot, app/lote7 e headers somam **33 passed em 45,63 s**. Ruff e
  compileall limpos. Evidência em `docs/EVIDENCIAS_G7_APP_ASSETS_2026-12-02.md`.

## 2026-12-02 - Lote G, sublote G6: registry Prometheus extraído de `create_app`

- Novo `nucleo/app_metrics.py` com `build_prometheus_metrics()` e o dataclass
  `PrometheusMetrics`, criando registry, contadores e gauges na mesma ordem do
  boot. Hooks e rota `/metrics` permanecem em `app.py`, preservando o snapshot.
- O registrador SQLite do F3 foi reexportado por atribuição explícita, sem
  supressões ou `__all__`; o teste confirma identidade e amostras reais após
  incrementos/observação.
- **27 passed** no recorte principal e **53 passed** na regressão de app.
  Ruff e compileall limpos. Evidência em `docs/EVIDENCIAS_G6_APP_METRICS_2026-12-02.md`.

## 2026-12-02 - Lote G, sublote G2 (analytics): helpers puros extraídos

- Novo `servicos/analytics_converters.py` com `_as_mapping`, `_as_mapping_list`,
  `_as_float` e `_as_int`, reexportados por `servicos/analytics_service.py`.
  Classe, SQL, filtros, consumidores e comportamento permanecem inalterados;
  os testes confirmam identidade dos objetos (`is`) e imports antigos.
- O fixture de `test_analytics_service_lote6.py` foi corrigido de
  `carga_horaria=44` para `8`, respeitando a guarda de jornada diária da
  migração 24, sem afrouxar nenhuma asserção.
- Recorte amplo final: **199 passed em 265,75 s**, sem shims. Ruff e compileall
  limpos. Evidência em `docs/EVIDENCIAS_G2_ANALYTICS_EXTRACTION_2026-12-02.md`.

## 2026-12-02 - Lote F, sublote F4: suíte mais rápida sem perder cenário (T-06/T-08)

- `test_jobs_lease_perdido_na_conclusao` passou de 17,738 s para 3,742 s
  (**−78,9%**) com eventos explícitos, mantendo o lease real de 3 s e todas as
  asserções. `test_jobs_worker_backoff_idle_e_excecao` caiu 70,7% com espera
  limitada por chamadas; `close_all_connections` caiu 91% com eventos.
- O teste do pool ganhou a asserção `fechou_minha is False`, antes apenas
  calculada. Duas regressões novas provam que o pool hostil é detectado e que,
  sem o evento do lease, o cenário não exercita a mesma corrida.
- Integração sem shims: **143 passed em 152,64 s**. Ruff e compileall limpos.
  `test_cobertura_extra.py` não foi modificado por risco temporal documentado.
  Evidência em `docs/EVIDENCIAS_F4_TEST_PERFORMANCE_2026-12-01.md`.

## 2026-12-02 - Lote G, sublote G5: Swagger extraído de `create_app`

- Nova `nucleo/app_docs.py::configure_app_docs(app)` concentra a configuração
  Flasgger/Swagger, chamada no mesmo ponto do boot. Rotas, filtros,
  security definitions e `OPENAPI_DEFINITIONS` permanecem iguais; nenhum hook
  ou permissão foi alterado.
- O teste com sessão admin real comprova HTTP 200, `swagger=2.0`, título/versão,
  `BearerAuth`, `CookieSession`, paths e igualdade exata das definições OpenAPI.
  O snapshot de `create_app` permanece válido.
- Após o boot do G3, G4+G5 passaram com **111 passed em 53,34 s**, sem shims.
  Ruff e compileall limpos. Evidência em `docs/EVIDENCIAS_G5_APP_DOCS_2026-12-02.md`.

## 2026-12-02 - Lote G, sublote G4: helpers de migração extraídos sem mudar o runner

- Novo `nucleo/migrations_support.py` com `_retry_locked`,
  `_ensure_schema_migrations_table` e `_record_applied_migration`, reexportados
  por `nucleo.migrations`. Ordem das migrações, SQL/schema, SAVEPOINT,
  atomicidade, retry/backoff e erros não-lock preservados.
- O teste de imutabilidade foi endurecido para `FrozenInstanceError`, e a lista
  esperada inclui a migração 24 (`numeric_guards`), mantendo 012 ausente.
- Após o boot do G3, G4+G5 passaram com **111 passed em 53,34 s**, sem o shim
  `g4wincompat.py`. Ruff e compileall limpos. Detalhes em
  `docs/EVIDENCIAS_G4_MIGRATIONS_SUPPORT_2026-12-02.md`.

## 2026-12-02 - Lote G, sublote G3: validação extraída e boot restaurado

- `validate_managed_path`, `validate_sql_identifier` e `_approved_path_roots`
  foram extraídos para `nucleo/database_validation.py`, com reexport/delegação
  no módulo antigo e contrato de monkeypatch preservado.
- Regressões da delegação corrigidas: literal de separadores absolutos e
  `import re`. O caminho padrão volta a importar sem `ValueError`; **caminho
  relativo continua recusado**, traversal/UNC/device e raízes aprovadas não foram
  afrouxados. O `__all__` restritivo foi descartado e o script one-off que
  reescrevia `database.py` foi removido após backup.
- Validação independente sem shims: **47 passed, 112 deselected em 15,58 s**;
  Ruff e compileall limpos. Detalhes em
  `docs/EVIDENCIAS_G3_DATABASE_VALIDATION_2026-12-02.md`.

## 2026-12-01 - Lote F, sublote F3: gauge de conexões SQLite por thread (PE-06/AR-07)

- `open_connection_count()` lê o registry real sob lock e conta apenas conexões
  cujas threads estão vivas, sem fechar/remover conexões nem expor caminhos ou
  objetos. `folha_ponto_sqlite_connections` usa `Gauge.set_function`, portanto
  **cada scrape recalcula** o valor no registry Prometheus já existente.
- Testes provam abertura por thread, exclusão de thread morta mesmo com entrada
  residual, recálculo por scrape, ausência de dados sensíveis no payload e
  fechamento normal no teardown Flask. O limite operacional ≈8–10 e alerta
  recomendado acima de ~2× (16–20) está documentado, não instalado em infra.
- Implementação por agente paralelo; integração independente repetiu
  **78 passed em 29,97 s** e o snapshot de `create_app` (**3 passed**). Ruff e
  compileall limpos. Evidência em `docs/EVIDENCIAS_F3_SQLITE_CONNECTIONS_2026-12-01.md`.

## 2026-12-01 - Lote G, sublote G1: caracterização estrutural de `create_app`

- O golden estava obsoleto e falhava em `before_request`. A comparação completa
  identificou apenas o guard de upload de restore e as novas rotas de backup /
  POST de empresa; **nenhuma inversão de hooks** foi encontrada.
- `tools/snapshot_app.py` foi versionado e o golden atualizado com a baseline
  explícita. Novos testes provam que trocar a ordem dos dois primeiros hooks
  falha (`mudou: before_request`) e que senhas/chaves não aparecem no snapshot.
- **3 passed** no snapshot e **61 passed em 51,25 s** no combinado de app.
  Nenhuma refatoração de boot foi feita ainda. Evidência em
  `docs/EVIDENCIAS_G1_APP_SNAPSHOT_2026-12-01.md`.

## 2026-12-01 - Lote F, sublote F2: N+1 medido em anomalias (PE-04)

- **Medição com 10 e 100 funcionários sintéticos:** `obter_analise_anomalias`
  executou **5 queries nos dois casos**, retornando 10/100 anomalias. O tempo
  (0,0336→0,0835 s) e as chamadas Python cresceram de forma aproximadamente
  linear; não há evidência de N+1 ou O(n²) que justifique reescrever agrupamento.
- **Sem alteração de aplicação.** `tests/_query_budget.py` conta SQL real e o novo
  contrato verifica o fluxo [5, 5], além de provar que um exemplo intencional
  N+1 é detectado com `AssertionError`.
- **3 passed em 7,18 s**; Ruff e compileall limpos. Evidência em
  `docs/EVIDENCIAS_F2_QUERY_BUDGET_2026-12-01.md`.

## 2026-12-01 - Lote F, sublote F1: invalidação Redis com SCAN + UNLINK (PE-02)

- `invalidate_pattern` deixa `KEYS` bloqueante e passa a `scan_iter(count=500)`
  com remoção em lotes de 500 por `UNLINK`; `DELETE` só como fallback para
  servidor antigo. Tipo inválido, métricas e fallback local em `RedisError`
  permanecem cobertos.
- **1.200 chaves sintéticas:** remoção em **500+500+200**, preservação de
  `outro:x` e zero chamadas a `KEYS`, tanto com UNLINK quanto no fallback.
- **52 passed em 16,19 s** na família de cache; controle negativo real ao
  reintroduzir `KEYS`: **2 failed**, com restauração. Ruff e compileall limpos.
  Evidência em `docs/EVIDENCIAS_F1_CACHE_SCAN_2026-12-01.md`.

## 2026-12-01 - Lote E, sublote E8: axe-core em 20 telas, zero violações A/AA

- **Medição real:** `axe-core@4.14.1` em Chromium, WCAG A/AA, aplicação e banco
  sintéticos. A CSP bloqueou a injeção inline e foi preservada; o script foi
  servido same-origin só no processo de teste. `/saude` (404) foi substituída por
  `/sistema/saude`, sem descartar telas.
- **56 violações iniciais:** 36 `label-content-name-mismatch`, 9 contraste, 8
  `link-name`, 3 `button-name`. KPIs deixaram de ocultar texto visível atrás de
  `aria-label` resumido; notificações passaram a anunciar `N não lidas`; controles
  só-ícone ganharam nomes contextuais. Tokens de contraste foram alinhados ao
  design system (`#146c2e`, `#6b4f00`, outline e KPIs), sem mudar layout.
- **Resultado:** **20/20 telas HTTP 200 e 0 violações**, `pageerrors: []`, após a
  trajetória medida 56 → 20 → 0.
- **Testes:** um cenário de dashboard foi corrigido para consultar mês/ano do
  próprio registro na virada de mês; o mesmo combinado terminou
  **274 passed em 374,10 s**. Controle negativo real **1 failed / 3 passed**;
  Ruff, compileall, `node --check` e ESLint (0 erros) limpos. Evidência em
  `docs/EVIDENCIAS_E8_2026-12-01.md`.

## 2026-12-01 - Correção: logout do portal redireciona para `/login`

- `funcionario_app_logout` agora termina em `url_for("login")`, e não mais em
  `funcionario_app_login`. Revogação e limpeza da sessão permanecem iguais.
- O fluxo existente foi endurecido para exigir `Location: /login`; reproduziu
  **1 failed** antes da correção e passou depois. Combinado de portal/auth:
  **82 passed em 178,89 s**. Detalhes em `docs/CORRECAO_LOGOUT_PORTAL_2026-12-01.md`.

## 2026-12-01 - Lote E, sublote E7: tolerância informada sem mudar o cálculo (P-01)

- **Regra preservada:** `aplicar_tolerancia` mantém `min(marcações×5, 10)` e
  retorna `(valor_final, minutos_abatidos)`. `calcular_mensalista_dia` e
  `build_ponto_days` agora expõem `tolerancia_aplicada_min: {extras, faltas}`.
  Os valores oficiais de `total`, `extras_50_min`, `extras_100_min` e
  `faltas_min` permanecem idênticos.
- **Visibilidade:** o PDF do espelho mostra, apenas quando há abatimento, uma
  linha como `Tolerância: extras 8 min; faltas 3 min`. O Swagger documenta o novo
  objeto aditivo. Nenhuma regra de pagamento, banco de horas ou aceite mudou.
- **Testes:** 6 casos do plano + cálculo/`days`/PDF/Swagger; **33 passed** no
  recorte inicial e **185 passed em 147,18 s** no combinado de ponto, banco de
  horas, jornada, relatórios, OpenAPI e app. Controle negativo real
  **2 failed / 8 passed**; Ruff e compileall limpos.
- Evidência completa em `docs/EVIDENCIAS_E7_2026-12-01.md`.

## 2026-12-01 - Lote E, sublote E6: ESLint 9 e portão de zero erros no frontend

- **Infraestrutura nova:** `eslint.config.js` (flat config), `package.json` e
  lockfile com `eslint@9.39.5`/`globals@17.15.0` exatos. Scripts
  `lint:js` (completo) e `lint:js:errors` (portão). `npm ci` instalou 87 pacotes
  com **0 vulnerabilidades** reportadas.
- **Medição:** primeira execução com **134 erros** de `no-undef`; após declarar
  as 10 globais cuja origem foi verificada, resultado **0 erros**. Permanecem
  **107 warnings** (106 `no-unused-vars`, 1 `eqeqeq`), visíveis e sem
  `--max-warnings=0` ou exclusões de `pages/**`.
- **CI:** job `JavaScript (ESLint)` com Node 22, `npm ci` e
  `npm run lint:js:errors`. Contratos de teste impedem desligar regras, excluir
  páginas, usar versões flutuantes ou remover a proibição de `__nativeFetch`.
- **Validação:** controle negativo real com global inexistente → **1 error**;
  20 passed em 2,68 s; Ruff, compileall, `node --check` e parse YAML limpos.
  Evidência em `docs/EVIDENCIAS_E6_2026-12-01.md`. Execução remota da CI não é
  antecipada como fato neste registro.

## 2026-12-01 - Lote E, sublote E5: JS-09 medido e erro HTTP corrigido em auditoria

- **Medição corrigida antes do refactor:** a heurística inicial apontava 103/174
  call sites, mas já existiam `appReadJson` e `readJson` locais validando HTTP.
  A revisão final encontrou 163 call sites, 158 com tratamento e apenas 5
  candidatos: três `data:` URLs, um wrapper que retorna `Response` de propósito e
  **um caso real** em `pages/auditoria.js`.
- **Sem helper duplicado:** `auditoria.js` passa de `r.json()` para
  `appReadJson(r)`, aproveitando a validação e o erro v1 já existentes. Sucesso e
  paginação ficam inalterados; erros HTTP agora seguem para o `catch` com a
  mensagem do servidor.
- **Chromium real:** 200 renderiza 1 linha e 0 toasts; 403 apresenta
  `Erro ao carregar logs: Sem permissão sintética` (além do aviso global do
  `robustFetch`, preservado), com `pageerrors: []`.
- **Testes:** 1 passed, controle negativo **1 failed** e combinado
  **70 passed em 52,77 s**. Ruff, compileall e `node --check` limpos. Evidência
  em `docs/EVIDENCIAS_E5_2026-12-01.md`.

## 2026-12-01 - Lote E, sublote E4: autenticação do quiosque mapeada e sync sem timeout curto

- **JS-11:** as 16 rotas sinalizadas pelo scanner foram revisadas nos serviços e
  classificadas por autoridade efetiva: dispositivo pareado, quiosque fixo,
  código de pareamento, token de comando ou sessão do portal. `_DEVICE_AUTH_ENDPOINTS`
  já era a classificação canônica da camada v1; o “SEM AUTH VISÍVEL” era limite da
  heurística, não conclusão de rota aberta.
- **Decisão de segurança:** não se aplicou `credentials:'omit'` globalmente, pois
  fotos têm fallback legítimo para `tablet.manage` e batidas do portal dependem
  da sessão do funcionário. Credenciais no corpo e validações backend foram
  preservadas.
- **JS-13:** `fetchSyncApi` passa a usar **120 s** e `silent: true`; polling e
  resultado de comandos remotos usam o mesmo wrapper, mantendo cancelamento pelo
  chamador. A cópia Android e o manifesto foram atualizados (162.426 bytes,
  SHA-256 `7e1f49be6a4a…`).
- **Evidência real:** resposta de **16 s** concluída no Chromium (16.019,8 ms),
  falha de rede propagada com **0 toasts** e `pageerrors: []`. Com sessão admin,
  credencial inválida recebeu **403 nas três rotas** e não consumiu o comando;
  a credencial correta retornou 200 e o comando esperado.
- **Testes:** 3 passed; controle negativo **2 failed / 1 passed**; combinado de
  tablet/offline/E3/E4 **169 passed em 204,09 s**. Ruff, compileall e
  `node --check` limpos. Detalhes em `docs/EVIDENCIAS_E4_2026-12-01.md`.

## 2026-12-01 - Lote E, sublote E3: assets por hash e quiosque offline corrigido

- **PE-05/A-06:** `static_asset_version` deixa de usar `mtime` em segundos e
  passa a usar os 12 primeiros hexadecimais do **SHA-256 do conteúdo**, com cache
  por assinatura de arquivo. Ausência/path traversal não gera mais versão pelo
  relógio. O cache imutável agora exige o parâmetro `v` real; `?notv=1` não é
  mais confundido com versionamento.
- **Cópia única do controller:** removido `tablet_ponto__context1.js` da árvore
  web, do pacote offline Android, do gerador e do manifesto. A cópia vigente
  `_v26.js` permanece com hash/tamanho conferidos. Redução de **151.672 bytes**
  em cada árvore.
- **Bug offline real reproduzido e corrigido:** antes, `/tablet/ponto` voltava
  offline com HTML 200, mas `KioskOfflineFace` estava indefinido e o controller
  versionado não estava no cache. O service worker `v19` agora extrai do HTML as
  URLs `/static/...?...v=<hash>` e as pré-cacheia individualmente; APIs seguem
  fora do cache. Depois da correção, o reload offline executa o controller,
  encontra a URL no `CacheStorage` com status 200 e renderiza o pareamento.
- **Testes:** reprodução inicial **4 failed / 1 passed** → **6 passed**;
  combinado **108 passed em 123,56 s** e páginas/views **6 passed em 36,18 s**.
  Ruff, compileall e `node --check` limpos. Evidência completa em
  `docs/EVIDENCIAS_E3_2026-12-01.md`.
- **Limite:** APK não recompilado (SDK ausente); validação do pacote foi estática
  e o teste offline foi feito em Chromium com banco sintético, sem biometria real.

## 2026-12-01 - Lote E, sublote E2c: zero campos sem nome acessível nos templates

- **UX-01/UX-02/UX-03 zeradas no detector:** os 50 campos restantes foram
  tratados — 33 labels visuais associados e 16 controles dinâmicos/filtros com
  nome contextual. A trajetória medida foi **157 → 103 → 50 → 0**.
- **Falso positivo corrigido com precisão:** o detector ignora apenas controles
  técnicos com `aria-hidden="true"` **e** `tabindex="-1"` (username para
  gerenciador de senhas). Campo `aria-hidden` ainda focável continua sendo
  reportado e tem teste negativo.
- **Catraca zerada:** o orçamento por arquivo ficou vazio; qualquer novo campo
  sem nome em qualquer template falha. Controle negativo real: **1 failed /
  3 passed**, com restauração byte a byte.
- **Chromium real:** 16 rotas responderam 200 e os **160 controles** renderizados
  ficaram nomeados. A seed cobriu 4 metas, 9 etapas de onboarding e 1 revisão de
  contingência; `pageerrors: []`.
- **Testes:** 4 passed no detector/catraca e **181 passed em 400,02 s** no
  combinado de páginas, relatórios, fechamento, vales, contingência, tablet,
  auth e analytics. Ruff e compileall limpos. Evidência em
  `docs/EVIDENCIAS_E2C_2026-12-01.md`.
- **Limite:** não é certificação axe-core de contraste/ordem de foco nem varredura
  de todo campo criado por JS; essa etapa permanece separada.

## 2026-12-01 - Lote E, sublote E2b: perfil, configurações e funcionários acessíveis

- **53 campos corrigidos:** `perfil.html` **21→0**, `configuracoes.html` **18→0**
  e `funcionarios.html` **14→0**. Foram 50 labels visíveis associados por `for`
  e três nomes específicos por `aria-label` (mês/ano do desconto do vale e ano
  dos feriados), após revisão manual das associações ambíguas.
- **UX-04 parcial:** cinco campos CPF/CNPJ (`cfg-cnpj`, `mf-cpf`, `mf-cnpj`,
  `ep-cpf`, `ep-cnpj`) receberam `inputmode="numeric" autocomplete="off"`, com
  teste específico contra regressão.
- **Total medido: 103 → 50.** A catraca exata foi reduzida no mesmo commit;
  nenhum limite foi ampliado e os 50 casos restantes continuam explícitos.
- **Chromium real:** `/perfil/<fid>`, `/configuracoes` e `/funcionarios`
  responderam 200 e renderizaram 24/26/23 controles, **todos nomeados**. Todos os
  53 IDs foram encontrados; os cinco atributos UX-04 foram confirmados no DOM e
  `get_by_label("Nome *")` resolveu `mf-nome`. `pageerrors: []`.
- **Testes:** 4 passed no detector/catraca; controle negativo UX-04 real
  **1 failed / 3 passed**; combinado de funcionários/perfil/configurações/CSP
  **154 passed em 321,45 s**. Evidência em `docs/EVIDENCIAS_E2B_2026-12-01.md`.

## 2026-12-01 - Lote E, sublote E2a: nomes acessíveis nos formulários de analytics

- **Detector e cenário corrigidos sem afrouxar teste.** A medição real encontrou
  **157** campos sem nome acessível; o baseline histórico `25` era o placeholder
  `ADAPTAR` do relatório e o detector importado pelo teste não estava versionado.
  `tools/check_form_labels.py` agora é versionado, reconhece destinos `label for`
  em qualquer elemento e tem testes sintéticos positivos/negativos. A antiga
  comparação global virou **catraca exata por arquivo**, com orçamento zero para
  arquivos não listados e redução obrigatória a cada correção.
- **`analytics/gestao.html`: 28 → 0.** Os 28 labels visíveis de regras, escalas e
  justificativas foram associados aos campos por `for`, sem mudar texto, valores
  ou layout.
- **`analytics/gestao_avancada.html`: 26 → 0.** 17 labels visíveis associados e 9
  controles dinâmicos de anomalias/alertas receberam `aria-label` com o contexto
  da anomalia/alerta.
- **Total medido: 157 → 103.** As 103 ocorrências restantes continuam explícitas
  na catraca; nenhuma foi excluída ou reclassificada como aceitável.
- **Evidência no Chromium:** as duas telas responderam 200 e renderizaram 33/46
  controles, **todos com nome acessível**. A seed sintética produziu 1 anomalia e
  10 alertas, cobrindo também os controles dinâmicos; `get_by_label` resolveu o
  campo pela computação de acessibilidade e houve **0 pageerrors**.
- **Testes:** 3 passed no detector/catraca; controle negativo real **1 failed /
  2 passed**; combinado de analytics/CSP/frontend **56 passed em 75,21 s**. Ruff
  e compileall limpos. Detalhes em `docs/EVIDENCIAS_E2A_2026-12-01.md`.

## 2026-12-01 - Lote E, sublote E1: JS medido antes de mexer e superfície de bypass removida

- **JS-05 / JS-06 / JS-08 medidos, não reproduzidos.** Como o próprio relatório
  (§9.4) manda, a medição veio antes do código: `/tablet/ponto` — a tela de
  quiosque citada — foi instrumentada em Chromium real (com `add_init_script`)
  contando `setInterval` vivos, `addEventListener` e `MutationObserver`. Banco
  **sintético** (`set_db_path_for_testing` + `init_db` + `TESTING`). Resultado:
  **4 timers / 54 listeners / 1 observer, idênticos** na carga, em 5 ciclos
  `offline → online` e após `reload`; `pageerrors: []`. O app é multi-página e o
  `init` não reexecuta em reconexão, então **não há vazamento a corrigir** e o
  helper `FolhaLifecycle` **não** foi introduzido (seria complexidade sem defeito).
- **JS-07:** `console.log/debug/info/trace` em `static/js` = **0**; fecha por
  medição e vira ratchet de teste.
- **JS-12:** `static/js/app-core.js` expunha `window.__nativeFetch` — um `fetch`
  sem CSRF, sem timeout e sem retry. A exposição foi removida; o binding
  `nativeFetch` continua **local**, base do `robustFetch`. Prova em Chromium:
  `typeof window.__nativeFetch === "undefined"` e `window.fetch` segue 200.
- **JS-02:** `showConfirm`/`showPrompt` devolviam foco sem checar se o elemento
  ainda estava no DOM. Agora a devolução é guardada por
  `document.contains(previousFocus)`. Prova em Chromium: com o elemento presente
  o foco volta (`activeElement.id == "gatilho"`); com o elemento removido durante
  o overlay resolve normalmente, sem exceção.
- **6 testes novos** em `tests/test_e1_frontend_hardening_20261201.py` (inclui
  ratchet contra `__nativeFetch` e `console.log`). **Controle negativo real**:
  reintroduzir os dois defeitos → **3 failed / 3 passed**. Combinado de
  regressão de frontend: **43 passed**. `node --check` OK. Evidência em
  `docs/EVIDENCIAS_E1_2026-12-01.md`.
- **Pendente neste lote:** JS-09 (`fetch` sem `response.ok` — **103 de 174** call
  sites, refactor amplo para sublote próprio), JS-11/JS-13 (dependem de N-02) e
  ESLint de §9.6.

## 2026-12-01 - Lote D, sublote D5: CSP endurecida (S-02 e S-04)

- **S-02:** `style-src-attr` passa de `'unsafe-inline'` para `'none'`. Medido no
  Chromium real: a diretiva só governa o **atributo** `style` e
  `setAttribute('style')`; as ~42 atribuições `.style.*` (CSSOM) continuam
  aplicando. O único atributo inline da aplicação
  (`static/js/aceite-camera-capture.js`) virou a classe `.aceite-cam-icon-static`.
- **S-04:** `frame-src` deixa de liberar o host inteiro do Google e passa a
  `https://maps.google.com/maps` + `https://www.google.com/maps`. Medição
  decisiva: o embed de `maps.google.com/maps` **redireciona o próprio frame**
  para `www.google.com/maps/embed`; sem esse caminho o mapa não carrega
  (`chrome-error`). Cargas diretas em `/search` e na raiz seguem bloqueadas.
- **Bug de produção corrigido:** o `<style>` injetado por
  `aceite-camera-capture.js` era **bloqueado por `style-src-elem`**, deixando o
  overlay de captura facial do aceite sem layout. As 130 linhas de CSS foram
  movidas para `static/css/pages/aceite_camera.css` (servida por `'self'`),
  linkada em `templates/funcionario_app_espelho.html`. Paridade verificada por
  script: **121/121 declarações e 35/35 seletores preservados**.
- **11 testes novos** em `tests/test_d5_csp_hardening_20261201.py`, incluindo
  ratchet contra `createElement('style')`/`setAttribute('style')` em `static/js`
  e contra atributo `style=` em templates. A asserção antiga de
  `test_unidade7_csp_headers.py` foi **endurecida** (exigia o host por substring).
- **Evidência de navegador:** folha carregada (200, 37 regras), classe computando
  `background: rgba(0,0,0,0)` e `pointer-events: none`, shell em
  `position: fixed`/`display: flex`, `window.capturarFotoFacialAceite` como
  função, **0 violações de CSP** e **0 respostas 4xx/5xx**.
- **82 passed** (CSP + infra + latência de headers + CF visitor), **17 passed**
  (unitários/lote17) e **46 passed** (portais que renderizam o espelho). Ruff e
  compileall limpos. Evidência em `docs/EVIDENCIAS_S02S04_2026-12-01.md`.

## 2026-12-01 - Lote D, sublote D4: invariante do superadmin travado por teste (P-06/S-05)

- **Sem alteração de aplicação.** O comportamento já era intencional e
  documentado; o sublote apenas impede regressão.
- **6 testes novos** em `tests/test_p06_superadmin_invariants_20261201.py`:
  `add_usuario` recusa `admin`/`"  admin  "`/`"ADMIN"`; usuário comum não pode
  ser renomeado para `admin`; `get_usuarios()` não lista `admin` mas ele existe
  na base; `delete_usuario_audited`/`delete_usuario` recusam admin; 
  `replace_access_policy` recusa admin e não altera permissões nem `profile_key`;
  reenvio do próprio admin com o mesmo nome continua permitido.
- **Controle negativo real:** removidas temporariamente as três guardas →
  **4 failed / 2 passed** (os 2 que passam são os que não dependem delas),
  arquivo restaurado com árvore limpa.
- **109 passed / 0 failed / 0 errors / 0 skipped** em 232,72 s no combinado de
  6 arquivos. Ruff limpo. Evidência em `docs/EVIDENCIAS_P06_2026-12-01.md`.

## 2026-12-01 - Lote D, sublote D3: Flask só como tipo, schema em lista fechada e marcador de teste

- **A-03:** `servicos/security_monitor.py` não importa mais `Flask` em runtime
  (`from __future__ import annotations` + `if TYPE_CHECKING`). Os quatro
  serviços que usam `current_app`/`has_request_context` tiveram o requisito de
  *app context* documentado no docstring.
- **P-10:** prefixo de schema do tablet passa a vir de lista fechada
  (`{"": "", "tablet_store": "tablet_store."}`); schema desconhecido levanta
  `ValueError` antes de montar SQL, em vez de interpolar o valor.
- **DB-03:** `set_db_path_for_testing` exige `FOLHA_PONTO_TESTING=1`, definido
  pelo `tests/conftest.py`; uma varredura AST confirma que nenhum arquivo de
  produção chama a função.
- **15 testes novos** em `tests/test_d3_hardening_20261201.py`.
- **182 passed / 0 failed / 0 errors / 0 skipped** em 127,09 s no combinado de
  17 arquivos; linhas alteradas com cobertura total no recorte; Ruff e
  compileall limpos. Evidência em `docs/EVIDENCIAS_D3_2026-12-01.md`.

## 2026-12-01 - Lote D, sublote D2: teste de camadas que realmente inspeciona (A-02arq)

- O `tests/test_arquitetura_camadas.py` existente era **no-op**: `ROOT` apontava
  para `tests/`, onde não existem `modelos/`, `nucleo/` ou `servicos/`. Com a
  raiz correta, a varredura expõe **10 pares** de inversão de camada que estavam
  fora da lista de dívida.
- `ROOT` corrigido; `DIVIDA_CONHECIDA` passa a conter a dívida real (só pode
  encolher) e dois testes novos impedem regressão do caminho e dívida órfã.
- O próprio detector ganhou testes em árvore sintética: import no topo **e**
  import adiado são marcados; fluxo permitido e import relativo não são.
- `modelos/assinatura_model.py`: removido `from servicos import ponto_service`
  do topo; o único uso passou a import adiado em `calcular_hash_espelho`
  (comportamento idêntico, sem carregar `servicos` no import do modelo).
- Não foi movido `build_ponto_days` para `nucleo/`: ele consulta modelos, então
  a extração criaria uma inversão pior. Decisão registrada.
- **23 passed / 0 failed / 0 errors / 0 skipped** em 36,79 s; controle negativo
  real (arquivo probe em `modelos/`) reprovou o teste como esperado e foi
  removido. Ruff e compileall limpos. Evidência em
  `docs/EVIDENCIAS_A02ARQ_2026-12-01.md`.

## 2026-12-01 - Lote D, sublote D1: ciclo de vida de `get_db()` e vazamento no pool (A-04)

- Revalidada a premissa do A-04: `get_db()` **não** é uma segunda API de conexão
  — delega a `get_conn()` fora do Flask, guarda a mesma conexão em `g` dentro do
  Flask e é fechada no teardown. Criar uma API paralela foi descartado por
  aumentar o número de ciclos de vida sem corrigir vazamento demonstrado.
- **Bug real reproduzido** pelo teste novo: `close_all_connections()` montava
  `targets` como `(thread, (path, conn))` e desempacotava `(_path, conn)`,
  chamando `.close()` na tupla. O `AttributeError` era engolido por
  `contextlib.suppress(Exception)`: o registro saía do pool e o SQLite
  permanecia aberto.
- Correção mínima: `for _owner, (_path, conn) in targets`. Nenhum contrato
  público ou transação alterado.
- Controle negativo antes da correção: **1 failed / 41 passed**. Depois:
  **42 passed / 0 failed / 0 errors / 0 skipped** em 26,79 s; Ruff e compileall
  limpos. Evidência em `docs/EVIDENCIAS_A04_2026-12-01.md`.

## 2026-12-01 - Lote C, sublote C3: revisão de `field_crypto` e propriedades de segurança

- Revisão completa de `nucleo/field_crypto.py` e dos consumidores de
  `decrypt_text`/`decrypt_decimal`, com matriz de conformidade em
  `docs/EVIDENCIAS_FIELD_CRYPTO_2026-12-01.md`.
- **Confirmado por inspeção e teste:** Fernet (CBC + HMAC), IV aleatório por
  cifragem, rejeição de adulteração/chave errada e ausência de fallback para
  plaintext depois de falha de autenticação.
- **Gaps que permanecem abertos:** falta de AAD (tabela/coluna/registro), HKDF por
  finalidade e identificador/rotação de chave. O documento contém o plano v2 e o
  motivo técnico para não habilitar uma migração parcial que quebraria leituras
  legadas. Nenhuma dessas pendências é apresentada como corrigida.
- **39 passed** (5 propriedades novas + testes existentes de criptografia/chaves);
  Ruff e compileall limpos. Nenhum código de aplicação ou dado operacional foi
  alterado neste sublote.

## 2026-12-01 - Lote C, sublote C2: validação numérica por triggers (DB-01)

- **Migração 24 (`numeric_guards`)**: cria 6 triggers idempotentes em
  `funcionarios`, sem recriar a tabela nem disparar cascades. Recusam valores
  fora da faixa em `valor_hora`, `salario_mensal`, `carga_horaria` e nas duas
  representações em centavos introduzidas pela migração 007.
- Um trigger valida o `INSERT`; os demais usam `BEFORE UPDATE OF <coluna>`
  para não bloquear a edição de outra coluna quando uma linha legada contém um
  valor antigo inválido. `RAISE(ABORT)` preserva a transação e vira
  `sqlite3.IntegrityError`.
- **14 testes novos** cobrem limites válidos/inválidos, reais e centavos,
  idempotência, rollback do statement, dado legado e integração com
  `set_db_path_for_testing` + `init_db()` + bookkeeping real.
- **80 passed** no combinado com migrações, modelos e fronteira HTTP (a rota v1
  continua respondendo 400 para valor negativo); Ruff e compileall limpos.
  Nenhum banco operacional foi acessado.

## 2026-12-01 - Lote C, sublote C1: leitura única e tolerante de `last_seen_at` (P-05py)

- `nucleo/time_utils.py`: novos `parse_last_seen` e `seconds_since`, que
  normalizam o valor (str ISO, naive ou aware) para datetime **aware em UTC**,
  evitando o `TypeError` "can't subtract offset-naive and offset-aware" do
  comportamento antigo (`datetime.now() - last_seen_at` com valor *aware*).
- `nucleo/auth.py`: as duas subtrações (`datetime.now(last_seen.tzinfo) - last_seen`
  e `datetime.now() - last_seen_at`) passam a usar `seconds_since` (fail-closed
  para valor vazio).
- **77 passed** (5 testes novos de `last_seen` + testes de auth); Ruff limpo.

## 2026-12-01 - Lote B, sublote B3: hardening do PowerShell (ShouldProcess, ACL e hash nos downloads)

- **PS-02 — `SupportsShouldProcess` e `ShouldProcess`** nas 5 funções destrutivas:
  `Remove-ExistingService` (WinSW e cloudflared), `Stop-And-Remove-Service`,
  `Set-AndroidSdkLocalProperties`, `New-FolhaShortcut`, `New-FolhaPontoKey`.
- **PS-01 — `Set-RestrictedAcl`**: as credenciais do túnel (`$targetCredential`)
  ficam restritas a `SYSTEM` e `Administrators` (herança cortada).
- **P-05ps — `Invoke-VerifiedDownload`** (em `scripts/windows/lib/`): baixa o
  arquivo, verifica o **SHA-256** e **aborta a instalação (fail-closed)** se o
  hash divergir. Usada no Android SDK Command-line Tools e no wrapper WinSW
  (que já tinham verificação, agora compartilhada).
- **Validação**: parser PowerShell (`System.Management.Automation.Language.Parser`)
  aprova a sintaxe de todos os arquivos alterados.

## 2026-12-01 - Lote B, sublote B2: chave de backup com KDF (scrypt + salt por arquivo)

- **`servicos/backup_crypto.py`**: chave Fernet válida usada direto; frase usa
  **scrypt** (n=2¹⁵, r=8, p=1) com **salt aleatório de 16 bytes por arquivo**,
  no cabeçalho `FPB2` + salt + token Fernet.
- **Leitura retrocompatível**: blob sem o cabeçalho `FPB2` é tratado como o
  formato antigo (SHA-256) — backups existentes continuam abrindo.
- **Falha fechado**: frase com menos de 16 caracteres é recusada ao configurar.
- Integração em `backup_service.py`: `backup_db` usa `encrypt_backup`;
  `_prepare_restore_source` usa `decrypt_backup`.
- **46 passed** (6 testes novos da KDF + testes existentes de backup) e
  **37/37 linhas e 10/10 branches cobertos** no módulo novo.

## 2026-12-01 - Lote B, sublote B1: J-01 — ponte do kiosque não confia mais em HTTP

- **`KioskTrustPolicy.java`** (pacote `com.example.folhaponto.ponto`): 3 níveis de
  confiança — `HTTPS` (host = SHELL_HOST ou mesma origem da base ativa),
  `LAN_HTTP` (http com `allowLanHttp` só em debug, IPv4 privado literal, mesma
  origem da base ativa) e `NONE` (user@host, sufixo de domínio, outra porta,
  `javascript:`, `null`).
- **Ponte básica** aceita HTTPS ou LAN HTTP limitada; **métodos sensíveis
  (credencial de pareamento, proxy de rede, atualização de modelos faciais,
  configurações de conexão) exigem HTTPS** (`allowsSensitiveBridge`).
- Integração em `LauncherActivity`: `trust()` centraliza a política;
  `isTrustedOrigin` e `isTrustedTabletUri` delegam a ela.
- **Validação: 17/17 casos OK em Java puro** (incluindo ataques `user@host`,
  sufixo de domínio, host parecido, `javascript:`, `null`). Sintaxe do
  `LauncherActivity` validada por parser Java (sem SDK do Android; o Gradle
  não compila o APK porque `SDK location not found`).

## 2026-12-01 - Lote A, sublote T-01e: 47 ocorrências tratadas — LOTE A COMPLETO

- **47 ocorrências** em 4 arquivos (rotas_negocio_http, ponto_config_monitor,
  analytics_tablet_rotas, analytics_config_http).
- **Scanner final do relatório: `!= 500` = 0 e tautologias = 0.**
- **LOTE A COMPLETO**:
  - T-01: **144 `!= 500` eliminadas** (status observados em todos os cenários).
  - T-02: **21 tautologias eliminadas** (pares permitir/negar e comportamento real).
  - T-03: `_chamar()` separa bugs reais de erros de negócio.
  - T-04/T-05: sessão real obrigatória (`sid_real_strict` + controle negativo).
- Achados adicionais deste sublote: `/api/v1/dashboard` **existe e responde 200**;
  PUT empresa com payload incompleto **400**; POST feriado inválido **400**;
  POST backups com payload vazio **400**; restore com rota inexistente **404**;
  DELETE feriado com data inválida **400**; `/api/v1/configuracao/jobs/1`
  inexistente **404**.
- **29 passed** no sublote; Ruff limpo.

## 2026-12-01 - Lote A, sublote T-01d: 35 ocorrências tratadas (relatórios, portal, ponto, analytics)

- **35 ocorrências** em 4 arquivos (cob_relatorios, funcionarios_rotas,
  ponto_notif_jobs, analytics_rotas).
- **Achados que o `!= 500` escondia**:
  - `/api/relatorio/*` e `/api/jornada/*` estão **aposentadas (404)**.
  - PNG de 1 pixel é rejeitado pela validação de imagem (**400**); GET de foto
    inexistente retorna **404**; DELETE de foto é idempotente (**200**).
  - `/api/v1/portal/ponto/*` (batidas/recibos/contexto) **não aceita GET (405)**.
  - `/api/v1/portal/admin/notices` com admin retorna **200** (admin tem acesso).
  - `/api/v1/configuracao/jobs/stats` **não existe** (404).
  - POST `/api/v1/configuracao/backups` retorna **202** (enfileirado para
    processamento assíncrono).
  - POST `/api/v1/analytics/revenue/clients` retorna **201** (cliente criado), e
    `/revenue/contracts` retorna **400** (payload incompleto para a validação de
    contratos).
  - `/api/v1/ponto/records` e `/api/v1/analytics/schedules` **não existem** (404).
- **21 passed** no sublote; Ruff limpo. Restam 47 das 144.

## 2026-12-01 - Lote A, sublote T-01c: 28 ocorrências tratadas (tablet, portal, CRUD)

- **28 ocorrências** em 4 arquivos (cob_tablet_http, tablet_relatorios_http,
  portal_funcionario_http, funcionarios_crud_http).
- **Achados que o `!= 500` escondia**:
  - APIs legadas `/api/tablet-piloto/*` e `/api/relatorio/*` estão **aposentadas
    (404)** — os testes originais as exercitavam sem notar (o kiosque já migra
    para `/api/v1/dispositivos/*`).
  - `/api/avisos-portal` também é **legada aposentada (404)**, não 403.
  - `/api/v1/portal/avisos` é **somente leitura**: POST retorna **405**, e
    `/api/v1/portal/avisos/<id>` **não existe** (404) — o CRUD de avisos deve ser
    feito pelo modelo (`criar_aviso`).
  - PUT `/api/v1/funcionarios` (sem id) retorna **405**; a atualização real é por
    `/api/v1/funcionarios/<fid>`.
  - **CSRF da tela de login não vale após o login**: o CRUD não era exercitado
    por isso (400 `csrf_invalido`). Corrigido para obter o CSRF de uma página
    autenticada + `must_change_password=0` no seed.
- **24 passed** no sublote; Ruff limpo. Restam 82 das 144.

## 2026-12-01 - Lote A, sublote T-01b: mais 23 ocorrências tratadas

- **23 ocorrências** em 6 arquivos (portal_funcionario, portal_funcionario2,
  vales_v1, config_acoes, permissoes_v1, banco_horas_dashboard).
- **12 eram redundantes** com o conjunto de status da linha anterior (removidas).
- **11 convertidas para status observados**:
  - APIs legadas `/api/portal/*` **aposentadas retornam 404** para todos os
    métodos (antes o `!= 500` escondia que nada era exercitado).
  - `/api/avisos-portal` existe e **nega por escopo (403)**, não 404.
  - `/app/funcionario/espelho` com usuário logado renderiza **200**.
  - `/recibo-vale/1` retorna **404** (recibo inexistente no seed).
  - PUT jornada incompleta **400**, PATCH caminhos válido **200**, POST atalhos
    inválido **400**.
- **26 passed** no sublote; Ruff limpo. Restam 110 das 144.

## 2026-12-01 - Lote A, sublote T-01a: primeiras 11 conversões de `!= 500`

- **11 das 144** ocorrências convertidas para **status observados** (não mais
  `!= 500`), em 8 arquivos: exports analytics, config_corpo, relatorios_rotas,
  aceite_eletronico, rotas_abrangentes, migracao_fotos, portal_legado, cadastros_v1.
- **Achados que o `!= 500` escondia**:
  - `/api/v1/configuracao/jobs/list` **não existe** (404) — o teste passava mesmo assim.
  - `/api/v1/portal/espelho/contestacao` **não existe**: a rota real é
    `/api/v1/portal/contestacoes` (POST, 200 com a contestação criada).
  - `/api/v1/funcionarios/.../banco-horas-adjustments` **não existe**: a rota real
    é `/api/funcionarios/<fid>/banco-horas/ajustes` (legada; 200 com o ajuste
    lançado com o flag interno, 404 sem ele).
  - `/api/analytics/comparar?departamento=Administrativo` retorna **400**
    (departamento inexistente no seed), não 200.
- **52 passed** no sublote; Ruff limpo.

## 2026-11-30 - Lote A, sublote 2: fim das 21 tautologias (T-02)

- **21 tautologias `assert f() in (True, False)` eliminadas** (scanner do
  relatório: **21 → 0**), nos 8 arquivos citados. Substituições por
  verificações reais:
  - Guards de autorização (`is_admin`, `is_super_admin`, `is_portal_employee`,
    `has_permission`, `can_delegate_permissions`, `can_access_employee`,
    `try_authenticate_bearer`) ganharam **pares permitir/negar** com sessão
    real e contextos controlados (admin, anônimo, portal sem vínculo).
  - Funções puras passaram a ter comportamento verificado (`_env_bool`,
    `_request_has_forwarded_headers`, `remove_subscription`, `cache.set/delete`,
    `aplica_horario_fixo`, `_validacao_facial_aprovada`, `tablet_data_schema_ready`).
  - `field_key_configured()` **não existia** (a tautologia escondia
    `AttributeError` via `suppress`): substituída por teste real de
    `_load_key_material()` (presente/ausente), sem ler o `config.ini` real.
- Descoberta adicional: `sessao_admin` precisa ser chamada **no mesmo**
  `test_request_context` das asserções (a sessão não persiste entre contextos).
- **61 passed** nos 8 arquivos; Ruff limpo.

## 2026-11-30 - Lote A, sublote 1: sessão real obrigatória e isolamento de backup

- **T-04/T-05**: `sid_real_strict()` e `sessao_admin(strict=True)` por padrão —
  sem sid persistido o teste falha alto em vez de exercitar a rota sem sessão
  server-side. Opt-out `strict=False` documentado para testes que trocam o banco
  no meio. **Controle negativo**: cookie com `logged_in`/`role`/`permissions`
  mas sem sid **não autoriza** (`tests/test_sessao_real_obrigatoria.py`).
- **T-03**: `_chamar()` da varredura passa a validar aridade com
  `signature.bind` e a separar **bugs reais** (AssertionError/NameError/…)
  de erros de negócio, com teste final que reprova bugs encontrados
  (`test_cob_bastao_modulos.py::test_varredura_nao_encontra_bugs_reais`).
- **Isolamento estrutural de backup**: `active_db_is_default()` impede que o
  pacote completo seja gerado lendo `dados/` e configs de produção quando o
  banco ativo não é o padrão (rota `api_full_backup_create` e job
  `backup.generate`). Antes, a varredura com sessão real fazia o pacote ler o
  banco de produção — o guard SQLite bloqueou e revelou o problema.
- **Cenários desatualizados corrigidos**: portal do funcionário — admin sem
  funcionário associado recebe 200 com a mensagem correspondente (não mais
  redirect para `/facial`).
- **218 passed** no recorte; 100 passed nos arquivos que usam o helper.

## 2026-11-30 - Plano de auditoria consolidado, Etapa 1: baseline + N-01 (escHtml)

- **Baseline verde**: as 13 falhas de 28/11 passam no código atual (1 skip
  legítimo por exigir admin no Windows).
- **N-01 (JS-01) corrigido**: a variante `textContent -> innerHTML` não escapava
  aspas e permitia injeção em atributos HTML (38 usos detectados pelo scanner do
  relatório). `core/dom-safe.js::htmlEscape` agora usa sempre o mapa `[&<>"']` e
  expõe a **global canônica `escHtml`**; removidas as 6 redeclarações e a variante
  insegura de `app-core.js::escapeText`.
- **Verificação real (Playwright)**: o payload `" autofocus onfocus="alert(1)" x="`
  passa a gerar **apenas** o atributo `title` (antes criava `autofocus`/`onfocus`).
- **Testes**: novo `tests/test_esc_html_atributos.py` (5 casos em Node) +
  `test_escape_html_ratchet.py` (unificação) verdes; **208 passed** no recorte.
- Acompanhamento do plano A–G em `docs/PLANO_AUDITORIA_CONSOLIDADO_2026-11-30.md`.

## 2026-11-30 - Restauração de backups, retenção e UX de vales (PR #58 + hotfix)

- **PR #58 MERGED** em `main` (merge commit `aa06deb`), após resolução de 11
  conflitos com `origin/main` (auditoria v31) e **202 testes passando** no
  recorte pós-merge.
- **Full backup**: fluxo preparar → reiniciar → aplicar (fim do
  `destination_exists`), com cancelamento pela UI, saída de emergência
  (`runtime/discard_restore_requested`) e cópia de segurança em
  `runtime/restore_safety/`. A restauração aplica **só dados/segredos**, nunca
  reverte código. Reinício pela UI não derruba mais o serviço Windows.
- **Upload de backup** (simples e completo) por arquivo do PC ou caminho no
  servidor. **413 corrigido**: ajuste de limite em `before_request` anterior ao
  CSRFProtect + `max_request_body_size` no waitress (133 MB → HTTP 200).
- **Retenção**: apenas os **3 backups mais recentes** e **no máximo 3 dias**;
  a cópia mais recente nunca é apagada e arquivos enviados não expiram.
- Pacotes completos migrados para **`dados/full_backups`** (migração automática).
- **Portal**: modal *Vales recebidos* abre **no mês do resumo** e filtra por mês
  nos modos Calendário e Lista (contador/total do mês exibido).
- **Logs**: uma linha legada cifrada com chave antiga não esvazia mais a listagem.
- **CSS**: regra para `.btn-restore-full` (botão Restaurar full backup).
- **k8s**: manifests com chaves reais convertidos em templates `.example`
  sanitizados (`.gitignore` passa a excluir os arquivos com valores reais).
- **Hotfix pós-merge**: removidas novamente as diretivas
  `require-trusted-types-for 'script'; trusted-types 'default'` do CSP
  (reintroduzidas pelo merge da `main`). Elas já haviam sido removidas em
  2026-11-27 pelo mesmo motivo: o Chromium marca a política como inválida e
  **bloqueia todos os `innerHTML`**, deixando Configurações, Auditoria e Logs
  sem linhas. Regressão coberta por teste (`test_unidade7_csp_headers.py`) e
  verificada no navegador: 85 linhas em Auditoria, 100 em Logs, zero erros de
  console/HTTP.
- **Testes**: 32 novos (`tests/test_backup_retencao_e_upload.py`) + 1 no contexto
  do portal; **223 passed** no recorte, 100% das linhas novas cobertas nos
  módulos alterados.

## 2026-11-27 - Correção de 502 e instalação PWA (esta sessão)

- **Correção do 502** em `ponto.tail4df93c.ts.net`: processo Python órfão (PID 8552) travado na porta 5000 bloqueava o serviço Windows `FolhaPontoService`; inconsistência de porta no wrapper (`APP_PORT = 5000` vs `.env`/Funnel em 5001). Corrigido `APP_PORT` para 5001 em `scripts/windows/windows_service.py` e `LocalPort`/`LocalServiceUrl` para 5001 em `scripts/windows/Configurar_Servidor_FolhaPonto.ps1`. Backups em `.opencode/safety/502-fix-20261127/`.
- **Instalação PWA no Chrome Android**: `display: fullscreen` → `standalone` em `static/dg_projetos_manifest.webmanifest` (fullscreen não suportado para installability no Chrome Android). Manifest, SW, ícones e assetlinks verificados (todos 200).
- **Remoção de arquivo legado**: `static/ponto_tec_corte_manifest.webmanifest` (já renomeado para `dg_projetos_manifest.webmanifest`).
- Sem alteração de regras de negócio, dados ou cobertura de testes.

## 2026-11-27 — Correções operacionais (painel vazio, ponto, CSP, PWA)

- **PR #58** aberto em `audit/restauracao-20261127` (push `f90507d`).
- **Remoção de usuário invasor `portal.func`** (id=4, criado por processo externo ao
  serviço com senha em texto puro e assinatura com chave errada): removido pelo
  caminho auditado `delete_usuario_audited`, cópia de segurança em
  `dados/backup/folha_ponto_pre_fix_portalfunc_2026-11-27_102855.db`.
- **Reparo da cadeia de auditoria**: ids 222–243 re-encadeados com a chave real
  (`verify_audit_chain: ok`), remediação registrada na própria cadeia (id=243).
- **Correção do CSP**: removida diretiva inválida `trusted-types 'default'` que
  travava a renderização de todas as páginas após reinício do servidor
  (`nucleo/security_headers.py`); teste unidade 7 atualizado (6 passed).
- **Correção do mapeamento de batida de ponto**: saida1 aceita marcacao quando
  entrada1 ja preenchida, independente do lunch_boundary
  (`servicos/ponto_import_service.py`); testes atualizados (12 passed).
- **Renomeação do manifest PWA**: `ponto_tec_corte_manifest.webmanifest` →
  `dg_projetos_manifest.webmanifest` com nome correto da empresa DG Projetos
  Mecanicos; referencias atualizadas em templates, SW, Android TWA,
  build.gradle, _verify_logo.py e check-publico.sh.
- **PWA**: HTTPS configurado com certificado auto-assinado em
  `config/ssl/`. Servidor rodando em
  `https://ponto.tail4df93c.ts.net:5000`. Chrome exige HTTPS para instalar
  PWA em dominios externos. Certificado auto-assinado: navegador avisa que nao
  e confiavel, necessario aceitar excecao de seguranca.
- Servico Windows `FolhaPontoService` reiniciado e rodando em HTTPS na porta 5000.
- `FOLHA_PONTO_HOST=0.0.0.0` no `.env`: servidor aceita conexoes externas via rede
  Tailscale (IP 100.68.70.48), não apenas localhost. Acesso pelo navegador em
  `https://100.68.70.48:5000`.
- Certificado e `.env` nao sao commitados (contem segredos/chave privada).

## 2026-11-16 — GitHub reautorizado para PRs e merges (decisão do usuário)

- removidos os denies de bash `git *`/`gh *` em `.opencode/opencode.json` e em
  `.opencode/agent/folha-coordenador.md` (causa raiz do "GitHub inoperante");
- adicionados guards `git push --force*`, `git push -f*`, `git reset --hard*`;
- processo atualizado: `AGENTS.md`, `.opencode/WORKFLOW_AUDITORIA.md` e
  `.opencode/skills/code-review/SKILL.md` (Git/GitHub só para PRs e merges);
- token do MCP `github` segue sem acesso ao repo privado (404) — acesso via
  `gh` CLI/credencial git com escopo `repo`; CI ainda depende de escopo
  `workflow` no token (`gh auth refresh -h github.com -s repo,workflow`);
- backups em `.opencode/safety/github-config-2026-11-16/`; sem deploy, sem
  produção, sem dados reais.

## 2026-11-27 — Execução completa: auditoria v31 + limpeza GitHub

- **PR #56** (segredos/cobertura): aberto e **mergeado** (PR #57).
- **Limpeza de histórico** (autorizado): `git-filter-repo` instalado; 12 branches
  reescritas (sem segredos no histórico) + `git push --force --all origin`
  (autorização explícita). Verificado em clone fresco: nenhum caminho
  `config/segredos` ou `config/cloudflared` no histórico remoto. `main`: `144300c`
  → `c5657d4` → `7feb27b`.
- **Rotação de chaves**: pendente (exige re-criptografar dados, fotos e
  cadeia de auditoria e atualizar o Cloudflare — janela operacional separada).
- **Auditoria v31 completa**: 13 unidades restauradas pós-`filter-repo`,
  3100 passed / 20 failed (testes legados Windows), cobertura 99.04% linhas /
  98.22% branches, Ruff limpo, compileall OK.
- **PR #57** (auditoria completa) **mergeado** (squash): commit `7feb27b`.
- Canônica v31 publicada; suíte global validada (3100 passed / 20 failed,
  cobertura 99.04%/98.22%).

## 2026-11-14 — Cobertura lote 8: tablet/tenant/provisioning

- nova leva de testes para tablet/tenant: `test_tablet_service_lote8.py` (29),
  `test_tenant_provisioning_lote8.py` (18), `test_tablet_legacy_migration_lote8.py` (12),
  `test_tablet_rotas_lote8.py` (2);
- **tenant_provisioning_rotas e tenant_provisioning_service: 100%** das linhas;
- tablet_piloto_db: 34/35 linhas cobertas (1 inalcançável — branch com `with _INIT_LOCK`);
- tablet_rotas: 2/3 linhas (1 inalcançável — break no laço SSE);
- tablet_piloto_service: 62→21 faltantes (41 inalcançáveis documentadas);
- recorte combinado 482/482 passed; canônica segue **v21** até a global v22.

## 2026-11-14 — Cobertura lote 7: app/boot/jobs

- nova leva de testes para `app.py` e `servicos/jobs_service.py` (**27 casos**
  em `tests/test_app_lote7.py` e `tests/test_jobs_service_lote7.py`);
- **app.py 43/67 faltantes v21 fechadas; 24 comprovadamente inalcançáveis**
  (boot bloqueante, laços de manutenção infinitos, log de migração legada de tablet);
- **jobs_service.py 28/39 fechadas; 11 comprovadamente inalcançáveis**
  (race de claim, heartbeat de 15s, laço de worker com backoff exponencial);
- recorte combinado de 8 arquivos app+jobs: **92 passed / 0 failed**;
- canônica segue **v21** até a global v22.

## 2026-11-14 — Cobertura lote 6: analytics (finish parcial até 100%)

- nova leva de testes de cobertura para os 12 módulos analíticos do lote 6
  (**70+ casos novos** em 7 arquivos `*_lote6.py` + lote2 históricos);
- **211/241 lacunas v21 fechadas no recorte** — todas as linhas alcançáveis
  cobertas em `modelos/analytics_model.py`, `servicos/analytics_anomalias.py`,
  `analytics_cockpit.py`, `analytics_comercial.py`, `analytics_workflow_service.py`,
  `analytics_anomalias_service.py`, `analytics_projecao_pagamento.py`,
  `analytics_regras_service.py`, `analytics_dashboard_financeiro.py`,
  `analytics_common.py`; `analytics_service.py` 75/78; `analytics_risco_trabalhista.py`
  10/11; 5 linhas inalcançáveis documentadas sem exclusão nova;
- **1 correção mínima de aplicação**: seção Justificativas do export de auditoria
  aceitava chaves divergentes (`funcionario`/`motivo` vs
  `funcionario_nome`/`descricao`) causando KeyError com justificativa no período;
  fallback seguro aplicado. Backup em `.opencode/safety/pacote-auditoria-20261114/`
- recorte combinado 27 arquivos analíticos: **192 passed / 0 failed**;
- canônica segue **v21** até a global v22.

## 2026-11-13 — Cobertura lote 1: relatorios, config, funcionarios, vales

- nova leva de testes de cobertura (**151 casos**) para `rotas/relatorios_rotas.py`
  (`test_relatorios_cobertura_lote2.py`), `rotas/config_rotas.py` e
  `rotas/funcionarios_rotas.py` (estendidos os arquivos `*_cobertura.py`) e
  `rotas/vales_rotas.py` (`test_vales_rotas_cobertura.py`);
- ramos de erro, permissões negadas, fluxos de aceite de espelho, logout/lockout,
  rotas de backup/restore/jobs e revalidação negativa cobertos com sessões reais
  e dados sintéticos; nenhuma alteração em código-fonte de aplicação;
- `docs/EVIDENCIAS_LOTE1_2026-11-13.md` lista lacunas v20 fechadas por módulo e
  as linhas comprovadamente inalcançáveis (sem exclusões novas);
- canônica continua **v20** até uma execução global v21.

## 2026-11-13 — Cobertura lote 4: dashboard_rotas (alertas tablet)

- novo `tests/test_dashboard_rotas_extra_cobertura.py` (**9 casos**) com seeds
  sintéticos: alertas `tablet_horario_suspeito/facial_rejeitado/biometria_pendente`
  em `/api/notificacoes`, redirect/403 para portal employee nas rotas de
  dashboard, `mes/ano` inválidos e `/api/notificacoes/dispensar` com `alert_id`
  inválido;
- lacunas v20 fechadas no módulo `dashboard_rotas.py` (parcial); canônica segue
  **v20** até a global v21.

## 2026-11-13 — Cobertura lote 5: analytics_rotas, fechamento_guiado, monitoring, app

- `rotas/analytics_rotas.py`: filtros (gestor, turno), upload >12 MB, caminho
  fora da raiz documental, revenue clients/contracts CRUD (404/409/400),
  `analytics_required` 403 sem permissão, comparar períodos;
- `servicos/fechamento_guiado_service.py`: ciclo completo de finalizar/reabrir,
  bloqueios por contestação, cockpit com ponto incompleto;
- `servicos/monitoring_service.py`: snapshots operacionais degradados, alertas
  (`redis_fallback`, `database_migrations_pending`), cache healthcheck;
- `app.py`: helpers de segredo/`is_documentation_path`/hosts e git;
- canônica continua **v20** até a global v21.


## 2026-11-13 — Cobertura lote 3: migrations, database, vales_model, kpi, jobs, monitoring

- nova leva de testes de cobertura (**112 casos**) para `nucleo/migrations.py`
  (migrações legadas 008/009/013, retry com lock), `nucleo/database.py`
  (validação de caminhos, demo, migração de registros_ponto),
  `modelos/vales_model.py` (escopo, ciência, cancelamento),
  `servicos/kpi_service.py` (cálculo completo contra fato_ponto_dia
  sintético), `servicos/jobs_service.py` (enqueue idempotente, backup
  daily-once, claim/heartbeat) e `servicos/monitoring_service.py` (helpers,
  snapshots de segurança);
- lacunas v20 fechadas nesses módulos; ramos inalcançáveis/defensivos
  documentados; canônica continua **v20** até a global v21.

## 2026-11-13 — Cobertura lote 2: api_v1_cadastros, backup e contingencia

- nova leva de testes de cobertura (**317 casos**) para
  `rotas/api_v1_cadastros_rotas.py` (CRUD/permissões/fotos/escopos de gestor),
  `servicos/backup_service.py` (backup criptografado, restore, rollback de
  migração), `servicos/contingencia_service.py` (fluxo completo com
  fail-closed de escopo), `nucleo/signature_photo_crypto.py` (keyrings,
  envelopes, login criptográfico), `nucleo/anexos_seguranca.py`,
  `nucleo/field_crypto.py`, `nucleo/security_integrity.py`,
  `servicos/cache_service.py` (fallback Redis/local),
  `modelos/usuarios_model.py` (login, lockout, permissões),
  `modelos/auditoria_model.py` (cadeia de auditoria, filtros) e
  `modelos/sessoes_model.py` (sessões, refresh, cleanup);
- lacunas v20 fechadas nesses módulos sem alteração em aplicação;
- canônica continua **v20** até a global v21.

## 2026-11-13 — v21 aprovada (canônica); medição de 100% pós-lotes 6–13 pendente

- **v21 aprovada**: 2.256 passed, 0 failed/errors/skipped; **93,23% linhas**
  (25.470/26.906), faltam 1.436; **88,29% branches** (6.894/7.808); fontes
  inalteradas (`source-verification.json`: unchanged=true).
- 2.256 testes refletindo os 5 lotes pós-v20 já mesclados (relaparo de
  relatorios/config/funcionarios/vales, api_v1_cadastros/backup/contingencia,
  crypto/cache/usuarios/auditoria/sessoes, migrations/database/vales_model/kpi/
  jobs/monitoring, dashboard/analytics_rotas/fechamento_guiado/monitoring).
- Canônica publicada: **v21** — `docs/coverage.json` confere integralmente.
  Canônica segue **v21** até v22.

## 2026-11-12 — v20 aprovada (canônica); limpeza e instalação

- **v20 aprovada**: 1.596 passed, 0 failed/errors/skipped; 88,81% linhas (24.440/26.906) e 81,84% branches (6.390/7.808); fontes inalteradas (source-verification.json: unchanged=true); `docs/coverage.json` regenerado do datafile v20 e confere integralmente com `coverage_full_2026-11-12_v20.json`.

## 2026-11-12 — Limpeza de repositório e instalação

- `#cleanup-coverage-history`: 9 `docs/coverage_full_*.json` históricos removidos (~17,8 MB); canônica continua em `docs/coverage.json`;
- `#cleanup-duplicate-logos`: 22 PNGs idênticos/órfãos removidos de `static/logo/` (18 logo.png duplicados e 5 cópias do DG.png, mais 2 antigos TEC_CORTE); apenas `1793735248_DG.png` (referenciado pela base) permanece;
- `#chore-scripts-parameterization`: `Configurar_Servidor_Alemaq_FolhaPonto.ps1` renomeado → `Configurar_Servidor_FolhaPonto.ps1`; GUID de tunnel removido; parâmetros `-TunnelId`, `-TunnelName`, `-Hostname`, etc.
- `#developer-setup`: novo instalador Linux para desenvolvedor (`setup_developer.sh`); `.env.example` explícito; README documenta o fluxo.

## 2026-11-12 — Cobertura pós-v18

- novos testes de cobertura para ramos de erro em `rotas/relatorios_rotas.py` (`tests/test_relatorios_erros_cobertura.py`);
- v19 verde: 1.596 passed, 0 falhas. Ressalva: um arquivo de teste editado na medição; canônica segue v18 até conferência da v20;
- v20 (com a branch congelada) em andamento;
- artefatos: `docs/coverage_full_2026-11-12_v19.json` e `docs/pytest_full_2026-11-12_v19.xml`.
- v18 aprovada: 1574 passed, 90,65% linhas e 81,54% branches.

## 2026-11-12 — Governança do GitHub

- `#cleanup-coverage-history`: removidos 9 arquivos `docs/coverage_full_*.json`
  históricos (~17,8 MB); canônica continua em `docs/coverage.json`;
- `#cleanup-duplicate-logos`: removidos 22 arquivos PNG idênticos/órfãos de
  `static/logo/` (18 logo.png duplicados e 5 cópias do DG.png, mais 2 antigos
  TEC_CORTE); apenas `1793735248_DG.png` (referenciado pela base) permanece;
- `#chore-scripts-parameterization`: renomeado `Configurar_Servidor_Alemaq_FolhaPonto.ps1`
  → `Configurar_Servidor_FolhaPonto.ps1`; GUID de tunnel removido; parâmetros
  `-TunnelId`, `-TunnelName`, `-Hostname`, etc.
- `#developer-setup`: novo instalador Linux para desenvolvedor
  (`setup_developer.sh`); `.env.example` explícito; README documenta o fluxo;

## 2026-11-12 — Cobertura pós-v18

- novos testes de cobertura para ramos de erro em `rotas/relatorios_rotas.py`
  (`tests/test_relatorios_erros_cobertura.py`);
- v19 verde: 1.596 passed / 0 failed/errors/skipped. Ressalva: um arquivo de
  teste foi editado durante a medição; canônica segue v18 até conferência da v20;
- v20 (com a branch congelada) em andamento;
- artefatos: `docs/coverage_full_2026-11-12_v19.json` e `docs/pytest_full_2026-11-12_v19.xml`.
- v18 aprovada anteriormente: 1574 passed, 90,65% linhas e 81,54% branches.

## 2026-11-12 — Governança do GitHub

- novo `docs/GOVERNANCA_GITHUB.md`: fluxo obrigatório de branch → PR → merge →
  tag/release para produção, dois modos de entrega (A: SSH manual; B: GitHub
  Actions quando existir), proibição de segredos/dados pessoais, commits claros
  e changelog obrigatório por PR;
- novo `.github/pull_request_template.md` com checklist de validação;
- política permanente: nenhuma mudança entra na `main` por push direto;
  toda mudança segue o fluxo de PRs e atualiza `CHANGELOG.md`;
- repositório segue privado neste momento.

## 2026-11-12 — Controle Linux (systemd) e tray opcional

- novos `scripts/linux/folha_ponto_ctl.py` (CLI: status/start/stop/restart/
  open/logs/health/cloudflared/tray), `folha_ponto_tray.py` (tray opcional via
  pystray+Pillow), `folha-ponto.service.template` (unit systemd) e
  `install_service.sh` (instalador com sudo);
- o servidor passa a ser controlado em Linux headless ou gráfico; requer
  systemd; a unit usa o `.venv` do projeto e `FOLHA_PONTO_USE_WAITRESS=1`;
- sem ambiente gráfico o tray exibe instrução e encerra sem erro;
- README atualizado com os comandos Linux; sem mudanças em dependências de
  produção (`pystray`/`Pillow` só para quem quiser o tray).
- `documentação/` (223 PDFs de pessoas) e `dados/assinaturas_espelho/`
  removidos; referências ao domínio substituídas por `example.com`.


## Download direto do Portal do Funcionário - 2026-11-03

- `/apk` passa a oferecer o APK do Portal sem login, selecionando a maior versão
  disponível em `runtime/apk/` ou no caminho configurado para o catálogo;
- o arquivo é enviado como anexo com cabeçalhos de versão e SHA-256, sem cache;
- após o reinício manual, a rota pública respondeu HTTP 200 e o download
  integral da v8 teve SHA-256 igual ao arquivo publicado.

## Limpeza de artefatos e documentação - 2026-11-03

- o manual HTML passou a ser a edição vigente; o PDF anterior foi retirado e
  os links foram corrigidos;
- a cópia HTML redundante da auditoria foi retirada, mantendo Markdown e JSON
  como evidência histórica;
- caches de compilação e arquivos temporários sem uso foram removidos após
  conferência de referências.
- APKs antigos sem referência foram retirados; permaneceram Kiosque Fixo v30
  (rollback) e v31 (atual), e Portal v8;
- o monitoramento foi alinhado ao catálogo de download na v31; o fallback
  obsoleto v16 e seu APK foram retirados. O APK v24 também foi retirado; sua
  homologação de 14/08/2026 permanece apenas como registro histórico;
- perfis históricos de `.agents/agents/` e seu catálogo foram retirados;
  os quatro perfis ativos de `.codex/agents/` e o padrão de handoff permanecem.

## Encerramento da lista autorizada - 2026-11-03

- o usuário confirmou que realizou manualmente as provas operacionais e que
  estão corretas; OPS-01 foi encerrada por essa confirmação, distinta do teste
  sintético independente;
- DOC-07 foi dispensada no encerramento: fonte e suíte históricas seguem
  ausentes deste checkout e não se declara sua reprodutibilidade;
- a integração externa anterior foi retirada do checkout; o backup externo
  atual é feito pelo aplicativo escolhido pelo usuário.

## Validação após reinício - 2026-11-03

- `/health`, `/ready` e rotas de liveness/readiness responderam HTTP 200 na LAN;
- TEC-01: consultas administrativas recusaram acesso anônimo, aceitaram sessão
  administrativa de validação e recusaram o mesmo token após logout; o usuário
  confirmou que dispositivo e retirada de permissão já foram validados e pediu
  encerramento, sem prova independente desses dois cenários nesta sessão;
- TEC-06: o OpenAPI servido com sessão apresentou as seis rotas do Portal,
  respostas 200/409/503, `Retry-After`, foto binária e 413 no lote; a
  divergência documental foi encerrada;
- os service workers publicados coincidem com os arquivos locais; o usuário
  confirmou os dois cenários de clique real da TEC-10, encerrando o item por
  confirmação do responsável; o ensaio automatizado foi sintético;
- OPS-01 foi repetida somente com dados sintéticos, conforme escolha do usuário.

## Pacote completo e fechamento das correções locais - 2026-11-03

- o pacote manual cifrado inclui agora fonte da aplicação, templates, arquivos
  estáticos, documentação e fonte Android, sem diretórios transitórios de build;
  criação e restauração passaram em teste focalizado com dados sintéticos;
- TEC-02, TEC-03, TEC-04, TEC-05 e TEC-07 cumpriram os critérios de aceite das
  correções e saíram do backlog ativo de correções; a implantação controlada
  continua separada da evidência de testes locais.
- TEC-08 passou em Chromium com Portal e terminal sob a mesma origem sintética;
  o shell offline do terminal passou a ser gravado antes da resposta online
  ser entregue e as duas aplicações mantiveram seus próprios fallbacks.

## Alinhamento documental do Portal - 2026-11-03

- instruções atuais alinhadas ao código: a conta conectada e sua permissão
  autorizam o aparelho; a foto facial identifica o funcionário da batida;
- o manual passa a indicar a tela de sessões disponível nas Preferências;
- o usuário confirmou o Portal funcionando em 30/10/2026. As entradas de
  implementação da mesma data continuam históricas; esta nota não afirma
  execução de teste funcional adicional.

## Retirada da integração Google Drive - 2026-11-03

- cancelado pelo usuário o espelho externo anterior; outro aplicativo é usado
  para backup externo;
- scripts, validador, configuração local e logs dedicados ao Drive foram
  retirados; backups locais cifrados permanecem;
- entradas anteriores deste histórico descrevem o estado nas respectivas datas
  e não reativam a integração cancelada.

## TEC-01 e cancelamento da folha separada - 2026-10-30

- implementada conferência de sessão persistida, revogação, validade,
  identidade e permissão atuais nas leituras administrativas de fotos,
  batidas e diagnósticos. Cookie sem SID e Bearer inválido não autorizam;
- credencial legítima de dispositivo permanece independente do cookie nas
  fotos. POSTs, pareamento, filas, Portal e Kiosque não foram alterados;
- projeto separado de folha de pagamento cancelado pelo usuário: código,
  iniciadores e dois planos foram arquivados reversivelmente em
  `runtime/projetos_cancelados/folha_pagamento_2026-10-30/`. Banco, chave e
  backups permanecem intactos em `folha_pagamento_app/dados/`;
- folha removida do escopo de tipagem e excluída da imagem Docker; instruções,
  central e relatório foram ajustados para não manter tarefas canceladas ativas;
- TEC-01 implementado e inspecionado, com parsing Python aprovado e revisão
  independente. Testes não executados; servidor não reiniciado. Ativação por
  reinício manual e validação funcional continuam pendentes. Nenhum outro
  achado técnico da auditoria foi corrigido nesta etapa.

## Portal do Funcionário - menus na tela de batida - 2026-10-30

- restaurada a navegação Home, Ponto, Bater, Mês e Perfil na tela de batida do
  Portal, com Bater destacado e espaço próprio para a barra inferior;
- os links consultam os dados da conta conectada; reconhecer outra pessoa na
  batida não troca o usuário dos menus. A barra existe somente no Portal;
- o menu aguarda a conclusão de uma batida em andamento antes de navegar;
- alteração de template, CSS e evento de navegação, preservando o layout do
  Kiosque Fixo e as regras de autorização e reconhecimento. Análises estáticas
  de sintaxe Jinja e JavaScript aprovadas. Validação visual no telefone
  pendente; testes não executados.

## Portal do Funcionário - autorização por usuário - 2026-10-30

Estado: implementado e inspecionado no código; aguarda reinício manual e
validação funcional no telefone. Análises estáticas de sintaxe Python,
JavaScript e Jinja aprovadas. Testes não foram executados.

- removido o formulário de pareamento do Portal. O controle é feito em
  **Usuários > Permissões > Bater no portal**. O botão consulta a permissão
  persistida; a API confere sessão e permissão em cada operação;
- qualquer funcionário cadastrado pode bater em um telefone com o Portal
  autorizado. A foto identifica quem bate; a conta conectada autoriza a tela;
- o navegador recebe contexto automático assinado, sem código manual. A
  credencial interna fica no servidor. Reabrir o contexto exige a prova
  anterior assinada; um UUID informado pelo cliente não permite assumir outro
  aparelho. Registros internos não aparecem no painel de pareamento manual;
- reconhecimento, batida, lote, recibo e foto usam APIs exclusivas do Portal,
  protegidas por sessão, permissão e CSRF. Mantidos reconhecimento facial,
  GPS, UUID/horário original e confirmação de aplicação no ponto oficial;
- sessão inválida ou permissão revogada bloqueia novas operações. Alterar
  permissões continua encerrando sessões; o usuário precisa entrar novamente;
- manifesto e navegação do Portal não levam ao pareamento do Kiosque. APK,
  credenciais e fluxo do Kiosque Fixo foram preservados;
- esta implementação substitui as tentativas anteriores de reparar o pareamento
  manual do Portal. O registro e a auditoria da renovação legada feita antes
  desta mudança permanecem preservados; esse código deixou de ser necessário
  para o Portal. Nenhum identificador pessoal foi incluído neste documento.

## Kiosque Fixo v24 - 2026-08-14

- os dois controles nativos do topo agora ocupam uma faixa reservada de 64 dp;
  o WebView e o relógio começam abaixo dela, eliminando a sobreposição vista no
  tablet em modo retrato;
- nenhuma regra de batida, fila, sincronização ou reconhecimento facial foi
  alterada nesta revisão visual;
- a consulta e o download de atualizações do APK usam sempre o endereço público
  fixo, sem alterar os servidores escolhidos para a operação do ponto;
- versão promovida para `1.0.0-interno.24` (`versionCode 24`). APK assinado em
  `C:\Folha_ponto\runtime\apk\Kiosque-Fixo-1.0.0-interno.24.apk`, SHA-256
  `fa3883ecd175e1e78a5742ee2d7844b372a3e9c2428ea4dfcb54218edd2d41ed`;
- validação direcionada: 86/86 testes aprovados; build release e assinaturas
  v1, v2 e v3 conferidos; uma rodada final adicional aprovou 10/10 testes;
- smoke operacional observado em 14/08/2026: servidor reiniciado, v24
  instalada sobre a versão anterior sem limpar os dados, download pelo endereço
  público concluído e faixa dos controles confirmada sem cobrir o relógio;
- uma batida real de funcionário autorizado, capturada às 22:36:42, foi
  sincronizada às 22:36:52 e conferida no registro oficial, com status
  sincronizado/aplicado, campo `saida2`, UUID único, integridade presente e sem
  erro, rejeição ou pendência recente. A evidência não contém identificadores
  pessoais neste documento.

## Kiosque Fixo v23 - 2026-08-14

- a atualização manual das referências faciais passa a baixar, validar,
  persistir e reler o pacote antes de confirmar o resultado, sem inicializar o
  ONNX/YuNet/SFace durante essa consulta; o motor é carregado somente quando o
  reconhecimento realmente precisa dele e é reutilizado pelo fingerprint dos
  modelos;
- cada atualização facial recebe `operation_id`, timeout iniciado somente
  depois da seleção do servidor e cancelamento que ignora respostas tardias;
  cliques repetidos compartilham a operação em andamento e não disparam duas
  consultas concorrentes;
- a fila de batidas é persistente e não possui TTL de descarte. A batida usa
  UUID estável, fica cifrada com AES-GCM v2 e só é removida do aparelho após
  recibo oficial com `status_aplicacao=aplicado`, `registro_ponto_id` e campo do
  ponto; troca de credencial migra e relê a fila antes de confirmar a nova
  credencial;
- batidas faciais do Portal do Funcionário também só são confirmadas depois de
  aplicadas em `registros_ponto`; o token de reconhecimento v2 vincula
  funcionário, aparelho, UUID e horário original, permitindo entrega posterior
  da mesma batida sem transformar atraso de rede em perda do registro;
- o schema 14 do domínio de dispositivos preserva snapshot biométrico histórico
  e imutável por provisionamento. Revogar aparelho bloqueia novos usos, mas
  mantém batidas e provas anteriores; exclusão física é recusada quando existe
  histórico protegido;
- o mapa fixo continua reutilizando coordenadas, iframe e cache enquanto a
  localização salva não mudar;
- versão Android promovida para `1.0.0-interno.23` (`versionCode 23`). APK
  release assinado publicado em
  `C:\Folha_ponto\runtime\apk\Kiosque-Fixo-1.0.0-interno.23.apk`, com assinaturas
  v1, v2 e v3 e
  SHA-256
  `9b09e65201b1355bb4ed5eda9773222584f5015d10ed18578ca2b028551f792d`;
- validação automatizada concluída com 955/955 testes em 449,54 s, `pip check`
  sem inconsistências e `py_compile` aprovado;
- pendente: instalar obrigatoriamente a v23 e executar smoke em aparelho e rede
  reais. O backend e a migração podem exigir reinício controlado do servidor
  antes da homologação.

## Kiosque Fixo v22 - 2026-08-14

- Kiosque Fixo mantido sem obra/local e sem a engrenagem web duplicada, com um
  único acesso nativo às configurações;
- internet e rede local permanecem selecionáveis de forma independente;
- referências faciais permanecem armazenadas no aparelho; enquanto o pacote
  local estiver válido, não há consulta repetitiva a cada batida, abertura ou
  reconexão. O servidor continua sendo consultado no provisionamento inicial e
  na recuperação de pacote ausente ou inválido;
- a ação manual `Atualizar faciais locais` consulta no servidor os funcionários
  com biometria cadastrada e encerra com quantidade disponível ou erro; a
  seleção silenciosa de LAN/internet não é apresentada como atualização;
- o mapa de GPS fixo reutiliza o mesmo iframe enquanto a coordenada não muda e o
  WebView respeita o cache HTTP normal dos recursos do Google Maps;
- modo demonstração preservado e isolado da base operacional;
- versão Android promovida no código-fonte para `1.0.0-interno.22`
  (`versionCode 22`);
- validação concluída com 120/120 testes integrados, suíte completa 915/915,
  `pip check` sem inconsistências e `assembleRelease` aprovado;
- APK release validado com assinaturas v1, v2 e v3 e SHA-256
  `4527e1759c55989de8058c0817ceb131e6585d1224d01bd8cebbdf1ceba75f0e`;
  a homologação em aparelho real permanece pendente.

## Kiosque Fixo v21 - 2026-08-14

- o APK fixo deixa de exibir o campo de obra/local;
- removida a engrenagem duplicada da pagina, mantendo o acesso nativo as
  configuracoes;
- a atualizacao manual das faciais locais informa conclusao, quantidade
  atualizada ou erro em mensagem nativa;
- versao Android promovida para `1.0.0-interno.21` (`versionCode 21`).

## Kiosque Fixo v20 - 2026-08-14

- escolha independente entre o servidor pela internet e o servidor da rede
  local, exigindo ao menos um destino ativo;
- referências faciais mantidas no aparelho, com atualização manual nas
  configurações e sem reprovisionamento repetitivo a cada operação;
- cadastro e reconhecimento facial baseados somente na foto cadastrada;
- versão Android promovida para `1.0.0-interno.20` (`versionCode 20`).

## Autorização do portal e painel de dispositivos - 2026-08-13

- batidas online e offline iniciadas no Portal do Funcionário passam a manter a
  origem confiável `portal`, derivada da sessão no servidor;
- registro unitário, envio em lote e consulta de recibo pelo portal exigem a
  permissão atual de bater ponto e ficam limitados ao funcionário vinculado à
  própria sessão; permissão antiga em cookie não autoriza a operação;
- a lista operacional de dispositivos passa a retornar e exibir somente
  registros ativos; a revogação preserva batidas e demais históricos, e novo
  cadastro com o mesmo identificador reativa o mesmo ID;
- o painel separa terminais fixos de dispositivos de uso comum. As colunas
  `APK`, `Último sync` e `Solicitação remota` aparecem somente para terminais
  fixos;
- Kiosque Fixo atualizado no código-fonte para `1.0.0-interno.19`;
- dependência `cryptography` atualizada e fixada em `50.0.0`.

Validação desta revisão: suíte completa 890/890 — 888 testes principais em
128,52 s, 1 teste demo em 4,40 s e 1 teste em navegador real em 14,87 s. Nesse
conjunto, passaram 8 contratos direcionados do portal/dispositivos e 7 testes
direcionados do painel. Frontend JavaScript, CSS e CSP aprovados; `pip check`
sem inconsistências; `pip-audit` sem vulnerabilidades conhecidas; Bandit sem
achados de severidade alta; `assembleDebug` aprovado nos APKs Portal do
Funcionário e Kiosque Fixo. O Node.js portátil `22.23.2` foi usado na validação.
Assinatura, publicação e homologação dos APKs permanecem pendentes.

## Fluxo resiliente do quiosque v18 - 2026-08-12

- batidas pendentes passam a ser enviadas em lotes idempotentes de até dez
  itens, mantendo cada registro no aparelho até o recibo individual confirmar
  a aplicação no ponto oficial;
- a conectividade Android passa a reagir à troca de rede, prioriza a LAN, usa
  heartbeat adaptativo entre 60 e 120 segundos e suspende temporariamente um
  destino após falhas repetidas, evitando tempestades de requisições;
- uma requisição `POST` com resultado ambíguo não é repetida imediatamente em
  outro destino; a fila preservada e o UUID da batida permitem uma retomada
  idempotente e segura;
- a atualização do APK fica bloqueada enquanto houver batidas pendentes e a
  condição é verificada novamente antes da instalação;
- o painel administrativo recebe eventos de curta duração somente enquanto a
  aba está visível, mantém polling de contingência e exibe fila reportada,
  idade do último contato e falhas consecutivas;
- o servidor limita o lote a dez itens e 12 MiB, preserva os endpoints
  unitários e publica eventos administrativos autenticados sem manter estado
  em memória por processo;
- o shell offline passou a empacotar explicitamente o bootstrap da versão do
  IndexedDB, evitando dependência acidental de arquivo externo.

Validação histórica daquela entrega: 875/875 testes automatizados; APK release
v18 compilado, assinado e publicado em `runtime/apk`, com assinatura v1/v2/v3,
pacote, versionCode, inventário offline e checksums verificados. A homologação
em aparelho real ainda não foi executada.

## Sincronização responsiva do quiosque - 2026-08-12

- depois de confirmar a gravação cifrada no aparelho, o quiosque agenda o envio
  ao servidor em poucos segundos, usando a mesma API para LAN ou internet;
- abertura do APK e recuperação da conexão também antecipam o envio de
  pendências; falhas usam backoff exponencial com jitter até o teto de cinco
  minutos;
- o ciclo de segurança passa a verificar somente a fila local a cada cinco
  minutos e não faz requisições quando ela está vazia;
- o envio automático não acopla atualização facial, telemetria de sincronização
  nem upload de diagnóstico a cada batida, reduzindo a carga adicional;
- alteração implementada e inspecionada estaticamente; Temurin 17 e o Android
  SDK foram instalados de forma portátil no projeto, e o APK release v17 foi
  compilado, assinado e publicado em `runtime/apk`. Testes automatizados e
  homologação no aparelho não foram executados nesta revisão.

## Otimização de memória, estabilidade e feriados - 2026-08-11

- conexões SQLite abertas por `get_conn()` passam a fechar sempre ao sair do
  contexto; requisições Flask reutilizam uma conexão e a encerram no teardown;
- `/health` passa a ser liveness sem consultas; `/ready` executa apenas
  `SELECT 1` e cacheia o inventário de migrações; o diagnóstico completo usa
  cache curto e lock contra coletas simultâneas;
- Redis permanece habilitado e recebe teto padrão de 128 MB com `allkeys-lru`;
  o fallback Python fica limitado a 256 entradas por LRU;
- jobs ociosos usam backoff de até 30 segundos, Waitress passa a quatro threads
  e reconhecimento facial/OpenCV usam uma execução/thread por padrão;
- o status `Feriado` torna-se autoritativo mesmo sem cadastro prévio no
  calendário: sem marcações soma zero; trabalho real gera extra de 100%;
- testes deixam de compartilhar os contadores do Redis de produção;
- autorização de relatórios do administrador secundário exige permissão
  explícita, e falta de horista continua sem ser contabilizada como hora paga.

Validação final: 868/868 testes automatizados. A ativação do novo código no
processo web exige reinício controlado do serviço.

## Preparado para homologação - quiosque local-first v16 - 2026-08-11

- o quiosque fixo passa a reconhecer e persistir a batida primeiro no aparelho,
  sem aguardar a latência do servidor para mostrar a confirmação;
- a sincronização ocorre em segundo plano, preserva a ordem de captura e só
  remove a pendência depois do recibo aplicado pelo servidor; o envio automático
  acontece somente a cada uma hora, ou manualmente por comando no quiosque, sem
  disparo imediato após batida, abertura do APK ou reconexão da rede;
- o painel `Ponto Facial` passa a registrar uma solicitação remota de
  sincronização por dispositivo; o APK consulta comandos por uma chamada leve a
  cada cinco minutos, antecipa o envio da fila quando recebe a solicitação e
  reporta ao painel se o processamento foi concluído ou terminou com erro;
- o painel local passa a mostrar os cinco pontos mais recentes, com nome,
  horário e status, em uma lista cifrada no aparelho;
- a ponte Android de API passa a ser assíncrona e encaminha somente os
  cabeçalhos de dispositivo permitidos para carregar a foto protegida;
- a foto capturada aparece temporariamente na confirmação e é removida ao
  retornar para a tela inicial;
- o fluxo de batida e o cadastro facial usam uma única foto.
- o horário do quiosque fixo deixa de ser classificado como suspeito; a análise
  de divergência de relógio passa a ser exclusiva da origem autenticada do
  Portal do Funcionário;
- o Portal do Funcionário pode reutilizar, no mesmo navegador/aparelho, a
  localização GPS capturada por até 10 minutos para batidas sequenciais de um
  grupo na obra; a captura original, a origem compartilhada e a expiração são
  enviadas ao servidor e validadas antes do registro.

Estado da entrega: alterações implementadas e validadas por 99 testes
direcionados; APK release v16 compilado, assinado e publicado em `runtime/apk`.
A instalação e a homologação em aparelho real ainda não foram executadas.

## 3.3.2 - quiosque fixo autônomo - 2026-07-23

- o APK `Kiosque Fixo` passa a abrir com shell, ONNX Runtime e modelos
  YuNet/SFace empacotados, sem depender do Flask ou do Cloudflare para iniciar;
- LAN e internet permanecem configuráveis, com prioridade local, failover e
  modo offline quando os dois destinos falham;
- batidas offline ficam cifradas e assinadas no aparelho, são reenviadas de
  forma idempotente a cada 10 minutos e aplicadas no ponto oficial após
  revalidação facial no servidor;
- funcionários e referências biométricas continuam dinâmicos e são renovados
  no mesmo ciclo, sem recompilar o APK;
- a origem WebView anterior foi preservada para manter pareamento, chaves e
  pendências durante a atualização.

## 3.3.1 - endurecimento operacional e portal - 2026-07-20

- backups só são publicados após restauração temporária, `integrity_check`,
  checksum e manifesto; o transporte externo então usado foi cancelado em
  03/11/2026;
- sessões passam a acompanhar a versão de autorização e são invalidadas quando
  perfil, escopo, permissões, senha ou vínculo funcional mudam;
- jobs ganharam idempotência, backoff com jitter, fila morta, reprocessamento e
  limpeza facial recuperável por outbox;
- telemetria distingue falha ativa de histórico, registra recuperação e executa
  prova sintética periódica de entrega do webhook;
- métricas HTTP passam a usar janela móvel de 15 minutos; o alerta P95 exige
  cinco amostras e informa rota, latência e tamanho da amostra, evitando falso
  positivo permanente causado por aquecimento ou chamada isolada;
- a aplicação publica versão, commit, estado do build e horário de inicialização
  no login e nos endpoints de saúde, com `/live` e `/ready` separados;
- Portal do Funcionário ganhou correção contextual por dia, documentos, linha do
  tempo, pedidos cadastrais, comprovante verificável, caixa unificada, privacidade
  com reautenticação curta e tela offline sem dados pessoais;
- pedidos cadastrais passam a abrir um tratamento real na Central de Trabalho,
  comparando valor atual e solicitado antes de aprovar ou recusar;
- o comparativo mensal do Perfil do Funcionário passa a usar o salário bruto,
  antes de vales e ajustes, deixando a projeção líquida no card específico;
- valores operacionais de funcionário, ajustes e fechamentos passam a ter
  representação autoritativa em centavos, mantendo leitura legada compatível;
- CI separa dependências de produção/desenvolvimento e bloqueia cobertura de
  diff, lint Python/frontend, segurança, Windows, Docker não-root e builds APK.
- documentação de encerramento consolidada nos guias permanentes; relatórios
  Markdown temporários foram removidos e a lista de pendências mantém somente
  decisões jurídicas.

## 3.3.0 - fechamento final - 2026-07-20

- revogação manual e automática de funcionários no Ponto Facial; inativar o
  cadastro principal elimina a identidade facial vigente, e uma reativação
  exige nova autorização e novo cadastro facial; a lista de autorizados exibe
  somente acessos vigentes, mantendo revogações na auditoria;
- cards de indicadores mensais transformados em atalhos contextuais para
  aceites, pendências de ponto, contestações, registro de extras e banco de
  horas, sempre preservando o período selecionado;
- acesso por setor e funcionário, perfil restritivo para gestores e edição de
  escopo na administração de usuários;
- senha inicial obrigatória, troca forçada no primeiro acesso e home por perfil;
- Central de Trabalho com pendências transversais, prioridade, responsável,
  prazo, evidência e próximo passo;
- corte operacional da Central em 01/07/2026, com finalização auditada das
  ocorrências anteriores e das vinculadas a funcionários inativos;
- auditoria crítica transacional e encadeada por HMAC;
- migrações formais versionadas e comandos `db-migrate`/`db-migration-status`;
- schema de Analytics retirado do caminho das requisições e incorporado às
  migrações formais;
- restauração online coordenada, worker pausado, validações anterior/posterior e
  rollback automático;
- jobs com claim atômico, lease, heartbeat e recuperação de execução órfã;
- outbox transacional para garantir invalidação derivada do Analytics mesmo
  quando o enfileiramento imediato estiver indisponível;
- histórico persistido de telemetria e webhook externo com cooldown;
- adapter antigo removido; contratos v1 usam handlers congelados no bootstrap;
- saldo elevado calculado em lote, sem N+1 ou limite silencioso de 80 pessoas;
- eliminação física de embedding e arquivo quando uma biometria é excluída;
- eliminação biométrica coordenada entre banco, auditoria e arquivo, com
  restauração da foto quando a transação falha;
- alertas automáticos passaram a consumir as metas vigentes, inclusive
  substituições específicas por departamento;
- alertas, auditoria e Central de Trabalho passaram a ocultar registros fora do
  escopo do gestor mesmo quando o item não traz funcionário explícito;
- busca global por teclado, gráficos nomeados para leitor de tela e feedback
  visual compartilhado entre painel, portal e terminal;
- gates de lint, tipagem, segurança e cobertura passam a bloquear o CI;
- anomalias de distância GPS e ajustes manuais com regra, evidência, precisão e
  revisão humana obrigatória;
- revisão auditável de anomalias com classificação confirmada, falso positivo
  ou inconclusiva, responsável, parecer, usuário e data da decisão;
- KPIs Analytics com drill-down por domínio, preservação de filtros e operação
  por teclado;
- OpenAPI enriquecida com envelopes, schemas e exemplos reutilizáveis por
  domínio;
- navegação mobile compacta, alvos de toque, foco visível e movimento reduzido;
- composição de anomalias extraída do serviço Analytics principal;
- rotas antigas retiradas do mapa público; somente `/api/v1/*` e `/api/docs`
  permanecem expostos;
- contingências passaram a consumir diretamente o serviço de domínio pela v1;
  as três implementações HTTP antigas desse módulo foram eliminadas;
- Saúde Técnica ampliada com erros e P95 da API v1, fila de jobs, eficiência do
  cache e tentativas feitas contra rotas removidas;
- assets estáticos textuais com negociação gzip e gráfico do dashboard carregado
  somente quando entra no viewport;
- dashboard mobile corrigido para landmark principal, labels de período e
  contraste integral;
- telemetria final: quatro chamadas agregadas de `GET /api/health`, somente por
  navegador/web e nenhuma por APK ou terminal;
- histórico `api_legacy_usage` preservado no banco para auditoria;
- catálogo atualizado com 190 regras v1, uma rota de documentação e zero APIs
  sem versão;
- 778 testes aprovados na suíte completa, incluindo Chromium real, com 45,74%
  de cobertura e piso bloqueante de 45%;
- Black, Pylint, mypy incremental, Bandit de severidade alta e `pip-audit`
  aprovados sem tolerância silenciosa no CI;
- smoke autenticado em oito telas críticas com HTTP 200 e zero exceções de página;
- Lighthouse mobile autenticado: desempenho 89, acessibilidade 100, boas
  práticas 100 e SEO 100;
- manual reconstruído com 41 capturas e autorização temporária do quiosque
  confirmada ausente ao final;
- backup criptografado `backup_folha_20260720_124528.db.enc` validado com 65
  tabelas, integridade `ok` e nenhuma divergência de chave estrangeira;
- compilação dos módulos alterados e auditoria OpenAPI aprovadas.

## 3.3.0 - 2026-07-17

### API e arquitetura

- API v1 concluída para cadastros, ponto, relatórios, portal, dispositivos,
  Analytics, Configuração, Sistema, Logs e Auditoria;
- catálogo executável e documentação de contratos atualizados;
- cobertura Swagger automática para todos os caminhos e operações v1;
- Fase 8 concluída: telemetria das APIs antigas ativada e consumidores
  validados; a retirada física posterior está registrada no bloco local acima;
- telemetria separada por navegador, APK, terminal e integração API;
- consumidores internos migrados para `/api/v1/`;
- origem individual de cada marcação de ponto e histórico de ajuste preservados.

### Interface

- JavaScript e CSS de página extraídos dos templates;
- blocos, atributos JavaScript e handlers gerados retirados das telas
  operacionais; eventos declarativos passam por `static/js/app-events.js`;
- CSP operacional ajustada para `script-src 'self'`, mantendo exceção isolada
  apenas para Swagger quando necessário;
- contextos Jinja isolados por módulo;
- correção do carregamento inicial do Registro de Ponto e do Ponto Facial;
- superfícies administrativa, portal do funcionário e quiosque mantidas
  separadas.
- aprovação móvel exibe autor/data, exige confirmação e grava auditoria geral;

### Analytics e operação

- consultas especializadas, dossiês, alertas e exportações reais em PDF/XLSX;
- Cockpit Executivo com frescor do dado, integridade de captura, metas,
  forecast, confiança e ações do dia;
- forecast enriquecido com snapshots, validação histórica, faixas de confiança
  e premissas configuráveis;
- workflow de alertas com responsável, prioridade, vencimento, SLA, impacto,
  evidência, próximo passo e conclusão auditável;
- anomalias explicáveis para revisão humana, sem decisão automática sobre o
  funcionário;
- lucratividade corrigida para margem contratual real, com clientes, contratos,
  receita vigente, ponto de equilíbrio e custo sem contrato;
- dossiê individual v1 corrigido para XLSX real;
- Configurações ampliadas para empresa, jornada, feriados, backups e jobs;
- backup criptografado e espelho externo então operacional, posteriormente
  cancelado pelo usuário;
- atualização e rollback controlados dos dois APKs.

### Qualidade e documentação

- teste Playwright com navegador real para os fluxos críticos;
- 765 testes aprovados na suíte completa da versão;
- backup criptografado validado com 59 tabelas, integridade `ok` e nenhuma
  divergência de chave estrangeira;
- manual HTML/PDF reconstruído a partir do modo demonstração;
- documentação técnica da estrutura e operação consolidada;
- relatório de auditoria e evolução priorizada adicionado;
- pendências jurídicas e de custódia mantidas separadas de funcionalidades
  concluídas.

## 3.2.0

- versão operacional anterior à consolidação completa da API v1 e da separação
  dos módulos JavaScript/CSS.
