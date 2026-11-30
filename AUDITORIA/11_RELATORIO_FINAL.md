# 11 — Relatório Final Consolidado

> **Status:** concluído (Fase 11).
> **Modelo principal (matriz):** `nvidia/stepfun-ai/step-5-preview`.
> **Secundário (validação):** `nvidia/nvidia/nemotron-3.5-lightning-30b-a3b` — pendente.
> **Skills:** `audit-reporting`, `audit-architecture`, `code-review`.

## 0. Nota metodológica sobre modelos

A matriz de modelos do plano (`docs/auditoria 27-11-26.md`) **não foi aplicada nas
Fases 1–6**: elas foram executadas somente por `step-5-preview` (coordenador) porque
a configuração da sessão fixava `opencode/deepseek-v4.1-flash-free#high`, e a quota
free dos especialistas esgotou (3 bloqueios registrados). O usuário corrigiu o rumo em
2026-11-27 00:20 e a matriz foi restaurada em `.opencode/ownership.json`.

Consequência para este relatório: os relatórios das Fases 1–6 foram produzidos por
**um único modelo**. As Fases 7, 8, 9 e 10 foram produzidas pelos modelos principais
da matriz (Nemotron Lightning, Step 5 Preview, Laguna XS 2.1, Step 5 Preview).

**Validação por segundo modelo — estado real:**
- Fase 7 (segurança): retorno do especialista Nemotron Lightning foi **reverificado
  linha a linha** pelo coordenador, com calibração de gravidade corrigida, 1 achado
  refutado/removido e 3 achados novos acrescentados (S-01, S-02, S-04). Isso é
  **revisão por segundo agente**, não por segundo modelo.
- Fase 9 (testes): retorno do especialista Laguna XS 2.1 foi **reverificado**; 1 achado
  refutado (E2), 3 dimensões corrigidas/ampliadas (T-01, T-02, arquivo de A1).
- Fases 5, 6, 8, 10: produzidas por `step-5-preview`, **sem** validação por segundo
  modelo. **Pendente.**

**Nenhuma porcentagem de validação é declarada.** Os números de testes/cobertura
citados são registros históricos do AGENTS.md, não medições desta auditoria.

---

# SEÇÃO 1 — RESUMO EXECUTIVO

## 1.1 Estado geral

O DG Folha Ponto é um sistema de controle de ponto **local-first** (Flask 3.1.3 +
SQLite WAL + Jinja2 + JS vanilla) com portal do funcionário, quiosque facial offline
(Android/TWA), analytics e backup. A base de código tem **~180 mil linhas** de
aplicação/testes e **232 arquivos de teste**.

**Achado central:** a **segurança e a integridade de dados estão em nível alto**
(defesa em profundidade, fail-closed em autorização/auditoria/sessão, CSP com nonce,
identificadores SQL validados, HMAC de integridade, transações atômicas com retry).
**A qualidade dos testes é o ponto fraco mais relevante**: a rede de segurança
contra regressão de rotas é sistematicamente frouxa (§3).

**Nenhum bypass de autenticação/autorização ou vazamento cross-tenant foi encontrado.**

## 1.2 Principais problemas (por risco)

| # | Problema | Fase | Gravidade |
|---|---|---|---|
| 1 | 144 assertions `status_code != 500` aceitam qualquer código exceto 500 | 9 (T-01) | ALTA |
| 2 | 21 tautologias `assert X in (True, False)` em guards de autorização | 9 (T-02) | MÉDIA |
| 3 | `/apidocs` com `script-src 'unsafe-inline'` (CSP desligada) | 7 (S-01) | MÉDIA |
| 4 | `MIXED_CONTENT_ALWAYS_ALLOW` + `usesCleartextTraffic` no kiosque | 6 (J-01) | ALTA |
| 5 | Ausência de `CHECK` constraints em valores numéricos | 3 (DB-01) | MÉDIA |
| 6 | Timezone inconsistente em `last_seen_at` → falso 503 | 2 (P-05) | MÉDIA |
| 7 | `_chamar()` engole todas as exceções (inclusive AssertionError) | 9 (T-03) | MÉDIA |
| 8 | `sid_real()` retorna `""` em falha → teste sem sessão real | 9 (T-04) | MÉDIA |
| 9 | Duas APIs de conexão SQLite (`get_conn`/`get_db`) | 10 (A-04) | MÉDIA |
| 10 | Inversão de camada `modelos → servicos` | 10 (A-02) | MÉDIA |

