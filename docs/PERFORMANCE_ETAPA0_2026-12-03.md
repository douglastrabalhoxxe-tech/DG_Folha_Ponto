# Etapa 0 — Medição da suíte de testes (baseline atual)

Data: 2026-12-03. Trilha **B (performance de testes)** de
`docs/MULTIEMPRESA_TAREFAS_2026-12-03.md` (B-01..B-04).

**Escopo desta entrega: somente medir e diagnosticar. Nenhum teste, fixture,
guard ou arquivo de aplicação foi alterado.** Nenhum dado operacional lido;
nenhum serviço, firewall ou antivírus tocado.

- **Implementado:** instrumentação de medição (`perf_phase_plugin.py`,
  `parse_etapa0.py`) + este relatório, fora da árvore de aplicação.
- **Inspecionado:** `tests/conftest.py`, `tests/_sqlite_safety.py`,
  `nucleo/database.py` (`init_db`, `set_db_path_for_testing`, `_open_connection`),
  `app.py` (`_load_local_env`, `create_app`), `rotas/tablet_rotas.py` (SSE).
- **Testado:** 1 suíte completa determinística + 2 perfis cProfile (1 teste
  típico isolado; grupo de 3 testes). Resultados abaixo.

---

## 1. Ambiente determinístico (obrigatório para qualquer antes/depois)

A máquina tem um `.env` operacional na raiz. `app._load_local_env()`
(`app.py:63-86`) só define variáveis que estão `None`, e `tests/conftest.py`
**não** fixa `FOLHA_PONTO_TRUST_PROXY` / `FOLHA_PONTO_COOKIE_SECURE` /
`FOLHA_PONTO_FORCE_HTTPS` / `FOLHA_PONTO_FORCE_HSTS`.

Consequência comprovada: com `COOKIE_SECURE=auto` + `TRUST_PROXY=1`, o app usa
`PREFERRED_URL_SCHEME=https`, o `Flask.test_client()` passa a falar HTTPS e o
Flask-WTF exige `Referer` (`WTF_CSRF_SSL_STRICT`) → **POST de login 400 em
massa**. Já registrado em `docs/EVIDENCIAS_F4_TEST_PERFORMANCE_2026-12-01.md`
§3.1 e no `CHANGELOG.md` (2026-12-02, `test_r06_logout_csrf`).

| Rodada | Coletados | Resultado | Uso |
|---|---:|---|---|
| 16:30 (sem neutralização) | 3.523 | ~258 F + ~468 E em 33% | **descartada** (contaminada pelo `.env`) |
| 17:40 (determinística) | 3.523 | 3.499 passed / 23 failed / 1 skipped | **baseline B-01** |

A rodada contaminada foi encerrada (PIDs 3344/12788) e **não** é usada como
referência de tempo nem de aprovação.

Variáveis usadas na rodada válida (idem CI + F4):

```powershell
$env:FOLHA_PONTO_TRUST_PROXY="0"; $env:FOLHA_PONTO_COOKIE_SECURE="0"
$env:FOLHA_PONTO_FORCE_HTTPS="0"; $env:FOLHA_PONTO_FORCE_HSTS="0"
$env:FOLHA_PONTO_DISABLE_REDIS="1"
$env:FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD="<senha-admin-de-teste>"
$env:FOLHA_PONTO_AUDIT_KEY="test-audit-key-32-chars-minimum!!"
$env:FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP="1"
$env:FOLHA_PONTO_LOGIN_RATE="100000 per minute"
$env:FOLHA_PONTO_PORTAL_LOGIN_RATE="100000 per minute"
$env:FOLHA_PONTO_API_LOGIN_RATE="100000 per minute"
```

> `conftest.py` sobrescreve os limites de login para `1000 per minute`
> (comportamento já existente, preservado).

**Recomendação (não aplicada aqui):** fixar os 4 flags no `conftest.py` para
tornar a suíte imune ao `.env` sem depender do runner. Arquivo compartilhado —
fica para a Etapa 1, com teste próprio.

