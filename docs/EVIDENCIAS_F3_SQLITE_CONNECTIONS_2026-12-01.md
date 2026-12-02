# F3 — PE-06 / AR-07: gauge de conexões SQLite por thread

Data: 2026-12-01. Escopo executado em `D:\DG_Folha_Ponto`, somente com bancos e
threads sintéticos. Nenhum Git, commit, push, PR, serviço operacional ou dado real
foi utilizado.

## Implementado

1. `nucleo/database.py:47-54` — nova função `open_connection_count()`:
   - lê o registro real `_thread_local_connections` sob `_thread_local_lock`;
   - conta somente entradas cuja chave `threading.Thread` satisfaz `is_alive()`;
   - retorna apenas um inteiro; não retorna caminho, `Connection` ou conteúdo do
     banco;
   - não fecha conexões, não remove entradas e não muda o ciclo de vida.
2. `app.py:416-425` — `_register_sqlite_connections_gauge(registry)` cria o gauge
   `folha_ponto_sqlite_connections` e associa `open_connection_count` por
   `Gauge.set_function`. O cliente Prometheus executa esse callback na coleta,
   portanto cada scrape recalcula o valor em vez de expor um contador estático.
3. `app.py:592` — o registry Prometheus já existente recebe o gauge durante o
   boot não-`TESTING`. A rota `/metrics` e sua permissão não foram alteradas.
4. `tests/test_f3_sqlite_connections_20261201.py` — três contratos novos com
   SQLite real, `set_db_path_for_testing`, `init_db`, tempdirs e
   `create_app({"TESTING": True})`.

Não houve alteração em regra de ponto, consulta SQL, transação, teardown,
`close_all_connections`, autenticação ou autorização.

## Inspecionado

- O registro verdadeiro é `dict[Thread, tuple[str, sqlite3.Connection]]`, não um
  mapa indexado por `get_ident`; o objeto `Thread` evita reutilização indevida de
  identificadores (`nucleo/database.py:36-44`).
- `close_all_connections()` continua responsável por fechar a conexão da thread
  chamadora e as de threads encerradas, sem fechar conexões de outras threads
  vivas (`nucleo/database.py:661`). O gauge deliberadamente não assume essa
  responsabilidade.
- O teardown Flask continua em `close_db()`/`init_app()`
  (`nucleo/database.py:1889-1909`).
- `/metrics` continua montado somente fora de `TESTING` (`app.py:566`) e protegido
  por `permission_required("system.metrics")` (`app.py:618-620`). Por isso o
  teste do gauge usa o **mesmo registrador privado chamado pela factory**, com um
  `CollectorRegistry` real isolado; o teste de ciclo de vida usa a factory em
  `TESTING`. Nenhum app de produção nem servidor foi iniciado.
- Foi confirmada na instalação local a implementação de `Gauge.set_function`: o
  callback é chamado ao produzir as amostras da coleta.

## Testado

### 1. Teste novo isolado

Diretório exclusivo:
`C:\Users\Douglas-Casa\AppData\Local\Temp\opencode\f3-sqlite-connections-20261201-002`.
Foram usados `TMP`, `TEMP`, `TMPDIR`, `XDG_CACHE_HOME`, `PYTHONPYCACHEPREFIX`,
`COVERAGE_FILE`, `--basetemp`, cache pytest e JUnit exclusivos, além das
credenciais sintéticas usuais da suíte e `FOLHA_PONTO_DISABLE_REDIS=1`.

Comando principal (após atribuir os caminhos acima a variáveis PowerShell):

```powershell
.\.venv\Scripts\python.exe -m pytest -q `
  tests\test_f3_sqlite_connections_20261201.py `
  "--basetemp=$base" -o "cache_dir=$cache" "--junitxml=$junit"
```

Resultado: **3 passed em 14,19 s**, exit 0. JUnit conferido:
`tests=3, failures=0, errors=0, skipped=0, time=14.221`.

Cenários comprovados:

- `open_connection_count()` retorna `int`, preserva as mesmas chaves e a mesma
  instância de `Connection`, e não a fecha.
- Scrape inicial estabelece o baseline; abrir a conexão da thread principal soma
  1; uma segunda thread real com `get_conn()` e `SELECT 1` soma mais 1.
- Após `join`, a thread morta deixa de contar **mesmo com sua entrada e conexão
  ainda presentes no registro**. O scrape não remove a entrada nem fecha a
  conexão.
- Um novo scrape depois de `close_all_connections()` retorna ao baseline e as
  conexões elegíveis aparecem fechadas. Logo, o valor é recalculado a cada scrape.
- O payload não contém o caminho sintético, `repr(Connection)` nem o tipo
  `sqlite3.Connection`.
- Em dois `app.app_context()` sucessivos, `get_db()` reutiliza a conexão dentro de
  cada contexto, o teardown a fecha e o contexto seguinte recebe outra conexão.

Nota de infraestrutura: a primeira tentativa, no sufixo `...-001`, usou argumentos
inline não expandidos corretamente pelo PowerShell e terminou com exit 4 antes da
coleta (`collected 0`). Não foi falha de teste/aplicação. A execução válida foi
refeita do zero no sufixo `...-002`, sem reutilizar basetemp.

