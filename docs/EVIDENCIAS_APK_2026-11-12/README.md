# Evidências — gate de isolamento APK (2026-11-12)

## Resultado

- Recorte combinado: **69 passed**, zero falhas/erros/skips, **72,80s**, exit=0.
- JUnit: **69/0/0/0**, 72,883s.
- Execução única e sequencial pelo coordenador; nenhum subagente, Git, deploy,
  serviço operacional ou dado real.
- Basetemp novo/ausente: `/tmp/opencode/pytest-apk-isolation-20261112-006`.
- Diretório exclusivo: `/tmp/opencode/audit-apk-isolation-20261112-006/`.

## Cobertura do recorte — não global

| Módulo | Linhas | Branches |
|---|---:|---:|
| `servicos/android_apk_service.py` | **117/117** | **32/32** |
| `servicos/apk_release_service.py` | 110/171 | 24/54 |
| `rotas/tablet_rotas.py` | 468/723 | 85/186 |

Zeros exclusões novas. O 100% é somente de `android_apk_service.py` neste
recorte; a canônica global continua v14: 88,0953% linhas / 77,0689% branches.

## Testes novos

`tests/test_android_apk_isolation.py` com 25 casos: pinagem pré-coleta e por
teste, catálogo sintético, Asset Links válido/ausente/inválido, fallbacks,
MIME/limite, APK ausente/ilegível, rollback/monitoramento, serialização,
candidato fora do catálogo, caminho relativo, tipo inválido, `version_code`
inválido e erro de `stat`.

## Correções de cenário

- Pinagem comparava `_COLLECTION_BASE.parent.name`; corrigido para
  `_COLLECTION_BASE.name`.
- APK externo empatava em versão com o catálogo; passou a `10.0.0-interno.100`.
- Asset Links com fingerprints string precisava estar em lista para alcançar
  a validação de fingerprints; payload corrigido.
- Ordem esperada de `android_apk_publicados()` é `["ponto", "portal"]`.

Nenhuma alteração de código de aplicação foi feita para satisfazer testes.

## Artefatos

- `pytest.log`, `pytest.xml`, `coverage.json`, `pytest.exit`, `summary.json`.
- `SHA256SUMS` inclui `tests/conftest.py`, o teste novo, os três módulos medidos
  e o backup do `conftest.py`.
- Backup do conftest anterior:
  `.opencode/safety/apk-isolation-20261112/conftest.py.before`.

## Limites

- `apk_release_service.py` e `rotas/tablet_rotas.py` permanecem parciais.
- A origem real `runtime/apk/` e `config/android_assetlinks.json` não foi lida,
  limpa ou usada como fixture; somente metadados de diretório foram listados.
- As ressalvas históricas SQLite/VAPID continuam válidas.
- Não iniciar suíte global/v15 nem declarar 100% global sem nova medição.
