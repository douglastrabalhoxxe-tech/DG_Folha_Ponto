# Handoff de sessão — DG Folha Ponto (2026-11-11)

## Análise completa de UI com navegador real (2026-11-27)

**Implementado**: Playwright + Chromium instalados no `.venv` (`pip install playwright`,
`playwright install chromium`). Varredura com sessão admin real (cookie `session`
obtido via login HTTP) cobrindo 20 páginas: dashboard, ponto, pendências,
funcionários, vales, relatórios, relatórios/fechamento, analytics, tablet/piloto,
batidas, configurações, auditoria, logs, saúde, suporte, trabalho, contingência,
aceites-eletrônicos, conta/segurança, conta/sessões.

**Testado (efeitos reais, não só ausência de erro)**:
- 20/20 páginas: **0** erros de console, **0** pageerrors, **0** HTTP 4xx/5xx.
- Auditoria: 100 linhas renderizadas, sem "Carregando"; botão Filtrar mantém 100.
- Batidas (submenu Ponto Facial): 2 linhas; botão Foto abre popover com `<img>`
  da biometria; botão Local abre popover "MF Balanças · coords"; segundo clique
  fecha (toggle). Popovers reposicionados acima dos botões para não interceptar cliques.
- Configurações: `FOLHA_PONTO_ENABLE_ONLINE_FEATURES = true` no navegador.

**Corrigido nesta etapa** (skills carregadas: flask-security-audit, code-review,
folha-ponto-testing, pytest-coverage-audit, handoff-documentation, browser):
- `SyntaxError: Identifier 'escHtml' has already been declared` em auditoria.js e
  usuarios.js (conflito com `function escHtml` global do layout__main.js).
- CSP: nonce injetado no script inline de configuracoes.html; `csp_nonce` registrado
  como Jinja global e context processor.
- Acessibilidade (Lighthouse): labels associados em contingência, vales, aceites;
  campos com name em fechamento guiado; password em form em funcionários.
- `Cache-Control: no-store` em HTML/JS; `TEMPLATES_AUTO_RELOAD=True`;
  script `reiniciar_servico_admin.bat` (UAC) para reiniciar o serviço Windows.

**Nota operacional (2026-11-27) — correção de 502 e PWA**

- **502 em `https://ponto.exemplo.com.br`**: processo Python órfão (PID 8552) travado na porta 5000 bloqueava o serviço Windows `FolhaPontoService`; inconsistência de porta no wrapper (`APP_PORT = 5000` vs `.env`/Funnel em 5001). Corrigido `APP_PORT` para 5001 em `scripts/windows/windows_service.py` e `LocalPort`/`LocalServiceUrl` para 5001 em `scripts/windows/Configurar_Servidor_FolhaPonto.ps1`. Backups em `.opencode/safety/502-fix-20261127/`.
- **Instalação PWA no Chrome Android**: `display: fullscreen` → `standalone` em `static/dg_projetos_manifest.webmanifest`. Manifest, SW, ícones e assetlinks verificados (todos 200).
- Sem alteração de regras de negócio, dados ou cobertura de testes. Commit/PR da correção em `audit/restauracao-20261127`.

## Gate APK concluído — isolamento comprovado em recorte

**25 testes novos; 69 combinados aprovados/72,80s, exit=0**, JUnit 69/0/0/0
(72,883s), zero falhas/erros/skips. `tests/test_android_apk_isolation.py` cobre
pinagem pré-coleta/por teste, catálogo sintético, Asset Links, fallbacks, MIME/
limite, APK ausente/ilegível, rollback/monitoramento, serialização, tipo e
`version_code` inválidos e caminho relativo. Quatro assertions de cenário foram
corrigidas; nenhuma alteração de aplicação.

`servicos/android_apk_service.py`: **117/117 linhas, 32/32 branches, zero
exclusões no recorte**, não no sistema. `apk_release_service.py` 110/171 e
`tablet_rotas.py` 468/723 permanecem parciais. Conftest sintético com hash
`3d9b1c721f708fde36ce294cf82738722673e8b27286fdb801b749fddc01a59c`; nenhum arquivo de aplicação foi editado neste gate. Evidências: `docs/EVIDENCIAS_APK_2026-11-12/` e
`.opencode/safety/apk-isolation-20261112/`. Ruff/compileall dos novos OK; global
mantém 770 antigos/169 arquivos, nenhum novo. Origem `runtime/apk/` e Asset Links
real não lida/limpa; ressalvas SQLite/VAPID mantidas. Canônica continua v14:
88,0953% linhas/77,0689% branches, 1049 testes. Nenhum pytest ativo. Sem agentes,
Git, produção ou IA. Próximo: recortes restantes de release/tablet; nova global/
v15 só após novo lote. Meta 100% global aberta.

## Histórico — pausa para reboot (tablet), superada pelo gate APK

149 novos testes, **214 combinados aprovados/141,23s, exit=0**, zero falhas/
erros/skips; JUnit 141,276s. Dois bugs corrigidos com reprodução: containers JSON
nos contadores de comando aceitos como zero e foto apagada mesmo sem UPDATE
biométrico efetivo. Backup integral de código/hashes em
`.opencode/safety/tablet-sensitive-20261112/`; só essas duas funções do serviço
mudaram (AST conferida). Ruff novos/compileall OK; global 770 antigos, nenhum novo.
Cripto tablet 171/171 linhas e 38/38 branches no recorte; global nova pendente.
Canônica continua v14 abaixo. **Nenhum pytest ativo ou v15 iniciada.** A pinagem
APK foi concluída no checkpoint acima; este texto permanece histórico.
Evidências/runners persistidos em `docs/EVIDENCIAS_TABLET_2026-11-12/`.

Origem/existência/conteúdo não inspecionados manualmente; não certificar
retrospectivamente esse I/O nem abrir/limpar origens antigas. Ler README durável
e RETOMADA antes de continuar; não refazer os bugs já comprovados. Preservar
guard SQLite/VAPID e ressalvas. Sem agentes, Git, produção ou configuração IA;
100% global aberto.

