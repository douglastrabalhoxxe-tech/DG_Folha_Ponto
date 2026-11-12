# Auditoria da infraestrutura de testes — 2026-11-11

## Estado mais recente — auth_rotas (PAUSA urgente 2026-11-12)

Usuário reiniciará o PC; nenhum pytest ativo. **Somente auth_rotas foi
trabalhado.** `tests/test_auth_rotas_cobertura.py` (60 casos): standalone
**59/60** (012); falha de assert conhecida corrigida na fonte sem re-executar.
Recorte 387/434 linhas, 82/110 branches; combinado (desatualizado) 394/434,
90/110. Detalhes: `docs/EVIDENCIAS_AUTH_ROTAS_2026-11-12/README.md`.
Os outros sete módulos do pedido (tablet_rotas, relatorios_rotas,
config_rotas, monitoring_service, funcionarios_rotas, app.py, dashboard_rotas)
**nunca iniciados**; só mapeamento v17 por função. Modo coordenador-
sequencial; skills carregadas; sem agentes/Git/produção; canônica segue **v17**.

## Estado mais recente — lote analytics_profitability + global v17

**Implementado:** `tests/test_analytics_profitability_contracts.py` (37 casos;
ver evidência em `docs/EVIDENCIAS_PROFITABILITY_2026-11-12/`). Nenhuma regra
de negócio alterada.

**Testado:** standalone 37/37; combinado 59 passed/66,28s exit=0.
`servicos/analytics_profitability.py`: **307/315 linhas e 105/112 branches**
(108/112 no combinado). Ruff/compileall OK. Lacunas restantes (289, 448–449,
582–586, 640) são caminhos inalcançáveis com dados válidos, documentados sem
pragma/exclusão.

**GLOBAL v17 aprovada:** wrapper `/tmp/opencode/run_audit_v17_20261112.py`;
coleta **1273** (1236 + 37); **1273 passed / 0 failed / 0 errors / 0 skipped,
1931,93s (32:12), exit=0**; JUnit 1273/0/0/0; fontes inalteradas
(`source-verification.json` unchanged=true). **Canônica v17 publicada**
(`docs/coverage.json` ≡ JSON v17 em totais e por arquivo): **89,1028% linhas
(23.974/26.906)**, faltam **2.932**; **78,7910% branches (6.152/7.808)**,
faltam **1.656**. Vs v16: +68 linhas/+36 branches (analytics_profitability
finalmente medido globalmente: 307/315). Maiores faltantes v17:
`tablet_rotas.py` 118/60, `relatorios_rotas.py` 117/52, `config_rotas.py`
115/74, `monitoring_service.py` 110/56, `funcionarios_rotas.py` 100/70,
`app.py` 96/49. Sem agentes paralelos, Git ou produção.

## Estado anterior — gate APK release + global v15

### Lote APK release integrado (coordenador, sequencial; sem agentes)

**Implementado/corrigido:** `tests/test_apk_release_contracts.py` (10 casos)
foi finalizado para isolar o banco por teste (`_fresh_db`: set_db_path_for_testing
+ init_db em tmp_path). A primeira execução standalone deu **4 failed/6 passed**;
causa comprovada: default de DB compartilhado da suíte com vazamento de eventos
`apk_release` entre testes do mesmo módulo. Não era defeito da aplicação;
nenhuma regra de ponto/autorização/criptografia foi alterada e nenhuma asserção
foi afrouxada. Backup/hashes: `.opencode/safety/apk-release-contracts-20261112/`
(antes `c7e5cdd2…`, depois `1234295f…`).

**Testado:** standalone 10/10 (12,10s, exit=0). Combinado com
`test_android_apk_isolation.py`, `test_cob_servicos_auxiliares.py`,
`test_cob_servicos_diretos.py`, `test_sqlite_isolation.py`,
`test_vapid_isolation.py`: **53 passed/36,06s, exit=0**, JUnit 53/0/0/0.
`servicos/apk_release_service.py`: **171/171 linhas, 54/54 branches**
(standalone e combinado); `servicos/android_apk_service.py`: **117/117 linhas,
32/32 branches** (combinado). Ruff/compileall aprovados. Artefatos:
`docs/EVIDENCIAS_APK_RELEASE_2026-11-12/`; recortes em
`/tmp/opencode/audit-apk-release-*-20261112-00{2,3}/`.

### Bloqueio de especialistas registrado

O piloto com dois especialistas somente de leitura falhou no lançamento por
**cota free esgotada** (`opencode/deepseek-v4.1-flash-free`); aloteamento
sequencial sem agentes adotado por decisão do usuário ("sem agents paralelo").
Sem fallback automático nem troca silenciosa de modelo. `.opencode/ownership.json`
registra o bloqueio.

### Global v15 concluída com 1 ERROR (pôs-regressão) — não é canônica

**1232 passed / 0 failed / 1 error / 0 skipped, 1995,31s (33:15), exit=1**;
fontes inalteradas (`source-verification.json`: unchanged=true). JUnit
`docs/pytest_full_2026-11-12_v15.xml`: 1233 entradas, 1 erro, 0 falhas/skips.
Causa raiz comprovada: migração 16 (`empresa_dominio`) aplicou o ALTER; o
INSERT em `schema_migrations` (bookkeeping) falhou com "database is locked"
e **não estava no retry** — a unidade inteira abortou no ROLLBACK (atômico,
mas vermelha). Um setup de teste, não regra de negócio.

**Correção mínima de aplicação:** `nucleo/migrations.py` retenta a unidade
completa (SAVEPOINT → apply → INSERT bookkeeping → RELEASE) com
`_retry_locked` (mesmo backoff 0.5×(n+1), máx. 5 tentativas); erros não-
"locked" propagam sem retry; rollback/savepoint preservados. Difusão total:
somente a região de retry/bookkeeping (ante `c8cc557a…` em
`.opencode/safety/apk-release-contracts-20261112/migrations.py.before`).
**Testes de regressão:** `tests/test_migration_bookkeeping_retry.py` (3 casos:
lock injetado 2× no bookkeeping → sucesso íntegro com 16 e 20 aplicadas;
IntegrityError no bookkeeping não é retentado; reaplicação após falha
definitiva). Ruff/compileall OK. Combinado com migrações/tablet/APK/isolamento:
**186 passed/104,70s, exit=0**; o param que falhou passa isolado e combinado.
**v15 não vira canônica.** Uma global v16 mediu o estado pós-correção:
**1236 passed / 0 failed / 0 errors / 0 skipped, 1977,85s (32:58), exit=0**;
JUnit 1236/0/0/0; fontes inalteradas (`source-verification.json` unchanged=true).
**Canônica v16 publicada** (`docs/coverage.json` ≡ JSON v16 em totais e por
arquivo): **88,8501% linhas (23.906/26.906)**, faltam **3.000**;
**78,3299% branches (6.116/7.808)**, faltam **1.692**. Onze módulos 100% na
global (nove anteriores + `android_apk_service.py` 117/117/32/32 e
`apk_release_service.py` 171/171/54/54). Tablet finalmente medido globalmente
(`tablet_piloto_service.py` 2077/2139; `tablet_rotas.py` 605/723 — ainda com lacunas).
Maiores faltantes v16: `tablet_rotas.py` 118/60, `relatorios_rotas.py` 117/52,
`config_rotas.py` 115/74, `monitoring_service.py` 110/56, `funcionarios_rotas.py`
100/70, `app.py` 96/49, `dashboard_rotas.py` 95/57, `auth_rotas.py` 80/37,
`analytics_service.py` 78/72, `analytics_profitability.py` 76/40,
`backup_service.py` 76/39. Sem agentes paralelos, Git ou produção.

### Global v15 iniciada

Wrapper `/tmp/opencode/run_audit_v15_20261112.py`; única global; destinos
`docs/coverage_full_2026-11-12_v15.json` e `docs/pytest_full_2026-11-12_v15.xml`;
basetemp novo `/tmp/opencode/pytest-full-synthetic-v15-20261112-001`; datafile
dentro de TMPDIR próprio; fontes congeladas com verificação SHA-256 antes/depois.
**Coleta confirmada: 1233** (1049 v14 + 149 lote tablet + 25 isolamento APK +
10 contratos); a suposição de 1084 estava errada por esquecer o lote tablet fora da v14.
**Resultado pendente; canônica segue v14.**



### Gate APK concluído — isolamento do catálogo comprovado em recorte

**Implementado/testado pelo coordenador, sem agentes:** novo
`tests/test_android_apk_isolation.py` com **25 casos** e pinagem APK no
`tests/conftest.py` (pré-coleta e por teste). Cobre catálogo sintético, env de
ponto, Asset Links, fallbacks, MIME estrito/limite, APK ausente/ilegível,
rollback/monitoramento, serialização, tipo inválido, `version_code` inválido e
caminho relativo. Origem `runtime/apk/` e `config/android_assetlinks.json` não
foram lidas nem limpas; só metadados de diretório foram listados.

**Correções de cenário, sem mudar aplicação:** comparação passou de
`_COLLECTION_BASE.parent.name` para `_COLLECTION_BASE.name`; APK externo passou
a `10.0.0-interno.100` para não empatar com o catálogo; fingerprints string
foi colocada dentro de lista para alcançar a validação correta; ordem esperada
de `android_apk_publicados()` é `["ponto", "portal"]`.

**Testado:** recorte combinado de **69 passed, zero falhas/erros/skips,
72,80s, exit=0**; JUnit 69/0/0/0, 72,883s. Basetemp novo
`/tmp/opencode/pytest-apk-isolation-20261112-006`; artefatos em
`/tmp/opencode/audit-apk-isolation-20261112-006/` e cópias duráveis em
`docs/EVIDENCIAS_APK_2026-11-12/`.

| Módulo — recorte | Linhas | Branches |
|---|---:|---:|
| `servicos/android_apk_service.py` | **117/117** | **32/32** |
| `servicos/apk_release_service.py` | 110/171 | 24/54 |
| `rotas/tablet_rotas.py` | 468/723 | 85/186 |

Zero exclusões novas. O 100% vale somente para `android_apk_service.py` neste
recorte; a canônica **continua v14**: 88,0953% linhas/77,0689% branches, 1049
testes. `apk_release_service` e `tablet_rotas` seguem parciais. Nenhum pytest
ativo, nenhuma global/v15 iniciada. Sem Git, produção ou mudanças de IA.

### Pausa para reboot — lote tablet/cripto validado em recortes, global posterior pendente

Usuário pediu encerrar e salvar tudo antes de reiniciar o PC. **Nenhum pytest
ativo, nenhuma v15 iniciada; não iniciar mais testes nesta sessão.** Artefatos
textuais/código essenciais foram persistidos em
`docs/EVIDENCIAS_TABLET_2026-11-12/` (README, manifesto SHA-256, summary, log,
JUnit, JSON, fases e runners). Não foram copiados DBs, fotos, dados operacionais
ou chaveiros. Runners podem ser restaurados pelo `checkpoint_tools.py
--restore-runners` documentado no README. A canônica **continua v14, anterior
ao lote**: 88,0953% linhas/77,0689% branches; não somar recortes à global.

**Implementado — proprietário único coordenador, sem agentes:**

| Arquivo novo | Casos | Contrato principal |
|---|---:|---|
| `tests/test_tablet_sensitive_protection_contracts.py` | 52 | AEAD/MAC reais, preservação, schema legado, rollback e ausência de efeitos |
| `tests/test_tablet_privacy_read_contracts.py` | 34 | Exclusão/restauração, bases separadas, consultas, imagens e limites |
| `tests/test_tablet_sync_count_boundaries.py` | 10 | HTTP/credencial real de dispositivo, recusas e idempotência |
| `tests/test_tablet_erasure_noop.py` | 7 | UPDATE ignorado e symlink, preservação de arquivos/estado |
| `tests/test_tablet_crypto_fault_contracts.py` | 30 | Keyring/envelope, limites e falhas de I/O |
| `tests/test_tablet_crypto_boundary_extras.py` | 16 | Contexto AEAD, MAC independente, envelopes/imagens inválidos |

**149 casos novos**, todos incluídos no combinado final. Módulos compartilhados,
fixtures/conftest e documentação ficaram reservados ao coordenador. Nenhuma
delegação: variante efetiva de subsessões não atestável; não se alterou IA.

**Duas falhas reproduzidas/corrigidas em `servicos/tablet_piloto_service.py`:**

1. `_total_comando`: `raw or 0` convertia `[]`/`{}` em zero. Reprodução HTTP
   real com credencial sintética persistida: **8 failed/2 passed, 19,89s**, comando
   retornando 200/concluído nos oito payloads inválidos. Agora o guard recusa
   `(bool, dict, list)`, com 400 e sem finalizar/auditar; zero válido e repetição
   idempotente preservados. Só contadores de retorno do comando, não regra de ponto.