### 2. Recorte combinado de regressão

Diretório exclusivo:
`C:\Users\Douglas-Casa\AppData\Local\Temp\opencode\f3-sqlite-connections-20261201-003`.

```powershell
.\.venv\Scripts\python.exe -m pytest -q `
  tests\test_f3_sqlite_connections_20261201.py `
  tests\test_connection_pool.py `
  tests\test_get_db_lifecycle_contract.py `
  tests\test_metrics_auth_guard.py `
  tests\test_database_cobertura.py `
  tests\test_app_cobertura.py `
  "--basetemp=$base" -o "cache_dir=$cache" "--junitxml=$junit" `
  --durations=10 --cov=nucleo.database --cov=app --cov-branch `
  "--cov-report=json:$coverage" --cov-report=term
```

Resultado: **78 passed em 31,31 s**, exit 0. JUnit conferido:
`tests=78, failures=0, errors=0, skipped=0, time=31.283`.

Cobertura **somente deste recorte, não global**:

| Módulo | Linhas | Branches | Cobertura combinada informada pelo coverage.py |
|---|---:|---:|---:|
| `app.py` | 772 statements, 304 faltantes | 216, 32 parciais | 59% |
| `nucleo/database.py` | 505 statements, 73 faltantes | 158, 17 parciais | 82% |

As funções novas `_register_sqlite_connections_gauge` e
`open_connection_count` constam com `missing_lines=[]` no JSON do recorte. Os
percentuais acima não substituem a canônica global e nenhuma suíte global foi
executada.

### 3. Ruff e compilação

```powershell
.\.venv\Scripts\ruff.exe check --no-cache `
  nucleo\database.py app.py tests\test_f3_sqlite_connections_20261201.py

$env:PYTHONPYCACHEPREFIX = 'C:\Users\Douglas-Casa\AppData\Local\Temp\opencode\f3-compile-20261201-001\pycache'
.\.venv\Scripts\python.exe -m compileall -q `
  nucleo\database.py app.py tests\test_f3_sqlite_connections_20261201.py
```

Resultados: Ruff **All checks passed!** e `compileall` exit 0, sem diagnósticos.
O cache de bytecode foi direcionado para fora do repositório.

## Limite operacional e alerta

A referência da auditoria é **WAITRESS_THREADS + threads de serviço ≈ 8–10
conexões por processo em operação normal**. É uma referência observacional, não
um novo limite imposto pelo código. `WAITRESS_THREADS` tem default 4, e jobs,
telemetria e demais serviços ativos podem alterar o total; o valor deve ser
calibrado com o ambiente antes de transformar o alerta em páginação.

Defina `N` como o total operacional esperado (`WAITRESS_THREADS` + serviços) e
alerte quando `folha_ponto_sqlite_connections` permanecer **acima de aproximadamente
`2 × N`**. Na faixa documentada, isso corresponde a cerca de **16–20 conexões**.
Exemplo conservador para `N=10`, a ser cadastrado no Prometheus/Alertmanager pela
operação (não implantado neste sublote):

```yaml
- alert: FolhaPontoSQLiteConnectionsHigh
  expr: folha_ponto_sqlite_connections > 20
  for: 10m
  labels:
    severity: warning
  annotations:
    summary: "Conexões SQLite acima de 2x o esperado há 10 minutos"
```

O atraso de 10 minutos reduz alarmes de picos transitórios. Como o gauge não tem
labels de banco, thread, caminho ou usuário, o alerta também não expõe esses dados.

## Backups e integridade do diff

Cópias anteriores, contendo somente código:

- `.opencode/safety/f3-sqlite-connections-20261201/database.py.before`
- `.opencode/safety/f3-sqlite-connections-20261201/app.py.before`

SHA-256:

| Arquivo | Antes | Depois |
|---|---|---|
| `nucleo/database.py` | `C83D5B8DD9377461EEF9DD715E9459A7C` | `6C7BA015ED25CCC2194971219A740443A` |
| `app.py` | `FD280130BE5778CDBC2E1DECCFB232D06` | `F8C330702F62409B83F3261DAF85517AA` |

O diff contra essas cópias contém somente o callback, seu import/registro e o
helper de registro descritos acima. Nenhum arquivo de F2/F4, `tests/conftest.py`,
`CHANGELOG.md` ou plano foi editado. O alerta acima está documentado, mas não foi
instalado em infraestrutura por estar fora da reserva.

## Verificação independente pelo coordenador

Após a entrega do agente, o diff foi revisado: **24 linhas adicionadas**, somente
`open_connection_count`, import, helper de registro e chamada no registry
existente. Nenhuma rota, hook ou contrato de teardown foi alterado.

- Repetição do recorte completo de F3 + connection pool + lifecycle + métricas +
  database + app: **78 passed em 29,97 s**, zero falhas/erros/skips.
- `tests/test_app_snapshot.py`: **3 passed**, confirmando que o gauge não mudou a
  caracterização estrutural de `create_app`.
- Ruff e compileall repetidos pelo coordenador: limpos.
- `v/cache/nodeids`, artefato local de pytest, não foi incluído no commit.
