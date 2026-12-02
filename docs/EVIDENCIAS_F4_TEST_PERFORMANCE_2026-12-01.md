# Evidências — Sublote F4 (T-06 / T-08): suíte mais rápida sem perder cenário

Data: 2026-12-01. Escopo: `tests/test_lote14_residuais.py`,
`tests/test_connection_pool.py`, `tests/test_cobertura_extra.py`,
`tests/test_f4_test_performance_20261201.py` (novo) e este documento.
Backups de código em `.opencode/safety/f4-test-performance-20261201/`
(hashes conferidos antes de qualquer edição; idênticos aos arquivos atuais
da época). **Nenhum arquivo fora da reserva foi alterado. Sem git, sem
commit/push/PR, sem serviços, sem dados operacionais; dados sintéticos em
`tmp_path`/`tempfile`.**

Skill carregada e aplicada: `test-performance`.

---

## 1. Implementado

### 1.1 `tests/test_connection_pool.py` — `test_close_all_connections_nao_atinge_outras_threads`

- **Antes:** `time.sleep(0.5)` para "manter a thread viva" enquanto
  `close_all_connections()` rodava; a thread externa poderia terminar antes
  (corrida) e `results["fechou_minha"]` era calculado mas **nunca afirmado**.
- **Depois:** sincronização explícita por `threading.Event`
  (`conexao_aberta`/`pode_encerrar`), com `assert conexao_aberta.wait(5)` —
  a conexão da outra thread está comprovadamente aberta no momento do fecho.
  Assertiva original preservada (`t.name in results["outras_threads"]`) e
  **nova assertiva de contrato**: `assert results["fechou_minha"] is False`
  (`get_conn()` não é context manager que fecha: devolve a conexão crua; o
  `with` apenas commita — ver `nucleo/database.py:614`).

### 1.2 `tests/test_lote14_residuais.py` — `test_jobs_worker_backoff_idle_e_excecao`

- **Antes:** `time.sleep(4.5)` fixo após `start_worker()`.
- **Depois:** espera limitada e verificável (`_calls >= 2` antes do stop),
  porque o backoff de falha do worker tem piso de 1s na aplicação
  (`servicos/jobs_service.py`: `failure_interval = max(1.0, poll_interval)`).
  Assertivas originais preservadas (`stop_worker` e `_calls >= 2`), mais a
  verificação explícita antes do stop.

### 1.3 `tests/test_lote14_residuais.py` — `test_jobs_lease_perdido_na_conclusao`

- **Antes:** corrida temporal real — `_execute_job` dormia 16s e o "kidnap"
  dormia 4s antes de roubar `claimed_by`; mais `time.sleep(1)` antes da
  recuperação. ~17,7s por execução, com resultado dependente de tempo.
- **Depois:** sincronização explícita por eventos — o job só conclui depois que
  o roubo foi commitado (`execucao_iniciada`/`lease_roubado`), tornando o
  cenário determinístico. A execução dura 3,2s (> lease de 3s, preservado
  igual ao original) para que o lease realmente vença antes da recuperação.
  `time.sleep(1)` removido (a escritas de conclusão/falha são síncronas e o
  lease já venceu pela duração da execução). **Todas as assertivas do
  contrato preservadas verbatim**: `resultado == job_id`,
  `row["status"] != "completed"`, `reclaimed is not None`,
  `int(reclaimed["id"]) == job_id`, `int(reclaimed["attempts"]) >= 2`.

### 1.4 `tests/test_f4_test_performance_20261201.py` (novo, 2 regressões)

1. `test_close_all_quebrado_seria_detectado_pela_assertiva_nova` — prova que a
   assertiva nova do pool não é vacua: simulando o comportamento proibido
   (fechar conexão de thread viva) o observado passa a `True`, que faria o
   teste otimizado falhar. Nenhum arquivo de aplicação alterado — a variante
   hostil é construída no teste sobre o pool real.