2. `excluir_biometria`: sob trigger SQLite real `RAISE(IGNORE)`, retornava False
   mas apagava a foto ativa. Reprodução: **2 failed/5 passed, 16,19s**, nas bases
   unificada e separada. Limpeza final agora faz unlink somente se rowcount > 0;
   sem UPDATE efetivo, restaura o arquivo. Nenhuma autorização afrouxada.

Backup **integral de código** anterior ao lote e manifesto:
`.opencode/safety/tablet-sensitive-20261112/tablet_piloto_service.py.before`,
SHA-256 `cfa9a68fb62643dc89986aa57b8541fd63b6f468929bddc02251a84002e579af`.
Também preservado o novo teste de privacidade antes do ajuste de imports;
SHA-256 `adace5bb27b61c7efb1d18475f3cc4a911da9c6646e4ac4b0a4989359b71fa90`.
Diff/AST confirmam apenas `_total_comando` e `excluir_biometria` alteradas no
serviço; cálculo/registro oficial, autorização e cripto não foram modificados.

**Testado — comando na raiz, executado sequencialmente pelo coordenador:**

```text
.venv/bin/python /tmp/opencode/run_audit_tablet_targeted_20261112.py tablet-final-20261112-004 tests/test_tablet_sensitive_protection_contracts.py tests/test_tablet_privacy_read_contracts.py tests/test_tablet_sync_count_boundaries.py tests/test_tablet_erasure_noop.py tests/test_tablet_crypto_fault_contracts.py tests/test_tablet_crypto_boundary_extras.py tests/test_cov_a_tablet_data_migration.py tests/test_cov_a_tablet_piloto_devices.py tests/test_cov_a_tablet_piloto_helpers.py tests/test_cob_tablet_biometria.py tests/test_cob_tablet_servicos.py tests/test_sqlite_isolation.py tests/test_vapid_isolation.py
```

**214 passed/141,23s, exit=0**, zero falhas/erros/skips. JUnit: 141,276s.
Basetemp novo/ausente `/tmp/opencode/pytest-tablet-final-20261112-004`; datafile
sob TMPDIR próprio. Originais em `/tmp/opencode/audit-tablet-final-20261112-004/`;
cópias verificadas duráveis em `docs/EVIDENCIAS_TABLET_2026-11-12/final/`.
Antes: helpers **52 passed/53,153s JUnit**; combinado intermediário de 147 verde;
reprodução unitária de contagem em privacidade tinha 1 failed/33 passed, depois
coberta pela reprodução HTTP. Não tratar resultados intermediários como global.

**Métricas do recorte final (não globais):**

| Módulo/função | Linhas | Branches |
|---|---:|---:|
| `nucleo/tablet_data_crypto.py` | 171/171 | 38/38 |
| `_protect_device_sensitive` | 17/17 | 10/10 |
| `_protect_batida_sensitive` | 16/16 | 10/10 |
| `excluir_biometria` | 48/48 | 18/18 |
| `_mobile_origin_notes` | 31/31 | 14/14 |
| `_total_comando` | 10/10 | 4/4 |
| `_decode_data_url_image` | 21/21 | 6/6 |
| `listar_quem_bateu_hoje` | 25/25 | 11/14 |
| `ler_foto_biometria` | 13/14 | 4/4 |

Zero novas exclusões/pragmas/skips. As três arestas de lista/data no mapa não
foram forçadas por mocks da regra; listar_batidas filtra data e a própria função
constrói listas. A leitura de foto tem retorno positivo cifrado coberto em outros
recortes históricos, não neste combinado. Não afirmar 100% do serviço inteiro.

Telemetria observacional de todas as fases, sem fixtures/decisões alteradas:
214 setups, soma **80,747s**, máximo 9,059s; 214 calls, soma **48,220s**, máximo
2,373s; 214 teardowns, soma **1,946s**, máximo 0,081s. Somas não são a duração
total JUnit (inclui outros custos); não inferir ganho global controlado.
Ruff dos seis testes e compileall global aprovados. Ruff global:
**770 diagnósticos antigos/169 arquivos, nenhum novo** por arquivo/código/
mensagem contra baseline; JSON preservado em `EVIDENCIAS_TABLET_2026-11-12/`.

**Limite de isolamento novo, só inspecionado — próximo gate obrigatório:**
`android_apk_service.py` usa defaults `runtime/apk/`, busca a versão mais recente
do Portal e pode calcular hash do arquivo. O serializador de dispositivo,
chamado por autenticação dos novos testes HTTP, pode consultar esses defaults.
Origem/existência/conteúdo não foram inspecionados manualmente; não é possível
certificar retrospectivamente todo esse I/O como sintético. Não abrir/limpar
origens nem artefatos antigos. `tests/conftest.py` foi lido/hash conferido, mas
**nenhuma pinagem APK foi implementada** antes desta pausa. Não confundir o guard
SQLite com sandbox de todo I/O. Ressalvas anteriores SQLite/VAPID preservadas.

Após reboot: backup de conftest de código; pinagem APK/Asset Links/catálogo e
fallbacks pré-coleta/por teste em temporários; regressão de isolamento, recortes
Android e combinado tablet; lint/revisão/compileall; só então uma global nova
com fontes congeladas. Não repetir os bugs comprovados nem iniciar global v15
antes desse gate. Sem Git, deploy, serviços operacionais ou fotos pessoais.

### Global v14 aprovada — nova baseline canônica, meta de 100% ainda aberta

**Testado:** 1049 passed, 0 failed/errors/skipped, **2267,15s (37:47,15)**.
`pytest.exit=0`; JUnit 1049/0/0/0, 2266,259s. `source-verification.json` confirma
`unchanged=true`, lista de mudanças vazia; PIDs 1050708/1050715 encerrados.
Artefatos duráveis: `docs/coverage_full_2026-11-12_v14.json` e
`docs/pytest_full_2026-11-12_v14.xml`. Log/manifestos/datafile exclusivos em
`/tmp/opencode/audit-v14-20261112-001/`. Nenhum pytest ativo neste checkpoint.

**Medição global:** linhas **23.695/26.897 = 88,0953%**, faltam **3.202**;
branches **6.016/7.806 = 77,0689%**, faltam **1.790**, 1.278 parciais. Métrica
combinada coverage.py: 85,6151%, não é percentual de linhas. Mantidas 555 exclusões
antigas, nenhuma nova. Comparada à v12 válida: +261 linhas e +106 branches cobertos;
denominadores +15 linhas/+4 branches. Não somar métricas de recortes.

**Publicado pelo coordenador**, após conferência de saída/JUnit/JSON/fontes:
`COVERAGE_FILE=/tmp/opencode/audit-v14-20261112-001/tmp/coverage.data .venv/bin/python -m coverage json -o docs/coverage.json`.
Verificação programática confirmou igualdade dos totais e de todo `files`
(linhas/branches/funções) com o JSON original v14; só metadados de geração podem
diferir. Não reabilitou guard, não acessou dados operacionais, não alterou fontes.

Nove módulos críticos mediram 100% de linhas/branches **na global**:
`nucleo/auth.py` 438/438 e 166/166; `nucleo/documentos_vinculo.py` 70/70 e 18/18;
`rotas/api_v1_portal_rotas.py` 198/198 e 32/32;
`servicos/assinatura_foto_migration_service.py` 477/477 e 186/186;
`servicos/kiosk_offline_facial_service.py` 518/518 e 200/200;
`servicos/ponto_service.py` 204/204 e 56/56;
`servicos/portal_ponto_service.py` 98/98 e 32/32;
`servicos/portal_solicitacoes_service.py` 178/178 e 48/48;
`servicos/reconhecimento_facial_service.py` 388/388 e 120/120. Isso **não certifica
o sistema inteiro nem acurácia biométrica/entrega Web Push externa**. Push mantém
363/364 linhas e 105/106 branches; defesa de IP literal preservada sem exclusão.

**Inspecionado/limites:** guard SQLite e pinagens VAPID/legado permaneceram ativos;
esta rodada não remove a ressalva retrospectiva dos inputs antigos. Não houve
Git, deploy, dados/fotos pessoais ou configuração IA. Revisão local do lote e
Ruff/compilação foram feitos antes da global; fontes inalteradas. Ruff global
mantém 770 diagnósticos antigos/169 arquivos, nenhum novo; não é lint global limpo.
Sem revisão independente por subagente, cuja variante efetiva não foi atestável.

#### Próxima fila v14 — faltantes linhas/branches

| Arquivo | Linhas | Branches |
|---|---:|---:|
| `rotas/tablet_rotas.py` | 122 | 62 |
| `servicos/tablet_piloto_service.py` | 119 | 90 |
| `rotas/relatorios_rotas.py` | 117 | 52 |
| `rotas/config_rotas.py` | 115 | 74 |
| `servicos/monitoring_service.py` | 107 | 55 |
| `app.py` | 101 | 50 |
| `rotas/funcionarios_rotas.py` | 100 | 70 |
| `rotas/dashboard_rotas.py` | 95 | 57 |
| `rotas/auth_rotas.py` | 80 | 37 |
| `servicos/analytics_service.py` | 78 | 72 |
| `servicos/analytics_profitability.py` | 76 | 40 |
| `servicos/backup_service.py` | 76 | 39 |

Unidade candidata tablet: `_protect_device_sensitive` **15/9** e
`_protect_batida_sensitive` **14/9**, exigindo chaves/SQLite sintéticos e cripto
real, sem alterar ponto. Demais gaps prioritários: rotas `api_tablet_batidas`
11/3, `tablet_ponto` 8/5, lote 8/3; relatórios `api_relatorio_assinatura_foto`
19/5, `api_relatorio_assinar` 16/3 e aceites 14/6. Preservar self-service, CSRF e
sessões persistidas. Analytics profitability segue 76/40; candidato secundário,
não novo achado reproduzido. Nova global só depois de lote relevante/combinado.

#### Maiores durações v14

Log `--durations=30`: call de todas views 154,68s e mapa 111,90s; views públicas
com sessão real 44,42s; páginas portal 28,73s; expiração banco-horas 26,82s.
Os 30 maiores foram estágio call; setup/teardown não individualizados nesse
recorte das durações. Não inferir duração zero nem otimização global controlada.
JUnit contém duração total por caso. A global v13 de 35min teve erro de cobertura
e menos testes, portanto não serve de comparação controlada de desempenho.

### Global v14 iniciada — lote push integrado e disposição do datafile validada

**Em teste, não aprovado:** 1049 coletados; wrapper PID inicial **1050708**,
pytest **1050715**, identidade/comando/progresso conferidos. Wrapper externo novo:
`/tmp/opencode/run_audit_v14_20261112.py`; recusa pytest ativo e destinos antigos,
registra hashes antes/depois e não altera aplicação ou guard. Basetemp novo:
`/tmp/opencode/pytest-full-synthetic-v14-20261112-001` (ausência conferida).
Diretório próprio `/tmp/opencode/audit-v14-20261112-001/`: log `pytest.log`,
`run.json`, manifestos, caches e **`tmp/coverage.data`**. TMPDIR é `run/tmp/`,
portanto o datafile agora é descendente, como validado nos 10 testes de topologia.

Comando na raiz, exclusivamente pelo coordenador:
`.venv/bin/python -m pytest -vv --durations=30 --basetemp=/tmp/opencode/pytest-full-synthetic-v14-20261112-001 -o cache_dir=/tmp/opencode/audit-v14-20261112-001/pytest-cache --cov=app --cov=nucleo --cov=servicos --cov=modelos --cov=rotas --cov-branch --cov-report=json:docs/coverage_full_2026-11-12_v14.json --junitxml=docs/pytest_full_2026-11-12_v14.xml`.

Redis desabilitado; guard e pinagens sintéticas mantidos. Fontes congeladas até
encerramento. Conferir `pytest.exit`, JUnit, JSON e `source-verification.json`;
nenhum resultado global/percentual novo neste checkpoint. Canônica continua v12.
Sem pytest concorrente, agentes, Git, produção, mudanças de IA ou exclusões novas.

### Lote push/caixa — 91 novos testes e exclusão por ID corrigida

**Implementado pelo coordenador, sem subagentes:**
`tests/test_push_notification_contracts.py` (69 casos),
`tests/test_push_notification_scope.py` (22), além dos 2 de topologia já descritos.
Proprietário único dos três arquivos e de `servicos/push_notification_service.py`:
coordenador; nenhum outro editor. Aplicação compartilhada/fixtures existentes e
guard permaneceram reservados ao coordenador, sem edição. Nenhuma configuração
de agentes/IA alterada; variante efetiva não atestável, portanto sem delegação.

