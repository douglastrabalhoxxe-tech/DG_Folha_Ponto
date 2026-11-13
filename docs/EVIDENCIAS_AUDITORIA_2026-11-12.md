# Evidências da sessão — cobertura DG Folha Ponto (2026-11-12)

> Consolidação dos recortes executados nesta sessão, em preparação para o push
> da branch `feature/cobertura-100`. Cada evidência lista o módulo, comando,
> resultado e o recorte medido (não global).

## Sumário executivo

- **Global v18 aprovada:** 1.574 passed / 0 failures/errors/skipped, 4156,4s;
  fontes inalteradas; **90,65%** linhas (24.391/26.906) e **81,54%** branches
  (6.367/7.808). Artefatos: `docs/coverage_full_2026-11-12_v18.json` e
  `docs/pytest_full_2026-11-12_v18.xml`.
- **Global v19 (em execução):** 1.590 testes coletados (1.574 v18 + 16
  `tests/test_relatorios_erros_cobertura.py`); destinos
  `docs/coverage_full_2026-11-12_v19.json` e `docs/pytest_full_2026-11-12_v19.xml`;
  wrapper `/tmp/opencode/run_audit_v19_20261112.py`.
- **Bug corrigido (reproduzido):** `/api/tablet-piloto/batidas/lote` fazia
  `item.get("status")` após o DTO já tolerar itens não-dict → 500 para portal;
  agora `isinstance(item, dict) and int(item.get("status") or 0) == 503`;
  backup `.opencode/safety/tablet-lote-retry-20261112/tablet_rotas.py.before`.
- **Dados pessoais removidos:** `documentação/` (223 PDFs de indivíduos) e
  `dados/assinaturas_espelho/` (fotos cifradas); banco operacional `dados/`
  preservado; `runtime/` preservado (chaves/APKs ativos).
- **Subdomínio operacional removido:** `grupo.alemaq.com.br` → `example.com`
  (código, docs, configuração, scripts, Android, assetlinks).
- **Repositório privado criado:** `douglastrabalhoxxe-tech/DG_Folha_Ponto`;
  commit inicial + commit de governança. Fluxo de PR gravado em
  `docs/GOVERNANCA_GITHUB.md`.

## Por lote (módulo / arquivo de teste / casos / combinado)

| Módulo | Arquivo de teste | Casos | Combinado | Cobertura combinada |
|---|---|---|---|---|
| `rotas/auth_rotas.py` | `tests/test_auth_rotas_cobertura.py` | 60 | 72 passed | 419/434 (94,67%) linhas / 96/110 branches |
| `rotas/dashboard_rotas.py` | `tests/test_dashboard_rotas_cobertura.py` | 42 | 54 passed | 305/372 (78,21%) linhas / 97/142 branches |
| `rotas/tablet_rotas.py` | `tests/test_tablet_rotas_cobertura.py` | 88 | 107 passed | 676/723 (93,40%) linhas / 173/186 branches |
| `rotas/relatorios_rotas.py` | `tests/test_relatorios_rotas_cobertura.py` | 29 | 44 passed | 384/520 (71,58%) linhas / 87/138 branches |
| `rotas/relatorios_rotas.py` (erros) | `tests/test_relatorios_erros_cobertura.py` | 16 | 63 passed | 431/520 (80,85%) linhas / 101/138 branches |
| `rotas/config_rotas.py` | `tests/test_config_rotas_cobertura.py` | 25 | 50 passed | 424/536 (76,15%) linhas / 141/206 branches |
| `servicos/monitoring_service.py` | `tests/test_monitoring_service_cobertura.py` | 21 | 26 passed | 483/551 (83,96%) linhas / 72/110 branches |
| `rotas/funcionarios_rotas.py` | `tests/test_funcionarios_rotas_cobertura.py` | 13 | 36 passed | 1440/1626 (86,08%) linhas / 385/494 branches |
| `app.py` | `tests/test_app_cobertura.py` | 23 | 37 passed | 446/564 (75,97%) linhas / 104/160 branches |
| `servicos/push_notification_service.py` | (coberto em lotes) | n/d | n/d | 363/364 linhas / 105/106 branches |
| `servicos/push_notification_service.py` | (combinado portal) | n/d | n/d | 363/364 linhas, 105/106 branches |
| `nucleo/signature_photo_crypto.py` | (lotes fotos) | n/d | n/d | 477/477 linhas (100%) / 186/186 branches |
| `servicos/kiosk_offline_facial_service.py` | (lotes tablet) | n/d | n/d | 518/518 linhas (100%) / 200/200 branches |
| `servicos/reconhecimento_facial_service.py` | (lotes facial) | n/d | n/d | 388/388 linhas (100%) / 120/120 branches |
| `servicos/portal_ponto_service.py` | (lotes portal) | n/d | n/d | 98/98 linhas (100%) / 32/32 branches |
| `servicos/portal_solicitacoes_service.py` | (lotes portal) | n/d | n/d | 178/178 linhas (100%) / 48/48 branches |
| `servicos/assinatura_foto_migration_service.py` | (lotes fotos) | n/d | n/d | 477/477 linhas (100%) / 186/186 branches |

## Dados e proteção

- `.env`, `config.ini`, `runtime/keys/`, `android/*/local.properties` com a
  senha do keystore: fora do git via `.gitignore`;
- `dados/` (banco operacional, fotos, backups) preservado no disco, fora do git;
- `runtime/` preservado (APKs, chaves Web Push/Assinatura);
- `tests/conftest.py` corrige caminhos sintéticos pré-coleta + por teste
  (VAPID + SQLite); `tests/_sqlite_safety.py` bloqueia conexão SQLite fora do
  TMPDIR próprio;
- dados VAPID sintéticos: `FOLHA_PONTO_VAPID_PUBLIC` / `FOLHA_PONTO_VAPID_PRIVATE`.

## Artefatos duráveis

- `docs/EVIDENCIAS_*_2026-11-12/` — evidências por lote (README + SHA256SUMS);
- `.opencode/safety/*-20261112/` — cópias pré-lote (tablet_piloto_service.py,
  push_notification_service.py, apk_release_service.py, android_apk_service.py);
- `docs/coverage_full_2026-11-12_v17.json`, `v18.json`, `v19.json` (pendente);
- `docs/coverage.json` — canônica atual.

## Arquivos modificados nesta sessão

- `rotas/tablet_rotas.py` — `isinstance(item, dict)` no Retry-After (corrige 500)
- `servicos/android_apk_service.py` — `package_id` → `com.example.folhaponto`
- `scripts/linux/*` — novos (CLI, tray, unit, instalador, .desktop)
- `docs/GOVERNANCA_GITHUB.md` — nova governança
- `.github/pull_request_template.md` — novo
- `SECURITY.md` — novo
- `README.md` — estado atual + Linux + v18 + v19 pendente
- `AGENTS.md` — registro do estado atual
- `docs/HANDOFF_SESSAO_2026-11-12.md` — handoff consolidado
- `docs/RETOMADA_2026-11-12.md` — seção de estado atual no topo
- `docs/PLANO_COBERTURA_100.md` — lotes de 100%
