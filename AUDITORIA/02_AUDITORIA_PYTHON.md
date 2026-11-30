# 02 — Auditoria Python

> **Status:** concluído (Fase 2) — **versão independente substituiu a original**.
> **Modelo principal (matriz):** `nvidia/poolside/laguna-xs-2.1`.
> **Verificação e consolidação:** `nvidia/stepfun-ai/step-5-preview` (coordenador).
> **Secundário (validação):** `nvidia/nvidia/nemotron-3.5-lightning-30b-a3b` — pendente.
> **Skills:** `audit-python`, `code-review`, `flask-security-audit`.

## 0. Controle de qualidade desta reexecução

A Fase 2 foi **refeita** por `nvidia/poolside/laguna-xs-2.1`. O especialista
**confirma os 9 achados da versão anterior (P-01…P-09)** — validação independente
valiosa — e propõe 2 achados novos (A-02, S-01), que o coordenador **julgou**:

| Achado do especialista | Veredito do coordenador | Justificativa |
|---|---|---|
| A-02 — retry de migração com bookkeeping inconsistente | **REFUTADO como descrito** | `apply_unit` (`nucleo/migrations.py:1177-1195`) envolve **tanto** `migration.apply()` **quanto** o `INSERT` de bookkeeping no **mesmo SAVEPOINT**. Falha no INSERT dispara `ROLLBACK TO SAVEPOINT`, que desfaz a unidade inteira; a retentativa (`_retry_locked:1124-1155`) recomeça limpa. O especialista não percebeu que o savepoint cobre o apply. |
| A-02 (ressalva residual) | **MANTIDO como BAIXA** | risco real apenas se uma migração futura tiver efeito **não transacional** (ATTACH, VACUUM, escrita externa). Nenhuma das 23 atuais tem. |
| S-01 — f-string com `table_prefix` em SQL | **CONFIRMADO, gravidade rebaixada para BAIXA** | `table_prefix` é `""` ou `"tablet_store."` (`tablet_piloto_service.py:5474-5475`) — literal fixo, **não** derivado de entrada. O caminho do ATTACH é parametrizado (`:5471-5472`). Não explorável hoje; frágil para manutenção futura. |

**Correção de métrica:** `servicos/tablet_piloto_service.py` tem **5691 linhas**
(o coordenador havia lido 1639) e `nucleo/database.py` **1886** (havia lido 1255).
Achados baseados nessas leituras parciais estão marcados.

## 1. Escopo e metodologia
`app.py` (1474 L), `nucleo/auth.py` (1021 L), `nucleo/database.py` (1886 L — leitura
parcial até 1255), `nucleo/migrations.py` (1246 L), `servicos/ponto_service.py` (536 L),
`modelos/sessoes_model.py` (592 L), `servicos/tablet_piloto_service.py` (5691 L —
leitura parcial até 1639 + verificação dirigida 5460-5519).
Ruff, leitura dirigida, verificação de contratos. Pyright/Bandit ausentes.

## 2. Qualidade do código
### 2.1 Ruff (escopo `app.py nucleo modelos servicos rotas tests`) — **5 diagnósticos, todos em `tests/`**
| ID | Arquivo:linha | Descrição | Gravidade |
|---|---|---|---|
| I001 | tests/test_cob_ponto_notif_jobs.py:3 | imports não ordenados | BAIXA |
| F823 | tests/test_cob_ponto_notif_jobs.py:124 | `datetime` usado antes do `import datetime` local | MÉDIA (só teste) |
| I001 | tests/test_cov_a_funcionarios_portal_completo.py:3 | imports não ordenados | BAIXA |
| I001 | tests/test_cov_a_ponto_rotas_completo.py:3 | imports não ordenados | BAIXA |
| E731 | tests/test_tablet_crypto_fault_contracts.py:110 | lambda atribuída a nome | BAIXA |

**Zero diagnósticos em código de aplicação.**

