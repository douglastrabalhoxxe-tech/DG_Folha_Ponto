# Evidência — Lote G2: extração da unidade de log de sincronização do tablet

**Data:** 2026-12-02  
**Unidade:** `servicos/tablet/sync.py` (extração de `servicos/tablet_piloto_service.py`)  
**Escopo:** extração mínima e coesa de `registrar_sync` + log de sincronização +
histórico de APK, preservando contrato público, assinatura, autoridade, cripto,
efeitos persistidos e importações externas.  
**Nada fora da reserva foi editado** (`app.py`, `nucleo/`, `modelos/`, `rotas/`,
testes existentes, `tests/conftest.py`, `CHANGELOG.md`, plano e arquivos F4/G2
analytics). Sem operação Git, sem dado real, sem serviço operacional.

---

## 1. Reserva e backup

| Item | Caminho |
|---|---|
| Fonte alterada | `servicos/tablet_piloto_service.py` |
| Pacote novo | `servicos/tablet/__init__.py`, `servicos/tablet/_shared.py`, `servicos/tablet/sync.py` |
| Teste novo | `tests/test_g2_tablet_sync_extraction_20261202.py` |
| Backup | `.opencode/safety/g2-tablet-sync-20261202/tablet_piloto_service.py.before` |
| Backup pós-extração | `.opencode/safety/g2-tablet-sync-20261202/tablet_piloto_service.py.after` |

Integridade verificada por SHA-256:

| Arquivo | SHA-256 |
|---|---|
| `tablet_piloto_service.py.before` | `B217D0F7E75B4944D1E3FDC0A7A2B2F77D708B3CBC2F78203111B2B63B1E53C7` |
| `tablet_piloto_service.py.after` | `FEF1378A693E7603A43E1D1FB0BBEB31F828784CEDC78BADAA0EC18CDF401832` |

O arquivo em `servicos/tablet_piloto_service.py` no encerramento tem o hash
`FEF1378A…` (igual ao backup `.after`).

## 2. Mapa AST das dependências (antes → depois)

Gerado por `.opencode/safety/g2-tablet-sync-20261202/ast_map.py`
(saida: `ast_map.txt`).

**Antes** — globals livres das funções movidas, dentro da fachada:

| Função (linha original) | Globals livres |
|---|---|
| `_sync_log_row_dict` (658) | `Record`, `_row_dict`, `decrypt_tablet_json` |
| `_required_sync_log_row_dict` (675) | `Record`, `_sync_log_row_dict` |
| `listar_sync_logs` (4642) | `Record`, `_required_sync_log_row_dict`, `get_tablet_conn`, `init_tablet_piloto_db` |
| `listar_apk_historico` (4708) | `Record`, `_required_row_dict`, `get_tablet_conn`, `init_tablet_piloto_db` |
| `_registrar_historico_apk` (5578) | `Mapping`, `_apk_publicado_info`, `_apk_status_dispositivo`, `sqlite3` |
| `registrar_sync` (5607) | `Mapping`, `Record`, `_apk_versao_payload`, `_buscar_dispositivo_autorizado`, `_log_auditoria`, `_normalizar_apk_tipo`, `_now_iso`, `_registrar_historico_apk`, `_required_sync_log_row_dict`, `_tablet_protected_column`, `encrypt_tablet_json`, `get_tablet_conn`, `init_tablet_piloto_db` |

**Depois** — classificação de cada dependência em `servicos/tablet/sync.py`:

| Dependência | Origem | Motivo |
|---|---|---|
| `Mapping`, `Record`, `sqlite3` | import direto / local | tipos e stdlib |
| `decrypt_tablet_json`, `encrypt_tablet_json` | import direto (`nucleo.tablet_data_crypto`) | mesma função importada pela fachada — objeto idêntico |
| `_row_dict`, `_required_row_dict`, `_now_iso`, `_tablet_protected_column`, `_apk_versao_payload`, `_normalizar_apk_tipo` | import direto (`servicos.tablet._shared`) | auxiliares puros, fonte única (sem duplicação) |
| `_buscar_dispositivo_autorizado` | **seam tardio** (fachada) | autoridade do dispositivo; a suíte monkeypatcha `svc._buscar_dispositivo_autorizado` |
| `init_tablet_piloto_db`, `get_tablet_conn` | **seam tardio** (fachada) | aliases da fachada; a suíte monkeypatcha `svc.init_tablet_piloto_db` e `svc.get_tablet_conn` |
| `_log_auditoria` | **seam tardio** (fachada) | escritor de auditoria compartilhado por todo o módulo |
| `_apk_publicado_info`, `_apk_status_dispositivo` | **seam tardio** (fachada) | dependem do alias `android_apk_info` da fachada, que a suíte monkeypatcha |
| `_registrar_historico_apk` | **seam tardio** (fachada) | o monkeypatch no reexport da fachada precisa continuar visível para `registrar_sync` |

