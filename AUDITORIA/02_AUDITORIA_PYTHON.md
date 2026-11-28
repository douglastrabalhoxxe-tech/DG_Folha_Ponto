# 02 — Auditoria Python

> **Status:** iniciada (Fase 2).  
> **Skills:** `audit-python`, `code-review`, `flask-security-audit`.  
> **Modelo:** `opencode/deepseek-v4.1-flash-free#high`.  
> **Validação:** segunda leitura independente (especialista somente-leitura).  

## 1. Escopo e metodologia
- Revisão de `app.py` (1474 linhas), `nucleo/` (30 files), `modelos/` (17 files), `servicos/` (57 files), `rotas/` (22 files), `tests/` (233 files)
- Ruff check, `compileall`, leitura dirigida e reprodução sintética quando segura
- Pyright/Bandit ausentes — limitação registrada

## 2. Ruff check — Resultados iniciais

**Erros encontrados (5):**

| ID | Gravidade | Arquivo:linha | Descrição | Status |
|---|---|---|---|---|
| I001 | BAIXA | tests/test_cob_ponto_notif_jobs.py:3 | Imports desordenados | em execução |
| F823 | MÉDIA | tests/test_cob_ponto_notif_jobs.py:124 | `datetime` referenciado antes da atribuição (import não ordenado) | em execução |
| I001 | BAIXA | tests/test_cov_a_funcionarios_portal_completo.py:3 | Imports desordenados | em execução |
| I001 | BAIXA | tests/test_cov_a_ponto_rotas_completo.py:3 | Imports desordenados | em execução |
| E731 | BAIXA | tests/test_tablet_crypto_fault_contracts.py:110 | Lambda expression vs def | em execução |

**Observação:** Todos os achados estão em arquivos de teste, não em código de produção.

## 3. Qualidade do código
### 3.1 Imports organizacionais
- `app.py`: imports organizados por padrão (stdlib → third-party → local)
- `servicos/`: maioria com imports limpos
- `modelos/`: dependências claras de `sqlite3` e `dataclasses`

### 3.2 Complexidade de funções
Funções potencialmente complexas (necessitam de análise):
- `app.py:create_app()` (linha 380) — 700+ linhas, múltiplos responsabilidades (factory, middleware, workers, CSRF, métricas, Swagger)
- `servicos/tablet_piloto_service.py` — funções de validação ECDSA P-256, nonce, GPS
- `servicos/ponto_service.py` — cálculos de folha, regras de ponto

## 4. Bugs e estabilidade (preliminares)
### 4.1 Tratamento de exceções
- `app.py:566-567`: `except Exception` em inicialização Prometheus captura e continua
- `app.py:671`: `except Exception` em job de analytics é intencional (degradação segura) — comentado como `# pragma: no cover`
- `servicos/ponto_service.py`: exceções de validação lançam `ValueError`/`SecurityError`

### 4.2 Recursos não fechados
- `app.py:1050-1052`: conexão SQLite usada com context manager (`with get_conn() as conn:`)
- `servicos/tablet_piloto_db.py`: verificar se conexões são fechadas em todos os caminhos

## 5. Segurança (verificado por leitura)
### 5.1 Validação de entrada
- `app.py:316-338`: resolução de secret com fallback seguro
- `app.py:341-364`: resolução de cookie secure com modo auto-adaptativo

### 5.2 Autenticação
- `nucleo/auth.py`: `has_permission()`, `permission_required()`
- `modelos/sessoes_model.py`: session persistence, CSRF, Bearer tokens
- `app.py:738-783`: autorização de documentação para non-admin

### 5.3 WebSockets/SSE
- `servicos/telemetry_service.py`: verificar se SSE está protegido contra abuso
- `app.py:536-568`: métricas Prometheus requerem permissão `system.metrics`

## 6. Desempenho (preliminar)
### 6.1 Boot
- `app.py:380-640`: inicialização do Flask, database, tablet DB, demo data
- `servicos/jobs_service.py:664-682`: enfileiramento de analytics no boot

### 6.2 Consultas SQL
- Usam `sqlite3.Row` e consultas parametrizadas
- Verificar se `EXPLAIN QUERY PLAN` identifica full scans

## 7. Achados (detalhados)

### ACHADO-001: Lambda em teste (não de aplicação)
- **Arquivo:** `tests/test_tablet_crypto_fault_contracts.py:110`
- **Descrição:** Uso de `lambda` para normalização de blob CRLF
- **Impacto:** Baixo (teste); não afeta produção
- **Recomendação:** Não priorizar; pode ser corrigido em refatoração de testes
- **Status:** inspecionado

### ACHADO-002: Imports não ordenados (testes)
- **Arquivo:** `tests/*.py` (3 arquivos)
- **Descrição:** `isort` / Ruff I001 - imports stdlib/local não ordenados
- **Impacto:** Baixo (apenas legibilidade, não afeta execução)
- **Recomendação:** Executar `ruff check --fix` no diretório tests/ ou `isort` fixo
- **Status:** inspecionado

### ACHADO-003: Shadow/overwrite de `datetime`
- **Arquivo:** `tests/test_cob_ponto_notif_jobs.py:124`
- **Descrição:** `import datetime` aparece após usar `datetime.now()`
- **Impacto:** Baixo (bug de teste); produção usa `from datetime import datetime`
- **Recomendação:** Corrigir import; não é defeito de aplicação
- **Status:** inspecionado

## 8. Limitações
- **Pyright ausente**: tipagem estática limitada; revisão manual + Ruff
- **Bandit ausente**: SAST Python limitado; revisão manual + `audit-security`
- **pip-audit ausente**: vulnerabilidades de dependências medidas por `pip check`
- **Ferramentas de profiling**: cProfile e `--durations` disponíveis para medição posterior

## 9. Evidências
- Output Ruff salvo em `AUDITORIA/evidencias/resultados_testes/`
- Arquivos de código lidos para verificação de padrões
- Linhas/métricas contadas via `wc -l`

---

**Próximos passos:** 
- Executar recortes de testes em `servicos/ponto_service.py` e `servicos/tablet_piloto_service.py`
- Validar consultas SQL com `EXPLAIN QUERY PLAN` (via `audit-sqlite`)
- Continuar auditoria de segurança Flask (`flask-security-audit`)