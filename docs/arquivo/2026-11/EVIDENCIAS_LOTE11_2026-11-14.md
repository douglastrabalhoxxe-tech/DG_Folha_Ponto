# Lote 11 pós-v21 — modelos — 2026-11-14

Coordenador sequencial, sem agentes; dados sintéticos; **nenhuma regra de
negócio alterada e nenhum arquivo de aplicação editado**. Working tree local;
sem commit/push (Git/GitHub fora do escopo desta auditoria).

## Escopo

`modelos/funcionarios_model.py`, `financeiro_model.py`, `contestacao_model.py`,
`portal_onboarding_model.py`, `avisos_rh_model.py`, `ciencia_vales_model.py`,
`ponto_model.py`, `backup_model.py`.

V21 registrava **75 linhas + 51 branches** faltantes nestes 8 arquivos.

## Resultado — recorte combinado do lote

(`--cov=modelos --cov-branch`; diretório exclusivo
`/tmp/opencode/audit-lote11-20261114-005/`; 3 arquivos.)

| Resultado | Valor |
|---|---|
| Passed | **84 / 0 failed/errors/skipped** |
| Duração | ~47s (informa, não certifica global) |

| Módulo | Restante v21 no recorte |
|---|---|
| `portal_onboarding_model.py` | **0 linhas; 0 branches** |
| `ciencia_vales_model.py` | **0 linhas; 0 branches** |
| `backup_model.py` | **0 linhas; 0 branches** |
| `ponto_model.py` | 80; arco (79,80) — **inalcançável** |
| `funcionarios_model.py` | 220; arco (219,220) — **inalcançável** |
| `financeiro_model.py` | 407; arcos (67,65),(406,407) — **inalcançável** |
| `contestacao_model.py` | 73, 254; arcos (72,73),(251,253),(253,254) — **inalcançável** |
| `avisos_rh_model.py` | 83; arco (82,83) — **inalcançável** |

**Todos os residuais do lote 11 foram fechados no recorte — restam apenas os 8
inalcançáveis comprovados.** Métricas de recorte **não** são globais; a canônica
segue **v21** (93,23% linhas; 25.470/26.906; 88,29% branches; 6.894/7.808).

## Testes (`tests/test_lote11_modelos.py`, 41)

- **funcionarios_model:** foto >2,5 MB; foto com caminho `../fora.txt` recusada;
  `_delete_foto_file` com unlink levantando OSError engolido; `get_funcionario`
  force_all fora de escopo; `_normalize_relogio_id` inválido/0/7; valor_hora e
  salario_mensal com `*_centavos=0` e valor>0 (arcos 89→94, 94→99); inativar com
  `cleanup_id=None` (RuntimeError); inativar com `process_facial_cleanup`
  levantando → `jobs_service.enqueue("facial.cleanup", ..., idempotency_key=...)`
  com registro real no `job_queue` + `raise` original; salvar foto com
  funcionário inexistente (ValueError + arquivo removido via `_delete_foto_file`);
  substitui foto graças ao digest diferente (arquivo antigo removido); ler foto
  com payload cifrado corrompido (extrai → b64validate falhou → None); ler foto
  com arquivo inexistente → None.
- **financeiro_model:** proximo_mes(12,2026)=(1,2027); ajustes_lote com linha;
  revogar fechamento sem liberação → None; escopo PermissionError em
  liberar/marcar pagos/revogar/transferir; 240 meses pagos consecutivos
  esgotam o loop → RuntimeError; transferir com fechamento já transferido duas
  vezes → UPDATE do ajuste existente.
- **contestacao_model:** motivo demasiado longo; período inválido; duplicada;
  parecer curto; contestacao inexistente; fora de escopo do RH; sucesso de
  tratamento (cobre item truthy); `_decrypt_nome` com cipher quebrado → fallback
  str.
- **portal_onboarding_model:** identidades inválidas (vazio, não-int, <=0);
  usuário inexistente; usuário vinculado a funcionário errado; vínculo não-int
  (texto) → "vinculada"; `registrar_decisao_onboarding` com leitura pós-insert
  forçada a None (monkeypatch no lookup de fronteira) → RuntimeError.
- **avisos_rh_model:** `_nome_func(None)`/row["nome"]=None; cipher quebrado →
  fallback; criar aviso sem fid quando destinatario=funcionario; criar aviso
  obtido item curto demais (calls sequenciais de get_aviso); atualizar com
  titulo curto → erro; atualizar para destinatario=funcionario sem fid →
  erro; atualizar com fid → item returned; excluir aviso com titulo vazio →
  sem limpeza por título e com `purgar_notificacoes_aviso_orfaos` levantando
  (logado, aviso removido de qualquer forma); atualizar com leitura pós-update
  retornando None (sequencing get_aviso) → ValueError.
