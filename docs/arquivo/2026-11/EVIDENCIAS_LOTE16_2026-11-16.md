# Lote 16 — lacunas residuais v25 (2026-11-16)

> Coordenador sequencial, sem agentes; dados 100% sintéticos; fronteira HTTP
> real via `_base_db`/`_view` (mesmo padrão do lote 15); nenhum arquivo de
> aplicação editado; nenhuma regra de negócio alterada; nenhum assert afrouxado.

## Implementado — `tests/test_lote16_v25_residual.py` (15 casos)

| Teste | Contrato coberto | Linhas v25 fechadas |
|---|---|---|
| `test_vales_recibo_idor_outro_funcionario` | recibo de vale de outro funcionário → **404** (sem oráculo; escopo por sessão) | 673–677 permanece inalcançável (ver abaixo) |
| `test_api_v1_funcionario_detalhe_self_invalido` | `employee_self` com `funcionario_id` não numérico → False → 403 | **138–139** |
| `test_api_v1_cadastros_post_payload_invalido` | payload inválido → 400 `payload_invalido` | (já coberto) |
| `test_api_v1_cadastros_put_payload_invalido` | idem no PUT | (já coberto) |
| `test_dashboard_clima_mes_sem_permissao_negado` | não-admin sem permissões → 403 em `/dashboard/clima-mes` e `/api/dashboard/clima-mes` | **483, 511** |
| `test_notificacoes_escopo_nao_admin_falta_e_turno_direto` | escopo fid do não-admin via chamada direta da view | **612–615, 653–656, 665** |
| `test_notificacoes_turno_dispensado_direto` | turno incompleto dispensado some | (612–615/665) |
| `test_notificacoes_vale_dispensado_direto` | vale dispensado some | **710** |
| `test_notificacoes_fechamentos_skip_sem_assinatura_digital_ativa` | fechamento com `assinatura_digital_ativa=0` ignorado | **794** |
| `test_notificacoes_fechamentos_assinatura_valida_pula` | assinatura válida → sem alerta | **810** |
| `test_notificacoes_saldos_jornada_sem_fid_e_dismissed` | jornada sem funcionario_id e jornada dispensada são ignoradas | **838, 842** |
| `test_funcionarios_contestacao_detalhe_idor_outro` | view descarta detalhe de outro funcionário (guard IDOR) | **3019** |
| `test_tablet_piloto_db_init_cache_segundo_chamada` | segundo init devolve cedo pelo cache | (65–66) |
| `test_pacote_mensal_auditoria_dossie_com_erro_e_ignorado` | dossiê com erro é pulado no pacote de auditoria | **5403** |
| `test_score_funcionarios_admissao_apos_fim_do_mes_ignorado` | (fixture ajustada para outubro; o ramo `dias_uteis<=0` permanece não alcançado no caminho do fato — ver abaixo) | — |

**Linhas fechadas vs v25 (medido no recorte combinado lote13+14+15+16):**
`dashboard_rotas.py` **17**; `api_v1_cadastros_rotas.py` **2**;
`funcionarios_rotas.py` **1**; `analytics_service.py` **1** → **21 linhas**
(+ parte dos branches associados).

## Inspecionado e comprovadamente inalcançável (documentado, não mascarado)

| Local | Razão |
|---|---|
| `rotas/vales_rotas.py:176, 501` | código defensivo de sessão morta: `_is_employee_self_access()` só é True com `funcionario_id` presente; os dois `return None/access_denied()` não podem executar juntos (mesma request) |
| `rotas/vales_rotas.py:675–677` | o `get_vale_by_id(force_all=False)` já devolve `None` para vale de outro funcionário → `recibo` responde 404 antes do `access_denied()`; o branch é defesa em profundidade morta |
| `rotas/ponto_rotas.py:120, 509, 516, 593` | invariantes pós-403 (helper `can_edit_all`) |
| `rotas/analytics_rotas.py` (15L/5B) | inalcançáveis por HTTP (validação prévia) ou colisão estatística (`secrets.token_hex` ×10 tentativas); documentadas no lote 15 |
| `rotas/api_v1_cadastros_rotas.py:715–716, 763–764` | `sqlite3.IntegrityError` → 409 sem fonte no schema: `funcionarios` não tem índice UNIQUE, FK ou NOT NULL sem default além de nome/cargo/valor_hora (todos garantidos pelo `validate_employee_payload`) |
| `modelos/contestacao_model.py:72–73, 252–254` | `lastrowid` None / `item` None pós-UPDATE: invariantes do driver |
| `nucleo/database.py:1242–1243` | `except Exception: pass` engolindo falha de CREATE INDEX — proteção silenciosa e intencional |
| `servicos/banco_horas_service.py:461, 515` | inalcançável (AUTOINCREMENT) |
| `servicos/tablet_piloto_db.py:70` | race entre as duas checagens dentro do `_INIT_LOCK` (comentário explícito no código) |
| `app.py:1084–1118` | bloco `if __name__ == "__main__":` (entry point de produção; fora do escopo de unidade) |
| `rotas/funcionarios_rotas.py` (14 de 15 linhas) | defensive dead: `if fid is None: return api_error(...)` após `_portal_api_identity/_portal_api_fid_and_period`, que sempre retorna `err` quando falha; e `if not fid: return redirect(funcionario_app_login)` após `_resolve_funcionario_app_fid` que sempre retorna `(fid, None)` ou `(None, redirect)` |
| `servicos/tablet_piloto_service.py` (37L/38B) | blocos de sincronização/binding interno; v21–v25 já comprovaram inalcançáveis com HTTP real (payload/validação prévia) |
| `servicos/analytics_service.py:6278` | o filtro fato (`presente=1`, `apenas_mensal/periodo_concluido`) + `calcular_dias_uteis_referencia` tornam `dias_uteis<=0` com a linha presente inalcançável com admissão válida no período; o teste foi mantido e o ramo permanece não coberto (2 tentativas de fixture documentadas) |
| `rotas/dashboard_rotas.py:474, 502, 524, 533` | `redirect_to_portal()`/403 do guard `enforce_portal_employee_isolation()` intercepta `/dashboard*` e `/api/dashboard*` ANTES da view — as linhas equivalentes na view são defensivas |

## Não incluído (escopo e tempo)

- `rotas/funcionarios_rotas.py:3019` fechada; as demais 14 linhas do arquivo
  foram inspecionadas e documentadas como mortas.
- `rotas/vales_rotas.py:176/501/675–677` e `modelos/contestacao_model.py` e
  `nucleo/database.py` — inalcançáveis com dados válidos.
- Tablet service e `app.py` continuam parcialmente cobertos — documentados.

## Testado

- recorte direto: **15/15 passed** (~31s);
- recorte combinado (lote15+16+14+jobs+13): **230 passed**;
- Ruff limpo; compileall OK; cobertura medida no recorte contra o JSON v25.
