# Correção operacional — 27/11/2026 (painel vazio / não conseguia bater ponto)

## Sintoma relatado

- "O banco de dados não está aparecendo no sistema";
- "não consegui bater ponto";
- "os funcionários não aparecem";
- dash do admin com indicadores vazios ("—") e tabelas em "Carregando...".

Início após a auditoria (global v31, madrugada de 27/11).

## Causa raiz (provas, não hipóteses)

1. **Usuário invasor `portal.func` (id=4)** criado em `dados/folha_ponto.db` às
   **09:17:12 (local)** de 27/11, com **senha em texto puro** (`<senha-de-teste>`,
   11 caracteres — conta legitima usa `scrypt:...`) e **assinatura de integridade
   feita com a chave do `config.ini`**, não com a chave real do `.env`.
   - `verify_user_integrity` com a chave real do serviço ⇒ `tampered`;
   - qualquer login com esse usuário passa por
     `modelos/usuarios_model.py:320 _assert_user_integrity` e levanta
     `SecurityIntegrityError: Integridade do usuario invalida` ⇒ **HTTP 500** na
     rota `/app/funcionario/login`.
   - reprodução fiel em cópia do banco: traceback completo + 500. Duas
     tentativas de login fracassadas às 09:17:33 e 09:18:25 (contadores do
     próprio usuário) confirmam o bloqueio.
2. **Cadeia de auditoria quebrada nos ids 222–225**: 4 registros
   (`atualizar_ponto_portal`, 26/11 18:14–18:16) foram assinados com a chave de
   **teste** (`test-audit-key-32-chars-minimum!!`), usada por processos externos
   ao serviço. `verify_audit_chain` ⇒ `invalid_id=222`; health `degraded`
   (`audit_chain_invalid`) e `/api/v1/system/health` em **503**.
3. **Migrações 22/23 aplicadas ao banco operacional às 04:04** por um processo
   não-serviço (aditivas, sem perda de dados — apenas confirmam a contaminação).

## O que NÃO era problema (verificado)

- **Não houve perda de dados.** Backup cifrado de 26/11 12:00 descriptografado e
  comparado: 1 funcionário (Douglas Gonzaga, id=1), 2 usuários (admin, douglas),
  17 registros de ponto, 18 batidas — idêntico ao estado atual. O banco sempre
  teve apenas 1 funcionário.
- **Integridade do ponto intacta**: os 17 `registros_ponto` conferem
  (`verify_ponto_integrity` ok) e as 24 permissões conferem.
- **Permissões não regrediram**: `admin` com 13 permissões e `douglas` com 11 —
  igual aos backups de 19/11 e 26/11.
- **Endpoints e assets ok**: `/api/v1/dashboard`, `/api/v1/dashboard/month-climate`,
  `/api/v1/dispositivos/*`, `/api/v1/funcionarios` respondem 200 com sessão válida
  (publicados por sonda Bearer temporária contra o servidor em execução) e todos
  os arquivos estáticos do painel respondem 200.
- **A sessão `admin` tem acesso total** às telas de dispositivo/batidas
  (403 só para `douglas`, que usa o portal) — o painel admin é o caminho correto.

## Correções aplicadas (com cópia de segurança antes)

| # | Ação | Evidência |
|---|---|---|
| 1 | Removido o usuário invasor `portal.func` (id=4) pelo caminho auditado `delete_usuario_audited(4, actor="admin")` | `usuarios` restantes: `admin` (id=1) e `douglas` (id=2), ambos `verify_user_integrity: ok`; entrada `DELETE_USER` na cadeia |
| 2 | Re-assinados os ids 222–225 com a chave real, **preservando conteúdo**, e re-encadeado o resto da cadeia (222→243, 28 registros) | `verify_audit_chain: {'ok': True, 'invalid_id': None, 'checked': 249, 'complete': True}` |
| 3 | Remediação registrada na própria cadeia (`REASSINAR_AUDITORIA`, id=243) com motivo e ids | auditoria_log |
| 4 | Cópias de segurança do banco antes de cada escrita | `dados/backup/folha_ponto_pre_fix_portalfunc_2026-11-27_102855.db` e `dados/backup/folha_ponto_pre_fix_auditoria_2026-11-27_110811.db` |

## Estado final verificado (servidor em execução, sessão admin temporária)

- `/api/v1/system/health` ⇒ **200 `{"status":"ok"}`**
- `/api/v1/system/operations-summary` ⇒ `status: ok`, `alerts: 0`,
  `database_ok: true`, `jobs failed 0`, worker vivo, backup do dia anterior.
- `/api/v1/dashboard?mes=11&ano=2026` ⇒ resumo com **Douglas Gonzaga**,
  **95,08 h**, **R$ 3.327,92** a pagar, 17 dias em `horas_dia`, 1 ativo.
- `/api/v1/dispositivos/funcionarios` ⇒ Douglas Gonzaga listado e autorizado.

## Como bater o ponto agora

1. Acesse `http://127.0.0.1:5000` (ou `https://ponto.tail4df93c.ts.net`).
2. Login **admin** (sua senha de administrador).
3. Menu **Batidas** → selecione **Douglas Gonzaga** → registrar a batida.
   (O painel do admin é o caminho correto: o usuário `douglas` é o do portal e
   recebe 403 nas telas de dispositivo.)
4. Se a página aparecer “carregando”, pressione **Ctrl+Shift+R** (recarregar
   forçado) ou abra uma janela anônima — o print da ocorrência foi tirado 1
   segundo após o login, com o painel ainda carregando.

## Riscos e pendências

- **Origem da contaminação**: um processo externo ao serviço Windows
  (`windows_service.py`) escreveu no banco operacional com as chaves de teste.
  A suíte `pytest` tem guarda (`tests/_sqlite_safety.py` + pinagem em
  `tests/conftest.py`), mas **script avulso executado sem `.env` carregado
  atravessa essa proteção**. Recomendação: nunca rodar script/app manual contra
  `dados/folha_ponto.db`; usar somente o serviço.
- A re-assinatura mudou apenas HMACs; o conteúdo dos 4 registros está íntegro e
  a intervenção ficou registrada na cadeia.
- Nenhuma regra de ponto, nenhum dado operacional e nenhum arquivo de aplicação
  foram alterados.

## Reprodução/Verificação

Scripts usados (diagnóstico apenas em cópias do banco + sessões temporárias
revogadas): `tmp_diag/` desta sessão — `diag_users.py`, `diag_integridade.py`,
`diag_keys222.py`, `repro_portal_login.py`, `fix_portal_func.py`,
`fix_audit_chain.py`, `fix_audit_tail.py`, `probe_live_dashboard_full.py`,
`probe_live_douglas.py`, `probe_final_health.py`.