## 2. Resultado da rodada válida (B-01)

- Commit medido: **`0db0f40`** (`security/ajustes-s01-ci-bind-20261203`,
  contém S-01..S-03). Árvore sem alterações de código durante a medição.
- Início **17:40:50**, fim **20:07:27** → **2 h 26 min 37 s** de relógio.
- Pytest: **`3499 passed, 23 failed, 1 skipped in 8786.96s (2:26:26)`**.
- Windows 11, Python 3.14.3, pytest 9.2.0, `.venv` do projeto, 1 processo.
- Soma das durações por teste (JUnit): **8.768,533 s**.

| Métrica | Valor |
|---|---:|
| Testes coletados | 3.523 |
| Aprovados | 3.499 (99,32%) |
| Falhas | 23 |
| Pulados | 1 |
| Média | 2,489 s |
| Mediana | 0,547 s |
| p90 | 8,874 s |
| p95 | 9,143 s |
| p99 | 9,858 s |
| Máximo | 50,825 s |

### 2.1 Distribuição por duração

| Faixa (s) | Testes | Soma (s) | % do total |
|---|---:|---:|---:|
| 0–0,1 | 1.267 | 32,030 | 0,4% |
| 0,1–0,5 | 429 | 149,945 | 1,7% |
| 0,5–1 | 478 | 340,248 | 3,9% |
| 1–2 | 464 | 696,890 | 7,9% |
| 2–5 | 73 | 184,088 | 2,1% |
| **>5** | **812** | **7.365,332** | **84,0%** |

**A distribuição é bimodal**: metade dos testes custa <0,55 s, mas 812 testes
(23%) concentram 84% do tempo, quase todos na faixa de **~9 s**. O alvo não são
"os 16 testes mais lentos", e sim esse **custo fixo por teste**.

### 2.2 Fases

| Fase | Soma (s) | % |
|---|---:|---:|
| setup | 458,814 | 5,2% |
| call | 8.302,067 | 94,7% |
| teardown | 7,643 | 0,1% |

O custo está na fase `call` (criação de app/banco/login dentro do corpo do
teste), não nas fixtures — coerente com o padrão dos testes, que chamam
`set_db_path_for_testing` + `init_db` + `create_app` dentro de helpers locais.

### 2.3 Contadores por sessão

| Função | Chamadas |
|---|---:|
| `init_db` | **3.588** |
| `run_migrations` | 3.613 |
| `create_session` | 1.762 |
| `generate_password_hash` | **2.654** |
| `check_password_hash` | 893 |
| `create_app` | **604** |

### 2.4 Arquivos mais caros

| Arquivo | n | total (s) | média (s) |
|---|---:|---:|---:|
| `test_tablet_rotas_cobertura` | 88 | 804,9 | 9,15 |
| `test_api_v1_cadastros_cobertura` | 63 | 552,0 | 8,76 |
| `test_auth_rotas_cobertura` | 60 | 510,1 | 8,50 |
| `test_funcionarios_rotas_cobertura` | 61 | 428,6 | 7,03 |
| `test_config_rotas_cobertura` | 62 | 425,9 | 6,87 |
| `test_lote10_admin_portal` | 45 | 362,5 | 8,06 |
| `test_dashboard_rotas_cobertura` | 42 | 362,3 | 8,63 |
| `test_lote14_residuais` | 115 | 362,3 | 3,15 |
| `test_vales_rotas_cobertura` | 34 | 304,8 | 8,97 |
| `test_relatorios_cobertura_lote2` | 32 | 273,4 | 8,54 |

Os 10 primeiros somam **4.386,6 s (50% do total)** com 670 testes.

### 2.5 Testes mais lentos