### 2.2 Complexidade
- `create_app()` (`app.py:380-1075`) ~700 linhas — monolítico (ver Fase 8/10, PE-01).
- `servicos/tablet_piloto_service.py` 5691 L em um módulo — maior do sistema.
- `nucleo/database.py` 1886 L — conexão + DDL + migração + validação + logging.

## 3. Bugs e estabilidade

### ACHADO P-01 — Tolerância silenciosa de extras/faltas (MÉDIA) — **CONFIRMADO por 2º modelo**
- **Arquivo:** `servicos/ponto_service.py:121-126`
- **Descrição:** `tolerance_min = min(num_marcacoes * 5, 10)` zera `extras_50_min` /
  `faltas_min` quando `0 < valor <= tolerance`, **sem informar** no resultado.
- **Impacto:** auditor/RH pode interpretar "sem extras" como "sem marcação excedente".
- **Recomendação:** expor `tolerancia_aplicada_min` no retorno (sem mudar o cálculo).

### ACHADO P-02 — Recálculo redundante em `build_ponto_days` (BAIXA) — **CONFIRMADO**
- **Arquivo:** `servicos/ponto_service.py:190-216`
- **Descrição:** repete o `if status_key == "falta"` / `elif` de abono já tratados em
  `calcular_mensalista_dia`; para não-mensalista força extras/faltas a zero.
- **Recomendação:** extrair função pura de "resumo do dia".

### ACHADO P-03 — Import inline de `reportlab` (BAIXA) — **CONFIRMADO**
- **Arquivo:** `servicos/ponto_service.py:290-296` — lazy-load aceitável.

### ACHADO P-04 — Regex de filtro de observação frágil (BAIXA) — **CONFIRMADO**
- **Arquivo:** `servicos/ponto_service.py:323-334` — variações de grafia escapam do
  filtro. **XSS mitigado** (`escape()` antes de `<br/>`).

### ACHADO P-05 — Timezone inconsistente em `last_seen_at` → falso 503 (MÉDIA) — **CONFIRMADO por 2º modelo**
- **Arquivo:** `nucleo/auth.py:861` vs `:950-951`
- **Descrição:** `require_validated_session_permission` usa
  `datetime.now(last_seen.tzinfo) - last_seen`; `get_validated_portal_funcionario_id`
  usa `datetime.now() - last_seen_at`. `last_seen_at` é gravado **naive-local**
  (`sessoes_model._now_naive`, `:30-37`).
- **Impacto:** `TypeError` capturado e convertido em 503 — **falha-fechada, não bypass**,
  mas gera falso-positivo de indisponibilidade.
- **Recomendação:** unificar leitura/comparação.

### ACHADO P-06 — Superadmin por username literal (MÉDIA→BAIXA) — **CONFIRMADO**
- **Arquivo:** `nucleo/auth.py:508-513, 662-663` — intencional e documentado.

### ACHADO P-07 — Redação de slow-query depende de regex (MÉDIA) — **CONFIRMADO**
- **Arquivo:** `nucleo/database.py:355-431` — ver Fase 3 (DB-05) e Fase 7 (S-07).

### ACHADO P-08/P-09 — Ruff em testes (BAIXA) — **CONFIRMADO**

### ACHADO P-10 — SQL dinâmico com prefixo de schema (BAIXA) — NOVO, confirmado pelo coordenador
- **Arquivo:** `servicos/tablet_piloto_service.py:5471-5480, 5506-5508`
- **Descrição:** `f"... FROM {table_prefix}tablet_biometrias ..."`. `table_prefix` é
  `""` ou `"tablet_store."` — **literal fixo**, caminho do ATTACH parametrizado.
  **Não explorável**, mas o padrão é frágil: qualquer derivação futura de
  `tablet_schema` a partir de entrada vira injeção.
- **Recomendação:** aplicar `validate_sql_identifier(tablet_schema)` — o código já faz
  isso em `nucleo/database.py:100-108`.
- **Status:** inspecionado. **Confiança:** alta.

