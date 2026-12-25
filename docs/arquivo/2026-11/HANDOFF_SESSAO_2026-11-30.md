# Handoff — 2026-11-30 (restauração de backups, retenção e UX de Configurações)

Escopo: apenas `D:\DG_Folha_Ponto`. Sem Git, sem workspaces novos, sem alterar a
senha do usuário `douglas`. Produção em `https://ponto.tail4df93c.ts.net`
(Funnel → `127.0.0.1:5001`, WinSW `FolhaPontoService`, app como `LocalSystem`).

## 1. Implementado (código)

| Arquivo | Mudança |
|---|---|
| `rotas/config_rotas.py` | Upload de backup (`/api/v1/configuracao/backup/upload` e `/full-backup/upload`) aceitando `file` multipart **ou** `server_path`; resolvedores `_resolve_uploaded_backup`, `_resolve_full_backup_package`, `_store_restore_file`, `_list_uploaded_backups` (sem traversal, basename obrigatório); `POST /full-backup/restore/cancel`; `POST /servico/reiniciar`; restore passa a **preparar** (`stage_restore`) em vez de chamar `restore()` num destino existente; listagens incluem arquivos enviados (`uploaded: true`) e `meta.pending` |
| `servicos/backup_service.py` | `clean_old_backups(days, keep, preserve_latest)` com retenção por idade **e** quantidade (padrão 3/3 via env) e `register_external_backup()` (valida SQLite e emite o manifesto exigido pelo restore — nenhuma exigência afrouxada) |
| `servicos/jobs_service.py` | Retenção curta no job `backup.generate` (`min(max(dias,1),3)`, `preserve_latest=True`) |
| `scripts/full_backup_package.py` | `stage_restore`, `apply_pending_restore`, `discard_pending_restore`, `pending_restore_info`, `enforce_retention`, `RESTORE_ROOTS` (só dados/segredos — **código nunca é revertido**) |
| `scripts/windows/windows_service.py` | `RESTART_FLAG` + `wait_port_free`; supervisor aplica/descarta restauração pendente antes de abrir o app; flag de emergência `runtime/discard_restore_requested` |
| `app.py` | `LARGE_RESTORE_UPLOAD_PATHS` + `restore_upload_max_bytes()` + `before_request` **anterior ao CSRFProtect** (o CSRF lia `request.form` antes da view e causava **413** em pacotes >16 MB); `waitress_serve_kwargs()` com `max_request_body_size` |
| `rotas/config_rotas.py`, `servicos/jobs_service.py` | Pacotes completos agora em **`dados/full_backups`** (antes `runtime/full_backups`), com migração automática dos arquivos antigos em `_full_backup_dir()` |
| `nucleo/structured_logger.py` | Linha de log com `details` cifrado por chave antiga não derruba mais a listagem inteira |
| `static/style.css` | Regra para `.btn-restore-full` (não existia; botão de restaurar full backup) |
| `templates/configuracoes.html` | Dois blocos "Restaurar de um arquivo", aviso de restauração pendente, textos de retenção |
| `static/js/pages/configuracoes.js` | `submitBackupUpload`, `renderPendingRestore`, `cancelPendingRestore`, `applyPendingRestoreNow`, `restartService`, selo "enviado por você" |
| `tools/winsw/FolhaPontoService.xml` | Segredos só no `.env` (o supervisor carrega); sem duplicidade de chaves |

## 2. Inspecionado (achados com evidência)

- **Causa do "nada funciona" em Configurações**: `configuracoes.js` com `SyntaxError`
  (cabeçalho de `loadBackupEvents` perdido) — nenhum listener era registrado.
- **Logs vazios com `limit>=50`**: uma linha legada cifrada com outra
  `FOLHA_PONTO_FIELD_KEY` fazia `decrypt_json` lançar `RuntimeError` e a listagem
  inteira voltava vazia. Reproduzido: `limit=20` → 20 linhas; `limit=50` → 0.
- **Reinício pela UI derrubava o serviço**: `winsw restart` disparado de dentro do
  próprio serviço deixava `FolhaPontoService` **Stopped**. Substituído por flag.
