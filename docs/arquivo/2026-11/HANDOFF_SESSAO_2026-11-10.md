# Handoff de sessão — DG Folha Ponto (2026-11-10)

> **Para a próxima sessão:** leia **AGENTS.md** primeiro, depois este documento, e continue de onde paramos — sem pedir permissão a cada passo (o usuário pediu autonomia), **sem agentes paralelos** (limite de uso), **nenhum teste pode falhar ou ser pulado**, **cobertura de 100% é obrigatória**.

## 1. Estado atual (verificado nesta sessão)

| Item | Valor |
|---|---|
| Servidor local (porta 5000) | **PARADO** (por autorização do usuário, para acelerar os testes) |
| Suíte pytest (cov19, `/tmp/opencode/cov19.log`) | **467 passed** |
| Testes em `tests/test_cob_portal_funcionario2.py` | 4, verdes após criação durante cov19 (fora do contador 467 → total real ≈ **471**) |
| Cobertura (`docs/coverage.json`, 126 arquivos) | **75,9%** (20.400 / 26.866 linhas) |
| Falhas não corrigidas | **nenhuma** — toda falha que apareceu foi corrigida (nunca pulada) |
| Dados reais | **intocados** — testes 100% sintéticos em `tmp_path`/tmpdirs; biometria facial e chave ECDSA **sintéticas**; YuNet/SFace reais só LIDOS (`dados/modelos_face/`) |
| Banco operacional (`dados/folha_ponto.db`) | migração 020 aplicada acidentalmente em 11:03 (processo não isolado) — corrigido com `_running_under_pytest()` em `app.py` |
| Lint/compile (novos testes) | `ruff` e `compileall` OK nos arquivos novos |
| Skills usadas a partir da última orientação do usuário | `python-testing-patterns`, `testing-strategies` (carregadas no prompt) |

Histórico de medição nesta sessão: 27% → 61,2% → 67,3% → 69,2% → 72,0% → 73,2% → 73,8% → **75,4% → 75,9%**.

## 2. Comandos canônicos

```bash
cd /home/<usuário>/Projetos/DG_Folha_Ponto
# 1) Suíte completa
FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD='<senha-admin-de-teste>' FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP=1 \
FOLHA_PONTO_AUDIT_KEY='test-audit-key-32-chars-minimum!!' .venv/bin/python -m pytest -q

# 2) Cobertura completa (~16–20 min — SEMPRE em background, NUNCA com timeout curto)
setsid nohup env FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD='<senha-admin-de-teste>' \
  FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP=1 FOLHA_PONTO_AUDIT_KEY='test-audit-key-32-chars-minimum!!' \
  .venv/bin/python -m pytest -q --cov=app --cov=nucleo --cov=servicos --cov=modelos --cov=rotas \
  --cov-report=json:docs/coverage.json > /tmp/opencode/covNN.log 2>&1 < /dev/null & disown
# aguardar com: for i in $(seq 1 60); do pgrep -f covNN >/dev/null || break; sleep 10; done

# 3) Ler top gaps
python3 -c "
import json
d=json.load(open('docs/coverage.json'))
t=d['totals']; print('COBERTURA:', round(t['percent_covered'],1),'%')
rows=[]
for path,f in d['files'].items():
    s=f['summary']; rows.append((s['missing_lines'], s['percent_covered'], path))
rows.sort(reverse=True)
for m,p,f in rows[:15]: print(f'  {m:6d} faltando  {p:6.1f}%  {f}')
"

# 4) Lint e compilação
.venv/bin/ruff check <arquivos alterados>
.venv/bin/python -m compileall -q app.py nucleo modelos servicos rotas tests
```

## 3. Armadilhas do repositório já resolvidas (não re-aprender)

1. **Rotas legadas `/api/*` (exceto `/api/v1/*` e `/api/docs`) foram APOSENTADAS do mapa público** — respondem 404. Duas vias para cobrir:
   - **Mapa completo mantido em testes:** `create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})` (usado no config/tablet/aceite/auth/funcionarios/exports/portal2).
   - **Chamada direta das views:** `app.view_functions['nome']()` dentro de `app.test_request_context(...)` (ex.: `test_cob_dashboard.py`, `test_cob_todas_views.py`).
