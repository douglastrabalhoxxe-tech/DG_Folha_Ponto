# 03 — Auditoria SQLite e SQL

> **Status:** concluído (Fase 3) — **versão independente substituiu a original**.
> **Modelo principal (matriz):** `nvidia/nvidia/nemotron-3.5-lightning-30b-a3b`.
> **Verificação e consolidação:** `nvidia/stepfun-ai/step-5-preview` (coordenador).
> **Secundário (validação):** `nvidia/poolside/laguna-xs-2.1` — pendente.
> **Skills:** `audit-sqlite`, `audit-python`, `audit-security`, `audit-performance`, `sqlite-integrity`.
> **Método:** análise estática por código. **Nenhum banco operacional foi aberto.**
> CLI `sqlite3` ausente — limitação registrada.

## 0. Controle de qualidade desta reexecução

A Fase 3 foi **refeita** por `nvidia/nvidia/nemotron-3.5-lightning-30b-a3b`.
O especialista **confirma 4 dos 5 achados** da versão anterior e **refuta 1**:

| Achado anterior | Veredito independente | Ação do coordenador |
|---|---|---|
| DB-01 (CHECK constraints) | **CONFIRMA** | mantido |
| DB-02 (`ponto_marcacao_origens` sem FK) | **REFUTA** — a FK para `registros_ponto(id) ON DELETE CASCADE` **existe** em `nucleo/database.py:833` | **removido do inventário de achados**; meu relatório original estava errado |
| DB-03 (`validate=False` em teste) | **CONFIRMA** | mantido |
| DB-04 (executescript loga truncado) | **CONFIRMA** (informativo) | mantido |
| DB-06 (derivação fraca de chave) | **CONFIRMA** | mantido |

**Erro do coordenador reconhecido:** a leitura original de `nucleo/database.py:816-835`
mostra a FK na linha 833; o achado DB-02 foi incorreto e está **retirado**.

**Correção de métrica:** `nucleo/database.py` tem **1886 linhas** (o coordenador leu
1255). As linhas 1256-1886 — incluindo parte de `_migrate` (`:1094-1255`) e os 631
bytes finais — **não foram lidas**. Achados sobre esse arquivo baseiam-se em leitura parcial.

## 1. Escopo e metodologia
Inventário por código: `nucleo/database.py`, `nucleo/migrations.py`,
`nucleo/ponto_integrity.py`, `servicos/tablet_piloto_db.py`,
`servicos/backup_service.py`, `modelos/*`.
Verificado: PRAGMAs, transações, migrações, índices, integridade, concorrência,
backup/restore, injeção SQL. Sem execução contra `dados/`.

## 2. Estrutura do banco

### 2.1 Bancos
| Banco | Papel | Criado/migrado por |
|---|---|---|
| `dados/folha_ponto.db` | principal | `nucleo/database.py::init_db` + `run_migrations` |
| `dados/ponto_tablet_piloto.db` | tablet/kiosque | `servicos/tablet_piloto_db.py` |
| `runtime/demo/*.db` | demonstração | `nucleo/database.py::_validate_demo_db_path` |
| `:memory:` | testes | `set_db_path_for_testing` |
| `tablet_store` (ATTACH) | biometria separada | `tablet_piloto_service.py:5471-5475` |

### 2.2 Tabelas do bootstrap (`nucleo/database.py:685-1024`)
`usuarios`, `usuario_permissoes`, `empresa`, `funcionarios`, `registros_ponto`,
`ponto_marcacao_origens`, `ponto_marcacao_historico`, `vales`, `ajustes_financeiros`,
`fechamentos_mensais`, `assinaturas_espelho_ponto`, `assinaturas_espelho_log`,
`backup_eventos`, `feriados`, `notificacao_dispensada`, `contingencia_operacional`,
`fechamento_mensal_guiado`, `fechamento_mensal_etapas` (+ `auditoria_log`,
`logs_auditoria`, `job_queue`, `ponto_integridade_log` criados em `_migrate`).

### 2.3 Migrações — **23 versionadas** (`nucleo/migrations.py:71-1121`)
`001 operational_core` → `002 audit_outbox_telemetry` → `003 access_policy_signatures`
→ `004 analytics_schema` → `005 security_jobs_recovery` →
`006 portal_requests_and_cleanup` → `007 money_cents` →
`008 profile_contacts_and_cleanup_history` →
`009 portal_onboarding_account_identity` → `010 report_acceptance_release` →
`011 individual_vale_acceptance` → `013 retire_plaintext_session_tokens` →
`014 signature_photo_migration_journal` → `015 tenant_provisioning_requests` →
`016 empresa_dominio` → `017 tenant_empresa_onboarding` →
`018 tenant_redis_option` → `019 database_indexes` → `020 justificativa_anexos` →
`021 composite_indexes` → `022 jornada_5x2` → `023 ponto_indexes`.

