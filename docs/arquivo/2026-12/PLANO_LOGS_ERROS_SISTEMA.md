# Plano — Logs de erro detalhados em TODO o sistema

> Objetivo: manter as mensagens ao usuário **genéricas** (como hoje), mas gravar um
> **log detalhado** de cada erro (stack, tipo, local arquivo:linha, contexto) para
> facilitar correções futuras. Escopo: **todo o sistema**, não só o que estamos
> mexendo agora. A implementação começa **depois** de fecharmos o facial offline.

## Princípios (inegociáveis)
- **Mensagem ao usuário não muda**: a resposta HTTP/pra tela continua genérica. O detalhe NUNCA vaza na resposta.
- **Nunca logar segredos/dados pessoais/biometria**: sem senha, token, `chave`, JWT, cookie/sid, corpo de request JSON, `foto_data_url`, embedding, `offline_pacote`. LGPD.
- Detalhe técnico = o que ajuda a corrigir: `exc_type`, `mensagem`, **stack** com último frame (arquivo:linha:função), timestamp, contexto da requisição (`método`, `path`, `status`), `user_agent`. Sem corpo de request.

## Onde / como
- Diretório novo **`logs/`** na raiz (**gitignored**), override por `FOLHA_PONTO_LOG_DIR`.
- Arquivo **`logs/erros.jsonl`** (JSON Lines, 1 JSON por linha) via
  `logging.handlers.RotatingFileHandler` (**maxBytes=5 MB, backupCount=5**), nível `ERROR`, logger dedicado `folha_ponto.erros`.
- Formato de cada linha:
  ```json
  {"ts":"2026-12-09T..","level":"error","exc_type":"ValueError",
   "message":"..","path":"/api/..","method":"POST","status":500,
   "ua":"..","where":"servicos/x.py:123:fn","stack":"...traceback...",
   "contexto":{...sanitizado...}}
  ```

## Mecanismo central
Novo `nucleo/error_logger.py`:
- `log_exception(exc, contexto: dict | None = None)`: extrai traceback, último frame, monta o registro JSON, **sanitiza** `contexto` (remove chaves proibidas — lista de negação), escreve no logger.
- `install_error_handlers(app)`: registra `@app.errorhandler(Exception)` e `@app.errorhandler(500)` → chamam `log_exception` e devolvem a **resposta genérica já existente** (sem alterar texto/ status atuais).

## Cobertura "todo o sistema"
1. **Rotas Flask** (qualquer exceção não tratada / 500) → handler global. Pega 100% das rotas.
2. **Jobs em background** (`servicos/jobs_service.py`, worker) → capturar e `log_exception`.
3. **Migrações** (`nucleo/migrations.py`) e **boot** (`app.py`) → logar falhas.
4. **Serviços/rotas com try/except amplo** que hoje engolem a exceção → inserir `log_exception` no ponto de captura, **mantendo** a mensagem ao usuário.

## Fora de escopo / proibido
- Expor o log na resposta HTTP; remover/afrouxar as mensagens genéricas atuais; logar corpo JSON de request ou biometricos.
- Criar buracos de cobertura 100%: todo código novo entra coberto por testes (sem pragma nova).

## Testes (por incremento)
- Handler 500: rota de teste que levanta → assert 1 linha no `erros.jsonl` com `stack`/`where`, e que a resposta ao cliente **não** contém o detalhe.
- Sanitização: `log_exception(e, {"senha":"x","token":"y","path":"/p"})` → o arquivo **não** contém "senha"/"token".
- Rotação: `maxBytes` pequeno + vários erros → geram `erros.jsonl` + `.1` (backup).
- `.gitignore` contém `logs/`.

## Ordem de implementação (cada uma com PR)
- **L1**: `nucleo/error_logger.py` + `install_error_handlers` ligado em `app.py` + `logs/` no `.gitignore` + testes (handler, sanitização, rotação).
- **L2**: jobs_service + migrations + boot.
- **L3**: varrer try/except amplos em `servicos/` e `rotas/` e inserir `log_exception` (mensagens preservadas).
- **Docs**: documentar local, formato, rotação e o que é excluído (`docs/`).

## Riscos
- I/O em disco apenas no `ERROR` (baixo impacto); rotação + retenção evitam encher o disco.
- Privacidade: sanitização estrita é revisada por `folha-qualidade-seguranca`.
- Garantir determinismo dos testes (dir de log isolado via `FOLHA_PONTO_LOG_DIR` em fixture).