**Reproduzido/corrigido:** `excluir_notificacoes_por_aviso(1)` apagava avisos 12/100
por `LIKE '%"aviso_id": 1%'` no fallback. Primeiro recorte: **68 passed/1 failed,
15,39s**, retorno 2 em vez de 0. Agora JSON válido só usa o ID de primeiro nível;
fallback restrito a texto legado não JSON com tokens inteiros exatos e unívocos.
IDs divergentes/aninhados, decimais/exponentes, ambiguidade e inteiro excessivo
preservam as notificações. Quatro formatos legados e repetição do mesmo ID são
mantidos. SQL continua parametrizado por IDs e a transação é preservada. Escopo
intencional do helper administrativo por título não foi modificado.

Cópias integrais **somente de código**, com hashes conferidos antes da edição:
`.opencode/safety/push-20261112/` e `manifest.json`. Serviço original/cópia:
`8fc261df097d32974ee8349b4e9e33f9a263d1c651fb96bce708786eee1fa78f`.
Teste scope antes do ajuste de cenário/cópia:
`4b8774b679696e9f53ef8064c1ba3e6ba421118bf824bcd86fce97386930cd83`.

**Cenários/evidência:** geração/readback ECC real e falhas do provedor/arquivo;
validação de links e DNS somente sintético nos novos testes; upsert e recusas com
readback SQL; escopo de leitura/ID e remoção HTTP com login/sid persistidos reais;
transporte externo explicitamente sintético verifica payload, VAPID, TTL, timeout,
redirects desativados, fechamento de sessão e 404/410/expired/unsubscribed/500.
Sucesso e falha preservam caixa e demais inscrições conforme contrato. Agregação
envia só ao titular; notificações de espelho não criam aceite nem ponto. Purga
sob trigger SQLite real `RAISE(IGNORE)` retorna zero sem inventar exclusões.
Isso **não prova entrega/criptografia do provedor Web Push externo**. Testes
legados combinados conservam seus contratos anteriores; não certificar todo I/O
histórico como sintético apenas por estes novos provedores locais.

**Testado sequencialmente:** comando na raiz:
`.venv/bin/python /tmp/opencode/run_audit_targeted_20261112.py push-combined-20261112-003 tests/test_push_notification_contracts.py tests/test_push_notification_scope.py tests/test_coverage_artifact_topology.py tests/test_sqlite_isolation.py tests/test_vapid_isolation.py tests/test_portal_privacidade_documentos.py tests/test_servicos_import_push.py tests/test_cob_push_timeline_cache.py`.
**137 passed/92,47s, exit=0**, JUnit 137/0/0/0, 92,535s. Artefatos exclusivos:
`/tmp/opencode/audit-push-combined-20261112-003/{pytest.log,pytest.xml,coverage.json,pytest.exit,run.json}`;
basetemp novo `/tmp/opencode/pytest-push-combined-20261112-003`. Maior setup: 5,00s
portal/4,77s scope; call: 3,87s legado notify e 1,45s HTTP scope. Teardown não
individualizado entre as 30 maiores durações; não estimar fase não medida.

Antes disso, combinado de 96: **94 passed/2 failed, 30,85s** por assertions erradas
de cenário: envelope v1 remove `ok=True` de `data`, mas preserva `ok=False` interno.
Corrigido para exigir `ok=True` externo, `data={}` exato e efeitos SQL esperados;
nenhum contrato da aplicação foi alterado para satisfazer o teste.

**Cobertura do serviço neste recorte, não global:** **363/364 linhas (99,7253%)**,
**105/106 branches (99,0566%)**, zero exclusões. Falta linha 238/aresta 237→238:
guard de IP literal privado após allowlist constante só de domínios. Não modificar
allowlist nem mockar validação para forçar esse estado; defesa preservada e lacuna
explicitada, sem pragma. Não afirmar 100% do módulo/sistema. V12 continua canônica.

**Estática:** Ruff dos três novos testes aprovado; compileall global aprovado com
cache exclusivo. Ruff global: **770/169 arquivos, nenhum novo/removido** por
arquivo/código/mensagem versus `ruff-post-v12-2026-11-11.json`; serviço conserva
15 diagnósticos antigos. Revisão local por diff da cópia: somente import `re` e
fallback de exclusão, sem migração, regra de ponto ou operação real. Não houve
revisão independente por especialista; bloqueio de delegação preservado.

Próximo gate: uma global posterior ao lote, topologia do datafile já validada,
fontes congeladas, **1049 esperados** (coleta ainda a confirmar). Não reaproveitar
v13 inválida nem seus destinos. Sem pytest ativo no fechamento deste recorte.

### V13 encerrada com erro de infraestrutura; baseline v12 preservada

**Testado, não aprovado globalmente:** log registra **956 passed/2121,08s**,
mas `pytest.exit=3`. JUnit `docs/pytest_full_2026-11-12_v13.xml` registra 957
entradas/1 erro interno, 0 falhas/skips, 2120,672s. Não há JSON de cobertura v13.
`source-verification.json` confirma `unchanged=true` e lista de mudanças vazia;
PIDs 867820/867826 encerrados. Igualdade de `docs/coverage.json` com v12 conferida.

**Causa comprovada:** traceback final em `pytest.log:966–1030`:
`pytest_cov.finish → coverage.save → sqlite3.connect` recebe
`/tmp/opencode/audit-v13-20261112-001/coverage.data.<sufixo>`; `_coverage_artifact`
de `tests/_sqlite_safety.py` exige que o pai pertença a `tempfile.gettempdir()`,
que o wrapper definiu como `.../tmp`. O datafile era irmão desse TMPDIR. Falha
do **wrapper**, não evidência de regra de aplicação incorreta. Guard preservado;
não liberar `/tmp` inteiro nem retirar a recusa para obter métricas.

**Implementado pelo coordenador:** runner externo novo
`/tmp/opencode/run_audit_targeted_20261112.py`, com datafile em `run/tmp/`, e
`tests/test_coverage_artifact_topology.py` novo (dois casos). Testa ambos layouts,
sufixos coverage/journal, recusa de prefixos parecidos e ausência de criação.
Sem edição de código existente de aplicação/guard, sem subagentes ou configuração IA.

**Validado sequencialmente:** comando na raiz:
`.venv/bin/python /tmp/opencode/run_audit_targeted_20261112.py topology-20261112-001 tests/test_coverage_artifact_topology.py tests/test_sqlite_isolation.py tests/test_vapid_isolation.py`.
**10 passed/9,17s, exit=0**, JUnit 10/0/0/0 (9,286s), JSON de cobertura gravado
normalmente. Artefatos/caches exclusivos em `/tmp/opencode/audit-topology-20261112-001/`,
basetemp novo `/tmp/opencode/pytest-topology-20261112-001`. Setup mais lento 5,04s;
call migração 1,99s. Métrica deste recorte não substitui a global v12. Ruff e
compilação dos novos arquivos ainda serão consolidados com o lote.

Próximo: contratos push/caixa com transporte e DNS sintéticos, ainda rascunhados
externamente; nada disso foi testado na v13. Não tomar o rascunho como implementado.
Nova global somente após integrar lote e combinado, sob layout corrigido. Ressalvas
antigas SQLite/VAPID permanecem válidas; não abrir/limpar origens antigas.

### Retomada 2026-11-12 — global v13 iniciada sob pinagem VAPID

**Inspecionado:** relidos retomada, AGENTS, handoffs, protocolo, conftest/guard
SQLite e fixtures do último lote. Ausência de pytest anterior conferida; nenhum
serviço sinalizado. Proteções pré-coleta/per-test SQLite/VAPID mantidas, sem
acesso às origens antigas nem tentativa de certificar retrospectivamente inputs.

**Implementado nesta retomada:** somente wrapper externo e checkpoint documental,
pelo coordenador; nenhuma alteração de aplicação/testes. Wrapper novo em
`/tmp/opencode/run_audit_v13_20261112.py`, recusa destinos preexistentes e pytest
ativo; registra hashes SHA-256 de código Python, templates HTML, JS/CSS e
pyproject antes/depois, sem copiar dados ou configurações operacionais.
Sem agentes: trabalho sequencial; não foi possível atestar variante efetiva de
subsessões e não se retomou configuração/pilotos de IA.

**Em teste, não aprovado:** **956 coletados**, wrapper PID inicial **867820**,
pytest **867826**. Identidade pelo comando e progresso inicial conferidos. Usa
pinagem VAPID atual, guard SQLite e destinos/caches exclusivos. Fontes congeladas.

Comando (cwd raiz do projeto), executado somente pelo coordenador:

```text
.venv/bin/python -m pytest -vv --durations=30
  --basetemp=/tmp/opencode/pytest-full-synthetic-v13-20261112-001
  -o cache_dir=/tmp/opencode/audit-v13-20261112-001/pytest-cache
  --cov=app --cov=nucleo --cov=servicos --cov=modelos --cov=rotas --cov-branch
  --cov-report=json:docs/coverage_full_2026-11-12_v13.json
  --junitxml=docs/pytest_full_2026-11-12_v13.xml
```

`COVERAGE_FILE=/tmp/opencode/audit-v13-20261112-001/coverage.data`, Redis
desabilitado; TMPDIR, XDG_CACHE_HOME e PYTHONPYCACHEPREFIX próprios; sem addopts
herdados. Wrapper contém somente valores de teste. Basetemp/relatórios/raiz da
execução confirmados ausentes antes do lançamento. Log, metadados e manifestos
em `/tmp/opencode/audit-v13-20261112-001/`. Ao encerrar, conferir `pytest.exit`,
JUnit, JSON e `source-verification.json`; não há tempos finais ou percentuais v13
neste checkpoint. Não executar uma segunda global concorrente.

Canônica preservada: **v12, 87,1736% linhas (23.434/26.882), 75,7498% branches
(5.910/7.802)**. Ruff/compileall e combinado de 97 são evidências anteriores,
não novas execuções nesta retomada. Meta 100% e dívida de lint seguem abertas.

### Encerramento solicitado — lote pós-v12 e ressalva VAPID

**Sessão pausada pelo usuário; nenhuma v13 iniciada e nenhum pytest ativo.**
Para continuar amanhã sem novo contexto, ler `docs/RETOMADA_2026-11-12.md`.

**Implementado:** 70 testes novos: 47 em `test_portal_solicitacoes_contratos.py`,
22 em `test_portal_privacidade_documentos.py`, 1 em `test_vapid_isolation.py`.
Criam DB/arquivos/chaves sintéticos e sessões reais. Cobrem criação/decisão,
duplicidade, criptografia/blind index, rollback de contato/PIX por trigger real
de auditoria, escopos, recibos públicos sem valores, histórico/hub, limites,
desbloqueio com senha, expiração/revogação, paths/symlinks/homônimos e APIs v1.
Projeções históricas de assinatura são dados de leitura explicitamente sintéticos,
não aceites feitos por administrador nem provas de validade criptográfica.

**Bugs reproduzidos/corrigidos:**

- `rotas/api_v1_portal_rotas.py`: POST de solicitação recebia JSON lista/string/
  número/booleano verdadeiro e respondia 500 (`payload.get`). Agora verifica
  objeto na fronteira HTTP e responde 400, sem gravar. Caminho válido preservado.
- `nucleo/documentos_vinculo.py`: `set` de slugs removia homônimos e a contagem
  resultava em unicidade falsa, liberando documento legado (200 em vez de 404).
  Lista preserva duplicados: nomes iguais/acentos colidentes recusados; vínculo
  servidor legítimo e pastas exclusivas preservados. Removido guard impossível
  de slug vazio nesse método: normalizador garante fallback não vazio. Testes
  cobrem o fallback; nenhuma exclusão de cobertura foi acrescentada.
- Trechos anteriores em `docs/code_safety_2026-11-11/portal_requests_json.before.txt`
  e `documentos_homonimos.before.txt`.

**Isolamento adicional prioritário:** inspeção de código revelou que
`push_notification_service._VAPID_PATH` padrão aponta para `dados/vapid_keys.json`
e `ensure_vapid_keys` pode ler/gerar esse arquivo. Existência/conteúdo não foram
inspecionados. Não se pode certificar retrospectivamente quais origens VAPID as
varreduras antigas consultaram ou se houve geração. **Não abrir/limpar/remover/
regenerar esse destino ou artefatos antigos sem autorização específica.**
`tests/conftest.py` agora neutraliza chaves herdadas, fixa contato sintético e
redireciona o caminho antes da coleta e por teste. Regressão gera/readback de
ECC real somente em arquivo novo da fixture e confere o par privado/público.
A ressalva SQLite legada continua válida. Guard SQLite não protege todo I/O.

**Testado:** combinado final de sete arquivos, com a nova pinagem VAPID,
**97 passed, zero falhas/erros/skips, 233,79s**; JUnit 233,662s. Inclui 70 novos,
7 SQLite, 7 R-01, 3 payloads v1 e 10 de portal completo. Basetemp novo confirmado:
`/tmp/opencode/pytest-portal-final-20261111-002`. Artefatos:
`docs/pytest_recorte_portal_final_2026-11-11.xml`,
`docs/coverage_recorte_portal_final_2026-11-11.json`;
datafile `/tmp/opencode/portal-final-20261111-002.data`.

