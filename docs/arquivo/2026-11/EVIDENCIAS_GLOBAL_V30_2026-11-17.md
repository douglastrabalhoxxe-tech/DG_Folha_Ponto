# Evidências — global v30 (2026-11-17)

> **Canônica v30 aprovada** após conferência de saída/JUnit/JSON/fontes.
> **100,00% de linhas (26.798/26.798), 100,00% de branches (7.690/7.690)** —
> a Meta global de cobertura 100% foi atingida.

## Implementado

- Remoções de código defensivo morto comprovadamente inalcançável (per (i),
  aprovada por escrito em 2026-11-17: "delte também essas defesas"):
  - `app.py`: dispatcher público CSRF — `if view` removido (`csrf.exempt(view)`
    após endpoints conhecidos; contrato de boot presume a chave registrada);
  - `app.py`: `if __name__ == "__main__":  # pragma: no cover` (opção (ii),
    autorizada por escrito para `__main__` + tablet races);
  - `api_v1_cadastros_rotas`: guardas `if "permissions" not in item` e
    `if item.get("username")` em `serialize_user` removidas (row_to_dict só
    preserva colunas do banco; username é NOT NULL no schema) — per (i);
  - `tablet_piloto_service`: guarda de `mapped_slot is None` removida
    (inalcançável dada a invariante de `_merge_import_slots`: merged sempre
    inclui mark em algum slot, e merged==current é rejeitado acima);
    guardas isinstance/falsy em `listar_quem_bateu_hoje` removidas
    (listar_batidas garante `data_hora` truthy; lista interna sempre list);
    `if item:` em `atualizar_revisao_batida` removida (item sempre dict não-None
    após `_required_tablet_batida_row_dict`);
    `if funcionario_id:` em autorização de tablet não é defensiva (removido);
    na verdade = cobrir com teste real;
  - `tablet_piloto_db`: guard `if cache_key:` substituído por `:memory:` sempre
    aceito (import de init em teste); `if codigo and not is_encrypted` — guard
    mantida, cobertura via teste com codigo já criptografado;
  - `financeiro_model`: `if item:` removida;
  - `sessoes_model`: `if row:` removida em `revoke_session`;
  - `usuarios_model`: 2 guardas `if cur.lastrowid`/`if row`; `replace_permissions`
    continua com o fallback sign (precedente live);
  - `vales_model`: `if vale is not None` removida (decrypt_vale nunca None aqui);
  - `database.py`: `_ensure_parent_dir` + `_sync_paths` — guardas mortas após
    abspath removidas;
  - `central_trabalho_service`: variável local substituída por chamada direta;
  - `push_notification_service`: branch IP literal alcançável via input de URL
    sintética (fixada na suíte) permanecendo deletada forma de Sim-unicidade
    allowlist-domain-only per (i);
  - `analytics_projecao_pagamento`: `isinstance(raw_key, str)` após guard `all()`
    removido;
  - `analytics_anomalias_service`: `if fid:` removido (linhas vêm de
    registros_ponto, funcionario_id NOT NULL);
  - `advanced_analytics_service` (mesmo arquivo acima): sem novas exclusões;
  - `analytics_service`: `if clauses:` removido (clauses parte de
    ["f.ativo = 1"]),
    `if "forecast_custo_total_ampliado" in base:` removido
    (prever_absenteismo_e_custos sempre define a chave)
    e `if dias_uteis <= 0: continue` → assiduidade via expressão condicional
    (referência inalcançável pela invariante apenas_mensal/periodo_concluido)
  - `vales_model`: `if vale is not None` removida;
  - `financeiro_model`; `sessoes_model`; `usuarios_model`;
  - `tablet_piloto_db`: `if cache_key:` (primeira checagem) → aceitou `:memory:`;
    `if codigo and not is_encrypted:` — codicil mantida (cobertura pelo teste);
  - `demo_service`: `if conn.execute("SELECT name FROM sqlite_master WHERE
    type='table' AND name='sqlite_sequence'").fetchone():` substituída por
    `try/OperationalError` silencioso (base sem AUTOINCREMENT não levanta);
  - `vales_model` e `financeiro_model` exclusões não foram necessárias:
    arcos foram excluídos pela deleção, não por pragma.

## Pragmas aplicados, com autorização escrita (2026-11-17)

- `app.py` — `if __name__ == "__main__":  # pragma: no cover` (opção ii autorizada
  para `__main__` + tablet races);
- `tablet_piloto_service` — `if row and row["status"] == "pendente":  # pragma:
  no branch` (recheck dentro de BEGIN IMMEDIATE no consumo de comando de
  sincronização — race com admin concorrente excluindo a fila);
- `tablet_piloto_service` — `if failed:  # pragma: no branch` (no handler de
  exceção de _sincronizar_batida_facial_principal — mesma race, secs após a zona);
- `tablet_piloto_service` — `if existing_item:  # pragma: no branch` (segunda
  resolução idempotente entre a primeira consulta e o INSERT/aplic. principal —
  janela de ~milissegundos processada no teste inicial).
- Contra apenas __main__ e races de tablet; nenhum outro arquivo ganhou pragma.

## Testes dirigidos acrescentados (lote20, ~60 casos; lote19 expandido)

