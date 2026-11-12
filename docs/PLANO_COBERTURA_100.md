# Plano de lotes para 100% — DG Folha Ponto (2026-11-12)

> **Objetivo:** fechar os 2.515 linhas / 1.441 branches faltantes por lotes,
> um módulo (ou grupo) por vez, com testes sintéticos, rodando recorte antes
> do global final (v20, v21…). Nada é editado em `.venv`.

## Regras por lote
1. Leitura do total do módulo e das lacunas exatas (`missing_lines` + `missing_branches` do JSON v18).
2. Testes novos em `tests/test_..._cobertura.py` (ou recorte combinado).
3. Dados **sintéticos** (`tmp_path`, DB única por teste).
4. Monkeypatch somente de funções importadas no namespace do módulo; **nunca**
   de closures/factory functions.
5. Rodar
   `ruff check` + `compileall` + recorte com `--cov-branch`.
6. Evidências em `docs/EVIDENCIAS_<MODULO>_<DATA>/`.
7. CHANGELOG por lote de código; commit claro com mensagem significativa.
8. Push só depois de PR revisado; nada direto na `main` (ver `docs/GOVERNANCA_GITHUB.md`).

## Lote 1 — rotas grandes (>80% lin): 285 linhas faltando
| Arquivo | Lacunas | Ação |
|---|---|---|
| `rotas/relatorios_rotas.py` | 97 linhas / ? | Error paths: assinar_espelho 503/400, foto assinatura, aceites 400/403/200, contestacoes ValueError, desafio/autenticação aparelho, envio auditoria |
| `rotas/config_rotas.py` | 88 linhas / ? | Helpers de tray/startup condicionais, validações de JSON/curvas / Entrada em prod / Sync plugins |
| `rotas/funcionarios_rotas.py` | 85 linhas / ? | Erros HTTP de atualização, notas/avisos/documentos error paths, permission 403 admin-only |
| `rotas/vales_rotas.py` | 74 linhas / ? | 404/400/409 error branches, pagina de vales, aprovação permission-boundary |

## Lote 2 — serviços grandes de negócio: 372 linhas faltando
| Arquivo | Lacunas | Ação |
|---|---|---|
| `servicos/analytics_service.py` | 78 linhas / ? | Monte rápido de consolidação, índices e valores |
| `servicos/backup_service.py` | 76 linhas / ? | Erros de chave/cripto/disco, validação de mtime, encrypt de backup real |
| `servicos/fechamento_guiado_service.py` | 70 linhas / ? | Acesso negado por escopo, janelas de fechamento, alteração de estado |
| `servicos/contingencia_service.py` | 71 linhas / ? | Fallback de modo de contingencia, limites, reversão |
| `servicos/central_trabalho_service.py` | 64 linhas / ? | Erros de carregamento, permissões, interface por role |
| `servicos/funcionario_timeline_service.py` | 62 linhas / ? | Timeline com dados ricos, eventos desconhecidos |
| `servicos/tablet_piloto_service.py` | 62 linhas / ? | Erros de validação vs duplicatas vs dispositivo ausente |
| `servicos/cache_service.py` | 56 linhas / ? | Invalidação, TTL, fallback, cache eviction |
| `servicos/monitoring_service.py` | 46 linhas / ? | Snapshot/readiness, logs relevantes, serviço parado |
| `servicos/analytics_forecast_freshness.py` | 45 linhas / ? | Dados stale/ausentes, migração de formato |
| `servicos/banco_horas_service.py` | 45 linhas / ? | Cenário de expiração/vencido, ajuste negativos |
| `servicos/branding_service.py` | 44 linhas / ? | Falha de disco/permissão, extensão inválida, PNG inválido |
| `servicos/jobs_service.py` | 42 linhas / ? | Requeue, falha de execução, purge por idade |
| `servicos/kpi_service.py` | 40 linhas / ? | KPI inválido, divisão por zero, dados ausentes |

## Lote 3 — modelos + núcleo: ~300 linhas faltando
| Arquivo | Lacunas | Ação |
|---|---|---|
| `modelos/analytics_model.py` | 65 linhas | Erros de leitura, dados corrompidos |
| `modelos/usuarios_model.py` | 31 linhas | Erros de integridade, permissões obsoletas |
| `nucleo/migrations.py` | 29 linhas | Falha de bookkeeping, idempotência, leitura de fallback |
| `nucleo/signature_photo_crypto.py` | 75 linhas | AES-GCM real, erro de decifragem, chave ausente/corrompida |
| `nucleo/database.py` | 43 linhas | Validação de caminho, fallback |
| `modelos/auditoria_model.py` | 27 linhas | Integridade estrita, logs faltantes |
| `nucleo/anexos_seguranca.py` | 24 linhas | Tipo/extensão inválida, limite, storage write error |
| `modelos/sessoes_model.py` | 23 linhas | Revogação, expiração, sessões antigas |
| `nucleo/structured_logger.py` | 22 linhas | Logger indisponível, log append error |
| `modelos/vales_model.py` | 21 linhas | Erros de validação, cálculo/decisões |
| `nucleo/field_crypto.py` | 19 linhas | Chaves inválidas, AES real, fallback |
| `nucleo/ponto_integrity.py` | 19 linhas | Integridade quebrada, assinatura inválida |
| `nucleo/security_integrity.py` | 18 linhas | Permissão incoerente, user auditoria |
| `modelos/funcionarios_model.py` | 20 linhas | Validação/validade dos campos |

## Lote 4 — rotas restantes + serviços pequenos: ~600 linhas faltando
O restante (`<20` linhas por arquivo): ~78 arquivos. Consolidar em 3 sublotes
temáticos (APIs, helpers, error-handlers) conforme carga

## Lote 5 — global verificatória (v20+)
Depois dos lotes: global integral, verificação, publicação canônica e documentação.

## Notas
- Tudo **sem dados reais**; credenciais/chaves sintéticas; runtime/ e dados/ excluídos via `.gitignore`.
- PR obrigatório por lote (ou grupo temático coeso).
- `docs/CHANGELOG.md` atualizado por lote.