### Seam tardio (decisão de desenho)

`servicos/tablet/sync.py` **não** importa a fachada no momento da importação.
As dependências acima marcadas como “seam tardio” são resolvidas em tempo de
chamada por `_facade()`:

```python
def _facade():
    return importlib.import_module("servicos.tablet_piloto_service")
```

Isso resolve simultaneamente:

1. **ausência de ciclo de import** — `servicos.tablet_piloto_service` importa
   `servicos.tablet.sync` no topo; `servicos.tablet.sync` só toca na fachada
   quando uma função é efetivamente chamada;
2. **preservação do monkeypatch** — a suíte substitui
   `svc.android_apk_info`, `svc.init_tablet_piloto_db`,
   `svc.get_tablet_conn` e `svc._buscar_dispositivo_autorizado`; como a
   resolução é por chamada, o comportamento observável é exatamente o mesmo
   de antes da extração (antes esses nomes eram resolvidos pelos globals do
   módulo da fachada).

Os dois casos acima são verificados por teste dedicado (§5).

## 3. Implementado

### 3.1 `servicos/tablet/__init__.py` (novo, 10 linhas)

Documentação do pacote. **Não** importa submodulos: a importação deve
ocorrer sob demanda para não criar ciclo com a fachada.

### 3.2 `servicos/tablet/_shared.py` (novo, 66 linhas)

Auxiliares puros compartilhados entre a fachada e a unidade extraída, com
**uma única fonte de verdade** (nada duplicado):

`_now_iso`, `_row_dict`, `_required_row_dict`, `_tablet_protected_column`,
`_normalizar_apk_tipo`, `_apk_versao_payload`.

A fachada passou a importar esses nomes dali; as ~100 chamadas internas
existentes continuam idênticas (mesmo objeto, mesmo comportamento).

### 3.3 `servicos/tablet/sync.py` (novo, 260 linhas)

Implementação movida da fachada:

| Símbolo | Linha no módulo novo | Visibilidade |
|---|---|---|
| `_sync_log_row_dict` | 46 | privado (reexportado) |
| `_required_sync_log_row_dict` | 63 | privado (reexportado) |
| `_registrar_historico_apk` | 70 | privado (reexportado) |
| `registrar_sync` | 106 | **público** |
| `listar_sync_logs` | 215 | **público** |
| `listar_apk_historico` | 234 | **público** |

SQL, ordem das operações, cálculo de `fim`, ramo de coluna protegida
(`detalhes_criptografados`/`tem_erro`), gravação da auditoria
(`entidade='sync'`, `acao='registrar'`) e registro do histórico de APK foram
**copiados sem alteração semântica**.

### 3.4 `servicos/tablet_piloto_service.py` (fachada, 5712 → 5475 linhas)

- Removidas as 6 definições movidas e as 6 definições de auxiliares puros que
  passaram a morar em `servicos/tablet/_shared.py`.
- Acrescentado o reexport:

```python
from servicos.tablet._shared import (
    _apk_versao_payload,  # noqa: F401 - reexport da fachada
    _normalizar_apk_tipo,
    _now_iso,
    _required_row_dict,
    _row_dict,
    _tablet_protected_column,
)
from servicos.tablet.sync import (
    _registrar_historico_apk,  # noqa: F401 - reexport da fachada
    _required_sync_log_row_dict,
    _sync_log_row_dict,  # noqa: F401 - reexport da fachada
    listar_apk_historico,  # noqa: F401 - reexport da fachada
    listar_sync_logs,  # noqa: F401 - reexport da fachada
    registrar_sync,  # noqa: F401 - reexport da fachada
)
```

`# noqa: F401` é o padrão já usado no repositório para reexports
(ex.: `scripts/linux/folha_ponto_tray.py:124`, `tests/test_fechamento_guiado_cobertura.py:121`).

### 3.5 `tests/test_g2_tablet_sync_extraction_20261202.py` (novo, 347 linhas, 10 testes)

1. `test_fachada_preserva_nomes_publicos_e_reexporta_sync` — identidade de
   objeto entre fachada e módulo novo (`facade.registrar_sync is sync.registrar_sync`).
2. `test_fachada_continua_exportando_os_nomes_privados_usados_pela_suite`.
3. `test_assinaturas_publicas_nao_mudam` — assinatura e defaults.
4. `test_registrar_sync_preserva_retorno_autoridade_e_efeitos` — recusa não
   grava nada; sucesso grava log, atualiza o dispositivo e grava auditoria.