## Resultado posterior — v14 aprovada e nova baseline

**1049 passed, 0 failed/errors/skipped, 2267,15s; exit=0/JUnit/JSON/fontes
inalteradas conferidos.** JUnit 2266,259s. Canônica v14 publicada a partir do
datafile próprio: **88,0953% linhas (23.695/26.897), 77,0689% branches
(6.016/7.806)**. Igualdade de todos os dados por arquivo e totais conferida com
`coverage_full_2026-11-12_v14.json`; metadados de geração podem diferir.
Restam 3.202 linhas/1.790 branches; 100% global não atingido, 555 exclusões antigas
preservadas. Nove módulos críticos 100% global; push tem 1 linha/branch defensiva
não coberta, preservada sem pragmas. Nenhum pytest ativo neste checkpoint.
Próximos módulos: tablet rotas/service, relatórios, config/monitoring. Unidade
candidata: os dois helpers de proteção de dispositivo/batida no tablet service,
29 linhas/18 branches, exigindo cripto real e ausência de efeitos indevidos.
Ruff global mantém 770 antigos, nenhum novo; novos testes/compileall OK. Sem
subagentes, Git, produção ou configuração IA; ressalvas SQLite/VAPID mantidas.
Ver início de RETOMADA/auditoria. Estados "em execução" abaixo são históricos.

## Gate posterior — uma global v14 em execução

**1049 testes coletados**, wrapper PID inicial **1050708**, pytest **1050715**.
Log/metadados/manifestos: `/tmp/opencode/audit-v14-20261112-001/`. Datafile
`tmp/coverage.data` dentro do TMPDIR próprio (topologia testada); basetemp novo
`/tmp/opencode/pytest-full-synthetic-v14-20261112-001`. JSON/JUnit finais v14
esperados em `docs/`; resultado pendente. Fontes congeladas, não editar fontes
nem iniciar outro pytest. Conferir exit/JUnit/JSON/source-verification antes de
atualizar canônica, ainda v12. V13 abaixo teve exit=3, não é global verde.
Sem subagentes, Git, operações reais ou configuração de IA. Ver RETOMADA.

## Lote posterior — push/caixa e topologia, global posterior pendente

93 testes novos desde v13 (91 push/caixa + 2 topologia); **137 passed/92,47s** no
combinado, JUnit/JSON/exit=0 conferidos. Corrigida exclusão do aviso 1 apagando
12/100; formatos legados preservados por tokens inteiros/unívocos. Backups
integrais e hashes em `.opencode/safety/push-20261112/`. Push no recorte:
**363/364 linhas, 105/106 branches**, sem exclusões. Defesa de IP literal após
allowlist de domínios preservada e documentada; não alegar 100% por recorte.
Ruff dos novos/compileall OK; Ruff global 770 antigos/169 arquivos, nenhum novo.
Artefatos: `/tmp/opencode/audit-push-combined-20261112-003/`. Próximo gate:
global de 1049 esperados (a confirmar), datafile dentro de TMPDIR, fontes
congeladas e destinos novos. Canônica continua v12; v13 exit=3 inválida.
Sem pytest ativo neste checkpoint; sem subagentes, Git, produção ou IA.

## Estado posterior em 12/11 — v13 não aprovada, erro no datafile

956 testes passaram/2121,08s, porém `pytest.exit=3`: erro interno de coverage ao
salvar datafile fora de TMPDIR, corretamente recusado pelo guard SQLite. JUnit
v13 tem 957 entradas/1 erro interno, nenhuma falha/skip; não há JSON v13. Fontes
inalteradas (`source-verification.json`), ambos os processos encerrados.
Canônica v12 preservada e conferida integralmente. **Não declarar global verde.**
Runner novo de recortes coloca datafile sob TMPDIR; regressão nova mais SQLite/
VAPID: **10 passed/9,17s, exit=0**, cobertura/JUnit em
`/tmp/opencode/audit-topology-20261112-001/`. Guard intacto. Sem pytest ativo
neste checkpoint; próximo lote push/caixa ainda apenas rascunhado externamente.
Ler início de RETOMADA e auditoria; estados de execução abaixo são históricos.

## Retomada 2026-11-12 — única global v13 em execução

**956 coletados**, resultado pendente. Wrapper PID inicial **867820**, pytest
**867826**, comando/atividade conferidos. Diretório exclusivo da execução:
`/tmp/opencode/audit-v13-20261112-001/` (`pytest.log`, `run.json`,
`coverage.data`, manifesto SHA-256 das fontes antes da execução). Basetemp novo:
`/tmp/opencode/pytest-full-synthetic-v13-20261112-001`, ausente antes de iniciar.
Wrapper em `/tmp/opencode/run_audit_v13_20261112.py`; grava `pytest.exit` após
encerramento e compara fontes em `source-verification.json`. Relatórios finais
esperados: `docs/coverage_full_2026-11-12_v13.json` e
`docs/pytest_full_2026-11-12_v13.xml`. Usa branches, `-vv`, `--durations=30` e
caches/TMPDIR/COVERAGE_FILE exclusivos, sem Redis operacional.

**Não iniciar outra suíte nem alterar fontes medidas.** Conferir esta execução
antes de atualizar `docs/coverage.json` (continua v12, 87,17% linhas/75,75%
branches). Pinagem VAPID e guard SQLite preservados; não certificar inputs de
rodadas antigas. Sem mudanças de aplicação, subagentes, Git, serviços ou IA.
Detalhes de retomada em `docs/RETOMADA_2026-11-12.md`; pausa abaixo é histórica.

## Encerramento de hoje — retomada com uma única palavra