| Módulo — recorte final | Linhas | Branches | Exclusões |
|---|---:|---:|---:|
| `servicos/portal_solicitacoes_service.py` | 178/178 | 48/48 | 0 |
| `rotas/api_v1_portal_rotas.py` | 198/198 | 32/32 | 0 |
| `nucleo/documentos_vinculo.py` | 70/70 | 18/18 | 0 |

Antes: 87 combinados aprovados/248,91s. Tentativa anterior de 80 testes gerou
resumo/JUnit 80/0/0/0 em 236,30s, mas o shell atingiu timeout na finalização;
o combinado foi repetido com timeout adequado, não tomado como saída normal.
Erros de fixture foram corrigidos (argumento PIX duplicado, transação não
confirmada antes de ler por outra conexão, configuração mutável compartilhada
e app_context externo retendo CSRF). Nenhum guard/limite foi desligado.
Clientes independentes usam endereços sintéticos distintos, sem trocar limites.

Ruff dos seis arquivos novos/alterados e compileall global aprovados após o
último combinado. Último Ruff global: **770 diagnósticos antigos/169 arquivos,
nenhum novo** por arquivo/código/mensagem, em
`/tmp/opencode/ruff-post-v12-2026-11-11.json`. Sem lint global limpo.

**Próximo gate amanhã:** uma global sob a nova pinagem VAPID, com artefatos v13,
basetemp novo/ausente e fontes congeladas (956 esperados; coleta a confirmar).
Não atualizar `docs/coverage.json` antes dessa medição: permanece v12, conferida.
Continuar lacunas por função após a global; 100% do sistema continua pendente.
Sem novos testes nesta sessão, sem Git, alterações de serviços, produção ou IA.

### Global v12 concluída — nova baseline canônica

**886 passed, zero falhas/erros/skips, 2405,76s (40:05,76)**; JUnit confirma
886/0/0/0 e 2404,867s. Marcador
`/tmp/opencode/audit-post-v11-v12-2026-11-11.exit` contém 0; não há pytest ativo.
JSON/JUnit duráveis: `docs/coverage_full_2026-11-11_v12.json` e
`docs/pytest_full_2026-11-11_v12.xml`. `docs/coverage.json` confere integralmente
com o JSON v12. Fontes permaneceram congeladas durante a medição.

- **Linhas: 23.434/26.882 = 87,1736%; faltam 3.448** (v11: 86,1974%).
- **Branches: 5.910/7.802 = 75,7498%; faltam 1.892**, 1.328 parciais
  (v11: 73,7308%). Métrica combinada: 84,6039%, não confundir com linhas.
- 555 exclusões preexistentes, nenhuma exclusão nova. Ganho de 265 linhas e
  159 branches executados; denominadores mudaram com as duas correções de código.
- Seis módulos mediram 100% global: `portal_ponto_service.py` 98/98 linhas,
  32/32 branches; `kiosk_offline_facial_service.py` 518/518, 200/200;
  `reconhecimento_facial_service.py` 388/388, 120/120; `ponto_service.py`
  204/204, 56/56; `nucleo/auth.py` 438/438, 166/166;
  `assinatura_foto_migration_service.py` 477/477, 186/186.
- Guard SQLite/defaults sintéticos preservados. Ressalva retrospectiva dos inputs
  antigos mantida; não abrir/limpar origem ou artefatos antigos sem autorização.
  Não há Git, deploy, alterações de serviços nem retomada de configuração IA.
- Ruff dos recortes/compilação aprovados antes da global; última varredura global
  mantém 770 diagnósticos preexistentes, nenhum novo. Não confundir com Ruff global
  limpo. A duração de 40min é observada, não prova isolada de regressão de aplicação:
  mudaram carga da máquina e número/composição dos testes.

#### Próximas maiores lacunas v12 (linhas/branches faltantes)

| Arquivo | Linhas | Branches |
|---|---:|---:|
| `rotas/tablet_rotas.py` | 122 | 62 |
| `servicos/tablet_piloto_service.py` | 119 | 90 |
| `rotas/relatorios_rotas.py` | 117 | 52 |
| `rotas/config_rotas.py` | 115 | 74 |
| `servicos/monitoring_service.py` | 107 | 55 |
| `servicos/push_notification_service.py` | 104 | 38 |
| `rotas/funcionarios_rotas.py` | 101 | 71 |
| `app.py` | 101 | 49 |
| `servicos/portal_solicitacoes_service.py` | 100 | 37 |
| `rotas/dashboard_rotas.py` | 97 | 58 |
| `rotas/auth_rotas.py` | 80 | 37 |
| `servicos/analytics_service.py` | 78 | 72 |
| `servicos/analytics_profitability.py` | 76 | 40 |
| `servicos/backup_service.py` | 76 | 39 |
| `nucleo/signature_photo_crypto.py` | 75 | 44 |

Próximo lote selecionado: solicitações cadastrais/comprovantes/hub do portal,
com persistência real em DB sintética, autorização na fronteira HTTP e ausência
de efeitos em recusas. Cenários primeiro; global só após etapa significativa.
Meta de 100% ainda aberta; não tratar todas as lacunas como inalcançáveis.

#### Dez maiores durações v12 — JUnit (inclui setup/call/teardown)

| s | Teste, relativo a `tests/` |
|---:|---|
| 197,49 | `test_cob_todas_views.py::test_todas_views_registradas` |
| 156,97 | `test_cob_todas_views.py::test_views_por_rota_do_mapa` |
| 53,02 | `test_cob_views_publicas_sessao.py::test_todas_rotas_publicas_com_sessao_real` |
| 24,52 | `test_cob_banco_horas_dashboard.py::test_expiracao_banco_horas` |
| 23,07 | `test_cov_a_funcionarios_portal_completo.py::test_paginas_do_portal_autenticado` |
| 19,25 | `test_cov_a_demo_service.py::test_demo_seed_expiry_force_and_invalid_path` |
| 19,12 | `test_cov_a_funcionarios_portal_completo.py::test_apis_portal_home_mes_espelho_push_e_notificacoes` |
| 17,61 | `test_sistema_completo.py::test_todas_rotas_get_sem_500` |
| 17,18 | `test_cov_a_demo_service.py::test_demo_legacy_meta_clear_cleanup_e_calendario` |
| 13,53 | `test_cob_funcionarios_rotas.py::test_espelho_e_contexto_portal` |

### Global v12 em execução — lote pós-v11 integrado

**886 coletados**, única execução global; pytest PID inicial **3546537**, wrapper
**3546536**. Comando: `pytest -vv --durations=30` com cobertura de app/nucleo/
servicos/modelos/rotas, `--cov-branch` e JUnit. Basetemp
`/tmp/opencode/pytest-full-synthetic-v12-20261111` confirmado ausente antes de
iniciar; wrapper recusa reutilização de base e relatórios. Log/datafile/marcador
de término: `/tmp/opencode/audit-post-v11-v12-2026-11-11.{log,data,exit}`. O
marcador só é criado depois de o pytest encerrar e contém seu código de saída.
Finais esperados: `docs/coverage_full_2026-11-11_v12.json` e
`docs/pytest_full_2026-11-11_v12.xml`. **Resultado ainda pendente; fontes de
aplicação/testes congeladas.** Não iniciar outra global, não atualizar cobertura
canônica (v11) nem alegar aprovação/100% antes do resumo e conferência de JUnit.
Guard/defaults sintéticos preservados; nenhum serviço operacional sinalizado.

### Lote pós-v11 — fotos, contexto do portal e fronteiras dos cadastros

**Implementado:** 98 testes novos em quatro arquivos; duas correções mínimas de
aplicação reproduzidas antes do ajuste. Não há nova medição global neste
checkpoint: `docs/coverage.json` ainda representa a v11, não este lote.

- `tests/test_signature_migration_contracts.py`: 58 testes. Migração/retomada,
  autorização de remoção, readback criptográfico, rollback, triggers de recusa e
  interleavings determinísticos, usando somente SQLite, fotos e chaveiros novos.
  A fixture cria seed por `set_db_path_for_testing`/`init_db`/`create_app(TESTING)`
  e registra exclusivamente sua pasta de módulo no guard; cada teste recebe cópia
  independente. Verifica imutabilidade do seed e da configuração compartilhada.
- `tests/test_funcionario_context_states.py`: 34 testes. Ciência/assinatura na
  apresentação, fechamentos, contestação e permissão persistidas, calendário,
  vales com períodos legados malformados, falhas opcionais, links e JSON seguro.
  Renderizar o portal não cria aceite nem marcação oficial. Resultados controlados
  do repositório de assinatura testam apresentação, não assinatura criptográfica.
- `tests/test_cadastros_numeric_boundaries.py`: 2 testes, com matriz de quatro
  campos × três valores não finitos nos fluxos POST/PATCH. Verifica resposta,
  campo inválido, cadastro/outbox preservados e limites válidos (zero/centavo).
- `tests/test_cadastros_scope_delegation.py`: 4 testes HTTP. Gestor real não
  amplia escopos/permissões de terceiros; funcionário com Bearer lê somente seu
  cadastro, não altera dados e não lê foto alheia. Recusa confere estado persistido.
  O cenário de PATCH fornece CSRF válido antes de exigir 403 de autorização;
  a primeira tentativa parava corretamente no CSRF com 400. Nenhum guard foi
  desativado para alcançar a view.

**Inspecionado/reproduzido e corrigido:**

1. `rotas/funcionarios_rotas.py:460`, `_build_resumo_salario_comparativo`: diferença
   de R$500,01 versus R$500,00 era classificada como "igual" por erro binário.
   Arredonda o delta visual a centavos antes da classificação. Regressões nos dois
   sentidos; não modifica pagamento/cálculo oficial. Trecho anterior em
   `docs/code_safety_2026-11-11/comparativo_centavos.before.txt`.
2. `rotas/api_v1_cadastros_rotas.py:296`, `validate_employee_payload`: strings
   `nan`/`inf`/`-inf` atravessavam a conversão float; POST/PATCH aceitavam e podiam
   persistir NULL/número não finito. `math.isfinite` recusa com 400 identificando
   o campo, sem gravar cadastro/outbox. Trecho anterior em
   `docs/code_safety_2026-11-11/cadastros_numeric.before.txt`.

**Testado — evidência de recortes, não percentuais globais:**

- Combinado dos quatro novos arquivos (antes dos três últimos cenários do
  contexto) e sete arquivos existentes de migração/cadastros/feriados:
  **119 passed, 0 failed/errors/skipped, 150,49s**. Basetemp novo confirmado:
  `/tmp/opencode/pytest-post-v11-combined-20261111-001`. JUnit e cobertura:
  `docs/pytest_recorte_post_v11_2026-11-11.xml` e
  `docs/coverage_recorte_post_v11_2026-11-11.json`.
- Arquivo final de contexto com os três novos cenários: **34 passed, 30,90s**;
  `/tmp/opencode/pytest-context-final-20261111-002`,
  `docs/coverage_recorte_context_final_2026-11-11.json`. Na primeira tentativa,
  um assert comparava toda a apresentação ao derrubar o provedor de calendário;
  corrigido para exigir ausência do rótulo visual indisponível e preservação
  estrita de horas, extras, marcações, integridade e registros oficiais. O banco
  mantém o feriado. Não houve mudança de aplicação nesse cenário.
- Migração de fotos: **477/477 linhas e 186/186 branches**, zero exclusões,
  confirmado no combinado de 119. Contratos de falha na fronteira de I/O/provedor
  são injetados explicitamente depois da cripto real; não são provas de colisões
  de hash nem de violação real do lock SQLite. Corrupção de journal é semeada só
  no banco sintético, restaurando CHECK antes da chamada testada.
- Construtor `_build_funcionario_app_context`: **178/178 linhas, 52/52 branches**;
  comparativo salarial: **35/35, 12/12**; `_json_safe`: **15/15, 12/12**, no recorte
  final de contexto. Não declarar 100% do arquivo inteiro de rotas.
- Otimização da fixture de fotos preservou cripto, guards e cenários: combinado
  antigo 70 testes/269,39s; novo 71 testes/53,86s (inclui regressão de isolamento).
  São medições locais, não ganho global.
- Ruff dos quatro novos testes aprovado. Ruff global final:
  **770 diagnósticos/169 arquivos, nenhum novo**, comparação por
  arquivo/código/mensagem com `ruff-bugs-pos-v8-2026-11-11.json`;
  resultado `/tmp/opencode/ruff-post-v11-final-2026-11-11.json`.
  `compileall -q app.py nucleo modelos servicos rotas tests` aprovado.