2. `test_conclusao_antes_do_roubo_completaria_o_job` — controle negativo do
   cenário de lease: se o job conclui antes do roubo, o status é `completed`;
  iso comprova que o evento `lease_roubado` é o que garante o roubo DURANTE a
  execução (a otimização encurtou o tempo sem esvaziar o cenário).

### 1.5 `tests/test_lote14_residuais.py` — `test_database_config_sem_path` robusto ao layout

Patch do interno `_approved_path_roots` agora cobre os dois endereços
(`nucleo.database` e `nucleo.database_validation`) com `raising=False`,
mantendo a intenção (exigir `ValueError` sem raízes aprovadas) em qualquer
layout do refactor do F3. Detalhe em §3.3.

---

## 2. Medição — antes/depois com a mesma instrumentação

Runner fora do repo (`C:\Users\Douglas-Casa\AppData\Local\Temp\opencode\f4-20261201/`):
`run_f4.py` (diretório exclusivo por rodada, `TMPDIR`/`COVERAGE_FILE`/caches/
`basetemp` novos, ambiente determinístico equivalente ao da CI) + `f4_plugin.py`
(grava `setup`/`call`/`teardown` por teste em `fases.json`) + `--durations=30` +
JUnit. Ambiente determinístico: `FOLHA_PONTO_TRUST_PROXY=0`,
`FOLHA_PONTO_FORCE_HTTPS=0`, `FOLHA_PONTO_COOKIE_SECURE=0`, senha/chave de
teste da CI e limites de login (`100000 per minute`).

### 2.1 Por teste alvo (fase `call`, segundos)

| Teste | ANTES | DEPOIS | Δ |
|---|---:|---:|---:|
| `test_lote14_residuais.py::test_jobs_lease_perdido_na_conclusao` | 17,738 | 3,742 | **−13,996 (−78,9%)** |
| `test_lote14_residuais.py::test_jobs_worker_backoff_idle_e_excecao` | 5,054 | 1,479 | **−3,574 (−70,7%)** |
| `test_connection_pool.py::test_close_all_connections_nao_atinge_outras_threads` | 0,575 | 0,051 | **−0,523 (−91,0%)** |

### 2.2 Por arquivo (soma das fases; `n` = casos)

| Arquivo | Rodada | n | setup | call | teardown | total |
|---|---|---:|---:|---:|---:|---:|
| `test_lote14_residuais.py` | ANTES | 115 | 11,64 | 157,15 | 0,19 | 168,97 |
| `test_lote14_residuais.py` | DEPOIS | 115 | 8,65 | 140,47 | 0,20 | 149,32 |
| `test_connection_pool.py` | ANTES | 14 | 8,51 | 1,36 | 0,27 | 10,13 |
| `test_connection_pool.py` | DEPOIS | 14 | 7,09 | 0,39 | 0,19 | 7,67 |
| `test_cobertura_extra.py` | ANTES | 12 | 0,34 | 33,27 | 0,07 | 33,69 |
| `test_cobertura_extra.py` | DEPOIS | 12 | 0,27 | 22,72 | 0,02 | 23,02 |
| **TOTAL (3 arquivos)** | ANTES | 141 | 20,49 | 191,77 | 0,53 | **212,79** |
| **TOTAL (3 arquivos)** | DEPOIS | 141 | 16,01 | 163,58 | 0,42 | **180,01** |

Wall clock: **226,16s → 192,60s (−33,6s, −14,8%)** com os mesmos testes.
`test_cobertura_extra.py` **não foi modificado** (hash idêntico ao backup):
a variação do arquivo (33,69 → 23,02s) é flutuação do caminho de retry de
`test_login_usuario_inexistente` (ver §4.1), não efeito do F4 — não é
contabilizada como ganho.

### 2.3 Resultado das execuções

- ANTES (`before-final`): **140 passed, 1 failed** (falha pré-existente, §3.3).
- DEPOIS (`after-final`): **140 passed, 1 failed** (a mesma falha; mesmo
  `AttributeError`, mesmo stack) — zero regressão, zero teste removido.
- COMBINADO final (`combined-final`, 4 arquivos): **142 passed, 1 failed**;
  wall 170,19s. Inclui as 2 regressões novas.