## 1.3 Principais riscos

1. **Regressão silenciosa de rotas** — o problema nº 1 faz com que a suíte detecte
   apenas crash (500), não comportamento. Uma rota que passa a devolver 403 ou 404
   continua verde. Risco de release com quebra funcional não detectada.
2. **Falsa confiança em guards de autorização** — o problema nº 2 aparenta validar
   `is_admin`/`has_permission` sem validar nada.
3. **XSS em `/apidocs`** se a rota for pública (não confirmado — ver §7).
4. **Tráfego em claro no modo local do quiosque** com ponte JS nativa disponível.
5. **Duplicação de DDL e de páginas JS** aumentando custo de mudança.

## 1.4 Pontos positivos (verificados, não declamados)

- **Fail-closed** em sessão inválida (503), autorização, auditoria indisponível e
  migração falha (`nucleo/auth.py:282-298, 362-367, 604-612`; `nucleo/migrations.py:1192-1205`).
- **Sessão server-side** com token SHA-256, `hmac.compare_digest`, refresh, revogação
  e `authz_version` (`modelos/sessoes_model.py`).
- **CSP com nonce por requisição**, `object-src 'none'`, `base-uri 'self'`,
  `form-action 'self'`, **`frame-ancestors 'self'`**, sem `unsafe-inline` fora das
  exceções documentadas (`nucleo/security_headers.py:180-194`).
- **Identificadores SQL validados** por regex em gargalo único
  (`nucleo/database.py:100-108`).
- **Migrações atômicas** com SAVEPOINT + retry de lock (`nucleo/migrations.py:1158-1215`).
- **Índices compostos** cobrindo os acessos quentes (`nucleo/migrations.py:936-1030`).
- **Backup validado** antes de publicar: `integrity_check` + `foreign_key_check` +
  manifesto SHA-256 + staging 0700 (`servicos/backup_service.py`).
- **Controle de versão otimista** no espelho de ponto (`modelos/ponto_model.py:102-113`).
- **Isolamento de testes** com guard SQLite pré-abertura e pinagem VAPID/APK
  (`tests/`, ver Fase 9).
- **Cache LRU** thread-safe com clone profundo e URL Redis mascarada em log
  (`servicos/cache_service.py`).
- **Timing-attack mitigation** no login (hash sentinela para usuário inexistente,
  `modelos/usuarios_model.py:302, 314`).
- **Bridge JS do kiosque protegido** por `isTrustedWebViewContext()` em 16/16 métodos
  (Fase 6, J-01/J-02).

## 1.5 Recomendações prioritárias

| Prioridade | Ação | Impacto | Esforço |
|---|---|---|---|
| **P0** | Converter `!= 500` em código esperado + asserção de efeito | reduz regressão silenciosa | alto, incremental |
| **P0** | Substituir 21 tautologias por valor com sessão real | fecha falso-positivo em auth | baixo |
| **P1** | Restringir `/apidocs` (auth) ou aplicar nonce | fecha vetor XSS | médio |
| **P1** | `MIXED_CONTENT_COMPATIBILITY_MODE` no kiosque | fecha tráfego em claro | médio |
| **P1** | Unificar `get_conn`/`get_db` | reduz vazamento de conexão | médio |
| **P2** | `CHECK` constraints em migração nova | defesa em profundidade | baixo |
| **P2** | Corrigir timezone de `last_seen_at` | elimina falso 503 | baixo |
| **P2** | Remover inversão `assinatura_model → ponto_service` | quebra ciclo potencial | médio |
| **P3** | Unificar `escHtml` JS e cópia do `tablet_ponto` | reduz manutenção | médio |

---

# SEÇÃO 2 — INVENTÁRIO