**Próximo gate:** uma única global posterior ao lote, com branches, JUnit e
basetemp novo/ausente; 886 testes esperados, coleta ainda a confirmar. Preservar
fontes durante medição e só atualizar a cobertura canônica após encerramento.
Meta global de 100% segue aberta. Sem Git, operações reais, novas exclusões,
relaxamento de testes ou configuração de IA. Ressalva de inputs antigos mantida.

### Global v11 concluída — baseline atual com isolamento reforçado

**788 passed, 0 failed, 0 errors, 0 skipped; 1610,34s (26min50,34s)**.
JUnit confirma 788/0/0/0 e 1610,185s. Não há global em andamento neste checkpoint.
Artefatos duráveis: `docs/coverage_full_2026-11-11_v11.json`,
`docs/pytest_full_2026-11-11_v11.xml`; log
`/tmp/opencode/audit-isolated-v11-2026-11-11.log`. `docs/coverage.json` foi
atualizado a partir dessa execução, com fontes de aplicação inalteradas desde
o começo da medição. Os estados "em execução" e PIDs abaixo são históricos.

- **Linhas: 23.169/26.879 = 86,1974%; faltam 3.710.**
- **Branches: 5.751/7.800 = 73,7308%; faltam 2.049** (1.425 parciais).
- Métrica combinada coverage.py: 83,3934%, não confundir com linhas.
- 555 linhas excluídas preexistentes; nenhuma exclusão nova nesta campanha.
- Guard SQLite pré-abertura otimizado ativo durante toda a execução; defaults
  legados e override tablet herdado isolados. Snapshot analítico registra somente
  seu temporário novo de módulo. As 8 falhas de fixture da v10 não reapareceram.
- A v11 **não elimina a ressalva retrospectiva sobre inputs das v8/v9**. Não houve
  inspeção de conteúdo nem limpeza da origem legada/artefatos antigos. Não usar
  resultados antigos como prova de que nunca houve leitura indireta da origem.
- Ruff dos arquivos novos/alterados de teste, modelo de feriados e compilação
  aprovados após a global. Permanecem **770 diagnósticos globais preexistentes**,
  sem novos diagnósticos no comparativo por arquivo/código/mensagem.
- Não houve uso de Git, deploy, reinício ou alteração de serviços operacionais
  nesta etapa. Configuração de agentes/skills/IA permaneceu pausada.

| Módulo crítico — execução global v11 | Linhas | Branches |
|---|---:|---:|
| `servicos/portal_ponto_service.py` | 98/98 | 32/32 |
| `servicos/kiosk_offline_facial_service.py` | 518/518 | 200/200 |
| `servicos/reconhecimento_facial_service.py` | 388/388 | 120/120 |
| `servicos/ponto_service.py` | 204/204 | 56/56 |
| `nucleo/auth.py` | 438/438 | 166/166 |

**A auditoria global e a meta de 100% continuam abertas.** As lacunas restantes
não são todas impedimentos técnicos: a maioria ainda exige cenários relevantes.
Não declarar "máximo possível" nem excluir as lacunas para fechar a métrica.

#### Próxima fila por lacunas atuais (linhas/branches faltantes)

| Arquivo | Linhas | Branches |
|---|---:|---:|
| `rotas/funcionarios_rotas.py` | 170 | 100 |
| `rotas/tablet_rotas.py` | 122 | 62 |
| `servicos/assinatura_foto_migration_service.py` | 121 | 83 |
| `servicos/tablet_piloto_service.py` | 119 | 90 |
| `rotas/relatorios_rotas.py` | 117 | 52 |
| `rotas/config_rotas.py` | 115 | 74 |
| `servicos/monitoring_service.py` | 112 | 58 |
| `rotas/api_v1_cadastros_rotas.py` | 110 | 65 |
| `servicos/push_notification_service.py` | 104 | 38 |
| `app.py` | 101 | 49 |
| `servicos/portal_solicitacoes_service.py` | 100 | 37 |

Próximo ciclo: selecionar estados do contexto do funcionário/aceite e cenários
da migração de fotos em raiz **exclusivamente sintética**, com callbacks de
concorrência e readback reais, sem usar fotos ou backups operacionais. JSON v11
contém todas as linhas/arestas por função. Testes específicos primeiro, global
somente ao concluir etapa significativa. Toda nova execução deve usar basetemp
novo/ausente explicitamente, para não limpar diretórios antigos possivelmente
mistos. Não afrouxar o guard para registrar mais cobertura.

#### 30 maiores durações v11 (todos estágio call, em segundos)

| s | Teste, relativo a `tests/` |
|---:|---|
| 113,90 | `test_cob_todas_views.py::test_todas_views_registradas` |
| 82,05 | `test_cob_todas_views.py::test_views_por_rota_do_mapa` |
| 35,99 | `test_cob_views_publicas_sessao.py::test_todas_rotas_publicas_com_sessao_real` |
| 22,72 | `test_cob_banco_horas_dashboard.py::test_expiracao_banco_horas` |
| 20,95 | `test_cov_a_funcionarios_portal_completo.py::test_paginas_do_portal_autenticado` |
| 14,50 | `test_cov_a_demo_service.py::test_demo_legacy_meta_clear_cleanup_e_calendario` |
| 14,38 | `test_cov_a_demo_service.py::test_demo_seed_expiry_force_and_invalid_path` |
| 10,95 | `test_cov_a_funcionarios_portal_completo.py::test_apis_portal_home_mes_espelho_push_e_notificacoes` |
| 10,54 | `test_cob_views_retiradas.py::test_views_retiradas_com_argumentos_numericos` |
| 10,05 | `test_cob_funcionarios_rotas.py::test_espelho_e_contexto_portal` |
| 9,72 | `test_cob_servicos_diretos.py::test_metodos_de_servicos` |
| 9,10 | `test_sistema_completo.py::test_todas_rotas_get_sem_500` |
| 7,97 | `test_cov_a_funcionarios_portal_completo.py::test_portal_autoatendimento_negacoes_e_perfil` |
| 7,88 | `test_cob_analytics_rotas.py::test_todas_apis_analytics_get_sem_500` |
| 7,80 | `test_cov_a_analytics_rotas_errors.py::test_get_safe_analytics_routes_sem_500` |
| 7,75 | `test_cob_portal_funcionario.py::test_portal_funcionario_paginas` |
| 7,62 | `test_cob_rotas_mega.py::test_todas_rotas_admin_sem_500` |
| 6,95 | `test_cov_a_funcionarios_portal_completo.py::test_admin_put_post_erros_login_foto_e_avisos` |
| 6,60 | `test_cov_a_funcionarios_portal_completo.py::test_apis_portal_do_funcionario` |
| 6,50 | `test_cov_a_funcionarios_portal_completo.py::test_admin_crud_completo_com_logins_fotos_e_avisos` |
| 6,01 | `test_cob_exports_analytics.py::test_exports_e_paineis` |
| 5,98 | `test_api_v1_payloads.py::test_todas_rotas_api_v1_get_sem_500` |
| 5,87 | `test_portal_feriados_reais.py::test_cache_de_feriado_nao_atravessa_bases` |
| 5,80 | `test_cov_a_funcionarios_portal_completo.py::test_paginas_portal_sem_assinatura_e_sem_liberacao` |
| 5,62 | `test_painel_html_completo.py::test_todas_rotas_html_sem_500` |
| 5,56 | `test_cob_views_retiradas.py::test_views_retiradas_sem_erro` |
| 5,52 | `test_cob_relatorios.py::test_relatorios_portal_periodo_invalido_e_relatorio_self` |
| 5,46 | `test_cob_relatorios.py::test_rotas_relatorio_todas_sem_500` |
| 5,46 | `test_cov_a_tablet_rotas_errors.py::test_admin_simple_read_endpoints` |
| 5,15 | `test_cov_a_funcionarios_portal_completo.py::test_portal_avisos_service_worker_e_comprovante` |

### Global v11 em execução — guard otimizado e fixture de módulo corrigida

Coleta confirmada: **788 testes**, um processo global, PID inicial **3252209**.
Log `/tmp/opencode/audit-isolated-v11-2026-11-11.log`; datafile
`/tmp/opencode/audit-isolated-v11-2026-11-11.data`; basetemp novo/ausente validado
`/tmp/opencode/pytest-full-synthetic-v11-20261111`. Finais esperados:
`docs/coverage_full_2026-11-11_v11.json` e `docs/pytest_full_2026-11-11_v11.xml`.
**Resultado pendente e fontes congeladas**. Guard não pode ser desativado para
passar testes; pastas novas de fixture de módulo devem ser registradas exatamente
via `sqlite_test_directory`. Não acessar nem limpar dados/artefatos antigos.
IA permanece pausada. V10 abaixo é parcial e os resultados v8/v9 têm ressalva
retrospectiva de isolamento; não certificam inputs integralmente sintéticos.

### V10 interrompida por custo do guard; otimização equivalente validada

- A v10 **não terminou e não é uma global aprovada**. O log parcial registra
  **350 PASSED e 8 ERROR**; não há resumo final, JSON ou JUnit completos dessa
  execução. Oito erros eram de setup da fixture analítica, não foram ignorados.
- O guard inicialmente verificava todos os diretórios autorizados a cada conexão
  (`any(path.is_relative_to(root) for root in roots)`). O crescimento do conjunto
  de fixtures tornou o próprio guard um gargalo de CPU. O teste de varredura por
  mapa passou a demorar vários minutos sem bloqueio: CPU avançava e o processo
  permanecia executando. Não foi tratado como deadlock nem removido o guard.
- Microbenchmark somente com Paths em memória, 801 raízes/20 chamadas: algoritmo
  antigo **1,046930s**, candidato por ancestrais **0,000967s**, em amostra inicial
  com outra carga de CPU. Uma tentativa anterior com 6.000 chamadas excedeu 120s;
  o ensaio foi reduzido, não repetido com a mesma carga. Verificação posterior com
  os dois métodos reais e lock: **0,271065s → 0,000784s**. Esses números são de
  microbenchmark, **não ganho global**.
- Após conferir identidade do PID 3160594 e o argumento de coverage v10, foi
  enviado SIGINT. Como ele não encerrou, houve nova conferência e SIGTERM somente
  ao pytest próprio. `ps` confirmou encerramento. Nenhum serviço operacional foi
  sinalizado, e diretórios/artefatos de teste não foram limpos ou reutilizados.
- `_owned` passou a consultar arquivos autorizados e o próprio caminho/ancestrais
  em sets: custo pela profundidade, não pelo número de fixtures. **Não mudou a
  resolução de caminhos, recusa de diretórios operacionais, tratamento de URI,
  nem a falha pré-abertura.** Teste de equivalência compara decisões com a regra
  anterior, inclui prefixos parecidos, subdiretórios e symlink para fora da raiz.
- Os 8 erros de setup foram reproduzidos isoladamente: o snapshot SQLite criado
  por fixture de módulo em `tmp_path_factory.mktemp` ainda não havia sido
  registrado pelo autouse de função. Corrigida a **fixture**, sem liberar `/tmp`
  inteiro: callback `sqlite_test_directory` registra exatamente a pasta nova do
  snapshot antes da conexão. Uma regressão cobre explicitamente esse ciclo.
- Guard atualizado: **7 testes**. Combinado com os 11 analíticos, Bastão,
  analytics/tablet, feriados e GPS cifrado: **30 passed, 39,03s**, Ruff/compileall
  aprovados. JSON de recorte:
  `docs/coverage_recorte_sqlite_guard_final_2026-11-11.json`. A integração global
  com o guard otimizado e essas fixtures ainda precisa ser medida; não reutilizar
  a v10 parcial ou a v9 com ressalva como comprovação dessa etapa.

### Global v10 sob isolamento reforçado — em execução

Coleta confirmada de **786 testes**, uma única global, PID inicial **3160594**,
com guard SQLite pré-abertura ativo e defaults legados fixados em fixtures.
Basetemp `/tmp/opencode/pytest-full-synthetic-v10-20261111`, previamente
confirmado ausente; arquivos antigos não foram usados como basetemp nem limpos.
Log `/tmp/opencode/audit-isolated-v10-2026-11-11.log`; dados
`/tmp/opencode/audit-isolated-v10-2026-11-11.data`; finais esperados em
`docs/coverage_full_2026-11-11_v10.json` e
`docs/pytest_full_2026-11-11_v10.xml`. **Resultado pendente; fontes congeladas.**
Não iniciar outra global. Se houver conexão recusada, corrigir o cenário/default
de origem, não afrouxar o guard. IA permanece pausada e dados de origem não podem
ser inspecionados/limpos sem autorização. O resultado v9 é histórico com a
ressalva de isolamento descrita abaixo, não uma certificação dos seus inputs.

