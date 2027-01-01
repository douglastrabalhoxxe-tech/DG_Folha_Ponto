# Correções R-05 e R-06 — Anexos e logout por cookie

Data: 10/11/2026
Origem: `docs/arquivo/2026-11/RELATORIO_SEGURANCA_INTERNET_2026-11-10.md` (R-05, R-06)
Status: **corrigidos e testados** (231/231 testes da suíte completa).

## R-05 — Anexos aceitos por extensão e nomes sujeitos a colisão

### Correção

**Novo módulo `nucleo/anexos_seguranca.py`:**

- `nome_unico()` — nome final com sufixo aleatório (`anexo_<16 hex>.<ext>`),
  criado de forma **exclusiva** (`open(..., "xb")`), sem sobrescrita e sem
  depender do instante de gravação.
- `validar_conteudo()` — confere o **formato real** do arquivo pela assinatura
  binária (magic bytes): PDF, PNG, JPEG, WEBP (marcador `WEBP` em RIFF) e
  HEIC (`ftyp`); DOCX/XLSX exigem container ZIP (`PK\x03\x04`); DOC/XLS exigem
  OLE (`D0CF11E0`) ou ZIP; TXT precisa ser texto UTF-8 sem byte nulo.
  Extensão não permitida é recusada.
- `permissao_restrita()` — arquivo gravado com permissão `0600`.

**Integração:**

- `rotas/funcionarios_rotas.py` (Portal): grava com nome único, valida o
  conteúdo e, em caso de recusa, remove o arquivo e devolve erro 400.
- `rotas/analytics_rotas.py` (Analytics): mesma lógica.

Os formatos aceitos (PDF, imagens, DOC/DOCX, XLS/XLSX, TXT) foram preservados.

### Testes sintéticos (`tests/test_r05_anexos_formatos.py`) — 9/9 PASS

- Nome único não sobrescreve; arquivo existente não é sobrescrito.
- Conteúdo incompatível com a extensão é recusado.
- Conteúdo válido (PDF/PNG/TXT) é aceito.
- Extensão não permitida é recusada.
- Dois envios com o mesmo nome no Portal não colidem.
- 12 envios simultâneos recebem nomes distintos.
- Analytics recusa conteúdo incompatível e aceita PDF válido.

### Riscos de compatibilidade

- Arquivos anexados antes desta correção mantêm o nome antigo
  (`timestamp_nome_original`); **não foram renomeados nem apagados**.
- Documentos em formato texto com acentuação continuam válidos (UTF-8).
- A validação de formato é mais estrita: um PDF que não começa com `%PDF-` ou
  uma imagem adulterada passam a ser recusados. Isso é intencional.

## R-06 — Logout de API aceita cookie sem CSRF

### Correção

`rotas/auth_rotas.py`:

- novo helper `_csrf_presente_e_valido()` (valida o token com
  `flask_wtf.csrf.validate_csrf`, aceitando header `X-CSRFToken`, campo
  `csrf_token` no formulário ou no corpo JSON);
- a revogação da **sessão por cookie** só ocorre com CSRF válido. Sem token,
  a sessão permanece ativa e o evento é registrado no log;
- o fluxo **Bearer** permanece como estava: revoga a própria sessão sem
  depender de cookie ou de CSRF;
- requisição com Bearer **e** cookie simultâneos: o Bearer revoga a sua
  sessão, mas o cookie **não** é revogado sem CSRF válido.

### Testes sintéticos (`tests/test_r06_logout_csrf.py`) — 5/5 PASS

- Logout por cookie sem CSRF → sessão por cookie continua ativa.
- Logout por cookie com CSRF (JSON) → sessão revogada.
- Logout por cookie com CSRF (header) → sessão revogada.
- Logout apenas com Bearer → continua funcionando.
- Bearer + cookie simultâneos → cookie não revogado sem CSRF.

### Riscos de compatibilidade

- Clientes web que chamam `/api/v1/auth/logout` precisam enviar o token
  CSRF. O botão de logout do painel já envia (mesma origem, formulário com
  `csrf_token`); clientes de API devem usar o fluxo Bearer.

Nenhuma implantação, reinício, alteração de ACL ou dado real foi realizado.