- **ACL**: `dados\folha_ponto.db`, `dados\backup\*.db.enc`, `.staging` e
  `runtime\full_backups` negam leitura à conta interativa do usuário (até
  `Get-Acl` falha). A pasta pai tem herança normal. Não é EFS, não é o código novo.
- **42 testes falhando em `test_config_rotas_cobertura.py`**: eram **ambiente**, não
  regressão. `The referrer header is missing` (Flask-WTF `WTF_CSRF_SSL_STRICT` com
  request HTTPS herdado do `.env` de produção). Com `FOLHA_PONTO_TRUST_PROXY=0`,
  `FOLHA_PONTO_COOKIE_SECURE=0`, `FOLHA_PONTO_FORCE_HTTPS=0` → **62 passed**.

## 3. Testado (evidências)

- `tests/test_backup_retencao_e_upload.py` — **32 testes novos** (retenção,
  registro de backup externo, staging/apply/discard, upload, permissões, erros de
  I/O, traversal, rotas legadas, migração de pasta, limites de upload, kwargs do
  waitress, guard de `/apidocs`).
- Recorte combinado: **223 passed / 0 failed** (~199 s) e **100% das linhas novas
  cobertas** em `app.py`, `rotas/config_rotas.py`, `servicos/backup_service.py`,
  `servicos/jobs_service.py` (conferido por `git diff -U0` × `missing_lines`).
  Única linha nova fora do recorte: `serve_kwargs = waitress_serve_kwargs()` no
  arranque de produção do servidor — a função chamada está coberta por teste.
- **Upload real de 133 MB → HTTP 200** (antes 413); pacotes migrados para
  `dados/full_backups` e `runtime/full_backups` ficou vazio; listas da aba Sistema
  sem erros de console/HTTP e sem toast de sessão expirada.
- UI real (Playwright, admin): upload multipart de 5,8 MB validado; preparar
  restauração → aviso pendente → **cancelar pela UI**; zero erros de console;
  botões todos visíveis. Relatórios e screenshots em
  `C:\Users\Douglas-Casa\AppData\Local\Temp\opencode\fix-ux-20261129\`.
- Retenção real: 5 pacotes → **3** após nova criação; o arquivo enviado pelo
  usuário foi preservado.
- `ruff` limpo nos arquivos novos de teste; `py_compile` OK; `node --check` OK.
  Restam apenas os diagnósticos **pré-existentes** de `config_rotas.py` (I001) e
  `windows_service.py` (I001, SIM115 dos handles de log de longa duração).

## 4. Não feito de propósito

- **Nenhuma restauração foi aplicada no banco de produção.** O teste de apply foi
  feito em base sintética; no servidor real só se preparou e cancelou.
- Nenhuma ACL foi alterada (exigiria administrador + autorização).
- Cobertura global não foi re-medida; o número acima é do recorte.

## 5. Como operar a restauração agora

1. Configurações → aba **Sistema**.
2. Escolha o pacote na lista **ou** envie um arquivo do PC **ou** informe o caminho
   no servidor (serve para backup feito manualmente/outro PC).
3. Confirme: nada muda ainda — aparece o aviso amarelo de restauração pendente.
4. **Reiniciar e aplicar agora** (o supervisor aplica e guarda o estado anterior em
   `runtime/restore_safety/<timestamp>/`) ou **Cancelar restauração**.
5. Se a UI estiver inacessível, crie o arquivo `runtime/discard_restore_requested`
   e reinicie o serviço: a restauração pendente é descartada sem tocar nos dados.

## 6. Pendências para a próxima sessão

- Usuário precisa reentrar CNPJ/telefone/e-mail reais da empresa (hoje há valores
  de teste).
- Decidir, **com autorização**, se a ACL dos arquivos do serviço deve ser aberta
  para leitura pelo operador (hoje só via interface).
- Se for exigida evidência de cobertura global, rodar a suíte completa com as
  variáveis de HTTPS/proxy neutralizadas (ver §2).