- **ENTREGA (`entrega-final2`, 4 arquivos, com §3.3 corrigido):
  143 passed / 0 failed**, wall 183,57s. É o estado final dos arquivos.
- ISOLADO (`regressao-f4b`, só o arquivo novo): **2 passed** (7,92s).
- DETERMINISMO (`det-1`/`det-2`/`det-3`, 3 execuções isoladas dos 3 testes
  alterados): todas `passed`; `lease_perdido` call = 3,684 / 3,682 / 3,681s;
  `backoff` = 1,515 / 1,861 / 1,495s; `close_all` = 0,033 / 0,039 / 0,043s.
- Estática: `ruff check` dos 4 arquivos — **All checks passed**;
  `compileall -q` — exit 0.

Comandos (raiz do projeto; `$T` = diretório do runner):

```powershell
$env:PYTHONPATH="$T"
python $T\run_f4.py before-final tests/test_lote14_residuais.py tests/test_connection_pool.py tests/test_cobertura_extra.py
python $T\run_f4.py after-final  tests/test_lote14_residuais.py tests/test_connection_pool.py tests/test_cobertura_extra.py
python $T\resumo.py $T\before-final\fases.json
```

---

## 3. Bloqueios encontrados (documentados; nada corrigido fora da reserva)

### 3.1 `.env` operacional vaza para os testes (neutralizado no runner)

`app._load_local_env()` (`app.py:66-86`) só define a variável quando
`os.getenv(name) is None`; as chaves que o `conftest.py` fixa antes da coleta
estão protegidas, mas `FOLHA_PONTO_TRUST_PROXY=1`,
`FOLHA_PONTO_COOKIE_SECURE=auto` e `FOLHA_PONTO_FORCE_HSTS=1` **não** estão.
Com `COOKIE_SECURE=auto` + `TRUST_PROXY=1`, `PREFERRED_URL_SCHEME=https`
(`app.py:500-504`) e o `Flask.test_client()` usa esse schema
(`flask/testing.py:72`); o Flask-WTF 1.2.2 então exige `Referer`
(`flask_wtf/csrf.py:266-268`) e o POST de login falha com 400
("Sessao expirada ou formulario antigo"). A primeira medição com os 3 arquivos
teve **32 falhas**; com o ambiente determinístico do runner (mesmas
neutralizações que a CI aplica) ficou **1 falha** (§3.3). Recomenda-se ao
coordenador avaliar fixar `FOLHA_PONTO_TRUST_PROXY`/`FOLHA_PONTO_COOKIE_SECURE`
no `conftest` (arquivo compartilhado — fora da reserva do F4; **não editado**).

### 3.2 Refactor em voo do sublote F3 quebrou o boot da suíte (shims em memória)

Durante a medição, `nucleo/database.py` e o novo
`nucleo/database_validation.py` (arquivos do F3, fora da reserva do F4)
estavam em edição e a suíte parou de coletar:

1. `nucleo/database.py` perdeu `import re` mas ainda usa `re.compile`
   (working copy) → `NameError` no import do módulo;
2. `validate_managed_path` extraída passou a usar `{"\\\\", "/"}` (duas
   barras) no lugar de `{"\\", "/"}` do HEAD → rejeita qualquer caminho
   Windows com letra de unidade (`ValueError: O caminho deve ser absoluto`) no
   `_load_db_path()` do conftest.

**Contorno aplicado sem alterar nenhum arquivo do repo:** `sitecustomize.py`
(reinsere `import re` em memória para `nucleo.database`) e `f4_plugin.py`
(restaura `validate_managed_path` com o corpo verbatim de HEAD, linhas 84-107,
incluindo as guardas UNC/traversal e a checagem de raízes aprovadas). Os shims
são semanticamente "HEAD", não enfraquecem validação, e valeram para as
rodadas ANTES e DEPOIS igualmente. Assim que o F3 consolidar, os shims podem
ser removidos sem efeito.

### 3.3 `test_database_config_sem_path` falha por culpa do refactor do F3 — corrigido no teste