**Positivo (S-01):** `run_migrations` (`:1158-1215`) executa cada migração em
`SAVEPOINT migration_<v>` → `migration.apply` → `INSERT bookkeeping` → `RELEASE`, com
`ROLLBACK TO SAVEPOINT` em falha e **retry de lock** (`_retry_locked:1124-1155`) —
fecha a falha da global v15 (ALTER aplicado, bookkeeping perdido sob lock).

## 3. Integridade e relacionamentos

### 3.1 FKs declaradas com `ON DELETE` — 18 relações verificadas
`usuario_permissoes.username → usuarios(username)` CASCADE;
`registros_ponto.funcionario_id → funcionarios(id)` CASCADE;
`ponto_marcacao_origens.registro_ponto_id → registros_ponto(id)` CASCADE **e**
`.funcionario_id → funcionarios(id)` CASCADE;
`ponto_marcacao_historico` (registro SET NULL / funcionario CASCADE);
`vales`, `ajustes_financeiros`, `fechamentos_mensais` (funcionario CASCADE;
`ajuste_gerado_id` SET NULL), `assinaturas_espelho_ponto/log`, `contingencia_operacional`
SET NULL, `portal_solicitacoes_cadastrais`, `portal_comprovantes`, `ciencia_vales_itens`
(vale + funcionario CASCADE), `jornada_regime_funcionario`.

### 3.2 `PRAGMA foreign_keys = ON` por conexão
`nucleo/database.py:574` e `:617-619`.

### 3.3 Cadeia de integridade do ponto
`nucleo/ponto_integrity.py` mantém `ponto_integridade_log` com índices por registro e
`(funcionario_id, data)` (`:162`, `:168`).

### ACHADO DB-01 — Ausência de `CHECK` constraints (MÉDIA) — **CONFIRMADO pelos 2 modelos**
- **Arquivo:** `nucleo/database.py:685-1024`
- **Descrição:** `valor_hora REAL NOT NULL DEFAULT 0` (`:775`),
  `salario_mensal REAL DEFAULT 0` (`:779`), `carga_horaria REAL DEFAULT 8.0` (`:780`)
  aceitam negativos/não-finitos no banco. A validação existe na aplicação
  (`validate_employee_payload`, `math.isfinite`) mas não há defesa em profundidade.
- **Recomendação:** migração com `CHECK (valor_hora >= 0)`, `CHECK (carga_horaria > 0)`,
  `CHECK (salario_mensal >= 0)`, `CHECK (mes BETWEEN 1 AND 12)`.
- **Status:** confirmado por modelo independente. **Esforço:** baixo.

## 4. Desempenho SQL e índices

### Inventário (grep `CREATE INDEX`)
- **Bootstrap (`init_db`):** `idx_usuario_escopos_user`,
  `idx_central_trabalho_status`, `idx_central_trabalho_func`, `idx_jobs_claim`.
- **Migração 019:** 5 índices (`registros_ponto(funcionario_id, mes, ano)`,
  `registros_ponto(data)`, `logs_auditoria(timestamp/username)`,
  `auditoria_log(data_hora)`).
- **Migração 021:** **17 índices condicionais** — verificam existência de
  tabela/coluna antes de criar (idempotência real).
- **Migração 023:** `idx_ponto_func_mes_ano`, `idx_ponto_func_data`.
- **Tablet (`servicos/tablet_piloto_db.py:331-366, 466`):** 18 índices, incluindo
  `idx_tablet_comando_ativo_dispositivo` UNIQUE e `idx_tablet_biometrias_funcionario`
  UNIQUE.
- **Total estimado:** ~48 índices, **todos `IF NOT EXISTS`**.

**Cobertura composta verificada:** `registros_ponto(funcionario_id, mes, ano)`,
`(funcionario_id, data)`, `vales(funcionario_id, mes, ano)`,
`job_queue(status, scheduled_for, priority)`,
`tablet_batidas(status_sync, status_aplicacao, uuid_batida)`,
`logs_auditoria(username, timestamp)`, `auditoria_log(recurso, acao, data_hora)`.

**Ressalva:** `EXPLAIN QUERY PLAN` **não executado** (sem suíte; Fase 8).

**Instrumentação embutida:** `_LoggingConnection` mede cada `execute`/`executemany`/
`executescript` e loga acima de 500 ms com stack (`nucleo/database.py:434-539`).

## 5. Transações, concorrência e WAL
- `_open_connection`: `busy_timeout=5000`, `foreign_keys=ON`, `synchronous=NORMAL`,
  `journal_mode=WAL` (suprimido para `:memory:`), `row_factory=sqlite3.Row`,
  `timeout=20.0` no `connect` — coincide com o retry de migração.
- Conexões **thread-local por objeto Thread** com lock (`:43-44`);
  `close_all_connections` só fecha da própria thread ou de threads mortas (`:638-659`) —
  evita SIGSEGV documentado.
- `BEGIN IMMEDIATE` em caminhos críticos: `modelos/vales_model.py:141/219/280`,
  `modelos/assinatura_model.py:714`, `modelos/auditoria_model.py:362`,
  `servicos/tablet_piloto_service.py:1568`, `:5476`.
- **Controle de versão otimista** no ponto: `_assert_expected_version`
  (`modelos/ponto_model.py:102-113`, usado em `:203`, `:305`).