| # | Teste | s |
|---:|---|---:|
| 1 | `test_cob_todas_views::test_todas_views_registradas` | 50,8 |
| 2 | `test_cob_todas_views::test_views_por_rota_do_mapa` | 40,9 |
| 3 | `test_cob_views_publicas_sessao::test_todas_rotas_publicas_com_sessao_real` | 19,4 |
| 4 | `test_cob_banco_horas_dashboard::test_expiracao_banco_horas` | 17,9 |
| 5 | `test_config_rotas_cobertura::test_configuracoes_admin_200_e_padrao_403` | 17,6 |
| 6 | `test_cob_cadastros_v1::test_banco_horas_ajustes` | 16,1 |
| 7 | `test_cob_analytics_rotas::test_todas_apis_analytics_get_sem_500` | 14,3 |
| 8 | `test_tablet_rotas_cobertura::test_eventos_sse_stream_com_evento` | 13,9 |
| 9 | `test_api_v1_payloads::test_todas_rotas_api_v1_post_sem_500` | 13,9 |
| 10 | `test_cov_a_demo_service::test_demo_legacy_meta_clear_cleanup_e_calendario` | 13,7 |

Lista completa (top 30 + top 20 por fase `call`) em
`AUDITORIA/evidencias/resultados_testes/perf_etapa0_20261203_tabela.md`.

## 3. cProfile — onde o tempo vai

Artefatos em `docs/EVIDENCIAS_PERFORMANCE_ETAPA0_2026-12-03/`
(`cprofile_tipico_*.txt`, `cprofile_grupo3_*.txt`).

### 3.1 Teste típico isolado

`test_tablet_rotas_cobertura.py::test_sync_ok_400_403` → **1 passed em 5,61 s**
(profile total 8,42 s incluindo import/pytest).

| Item | Medida |
|---|---|
| `_hashlib.scrypt` | 3 chamadas, **0,706 s → 0,235 s por hash** |
| `create_app` → Werkzeug `_compile_builder` | 1.024 chamadas, 1,045 s |
| import de módulos (`_io.open_code` + leitura + compile) | ~2 s (custo único por processo) |
| `init_db` → `executescript` | 2 × 0,087 s |
| `_LoggingConnection.execute` | 689 × 0,214 s |
| `_wmi.exec_query` (psutil/monitoring) | 2 × 0,087 s |

### 3.2 Grupo de 3 testes na mesma sessão

`test_sync_ok_400_403` + `test_biometria_quiosque_ok_e_400` +
`test_eventos_sse_stream_com_evento` → **3 passed em 15,94 s**.

| Item | Medida |
|---|---|
| `create_app` | 3 chamadas, **4,336 s → 1,445 s por app** |
| ↳ Flasgger `utils.py:976(wrapper)` | 1.530 chamadas, 3,459 s |
| ↳ Werkzeug `rules.py:698(compile)` | 1.536 chamadas, 3,271 s |
| `_hashlib.scrypt` | 8 × 0,251 = 2,009 s |
| `time.sleep` | 10 × 0,5 = **4,998 s — todos do SSE** (`rotas/tablet_rotas.py:1016(stream)`) |
| SSE `response.get_data` → gerador | 5,001 s dos 7,52 s do teste SSE |

**Não há `sleep` sistêmico**: os 5 s de espera vêm exclusivamente do teste de
SSE. Hipótese de vazamento de handlers de log também descartada (só existe
`logging.basicConfig` no import de `app.py`; nenhum `addHandler` em
`app/nucleo/servicos`).

### 3.3 Custo isolado × custo na suíte

| Teste | Sessão pequena | Suíte completa |
|---|---:|---:|
| `test_sync_ok_400_403` | 2,61 call + 2,18 setup | **11,07 s** |
| `test_biometria_quiosque_ok_e_400` | 2,86 call | **10,35 s** |

O mesmo teste custa **~2,5–3× mais** dentro da suíte longa. Evidência de
componente de I/O: o processo do pytest acumulou **2.614 s de CPU em ~8.600 s de
relógio (~30%)** — 70% do tempo fora de CPU (disco/AV/locks), e o diretório de
temporários chega a **3.517 pastas de teste**. Isso é o que as Etapas 1 (menos
arquivos de banco) e 4 (RAM disk/exclusão de AV) atacam. Não é possível separar
antivírus de disco sem alterar configuração do sistema, o que está fora do
escopo autorizado.