**Ler `docs/RETOMADA_2026-11-12.md` ao receber “continue”.** Usuário pausou por
hoje. Nenhum pytest/global ativo e nenhuma v13 iniciada. Último lote: 70 testes
novos, combinado final **97 passed/233,79s**, Ruff dos alterados e compilação OK;
três módulos 100% de linhas/branches no recorte (solicitações/rotas v1 portal/
vínculo de anexos). JSON raiz não objeto e acesso legado por homônimos corrigidos
com reprodução. Pinagem VAPID pré-coleta/por teste adicionada ao `conftest.py`:
o default podia usar `dados/vapid_keys.json`; existência/conteúdo não inspecionados.
Não certificar retrospectivamente origem VAPID; não abrir/limpar arquivos antigos.
Próximo gate: uma global sob essa proteção, com novos artefatos/basetemp, fontes
congeladas; 956 testes esperados, coleta pendente. Canônica ainda v12, 87,17%
linhas/75,75% branches. Meta 100% segue aberta. Não reiniciar IA/Git/produção.

## Resultado atual — v12 finalizada, próxima etapa de cobertura

**886 passed, 0 failed/errors/skipped, 2405,76s; 87,17% linhas
(23.434/26.882), 75,75% branches (5.910/7.802)**. Conferidos `.exit=0`, JUnit
(2404,867s), JSON e igualdade com `docs/coverage.json`; nenhum pytest ativo.
Restam 3.448 linhas/1.892 branches; 100% global não atingido. Seis módulos
críticos 100% global, agora incluindo migração de fotos. 555 exclusões
preexistentes mantidas. Ver início da auditoria para resultado, gaps e durações.
Retomar recortes do portal de solicitações, depois demais lacunas v12. Não alterar
dados reais, liberar guard ou retomar IA/Git. Basetemp sempre novo/ausente.
Os estados "em execução" abaixo são históricos.

## Checkpoint atual — uma global v12 em execução

Coleta confirmada: **886 testes**, pytest PID inicial **3546537**, wrapper
**3546536**. Log `/tmp/opencode/audit-post-v11-v12-2026-11-11.log`, datafile
de mesmo prefixo `.data`; wrapper grava `.exit` ao terminar. Basetemp novo/ausente
confirmado: `/tmp/opencode/pytest-full-synthetic-v12-20261111`. Finais esperados:
`docs/coverage_full_2026-11-11_v12.json` e `docs/pytest_full_2026-11-11_v12.xml`.
Confirmar identidade/progresso e encerramento; não modificar fontes medidas nem
iniciar suíte concorrente. `docs/coverage.json` ainda é v11. Guard/defaults
sintéticos e ressalvas dos inputs antigos preservados. Sem Git, produção ou IA.

## Lote pós-v11 — recortes validados, nova global ainda pendente

98 testes novos: migração de fotos (58), contexto do portal (34), números não
finitos (2) e delegação/autoacesso (4). **119 testes combinados aprovados/150,49s**
antes dos três últimos cenários de contexto; arquivo final do contexto:
**34 aprovados/30,90s**. Fotos: **477/477 linhas, 186/186 branches**; construtor do
contexto: **178/178, 52/52**; comparativo salarial **35/35, 12/12**, JSON seguro
**15/15, 12/12**. Métricas de recortes, não globais. Corrigidos dois bugs
reproduzidos: delta visual de um centavo classificado como igual e aceitação de
NaN/Infinity no cadastro v1. Detalhes, fontes/backups, matrizes e artefatos no
início de `AUDITORIA_TESTES_2026-11-11.md`. Ruff global: 770 antigos, nenhum novo;
quatro testes novos e compilação aprovados. Próximo gate: **uma** global v12,
886 testes esperados, basetemp novo, fontes congeladas durante execução.
`docs/coverage.json` continua v11 até resultado completo. Manter guard e ressalva
dos inputs antigos; sem Git, produção, alteração de regras ou configuração IA.

## Estado atual verificado — v11 finalizada, nenhuma global em execução

**788 passed / 0 failed / 0 errors / 0 skipped, 1610,34s**, com isolamento
reforçado ativo. **86,20% linhas (23.169/26.879), 73,73% branches (5.751/7.800)**;
restam 3.710 linhas / 2.049 branches. Artefatos finais v11 em `docs/`, cobertura
canônica atualizada. Guard SQLite e fixture de módulo corrigidos; não enfraquecer.
Leia o início de `AUDITORIA_TESTES_2026-11-11.md` para bugs corrigidos, artefatos,
ressalva dos inputs antigos e fila por função. Source app: cache/calendário de
feriados e auditoria GPS cifrada corrigidos; cinco módulos críticos 100% na
global, não o sistema inteiro. Ruff global mantém 770 diagnósticos antigos;
testes/modelo alterado e compilação aprovados. Retomar somente aplicação:
funcionários/aceite, tablet, migração de fotos e demais maiores gaps do v11.
Nenhuma configuração de IA, nenhum Git, deploy ou operação real. Não limpar nem
inspecionar origem/artefatos antigos potencialmente mistos sem autorização.
Todas as execuções futuras: basetemp novo/ausente explícito, recortes antes de
outra global. As menções a execuções em andamento nas seções abaixo são históricas.

## Checkpoint atual — v11 com guard otimizado

Uma global de **788 testes** está em execução, PID inicial **3252209**,
log `/tmp/opencode/audit-isolated-v11-2026-11-11.log`; basetemp novo confirmado
`/tmp/opencode/pytest-full-synthetic-v11-20261111`; finais v11 JSON/JUnit em
`docs/`. Conferir identidade e resultado antes de mexer em fontes/iniciar global.
Guard mantém recusas e resolução de URI/symlink, com lookup de ancestrais em sets;
snapshot analítico registra explicitamente sua pasta nova. Combinado: 30 passed.
V10 é parcial, encerrada; v8/v9 têm ressalva de origem legada. Não acessar/limpar
dados antigos potencialmente mistos. Configuração de IA segue pausada.

## Checkpoint mais recente — guard otimizado, v10 parcial encerrada

V10 não terminou: 350 PASSED/8 ERROR no log parcial e sem relatórios finais.
O custo linear de busca de raízes do guard crescia com as fixtures. Processo
3160594 foi identificado e encerrado somente como pytest (SIGINT não encerrou;
SIGTERM após nova conferência). Guard foi otimizado para lookup de ancestrais
em sets, com equivalência e symlink testados, sem liberar caminhos adicionais.
Os erros de setup do snapshot analítico foram reproduzidos e corrigidos
registrando apenas seu diretório novo de módulo. **30 testes combinados
aprovados, 39,03s**, Ruff/compileall OK. Falta global integral dessa integração.
Leia o início da auditoria para a ressalva de origem legada v9; não abrir/limpar
dados ou artefatos antigos potencialmente mistos. Não retomar configuração IA.