5. `test_listagens_preservam_ordenamento_filtro_e_limite` — ordem `id DESC`,
   filtro por dispositivo, clamp de `limit`.
6. `test_registrar_sync_com_apk_preserva_historico_e_dispositivo`.
7. `test_seam_tardio_preserva_o_monkeypatch_da_autoridade`.
8. `test_seam_tardio_preserva_o_monkeypatch_do_catalogo_apk`.
9. `test_novo_modulo_nao_importa_a_fachada_e_tem_dependencias_limitadas` — AST.
10. `test_import_do_modulo_novo_nao_arrasta_a_fachada` — subprocesso: importar
    `servicos.tablet.sync` **não** importa `servicos.tablet_piloto_service`.

## 4. Inspecionado (sem execução)

- Importações externas da fachada permanecem válidas: `rotas/tablet_rotas.py`
  (`listar_sync_logs`, `listar_apk_historico`, `registrar_sync`),
  `servicos/apk_release_service.py` (`listar_apk_historico`),
  `servicos/portal_ponto_service.py` e demais rotas — todas continuam
  importando de `servicos.tablet_piloto_service`, que segue existindo.
- Nenhum outro arquivo do repositório importa os nomes movidos a partir de
  outra origem (verificado por `rg` sobre `servicos/`, `rotas/`, `modelos/`,
  `tests/`).
- A suíte referencia `svc._registrar_historico_apk`
  (`tests/test_tablet_service_lote8.py:388`), `svc._sync_log_row_dict` /
  `svc._required_sync_log_row_dict` (`tests/test_cov_a_tablet_piloto_helpers.py:352`),
  `svc._apk_versao_payload` (`tests/test_cov_a_tablet_piloto_helpers.py:683`),
  `svc._apk_publicado_info` (`tests/test_cov_a_tablet_piloto_helpers.py:594`,
  `tests/test_lote14_residuais.py:3909`) — todos continuam exportados.
- Ambiente: o bloqueio de import do `nucleo/database_validation.py`
  (escape duplo em caminhos Windows, de outra unidade) foi **corrigido por
  aquela unidade** antes da retomada; o `pytest` voltou a iniciar
  normalmente. Nenhum arquivo de `nucleo/` foi tocado por esta unidade.

## 5. Testado

### 5.1 Caracterização “antes” (fachada original restaurada do backup)

Comando (fachada original = `tablet_piloto_service.py.before`):

```
.venv\Scripts\python.exe -m pytest \
  "tests/test_analytics_pequenos_pg2_lote6.py::test_anomalias_gps_protegido" \
  "tests/test_g2_tablet_sync_extraction_20261202.py::test_registrar_sync_preserva_retorno_autoridade_e_efeitos" \
  "tests/test_g2_tablet_sync_extraction_20261202.py::test_listagens_preservam_ordenamento_filtro_e_limite" \
  "tests/test_g2_tablet_sync_extraction_20261202.py::test_registrar_sync_com_apk_preserva_historico_e_dispositivo" \
  "tests/test_g2_tablet_sync_extraction_20261202.py::test_seam_tardio_preserva_o_monkeypatch_da_autoridade" \
  "tests/test_g2_tablet_sync_extraction_20261202.py::test_seam_tardio_preserva_o_monkeypatch_do_catalogo_apk" \
  -q --no-header -p no:cacheprovider
```

**Resultado: 6 passed em 15,69 s** (1 teste de provisionamento do keyring +
5 testes de caracterização).

> O teste `test_analytics_pequenos_pg2_lote6.py::test_anomalias_gps_protegido`
> entra no recorte porque é ele que provisiona o keyring sintético
> (`FOLHA_PONTO_TABLET_DATA_KEY_FILE`) exigido pelos cenários de coluna
> criptografada. Sem ele, esses cenários falham **tanto antes quanto depois**
> da extração (ver §5.4).

### 5.2 Caracterização + tablet (pós-extração)

```
.venv\Scripts\python.exe -m pytest \
  "tests/test_analytics_pequenos_pg2_lote6.py::test_anomalias_gps_protegido" \
  tests/test_g2_tablet_sync_extraction_20261202.py \
  tests/test_cob_tablet_servicos.py \
  tests/test_cov_a_tablet_piloto_admin.py \
  tests/test_cov_a_tablet_piloto_restante.py \
  tests/test_tablet_service_lote8.py \
  tests/test_cov_a_tablet_piloto_helpers.py \
  -q --no-header -p no:cacheprovider
```

