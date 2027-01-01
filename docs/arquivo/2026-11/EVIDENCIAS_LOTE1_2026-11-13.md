# Evidências — Lote 1 de cobertura pós-v20 (2026-11-13)

> **Estado:** implementado e testado isoladamente (recortes), pendente de **uma
> execução global v21** para publicar novos percentuais. A cobertura canônica
> permanece **v20** (`docs/coverage.json`); nenhum percentual global novo é alegado.

## Objetivo

Reduzir as maiores lacunas de cobertura do relatório v20 (`docs/coverage_full_2026-11-12_v20.json`)
nos quatro módulos mais críticos de rotas administrativas, sem alterar
nenhuma regra de negócio nem dados operacionais.

## Arquivos alterados/criados

| Arquivo | Tipo | Testes novos |
|---|---|---|
| `tests/test_relatorios_cobertura_lote2.py` | novo | 32 |
| `tests/test_config_rotas_cobertura.py` | estendido | +37 |
| `tests/test_funcionarios_rotas_cobertura.py` | estendido | +48 |
| `tests/test_vales_rotas_cobertura.py` | novo | 34 |

Total: **151 casos novos**. Todos os recortes passaram (ver seção “Verificação”).

## Resultado por módulo (vs. lacunas v20)

| Módulo | Linhas faltantes v20 | Ainda faltantes | Status |
|---|---:|---:|---|
| `rotas/relatorios_rotas.py` | 67 | **0** | 100% das lacunas v20 cobertas |
| `rotas/config_rotas.py` | 88 | **2** | 2 linhas de `_resolve_backup_restore_path` (ver abaixo) |
| `rotas/funcionarios_rotas.py` | 85 | **16** | todas comprovadamente inalcançáveis (ver abaixo) |
| `rotas/vales_rotas.py` | 74 | **3** | todas inalcançáveis (ver abaixo) |

## Linhas comprovadamente inalcançáveis (documentadas, sem exclusão)

Nenhuma destas linhas recebeu pragma/exclusão nova; elas permanecem como
ramificações não cobertas na v20 e são documentadas aqui.

### `rotas/config_rotas.py` (2)

- **236–237** (`candidate.relative_to(root)` → `return None`): `raw` já passou por
  validação de `"/"`, `"\\"`, `raw != Path(raw).name`, e `candidate = root / raw` é
  sempre descendente de `root`; a exceção `ValueError` não pode ocorrer por este
  caminho. Defesa em profundidade.

### `rotas/funcionarios_rotas.py` (16)

- **1920, 2017, 2067, 2426** (`if X is None: return api_error(...)` logo após
  `if err: return err`): quando `err` é `None`, `_portal_api_fid_and_period()`
  garante `fid`/`mes`/`ano` não nulos; a ramificação é inalcançável.
- **1982**: idem em `api_portal_home` (mesma construção).
- **2517** (`if fid is None or username is None` em `/api/portal/onboarding`):
  `_portal_api_identity()` só retorna `(fid, username, None)` quando ambos existem;
  inalcançável após `if identity_error: return identity_error`.
- **2460** (`if fid is None` em `/api/portal/perfil`): inalcançável pelo mesmo
  motivo.
- **2881, 2906, 2931, 3001, 3148, 3211**: `if not fid: return redirect(...)` nas
  páginas do portal imediatamente após `_resolve_funcionario_app_fid`, que **sempre**
  retorna `denied` (redirect) quando o fid da sessão é falsy; a linha seguinte
  nunca executa.
- **3019** (`detalhe = None` ao detectar contestacao de outro funcionário):
  `get_contestacao` é fail-closed e retorna `None` para contestacoes fora do
  escopo do solicitante, então o guard `if detalhe and ...funcionario_id != fid`
  nunca é verdadeiro no caminho portal; código morto na prática.
- **3081**: `if not fid: return redirect(...)` em `/app/funcionario/espelho`
  (mesmo padrão `_resolve_funcionario_app_fid`).

### `rotas/vales_rotas.py` (3)

- **176**: `_list_vales` → `if session_funcionario_id is None: return None` —
  `_is_employee_self_access()` já exige `session["funcionario_id"]` verdadeiro;
  inalcançável.
- **501**: mesmo padrão em `/api/v1/vales` (override de self-access do portal).
- **677**: `if not _can_manage_vales() and (...): return access_denied(...)` em
  `/recibo/vale/<id>` — `get_vale_by_id` é fail-closed (`force_all=False` e
  `funcionario_id` diferente → `None` → 404), então a ramificação de 403 do recibo
  não pode ser alcançada sem gestão; legado de defesa em profundidade.

## Como verificar

```bash
cd /home/<usuário>/Projetos/DG_Folha_Ponto
FOLHA_PONTO_DISABLE_REDIS=1 .venv/bin/python -m pytest \
  tests/test_relatorios_cobertura_lote2.py \
  tests/test_config_rotas_cobertura.py \
  tests/test_funcionarios_rotas_cobertura.py \
  tests/test_vales_rotas_cobertura.py -q
```

Os dois arquivos estendidos também foram combinados com seus pares pré-existentes
(`test_cob_*`) nos recortes de validação desta leva, todos verdes.

## Limites e próximos passos

- **Canônica permanece v20**: nenhuma percentagem global nova é declarada até
  uma execução v21 completa (≈65–75 min) com fontes congeladas.
- Os quatro módulos ficam sem nenhuma lacuna alcançável via HTTP conhecida;
  as linhas listadas acima e a matemática de branches parciais exigem uma
  análise via relatório de cobertura com `missing_branches` antes da v21.
- Próximo lote sugerido (lacunas v20, linhas/branches): `servicos/analytics_service.py`,
  `nucleo/signature_photo_crypto.py`, `rotas/api_v1_cadastros_rotas.py`, `app.py`.
