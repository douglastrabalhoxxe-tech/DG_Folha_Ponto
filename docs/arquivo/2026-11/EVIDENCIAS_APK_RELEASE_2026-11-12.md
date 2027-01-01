# Evidências — recorte apk_release (2026-11-12)

## Unidade

`servicos/apk_release_service.py` (controle de release/aceite de APK) —
lote pós-gate APK indicado como "recortes restantes de release/tablet".

## O que estava documentado vs. encontrado

- `tests/test_apk_release_contracts.py` existia no projeto **sem evidência de
  execução**, criado após o gate APK (2026-11-12 11:33, gate encerrou 11:26) e
  fora de qualquer combinado/global medido.
- Primeira execução standalone: **4 failed / 6 passed** (2026-11-12 12:32:49).
  Causa comprovada: o arquivo não troca o banco ativo; usava o banco default
  da suíte (`bootstrap.db` sintético do sandbox do conftest), compartilhado por
  toda a sessão — vazamento de eventos entre testes (ids 1/2/3 reapareciam).
  Não era defeito da aplicação; era defeito do cenário (ausência da troca de
  banco por teste usada nos demais arquivos da suíte).
- Correção: fixture autouse `_fresh_db(tmp_path)` com
  `set_db_path_for_testing(tmp_path/"tablet.db")` + `init_db()`. Nenhuma regra
  de aplicação, autorização, cálculo ou criptografia foi alterada. Nenhuma
  asserção foi afrouxada; os cenários passaram a ser isolados por teste.
- Backup do arquivo antes da edição:
  `.opencode/safety/apk-release-contracts-20261112/test_apk_release_contracts.py.before`;
  SHA-256 antes `c7e5cdd2be9b08aefa475945f0b7c078d04427495538bab3a3cf94006862c3f8`;
  depois `1234295fc8d1370a64c91b91ea7addba45b5c65b2d8b6eedc798d852bbc069e3`.

## Testado (coordenador, sequencial; sem agentes)

Standalone (10 casos), exit=0, 12,10s:

| Módulo | Linhas | Branches |
|---|---:|---:|
| `servicos/apk_release_service.py` | **171/171** | **54/54** |

Combinado de integração com `test_android_apk_isolation.py`,
`test_cob_servicos_auxiliares.py`, `test_cob_servicos_diretos.py`,
`test_sqlite_isolation.py` e `test_vapid_isolation.py`:
**53 passed / 36,06s, zero falhas/erros/skips**, exit=0.

| Módulo no combinado | Linhas | Branches |
|---|---:|---:|
| `servicos/apk_release_service.py` | **171/171** | **54/54** |
| `servicos/android_apk_service.py` | **117/117** | **32/32** |

Essas configurações são medições de **recorte/combinado**, não métricas
globais. A canônica continua **v14** (88,0953% linhas / 77,0689% branches) até
uma global v15 ser medida e conferida.

Ruff do arquivo aprovado; `compileall` aprovado.

## Isolamento

- Basetemps novos/ausentes em ambas as execuções:
  `/tmp/opencode/pytest-apk-release-20261112-002`,
  `/tmp/opencode/pytest-apk-release-combined-20261112-003`.
- TMPDIR/COVERAGE_FILE/XDG_CACHE_HOME/PYTHONPYCACHEPREFIX exclusivos sob
  `/tmp/opencode/audit-apk-release-*-20261112-00{2,3}/`; datafile dentro do
  TMPDIR próprio; `PYTEST_ADDOPTS` vazio.
- Banco sintético por teste em `tmp_path`; nenhum acesso a `dados/`, backups ou
  serviços operacionais; sem fotos pessoais, credenciais ou Git.

## Limites e pendências

- Nenhuma global/v15 iniciada ainda neste checkpoint; 100% global segue aberto.
- O arquivo `tests/test_apk_release_contracts.py` passou a existir no lote
  somente após esta validação combinada; antes dela seu status era
  "implementado, não inspecionado/testado".
- Ressalvas históricas SQLite/VAPID mantidas; não abrir/limpar origens antigas.
- `rotas/tablet_rotas.py` (122/62) segue parcial fora deste recorte.