**Resultado: 94 passed em 64,52 s.**

### 5.3 Recorte tablet amplo (pós-extração)

```
.venv\Scripts\python.exe -m pytest \
  "tests/test_analytics_pequenos_pg2_lote6.py::test_anomalias_gps_protegido" \
  tests/test_g2_tablet_sync_extraction_20261202.py \
  tests/test_cob_tablet_servicos.py \
  tests/test_cov_a_tablet_piloto_admin.py \
  tests/test_cov_a_tablet_piloto_restante.py \
  tests/test_tablet_service_lote8.py \
  tests/test_cov_a_tablet_piloto_helpers.py \
  tests/test_cov_a_tablet_piloto_batidas.py \
  tests/test_cov_a_tablet_piloto_devices.py \
  tests/test_apk_release_contracts.py \
  tests/test_cob_kiosque_e2e.py \
  tests/test_cob_tablet_fluxo.py \
  tests/test_cob_tablet_biometria.py \
  tests/test_cob_tablet_avancado.py \
  tests/test_cob_tablet_batida_branches.py \
  "tests/test_lote14_residuais.py::test_apk_publicado_info_fallback" \
  tests/test_lote18_v26_100.py \
  tests/test_cob_offline_validacao.py \
  tests/test_cob_offline_provisionamento.py \
  tests/test_cov_a_kiosk_offline_validation_errors.py \
  -q --no-header -p no:cacheprovider --tb=short
```

**Resultado: 198 passed em 196,64 s** (0 falhas, 0 erros, 0 skips).

### 5.4 A/B controlado do conjunto amplo (falhas pré-existentes)

Mesmo conjunto do §5.3 **mais** `tests/test_tablet_rotas_cobertura.py` e
`tests/test_cob_tablet_http_rotas.py`, executado duas vezes: uma com a
fachada original restaurada do backup e outra com a versão extraída.

| Rodada | Resultado | Duração |
|---|---|---|
| **antes** (fachada original) | 69 failed / 205 passed | 363,89 s |
| **depois** (fachada extraída) | 69 failed / 205 passed | 520,55 s |

Comparação do conjunto de IDs reprovados (`before_failed_ids.txt` vs
`after_failed_ids.txt`): **IDENTICAL_FAILED_SET** (69 IDs, correspondência
literal). As falhas são **pré-existentes** e reproduzem isoladamente
(`tests/test_tablet_rotas_cobertura.py`: 66 failed / 22 passed **antes e
depois**; `tests/test_cob_tablet_http_rotas.py`: 3 failed / 1 passed **antes e
depois**). Não decorrem da extração — são consequência das alterações em
curso de outras unidades (`app.py`, `nucleo/database.py`,
`nucleo/migrations.py`), fora da reserva desta unidade.

Diagnóstico do sintoma (uma amostra, `test_resumo_e_sync_log_ok`): a falha
ocorre na camada HTTP de autenticação — `assert 401 == 200` na chamada
`GET /api/tablet-piloto/resumo` com o helper legado `_admin_web()` — antes
de qualquer código de sincronização ser executado. As 69 falhas foram
reexecutadas após as outras unidades consolidarem seus commits e **permaneceram
idênticas** (69 failed / 23 passed), confirmando que são uma incompatibilidade
pré-existente dos helpers de sessão desses arquivos legados e não uma
regressão da extração.

### 5.5 Cobertura da unidade extraída (recorte, não global)

```
.venv\Scripts\python.exe -m pytest \
  "tests/test_analytics_pequenos_pg2_lote6.py::test_anomalias_gps_protegido" \
  tests/test_g2_tablet_sync_extraction_20261202.py \
  tests/test_cov_a_tablet_piloto_restante.py \
  tests/test_cov_a_tablet_piloto_admin.py \
  tests/test_tablet_service_lote8.py \
  tests/test_cov_a_tablet_piloto_helpers.py \
  --cov=servicos.tablet --cov-branch --cov-report=term-missing \
  -q --no-header -p no:cacheprovider
```

**86 passed em 58,07 s.**

| Módulo | Stmts | Miss | Branch | BrPart | Cobertura |
|---|---:|---:|---:|---:|---|
| `servicos/tablet/__init__.py` | 0 | 0 | 0 | 0 | 100% |
| `servicos/tablet/_shared.py` | 30 | 0 | 10 | 0 | **100%** |
| `servicos/tablet/sync.py` | 77 | 0 | 18 | 0 | **100%** |

> Métrica **de recorte**. Não substitui a cobertura global canônica.

### 5.6 Superfície de API da fachada (antes vs depois)