### Resultado v9 e ressalva de isolamento — proteção adicional aplicada

- **V9 encerrou normalmente: 781 passed, zero falhas/erros/ignorados,
  1634,90s (27min14,90s)**; JUnit 1634,534s. JSON/JUnit v9 duráveis em `docs/`.
  Métrica registrada: **23.131/26.879 linhas (86,0560%) e 5.735/7.800 branches
  (73,5256%)**; 3.748 linhas / 2.065 branches faltantes. Isso confirma execução,
  **não certifica o isolamento da origem legada** descrita abaixo.
- Durante inspeção apenas de código foi encontrado que
  `migrate_legacy_tablet_db()` sem `source_path` usa o caminho operacional padrão.
  Há uma chamada explícita em `test_servicos_analytics_tablet.py:88` e uma chamada
  potencial por introspecção em `test_cob_bastao_modulos.py`. A existência do
  arquivo `dados/ponto_tablet_piloto.db` foi confirmada **somente por nome/metadado**;
  seu conteúdo não foi inspecionado para determinar se é operacional ou resíduo
  antigo de teste. Não assumir que ele é sintético.
- No fluxo analisado o padrão é `archive=False`: a origem é consultada, não
  recebe UPDATE/DELETE nem arquivamento. Ainda assim, não é possível certificar
  retrospectivamente, sem acesso autorizado, que nenhuma linha real foi lida ou
  importada para destinos de teste nas rodadas anteriores. **As alegações
  anteriores de dados exclusivamente sintéticos precisam dessa ressalva.** Não
  inspecionar nem limpar origem ou artefatos antigos potencialmente mistos sem
  autorização específica. Não houve inspeção manual de registros operacionais.
- Foi tentada uma interrupção preventiva apenas do pytest próprio. A conferência
  de `ps` constatou que PID 2994769 já não existia e abortou **antes de `os.kill`**.
  Nenhum sinal foi enviado. A v9 não é execução interrompida; acabou 781/781.
- Isolamento corrigido em `tests/conftest.py`: variável herdada
  `FOLHA_PONTO_TABLET_DB` é neutralizada antes da coleta; caminhos padrão legado
  e arquivo de backup tablet são sempre apontados ao `tmp_path` da fixture.
  Arquivos e regras de produção não foram alterados nessa correção.
- Novo `tests/_sqlite_safety.py` instala **somente no processo pytest** um hook
  de auditoria Python que bloqueia `sqlite3.connect` antes da abertura de qualquer
  arquivo fora dos temporários pertencentes à suíte, aceitando memória e os
  artefatos próprios de coverage. URI e caminhos resolvidos são verificados.
  A falha deriva de BaseException (`pytest.fail`), não podendo ser ocultada por
  varreduras genéricas com `except Exception`. Não é um sandbox contra código
  arbitrário/subprocessos; é uma proteção contra conexões SQLite acidentais e
  defaults perigosos no processo testado. Arquivos operacionais nunca são usados
  como alvos de teste negativo: o alvo recusado é um nome novo/ausente em `/tmp`.
- Regressões novas em `test_sqlite_isolation.py`: **5 passed, 3,16s**; depois dos
  ajustes de URI/estilo, **5 passed, 2,74s**. Prova de recusa antes de criar arquivo,
  temporários/memória permitidos e migração legada real somente de fonte sintética,
  com cópia/arquivamento em backup também temporário. Combinado com Bastão,
  analytics/tablet, calendário e GPS cifrado: **17 passed, 33,31s**, incluindo
  cobertura com arquivo de dados exclusivo. Ruff e compileall dos alterados OK.
- Os novos comandos usam `--basetemp` **novo e previamente ausente**, para não
  acionar a limpeza automática dos antigos diretórios pytest potencialmente
  mistos. Nenhum artefato antigo ou arquivo operacional foi removido.
- Antes de alegar cobertura global legítima sob essa proteção, é necessária uma
  nova execução global completa com o isolamento reforçado. Não sobrescrever
  evidências anteriores nem ocultar eventuais reduções de cobertura após retirar
  a dependência da origem padrão. IA/configuração de agentes segue pausada.

### Correções confirmadas após a global v8 — validação global v9 pendente

**A global v8 abaixo é um baseline verde anterior a estas mudanças**, não uma
alegação de aprovação global das fontes posteriores. Foram reproduzidas e
corrigidas três falhas funcionais, sem modificar cálculo trabalhista ou regras
de autorização e sem operar dados reais:

1. **Cache de feriados entre bases:** `is_feriado` indexava somente o ano.
   Reprodução com duas bases temporárias: a primeira possuía um feriado; a
   segunda tinha tabela vazia, mas retornava True. Agora a chave inclui o caminho
   da base e o ano. `add_feriado`/`delete_feriado` continuam invalidando o cache.
2. **Feriados e pendências no portal:** o modelo retorna `sqlite3.Row`, que não
   possui `.get()`. A exceção era capturada e o calendário ficava vazio. As linhas
   são agora convertidas a dict. A correção isolada expôs a segunda parte: o alerta
   era calculado antes de justificar os dias feriados. Agora pendências e alerta
   são reconciliados após a classificação. Asserções adicionais preservam
   marcações realmente incompletas, inclusive com status explícito `Feriado`,
   e os dias úteis não justificados. Nenhum ponto é criado pelo contexto.
3. **GPS histórico após schema15:** a mesma prova ECDSA válida era aceita antes
   da migração sintética e recusada depois, porque o validador lia o JSON
   plaintext `{}` em vez dos detalhes cifrados da auditoria. A consulta inclui os
   campos opcionais e a leitura autentica o envelope com tabela, campo e **id da
   auditoria**. Ciphertext inválido ou de outro registro falha sem fallback para
   plaintext, sem consumir nonce nem gravar batida. Schemas legados permanecem
   compatíveis. Não foi executada migração operacional.

Evidências: reprodução inicial dos feriados **2 failed, 6,74s**; após corrigir
cache e Row, **1 passed / 1 failed, 7,32s** (pendência falsa ainda presente);
reprodução offline cifrada **1 failed / 2 passed, 11,28s** com `PermissionError`
no fluxo pós-migração. Depois das correções e dos negativos de integridade:
**58 passed, 116,02s**, cobrindo portal, calendário, offline legado/cifrado,
snapshots, nonce e autorização. Relatório atual do recorte:
`docs/coverage_recorte_bugs_pos_v8_2026-11-11.json`; offline **518/518 linhas e
200/200 branches**, portal de navegador **98/98 e 32/32**. A reprodução do cache
e calendário está em `tests/test_portal_feriados_reais.py`; a combinação de GPS
cifrado e adulteração está em `test_kiosk_offline_referencias.py`.

Fontes de produção alteradas: `modelos/feriados_model.py`,
`rotas/funcionarios_rotas.py`, `servicos/kiosk_offline_facial_service.py`.
Artefatos textuais de segurança em `docs/code_safety_2026-11-11/`: cópia textual
do modelo de feriados e trechos originais das alterações dos arquivos maiores
(estes dois são backups de trechos, não cópias integrais). Sem dados operacionais,
fotos ou chaves. Implementação feita pelo agente principal, sem subagentes.

Ruff dos testes/modelo de feriados e compilação do escopo principal aprovados.
Ruff global: **770 diagnósticos em 169 arquivos**, nenhum diagnóstico novo em
comparação ao baseline 771 (comparação por arquivo/código/mensagem); removido
I001 no modelo de feriados. Permanecem 73 diagnósticos antigos em
`funcionarios_rotas.py` e 3 em `kiosk_offline_facial_service.py`, sem supressões.
Dados: `/tmp/opencode/ruff-bugs-pos-v8-2026-11-11.json`.

**Uma nova validação global significativa foi iniciada: 781 testes coletados**,
PID inicial confirmado **2994769**. Fontes novamente congeladas durante a medição.
Log `/tmp/opencode/audit-bugs-pos-v8-2026-11-11.log`, coverage data
`/tmp/opencode/audit-bugs-pos-v8-2026-11-11.data`; relatórios finais esperados
`docs/coverage_full_2026-11-11_v9.json` e `docs/pytest_full_2026-11-11_v9.xml`.
Não iniciar outra global nem declarar aprovação antes do término. Configuração
de IA permanece pausada. As hipóteses descritas mais abaixo são históricas;
as três acima já têm reprodução e correção, mas a confirmação global v9 é pendente.

### Global v8 encerrada e aprovada

**778 passed, 0 failed, 0 errors, 0 skipped; 1812,20s (30min12,20s)**.
JUnit confirma 778/0/0/0 e 1811,984s. Arquivos duráveis:
`docs/pytest_full_2026-11-11_v8.xml` e `docs/coverage_full_2026-11-11_v8.json`.
Log `/tmp/opencode/audit-app-pos701-2026-11-11.log`. O status de execução em
andamento abaixo é histórico. `docs/coverage.json` foi atualizado a partir dos
dados dessa execução válida, antes de quaisquer alterações posteriores.

- **Linhas: 23.110/26.872 = 86,0003%; 3.762 faltando.**
- **Branches: 5.725/7.798 = 73,4163%; 2.073 faltando**, 1.421 parciais.
- Métrica combinada coverage.py: 83,1699%; não confundir com linhas.
- 555 linhas excluídas preexistentes; nenhuma nova exclusão neste trabalho.
- Em comparação aos 701: +352 linhas cobertas, +194 branches cobertos. Duas
  instruções inválida/não utilizada da fachada forecast foram removidas, com
  reprodução e testes de import/persistência, por isso o denominador mudou.
- O tempo global subiu em relação aos 701: há 77 testes adicionais, migração e
  criptografia reais, e a varredura corrigida agora continua após o ponto em que
  antes falhava. Não alegar redução global; os ganhos publicados são de recortes
  controlados. Alterados/Ruff e compilação aprovados; dívida Ruff global: 771.

| Módulo na execução global v8 | Linhas | Branches |
|---|---:|---:|
| `servicos/portal_ponto_service.py` | 98/98 | 32/32 |
| `servicos/kiosk_offline_facial_service.py` | 514/514 | 198/198 |
| `servicos/reconhecimento_facial_service.py` | 388/388 | 120/120 |
| `servicos/ponto_service.py` | 204/204 | 56/56 |
| `nucleo/auth.py` | 438/438 | 166/166 |
| `servicos/analytics_forecast_service.py` | 8/8 | sem branches |
| `modelos/ponto_model.py` | 136/137 | 53/54 |

Maiores lacunas atuais (linhas/branches): `rotas/funcionarios_rotas.py` 183/110;
`rotas/tablet_rotas.py` 122/62; `assinatura_foto_migration_service.py` 121/83;
`tablet_piloto_service.py` 119/90; `rotas/relatorios_rotas.py` 117/52;
`rotas/config_rotas.py` 115/74; `monitoring_service.py` 111/57;
`api_v1_cadastros_rotas.py` 110/65. A missão global de 100% permanece aberta.

### Lote funcional posterior (sem configuração de IA)

- Novo `tests/test_portal_contexto_integridade.py`: **25 passed, 16,11s**;
  `servicos/portal_ponto_service.py` medido em **98/98 linhas e 32/32 branches**,
  zero exclusões. Testa UUID canônico, schema do token assinado, contexto
  adulterado, preservação de identidade, conflito de dispositivo, credencial
  interna não exposta, lotes de 1–10 itens e ausência de gravações indevidas.
  Relatório: `docs/coverage_recorte_portal_contexto_2026-11-11.json`.
- Novos `test_kiosk_offline_autoridade.py` e `test_kiosk_offline_referencias.py`,
  combinados com os três arquivos offline existentes: **30 passed, 87,40s**.
  `servicos/kiosk_offline_facial_service.py`: **514/514 linhas e 198/198 branches
  (100%/100%)**, sem exclusões, em
  `docs/coverage_recorte_offline_fechamento_2026-11-11.json`.
- As provas são ECDSA reais com chaves/imagens/vetores sintéticos. Casos cobrem
  capturas pré/pós-revogação, entrega posterior à expiração sem invalidar captura
  válida, âncoras temporais, GPS antigo/recuperado, novo provisionamento, rollback
  de nonce, replay, token/snapshot/modelo inválidos, criptografia e corrida de
  vínculo de chave. Validação isolada não grava ponto, batida ou nonce.
- Duas falhas **de cenário** foram corrigidas sem afrouxar assertions: assinatura
  curta precisava de Base64url sem padding para alcançar o guard de comprimento;
  GPS cifrado exige schema15 explicitamente migrado. O teste agora confirma
  origem temporária, cria cópia SQLite por `backup()`, migra somente essa cópia
  não ativa com chaveiro sintético e `allow_operational=False` (padrão), e prova
  reidratação real dos campos protegidos. Não executa migração operacional.