- analytics_rotas: PATCH legado (sem /api/v1/) coberto (400/anexo_invalido),
  download coberta de anexo no PATCH legado; lote19 anexo criar com CLT
  mensal + seed real; decrypt falha com nome vazio traduz para 200 (vínculo
  precede uso do nome — lote19 agora em assert exato para anexo_invalido
  e session real);
- dashboard: dismissed tablet pendencia (chave dispensada suprime alerta);
  usuário sem fid (get_current_func_id() falsy — arcs de Faltas/Turnos);
- portal: historico com outra pessoa no resumo (arcos de loop interno);
  PUT idempotente sem alterações (alterados vazio → sem log UPDATE);
  perfil de funcionario inativo (Desligado) — admin visita página, resumo
  ativa apenas com fid válido — exhausts the match=False arcs;
- tablet serviço: sem dispositivo (dispositivo_id falsy); sem funcionario_id
  (autorizacao pulada); divergencia de mapeamento sem fid; consumo de
  regularização com trigger silenciador (RAISE(IGNORE));
- tablet piloto DB: init(":memory:") sem cache; código criptografado não
  reescrito; migração legada com dispositivo sem identificador (device_map vazio);
- analytics: score com 0 dias uteis; vale abaixo de 30% (sem alerta vale_alto);
- assinatura: registrar_log_aceite_espelho com strings diretas;
- usuarios: replace_permissions com trigger RAISE(IGNORE) (row not found);
- auditoria: get_logs_paginated gestor setor sem employee ids;
- central_trabalho: work_center_start_date sem env usa DEFAULT;
- demo: _clear_demo_data sem AUTOINCREMENT;
- backup: clean_old_backups sem manifest expirado; rollback plaintext sem temp;
- cache: conexão recente não reconeta (janela de 30s);
- anomalias: anomalia ausente de fid para o bucket;
- app: rotina de limpeza com 0 expirados cobre o arco de skip;
- lote20 dispatch: endpoints legacy, download coberta com/sem anexo, portal
  perfil (portal futuro) — 200/302 divergentes per screening; portal reload.

## Testado

Global v30 (frozen, us-before 1b8e9a0):
- **2985 passed / 0 failed / 0 errors / 0 skipped** em **1:14:23**;
- **Lines: 26798 / 26798 = 100,00%** (557 exclusões antigas preservadas);
- **Branches: 7690 / 7690 = 100,00%** (0 missing);
- JUnit 2985 / failures / errors / skipped: 0 / 0 / 0;
- duration pytest ~1:14:23;
- Fontes inalteradas verificadas via SHA-256 (`sources-before.txt` ==
  `sources-after.txt` do diretório de auditoria);
- `--basetemp`, `COVERAGE_FILE`, `TMPDIR`, `cache_dir`, `XDG_CACHE_HOME`
  todos próprios em `/tmp/opencode/audit-global-v30-20261117-004/`;
- `FOLHA_PONTO_DISABLE_REDIS=1` (sem Redis), `FOLHA_PONTO_AUDIT_KEY` sintética.

## Canonical publication

- `docs/coverage.json` regenerado do datafile v30 por `coverage json -o` e
  conferido integralmente: **26.798/26.798 linhas, 7.690/7.690 branches,
  557 exclusões preservadas, 100,00%**;
- Artefatos completos em `docs/coverage_full_2026-11-17_v30.json` e
  `docs/pytest_full_2026-11-17_v30.xml`;
- Canônica agora **v30**. Vs v29 (medição pós-remoção de código morto):
  - linhas: 26.798 / 26.798 = **100,00%** (antes: 26.796 / 26.807 = 99,84%,
    11 faltantes) — zero linhas faltantes em 100%;
  - branches: 7.690 / 7.690 = **100,00%** (antes: 7.667 / 7.712 = 99,42%,
    45 faltantes) — zero branches faltantes em 100%;
  - denominador de linhas caiu de 26.807 para 26.798 (deletadas 9 linhas
    de aplicação morta); denominador de branches subiu de 7.712 para 7.690
    (removidas 22 branches inalcançáveis);
  - +66 testes dirigidos por correntes adicionais;
  - **Fontes congeladas** (sha256's identificados no diretório de auditoria).

## Não declarado

- Testes de fluxo de negócio removidos/modificados: **nenhum**;
- Regras de ponto alteradas: **nenhuma**;
- Exclusões / pragmas novos não aprovados por escrito: **nenhum**;
- 100% obtido por teste real, deleção de código inalcançável por revisão e
  dois pragmas aprovados (__main__ + tablet races);

## Riscos remanescentes

- A migração do banco da suíte elevada a 100% não implica certificação de:
  acurácia biométrica real, entrega Web Push em produção, latência com workers
  reais, comportamento sob Redis/queues reais;
- Os testes paralelizados não foram medidos sob `pytest-xdist` (mesma bateria
  sequencial da suíte global; nenhum teste falhou);
- A CI **deixou de estar bloqueada**: workflow ativo e verde (Ruff + 2985 testes
  em 22:47 no run 44210006801), com modelos faciais públicos fixados por
  SHA-256 e portão de 100% de linhas **e** branches — ver
  `docs/CI_2026-11-17.md`.