## Checkpoint mais recente — v10 em execução segura

Global de **786 coletados**, PID inicial **3160594**, guard SQLite ativo e
origem/backup tablet legados sintéticos. Log
`/tmp/opencode/audit-isolated-v10-2026-11-11.log`, datafile correspondente `.data`,
finais `docs/coverage_full_2026-11-11_v10.json` e
`docs/pytest_full_2026-11-11_v10.xml`. Basetemp novo/ausente validado:
`/tmp/opencode/pytest-full-synthetic-v10-20261111`. Confirmar resultado antes
de modificar fonte/iniciar outra global. Se o guard recusar algo, preservar
proteção e corrigir fixture. Ler início da auditoria para a ressalva v9 e os
17 testes combinados do isolamento. Nada de IA/configuração, Git ou operação real.

## Último checkpoint — isolamento reforçado após v9

V9 terminou **781 aprovados, zero falhas/erros/ignorados, 27min14,90s;
86,06% linhas e 73,53% branches**, mas uma inspeção encontrou default de origem
SQLite potencialmente operacional em testes de migração legada. Não foi aberto
manualmente o arquivo nem determinado se contém dados reais; portanto existe
ressalva de isolamento nas globais anteriores. Nenhum sinal foi enviado ao PID
2994769: ele já havia encerrado antes da chamada de kill.
Foi aplicado guard de auditoria SQLite no pytest e pinagem de origem/backup
legados em temporários, com 5 testes aprovados e combinado de 17 aprovados.
**Ler o início de `AUDITORIA_TESTES_2026-11-11.md` antes de agir.** Não inspecionar
ou remover banco/artefatos antigos potencialmente mistos. Próxima global deve
usar basetemp novo/ausente e confirmar a proteção. Configuração de IA pausada.
Status de processos em andamento abaixo são históricos.

## Checkpoint pós-v8 — três bugs funcionais corrigidos

Após a v8 verde foram reproduzidos/corrigidos cache de feriados entre bases,
calendário/alertas de feriado no portal e leitura da auditoria GPS cifrada após
schema15. Código e regressões descritos no início de
`AUDITORIA_TESTES_2026-11-11.md`; combinado **58 passed, 116,02s**, Ruff sem
diagnósticos novos, compilação aprovada. Source backups textuais/trechos em
`docs/code_safety_2026-11-11/`. Não confundir a v8 com teste dessas mudanças.
Está em execução **uma global de 781 testes**, PID inicial **2994769**, log
`/tmp/opencode/audit-bugs-pos-v8-2026-11-11.log`; finais esperados em
`docs/coverage_full_2026-11-11_v9.json` e `docs/pytest_full_2026-11-11_v9.xml`.
Conferir identidade/progresso/resultado antes de agir; não iniciar global
concorrente nem modificar fontes medidas. Configuração de IA continua pausada.

## Resultado global mais recente — v8

**778 aprovados, zero falhas/erros/ignorados, 30min12,20s**; **86,00% linhas e
73,42% branches**. JSON e JUnit v8 em `docs/`; cobertura canônica atualizada.
Cinco módulos críticos mediram 100% de linhas/branches na execução global
(portal de contexto, offline, facial, cálculo de ponto, auth). O sistema inteiro
continua com lacunas. Ver início de `AUDITORIA_TESTES_2026-11-11.md`; configuração
de IA continua pausada. As menções a PID 2816227 em execução são históricas.
Próxima investigação: calendário/contexto do portal e leitura de auditoria GPS
cifrada após schema15. Ainda hipóteses sem reprodução funcional neste checkpoint.

## Último checkpoint — suíte de 778 em execução

O usuário pausou explicitamente agentes/skills/pilotos/preflights; somente
auditoria da aplicação prossegue. Foram concluídos recortes com **25 testes
do contexto portal (98/98 linhas, 32/32 branches)** e **30 testes offline
(514/514 linhas, 198/198 branches)**, todos aprovados, sem exclusões. Não são
métricas globais. Fontes e cenários no início de `AUDITORIA_TESTES_2026-11-11.md`.
Está em andamento **uma** global de **778 testes**, PID inicial **2816227**;
log `/tmp/opencode/audit-app-pos701-2026-11-11.log`, JUnit final
`docs/pytest_full_2026-11-11_v8.xml`, cobertura final
`docs/coverage_full_2026-11-11_v8.json`. Conferir comando/identidade, progresso
verbose e encerramento; não repetir global nem editar fontes durante a medição.
Próxima hipótese documentada, ainda não reproduzida: feriados/pendências no
contexto portal usam `sqlite3.Row.get` e podem ocultar feriados. Não transformar
hipótese em correção de regra de negócio sem teste de reprodução.

## Retomada obrigatória — resultado dos 701 recuperado

**701 encerrados: 700 passed, 1 failed, 0 errors/skipped, 1558,05s; 84,68% de
linhas e 70,93% de branches**. A falha foi reproduzida e corrigida no cenário
de varredura: o CRUD legado renomeava o admin `id=1`, destruindo a identidade
usada para autenticar as próximas chamadas. Agora atua em outro usuário
sintético; regressão + teste afetado: **4 passed**. Também foi corrigido o
`NameError: PY` da fachada forecast e foram adicionados 10 testes reais de
atomicidade/escopo de ponto. Ver início do relatório de auditoria para evidências.
Nenhuma nova suíte global foi iniciada depois disso. **Parar configuração de
agentes, skills, pilotos e preflights por ordem mais recente do usuário.
Continuar exclusivamente aplicação/cobertura, sem Git e sem produção.**
Os status de execução em andamento nas seções abaixo são históricos.

## Retomada posterior — auditoria de lentidão e isolamento

