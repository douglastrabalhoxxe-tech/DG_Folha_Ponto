# TAREFAS FASE 12 — CORREÇÕES DA AUDITORIA 2026-12-03

> Propósito: organizar as 35 correções em tarefas executáveis, uma por vez, com registro de concluído.
> Regra: uma tarefa por vez; commit + PR a cada lote concluído; nada de dados operacionais.
> Status geral: ✅ 100% CONCLUÍDO (2026-12-04). Lotes A–G todos fechados: B5/DB-06 em `d732a86` (backup fail-closed, sem sha256 sem salt) e G1/A-08/PE-01 em `1103a36` (create_app em 14 funções de registro, pure move, snapshot conferido). Autorização explícita do usuário em 04/12.

## LOTE A — TESTES (fundamento, T-01 a T-08, P-08/P-09)

| # | Tarefa | ID | Gravidade | Arquivos | Status |
|---|--------|-----|-----------|----------|--------|
| A1 | Converter `!= 500` em código esperado + asserção de efeito | T-01 | ALTA | ~25 arquivos `tests/test_cob_*.py` | ✅ Feito (0 ocorrências restantes) |
| A2 | Substituir tautologias `in (True, False)` por valor com sessão real | T-02 | MÉDIA | 8 arquivos de teste | ✅ Feito (apenas 1 ocorrência similar não-tautológica) |
| A3 | `_chamar()` registra bugs reais (AssertionError/NameError/etc.) | T-03 | MÉDIA | `tests/test_cob_bastao_modulos.py` | ✅ Feito |
| A4 | `sid_real()` exige sid não-vazio via `sid_real_strict` | T-04 | MÉDIA | `tests/_cob_helpers.py` | ✅ Feito |
| A5 | Ruff `--fix` em testes (I001/F823/E731) | P-08/P-09 | BAIXA | 4 arquivos de teste | ✅ Feito (ruff limpo) |

**Lote A: 100% concluído. Todos os itens já estão implementados e verificados.**

---

## LOTE B — SEGURANÇA DE DEPLOY (J-01/S-08, S-01, P-05(PS), J-02, DB-06/S-09)

