# Correções da auditoria de segurança — 2026-12-17

Branch `fix/seguranca-auditoria-20261217`, base `teste` em `2ce8eb6`.
Entrada: SAST (SA-01 a SA-15) e pentest da empresa teste (PT-01 a PT-03).
Nenhum dado real, banco, backup ou segredo foi lido ou alterado.

## Corrigido

| ID | Mudança | Arquivos |
|---|---|---|
| SA-01 | `.dockerignore` exclui `config/segredos/`, `config/cloudflared/`, `**/*.keys.json`, `runtime/` (inclui `runtime/keys`), `*.jks`, `*.keystore`, `keystore.properties`, `dados.bak*/`, `dados-*/`, `dados_*/`, `*.bak/` e `backups/`. | `.dockerignore` |
| SA-02 | A prova do navegador do Portal agora usa `URLSafeTimedSerializer` com validade de `FOLHA_PONTO_PORTAL_CONTEXTO_DIAS` (padrão 30, limite de 1 a 90). Sem sessão, o fallback offline só aceita a prova dentro do prazo, apenas nas rotas de fila (`batidas`, `batidas/lote`, `recibos`, `diagnosticos`, `reconhecimento` e `offline/modelos`). `contexto`, `foto` e `offline/provisionar` exigem sessão válida. A prova não se renova sozinha sem sessão. Ela é reutilizada na primeira metade da validade, para não mudar o valor salvo a cada abertura (abas sincronizadas por `storage`). | `servicos/portal_ponto_service.py`, `rotas/portal_ponto_rotas.py` |
| SA-03 | O Portal só expõe a foto do próprio funcionário: `foto_url` vem vazio para os colegas no contexto e no reconhecimento, e `foto/<id>` de colega responde 404. É 404 e não 403 porque o cliente revoga o aparelho em 403. O provisionamento facial offline do Portal entrega só a referência do próprio funcionário. O reconhecimento online de qualquer colega continua no servidor, sem expor fotos, e o roster completo fica no Kiosque Fixo. | `servicos/portal_ponto_service.py`, `servicos/kiosk_offline_facial_service.py`, `rotas/portal_ponto_rotas.py` |
| SA-04 | O perfil padrão `suporte_tecnico` deixa de incluir `config.manage`. O admin ainda pode conceder a permissão individualmente. O `server_path` de upload/restauração passa por `validate_managed_path(kind="backup")`, que aceita só as raízes aprovadas (`FOLHA_PONTO_ALLOWED_PATH_ROOTS` ou a raiz do tenant), e o caminho não é mais ecoado no erro. | `modelos/usuarios_model.py`, `rotas/config_rotas.py` |
| SA-05 | `.gitignore` cobre `dados*/`, `dados.bak*/`, `*.bak/` e `backups/`. Verificado com `git check-ignore -v` em caminhos sintéticos. | `.gitignore` |
| SA-07 (parcial) | A prova do Portal (nova) é assinada com uma subchave HKDF-SHA256 (`info=folha-ponto/portal-context-v2`), e não com a `SECRET_KEY` crua. | `servicos/portal_ponto_service.py` |
| SA-08 | Os erros de restauração, upload, cancelamento e reinício devolvem código e mensagem neutros, e o detalhe vai só para o log. Os códigos de erro não mudaram. | `rotas/config_rotas.py` |
| SA-09 | No k8s: `runAsNonRoot`, `seccompProfile: RuntimeDefault`, `allowPrivilegeEscalation: false` e `capabilities.drop: [ALL]` na app, no initContainer e no Redis, e `readOnlyRootFilesystem` no Redis. | `k8s/deployment.yaml`, `k8s/redis.yaml` |
| SA-10 | Todas as actions estão fixadas por SHA completo, com a versão em comentário. A action de terceiro `git-auto-commit-action` foi substituída por `git commit`/`git push` em shell. | `.github/workflows/ci.yml`, `.github/workflows/version-bump.yml` |
| SA-12 | A busca de CNPJ/CEP lê no máximo 64 KiB. Uma resposta maior vira o erro de domínio `servico_indisponivel` (502). | `servicos/busca_cadastral_service.py` |
| SA-13 | O `version-bump` não executa mais código do branch da PR com token de escrita. O script vem do SHA do branch base, com sparse checkout e `python -I`, e só altera os arquivos de dados do PR. O comportamento de bump continua o mesmo. | `.github/workflows/version-bump.yml` |
| SA-15 | A sessão do Portal passa a ter padrão de 7 dias (`FOLHA_PONTO_FUNCIONARIO_APP_SESSION_DAYS` ou `funcionario_app_session_days`). | `app.py`, `config.ini.example` |
| PT-01 | O login anônimo mostra só `vX.Y.Z`. Branch, commit, estado do worktree e horário de início ficam só para a sessão de admin. | `app.py`, `templates/login.html` |
| PT-02 | `secret_key` fora de teste exige 32 ou mais caracteres e rejeita placeholders, com a mesma política de `field_crypto`. | `app.py` |

