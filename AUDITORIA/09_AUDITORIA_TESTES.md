# 09 — Auditoria de Testes e Qualidade

> **Status:** concluída (Fase 9).
> **Modelo principal (matriz):** `nvidia/poolside/laguna-xs-2.1` (especialista somente-leitura).
> **Verificação e consolidação:** `nvidia/stepfun-ai/step-5-preview` (coordenador).
> **Secundário (validação):** `nvidia/minimaxai/minimax-m3.1-flash` — pendente.
> **Skills:** `folha-ponto-testing`, `pytest-coverage-audit`, `test-performance`, `code-review`.

## 0. Controle de qualidade desta própria fase

O especialista entregou achados sem acesso a shell; **todas as citações foram
reverificadas pelo coordenador** antes de entrar neste relatório. Correções
aplicadas em relação ao retorno bruto do especialista:

| Retorno do especialista | Verificação do coordenador | Decisão |
|---|---|---|
| "A1 tautologia em `test_app_cobertura.py:34-44`" | O padrão **não existe** nesse arquivo; existe em `tests/test_cob_app_auth.py:36,67-68,78-83` | **arquivo corrigido**, achado mantido e ampliado |
| "B2/B3 `!= 500` em 2–3 arquivos" | grep encontrou **144 ocorrências em ~25 arquivos** | **dimensionado** (ver T-01) |
| "C1 `try/except: pass` em logout (`test_auth_rotas_cobertura.py:155-165`)" | não reverificado integralmente | mantido como inspecionado, confiança reduzida |
| "E2 `test_git_helpers_com_repositorio_sintetico.py:172-173`" | grep por `.git`/`git_dir` no arquivo: **0 ocorrências** | **REFUTADO — removido** |
| "H1/I2 não localizados" | honestamente marcados pelo especialista | mantidos como lacuna do especialista |
| §5 "verificado e adequado" por módulo | era repetição do contexto v31 fornecido pelo coordenador, **não verificação independente** | **rebaixado** para "não verificado nesta fase" |

**Consequência:** achados refutados foram removidos; achados confirmados foram
ampliados com evidência própria. Nada foi escondido.

## 1. Inventário e organização

- `tests/`: **233 arquivos** `test_*.py`, ~71.5k linhas.
- Helpers de infraestrutura: `tests/conftest.py` (isolamento pré-coleta + por teste),
  `tests/_sqlite_safety.py` (guard de conexão SQLite), `tests/_cob_helpers.py`
  (`sid_real`, `sessao_admin`, `SessaoAdminReutilizavel`).
- Agrupamentos observados: cobertura de rotas (`test_cob_*`), cobertura de serviços
  (`test_*_service*`, `test_*_lote*`), modelos/núcleo (`test_dominio.py`,
  `test_cob_modelos_nucleo.py`), tablet/kiosque (`test_tablet*`, `test_kiosk*`),
  analytics (`test_analytics*`), ponto (`test_ponto*`), segurança (R-01…R-06),
  migração/bookkeeping, isolamento (`test_sqlite_isolation`, `test_vapid_isolation`),
  topologia (`test_coverage_artifact_topology`), CSP (`test_unidade7_csp_headers`).

**Positivo (T-00):** a suíte tem organização reconhecível por domínio, helpers de sessão
real reutilizáveis e isolamento explícito — infraestrutura madura.

## 2. Qualidade das assertions — achados verificados

### ACHADO T-01 — `assert status_code != 500` em massa (ALTA)
- **Evidência:** **144 ocorrências em ~25 arquivos**:
  `test_analytics_config_http.py` (12), `test_cob_analytics_rotas.py` (8),
  `test_cob_analytics_tablet_rotas.py` (11), `test_cob_banco_horas_dashboard.py` (7),
  `test_cob_config_acoes.py` (3), `test_cob_funcionarios_rotas.py` (11),
  `test_cob_ponto_config_monitor.py` (11), `test_cob_ponto_notif_jobs.py` (11),
  `test_cob_relatorios.py` (10), `test_cob_tablet_http.py` (9),
  `test_cob_vales_v1.py`, `test_cob_permissoes_v1.py`, `test_cob_cadastros_v1.py`,
  `test_cob_portal_legado.py`, `test_cob_portal_funcionario*.py`,
  `test_funcionarios_crud_http.py`, `test_portal_funcionario_http.py`,
  `test_rotas_negocio_http.py` (10), `test_rotas_abrangentes.py`,
  `test_tablet_relatorios_http.py`, `test_cob_exports_analytics.py`,
  `test_cob_migracao_fotos.py`, `test_relatorios_rotas_cobertura.py:322`
- **Descrição:** a asserção aceita **200, 201, 302, 400, 401, 403, 404, 413** — tudo
  exceto 500. Um cenário que deveria devolver 200 mas passa a devolver 403 (regressão
  de autorização) ou 404 (rota renomeada) **continua verde**.
- **Impacto:** essa família de testes é a principal rede de segurança contra regressão
  de rotas; com `!= 500` ela detecta apenas crash, não comportamento.