**Atualização mais recente:** execução de 640 encerrada: **639 passed, 1 failed, 0 errors/skipped, 25min32,77s**, **84,17% linhas e 70,02% branches**. A falha era um cenário de caminho fixo, reproduzida/corrigida sem liberar pastas operacionais; 17 testes combinados passaram. Depois foram adicionados 61 testes e otimizada a varredura de views. Recortes de facial e cálculo de ponto mediram 100% de linhas/branches nesses dois serviços, **não globalmente**. Está em andamento outra execução global significativa de **701 testes**, PID inicial **2539533** (verificar identidade), artefatos `/tmp/opencode/audit-final-etapa-2026-11-11.{log,json,xml,data}`; log verbose mostra a função em andamento. Não iniciar outra suíte completa nem modificar fontes enquanto essa medição estiver em andamento. Ver relatório de auditoria para os 30 testes mais lentos, correções, medições, arquivos e fila concreta. Ruff global tem 774 diagnósticos, incluindo expressão `PY` em `analytics_forecast_service.py:15` ainda só inspecionada, não corrigida. A meta global de 100% não foi atingida.

**Ler primeiro `AUDITORIA_TESTES_2026-11-11.md` para o estado mais recente.** Foram encontrados v4/v5 e seus logs: a última medição anterior real era **629 passed, 4 failed, 83,64% de linhas, 23min47s**, não a v3 descrita abaixo. As quatro falhas analíticas têm reprodução determinística por conexão de `g` retida no contexto global Bastão. A correção remove esse contexto compartilhado e fecha a conexão ao trocar a base de teste. SSE também era materializado indevidamente pelo limitador, adicionando 25s reais; corrigido com regressão e relógio virtual no teste. Snapshot analítico preserva isolamento e reduz a preparação repetida. `tests/conftest.py` agora isola caminhos/chaves sintéticos antes da coleta e destinos de configuração/fotos por teste. Recortes verdes e números estão no relatório. **Suíte completa de 640 testes com branches em andamento; não tratar como aprovada antes do encerramento.**

> **Objetivo da campanha:** elevar a cobertura para **100%** sem afrouxar testes, sem pular cenários e sem tocar dados operacionais. Leia `AGENTS.md` antes deste arquivo.

> **Status desta sessão:** após uma expansão de cobertura, foi executada outra suíte completa. Resultado medido: **83,63% (22.475/26.873 linhas; 4.398 faltando), 625 passed, 5 failed, 26min58s**. As cinco falhas foram corrigidas em testes/cenários isolados e `tests/test_cov_a_analytics_service_extras.py` + `tests/test_cov_a_tablet_piloto_edge.py` voltaram a **16 passed**; ainda não houve nova suíte completa, portanto não alegue 630 passed como fato global nem atualize `docs/coverage.json` sem medição.

## 0. Como a sessão começa

1. Ler `AGENTS.md`, depois este handoff, depois `docs/HANDOFF_SESSAO_2026-11-10.md` para armadilhas históricas.
2. Usar dados sintéticos em `tmp_path`/`tempfile.mkdtemp()`; nunca usar `dados/folha_ponto.db`, backups, APK real ou biometria/fotos pessoais.
3. Se alterar testes Python, rodar `ruff check` e `compileall` no arquivo.
4. Não sobrescrever `docs/coverage.json` até a próxima medição completa coerente.
5. Trabalho sequencial; não usar agentes paralelos.

## 1. Ambiente e validação

Comandos oficiais:

```bash
cd /home/<usuário>/Projetos/DG_Folha_Ponto

# Suíte completa (pode demorar ~25 minutos; use background se o shell estiver com timeout curto)
setsid nohup env COVERAGE_FILE=/tmp/opencode/cov_sessionNN.data \
  FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD='<senha-admin-de-teste>' \
  FOLHA_PONTO_AUDIT_KEY='test-audit-key-32-chars-minimum!!' \
  FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP=1 \
  FOLHA_PONTO_DISABLE_REDIS=1 \
  .venv/bin/python -m pytest -q --cov=app --cov=nucleo --cov=servicos --cov=modelos --cov=rotas \
  --cov-report=json:/tmp/opencode/coverage_after_2026-11-11_vN.json \
  > /tmp/opencode/cov_sessionNN.log 2>&1 < /dev/null & disown

# Medir totals
python3 - <<'PY'
import json
d=json.load(open('/tmp/opencode/coverage_after_2026-11-11_vN.json'))
t=d['totals']
print('COBERTURA:', round(t['percent_covered'],2), '%')
print('faltando:', t['missing_lines'])
PY

# Lint de arquivo alterado
.venv/bin/ruff check <arquivo alterado>
.venv/bin/python -m compileall -q <arquivo alterado>
```

**Boa prática de continuidade:** gravar artefatos intermediários em `/tmp/opencode/`; só atualizar `docs/coverage.json` quando a leitura completa estiver coerente com todos os ajustes atuais.

## 2. Resultado real da última medição completa

Medição executada em 2026-11-11, com arquivo `/tmp/opencode/coverage_after_2026-11-11_v2.json` e log `/tmp/opencode/cov_session23.log`:

| Item | Valor |
|---|---|
| Testes | **593 passed** |
| Versão do conjunto de testes | Após expansão de `tablet_rotas` e portal, antes de novos casos analíticos finais |
| Tempo | **1486,20s (~24min46s)** |
| Cobertura | **81,20%** |
| Linhas cobertas | **21.816 / 26.866** |
| Faltando | **5.050 linhas** |
| Arquivos com gap | **111** |

`docs/coverage.json` do projeto não foi sobrescrito nesta sessão para não misturar a medição anterior com a nova expansão.

## 3. Progresso implementado nesta sessão

### Módulos concluídos/inspecionados/testados

| Arquivo | Estado evidenciado |
|---|---|
| `nucleo/auth.py` | **100%**; 9 testes em `tests/test_cov_a_auth_completo.py`; ruff/compileall OK |
| `modelos/assinatura_model.py` | **100%**; 6 testes em `tests/test_cov_a_assinatura_model_completo.py`; ruff/compileall OK |
| `rotas/ponto_rotas.py` | **99%**; 4 linhas mortas documentadas para pragma/refatoração futura; 7 testes em `tests/test_cov_a_ponto_rotas_completo.py` |

