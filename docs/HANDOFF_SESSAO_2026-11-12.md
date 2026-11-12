# Handoff de sessão — DG Folha Ponto (2026-11-12)

## Estado consolidado da sessão

Tudo aqui registrado aconteceu no período de 2026-11-12. Leitura rápida do
estado do projeto antes da global v19 ser confirmada.

### 1. Lotes de cobertura dos oito módulos (todos medidos/escritos no período)

| Módulo | Arquivo de teste | Casos | Combinado | Linhas (recorte) |
|---|---|---|---|---|
| `rotas/auth_rotas.py` | `tests/test_auth_rotas_cobertura.py` | 60 | 72 passed | 419/434 (94,67%) linhas |
| `rotas/dashboard_rotas.py` | `tests/test_dashboard_rotas_cobertura.py` | 42 | 54 passed | 305/372 (78,21%) |
| `rotas/tablet_rotas.py` | `tests/test_tablet_rotas_cobertura.py` | 88 | 107 passed | 676/723 (93,40%) |
| `rotas/relatorios_rotas.py` | `tests/test_relatorios_rotas_cobertura.py` | 29 | 44 passed | 384/520 (71,58%) |
| `rotas/config_rotas.py` | `tests/test_config_rotas_cobertura.py` | 25 | 50 passed | 424/536 (76,15%) |
| `servicos/monitoring_service.py` | `tests/test_monitoring_service_cobertura.py` | 21 | 26 passed | 483/551 (83,96%) |
| `rotas/funcionarios_rotas.py` | `tests/test_funcionarios_rotas_cobertura.py` | 13 | 36 passed | 1440/1626 (86,08%) |
| `app.py` | `tests/test_app_cobertura.py` | 23 | 37 passed | 446/564 (75,97%) |

Bug corrigido (reproduzido): `/api/tablet-piloto/batidas/lote` fazia
`item.get("status")` após o DTO já tolerar itens não-dict → 500. Correção:
`isinstance(item, dict) and int(item.get("status") or 0) == 503`
(`rotas/tablet_rotas.py:856`), backup `.opencode/safety/tablet-lote-retry-20261112/`.

### 2. Global v18 aprovada (pós-lotes, anterior aos docs deste handoff)

- **1.574 passed / 0 failed/errors/skipped**, 4156,4s
- Fontes inalteradas; 555 exclusões preservadas; artefatos `docs/coverage_full_2026-11-12_v18.{json,xml}`
- Canônica publicada: **90,65% linhas (24.391/26.906) e 81,54% branches (6.367/7.808)**
- `docs/coverage.json` regenerado e confere integralmente

### 3. Módulo adicional: relatorios — ramos de erro (v19)

`tests/test_relatorios_erros_cobertura.py` (16 casos): assinatura sem RH
liberada, 404/403/503, auditoria recusada → 503, aceites públicos/privados,
foto assinatura indisponível, contestações ValueError → 400. Commit
`b41c232` na branch `feature/cobertura-100`.

### 4. Governança do GitHub gravada

O repositório privado `DG_Folha_Ponto` foi criado no GitHub e recebeu dois
commits iniciais (`96fe4ae`, `cc2cdc6`). A política permanente está em
`docs/GOVERNANCA_GITHUB.md`: nada vai direto na `main`; toda mudança passa
por branch → PR → aprovação → merge; produção só por tag/release; modos A
(SSH manual, como hoje) e B (GitHub Actions, a decidir). Template de PR
`.github/pull_request_template.md`; `SECURITY.md`; branch protection
indisponível por plano (repo privado + free) — documentado.

### 5. Controle Linux

`scripts/linux/folha_ponto_ctl.py` (CLI do systemd), `folha_ponto_tray.py`
(tray opcional via pystray+Pillow), `folha-ponto.service.template`,
`install_service.sh`, `folha-ponto-tray.desktop`, testes 6/6 em
`tests/test_linux_ctl.py`. O tray não usa dependências runtime; pystray só
para quem quiser o tray gráfico.

### 6. Dados pessoais do projeto

- `documentação/` (223 PDFs de indivíduos): **removido** pelo usuário (autorizado)
- `dados/assinaturas_espelho/` (fotos cifradas de assinaturas): **removido** pelo usuário
- `dados/folha_ponto.db` e `dados/backup_dg_projetos/`: **preservados** (operacionais do app)
- senha do keystore (`android/*/local.properties`): **fora do git** via `.gitignore`; nunca commitada

### 7. Subdomínio/domename trocado

`grupo.alemaq.com.br` → `example.com` em todo o projeto (código, docs,
configuração, scripts, Android). Artefatos de build Android continham o
domínio e foram removidos (`app/build/`).

### 8. v19 em andamento

Wrapper `/tmp/opencode/run_audit_v19_20261112.py` iniciado em background;
diretório exclusivo `/tmp/opencode/audit-v19-20261112-001/`; coleta
confirmada **1.590** (1.574 v18 + 16). Destinos: `docs/coverage_full_2026-11-12_v19.json`
e `docs/pytest_full_2026-11-12_v19.xml`. **Resultado pendente**; canônica
segue **v18**. Após encerrar e conferir: `feature/cobertura-100` deve ser
push para GitHub e aberta como PR (aprovação conforme governança).

### 9. Próximos passos obrigatórios

1. Aguardar v19 → conferir `pytest.exit`, JUnit, JSON, `source-verification.json`.
2. Publicar `docs/coverage.json` da v19 se aprovada.
3. Push da branch `feature/cobertura-100` e PR aberto no GitHub.
4. Revisar e aprovar o PR no GitHub (responsável).
5. Merge, tag de release e documentação conforme `docs/GOVERNANCA_GITHUB.md`.
