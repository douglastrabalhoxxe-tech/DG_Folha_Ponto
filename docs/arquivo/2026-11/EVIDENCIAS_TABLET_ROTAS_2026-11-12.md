# Evidências — lote tablet_rotas (2026-11-12)

Módulo: `rotas/tablet_rotas.py`. Coordenado, sequencial, sem agentes.

## Bug corrigido (aplicação, reproduzido)

`/api/tablet-piloto/batidas/lote`: após `_resultado_lote_portal_dto` tolerar
itens não-dict em `resultados`, o bloco `Retry-After: 3` fazia
`item.get("status")` e quebrava com `AttributeError` (500). Correção mínima:
`isinstance(item, dict) and int(item.get("status") or 0) == 503`. Backup/hash
em `.opencode/safety/tablet-lote-retry-20261112/tablet_rotas.py.before`
(SHA-256 4b62b4f0…). Nada mais mudou no módulo.

## Implementado

`tests/test_tablet_rotas_cobertura.py` (**88 casos**): negação 403 de ~36
rotas administrativas para usuário web sem `tablet.manage` (sessão real
sobrevive ao login via `ponto.view`); fluxo portal em `/tablet/ponto` e de
batida/recibo/lote com DTO mascarado; sessão portal inválida (401 API);
fenômenos de corrida UNIQUE, `BatidaRecenteError`/`BatidaFilaBloqueadaError`/
`BatidaIdempotenciaConflitoError`/`AplicacaoPontoPrincipalError`/re-raise;
lote (413/Retry-After/503/400/403); offline (provisionar/modelo); APK de
dispositivo; fotos biometria/funcionário; sucessos/404/400 administrativos
via monkeypatch das dependências no namespace do módulo; SSE com evento real.
Clientes reais + wrapper que injeta `X-CSRFToken` fresco nas mutações.

## Testado

- Standalone (final): **88/88 passed**, 277,04s → `577/723` linhas no recorte.
- Combinado com `test_cov_a_tablet_rotas_errors.py`,
  `test_cob_analytics_tablet_rotas.py`, `test_tablet_relatorios_http.py`:
  **107 passed, 356,72s** → `rotas/tablet_rotas.py` **676/723 (93,40%)**,
  **173/186 branches (93,01%)**. Era 605/723 (80,4%)/126/186 (67,7%) na v17.
- Ruff do arquivo de teste aprovado; módulo sem novos diagnósticos; compileall OK.
- Canônica segue **v17** até global única posterior.

## Não iniciado

`relatorios_rotas.py`, `config_rotas.py`, `monitoring_service.py`,
`funcionarios_rotas.py`, `app.py`.