## 4. Decomposição estimada do tempo (B-01)

Custos unitários **medidos** (§3) × contadores **medidos** (§2.3). Os totais são
**estimativas**, não somas de profile global.

| Componente | Base | Estimativa (s) | % de 8.768 |
|---|---|---:|---:|
| `create_app` | 604 × 1,445 | ~873 | 10% |
| scrypt (gerar + verificar) | 3.547 × ~0,24 | ~851 | 10% |
| `init_db` (DDL + migrações + admin) | 3.588 × 0,010–0,727 | ~1.000–2.600 | 11–30% |
| SSE (`time.sleep` real) | por teste SSE | dezenas | <1% |
| Requests/SQL/Jinja/imports/WMI + I/O de disco e AV | restante | ~4.000+ | ~45% |

**Alavanca principal: eliminar trabalho repetido por teste** (banco + hash de
admin + app), não "acelerar" primitivas de segurança.

## 5. Comparação com o baseline de 2026-11-28

O baseline antigo (`baseline_junit.xml`) tem **3.120 testes / 3.361,6 s**; a
árvore atual tem **3.523** (+403 testes de 02–03/12). **Não são comparáveis
como antes/depois de otimização**: mudou o conjunto de testes e a máquina estava
em outra condição. Serve apenas como referência histórica.

| Métrica | 2026-11-28 | 2026-12-03 | Δ |
|---|---:|---:|---:|
| Testes | 3.120 | 3.523 | +403 |
| Tempo total (s) | 3.361,6 | 8.768,5 | +5.406,9 |
| Média (s) | 1,078 | 2,489 | +1,411 |
| Mediana (s) | 0,628 | 0,547 | −0,081 |
| p90 (s) | 2,486 | 8,874 | +6,388 |
| p99 (s) | 4,105 | 9,858 | +5,753 |
| Falhas | 13 | 23 | +10 |

**O "antes" oficial das Etapas 1–4 é a rodada B-01 deste documento** (mesma
árvore, mesma instrumentação, mesmo ambiente determinístico).

## 6. Falhas e pulos — divergência a resolver antes de otimizar

### 6.1 As 13 falhas do baseline antigo estão resolvidas

Todas as 13 (`test_cob_ponto_notif_jobs`, `test_cov_a_ponto_rotas_completo`,
4× `test_cov_a_tablet_data_migration`, `test_cov_a_tablet_rotas_errors`,
`test_lote15_lacunas_v24`, `test_lote16_v25_residual`, `test_lote9_residuais`,
`test_opencode_audit_config`, 2× `test_signature_migration_contracts`) **passam
agora**.

### 6.2 As 23 falhas atuais estão em 3 arquivos novos (02/12)

| Arquivo | Falhas | Sintomas |
|---|---:|---|
| `tests/test_gap_auth_20261202.py` | 13 | `BuildError` para endpoints `login`/`funcionario_app_login`, `jinja2 UndefinedError: 'csrf_token' is undefined`, `assert 401 == 403`, `assert 401 == 302` |
| `tests/test_gap_auth_final2_20261202.py` | 4 | `sqlite3.OperationalError: table usuarios has no column named password_hash`, `TypeError: 'Response' object is not subscriptable` |
| `tests/test_gap_jobs_service_20261202.py` | 6 | `assert False`, `RuntimeError: drain boom`, `'C' object has no attribute 'fetchone'`, `assert True is False` |

São arquivos criados em 02/12, portanto **não existiam no baseline de 28/11** e
não foram afetados por esta medição. Os sintomas indicam problemas de cenário
(schema/coluna inexistente, endpoint fora do mapa, template sem contexto,
doubles incompletos) — precisam de investigação própria, não de "afrouxar".