- Ruff de todos os arquivos alterados neste lote aprovado; compilação do escopo
  principal aprovada. Ruff global atual: **771 diagnósticos/170 arquivos**, sem
  novas supressões (`/tmp/opencode/ruff-app-pos701-2026-11-11.json`). A redução de
  774 para 771 decorre da correção real da fachada forecast, não de exclusões.
- Após encerrar os recortes, foi iniciada **uma única suíte global de 778 testes**
  (confirmado pela coleta), PID inicial **2816227**, comando contendo
  `--cov-report=json:docs/coverage_full_2026-11-11_v8.json`.
  Log: `/tmp/opencode/audit-app-pos701-2026-11-11.log`; dados de cobertura:
  `/tmp/opencode/audit-app-pos701-2026-11-11.data`; JUnit final esperado:
  `docs/pytest_full_2026-11-11_v8.xml`. Usa modo verbose e branches. **Resultado
  pendente: não declarar global verde. Fontes da aplicação/testes congeladas
  durante essa medição; somente documentação e inspeção de leitura prosseguem.**
- Próxima investigação de leitura: contexto do portal em
  `rotas/funcionarios_rotas.py::_build_funcionario_app_context`, maior lacuna
  funcional (49 linhas / 21 branches no relatório dos 701). Hipótese a reproduzir
  após a medição atual: `get_feriados()` devolve `sqlite3.Row`, mas a montagem do
  contexto chama `row.get()` e captura a exceção retornando calendário vazio;
  além disso, pendências são calculadas antes da marcação visual de feriados.
  **Inspecionado, ainda não reproduzido nem corrigido**; não declarar bug resolvido
  nem modificar regras de cálculo trabalhista com base nessa hipótese.
- A inspeção do tipo foi confirmada sem aplicação/banco operacional, usando
  SQLite `:memory:`: `sqlite3.Row` não possui `.get()`, enquanto `dict(row)`
  preserva os campos. A reprodução funcional do calendário continua pendente.
- Outra combinação a reproduzir após a global: schema15 cifra os detalhes de
  `tablet_auditoria` e substitui `detalhes_json` por `{}`
  (`tablet_data_migration_service.py:218–244`), mas a recuperação de GPS histórico
  do validador offline lê somente `detalhes_json`/`criado_em`
  (`kiosk_offline_facial_service.py:994–1004,1100–1136`). Hipótese: prova antiga
  válida pode ser recusada após migração + redefinição de GPS por não reidratar
  os detalhes cifrados. **Somente inspeção, ainda sem reprodução**. Os cenários
  de GPS legado e de reidratação de dispositivo schema15 passaram separadamente;
  cobertura de 100% não comprova todas as combinações de estado. Não contornar
  verificação criptográfica nem aceitar histórico inválido para corrigir isso.

- A execução de **701 testes terminou: 700 passed, 1 failed, 0 errors/skipped,
  1558,05s (25min58,05s)**. JUnit: 1557,817s. Artefatos originais em
  `/tmp/opencode/audit-final-etapa-2026-11-11.{log,json,xml,data}`.
- Cobertura global desse conjunto: **22.758/26.874 linhas (84,6841%)** e
  **5.531/7.798 branches (70,9284%)**; 4.116 linhas / 2.267 branches faltantes.
  Não é uma suíte global verde. Não regenerar esse JSON com fontes posteriores:
  ele documenta o estado exato medido antes das correções abaixo.
- A falha foi `test_todas_views_registradas`: a varredura usava `id=1` no CRUD
  legado e renomeava o próprio admin sintético. A preparação agora estrita
  detectou que não era mais possível criar uma sessão real. Reprodução focada:
  **1 failed**, mesmo stack. Corrigido o payload da varredura para atingir outro
  usuário sintético, sem modificar regras da aplicação ou afrouxar o helper.
  A regressão verifica que o outro usuário foi de fato atualizado/excluído e
  que o admin permanece íntegro. Combinado com a view afetada: **4 passed,
  102,91s**. O teste passa a percorrer chamadas antes negadas silenciosamente;
  o tempo dele não é comparável ao antigo encerramento precoce.
- O achado `PY` da fachada forecast foi reproduzido como **NameError no import**.
  Removidos somente o marcador solto e um import não utilizado. Dois testes
  verificam import e persistência real de premissas em SQLite sintético:
  **2 passed, 6,13s**, com cobertura de recorte em
  `docs/coverage_recorte_forecast_2026-11-11.json`.
- Novo `test_ponto_model_atomicidade.py`: **10 passed, 34,89s** na primeira
  medição. Verifica escopo vinculado/setorial, versão obsoleta, adulteração,
  rollback, propriedade da conexão, auditoria/outbox e Bearer real sem aproveitar
  cookie. Cenários adicionais de exclusão/no-op e transação externa foram depois
  validados no combinado de **29 passed, 45,00s**. Esse combinado também incluía
  14 verificações de configuração OpenCode de uma etapa agora pausada; não
  confundir os 29 com testes exclusivamente funcionais da aplicação.
- Ruff dos arquivos alterados e compilação foram aprovados nesse combinado.
  **Nenhuma nova execução global foi iniciada desde os 701.**
- Por determinação mais recente do usuário, **configuração de agentes, skills,
  pilotos e preflights está encerrada por enquanto**. Não retomar essa frente;
  continuar somente aplicação, bugs, testes e cobertura com a configuração atual.
  Não usar Git nem tocar produção.

## Retomada e fontes verificadas

- Lidos integralmente `AGENTS.md`, os handoffs de 10/11 e 11/11 e `PLANO_MELHORIAS.md`.
- `git status --short` retornou `fatal: not a git repository`. Não existe diff/histórico Git disponível para identificar alterações anteriores não consolidadas. Nenhum commit/deploy executado.
- O handoff estava desatualizado: `/tmp/opencode/cov_session33.log` registra **633 testes, 629 aprovados, 4 reprovados, 1427,48s**. Seu relatório `coverage_after_2026-11-11_v5.json` mede **22.477/26.873 linhas (83,6416%; 4.396 faltando)**, sem medição de branches. Esse resultado tem falhas e não equivale a uma suíte aprovada.
- `docs/coverage.json` ainda era o histórico de 10/11: 20.400/26.866 (75,93%). Não foi tratado como medição atual.
- Ponto exato da interrupção: quatro falhas analíticas persistiam nas execuções v4 e v5, apesar do sucesso isolado; a falha de tablet de v3 não reaparece nesses dois logs.

## Causa raiz comprovada: contexto Flask retido entre testes

**Inspecionado:** `test_cob_bastao_modulos.py::_ambiente` guardava `_APP` e `_CTX` globais e fazia `push()` sem `pop()`. `get_db()` reutiliza a conexão presente em `g`. Trocar o caminho global não trocava essa conexão.

**Reproduzido:** `/tmp/opencode/context-repro-before.log`: preparar o ambiente Bastão, abrir `get_db()`, semear o cenário analítico em outra base e criar justificativa CLT. `PRAGMA database_list` continuou apontando para o arquivo Bastão; a operação retornou o erro de justificativa exclusiva para CLT. **1 teste reprovado**, mesmo erro do log v5. Não é uma justificativa para alterar a regra CLT/PJ.

**Implementado:** fixture com base por teste, contexto gerenciado e teardown; retirada dos globais do teste. `set_db_path_for_testing()` fecha também a conexão do contexto atual antes da troca (somente helper de testes, não troca de base operacional).

**Regressão:** `test_test_database_lifecycle.py` verifica fechamento da conexão, caminho da nova conexão, ausência da tabela da base antiga, fechamento no teardown e ausência de contexto herdado. Antes da correção: **1 failed, 1 passed**.

**Testado após correção:** Bastão + lifecycle + analytics, nesta ordem: **16 passed, 44,79s**, sob profiler, sem avisos de vazamento do plugin diagnóstico. Artefato: `/tmp/opencode/context-combined-after.log`. Esses 16 testes antecedem a otimização do snapshot analítico.

## Gargalos medidos e correções

### SSE: espera real e materialização indevida

**Medição anterior:** boot + SSE, `--durations=30` e cProfile: **4 passed, 36,35s**. SSE sozinho: **27,65s**, com **24,898s em 13 chamadas de `sleep`**. O stack comprova `_limit_response_body -> response.get_data -> stream -> sleep`: o middleware esgotava o gerador antes de enviar a resposta.

**Regressão vermelha:** `test_response_streaming.py` comprovou que o gerador era consumido dentro do limitador: **1 failed, 3 passed**.

**Implementado:** não materializar stream de tamanho desconhecido. O limite continua sendo aplicado a conteúdo materializado e a streams com `Content-Length` conhecido. Não se promete limite antecipado sobre stream de tamanho desconhecido. O teste SSE usa um relógio virtual **apenas no namespace de `rotas.tablet_rotas`**, percorre os 25s lógicos inteiros e verifica conexão, heartbeat, reconexão, polling e cabeçalhos. Não altera o relógio global nem encurta a duração de produção.

**Testado:** regressões do limitador + boot + todo o arquivo HTTP tablet: **11 passed, 21,59s**, com profiler. SSE: **2,58s** (antes 27,65s). Artefatos: `/tmp/opencode/perf-boot-sse-before.log` e `perf-boot-sse-after.log`.

### Preparação analítica repetida

**Medição anterior:** **10 passed, 26,40s**. `_seed_analytics_data`: **7 chamadas, 21,423s**; `upsert_registro`: **338 chamadas, 11,608s**. SQLite: **10.217 execute (7,010s), 831 closes (6,229s), 492 commits (3,551s)**. Tempos cumulativos se sobrepõem e não devem ser somados. `init_db`: **9 chamadas, 3,996s**; hashing scrypt: **18 chamadas, 3,716s**. Não foi reduzida a força dos hashes nem desativada a integridade.

**Implementado:** cenário denso produzido uma vez via APIs reais; snapshot SQLite imutável; cada teste recebe outro arquivo por `backup()` (inclui WAL), novas conexões, `set_db_path_for_testing()`, `init_db()` e inicialização tablet. Um teste modifica uma cópia e verifica que outra mantém nome e registros originais. Nenhum banco de trabalho é compartilhado. Removida assertiva tautológica preexistente; a expectativa de localizar o PJ voltou a ser incondicional.

**Testado:** arquivo ampliado para **11 passed, 10,79s**, incluindo a regressão de isolamento. Artefatos: `/tmp/opencode/perf-analytics-before.log` e `perf-analytics-after.log`. Redução observada de aproximadamente **59%**, apesar de um teste adicional; ainda não é redução medida da suíte completa.

### Custo de boot e migrações

No recorte boot/SSE anterior, `create_app`: **4 chamadas, 7,839s**; montagem de regras Werkzeug: **2878 chamadas de Map.add, 6,250s**. Parte é recompilação ao retirar URLs legados. Isso evidencia custo real, mas não justifica compartilhar instâncias Flask/closures indiscriminadamente nem modificar arquitetura nesta etapa. `init_db` repetido e migrações custam tempo adicional conforme o recorte analítico acima. Novas oportunidades devem preservar testes de boot/migração reais.

### Background, facial, caches e ordem

- `create_app(TESTING=True)` não inicia os workers normais; o helper de troca de base para jobs/telemetry. Não foi identificada espera de worker como causa principal nos dois perfis.
- O erro CLT/PJ foi reproduzido com conexão antiga, sem precisar atribuí-lo a cache, expiração ou reconhecimento facial.
- Não há medição nesta etapa que permita atribuir os 27 minutos históricos a reconhecimento facial. Nenhuma foto real foi usada.
- A fixture de analytics restabelece a identidade de thread ao encerrar; não limpa todos os caches para ocultar falhas.

## Proteção dos destinos de teste

`tests/conftest.py` configura **antes da coleta** caminhos e chaves sintéticos para banco de bootstrap, backups, documentos, fotos de assinatura, branding e chaveiros. Uma fixture por teste redireciona constantes históricas de configuração, fotos de funcionários e biometria tablet. Importar `database.py` pode resolver caminhos antes de o teste chamar seu helper, por isso só isolar dentro da função não basta. Não foram substituídas as operações de criptografia/persistência por mocks nesse isolamento.

## Validação ampla e pendências