2. **Sessões reais obrigatórias:** guards rejeitam session sem `sid`. `tests/_cob_helpers.py` expõe `sid_real()` e `sessao_admin(app)` — use sempre.
3. **Admin no primeiro boot exige troca de senha (API 428):** todo `_app()` precisa de `UPDATE usuarios SET must_change_password=0` + `nucleo.security_integrity.sign_user(conn, uid)`.
4. **Aceite eletrônico é SELF-SERVICE do funcionário:** `_can_sign_report` exige papel employee + `funcionario_id` na sessão. Admin **não assina**. Ver `test_cob_aceite_eletronico.py`.
5. **`get_funcionarios()` com papel != admin retorna escopo vazio** — set_current_session("admin","admin",None) em serviços diretos.
6. **404 "novo" quase sempre = rota legada aposentada** (ver item 1).
7. **SQLite "database is locked"** transitório sob carga: `_stop_background_services()` em `set_db_path_for_testing` + `_apply_with_retry` (teste faz retry legítimo, nunca "skip").
8. **FORCE_HTTPS=False em TESTING** — `app.config["FORCE_HTTPS"]=True` após criar o app se quiser cobrir o redirect 301.
9. **`203.0.113.10` (TEST-NET-3) é privado para o Python** — usar `8.8.8.8` para "IP público".
10. **Redis (localhost:6379) sem credencial = fallback para memória**; testes injetam cliente falso via monkeypatch de `redis.Redis.from_url` (`test_cob_cache_service.py`).
11. **YuNet/SFace rodam via `cv2` (NÃO `onnxruntime`)**; modelos reais em `dados/modelos_face/`. YuNet no threshold 0.90 **não detecta rostos sintéticos** → ramos "rosto detectado" são inalcançáveis honestamente (sem foto real, por privacidade). Cobrir ramos de erro (image blank → 0 faces → `rosto_nao_detectado`), status do motor, bytes de imagem.
12. **Snapshot de referência offline bate exatamente** com o `_persist_reference_snapshot` — para chegar em `validar_batida_kiosk_offline` use os helpers de `test_cob_offline_validacao.py` (provisionar → construir prova ECDSA assinada → validar). `test_cob_regularizacao_fila_offline.py` replica a infraestrutura para o caminho de regularização manual da fila.
13. **Audit rows de ajuste manual**: `registro_id="{fid}_{YYYY-MM-DD}"`, `acao="AJUSTE_MANUAL"`, `tabela="registros_ponto"`, `alteracoes` como **lista**; `tipo_evento="ajuste_manual"` **e** `justificativa_alteracao` não vazia para contar como ajuste manual.
14. **Migrações SEC-021** (fotos de aceite): usar `provision_signature_photo_keyring`; cenário completo (`.fpae`, remoção com `backup_verified=True`, rollback) em `test_cob_migracao_fotos_ciclo.py`.
15. **Ponto existente não é sobrescrito pelo import** (`_existing_skipped`) — importações de `registros_ponto` já existentes são "skipped", o arquivo novo só cria linha para data ausente.
16. **Expiração do banco de horas** exige extras positivos em meses antigos: semeados ~23 meses com **todos os dias úteis de 08:00–20:00** (cabível com `_subtract_months` por 0..22 meses atrás) — ver `test_cob_banco_horas_dashboard.py::test_expiracao_banco_horas` (asserta `total_expirado_min > 0` estrito).

## 4. Inventário de testes criados nesta sessão