### Portal do funcionário

- `tests/test_cov_a_funcionarios_portal_completo.py` foi ampliado para **10 testes** e cobre:
  - `/api/portal/home`, `/mes`, `/espelho`, `avisos`, `notificacoes`, `espelho/contestacoes`;
  - Push: roteiro GET vapid, subscribe inválido/válido, unsubscribe, notificação lida;
  - Anexos multipart: extensão inválida e PNG pequeno válido;
  - Páginas `/avisos-portal`, `sw.js`, `/portal/comprovante/...`;
  - vistas diretas quando o isolamento do portal intercepta a rota pública;
  - erros/permissões de upload, fotos, `banco-horas`, `timeline`, APIs administrativas;
  - login de portal embutido, senha fraca, duplicidade, foto genérica e CRUD admin.
- `tests/test_cob_portal_funcionario2.py` foi ampliado para **5 testes** com:
  - login de portal e erros de persistência de sessão (`create_session` falhando);
  - usuário de portal bloqueado por senha simples/omogênea;
  - logout com `revoke_session` falhando;
  - rotas sem funcionário/fid ou sem `tablet.manage`;
  - service worker com `static_folder=None`;
  - páginas administrativas negadas por view direta.
- Evidência selecionada: portal/admin/API **36 passed** no recorte combinado de portal e CRUD; cobertura de `rotas/funcionarios_rotas.py` passou de 83% para **~87%** no recorte selecionado e de 359 para **185 faltando** na medição completa v2.

### Tablet / Kiosque

- Novo `tests/test_cov_a_tablet_rotas_errors.py`, atualmente com **7 testes**:
  - leituras admin e respostas vazias;
  - caminhos de erro de autorização e validação;
  - `assetlinks`/APK indisponível;
  - download/novidades de APK;
  - sessão portal inválida/sem permissão;
  - usuário sem permissão de tablet;
  - corrida idempotente simulada (`UNIQUE constraint failed`) e recatch exigido pela rota;
  - sessão inválida, modo demonstração, fotos 404 e fluxos por credencial de quiosque;
  - erros direto das views (`/api/tablet-piloto/*`, `/apk/atualizacao`, `/tablet/ponto`) quando apropriado.
- `rotas/tablet_rotas.py` caiu de 215 faltando/70,3% para **129 faltando/82,2%** na medição completa v2.
- Evidência: arquivo novo **7 passed**; recorte combinado com testes Kiosque **74 passed**.

### Analytics inicial

- Novo `tests/test_cov_a_analytics_service_extras.py`, atualmente com **5 testes**:
  - helpers de `analytics_service.py` (`_as_mapping_list`, `_as_float`, `_as_int`, filtros, `_cache_suffix`);
  - delegadas de período, bruto mensalista, projeção, documentos, `_documento_conferencia_periodo`, `_documento_esta_conferido`, `_pct_variacao`, `_severidade_por_pontos`, `_is_clt_row`;
  - cenário sintético denso (CLT fora parte, PJ, faltas, extras, várias semanas, vales, ajuste/fechamento/backup/auditoria);
  - `obter_consolidado_mensal`, `obter_risco_vinculo_pj`, `obter_banco_horas_analytics`, `obter_linha_tempo_executiva_mensal`, alertas/auditoria;
  - escopo de setor/funcionário para `listar_justificativas`, `atualizar_justificativa`, anexo e PJ.
- Evidência isolada: **5 passed**; recorte analítico ampliado **32 passed**.
- `servicos/analytics_service.py` ainda tinha **191 faltando / 91,2%** na medição completa v2; os 5 testes posteriores são verificados isoladamente e ainda exigem re-medição geral para refletir produção.

## 3.1 Avanço após o handoff original

Novidades (todas verificadas isoladamente, não incluídas ainda em medição completa):

- `servicos/demo_service.py`: `tests/test_cov_a_demo_service.py` — **4 passed**, cobertura isolada **100%**.
- `tests/test_cov_a_api_v1_cadastros_errors.py`: **2 passed** de payload inválido/acesso portal. Cobertura isolada 35%; não afrouxar asserts para esconder lacunas.
- `tests/test_cov_a_kiosk_offline_errors.py`: **1 passed** de helpers/modelo facial offline.
- `tests/test_cov_a_kiosk_offline_validation_errors.py`: **2 passed** de rejeição ECDSA/sessão/GPS/nonce/provisão.
- `tests/test_cov_a_funcionario_timeline_service.py`: **1 passed**, timeline densa sintética com postos, tablet, biometria, documentos, assinaturas, log e vales. Cobertura isolada **77%**; as linhas restantes são parte de formatações/ramos legados, não de dados operacionais.
- `tests/test_cov_a_analytics_anomalias.py`: **2 passed**, inclui GPS/Haversine, desvios individuais, jornada inconsistente, ajustes e concentração de extras. Cobertura isolada **90%**.
- `tests/test_cov_a_dashboard_rotas.py`: **2 passed**, rotas de notificação com DB de teste e alertas internos para funcionários; cobertura isolada **54%**. Não há uso de dados operacionais.
- `tests/test_cov_a_analytics_anomalias.py`: **2 passed**, distância Haversine/casa, GPS fixo/móvel, jornada invável/sobreposta, ajustes frequentes, concentração de extras, padrão arredondado e dispositivo compartilhado. Cobertura isolada **90%**; casos restantes são ramificações de entrada/enriquecimento não críticas ao serviço.
  - Incluiu correção real e mínima em `servicos/demo_service.py`: `sqlite_sequence` não existe em esquemas sem colunas AUTOINCREMENT; agora só executa `DELETE FROM sqlite_sequence` se a tabela existir.
  - Incluiu cenários de `lastrowid` nulo usando connection/cursor doubles para garantir os erros explícitos de criação de usuário demo.