`monkeypatch.setattr(database, "_approved_path_roots", ...)` —
`_approved_path_roots` foi movido para `nucleo/database_validation.py` pelo
F3, gerando `AttributeError` **idêntico antes e depois** das mudanças do F4
(não era regressão deste sublote). Como o teste está na reserva do F4, foi
tornado robusto ao layout: `monkeypatch.setattr(..., raising=False)` nos dois
endereços (`nucleo.database` do HEAD e `nucleo.database_validation` do
refactor). A intenção é preservada — o `ValueError` de "nenhuma raiz aprovada"
continua sendo exigido — e nada de aplicação foi alterado. Verificado isolado
(1 passed) e no combinado final (143 passed / 0 failed).

---

## 4. Inspecionado e não modificado (com justificativa)

### 4.1 `test_cobertura_extra.py:74` — `time.sleep(1)` no retry

O `sleep` só executa quando a **primeira tentativa levanta exceção**
(`_app()` = `mkdtemp` + `set_db_path_for_testing` + `init_db` + `create_app`;
o POST de login aceita 400). Observado: 3 execuções isoladas do arquivo com
`call` de 1,55–1,69s (primeira tentativa ok) e 1 execução combinada com
5,93s (retry + 1s). A exceção transiente é consistente com o contrato
documentado de `set_db_path_for_testing` (`nucleo/database.py:195+`): a troca
de banco fecha conexões e workers de fundo podem causar "database is locked".
Ganho potencial ≈ 4s **apenas** quando o flake ocorre; reduzir o sleep
arriscaria falha real. **Documentado, não modificado.**

### 4.2 `test_connection_pool.py` — setup de `init_db` por teste (~7–8,5s do arquivo)

O fixture `isolated_db` cria banco + `init_db()` em cada um dos 14 casos
(≈0,5s cada). Oportunidade T-08 futura (snapshot de banco pristine + cópia por
teste), fora das linhas alvo (§10.4 cita apenas a linha 211) e exigiria
regressão de isolamento dedicada. **Documentado, não modificado.**

---

## 5. Limites e ressalvas

- Métricas são de **recorte** (3 arquivos + regressão), não da suíte global;
  nenhuma suíte global foi executada (proibido neste sublote).
- A rodada combinada sofre varição de carga da máquina (agentes paralelos):
  por arquivo, `test_lote14` call variou 122,77s (`combined-final`) vs 140,47s
  (`after-final`); os números por teste alvo são estáveis e são a métrica de
  decisão.
- Shims de §3.2 são específicos deste processo de medição; se o F3 ainda
  estiver em edição, novas rodadas podem exigir reavaliação.
- Não foi verificado entrega/efei externo nenhum; nenhum dado operacional,
  foto, credencial ou arquivo fora da reserva foi lido/alterado.

## 6. Próximos passos sugeridos ao coordenador

1. Consolidar o refactor do F3 (`nucleo/database_validation.py`) e remover os
   shims; reexecutar `before/after` só se os shims forem necessários.
2. Corrigir `test_database_config_sem_path` (F3/F4) após o refactor assentar.
3. Avaliar fixar `FOLHA_PONTO_TRUST_PROXY`/`FOLHA_PONTO_COOKIE_SECURE` no
   `conftest.py` (§3.1) — depende de decisão do coordenador (arquivo
   compartilhado).
4. Oportunidade T-08 em `test_connection_pool.py` (snapshot de DB por teste).

## 7. Integração independente pelo coordenador

- O G3 foi consolidado antes da validação final; **nenhum shim de §3.2 foi usado**.
- Comando final com `test_lote14_residuais`, `test_connection_pool`,
  `test_cobertura_extra` e as duas regressões F4:
  **143 passed em 152,64 s**, zero falhas/erros/skips.
- A espera de lease ficou em 3,70 s nessa execução; os demais contratos,
  inclusive o novo `fechou_minha is False`, passaram.
- Ruff e compileall dos três arquivos F4: limpos.
- A sugestão de endurecer o ambiente do `conftest` permanece apenas registrada;
  nenhum arquivo compartilhado foi alterado para obter o resultado.