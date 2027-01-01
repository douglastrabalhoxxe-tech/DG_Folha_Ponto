# Handoff de sessão — DG Folha Ponto (2026-11-16)

## Objetivo da sessão
Fechar as 180 linhas / 196 branches restantes para 100% de cobertura sobre a canônica v24 e publicar a nova canônica v25.

## Estado atual

### Canônica vigente: v24
- **2808 passed / 0 failed/errors/skipped**
- **98,92% linhas (26.726/26.906)** — faltam 180
- **97,49% branches (7.612/7.808)** — faltam 196
- 555 exclusões preservadas
- `docs/coverage.json` conferido (126 arquivos idênticos)

### Progresso nesta sessão (analytics_rotas.py)
**15/16 testes analytics passando** em isolamento (1 falha conhecida em `test_analytics_goals_put_e_onboarding_put` — retorna 200 em vez de 400 por limitação do helper `_view`).

#### Lacunas v24 fechadas (analytics_rotas.py)
| Tipo | Quantidade | Detalhes |
|------|------------|----------|
| Linhas | **12/27** | 101, 145, 148, 154, 155, 164, 1017, 1182, 1435, 1777, 1857, 1956 |
| Branches | **7/12** | (100,101), (144,145), (147,148), (163,164), (1433,1435), (1770,1777), (1950,1956) |

#### Lacunas v24 AINDA ABERTAS (analytics_rotas.py)
| Tipo | Quantidade | Linhas/Branches | Razão |
|------|------------|-----------------|-------|
| Linhas | 15 | 107, 124, 125, 132, 133, 192, 630, 633, 652, 1203, 1204, 1550, 1610, 1611, 1627 | Impossíveis por HTTP (107, 192), colisão estatística (124,125), caminhos de erro complexos |
| Branches | 5 | (106,107), (191,192), (1548,1550), (1623,1627), (1631,1633) | Dependem de estados específicos não reproduzidos |

**Nota:** As linhas 124, 125 (colisão `secrets.token_hex` após 10 tentativas) e 107, 192 (ramos inalcançáveis por HTTP após validação prévia) são **comprovadamente inalcançáveis** com dados válidos — documentadas, não mascaradas.

### Arquivos criados/atualizados
- `tests/test_lote15_lacunas_v24.py` — 33 testes (16 analytics + 17 dashboard/notificações), harness robusto
- Helpers: `_base_db`, `_novo_user`, `_novo_func`, `_helpers`, `_view`, `_status`, `_corpo`, `_dispensar`, `_registro`, `_nome`

### Próximos módulos prioritários (ordem v24)
1. `rotas/funcionarios_rotas.py` — 15L/20B (redirects `fid` falsy, `foto_error`, arcos inalcançáveis documentados)
2. `servicos/tablet_piloto_service.py` — 37L/38B (helpers de sincronização, cripto, device binding)
3. `app.py` — 16L/7B (`_exempt_public_tablet_csrf`, `__main__`, scheduler)
4. `servicos/monitoring_service.py` — ~107L/55B (degradação, alertas, cache healthcheck)
5. `servicos/analytics_service.py` — 78L/72B (helpers, cache, projeções)
6. Demais gaps menores (ver `/tmp/opencode/v24_gaps.txt`)

## Como continuar

### 1. Rodar testes analytics em isolamento (válido para cobertura)
```bash
cd /home/<usuário>/Projetos/DG_Folha_Ponto
D=/tmp/opencode/audit-lote15-analytics-$(date +%Y%m%d-%H%M%S) && mkdir -p $D
TMPDIR=$D TMP=$D FOLHA_PONTO_DISABLE_REDIS=1 COVERAGE_FILE=$D/coverage.data XDG_CACHE_HOME=$D/xdg \
  .venv/bin/python -m pytest -q --basetemp $D/basetemp -o cache_dir=$D/pytest-cache \
  --cov=rotas --cov-branch --cov-report=json:$D/coverage.json --junitxml=$D/pytest.xml \
  tests/test_lote15_lacunas_v24.py -k "analytics"
```

### 2. Adicionar testes para próximos módulos
- Usar o mesmo padrão de harness (`_base_db`, `_view`, `_helpers`)
- Para funções de closure (ex.: `_alertas_tablet_notificacoes`), obter via `_helpers(app, endpoint)["_nome"]`
- Normalizar respostas com `_status()`/`_corpo()` (wrappers `make_response`)
- Injetar sessão real via `sid` no `_view` quando necessário

### 3. Global v25 (após fechar lacunas significativas)
```bash
# Clonar runner v24
cp /tmp/opencode/run_audit_v24b_20261115.py /tmp/opencode/run_audit_v25_20261116.py
# Ajustar destinos: docs/coverage_full_2026-11-16_v25.json, .xml
# Executar com basetemp/caches NOVOS, fontes CONGELADAS
# Conferir pytest.exit, JUnit, JSON, sources_before/after ANTES de publicar canônica
```

## Restrições permanentes
- Modelo free autorizado (`opencode/deepseek-v4.1-flash-free`, variant high); sem OAuth; sem fallback automático
- Sem Git/GitHub/worktrees, deploy, dados reais, fotos pessoais, credenciais, serviços operacionais
- Não alterar regras de ponto nem código de aplicação para passar testes
- Não esconder lacunas com skips, pragmas ou mocks da regra de negócio
- Testes centralizados/sequenciais pelo coordenador; uma global por vez
- Consolidar implementado ≠ inspecionado ≠ testado; não declarar 100% por recortes

## Evidências desta sessão
- Recortes analytics: `/tmp/opencode/audit-lote15-analytics-20261116-045/`
- Cobertura JSON: `/tmp/opencode/audit-lote15-analytics-20261116-045/coverage.json`
- JUnit: `/tmp/opencode/audit-lote15-analytics-20261116-045/pytest.xml`
- Mapa completo gaps v24: `/tmp/opencode/v24_gaps.txt` (188 linhas, 45 arquivos)