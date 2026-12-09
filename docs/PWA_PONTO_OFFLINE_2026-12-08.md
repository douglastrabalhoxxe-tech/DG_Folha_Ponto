# Ponto offline no PWA do Funcionário (2026-12-08)

## Problema

Sem energia e sem internet, o PWA do funcionário **não abria**: o Service Worker
(`/app/funcionario/sw.js`) entregava apenas a página estática "Você está offline",
que não permitia registrar nada. O funcionário era obrigado a lançar a batida
manualmente no painel.

Além disso, o Service Worker era registrado **apenas** quando o usuário habilitava
as notificações push — quem não usava push ficava sem qualquer proteção offline.

## Solução implementada

### 1. Shell offline com captura de batida

`static/funcionario_offline.html` + `static/js/pages/funcionario_offline.js` +
`static/css/pages/funcionario_offline.css` passaram a ser uma tela de **ponto
offline**:

- identifica o funcionário e a obra/local (opcional) a partir do contexto
  persistido no próprio aparelho;
- grava a batida como **rascunho local** (`localStorage`,
  `portalPontoOfflineDraftsV1`) com `uuid_batida` próprio;
- mostra a fila pendente na tela ("Batidas salvas neste aparelho");
- sincroniza quando a internet volta (evento `online`, botão "Sincronizar agora"
  e verificação periódica).

A página continua sendo **estática**: nenhum dado pessoal é gravado no cache do
Service Worker (o HTML do Portal tem nome do funcionário e token CSRF e, por
política, nunca é cacheado). O navegador lê do `localStorage` apenas o que já
pertencia ao próprio aparelho.

### 2. Fila cifrada e sincronização pelo servidor

- A página de ponto (`tablet_ponto__context1_v26.js`) persiste o contexto do
  Portal (`portalPontoDeviceV1`) e a identidade do funcionário
  (`portalPontoSelfV1`) e migra rascunhos offline para a **fila cifrada** já
  existente (IndexedDB `offlinePunches`, AES-GCM v2).
- O envio usa o endpoint já existente
  `POST /api/v1/portal/ponto/batidas/lote` (`rotas/portal_ponto_rotas.py` →
  `servicos/tablet_piloto_service.registrar_lote_batidas`).

### 3. Garantias (o servidor continua sendo a autoridade)

| Garantia | Como é garantida |
|---|---|
| Nada se perde | O rascunho só sai da fila local **depois** do `ok` do servidor (ack por item). |
| Nada se duplica | `uuid_batida` é a chave de idempotência; reenvio devolve o mesmo recibo. |
| Nada é forjado | O servidor revalida sessão do portal, permissão `portal.ponto.register`, contexto do navegador, credencial do dispositivo e conteúdo imutável do registro. |
| Horário oficial | `data_hora_servidor` é carimbado pelo servidor; o horário do aparelho é apenas referência. |
| Nada é aplicado sem conferência | Batida offline entra com `status_revisao='pendente'` (vai para a fila de regularização do RH). |
| 1 semana sem internet | O rascunho fica no aparelho; a fila não expira. Ao voltar, o lote é enviado em blocos de 10. |

### 4. Service Worker corrigido

- `CACHE_NAME` v8 → **v9** (shell novo).
- Precache **item a item** (`cache.add` individual): um asset ausente (ex.:
  branding de um tenant) não invalida mais todo o shell offline.
- O shell offline só é servido em **navegação HTML**; antes, qualquer recurso não
  estático (logo, ícone) recebia HTML no lugar da imagem.
- `/branding/` passou a ser tratado como asset cacheável (com `ignoreVary` no
  fallback), garantindo o logo do tenant na tela offline.
- O SW é registrado **sempre** no carregamento das páginas do Portal
  (`funcionario_app_base.js`), e não apenas quando o push está habilitado.

### 5. Bug de isolamento corrigido (`nucleo/auth.py`)

O funcionário do Portal era redirecionado para a home do Portal ao pedir
`/branding/<icone>` e `/tenant-logo/<arquivo>` — o guard devolvia HTML no lugar
da imagem (logo quebrado e ícones de instalação da PWA inválidos). Esses assets
públicos de identidade visual foram incluídos na lista de caminhos permitidos
ao Portal. O painel administrativo **continua bloqueado** (coberto por teste).

## Validação

- E2E real (Playwright, tenant demo em `127.0.0.1:5002`):
  login do Portal → tela de ponto (online) → internet desligada → shell offline
  com logo → captura da batida → internet religada → sincronização confirmada →
  registro no banco com `data_hora_servidor`, `origem=portal`, `modo=offline`,
  `status_revisao=pendente`.
- `tests/test_portal_branding_assets_20261208.py` (3 casos): ícone e logo do
  tenant para o funcionário do Portal e painel administrativo ainda bloqueado.
- ESLint sem erros; suíte Python completa com cobertura (branches).

## Limites conhecidos

- A tela offline **não** substitui a captura facial: sem internet a batida fica
  pendente de regularização (o RH confere depois).
- O rascunho fica em `localStorage` (texto simples) até ser migrado para a fila
  cifrada; ele contém apenas intenção de batida (sem foto, sem biometria) e
  permanece no aparelho do próprio funcionário.
- Um único aparelho registra a própria batida. Para **uma pessoa bater por
  vários**, o caminho continua sendo o quiosque/tablet pareado, que já possui
  fila offline multi-funcionário com prova facial.