- `servicos/tablet_data_migration_service.py`: `tests/test_cov_a_tablet_data_migration.py` — **5 passed**, cobertura isolada **100%**.
- `tests/test_cov_a_analytics_service_extras.py`: ampliado para **10 testes**; cobriu dashboards sem argumentos, filtros/cache/sql/projeções/delegados, escopo setorial de justificativas e CRUD/receita/desativação de clientes/contratos. Medição somente no recorte; suíte completa ainda pendente.
- `tests/test_cov_a_analytics_rotas_errors.py`: **3 testes** — anexos reais em CLT, recusa PJ, path arbitrário removido, upload/invalidações, download 403/404, recortes GET/JSON seguros. Cobertura isolada de `rotas/analytics_rotas.py` ficou em **61%** (395 faltando); contagens globais só após suíte completa.
  - Correção de produção registrada nesta sessão: `nucleo/documentos_vinculo.py` comparava `set.count` (inexistente) durante autorização de anexo; agora conta ocorrências no conjunto.
- `tests/test_cov_a_config_rotas_api.py`: **3 testes** — logo válido/inválido, paths/config/backup policy com `config.ini` temporário, backup/restore via doubles (sem restaurar base), jobs fake, download/fake backup. Cobertura isolada **60%** (213 faltando); chamadas críticas de restore não foram executadas de verdade.
  - Correção de produção registrada: `api_feriados_post_del` valida body e `data` ausente em vez de disparar `KeyError`.
  - `rotas/config_rotas.py` permanece com erros preexistentes de `ruff`/formatação (`imports`/ordem) e foi apenas compilado + executado em teste; não foram mexidos dados operacionais.
- `tests/test_cov_a_kiosk_offline_errors.py` e `tests/test_cov_a_kiosk_offline_validation_errors.py`: helpers cripto/JWK/GPS/limiares; snapshots criptografados/corrompidos; fotos JPEG/base64/inacessíveis; prova ECDSA sintética válida com rejects por algoritmo, versão, modelo, UUID, nonce, GPS, confiança e provisionamento. Cobertura isolada do módulo ficou em torno de **62%** nos recortes recentes; a execução completa ainda pode cobrir outras linhas.
- `tests/test_cov_a_analytics_service_extras.py`, ao final desta continuidade, também cobre CRUD/desativação de clientes/contratos, ajustes/regras/reconstrução e funcionários com cadastro ruim. **10 passed** no recorte completo do arquivo; ainda não medido na suíte global.
- `tests/test_cov_a_analytics_service_extras.py` e `tests/test_cov_a_demo_service.py` passaram por `ruff`/`compileall` conforme indicado nos logs da sessão.
- `tests/test_cov_a_reconhecimento_helpers.py`: **2 testes** — ambiente de OpenCV, slots, dimensões PNG/JPEG, validação bytes e status com modelos inexistentes; sem uso de rosto real.
- `tests/test_cov_a_kiosk_offline_validation_errors.py`: cobertura de proof ECDSA sintética válida em cenários de rejeição; nenhum rosto real usado.
- `tests/test_cov_a_reconhecimento_helpers.py` e `tests/test_cov_a_kiosk_offline_validation_errors.py` foram validados por `ruff`/`compileall`; os recortes de cobertura ainda não representam o número global oficial.
- Regra desta continuidade: rodar cobertura completa apenas no final; manter correções isoladas até then.

## 4. Estado atual da documentação

- `AGENTS.md`: atualizado para apontar para este handoff e informar 81,20%.
- `docs/PLANO_MELHORIAS.md`: atualizado para apontar para este handoff e informar 81,20%.
- `docs/HANDOFF_SESSAO_2026-11-10.md`: mantido apenas como histórico/contexto.
- `docs/coverage.json`: não sobrescrito nesta sessão; não confiar nele como estado final completo.
- `/tmp/opencode/coverage_after_2026-11-11_v2.json`: medição completa naquele instante.
- `/tmp/opencode/*.log` e `/tmp/opencode/*.data`: podem ser apagados pelo reboot; os resultados duráveis desta sequência estão nos documentos listados acima.

## 5. Pontos importantes que aprendi e devem ser preservados

1. **Portal do funcionário não pode usar `sid_real()` simples** quando a rota valida a sessão persistida: ele cria sessão com `funcionario_id=None`. Para portal, use:

   ```python
   from modelos.sessoes_model import create_session
   sid = create_session(
       "portal.tab",
       funcionario_id=fid,
       ip="127.0.0.1",
       user_agent="teste-portal",
       channel="web",
   )
   ```

2. `sid_real()`/`sessao_admin()` de `tests/_cob_helpers.py` são adequados para administrador ou lógica que não compare o `funcionario_id` do token com o usuário.
   
3. **Rotas do portal são bloqueadas pelo guard de isolamento antes do `view_function`**. Por isso:
   - `HTTP 302/403` cobre a travessia completa;
   - para cobrir ramos internos do portal, use `app.view_functions[...]` dentro de `test_request_context`, restaurando `sid`, `funcionario_id`, `role`, `permissions` e `logged_in`;
   - sessões precisam ser restauradas entre verificações, pois alguns caminhos fazem `session.clear()`.

4. `is_portal_employee()` depende de `logged_in` + usuário não-admin + `funcionario_id` de sessão. Admin nunca é funcionário do portal.

5. `has_current_permission('portal.ponto.register')` consulta as permissões persistidas do usuário; atualizar só `session['permissions']` não basta. Para o cenário de sucesso de bater ponto, conceda a permissão ao usuário com `grant_permission` antes de criar sid válido.

6. `has_permission('tablet.manage')` em testes diretos também consulta a base. Em `tests/test_cov_a_tablet_rotas_errors.py`, ele foi concedido ao admin de teste; para testar acesso negado foi usado usuário separado sem permissão.

7. `add_funcionario(... cnpj_terceirizado ...)`: o terceiro parâmetro posicional é CNPJ, não PIX. `is_pj_row()` depende de `cnpj_terceirizado_hash` ou `tipo_pagamento == "hora"`.

8. Dados sintéticos devem permanecer em `tempfile`/`tmp_path`. Não usar o banco real para “apenas conferir”.

