# Evidências — Lote G2: extração mínima de `servicos/analytics_service.py` (2026-12-02)

Subagente Lote G (modelo Nvidia, delegação autorizada pelo usuário). Escopo: **uma
extração mínima**, sem git/commit/push/PR, sem dados/serviços operacionais, sem
subagentes, sem suíte global.

## 1. Mapeamento por AST (inspecionado)

`servicos/analytics_service.py`: 7.084 linhas antes da edição. AST (`map_ast.py`
em `C:\Users\Douglas-Casa\AppData\Local\Temp\opencode\`):

- Cabeçalho: imports + `type` aliases (L83-94), 2 `Protocol`s (`_BuildFatoFilter`,
  `_BuildFuncionarioFilter`, L97-118), ~20 aliases `cast(...)` reexportando funções
  de outros módulos (L121-198).
- **Únicos helpers puros de nível de módulo**: `_as_mapping` (L202), `_as_mapping_list`
  (L208), `_as_float` (L218), `_as_int` (L225) — sem estado, sem banco, stdlib puro.
- `_DashboardCacheAdapter` (L236-245): depende de `CacheManager` (estado externo).
- Todo o resto é a classe `AnalyticsService` (L248-7443, 7.196 L) com ~120 métodos
 fortemente acoplados a `get_db`/cache/modelos — **bloqueio documentado**: não é
  grupo de baixo acoplamento; não forçar (conforme instrução do Lote G).

Consumidores externos dos helpers: `tests/test_cov_a_analytics_service_extras.py`
usa `analytics._as_mapping_list/_as_float/_as_int` via atributo de módulo; dentro do
módulo, a classe usa os 4 helpers em ~40 pontos. Outros consumidores (`rotas/*`,
`servicos/jobs_service.py`, `servicos/fechamento_pacote_service.py`, testes) usam
somente `AnalyticsService`.

## 2. Decisão (implementado)

Extrair o grupo coeso dos **4 helpers puros de conversão** para módulo novo
canônico e sem colisão: **`servicos/analytics_converters.py`** (35 linhas).
`servicos/analytics_service.py` reexporta os mesmos nomes via import, virando
fachada para eles. Nenhuma regra de negócio, SQL, filtro, assinatura ou valor
alterado. Diff exato: **+9/−32** linhas no módulo antigo (1 import block +
comentário, 4 defs removidas).

Arquivos:

| Arquivo | Papel | SHA-256 |
|---|---|---|
| `servicos/analytics_converters.py` | novo, 4 helpers verbatim | `69D5FB519E27AD02526473C66B47E57795207DE9D690F2BEA8EAE585C8A38085` |
| `servicos/analytics_service.py` | editado (fachada) | antes `FFA2FEE38C920CC53FEB8039D563DBE7EAED9F25A49636AFEA7553663FB01F38` → depois `01B5B0A178834C963EAD0B8E98FE8CCDC1319F86F8529185C0FF05D39B4B597F` |
| `tests/test_g2_analytics_extraction_20261202.py` | novo, 7 testes | `E1DFA851C1B91F324FC44AA73A06F67AB4EB31339653ED0DCCA90602BEC78777` |
| `.opencode/safety/g2-analytics-extraction-20261202/` | backup + manifest | `analytics_service.py.before` = hash "antes" acima |

Backup feito **antes** de editar (cópia integral + SHA-256 conferido idêntico +
`manifest.json`, sem segredos).

## 3. Provas (testado)

`tests/test_g2_analytics_extraction_20261202.py` (7 casos, dados 100% sintéticos,
sem banco):

- módulo novo expõe os 4 helpers;
- **identidade de objetos**: `analytics_service._as_float is converters._as_float`
  (e os outros 3) — o re-export preserva exatamente os mesmos objetos;
- `from servicos.analytics_service import _as_float, ...` continua válido;
- `AnalyticsService` preservado;
- matriz de comportamento dos 4 helpers (entradas válidas/inválidas/None/bytes/
  objetos arbitrários, defaults).

Comandos executados (raiz do projeto, `FOLHA_PONTO_DISABLE_REDIS=1`, basetemp
novo em `C:\Users\Douglas-Casa\AppData\Local\Temp\opencode\`):

```powershell
.venv\Scripts\python.exe -m pytest -q tests\test_g2_analytics_extraction_20261202.py tests\test_cov_a_analytics_service_extras.py -p no:cacheprovider
# 18 passed in 7.59s  (log g2-pytest-003.log)
# re-run final do arquivo novo isolado: 7 passed in 4.32s (log g2-pytest-007.log)

.venv\Scripts\python.exe -m pytest -q tests\test_analytics_pequenos_lote6.py tests\test_analytics_pequenos_pg2_lote6.py tests\test_analytics_service_lote6.py tests\test_analytics_restante_lote6.py tests\test_analytics_dense_lote6.py tests\test_cob_analytics_servicos.py tests\test_analytics_detalhe.py tests\test_cob_analytics_cenario_rico.py tests\test_cob_analytics_cenario_profundo.py tests\test_lote14_residuais.py -p no:cacheprovider
# 147 passed, 34 failed in 170.30s  (log g2-pytest-004.log) — ver §4

.venv\Scripts\python.exe -m ruff check servicos\analytics_service.py servicos\analytics_converters.py tests\test_g2_analytics_extraction_20261202.py
# All checks passed! (exit 0)

.venv\Scripts\python.exe -m compileall -q servicos\analytics_service.py servicos\analytics_converters.py tests\test_g2_analytics_extraction_20261202.py
# OK
```

Prova de exports antes/depois por AST (`cmp_exports.py`): conjunto de nomes de
nível de módulo **idêntico** (removidos: [], adicionados: []); `_as_mapping`,
`_as_mapping_list`, `_as_float`, `_as_int`, `AnalyticsService` presentes nos dois.

## 4. Limites e bloqueios registrados

1. **34 falhas pré-existentes no working tree**, NÃO causadas por esta extração:
   o repositório tem alterações não commitadas de outros lotes (G3/G4/G5/F4 —
   `git status` mostra `app.py`, `nucleo/database.py`, `nucleo/migrations.py`,
   vários testes modificados por outros agentes). Prova: rodei
   `tests/test_analytics_service_lote6.py tests\test_lote14_residuais.py` com o
   `analytics_service.py` **original** (do backup) e com o **editado**: mesma
   lista de 34 falhas idênticas (`cmp_falhas.py`: "somente no editado: []",
   "identicos"). Sintomas: `sqlite3.IntegrityError: funcionarios: valor numerico
   fora da faixa permitida` e HTTP 400 em rotas de empresa/funcionários —
   incompatibilidade do estado concorrente, fora da minha reserva. **Nenhuma
   falha nova introduzida.**
2. **Suíte global não executada** (proibido nesta tarefa). Medições acima são de
   recortes.
3. **Resto da classe `AnalyticsService` (7.196 L) não extraído**: métodos
   acoplados a `get_db`/cache/modelos; `_DashboardCacheAdapter` depende de
   `CacheManager`. Próximos candidatos reais exigiriam injeção de dependências —
   fora do escopo desta extração mínima.
4. Uma leitura de `nucleo/database.py` durante edição concorrente de outro lote
   produziu `NameError: re` transitório no conftest; reexecução posterior passou
   (arquivo sendo reescrito por outro lote, fora da minha reserva — não editei).

## 5. Estado final

- `servicos/analytics_service.py`: 7.067 linhas (era 7.084), fachada reexportando
  os 4 helpers; classe intacta.
- `servicos/analytics_converters.py`: novo, 35 linhas.
- Teste novo verde; Ruff e compileall limpos nos 3 arquivos.
- Sem git (nenhum commit/push/PR), sem dados operacionais, sem serviços.

## 6. Integração independente pelo coordenador

- O recorte amplo inicial caiu de 34 para 3 falhas após a consolidação dos outros
  lotes. As três restantes tinham a mesma causa: o fixture de
  `tests/test_analytics_service_lote6.py` usava `carga_horaria=44`, inválido
  para jornada diária (`<=24`) e corretamente rejeitado pela migração 24.
- O dado sintético foi corrigido para `carga_horaria=8`, sem alterar os registros
  analíticos nem qualquer asserção. Os 3 testes passaram isoladamente.
- Repetição do recorte amplo completo: **199 passed em 265,75 s**, zero
  falhas/erros/skips, sem shims.
- Ruff e compileall da extração: limpos.