- Um recorte de 60 testes com branches atingiu o timeout de 120s durante o portal; não tem resultado final nem cobertura válida. Os testes não foram removidos, pulados ou contados como aprovados. Log: `/tmp/opencode/audit-targeted.log`.
- Suíte completa encerrada em 14:53:56 (UTC−03): **640 coletados, 639 passed, 1 failed, 0 errors, 0 skipped**, **1532,77s (25min32,77s)**. JUnit confirma 640 testes, 1 falha, 0 erros e 0 ignorados (1532,716s). PID 2368562 já não existia na conferência de 15:04:34. Artefatos: `/tmp/opencode/audit-full-2026-11-11.{log,json,xml,data}`; JSON durável em `docs/coverage_full_2026-11-11_v6.json`.
- Cobertura global desse conjunto: **22.619/26.874 linhas = 84,1669%**, **5.460/7.798 ramificações = 70,0180%**, **4.255 linhas e 2.338 branches faltantes**, 1.554 branches parciais. Percentual combinado coverage.py: 80,9847% (não confundir com linhas). Permanecem 555 linhas excluídas preexistentes; nenhuma exclusão nova.
- As quatro falhas analíticas anteriores foram aprovadas na execução conjunta. A falha atual é `tests/test_unitarios.py::test_validate_managed_path_db`: usa caminho absoluto fixo do projeto, fora da raiz temporária autorizada pelo isolamento. Deve ser corrigido o cenário, não liberada a raiz operacional.
- Duração global anterior v5: 1427,48s **sem branches**; a atual mede branches e altera isolamento. Não é comparação controlada de velocidade global. As reduções SSE/analytics acima são medições controladas dos recortes.
- Ruff parcial identificou dívida preexistente em `app.py` (E402) e `nucleo/database.py` (UP040/SIM105); não foi aplicada supressão para esconder esses problemas. Verificação final e compilação pendentes.
- A meta de cobertura permanece 100%; nenhuma linha foi excluída nesta rodada. Ampliação extensa depende primeiro da confirmação da estabilidade global solicitada pelo usuário.

### 30 maiores durações registradas na suíte completa

Todos são estágio `call`, em segundos; nomes abaixo relativos a `tests/`.

| s | Teste |
|---:|---|
| 120,35 | `test_cob_todas_views.py::test_views_por_rota_do_mapa` |
| 37,01 | `test_cob_views_publicas_sessao.py::test_todas_rotas_publicas_com_sessao_real` |
| 35,39 | `test_cob_todas_views.py::test_todas_views_registradas` |
| 23,60 | `test_cob_banco_horas_dashboard.py::test_expiracao_banco_horas` |
| 23,22 | `test_cov_a_funcionarios_portal_completo.py::test_paginas_do_portal_autenticado` |
| 15,51 | `test_cov_a_demo_service.py::test_demo_seed_expiry_force_and_invalid_path` |
| 15,36 | `test_cov_a_demo_service.py::test_demo_legacy_meta_clear_cleanup_e_calendario` |
| 11,89 | `test_cov_a_funcionarios_portal_completo.py::test_apis_portal_home_mes_espelho_push_e_notificacoes` |
| 10,50 | `test_cob_funcionarios_rotas.py::test_espelho_e_contexto_portal` |
| 10,50 | `test_cob_views_retiradas.py::test_views_retiradas_com_argumentos_numericos` |
| 10,09 | `test_cob_servicos_diretos.py::test_metodos_de_servicos` |
| 9,77 | `test_cob_analytics_rotas.py::test_todas_apis_analytics_get_sem_500` |
| 8,96 | `test_cov_a_analytics_rotas_errors.py::test_get_safe_analytics_routes_sem_500` |
| 8,91 | `test_cov_a_funcionarios_portal_completo.py::test_portal_autoatendimento_negacoes_e_perfil` |
| 8,87 | `test_cob_rotas_mega.py::test_todas_rotas_admin_sem_500` |
| 8,05 | `test_cob_portal_funcionario.py::test_portal_funcionario_paginas` |
| 7,89 | `test_cov_a_funcionarios_portal_completo.py::test_apis_portal_do_funcionario` |
| 7,86 | `test_cov_a_funcionarios_portal_completo.py::test_admin_crud_completo_com_logins_fotos_e_avisos` |
| 6,83 | `test_cob_exports_analytics.py::test_exports_e_paineis` |
| 6,79 | `test_cob_rotas_mega.py::test_todas_rotas_portal_sem_500` |
| 6,63 | `test_painel_html_completo.py::test_todas_rotas_html_sem_500` |
| 6,60 | `test_api_v1_payloads.py::test_todas_rotas_api_v1_get_sem_500` |
| 6,40 | `test_cov_a_funcionarios_portal_completo.py::test_paginas_portal_sem_assinatura_e_sem_liberacao` |
| 6,32 | `test_cob_relatorios.py::test_rotas_relatorio_todas_sem_500` |
| 6,28 | `test_cov_a_funcionarios_portal_completo.py::test_admin_put_post_erros_login_foto_e_avisos` |
| 6,16 | `test_sistema_completo.py::test_todas_rotas_get_sem_500` |
| 5,97 | `test_cov_a_funcionarios_portal_completo.py::test_admin_avisos_para_todos_e_contestacao_detalhe` |
| 5,94 | `test_cob_relatorios.py::test_relatorios_portal_periodo_invalido_e_relatorio_self` |
| 5,58 | `test_cov_a_tablet_rotas_errors.py::test_admin_simple_read_endpoints` |
| 5,49 | `test_cov_a_funcionarios_portal_completo.py::test_portal_avisos_service_worker_e_comprovante` |

### Maiores lacunas v6 (linhas / ramificações faltantes)

`rotas/funcionarios_rotas.py` 183/110; `rotas/analytics_rotas.py` 141/49; `rotas/tablet_rotas.py` 129/68; `servicos/reconhecimento_facial_service.py` 128/60; `servicos/assinatura_foto_migration_service.py` 121/83; `servicos/tablet_piloto_service.py` 119/90; `rotas/config_rotas.py` 118/77; `rotas/relatorios_rotas.py` 118/53; `servicos/monitoring_service.py` 112/58; `servicos/kiosk_offline_facial_service.py` 110/75. O JSON durável contém todas as linhas e arestas faltantes, não só este ranking.

## Continuidade após o resultado dos 640 testes

### Falha de cenário corrigida

- Reprodução isolada de `test_validate_managed_path_db`: **1 failed**, mesmo `ValueError` da suíte completa.
- Corrigido o teste para raiz autorizada em `tmp_path`, com asserções adicionais de recusa fora da raiz e ausência de criação de arquivo/diretório pelo validador. Não foi alterada a política de caminhos da aplicação.
- Removida poluição de ambiente de `test_env_bool` (uso de `monkeypatch`) e corrigida uma asserção preexistente de senha que capturava o próprio `AssertionError`: agora exige `PasswordPolicyError` explicitamente.
- Recorte combinado `test_unitarios`, lifecycle, migrações e contratos: **17 passed, 7,66s**. Ruff dos testes alterados e compilação do escopo principal aprovados. Não é reexecução global.

### Cobertura de ponto e facial

- Novo `test_ponto_calculo_limites.py`: 17 casos, limites de tolerância, faltas por turno, feriado, sábado/domingo, abonos, preservação de horários legados e geração ReportLab real. Não modifica regras de cálculo.
- Novo teste HTTP em `test_cov_a_ponto_rotas_completo.py`: mudança somente de observação mantém batidas, re-assina integridade, não enfileira analytics e é idempotente ao repetir. Recorte: **25 passed, 40,54s**; após inclusão de cenário de falta na apresentação e ajustes de imports: **2 passed, 12,84s**, com `--cov-append` no mesmo recorte e fontes da aplicação inalteradas.
- Resultado acumulado **do recorte**, não global: `servicos/ponto_service.py` **204/204 linhas e 56/56 branches (100%/100%)**; `rotas/ponto_rotas.py` **332/336 linhas (98,81%) e 111/116 branches (95,69%)**. Artefato: `docs/coverage_recorte_ponto_2026-11-11.json`.
- As quatro linhas restantes da rota são redundâncias sob invariantes de entrada: `after_value` recebe horário já canonicalizado com segundos (linha 120); os guards `not can_edit_all` das linhas 509, 516 e 593 estão depois do retorno obrigatório 403 das linhas 464–477. Não foram forçados valores impossíveis nem adicionados pragmas. A aresta restante no loop da linha 691 é alcançável ao excluir um ponto com alteração também de status; ainda requer cenário específico. Não classificar o módulo todo como impossível.
- Novo `test_facial_contratos_sinteticos.py`: 41 casos de inferência controlada com imagem e vetores sintéticos; mantém NumPy/similaridade/limiares, decodificação/redimensionamento OpenCV, recuperação/retry e semáforo reais. Verifica liveness, margens, ambiguidades, identidade divergente, fotografia inválida, dependências ausentes, cabeçalhos truncados e configuração concorrente com sincronização determinística.
- Recorte facial combinado com os três arquivos existentes: **52 passed, 9,55s**. `servicos/reconhecimento_facial_service.py`: **388/388 linhas e 120/120 branches (100%/100%)**, **zero linhas excluídas**, sem alteração de produção. Artefato: `docs/coverage_recorte_facial_2026-11-11.json`. Isso verifica o contrato decisório; não comprova acurácia biométrica real nem autoriza uso de fotos pessoais. O impedimento histórico relativo a fotos reais não impede testar a lógica que consome os resultados da inferência.

### Gargalo de varredura de views medido e otimizado

- Antes, o profiler do maior teste confirmou **292 chamadas de `_chamar`, 1460 sessões persistidas criadas, 47,428s em `create_session`, 5982 conexões, 3341 commits**. `call` do teste: **107,09s**, execução total **110,22s** aproximadamente (PROFILE WALL 110,280s). Log: `/tmp/opencode/perf-allviews-before.log`.
- Implementado helper **opt-in e local a cada teste** `SessaoAdminReutilizavel`: reutiliza sessão persistida ativa, verifica revogação/versão a cada chamada e recria após mudança de banco ou invalidação. Não substitui guards, queries de autorização ou `touch_session`. Não compartilha conexão/DB entre testes. Todas as 5 tentativas por view foram mantidas.
- Regressões: **2 passed, 2,88s**, verificando reuso, revogação, mudança de versão de autorização e troca de banco. Fonte: `tests/test_cob_helpers_sessao.py`.
- Depois, profiler mantém **292 chamadas de `_chamar`, 1460 preparações e 1435 passagens pelo guard**, mas apenas **11 criações de sessão**. `call`: **64,37s**, execução total **67,41s** (PROFILE WALL 67,478s). Redução observada aproximada de **39%** nesse teste, sem remover chamadas. Log: `/tmp/opencode/perf-allviews-after.log`.
- O custo restante inclui consultas reais de sessão, toques de atividade, templates e relatórios. Não desativar esses controles apenas para reduzir tempo.

### Verificações estáticas e nova validação de etapa

- Ruff aprovado em **todos os arquivos de teste/helper alterados nesta etapa**. `compileall -q app.py nucleo modelos servicos rotas tests` aprovado.
- Ruff global **não aprovado**: **774 diagnósticos em 171 arquivos**, principalmente I001 (252), B009 (171), SIM105 (74), UP045 (64) e F401 (51). Detalhes em `/tmp/opencode/ruff-auditoria-etapa.json`. Não houve supressão global nem reformatacão indiscriminada.
- Achado estático adicional a investigar em etapa posterior: `servicos/analytics_forecast_service.py:15` contém expressão solta `PY` (F821/B018). Inspecionado, ainda não executado/corrigido; arquivo não deve ser apresentado como funcional. A fachada não apareceu em consumidores pesquisados em `servicos/`. Não alterar fontes no meio da medição atual.
- Nova execução global significativa, **701 testes**, iniciada **15:22:46 (UTC−03)**, PID inicial confirmado **2539533**: `/tmp/opencode/audit-final-etapa-2026-11-11.{log,json,xml,data}`. Usa `-vv` e `PYTHONUNBUFFERED=1` para identificar a função em execução, `--durations=30`, JUnit e `--cov-branch`. **Fontes congeladas enquanto executa; resultado pendente.** Não usar os 701 como total aprovado sem encerramento.

### Fila concreta para a continuidade (base v6; remedir após 701)

1. `modelos/ponto_model.py`: 43 linhas / 28 branches; principalmente `get_registros` (escopo vinculado/setorial) e rollback/concorrência de versão de upsert/delete. Priorizar invariância do ponto/auditoria/outbox em falhas.
2. `servicos/portal_ponto_service.py`: 30/19; `preparar_payload_portal` (14/10), identidade de browser/prova e acesso a fotos.
3. `servicos/kiosk_offline_facial_service.py`: 110/75; `validar_batida_kiosk_offline` concentra 60/42. Usar ECDSA real e fixture existente para corte de autoridade, novas chaves, GPS histórico, expiração de captura e âncora temporal. Não substituir a verificação criptográfica por um retorno constante.
4. `nucleo/auth.py`: linhas já cobertas, mas falta aresta 724→735 de Bearer válido em `require_validated_session_permission`.
5. Investigar/testar a expressão `PY` da fachada forecast com reprodução isolada e corrigir minimamente se confirmada.
6. Continuar o ranking completo do JSON. As milhares de lacunas restantes não são todas impedimentos técnicos: grande parte ainda exige implementação de cenários. Não declarar a missão de 100% concluída.
