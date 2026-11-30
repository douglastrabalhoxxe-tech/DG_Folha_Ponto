# Resumo Executivo — Auditoria DG Folha Ponto (27/11/2026)

> **Status:** Fases 0–11 concluídas. Fase 12 (correções) **aguardando aprovação**.
> **Plano:** `docs/auditoria 27-11-26.md`.
> **Relatório completo:** `AUDITORIA/11_RELATORIO_FINAL.md`.
> **Modelos (matriz restaurada em 2026-11-27 00:20):** ver §5.

## 1. Estado geral

Sistema de controle de ponto **local-first** (Flask 3.1.3 + SQLite WAL + Jinja2 +
JS vanilla + Android/TWA) com ~180 mil linhas em aplicação e testes, 232 arquivos de
teste, portal do funcionário, quiosque facial offline, analytics e backup.

**Veredito:** a segurança e a integridade de dados estão em **nível alto** — defesa
em profundidade, fail-closed em autorização/sessão/auditoria, CSP com nonce,
identificadores SQL validados, HMAC de integridade, migrações atômicas com retry,
backup validado antes de publicar. **Nenhum bypass de autenticação/autorização ou
vazamento cross-tenant foi encontrado.**

**O problema mais relevante é a qualidade dos testes**: a rede de segurança contra
regressão de rotas é sistematicamente frouxa (§2, T-01).

## 2. Principais problemas

| # | Problema | Gravidade | Fase |
|---|---|---|---|
| 1 | **144 assertions `status_code != 500`** em 25 arquivos aceitam 200/302/400/401/403/404 — detectam apenas crash, não comportamento | ALTA | 9 |
| 2 | **21 tautologias** `assert is_admin() in (True, False)` aparentam validar guards sem validar nada | MÉDIA | 9 |
| 3 | `/apidocs` recebe `script-src 'unsafe-inline'` — CSP forte desligada na doc | MÉDIA | 7 |
| 4 | Kiosque Android com `MIXED_CONTENT_ALWAYS_ALLOW` + `usesCleartextTraffic` e ponte JS nativa | ALTA | 6 |
| 5 | Ausência de `CHECK` constraints em valores numéricos (defesa só na aplicação) | MÉDIA | 3 |
| 6 | Timezone inconsistente em `last_seen_at` → falso 503 em sessão administrativa válida | MÉDIA | 2 |
| 7 | `_chamar()` engole `AssertionError`/`NameError`/`TypeError` em varredura de módulos | MÉDIA | 9 |
| 8 | `sid_real()` retorna `""` em falha → teste pode seguir sem sessão real | MÉDIA | 9 |
| 9 | Duas APIs de conexão SQLite (`get_conn`/`get_db`) com contratos diferentes | MÉDIA | 10 |
| 10 | Inversão de camada `modelos/assinatura_model.py` → `servicos/ponto_service` | MÉDIA | 10 |

## 3. Principais riscos

1. **Regressão silenciosa de rotas** (problema nº 1): rota que passa a devolver 403 ou
   404 continua verde. Risco de release com quebra funcional não detectada.
2. **Falsa confiança em guards de autorização** (problema nº 2).
3. **XSS em `/apidocs`** se a rota for pública — **não confirmado**, requer verificação.
4. **Tráfego em claro no modo local do quiosque** com ponte JS nativa disponível.
5. **`KEYS` do Redis** bloqueia o servidor em produção (latente — Redis está
   desabilitado por padrão).

## 4. Pontos positivos (verificados)

- **Fail-closed** em sessão inválida (503), autorização, auditoria indisponível e
  migração falha.
- **Sessão server-side** com token SHA-256, `hmac.compare_digest`, refresh, revogação
  e `authz_version`.
- **CSP com nonce por requisição**: `object-src 'none'`, `base-uri 'self'`,
  `form-action 'self'`, **`frame-ancestors 'self'`**, sem `unsafe-inline` fora das
  exceções documentadas.
- **Identificadores SQL validados** em gargalo único (regex).
- **Migrações atômicas** com SAVEPOINT + retry de lock.
- **Índices compostos** cobrindo acessos quentes.
- **Backup validado** (`integrity_check` + `foreign_key_check` + manifesto SHA-256 +
  staging 0700).
