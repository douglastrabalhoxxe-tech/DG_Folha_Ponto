# Correções R-02 e R-03 — Sessão persistida e cabeçalhos de proxy

Data: 10/11/2026
Origem: `docs/arquivo/2026-11/RELATORIO_SEGURANCA_INTERNET_2026-11-10.md` (R-02, R-03)
Status: **corrigidos e testados** (208/208 testes da suíte completa).

## R-02 — Login continua quando a sessão persistida não é criada

### Correção

1. **`rotas/auth_rotas.py`** (login administrativo): a sessão persistida é criada
   **antes** de o cookie ser marcado como autenticado. Se `create_session`
   falhar, o estado da sessão é limpo e a resposta é um erro seguro (503 com a
   tela de login) — nenhum cookie autenticado é emitido.
2. **`rotas/funcionarios_rotas.py`** (login do Portal): mesmo tratamento; a
   falha de registro encerra o login com mensagem segura.
3. **`nucleo/auth.py::_invalidate_revoked_session`**: cookie **sem `sid`** deixa
   de ser aceito. Antes, sessões legadas sem registro central continuavam
   válidas até o próximo login. Agora o cookie é descartado e o usuário é
   encaminhado para um novo login. Credenciais de dispositivo (Bearer) não
   passam por este caminho e seguem inalteradas.

### Testes sintéticos (`tests/test_r02_sessao_login.py`) — 7/7 PASS

- Falha sintética de `create_session` no login admin → sem cookie autenticado.
- Login normal → `sid` registrado no servidor.
- Sessão registrada → bloqueada após revogação.
- Cookie sem `sid` → recusado (painel redireciona, API responde 401).
- Falha sintética de `create_session` no login do Portal → sem cookie autenticado.
- Login do Portal normal → `sid` registrado.

### Riscos de compatibilidade

- Usuários com cookie antigo (sem `sid`) precisarão entrar novamente. É o
  comportamento pretendido pelo aceite do relatório ("cookie sem `sid` deve
  ser recusado nas rotas sujeitas à política").
- Kiosque Fixo e Portal que usam credencial de dispositivo (Bearer) seguem
  funcionando — verificado pela suíte completa (208/208).

## R-03 — Cabeçalho CF-Visitor tratado sem a mesma verificação de proxy

### Correção

1. **`app.py::_request_has_forwarded_headers`**: `CF-Visitor` passou a fazer
   parte dos cabeçalhos que acionam a **verificação de origem do proxy**.
   Antes, um `CF-Visitor` isolado não acionava essa verificação.
2. **`app.py::sync_db_session`**: quando a origem do proxy é validada, a marca
   `g.proxy_origin_trusted` é gravada.
3. **`nucleo/security_headers.py::request_is_secure`**: o `CF-Visitor` só é
   consumido quando `g.proxy_origin_trusted` está presente, ou seja, quando a
   origem já foi validada. Uma requisição de origem não confiável com
   `CF-Visitor` isolado **não** é tratada como HTTPS.

### Testes sintéticos (`tests/test_r03_cf_visitor.py`) — 6/6 PASS

- `CF-Visitor` isolado → não é HTTPS.
- `CF-Visitor` com origem validada → HTTPS.
- `CF-Visitor` isolado → aciona a verificação de proxy.
- Requisição de proxy não confiável → recusada pelo servidor.
- HTTPS direto → permanece HTTPS.
- Sem `FOLHA_PONTO_TRUST_PROXY` → `CF-Visitor` ignorado.

### Riscos de compatibilidade

- O acesso legítimo pelo Cloudflare continua funcionando: o túnel envia
  `X-Forwarded-Proto`/`CF-Visitor` e a origem do túnel está em
  `TRUSTED_PROXY_IPS`.
- O acesso LAN legítimo segue fora da verificação de proxy (o bloco só roda
  com `FOLHA_PONTO_TRUST_PROXY` ativo e cabeçalhos de encaminhamento
  presentes).

Nenhuma alteração de firewall, Cloudflare, serviço ou dado real foi feita.
A suíte completa (208/208) foi executada após as duas correções.

## Próximo item do backlog

R-04 — limitação de pareamento mantida na memória de cada processo.