## 6. Segurança SQL
- **Zero interpolação de valores.** Todo acesso usa `?`.
- SQL dinâmico é apenas `PRAGMA`/DDL com identificador validado:
  `validate_sql_identifier` (`nucleo/database.py:100-108`, regex
  `^[A-Za-z_][A-Za-z0-9_]*$`), usado em `:1155`, `nucleo/migrations.py:50,60,952`,
  `nucleo/field_crypto.py`.
- Nomes de SAVEPOINT gerados internamente (`migration_{version}`, inteiro).
- **ACHADO P-10 (Fase 2):** `tablet_piloto_service.py:5475` —
  `table_prefix` é literal (`""` ou `"tablet_store."`); caminho do ATTACH é
  parametrizado. **Não explorável**; recomenda-se `validate_sql_identifier`.

## 7. Backup e recuperação
**Positivo (S-02)** — `servicos/backup_service.py`:
- Validação **antes de publicar**: `PRAGMA integrity_check` (`:321-323`) e
  `PRAGMA foreign_key_check` (`:324`); reprovação levanta `RuntimeError`.
- Manifesto com SHA-256 (`_sha256_file:133-138`, `_write_backup_manifest:163-174`),
  escrito atomicamente e listado com `validated` (`:306`).
- Publicação atômica: staging `.staging` com `mode=0o700` (`:106-112`), limpeza de
  temporários > 1 h (`:115-130`), falha remove artefatos (`:244`).
- Criptografia Fernet opcional (`:66-83`) — ver DB-06.
- `PRAGMA wal_checkpoint(TRUNCATE)` antes do backup (`:412`) — consistente.
- Symlink/hardlink recusados na limpeza (`:124`).
- **Restauração validada:** `validate_backup` confere `integrity_check`,
  `foreign_key_check` e `_REQUIRED_TABLES = {usuarios, funcionarios, registros_ponto,
  auditoria_log}`; `validate_backup_manifest` confere nome/tamanho/SHA-256;
  `FOLHA_PONTO_ALLOW_LEGACY_BACKUP_RESTORE` libera restore sem manifesto.

### ACHADO DB-06 — Derivação fraca de chave de backup (MÉDIA) — **CONFIRMADO pelos 2 modelos**
- **Arquivo:** `servicos/backup_service.py:78-83`
- **Descrição:** chave não-Fernet é derivada por
  `urlsafe_b64encode(sha256(chave))` — **sem KDF lenta e sem salt**. Um operador que
  escreve uma frase longa acha que tem chave forte.
- **Recomendação:** exigir chave Fernet válida (32 bytes urlsafe base64) ou KDF com
  salt e custo (scrypt/PBKDF2), com aviso na UI.
- **Status:** confirmado. **Confiança:** alta.

### ACHADO DB-03 — `set_db_path_for_testing` com `validate=False` (BAIXA) — **CONFIRMADO**
- **Arquivo:** `nucleo/database.py:240`
- **Recomendação:** restringir a gate explícito de teste (`FOLHA_PONTO_TESTING=1`).

### ACHADO DB-04 — `executescript` loga truncado (INFORMATIVO) — **CONFIRMADO**
- **Arquivo:** `nucleo/database.py:539` — aceitável (scripts sem params).

## 8. Achados consolidados
| ID | Gravidade | Arquivo:linha | Descrição | Status |
|---|---|---|---|---|
| DB-01 | MÉDIA | nucleo/database.py:685-1024 | ausência de CHECK constraints | confirmado (2 modelos) |
| DB-03 | BAIXA | nucleo/database.py:240 | `validate=False` em troca de banco para teste | confirmado |
| DB-04 | INFORMATIVO | nucleo/database.py:539 | executescript loga truncado | confirmado |
| DB-06 | MÉDIA | servicos/backup_service.py:78-83 | derivação fraca de chave | confirmado |
| DB-05 | MÉDIA | nucleo/database.py:355-431 | redação de params por regex (=P-07, Fase 2) | herdado |
| ~~DB-02~~ | — | ~~nucleo/database.py:816-835~~ | ~~FK ausente~~ | **REFUTADO e REMOVIDO** |

## 9. Comparativo com a versão anterior
- **DB-01, DB-03, DB-04, DB-06: confirmados** pelo modelo independente.
- **DB-02: refutado** — FK existe em `:833`; erro do coordenador, corrigido.
- **Ampliação:** inventário completo de 18 FKs e ~48 índices; detalhe das 23 migrações;
  fluxo de restauração validada (`_REQUIRED_TABLES`, manifest, flag legacy).

## 10. Limitações
- CLI `sqlite3` ausente; sem `PRAGMA integrity_check`/`foreign_key_check` executados.
- Banco operacional **não aberto**; `dados/ponto_tablet_piloto.db` não inspecionado.
- `EXPLAIN QUERY PLAN`, métricas de tamanho e lock **não executados**.
- `nucleo/database.py` lido parcialmente (1255 de 1886 linhas).
- Análise de N+1 não realizada (Fase 8).