- **ciencia_vales_model:** `registrar_ciencia_vale(999999)` → ValueError;
  enriquecer vales com itens duplicados no mesmo vale_id (arco 65→62).
- **ponto_model:** inalcançável, documentado.
- **backup_model:** fechado pelos testes do lote 9; recorte o inclui.

## Inalcançáveis comprovados (sem exclusões/pragmas)

| Linha(s) | Motivo |
|---|---|
| `funcionarios_model.py:220` e arco (219,220) | `funcionarios.id` é `INTEGER PRIMARY KEY AUTOINCREMENT`; INSERT aceito sempre fornece `lastrowid` — a guarda nunca dispara. |
| `financeiro_model.py:407` e arco (406,407) | `cursor.lastrowid` sempre preenchido após INSERT com AUTOINCREMENT — nunca None. Arco (67,65): `_decorate_money` nunca retorna item falsy para rows de `SELECT *` (sempre dict não vazio). |
| `contestacao_model.py:73` e arco (72,73) | `contestacoes_espelho.id` AUTOINCREMENT; `lastrowid` sempre definido em INSERT válido. Arcos (251,253)/(253,254): `updated` nunca é falsy após `BEGIN IMMEDIATE`+UPDATE bem-sucedido (SELECT final sempre devolve a linha). |
| `avisos_rh_model.py:83` e arco (82,83) | `avisos_portal.id` AUTOINCREMENT; `lastrowid` sempre definido. |
| `ponto_model.py:80` e arco (79,80) | `decrypt_ponto_row` para Row de `SELECT *` sempre retorna dict — nunca None (verificado antes). |

## Metodologia de cobertura, escopo e ressalvas

- Interação verificada via recorte de 3 arquivos; cruzamento scriptado contra
  `docs/coverage_full_2026-11-13_v21.json` — só restam inalcançáveis.
- Boundary injection (monkeypatch) em `process_facial_cleanup`,
  `queue_facial_cleanup`, `encrypt_json`, `get_aviso`, `decrypt_text`,
  `purgar_notificacoes_aviso_orfaos` — caminhos defensivos, isolados, sem
  alterar regras de negócio; as exceções permanecem protegidas por audit log.
- Foto/funcionarios via `set_db_path_for_testing` + `init_db()` por teste;
  `set_current_session` real para autorização de escopo; HMAC/sessões válidas.
- Métricas do recorte **não** somam à global; canônica segue **v21**.

## Comandos

```text
AUD=/tmp/opencode/audit-lote11-20261114-005
TMPDIR="$AUD/tmp" COVERAGE_FILE="$AUD/tmp/coverage.data" \
  .venv/bin/python -m pytest -q \
  --basetemp="$AUD/pytest-basetemp" -o cache_dir="$AUD/pytest-cache" \
  --cov=modelos --cov-branch \
  --cov-report=json:"$AUD/coverage.json" \
  tests/test_lote11_modelos.py tests/test_backup_facial_integrity_lote9.py tests/test_lote9_residuais.py
# 84 passed / 0 failed/errors/skipped, ~47s

.venv/bin/ruff check tests/test_lote11_modelos.py   # OK
.venv/bin/python -m compileall -q tests/test_lote11_modelos.py  # OK
```

## Separação implementado ≠ inspecionado ≠ testado

- **Implementado:** 41 testes novos (total do lote: 84 com convites do lote 9);
  nenhuma alteração de aplicação/configuração; banco/chaves só sintéticos.
- **Inspecionado:** trechos lidos integralmente (funcionarios 25–155, 213–227,
  277–449; financeiro 1–30, 155–215, 300–410; contestacao 1–260;
  onboarding 1–120; avisos 1–262; ciencia 44–101, 128–160; ponto_model 1–115;
  backup_model 1–99).
- **Testado:** recorte acima (84/84 verde); residuais v21 intersectados por
  script — só inalcançáveis documentados permanecem.

## Riscos / ressalvas

- Métricas de recorte **não** somam à global; canônica segue **v21**.
- A inativação enfileira `facial.cleanup` via `jobs_service` com idempotency_key
  `facial-cleanup:{id}` — cenário reproduzido com dados sintéticos (verificação
  do efetivo estado de `job_queue`).
- `set_current_session` real para sessões portal/RH; não se usa mocks da regra
  de negócio (only exceptions/boundary lookups with documented constraints).

## Pendente

Global v22 — **não iniciar sem autorização**. Lote 12 (infra/segurança) e lote 13
(cauda residual) ainda não iniciados.