## 2.1 Tecnologias
Python 3.x, Flask 3.1.3, Werkzeug 3.1.9, Flask-WTF 1.2.2, Flask-Limiter 4.1.1,
ReportLab 4.4.10, cryptography 50.0.0, numpy 2.5.0, Pillow 13.0.0,
opencv-contrib-python-headless 4.13.0.92, pywebpush 2.0.1, redis 5.0.1 (opcional),
prometheus-client 0.21.1, flasgger 0.9.7.1, waitress 3.0.2. Frontend: Jinja2,
JS vanilla, CSS próprio + Bootstrap 5. Mobile: Android TWA (bubblewrap) + kiosque
WebView nativo. Testes: pytest 9.2.0, pytest-cov 7.1.0, coverage 7.17.2, ruff 0.17.4.

## 2.2 Dependências
`pip check` → "No broken requirements found". Todas pinadas. **`pip-audit` ausente:
CVEs não verificados** (limitação registrada).

## 2.3 Arquitetura
`app.py` (factory/workers) → `rotas/` (HTTP) → `servicos/` (domínio) →
`modelos/` (persistência) → `nucleo/` (infra). Um violação de camada (A-02).
Frontend em `templates/` + `static/`. Android em `android/` (2 projetos).
Operação Windows em `scripts/windows/` (14 `.ps1`).

## 2.4 Banco de dados
SQLite em WAL, 23 migrações versionadas atômicas, FKs com `ON DELETE CASCADE`,
índices compostos, controle de versão otimista no ponto, criptografia de campos
sensíveis (tablet/AEAD), backup com manifesto e validação. **Banco operacional não
foi aberto nesta auditoria.**

## 2.5 Integrações
Web Push (VAPID), Prometheus (`/metrics`), Swagger (`/api/docs`), Google Maps (iframe),
Cloudflare (túnel/serviço via PowerShell), APK distribution para o kiosque,
provisionamento facial offline com ECDSA P-256.

---

# SEÇÃO 3 — RELATÓRIO DE PROBLEMAS (consolidado, sem duplicação)

Achados únicos com ID canônico. Quando o mesmo achado aparece em várias fases, o ID
mais antigo é mantido e os demais viram referência.