### ACHADO P-11 — Migração com efeito não transacional (BAIXA) — ressalva residual
- **Arquivo:** `nucleo/migrations.py:1177-1195` + `_retry_locked:1124-1155`
- **Descrição:** o retry é correto **para as 23 migrações atuais** (todas DDL/DML em
  SQLite). Se uma migração futura fizer `ATTACH`, `VACUUM` ou escrita externa, o
  `ROLLBACK TO SAVEPOINT` não a desfaz e a retentativa pode duplicar efeito.
- **Recomendação:** documentar a invariante e proibir side-effects externos em migrações.

## 4. Segurança (verificado por leitura)
- **Positivo (confirmado por 2º modelo):** CSRFglobal (`app.py:468`), exceção
  documentada para endpoints de tablet; tokens de sessão SHA-256 com
  `hmac.compare_digest`; Bearer com prioridade sobre cookie (`nucleo/auth.py:390`);
  `_load_verified_user_row` valida integridade antes de hidratar.
- Ver Fase 7 para o inventário completo (23 controles verificados) e os riscos reais.

## 5. Desempenho
- `busy_timeout=5000` e WAL com fallback silencioso correto (`nucleo/database.py:572-578`).
- Ver Fase 8.

## 6. Concorrência e recursos
- **Positivo:** conexões thread-local por **objeto Thread** (não `ident`) com lock
  (`nucleo/database.py:36-44`); `close_all_connections` só fecha da própria thread ou de
  threads mortas (`:638-659`) — evita SIGSEGV.
- **Ressalva:** `nucleo/database.py` tem 1886 L; o coordenador leu até 1255. Caminhos
  de `_migrate` (`:1094-1255`) e os 631 linhas finais **não foram lidos**.

## 7. Achados consolidados
| ID | Gravidade | Arquivo:linha | Descrição | Status |
|---|---|---|---|---|
| P-01 | MÉDIA | servicos/ponto_service.py:121-126 | tolerância não informada | confirmado (2º modelo) |
| P-02 | BAIXA | servicos/ponto_service.py:190-216 | recálculo redundante | confirmado (2º modelo) |
| P-03 | BAIXA | servicos/ponto_service.py:290-296 | import inline reportlab | confirmado |
| P-04 | BAIXA | servicos/ponto_service.py:323-334 | regex de observação frágil | confirmado |
| P-05 | MÉDIA | nucleo/auth.py:861,950-951 | timezone de `last_seen_at` | confirmado (2º modelo) |
| P-06 | BAIXA | nucleo/auth.py:508-513 | superadmin por username | confirmado |
| P-07 | MÉDIA | nucleo/database.py:355-431 | redação por regex | confirmado |
| P-08/P-09 | BAIXA | tests/ (4 arquivos) | I001/F823/E731 | confirmado |
| P-10 | BAIXA | tablet_piloto_service.py:5471-5480 | SQL com prefixo de schema | novo (coordenador) |
| P-11 | BAIXA | nucleo/migrations.py:1177-1195 | migração com side-effect externo | novo (ressalva) |

## 8. Comparativo com a versão anterior
Os 9 achados anteriores foram **todos confirmados** pelo modelo independente. Nenhum
foi refutado. Dois novos (P-10, P-11) acrescentados pelo coordenador após julgamento
das propostas do especialista. O achado A-02 do especialista foi **refutado como
descrito**, restando a ressalva P-11.

## 9. Limitações
- Sem execução dinâmica (nenhum pytest/ruff executado na reexecução).
- `nucleo/database.py` (1886 L) e `servicos/tablet_piloto_service.py` (5691 L) **lidos
  parcialmente** — limitação real e registrada.
- Sem Pyright/Bandit.
- ACHADO P-05 não reproduzido em execução (análise de código).

## 10. Evidências
- Retorno independente do especialista `laguna-xs-2.1` (confirma P-01…P-09).
- Leitura de `nucleo/migrations.py:1118-1157`, `:1177-1195`.
- Leitura de `servicos/tablet_piloto_service.py:5460-5519`.
- Contagem de linhas por script (app.py 1474, database.py 1886, tablet 5691,
  migrations 1246, sessoes_model 592, ponto_service 536, cache_service 578).
- Saída Ruff do escopo principal (5 diagnósticos em `tests/`).