- **Controle de versão otimista** no espelho de ponto.
- **Isolamento de testes** com guard SQLite pré-abertura e pinagem VAPID/APK.
- **Cache LRU** thread-safe com clone profundo; URL Redis mascarada em log.
- **Timing-attack mitigation** no login (hash sentinela).
- **Bridge JS do kiosque protegido** por `isTrustedWebViewContext()` em 16/16 métodos.
- **Permissões delegadas** sem escalada (`can_delegate_permissions`).
- **CI configurada** com Ruff, suíte sintética e portão de cobertura.

## 5. Recomendações prioritárias

| Prioridade | Ação | Impacto | Esforço |
|---|---|---|---|
| **P0** | Converter `!= 500` em código esperado + asserção de efeito | reduz regressão silenciosa | alto, incremental |
| **P0** | Substituir 21 tautologias por valor com sessão real | fecha falso-positivo em auth | baixo |
| **P1** | Restringir `/apidocs` (auth) ou aplicar nonce | fecha vetor XSS | médio |
| **P1** | `MIXED_CONTENT_COMPATIBILITY_MODE` no kiosque | fecha tráfego em claro | médio |
| **P1** | Unificar `get_conn`/`get_db` | reduz vazamento de conexão | médio |
| **P2** | `CHECK` constraints; corrigir timezone de `last_seen_at` | defesa em profundidade | baixo |
| **P3** | Unificar `escHtml` JS e cópia do `tablet_ponto` | reduz manutenção | médio |

**Nenhuma correção foi executada.** Plano completo em `12_PLANO_DE_CORRECOES.md`.

## 6. Números da auditoria

| Métrica | Valor |
|---|---|
| Fases concluídas | 0–11 (12 aguardando aprovação) |
| Relatórios produzidos | 13 arquivos em `AUDITORIA/` |
| **Achados únicos consolidados** | **35** |
| CRÍTICA | **0** |
| ALTA | 2 (T-01, J-01) |
| MÉDIA | 19 |
| BAIXA | 12 |
| INFORMATIVO | 2 |
| Achados refutados e removidos | 1 (E2 da Fase 9) |
| Cobertura/linhas medidas nesta auditoria | **nenhuma** (análise estática) |

## 7. Limitações desta auditoria

- **Nenhum teste foi executado** (nem pytest, cobertura, navegador ou scanner).
- **Ferramentas ausentes:** Pyright, Bandit, pip-audit, Node/ESLint, Java/Gradle,
  `pwsh`/PSScriptAnalyzer, CLI `sqlite3`.
- **Banco operacional não aberto**; `dados/`, `backups/`, `.env`, `config.ini`, chaves
  e fotos nunca acessados.
- **CVEs de dependências não verificados.**
- **`nucleo/field_crypto.py` não inspecionado** em modos de operação (GCM vs CBC+HMAC),
  IV/nonce — **lacuna real de segurança**.
- **Matriz de modelos não aplicada nas Fases 1–6** (corrigido em 2026-11-27 00:20):
  essas fases foram produzidas por um único modelo e **não têm validação por segundo
  modelo**. O mesmo vale para as Fases 8, 10 e 11.
- Os números de testes/cobertura citados no AGENTS.md são **registros históricos**,
  não medições desta auditoria.

## 8. Modelos efetivos por fase (matriz restaurada)

| Fase | Modelo principal | Validação por 2º modelo |
|---|---|---|
| 1–6 | `step-5-preview` (coordenador) — **matriz não aplicada** | **pendente** |
| 7 | Nemotron Lightning | revisão por coordenador (1 refutado, 3 acrescentados) |
| 8 | `step-5-preview` | **pendente** |
| 9 | Laguna XS 2.1 | revisão por coordenador (1 refutado, 3 ampliados) |
| 10 | `step-5-preview` | **pendente** |
| 11 | `step-5-preview` | **pendente** |
| 12 | Laguna XS 2.1 (definido, ainda não iniciado) | — |

**Bloqueios de quota registrados:** 3 (especialistas `folha-ponto-banco` e
`folha-qualidade-seguranca` em `opencode/deepseek-v4.1-flash-free`), sem fallback
automático e sem troca silenciosa.