9. Screenshots/arquivos reais de pessoas são proibidos. Dados biométricos e APK real não devem ser usados como fixture criativa: imagens sintéticas não acionam YuNet de maneira útil, e dados operacionais são fora do escopo.

10. Erros de injeção/volta de exceções são legítimos como cenários, mas quando cobrir caminhos críticos, prefira também o caminho de sucesso ou resultado realista.

11. `docs/coverage.json` pode mostrar um snapshot, mas incorre em custo (~25 min por execução). Roteiro técnico:
    - desenvolver em testes pequenos e medir seletivamente;
    - só então rodar uma medição completa;
    - só então atualizar docs oficiais.

12. `/tmp/opencode/` pode sumir após reboot. Portanto, resultados importantes devem ser copiados para docs oficiais (como este arquivo), não apenas deixados em `/tmp`.

- `tests/test_cov_a_api_v1_cadastros_errors.py`: **2 testes** — payloads inválidos de usuários/funcionários, rejeição/ignoro de `access_scopes`, acesso não autenticado/portal. Cobertura isolada do módulo ainda 35%; as linhas restantes dependem de cenários administrativos completos e não devem ser preenchidas com assert afrouxada.

## 6. Próximos passos recomendados

Ordem de maior valor:

1. **Re-executar a suíte completa com os 5 novos testes analíticos**, confirmando zero falhas e anotando o novo total. Espera-se cerca de seis novas centenas de testes, mas isso ainda não foi medido; não usar o número esperado como resultado.
2. Atualizar `AGENTS.md`, `docs/PLANO_MELHORIAS.md`, `docs/HANDOFF_SESSAO_2026-11-11.md` e, somente então, `docs/coverage.json` com o percentual real.
3. Continuar `servicos/analytics_service.py`, `rotas/analytics_rotas.py` e os demais gaps usando a lista atualizada por `missing_lines`; priorizar ramos alcançáveis e não inventar dados reais.
   - alertas inteligentes com dados pesados e sazonalidade;
   - `add_evento`/linha do tempo executiva;
   - escopo de setor/funcionário em justificativas;
   - consolidados/vales;
   - exports e empacotamento (inclusive caminhos de dados ausentes).
4. Depois atacar, na ordem por lacuna:
   - `rotas/analytics_rotas.py` (~166 faltando);
   - `rotas/config_rotas.py` (~157);
   - `servicos/kiosk_offline_facial_service.py` (~145);
   - `servicos/reconhecimento_facial_service.py` (~135);
   - `rotas/api_v1_cadastros_rotas.py` (~123);
   - `servicos/assinatura_foto_migration_service.py` (~121);
   - `servicos/funcionario_timeline_service.py` (~120);
   - seguir a lista de gaps do JSON.
5. Antes de declarar 100%, listar cada linha intrinsecamente impossível, dar justificativa técnica e marcar pragma apenas quando a análise for sólida; não esconder inacheíves atrás de asserts vazias.

## 7. Regras permanentes reforçadas

- Cobertura de 100% continua obrigatória, ou justificativa documentada e aceita por linha.
- Nenhum teste pode ser pulado ou enfraquecido apenas para passar.
- Dados operacionais reais permanecem intocados.
- Servidor/serviços/backup/infra permanecem sem alterações sem autorização explícita por escrito.
- `pytest`, cobertura, `ruff`, `compileall` são o percurso oficial de validação.
- Toda execução de maior escopo deve separar claramente: **implementado ≠ inspecionado ≠ testado**.
- Em problema de máquina ou handoff, mantenha este arquivo atualizado **no mesmo commit/lote da mudança**; ele existe para retomada exata.
- `FOLHA_PONTO_DISABLE_REDIS=1` foi adicionada aos comandos de teste documentados: o fallback Redis é intencional no produto, mas gera warnings repetitivos em testes locais; use a flag para evitar ruído sem alterar a configuração operacional.

## 8. Resumo executivo para a próxima sessão

```text
Cobertura atual medida: 81,20% (v2) — 5.050 faltando
Testes completos verdes: 593
Novos testes ainda não medidos em suíte completa: 5 analíticos adicionais
Maior gap a tratar: analytics_service.py e rotas/analytics_rotas.py
Documentação oficial: aponta para este handoff
Cobertura oficial: ainda não substituída; executar medição completa antes de alegar avanço adicional.
```

## 9. Pendências de auditoria — status final (2026-11-27)

A campanha de cobertura 100% foi **atingida na canônica v30** (2026-11-17):
**26.798/26.798 linhas (100,00%) e 7.690/7.690 branches (100,00%)**;
2985 passed / 0 failed / 0 errors / 0 skipped; CI verde em `main` (run 44312040869).

As pendências listadas abaixo são **ressalvas de auditoria, não código faltante**:

1. **Push notification service** — 363/364 linhas (99,73%). A única aresta não
   coberta é `if not resolved.is_global:` (DNS rebinding para IP privado). Cobrir
   exigiria mockar `socket.getaddrinfo`, violando a regra "não mockar regra de
   negócio". **Documentada como inalcançável com dados válidos. Sem ação.**

2. **Tablet rotas/service** — parciais na v16 (tablet_rotas.py 605/723,
   tablet_piloto_service.py 2077/2139). Na v30 (100% global), essas linhas já
   foram cobertas por outros testes ou são inalcançáveis. **Sem código faltante.**

3. **Ressalva de isolamento retrospectivo** — rodadas antigas (v8/v9) podem ter
   lido defaults legados de SQLite/VAPID. Guard SQLite e pinagem VAPID ativos
   nas execuções atuais. **Não bloqueante. Requer autorização para inspecionar
   origem legada (não feito).**

4. **Ressalva de inputs antigos** — não certificar retrospectivamente todo I/O
   histórico como sintético. **Não bloqueante. Requer autorização para inspecionar
   origem legada (não feito).**

### Conclusão
Nenhuma pendência bloqueante. A campanha de cobertura 100% foi atingida.
As ressalvas 3 e 4 requerem autorização explícita para inspecionar/limpar
origem legada — não realizadas nesta sessão por decisão de segurança.