`.opencode/safety/g2-tablet-sync-20261202/facade_api_diff.py`
(saida: `facade_api_diff.txt`) carrega a versão original do backup e a versão
atual e compara `vars()`:

- **nomes antes: 244 / nomes depois: 245**
- **removidos: 0** — nenhum nome público ou privado sumiu da fachada;
- **adicionados: 1** — apenas `__cached__` (atributo interno do carregamento,
  não é API);
- assinatura **igual** (`inspect.signature`) para `registrar_sync`,
  `listar_sync_logs`, `listar_apk_historico`, `_registrar_historico_apk`,
  `_sync_log_row_dict`, `_required_sync_log_row_dict`, `_apk_versao_payload`,
  `_normalizar_apk_tipo`, `_now_iso`, `_row_dict`, `_required_row_dict`,
  `_tablet_protected_column`.

### 5.7 Estático

```
.venv\Scripts\ruff.exe check servicos/tablet_piloto_service.py servicos/tablet/ \
  tests/test_g2_tablet_sync_extraction_20261202.py
```
→ **All checks passed!**

```
.venv\Scripts\python.exe -m compileall -q servicos/tablet_piloto_service.py \
  servicos/tablet/ tests/test_g2_tablet_sync_extraction_20261202.py
```
→ exit 0.

Ruff global (`app.py nucleo modelos servicos rotas tests`): **12
diagnósticos**, todos em arquivos de **outras unidades**
(`rotas/config_rotas.py`, `tests/test_apidocs_acesso.py`,
`tests/test_cov_a_funcionarios_portal_completo.py`,
`tests/test_cov_a_ponto_rotas_completo.py`,
`tests/test_cov_a_tablet_data_migration.py`,
`tests/test_migracoes_transacionais.py`,
`tests/test_tablet_crypto_fault_contracts.py`) — **nenhum** nos arquivos
desta unidade.

## 6. Limites e ressalvas

1. **Não foi executada a suíte global** — prohibited pelo pedido. As métricas
   acima são de recorte.
2. As 69 falhas do §5.4 são **pré-existentes** no working tree atual e
   pertencem a outras unidades; o conjunto reprovado é idêntico antes e
   depois desta extração (e permanece idêntico após as outras unidades
   consolidarem seus commits).
3. A unidade extraída **depende da fachada** em tempo de chamada (seam
   tardio) para 7 colaboradores. Isso é deliberado: preserva o monkeypatch
   observável e evita ciclo de import. O custo é que
   `servicos/tablet/sync.py` não é utilizável isoladamente da fachada — o que
   é coerente com a regra da casa (“a fachada é o ponto de entrada”).
4. Os helpers puros `_now_iso`, `_row_dict`, `_required_row_dict`,
   `_tablet_protected_column`, `_normalizar_apk_tipo` e `_apk_versao_payload`
   foram movidos para `servicos/tablet/_shared.py`. Nenhum teste existente
   monkeypatcha esses nomes, portanto o comportamento observável é inalterado;
   ainda assim, a mutação do global da fachada deixa de ser observável por
   código que não usa a fachada.
5. Não houve alteração de regra de negócio, cálculo de ponto, autorização,
   criptografia, schema, migração ou dado operacional.
6. `.opencode/ownership.json` não foi alterado (fora da reserva; nenhuma
   falha de modelo/cota ocorreu nesta unidade).

## 7. Próximo passo

A extração deixa a fachada com 5475 linhas e um núcleo de sync isolado e
testado. Candidatos naturais para a próxima unidade, na mesma linha:

- `servicos/tablet/dispositivos.py` — `criar_dispositivo`,
  `parear_dispositivo`, `_buscar_dispositivo_autorizado`,
  `validar_dispositivo_pareado`;
- `servicos/tablet/batidas.py` — `registrar_batida`, `registrar_lote_batidas`,
  `atualizar_revisao_batida`.

Ambos exigem o mesmo cuidado: identificar por AST quais helpers precisam do
seam tardio e characterizar o comportamento **antes** de mover o código.

## 8. Integração independente pelo coordenador

- Os dois arquivos que antes acumulavam as 69 falhas HTTP passaram separadamente:
  **92 passed em 203,18 s**.
- Repetição do recorte amplo completo (§5.3 + os dois arquivos):
  **290 passed em 382,50 s**, zero falhas/erros/skips, sem shims.
- Os `noqa: F401` da fachada foram substituídos por atribuições explícitas de
  reexport; a identidade dos objetos e os 10 testes de caracterização foram
  revalidados (**10 passed em 11,73 s**), com Ruff/compileall limpos.
