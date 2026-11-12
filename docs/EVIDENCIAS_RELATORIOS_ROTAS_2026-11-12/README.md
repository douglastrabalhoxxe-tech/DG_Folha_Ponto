# Evidências — lote relatorios_rotas (2026-11-12)

Módulo: `rotas/relatorios_rotas.py`. Coordenado, sequencial, sem agentes.

## Implementado

`tests/test_relatorios_rotas_cobertura.py` (**29 casos**): helpers puros
(`_normalizar_ip_publico` IPv4/IPv6-mapped/loopback/brackets, `_primeiro_ip_publico`,
`_normalizar_motivo_log_aceite` com JSON/controles/500 chars); negação 403 para
usuário padrao com `ponto.view`/`analytics.view` nas rotas de fechamento e GUI;
fluxos admin (relatorios, imprimir, pago→liberar→revogar de aceite, fechamento-
guiado, contestações, pacote); fluxos de auto-atendimento do portal (isolamento
302 de `/relatorios`, challenge+assinatura completa com foto real do fluxo,
keyring sintético provisionado); sessão portal sem permissão de relatórios.
A verificação facial é monkeypatchada no teste de aceite (seam de fronteira;
100% de contratos em `test_facial_contratos_sinteticos.py`).

## Testado

- Standalone final: **29/29 passed**, ~90s → 299/520 linhas (55,3%).
- Combinado com `test_cob_relatorios.py` e `test_tablet_relatorios_http.py`:
  **44 passed, 143,11s** → `rotas/relatorios_rotas.py` **384/520 (71,6%)**,
  **87/138 (63,0%) branches** (v17: 403/520, 86/138, via suíte completa).
- Ruff do teste: aprovado/a ser conferido. Canônica segue **v17**.