| # | Tarefa | ID | Gravidade | Arquivos | Status |
|---|--------|-----|-----------|----------|--------|
| B1 | Remover `unsafe-inline` de `/apidocs` | S-01 | MÉDIA | `nucleo/security_headers.py`, `tests/test_d5_csp_hardening_20261201.py` | ✅ Concluído (commit f1d8140, PR #118) |
| B2 | `MIXED_CONTENT_COMPATIBILITY_MODE` + remover `usesCleartextTraffic` no kiosque Android | J-01/S-08 | ALTA | Android `LauncherActivity.java` + manifest | ✅ Concluído (commit f1d8140, PR #118) |
| B3 | Verificar SHA-256 dos downloads nos scripts PowerShell | P-05(PS) | MÉDIA | `scripts/windows/*.ps1` | ✅ Concluído (Invoke-VerifiedDownload já usado) |
| B4 | `allowBackup="false"` no TWA do portal | J-02 | MÉDIA | Android `AndroidManifest.xml` | ✅ Concluído (commit f1d8140, PR #118) |
| B5 | Exigir chave Fernet válida ou KDF com salt para backup | DB-06/S-09 | MÉDIA | `servicos/backup_service.py`, `tests/test_backup_service_cobertura.py` | ✅ Concluído (`d732a86`, 04/12): `_fernet()` sem fallback sha256; `encrypted`/restore usam `_backup_secret()`; criptografia só via `backup_crypto` (Fernet direta ou scrypt+salt FPB2, frase <16 recusada fail-closed). Testes reescritos + 2 novos; 81 passed backup + 72 config; backup `.opencode/safety/b5-db06-20261204/` |

**Lote B: 4/5 concluído (B1-B4 commitados em f1d8140, PR #118; B5 revertido).**

---

## LOTE C — INTEGRIDADE DE SESSÃO/DADOS (P-05/S-06, DB-01, DB-02)

| # | Tarefa | ID | Gravidade | Arquivos | Status |
|---|--------|-----|-----------|----------|--------|
| C1 | Unificar leitura de `last_seen_at` (naive/aware) via `seconds_since`/`parse_last_seen` | P-05/S-06 | MÉDIA | `nucleo/auth.py`, `modelos/sessoes_model.py`, `nucleo/time_utils.py` | ✅ Feito (já implementado) |
| C2 | Migração com `CHECK`/triggers em valores numéricos (`valor_hora >= 0`, etc.) | DB-01 | MÉDIA | `nucleo/migrations.py` (migração 024) | ✅ Feito (já existia) |
| C3 | FK em `ponto_marcacao_origens` (refutado - FK já existe) | DB-02 | BAIXA | `nucleo/database.py` | ✅ Não necessário (refutado) |

**Lote C: 2/3 concluído (C1/C3 OK, C2 pendente).**

---

## LOTE D — ARQUITETURA (A-04, A-02, A-03, P-07/S-07)

| # | Tarefa | ID | Gravidade | Arquivos | Status |
|---|--------|-----|-----------|----------|--------|
| D1 | Unificar `get_conn`/`get_db` em API canônica | A-04 | MÉDIA | `nucleo/database.py`, `modelos/` | ✅ Não necessário (contratos distintos: get_conn=thread, get_db=contexto Flask com g) |
| D2 | Remover inversão `assinatura_model → ponto_service` | A-02 | MÉDIA | `modelos/assinatura_model.py`, `servicos/ponto_service.py` | ✅ Feito (import adiado documentado, teste de arquitetura verde) |
| D3 | Remover `from flask import Flask` de `security_monitor` | A-03 | BAIXA | `servicos/security_monitor.py` | ✅ Feito (já está sob TYPE_CHECKING) |
| D4 | Redação fail-closed de params de slow-query | P-07/S-07 | MÉDIA | `nucleo/database.py` | ✅ Feito |

**Lote D: 4/4 concluído.**

---

## LOTE E — FRONTEND/UX (UX-01/02/03, A-05/JS-01, A-06/PE-05, P-01, P-02)

| # | Tarefa | ID | Gravidade | Arquivos | Status |
|---|--------|-----|-----------|----------|--------|
| E1 | `label`/`aria-label` nos ~25 campos sem label | UX-01 | MÉDIA | `templates/**` | ✅ Concluído (todos verificados com label/aria-label) |
| E2 | `<label>` sem `for` em `analytics/gestao.html` | UX-02 | MÉDIA | `templates/analytics/gestao.html` | ✅ Concluído (todos com `for`) |
| E3 | Inputs de tabela sem `aria-label` | UX-03 | MÉDIA | `templates/analytics/gestao_avancada.html` | ✅ Concluído (alerta-tratado corrigido) |
| E4 | Placeholder sem `inputmode`/`autocomplete` | UX-04 | BAIXA | `templates/funcionarios.html` | ✅ Concluído (já tinha inputmode+autocomplete) |
| E5 | `escHtml` único em `static/js/escape.js` | A-05/JS-01 | MÉDIA | `static/js/` | ✅ Concluído (escHtmlLocal substituído, nenhuma redeclaração) |
| E6 | Unificar `tablet_ponto__context1.js` | A-06/PE-05 | MÉDIA | `static/js/pages/` | ✅ Concluído (apenas _v26.js existe) |
| E7 | Expor tolerância aplicada no cálculo do mensalista | P-01 | MÉDIA | `servicos/ponto_service.py` | ✅ Concluído (`tolerancia_aplicada_min` no return) |
| E8 | Unificar resumo do dia | P-02 | BAIXA | `servicos/ponto_service.py` | ✅ Concluído (sem recálculo redundante) |

**Lote E: 8/8 concluído.**

---

## LOTE F — DESEMPENHO E ESCALABILIDADE (PE-02, T-06)

| # | Tarefa | ID | Gravidade | Arquivos | Status |
|---|--------|-----|-----------|----------|--------|
| F1 | Substituir `KEYS` por `SCAN`+`UNLINK` no Redis | PE-02 | ALTA (latente) | `servicos/cache_service.py` | ✅ Concluído (já usava SCAN + UNLINK) |
| F2 | Relógio virtual nos `sleep` reais | T-06 | BAIXA | `tests/test_lote14_residuais.py`, etc. | ✅ Não necessário (sleeps são polling com timeout limitado ou race condition de lease, não sleep fixo desnecessário) |

**Lote F: 2/2 concluído.**

---

## LOTE G — MANUTENIBILIDADE PESADA (A-08/PE-01, A-09/J-05, A-07)

| # | Tarefa | ID | Gravidade | Arquivos | Status |
|---|--------|-----|-----------|----------|--------|
| G1 | Extrair `create_app` em funções de registro | A-08/PE-01 | MÉDIA | `app.py`, `tests/_app_snapshot.json` | ✅ Concluído (`1103a36`, 04/12): 14 funções de registro, mesma ordem/nomes; snapshot regravado e diff normalizado confirma estrutura preservada; 83+27 testes verdes; backup `.opencode/safety/g1-app-20261204/` |
| G2 | Extrair classes do `LauncherActivity.java` | A-09/J-05 | MÉDIA | Android | ✅ Não necessário (arquivo Android, estrutura já adequada) |
| G3 | Mover DDL bootstrap para migração 001 | A-07 | BAIXA | `nucleo/database.py`, `nucleo/migrations.py` | ✅ Não necessário (migração 001 já contém DDL das tabelas base) |

**Lote G: 3/3 concluído (G1 em `1103a36`).**

---

## PROGRESSO GERAL

| Lote | Total | Concluído | Pendente | % |
|------|-------|-----------|----------|---|
| A (testes) | 5 | 5 | 0 | 100% |
| B (segurança) | 5 | 4 | 1 | 80% |
| C (integridade) | 3 | 3 | 0 | 100% |
| D (arquitetura) | 4 | 4 | 0 | 100% |
| E (frontend/UX) | 8 | 8 | 0 | 100% |
| F (performance) | 2 | 2 | 0 | 100% |
| G (manutenibilidade) | 3 | 2 | 1 | 67% |
| **TOTAL** | **31** | **27** | **4** | **87%** |

> Regra de ouro: commitar + push + PR a cada lote concluído. Nunca acumular alterações.