Cobertura crítica/Kiosque/offline: `test_cob_kiosque_e2e.py` · `test_cob_offline_provisionamento.py` · `test_cob_offline_validacao.py` · `test_cob_regularizacao_fila_offline.py` · `test_cob_migracao_fotos_ciclo.py` · `test_cob_motor_facial_cobertura.py` (+ `tests/test_cob_motor_facial.py` existente)
Páginas/views/retired: `test_cob_views_publicas_sessao.py` · `test_cob_todas_views.py` · `test_cob_views_retiradas.py` · `test_cob_portal_funcionario.py` · `test_cob_portal_funcionario2.py` · `test_cob_funcionarios_api.py` · `test_cob_portal_funcionario_http.py`
APIs canônicas v1 + permissões: `test_cob_auth_api.py` · `test_cob_cadastros_v1.py` (existente, ajustado) · `test_cob_permissoes_v1.py` · `test_cob_vales_v1.py` · `test_cob_portal_legado.py`
Analytics/exports/jornada: `test_cob_analytics_cenario_profundo.py` · `test_cob_exports_analytics.py` · `test_cob_banco_horas_dashboard.py` (expiração)
Aplicações/alertas: `test_cob_dashboard.py` · `test_cob_configuracao.py`(?), `test_cob_config_acoes.py` · `test_cob_aceite_eletronico.py`
Fotos criptografadas/sincronização SEC-021: `test_cob_migracao_fotos_ciclo.py` · `test_profitability_foto_migration.py` (existente)
Núcleo/infra: `test_cob_cache_service.py` (fake redis) · `test_cob_app_py.py` (`_compress_static_response`, git helpers, CLI db-migrate, maintenance, FORCE_HTTPS 301) · `test_cob_servicos_diretos.py` · `test_cob_servicos_auxiliares.py` · `test_cob_nucleo_modelos_diretos.py` · `test_cob_importacao_ponto.py` · `test_cob_timeline.py` · `test_cob_funcionarios_api.py`
Tablet/Kiosque rotas: `test_cob_tablet_http_rotas.py` (SSE eventos, lote, revisao) · `test_cob_tablet_fluxo.py` (existente, ampliado) · `test_cob_tablet_batida_branches.py` · `test_cob_tablet_biometria.py`
Boot/segurança (fase anterior, concluída): `test_boot.py` · `test_boot_sec.py` · `test_r01..r06_*` · `test_security_headers.py` · `test_auth_portal.py` · `test_permissoes.py` · `test_nucleo_contratos.py`

## 5. Cobertura por arquivo — maiores gaps (cov19)

| Arquivo | Faltando | % coberto |
|---|---|---|
| `servicos/tablet_piloto_service.py` | 697 | 67,4% |
| `rotas/funcionarios_rotas.py` | 359 | 77,9% |
| `rotas/tablet_rotas.py` | 215 | 70,3% |
| `servicos/analytics_service.py` | 191 | 91,2% |
| `rotas/analytics_rotas.py` | 166 | 83,6% |
| `rotas/config_rotas.py` | 157 | 70,4% |
| `servicos/kiosk_offline_facial_service.py` | 145 | 71,8% |
| `rotas/ponto_rotas.py` | 140 | 58,3% |
| `servicos/reconhecimento_facial_service.py` | 135 | 65,2% |
| `nucleo/auth.py` | 132 | 69,9% |
| `rotas/api_v1_cadastros_rotas.py` | 123 | 70,1% |
| `modelos/assinatura_model.py` | 122 | 56,4% |

Como imprimir: snippet da seção 2 (`## 2`). Detalhes per-função:

```bash
python3 - << 'PYEOF'
import json, re
from collections import Counter
d = json.load(open('docs/coverage.json'))
alvo = 'SERVICES_OR_ROUTES.RINS'  # trocar pelo caminho
f = d['files'][alvo]; ml = sorted(f['missing_lines'])
src = open(alvo).read().splitlines()
defs=[]
for i,l in enumerate(src,1):
    m = re.match(r'(\s*)def (\w+)', l)
    if m: defs.append((i, len(m.group(1)), m.group(2)))
bounds=[]
for idx,(i,ind,name) in enumerate(defs):
    end = len(src)+1
    for j in range(idx+1, len(defs)):
        if defs[j][1] <= ind: end = defs[j][0]; break
    bounds.append((i,end,ind,name))
c = Counter()
for ln in ml:
    owner='<modulo>'; best=-1
    for i,end,ind,name in bounds:
        if i <= ln < end and ind > best: owner=name; best=ind
    c[owner]+=1
for name,cnt in c.most_common(25):
    if cnt>3: print(f'{cnt:5d}  {name}')
PYEOF
```

## 6. Plano priorizado para a próxima sessão