## Compatibilidade e efeitos em produção

- **Provas v1 do Portal (sem validade):** com sessão válida, continuam aceitas e são migradas para a prova com validade na próxima abertura do Portal (`/contexto`). Sem sessão, deixam de valer. Batidas offline enfileiradas do **mesmo** aparelho usam a prova atual e não são afetadas. Itens de outro contexto antigo preservados no aparelho precisam de nova sessão.
- **Funcionário que usa o telefone de um colega:** continua batendo online, porque o reconhecimento é feito no servidor. Offline, o pacote facial do Portal reconhece só o dono da sessão.
- **PT-02:** antes do deploy, confirme que a `FOLHA_PONTO_SECRET` ou o `secret_key` de produção têm 32 ou mais caracteres. Caso contrário, o serviço não sobe. O monitoramento já sinalizava `secret_key curta`.
- **SA-15:** um `config.ini` real com `funcionario_app_session_days = 30` mantém os 30 dias. Ajustar exige autorização, porque é configuração real.
- **SA-04:** usuários que **já** receberam `config.manage` mantêm a permissão (não há migração de dados). Revise-os na tela de usuários. O `server_path` fora das raízes aprovadas agora é recusado: inclua em `FOLHA_PONTO_ALLOWED_PATH_ROOTS` a pasta de backups manuais, se ela ficar fora do tenant.

## Pendências (com plano)

- **SA-01, dados na imagem:** o Dockerfile ainda embute `dados/` como semente (decisão de produto). Plano: semear o PVC a partir de um backup cifrado, por um job separado, e montar keyrings e keystore como Secret. Recriar as imagens existentes e avaliar a rotação de keyrings e keystore se alguma imagem saiu do host. Isso exige autorização do usuário.
- **SA-05, backup real:** a pasta `dados.bak-*` no checkout de produção precisa ser movida para fora da árvore (por exemplo, `<disco>\Backups`). Agora ela é ignorada pelo git, mas não foi movida (exige autorização).
- **SA-06, lockout e rate limit atrás de proxy:** o código já rejeita cabeçalhos de proxy de peers fora de `FOLHA_PONTO_TRUSTED_PROXY_IPS`. Em Docker ou túnel com `FOLHA_PONTO_TRUST_PROXY=1`, defina `FOLHA_PONTO_TRUSTED_PROXY_IPS` com o IP do gateway ou do proxy. Sem isso, todos os clientes compartilham o IP do gateway, e 5 falhas bloqueiam o login de todos por 30 min. O comportamento padrão não foi alterado.
- **SA-07, credencial interna do Portal, `kiosk_offline` e `tablet_piloto`:** continuam derivadas da `SECRET_KEY`. Trocar a derivação da credencial interna invalida todos os dispositivos `portal-web-*` cadastrados (o `chave_hash` muda). Plano: gravar um segundo hash (HKDF) ao lado do atual na próxima abertura de contexto com sessão, aceitar os dois durante a transição e remover o antigo depois de um ciclo de validade da prova.
- **SA-09:** `readOnlyRootFilesystem` da app (ela grava em `/app/logs` e `/tmp`; exige emptyDirs e validação no Kiri). Imagens por digest (`python:3.12-slim`, `redis:7-alpine`) não foram fixadas porque o digest não pôde ser obtido offline; fixar e ativar o Dependabot `docker`. Publicação `0.0.0.0` no `docker-compose.yml` mantida, porque os tablets da LAN podem depender dela.
- **SA-11, blind index:** sem `FOLHA_PONTO_HMAC_KEY`, o HMAC continua sendo derivado da chave de campos. Trocar por HKDF invalida os índices já gravados (busca por CPF). Plano: definir `FOLHA_PONTO_HMAC_KEY` dedicada com um script de migração idempotente que recalcule os índices em banco sintético primeiro e depois em produção, com backup e autorização.
- **SA-14, Android `MIXED_CONTENT_COMPATIBILITY_MODE`:** alterar o Android exige pedido específico (AGENTS.md).
- **PT-03, HSTS:** em produção HTTPS, use `FOLHA_PONTO_FORCE_HSTS=1`. O padrão não foi alterado (k8s e compose já definem `1`).
- **`/api/v1/system/health`:** continua público com `commit` e `branch` (usado para conferir o deploy). Avaliar restringir junto com o monitoramento.