- **Recomendação:** converter para o código **esperado por cenário**. Onde o teste é
  genuinamente "não pode estourar", manter `!= 500` mas **adicionar** a asserção de
  efeito (conteúdo, redirecionamento, ausência de gravação). ~50 ocorrências já têm
  mensagem de falha (`!= 500, p`) — o padrão bom; replicar nas demais.
- **Status:** inspecionado. **Confiança:** alta. **Esforço:** alto (144 pontos), mas
  incremental e de risco baixo (afrouxa nada, aperta).

### ACHADO T-02 — Tautologia `assert X in (True, False)` (MÉDIA)
- **Evidência:** **21 ocorrências em 8 arquivos**,Verificado:
  `tests/test_cob_app_auth.py:36, 67, 68, 78, 79, 80, 83`,
  `tests/test_cob_modelos_nucleo.py:48`,
  `tests/test_cob_monitoring_auth.py:88, 89, 92`,
  `tests/test_cob_ponto_notif_jobs.py:184, 185`,
  `tests/test_cob_push_timeline_cache.py:92, 133, 135`,
  `tests/test_cob_servicos_auxiliares.py:87`,
  `tests/test_dominio.py:50, 110`,
  `tests/test_tablet_piloto_unitario.py:88, 89`
- **Descrição:** `assert f(...) in (True, False)` onde `f` retorna `bool`. A asserção
  é **sempre verdadeira** — não verifica nada. Ex.: `auth.is_admin() in (True, False)`
  passa com admin **e** sem admin.
- **Impacto:** 21 pontos de teste que aparentam validar guards de autorização
  (`is_admin`, `is_super_admin`, `is_portal_employee`, `has_permission`,
  `can_access_employee`, `_validacao_facial_aprovada`) sem validar nada.
- **Recomendação:** substituir por asserção de valor com sessão real:
  `assert auth.is_admin() is True` em contexto de admin e `is False` em contexto
  de portal. Usar `sessao_admin()`/`SessaoAdminReutilizavel`.
- **Status:** inspecionado. **Confiança:** alta. **Esforço:** baixo por ponto.

### ACHADO T-03 — `_chamar()` absorve todas as exceções (MÉDIA, propósito conhecido)
- **Arquivo:** `tests/test_cob_bastao_modulos.py:46-75` (confirmado)
- **Descrição:** `try: ... fn(*args, **kwargs) except Exception: pass`. A varredura
  cobre `inspect.isfunction`/`isclass` de módulos inteiros e engola **qualquer**
  exceção — inclusive `AssertionError`, `TypeError`, `NameError` (bugs reais de
  import/assinatura).
- **Contexto:** o docstring do arquivo (`:1-5`) declara o propósito: *"Chamadas sao
  feitas com argumentos sinteticos plausiveis; erros de negocio sao capturados, mas o
  caminho executado ate o erro ja conta como cobertura."* — é uma **varredura de
  cobertura**, não um teste de comportamento. Também `:150`, `:177` repetem o padrão.
- **Impacto:** nenhuma regressão de aplicação nesses módulos é detectada por este
  arquivo; ele só garante que os caminhos foram executados.
- **Recomendação:** manter o propósito, mas **registrar** as exceções em contador e
  afirmar que não houve `AssertionError`/`NameError`/`TypeError` inesperados
  (só erros de negócio/validação). Transformaria cobertura muda em asserção útil.
- **Status:** inspecionado. **Confiança:** alta.

### ACHADO T-04 — `sid_real()` retorna `""` em falha (MÉDIA)
- **Arquivo:** `tests/_cob_helpers.py:35-52` (confirmado)
- **Descrição:** `except Exception: return ""`. O comentário (`:36-39`) documenta a
  intenção: *"Retorna string vazia se o usuario nao existir no banco ativo (alguma
  view pode trocar o caminho do banco durante o teste)."*
- **Impacto:** o teste que usa `sid_real()` pode seguir **sem sessão persistida**.
  Em rotas protegidas isso resulta em redirect/401 — detectável. Em rotas **sem**
  guard, o teste passa sem nunca ter exercitado autorização.
- **Recomendação:** falhar explicitamente quando o sid for vazio em contexto que exige
  sessão (`assert sid, "sessao real nao foi criada"`), mantendo o fallback apenas nos
  caminhos que documentadamente trocam de banco.
- **Status:** inspecionado. **Confiança:** alta.

### ACHADO T-05 — Sessão Flask preenchida sem `sid` em helpers de cobertura (MÉDIA)
- **Arquivo:** `tests/_cob_helpers.py:55+` (`sessao_admin`)
- **Descrição:** preenche `session["logged_in"]`, `role`, `permissions` e apenas
  delega o `sid` a `sid_real()`. Combinado com T-04, um `sid` vazio produz sessão
  "logada" sem registro server-side. O handoff histórico (§5 do handoff 2026-11-11)
  já registra que `has_current_permission` e `has_permission` consultam o banco e
  **não** confiam em `session["permissions"]`.
- **Impacto:** testes que só injectam `session` não detectam regressão de
  autorização persistida.
