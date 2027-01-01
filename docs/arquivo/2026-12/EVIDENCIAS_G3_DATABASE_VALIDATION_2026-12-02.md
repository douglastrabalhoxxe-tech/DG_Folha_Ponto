# Evidência — Lote G3: correção de validação e extração coesa de banco

**Data:** 2026-12-02
**Lote:** G3 (extração coesa `nucleo/database.py` → `nucleo/database_validation.py` + correção de regressão de boot)
**Agente:** único (coordenador), sem subagentes, sem Git/commit/push/PR, sem dados/serviços operacionais.

## Implementado

1. **Correção de regressão de boot** em `nucleo/database_validation.py`
   (`validate_managed_path`):
   - Literal do conjunto de separadores absolutos corrigido:
     `{"\\", "/"}` (separador absoluto com **uma** barra) no lugar do literal
     corrompido `{"\\\\", "/"}` (barra **dupla**), que rejeitava todo caminho
     absoluto com barra — incluindo o caminho padrão do banco
     (`<pasta do sistema>/dados/folha_ponto.db`) com `ValueError: O caminho deve
     ser absoluto.`.
   - O literal correto restaura o boot sem aceitar caminhos relativos. Na revisão
     de integração, o contrato original foi preservado: relativo continua sendo
     recusado com `O caminho deve ser absoluto`, e a resolução para absoluto só
     ocorre depois dessa validação. Traversal (`..`) e prefixos UNC/device
     (`\\`, `//`, `\\?\`, `\\.\`) continuam recusados.
2. **Grupo coeso preservado** em `nucleo/database_validation.py`:
   `validate_managed_path`, `validate_sql_identifier` e helper interno
   `_approved_path_roots`.
3. **Reexportações e contrato em `nucleo/database.py`**:
   - `from nucleo.database_validation import validate_managed_path,
     validate_sql_identifier` (já existentes no working tree).
   - Nenhum `__all__` restritivo foi mantido (a integração removeu a declaração
     introduzida pelo agente para não alterar imports por wildcard).
   - Novo helper `_approved_path_roots` em `nucleo/database.py` que delega para
     `nucleo.database_validation._approved_path_roots()` em tempo de chamada,
     preservando o contrato de monkeypatch no namespace `nucleo.database`.
4. **Import removido como regressão latente**: `import re` ausente em
   `nucleo/database.py` (usado em `_INSERT_COLUMNS_RE`) — exposto apenas após a
   correção da validação de boot, que passou a liberar a execução até a linha
   seguinte.

## Inspecionado

- Contrato HEAD (`nucleo/database.py`, antes da extração): separador absoluto
  com uma barra (`{"\\", "/"}`) e guard de prefixo com 16 ocorrências de barra no
  source (literals `"\\\\"`, `"\\\\?\\\\"`, `"\\\\.\\\\"`); working tree apresentava
  20 ocorrências no guard e 4 no conjunto de separadores — corrigidas.
- `tests/test_lote14_residuais.py::test_database_config_sem_path` requer que o
  helper `_approved_path_roots` continue consultável via `nucleo.database`;
  o design de delegação restaura esse contrato sem editar testes existentes.
- `tests/test_database_cobertura.py` (`test_approved_path_roots_default/custom`) e
  `tests/test_unitarios.py::test_validate_managed_path_db` seguem como contrato.

## Testado

### Implementado (novo)

- `tests/test_g3_database_validation_20261202.py` (9 casos):
  - boot/import subprocess sem `FOLHA_PONTO_DB`/`FOLHA_PONTO_BACKUP_DIR`/
    `FOLHA_PONTO_ALLOWED_PATH_ROOTS`: exit 0, sem `ValueError: O caminho deve ser
    absoluto`.
  - boot/import subprocess com `FOLHA_PONTO_DB` absoluto contendo barra:
    exit 0, sem rejeição.
  - `validate_managed_path` rejeita caminho relativo, preservando o contrato
    original; o boot padrão absoluto continua aceito.
  - rejeição de traversal (`../etc/passwd`).
  - rejeição de fora das raízes aprovadas.
  - rejeição de banco apontando para diretório existente.
  - `validate_sql_identifier` válido/inválido.
  - paridade de exports entre `nucleo.database` e `nucleo.database_validation`.
  - patch do helper via `nucleo.database` permanece efetivo.

### Recut executado (todos verdes)

```bash
.venv/Scripts/python.exe -m pytest -q \
  tests/test_database_cobertura.py tests/test_test_database_lifecycle.py \
  tests/test_unitarios.py tests/test_boot.py \
  tests/test_g3_database_validation_20261202.py \
  tests/test_lote14_residuais.py -k "database or validate or boot or identifier"
```

**Resultado:** 47 passed / 0 failed / 0 errors / 0 skipped (47 selecionados;
cobertura anterior: 44 passed nos arquivos principais + 3 db-boundary do lote 14).

### Comando de recut principal executado isolado

```bash
.venv/Scripts/python.exe -m pytest -q \
  tests/test_database_cobertura.py tests/test_test_database_lifecycle.py \
  tests/test_unitarios.py tests/test_boot.py tests/test_g3_database_validation_20261202.py
```

**Resultado:** 44 passed / 0 failed / 0 errors / 0 skipped.

### Estáticos

```bash
.venv/Scripts/ruff.exe check nucleo/database_validation.py nucleo/database.py tests/test_g3_database_validation_20261202.py
.venv/Scripts/python.exe -m compileall -q nucleo/database_validation.py nucleo/database.py tests/test_g3_database_validation_20261202.py
```

**Resultado:** Ruff — "All checks passed!"; compileall — OK.

## Evidências

- Backups (antes das correções) em `.opencode/safety/g3-database-validation-20261202/`:
  `database.py.before`, `nucleo_database_validation.py.before`,
  `nucleo_DatabaseValidator.py.before` (SHA-256 registrados no momento da cópia).
- Causa raiz confirmada por diff com `HEAD` (`git show HEAD:nucleo/database.py`):
  working tree com `import re` ausente e literal de separador corrompido.
- A correção foi aplicada e o boot (`import nucleo.database` / `create_app`)
  voltou a resolver o caminho padrão sem `ValueError: O caminho deve ser absoluto.`

## Limites

- Não foi executada suíte global completa neste lote (fora do escopo pedido).
- Os testes novos usam DB sintético via helpers existentes; subprocess de boot usa
  filesystem temporário apenas para o caminho absoluto validado.
- `nucleo/DatabaseValidator.py` era um script one-off com caminho absoluto que
  reescrevia `database.py` e removeu `import re`. Após confirmar backup em
  `.opencode/safety`, o coordenador o removeu da árvore de trabalho; ele não
  será versionado.
- Nenhum arquivo de aplicação fora do grupo reservado (`app.py`,
  `nucleo/migrations.py`, modelos/servicos/rotas, `tests/conftest.py`,
  CHANGELOG, plano) foi editado neste lote.

## Pendências

- Nenhuma para o escopo G3; suíte global permanece pendente de nova medição
  (não foi executada).

## Integração independente pelo coordenador

- Revisão adicional preservou a recusa de caminhos relativos e removeu o
  `__all__` restritivo introduzido pelo agente.
- Mesma suíte de database/G3, sem shims: **47 passed, 112 deselected em 15,58 s**.
- Depois dessa restauração, os recortes bloqueados de G4+G5 (**111 passed**) e
  F4 (**143 passed**) também foram executados com sucesso sem shims.
- Ruff e compileall dos arquivos da extração: limpos.