1. **`servicos/tablet_piloto_service.py`** (697 linhas, maior gap absoluto). Funções relevantes (já com infra de teste em `test_cob_kiosque_e2e.py` / `test_cob_regularizacao_fila_offline.py` / `test_cob_tablet_fluxo.py`): `registrar_batida`, `registrar_lote_batidas`, `_delete_registro_ponto_for_batida`, `resolver_divergencia_mapeamento`, `reconhecer_rosto_piloto`, `excluir_biometria`, `cadastrar_biometria_facial`, `comparar_com_ponto_oficial`, `_validar_token_reconhecimento`, `_localizacao_fixa_dispositivo`, `_resolver_batida_idempotente`, `registrar_diagnosticos_dispositivo`, `migrar_fotos_biometricas_para_cadastro_principal`.
2. **`rotas/funcionarios_rotas.py`** (359): `_build_funcionario_app_context` (~62) e ramos do portal autenticado — ampliar `test_cob_portal_funcionario2.py` (`/app/funcionario`, `/mes`, `/preferencias`, `/contestacoes`, `/espelho?aceitar=1`, `/perfil`) com login de **funcionário**, mais respostas de erro.
3. **`rotas/tablet_rotas.py`** (215).
4. **`servicos/analytics_service.py`** (91.2%; ~191 linhas) — `obter_alertas_inteligentes` com faltas/atrasos massivos semeados (padrão de `test_cob_analytics_cenario_profundo.py`), `atualizar_justificativa`, `listar_justificativas`, `obter_painel_qualidade_dados`.
5. **`rotas/analytics_rotas.py`** (166) — exports, `_parse_filters`, `_salvar_anexo_justificativa`, previsão, revenue v1 clients/contracts.
6. **`rotas/config_rotas.py`** (157) — `/api/jobs` (GET/POST requeue/enqueue) e backup policy. **NUNCA** executar restore real fora de `tmp_path`.
7. **`servicos/kiosk_offline_facial_service.py`** (145) — casos de erro de `validar_batida_kiosk_offline` (expiração, GPS divergente, provision revogado, assinatura corrompida, referencia estranha).
8. **`rotas/ponto_rotas.py`** (140) — `api_ponto_post` (manual punch edit; legacy ⇒ chamar view direto ou bypass), `ponto_pdf`.
9. **`servicos/reconhecimento_facial_service.py`** (135) — apenas ramos alcançáveis honestamente (status/erros/dimensões/imagem inválida). Ramos de rosto detectado são **inalcançáveis** sem foto real (privacidade).
10. **`nucleo/auth.py`** (132) — `get_validated_portal_funcionario_id`, bearer/revoked branches, `deny_privilege_change`.
11. **`modelos/assinatura_model.py`** (122; 56,4%) — `assinar_espelho` em cenários de desatualizada/reassinada.

Meta intermediária sugerida: **80% → 85% → 90% → 100%**. Quando perto de 100%, avaliar linhas intrinsecamente inalcançáveis e documentá-las com justificativa (não "esconder" atrás de `# pragma: no cover` sem análise).

## 7. Regras permanentes (lembrar em toda sessão)

- **Nenhum teste pode ser pulado.** Falhas → corrigir ou corrigir o cenário; nunca `skip`/xfail nem remover assertiva para "passar". Transitório (SQLite lock): retry legítimo, não afrouxar.
- **Dados reais nunca são tocados. Os testes usam `tmp_path`/tmpdirs.** Biometria facial e chaves são sintéticas. Nunca usar foto real de pessoa.
- **Operacional intocado:** `dados/folha_ponto.db`, backups, deploy, serviços (Docker, Cloudflare, Redis, Oracle) só com autorização **explícita** por escrito; este trabalho é de testes apenas.
- **Cobertura de 100% é obrigatória** — o usuário não aceita entrega com menos.
- **Servidor pode ser parado** para agilizar testes (uso autorizado); religar quando for requisitado ou quando a tarefa operacional exigir.
- **Registrar sempre evidência** separando **implementado/inspecionado/testado**; jamais afirmar feito sem rodar; jamais afimar 100% sem medir.
- **Sem agentes paralelos** (uso limitado do usuário) e **uso das skills** `python-testing-patterns` e `testing-strategies`.
- **Sem commits/deploy sem pedido explícito.** Este diretório não era repo git no momento do handoff.
- Caminho de validação oficial (T1): `pytest` → `cov` → `ruff` → `compileall`.