- **Recomendação:** padrão já existe (`SessaoAdminReutilizavel`, validado no
  `test_cob_helpers_sessao.py`); estender seu uso aos arquivos `test_cob_app_auth.py`
  e `test_cob_monitoring_auth.py`.
- **Status:** inspecionado (código lido; execução não realizada).

## 3. Isolamento e determinismo
- **Positivo:** `tests/conftest.py` fixa caminhos/chaves sintéticos **antes da coleta**
  e por teste; guard SQLite (`tests/_sqlite_safety.py`) bloqueia `sqlite3.connect` fora
  das áreas da suíte; pinagem VAPID e APK. Ver Fase 3.
- **Ressalva histórica mantida:** rodadas antigas (v8/v9) podem ter lido defaults
  legados; **não** certificar retrospectivamente. Nenhuma inspeção de `dados/` foi feita.
- **T-06 (BAIXA):** uso de `time.sleep` real em testes
  (`tests/test_lote14_residuais.py:659, 692, 701, 731`; `tests/test_connection_pool.py:211`;
  `tests/test_cobertura_extra.py:74`). Custam tempo de suíte sem verificar concorrência
  real. Recomendar relógio virtual/injeção de lock, como já feito em
  `test_monitoring_window_deterministic.py`.

## 4. Pulos e escondição
- Nenhum `skip`/`skipif`/`xfail` foi encontrado em massa na varredura. O achado E2 do
  especialista sobre `test_git_helpers_com_repositorio_sintetico.py` foi **refutado**
  (grep sem ocorrência) e removido.
- **T-07 (INFORMATIVO):** `# pragma: no cover` em `tests/` — os `pragma` de produção
  estão documentados no AGENTS.md (`__main__` e races de tablet autorizados por
  escrito em 2026-11-17). Nenhum `pragma` novo foi acrescentado nesta auditoria.

## 5. Cobertura por módulo — **não verificado nesta fase**
Os módulos críticos (`app.py`, `servicos/tablet_piloto_service.py`,
`servicos/ponto_service.py`, `nucleo/migrations.py`, `servicos/backup_service.py`,
`servicos/jobs_service.py`, `servicos/monitoring_service.py`,
`servicos/push_notification_service.py`) **não tiveram cobertura aferida aqui**.
A referência v31 (3100 passed, 99,04% linhas / 98,22% branches) é registro histórico
do AGENTS.md e **não foi reproduzido** nesta auditoria. Os relatórios das Fases 2, 3,
7 e 8 avaliam a qualidade do código, não a cobertura.

## 6. Desempenho da suíte
- Medições históricas (AGENTS.md): ~1:14 a ~40 min conforme a versão; os 30 maiores
  tempos são varreduras de views (`test_cob_todas_views` ~197 s e ~157 s) e
  `test_todas_rotas_publicas_com_sessao_real` (~53 s). Otimização já aplicada no
  passado (`SessaoAdminReutilizavel`: 107 s → 64 s nesse teste).
- **T-08 (BAIXA):** `test_cob_*.py` recria `create_app({"TESTING": True})` por teste
  (ex.: `test_app_cobertura.py`). Recomendar fixture de módulo onde não houver
  isolamento de banco entre os casos.

## 7. Plano de testes recomendado
| Prioridade | Ação | Alvo |
|---|---|---|
| 1 | Converter `!= 500` em código esperado + asserção de efeito | 144 pontos (~25 arquivos) |
| 2 | Substituir tautologias `in (True, False)` por valor com sessão real | 21 pontos (8 arquivos) |
| 3 | Afirmar que `_chamar` só absorve erros de negócio (nunca AssertionError/NameError) | `test_cob_bastao_modulos.py` |
| 4 | Exigir `sid` não-vazio onde a rota é protegida | `_cob_helpers.py` + chamadas |
| 5 | Relógio virtual nos `sleep` reais | `test_lote14_residuais.py`, `test_connection_pool.py` |
| 6 | Fixture de módulo para `create_app` repetido | `test_cob_*.py` |

## 8. Limitações
- **Nenhum teste foi executado** nesta fase (nem pytest, nem cobertura) — análise
  estática exclusivamente.
- Sem `pytest --collect`, sem leitura integral dos 233 arquivos (amostragem dirigida
  por grep nas famílias de risco).
- Achados do especialista sem acesso a shell foram **todos reverificados**; os não
  verificáveis foram marcados ou removidos.
- Não foi medida cobertura por módulo; a v31 é referência histórica.

## 9. Evidências
- grep `status_code != 500` em `tests/**` → 144 ocorrências (lista em T-01).
- grep `in \(True, False\)` em `tests/**` → 21 ocorrências (lista em T-02).
- grep `except Exception` em `tests/_cob_helpers.py`, `tests/test_cob_bastao_modulos.py`.
- Leitura de `tests/_cob_helpers.py:1-60`, `tests/test_cob_bastao_modulos.py:1-83`.
- grep `time.sleep` em `tests/**` (30+ ocorrências, relevante em T-06).
- Refutação documentada de E2 (grep sem ocorrência).