**Isto é uma divergência em relação ao esperado (13 falhas) e está sendo
relatada antes de qualquer otimização.** O aceite das Etapas 1–4 exige comparar
o mesmo conjunto de aprovados; com 23 falhas, o critério passa a ser
"**3.499 aprovados e as mesmas 23 falhas, sem nenhuma falha nova**" até que
esses arquivos sejam corrigidos em tarefa separada.

### 6.1.1 Pulo legítimo

`test_signature_migration_contracts::test_origem_orfa_redirecionada_por_symlink_e_recusada[before_activate]`
→ `Symlink creation requires admin privileges on Windows`. Pulado pelo próprio
teste por limitação de plataforma; **não foi adicionado nem removido** nesta
etapa.

## 7. Oportunidades rankeadas (entrada das Etapas 1–4)

| # | Ação | Base medida | Ganho esperado | Risco |
|---|---|---|---|---|
| 1 | **Banco-modelo por sessão + `sqlite3.backup()` por teste** (Etapa 1) | 3.588 `init_db`; fresco 0,727 s vs inicializado 0,010 s; cópia 2,7 ms | elimina DDL+migrações+**hash scrypt do admin** por teste → ~1,5–2,5 ks | exige prova de equivalência de schema e isolamento |
| 2 | **`pytest-xdist`** (Etapa 2) | 1 processo, ~30% CPU | ÷3–÷5 no relógio | isolamento de temp/DB/coverage por worker |
| 3 | **Reuso de app / relógio virtual no SSE** (Etapa 3) | 604 apps × 1,445 s; SSE 13,9 s (5 s de `sleep`) | ~600–800 s + ~11 s por teste SSE | reuso só onde não há mutação de config |
| 4 | **RAM disk / exclusão de AV documentada** (Etapa 4) | ~70% do tempo fora de CPU; 3.517 pastas temporárias | reduz o multiplicador 2,5–3× de §3.3 | sem automatizar AV; opt-in por env |

Meta de referência (<10 min) só é realista combinando 1 + 2 (+4): o custo
fixo por teste precisa cair antes da paralelização.

## 8. Como reproduzir

```powershell
$P = "docs\EVIDENCIAS_PERFORMANCE_ETAPA0_2026-12-03"
$env:PYTHONPATH = (Resolve-Path $P)
$env:PERF_REPORT = "$env:TEMP\perf\fases.json"
# ... variáveis determinísticas da seção 1 ...
.venv\Scripts\python.exe -m pytest -q -p perf_phase_plugin `
  --durations=50 --junitxml="$env:TEMP\perf\junit.xml" -p no:cacheprovider

.venv\Scripts\python.exe $P\parse_etapa0.py `
  --junit "$env:TEMP\perf\junit.xml" --fases "$env:TEMP\perf\fases.json" `
  --baseline AUDITORIA\evidencias\resultados_testes\baseline_junit.summary.json `
  --out "$env:TEMP\perf\tabela.md"

# cProfile de teste típico
.venv\Scripts\python.exe -m cProfile -o "$env:TEMP\perf\tipico.prof" -m pytest -q `
  -p no:cacheprovider "tests/test_tablet_rotas_cobertura.py::test_sync_ok_400_403"
```

Artefatos brutos: `AUDITORIA/evidencias/resultados_testes/`
`perf_etapa0_20261203_junit.xml`, `perf_etapa0_20261203_fases.json`,
`perf_etapa0_20261203_tabela.md`.

## 9. Ressalvas

- Métricas de uma única máquina Windows, com `.env` operacional presente
  (neutralizado por variáveis de ambiente, **não** por edição de arquivo).
- Nenhuma cobertura foi medida nesta etapa (sem `--cov`): o objetivo era tempo.
  As Etapas 1–4 devem medir cobertura combinada igual ou maior.
- `docs/coverage.json` **não** foi alterado.
- Estimativas da seção 4 não substituem a medição por função da Etapa 1.
- Nenhum serviço, banco operacional, backup, antivírus, firewall ou credencial
  foi lido/alterado; `.env` não foi aberto.