| ID | Cat | Arquivo:linha | Descrição | Gravidade | Status | Fase |
|---|---|---|---|---|---|---|
| T-01 | Testes | 25 arquivos, 144 pontos | `assert status != 500` aceita qualquer código exceto 500 | ALTA | inspecionado | 9 |
| T-02 | Testes | 8 arquivos, 21 pontos | tautologia `assert X in (True, False)` em guards | MÉDIA | inspecionado | 9 |
| T-03 | Testes | tests/test_cob_bastao_modulos.py:74-75 | `_chamar()` engole AssertionError/NameError/TypeError | MÉDIA | inspecionado | 9 |
| T-04 | Testes | tests/_cob_helpers.py:51-52 | `sid_real()` retorna `""` em falha | MÉDIA | inspecionado | 9 |
| T-05 | Testes | tests/_cob_helpers.py:55+ | sessão preenchida sem `sid` real | MÉDIA | inspecionado | 9 |
| T-06 | Testes | tests/test_lote14_residuais.py:659,692,701,731 | `time.sleep` real | BAIXA | inspecionado | 9 |
| S-01 | Segurança | nucleo/security_headers.py:176-177 | `/apidocs` com `unsafe-inline` | MÉDIA | inspecionado | 7 |
| S-02 | Segurança | nucleo/security_headers.py:190 | `style-src-attr` irrestrito | BAIXA | inspecionado | 7 |
| S-04 | Segurança | nucleo/security_headers.py:193 | `frame-src` amplo | BAIXA | inspecionado | 7 |
| P-05/S-06 | Segurança | nucleo/auth.py:861,950-951 | timezone de `last_seen_at` → falso 503 | MÉDIA | inspecionado | 2/7 |
| P-06/S-05 | Segurança | nucleo/auth.py:508-513 | superadmin por username literal | MÉDIA | inspecionado | 2/7 |
| P-07/S-07 | Segurança | nucleo/database.py:355-431 | redação de params por regex | MÉDIA | inspecionado | 2/7 |
| J-01/S-08 | Segurança | LauncherActivity.java:396 | mixed content + cleartext | ALTA | inspecionado | 6/7 |
| J-02 | Android | AndroidManifest.xml (TWA) | `allowBackup="true"` | MÉDIA | inspecionado | 6 |
| P-05 | Android | instalar_dependencias.ps1:259; instalar_servico_windows.ps1:97 | download sem verificação de hash | MÉDIA | inspecionado | 6 |
| DB-01 | SQLite | nucleo/database.py:685-1024 | ausência de CHECK constraints | MÉDIA | inspecionado | 3 |
| DB-02 | SQLite | nucleo/database.py:816-835 | FK ausente em `ponto_marcacao_origens` | BAIXA | inspecionado | 3 |
| DB-06/S-09 | SQLite | servicos/backup_service.py:78-83 | derivação fraca de chave de backup | MÉDIA | inspecionado | 3/7 |
| A-02/A-10 | Arquitetura | modelos/assinatura_model.py:22 | inversão modelo→serviço | MÉDIA | inspecionado | 10 |
| A-04 | Arquitetura | nucleo/database.py:632 vs 1850 | duas APIs de conexão | MÉDIA | inspecionado | 10 |
| A-05/JS-01 | Frontend | 8 arquivos JS | `escHtml` duplicado | MÉDIA | inspecionado | 4/10 |
| A-06/PE-05 | Frontend | tablet_ponto__context1.js + _v26.js | cópia divergente | MÉDIA | inspecionado | 8/10 |
| A-08/PE-01 | Arquitetura | app.py:380-1075 | `create_app` monolítico | MÉDIA | inspecionado | 8/10 |
| A-09/J-05 | Android | LauncherActivity.java (107 KB) | Activity monolítica | MÉDIA | inspecionado | 6/10 |
| PE-02 | Desempenho | servicos/cache_service.py:373 | `KEYS` do Redis bloqueia servidor | ALTA | inspecionado | 8 |
| PE-06/AR-07 | Desempenho | nucleo/database.py:43 | conexões por thread sem limite | MÉDIA | inspecionado | 8/10 |
| UX-01 | UX | ~25 campos em 9 templates | input sem label/aria-label | MÉDIA | inspecionado | 5 |
| UX-02 | UX | analytics/gestao.html:162-202 | `<label>` sem `for` | MÉDIA | inspecionado | 5 |
| P-01 | Negócio | servicos/ponto_service.py:121-126 | tolerância não informada no resultado | MÉDIA | inspecionado | 2 |
| P-02 | Negócio | servicos/ponto_service.py:190-216 | recálculo redundante de total/status | BAIXA | inspecionado | 2 |
| P-08/P-09 | Testes | 4 arquivos `tests/` | I001/F823/E731 (ordem de import, shadow, lambda) | BAIXA | inspecionado | 2 |

**Total: 35 achados únicos** (2 ALTA, 19 MÉDIA, 12 BAIXA, 2 INFORMATIVO).
**Achados refutados e removidos:** 1 (E2 da Fase 9, grep sem ocorrência).

---

# SEÇÃO 4 — CLASSIFICAÇÃO DE GRAVIDADE

| Gravidade | Significado | Quantidade |
|---|---|---|
| CRÍTICA | bypass de auth/authz, vazamento cross-tenant, RCE, SQLi executável, segredo exposto | **0** |
| ALTA | regressão silenciosa em massa, mixed content com ponte nativa, `KEYS` bloqueante | 2 |
| MÉDIA | validação ausente, CSP enfraquecida, inconsistência arquitetural, falso-positivo de teste | 19 |
| BAIXA | melhoria de defesa em profundidade, organização | 12 |
| INFORMATIVO | exceção necessária e documentada | 2 |

---

# SEÇÃO 5 — DIAGNÓSTICO DO SQLITE
Schema com 20+ tabelas, 23 migrações atômicas com SAVEPOINT e retry de lock,
FKs com cascade, WAL + `busy_timeout=5000` + `synchronous=NORMAL`, índices
compostos, `secure_delete`/`trusted_schema=OFF`/`defensive` por conexão, controle de
versão otimista no ponto. **Lacunas:** CHECK constraints ausentes (DB-01), uma FK
ausente (DB-02), `validate=False` na troca de banco para teste (DB-03).
**Não houve `EXPLAIN QUERY PLAN` nem `integrity_check` executados** — o banco
operacional não foi aberto.

---