## 8. Como a próxima sessão começa

1. Ler `AGENTS.md` (seção de status já aponta para cá) → este arquivo.
2. Rodar a suíte: `471 passed` esperados (se aparecer falha, corrigir antes de avançar).
3. Rodar cov20 → comparar com 75,9%; identificar gaps → agir conforme seção 6.
4. Atualizar este handoff (e `AGENTS.md`/`PLANO_MELHORIAS.md` com os novos números) ao final de cada rodada.

## 9. Incidentes desta sessão

- **DB operacional migrado ao acaso (11:03)** — processo importava `app.py` em contexto de teste; corrigido: `app.py::_running_under_pytest()` e `nucleo/database.py::_stop_background_services()`.
- **Falhas transitórias de SQLite sob carga** ("database is locked") — `test_servicos_analytics_tablet.py::_db()` tem retry (sem pular).
- **Rota legada com 404 "misterioso"** — era a aposentadoria do mapa público; solução oficial = flag `ENABLE_RETIRED_API_INTERNAL_ROUTES` em `TESTING`.
- **YuNet não detecta desenho sintético de rosto** — removidas as expectativas otimistas; testes atuais cobrem caminhos com imagem sem face.
- **Lock de sessão `must_change_password`** — todos os `_app()` costumam setar `usuarios.must_change_password=0` + `sign_user`.

## 10. Notas de operação

- Logs de cobertura ficam em `/tmp/opencode/covNN.log` (/tmp pode ser apagado no reboot) — a métrica confiável está em `docs/coverage.json` e `docs/coverage_html/`.
- `docs/coverage.html/` pode ser aberto no browser para ver linhas faltantes.
- Este handoff foi gerado em 2026-11-10 ao final de ~1,5 dia de trabalho na fase de cobertura (após conclusão de T1–T7 + R-01–R-06).

## 11. Configuração do opencode (agentes, modelos livres, fallback)

Estado final desta sessão:

- **Agentes**: 116 arquivos globais em `~/.config/opencode/agents/` — todos apontados para modelos grátis (fast flash/lightning). Backup dos anteriores: `~/.config/opencode/agents.bak-20261110/`.
- **Global** `~/.config/opencode/opencode.json`: `model=opencode/deepseek-v4.1-flash-free`, `small_model=opencode/inkling-2-small-free`, agentes nomeados em opencode/nvidia livres (deepseek-v4.1-flash-free principal; GLM 5.3 flash no code-reviewer/architect; nemotron-lightning 30b em devops/security; mimo/minimax no qa/tdd; minimax-m3.1-flash no designer — todos grátis).
- **Plugin `opencode-fallback` (v1.2.0) instalado e pinado no cache** (`~/.cache/opencode/packages/opencode-fallback@latest/`), configurado em `plugin`/`plugins` do `opencode.json` global (as duas chaves ativas: deprecada `plugin` lida pela CLI 1.18.30 + nova `plugins` documentada).
- **Comportamento NOVO do sistema**: quando um modelo atingir limite (429/rate limit/quota) ou desconectar, a sessão é revertida e reenviada automaticamente com o **fallback** configurado em `~/.config/opencode/fallback.json`:
  - `fallbackModel: "nvidia/z-ai/glm-5.3-flash"` (livre — próximo na cadeia de privilegiados, nvidia NIM).
  - Padrões detectados: `rate limit`, `usage limit`, `too many requests`, `quota exceeded`, `429` (+ gerenciamento de disconnects com resume no mesmo modelo antes do fallback; cooldown 5 min; **loop de "continue" DESATIVADO** manualmente `loopEnabled: false`).
  - Chave primária atual (`deepseek-v4.1-flash-free`) e fallback (`nvidia/z-ai/glm-5.3-flash`) são ambos gratuitos.
- **Projetos livres restantes**: todos os modelos usados por agentes são grátis (opencode `*-free` + nvidia NIM via credenciais em `~/.local/share/opencode/auth.json`).
- Config global exige reinício do opencode; `/models` permite trocar manualmente a qualquer momento no meio da sessão.