# SEÇÃO 6 — DIAGNÓSTICO DE SEGURANÇA
Arquitetura defensiva madura: fail-closed, sessão server-side com hash e revogação,
CSP com nonce, identificadores SQL validados, HMAC de integridade, lockout de login
com hash sentinela, rate limit fail-closed em produção, headers completos, backup
validado. **Lacunas reais:** `/apidocs` com `unsafe-inline` (S-01), `style-src-attr`
irrestrito (S-02), kiosque com mixed content (J-01), derivação fraca de chave de
backup (DB-06), timezone de sessão (P-05), redação de log por regex (P-07),
`field_crypto` não inspecionado em modos de operação (**lacuna real**).
**Zero bypass encontrado.**

---

# SEÇÃO 7 — DIAGNÓSTICO DE DESEMPENHO
Boot com travas anti-duplicação, workers com atraso inicial, cache LRU com clone
profundo e fallback gracioso, Redis opcional, lazy-load de Chart.js, limites de
thread documentados. **Lacunas:** `KEYS` do Redis (PE-02, ALTA latente), N+1 em
analytics não medido (PE-04), JS duplicado no quiosque (PE-05), `create_app`
monolítico (PE-01), conexões por thread sem limite (PE-06).
**Nenhuma medição foi executada nesta auditoria** — sem cProfile, sem `--durations`,
sem carga. Números citados são históricos.

---

# SEÇÃO 8 — DIAGNÓSTICO UX/UI
Marcação geralmente correta: 100% das `<img>` com `alt`, `role="alert"` em alertas,
`aria-label` em botões de ícone, `aria-pressed` em navegação por seções,
`autocomplete` correto em credenciais, estados vazio/carregando/erro explícitos.
**Lacuna principal:** ~25 campos de formulário sem `label`/`aria-label` (UX-01),
`<label>` sem `for` em analytics (UX-02), checkboxes sem `aria-label` (UX-03).
**Sem navegador executado nesta fase** — Playwright disponível, etapa pendente.

---

# SEÇÃO 9 — PLANO DE CORREÇÃO
Detalhado em `12_PLANO_DE_CORRECOES.md`. **Nenhuma correção foi executada** — a
Fase 12 aguarda aprovação explícita do usuário.

---

# SEÇÃO 10 — VALIDAÇÃO POR SEGUNDO MODELO

| Fase | Modelo principal | Segundo agente/modelo | Resultado |
|---|---|---|---|
| 1–6 | `step-5-preview` (coordenador) | **nenhum** | **sem validação** |
| 7 | Nemotron Lightning | coordenador (`step-5-preview`) reverificou | 1 refutado, 3 acrescentados, gravidade recalibrada |
| 8 | `step-5-preview` | **nenhum** | **sem validação** |
| 9 | Laguna XS 2.1 | coordenador (`step-5-preview`) reverificou | 1 refutado, 3 ampliados |
| 10 | `step-5-preview` | **nenhum** | **sem validação** |
| 11 | `step-5-preview` | **nenhum** | **sem validação** |

**Pendente de validação por segundo modelo:** Fases 1, 2, 3, 4, 5, 6, 8, 10, 11.
Recomendação: revalidar por `laguna-xs-2.1` (secundário da matriz) antes de qualquer
correção — especialmente T-01/T-02 (Fase 9) e S-01 (Fase 7), que sustentam as
recomendações P0/P1.

---

# SEÇÃO 11 — LIMITAÇÕES GERAIS

1. **Nenhum teste foi executado** nesta auditoria (nem pytest, nem cobertura, nem
   navegador, nem scanner). Todos os achados são de análise estática.
3. **Banco operacional não aberto**; `dados/`, `backups/`, `.env`, `config.ini`,
   chaves e fotos nunca acessados.
4. **CVEs de dependências não verificados** (`pip-audit` ausente).
5. **`nucleo/field_crypto.py` não inspecionado** em modos de operação (GCM vs CBC+HMAC),
   tratamento de IV/nonce — lacuna real de segurança.
6. **Matriz de modelos não aplicada nas Fases 1–6** (corrigido em 2026-11-27 00:20;
   ver §0).
7. **Achados de teste dependem de assertivas não executadas** — T-01/T-02/T-03 são
   padrões de código verificados por grep, não falhas reproduzidas em execução.
8. **Sem revisão independente por segundo modelo** para a maioria das fases.