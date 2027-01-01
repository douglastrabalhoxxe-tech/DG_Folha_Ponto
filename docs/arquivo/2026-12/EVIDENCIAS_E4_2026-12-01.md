# Evidência — Lote E4: autenticação do quiosque e timeout de sincronização

**Data:** 2026-12-01  
**Achados:** JS-11 e JS-13 (§9.5).  
**Escopo:** inventário de autenticação das rotas de dispositivo e o wrapper de
sincronização do controller vigente.

## 1. JS-11 — inventário real, sem confundir heurística com ausência de auth

`tools/audit_csrf_exempt_routes.py` foi executado com banco sintético em tempdir.
Encontrou **19 rotas de escrita isentas de CSRF** e marcou 16 como `SEM AUTH
VISÍVEL`. Isso é uma limitação do scanner: as views delegam a autenticação aos
serviços, e o módulo v1 mantém `_DEVICE_AUTH_ENDPOINTS` com 18 endpoints
classificados (`rotas/api_v1_dispositivos_rotas.py:264-283,327`).

As três rotas restantes são de autenticação web (`/api/v1/auth/login`, `logout`
e `refresh`), não do quiosque. A revisão dos serviços produziu esta tabela para
as 16 rotas sinalizadas:

| Rotas | Autoridade efetiva verificada no código |
|---|---|
| `/apks/atualizacoes` e `/apks/atualizacoes/download` (2) | `validar_dispositivo_pareado(identificador, chave)` antes de informar/baixar APK |
| `/batidas`, `/batidas/lote`, `/batidas/recibos` (3) | `_escopo_batida_portal` + serviços `registrar_batida`/`registrar_lote_batidas`/`obter_recibo_batida`; credencial do dispositivo ou sessão **do portal** com permissão e prova. Cookie admin sozinho não vira credencial de dispositivo |
| `/biometrias/cadastro-quiosque` (1) | `validar_dispositivo_quiosque_fixo`, exigindo dispositivo ativo em modo Kiosk |
| `/comandos/sincronizacao/proximo`, `/comandos/sincronizacao/<token>/resultado`, `/sincronizacoes/comandos`, `/sincronizacoes/comandos/<id>/resultado` (4) | `_buscar_dispositivo_autorizado`; resultado também exige token UUID e vínculo comando↔dispositivo |
| `/diagnosticos` (1) | `_buscar_dispositivo_autorizado` antes de gravar eventos |
| `/offline/provisionamentos` e `/offline/modelos/<model_id>` (2) | `_device_authorized` no serviço facial offline, com vínculo da chave pública JWK e GPS fixo no provisionamento |
| `/pareamentos` (1) | Código de pareamento de uso único em `parear_dispositivo`; ainda não existe credencial forte antes desse passo |
| `/reconhecimento` (1) | `_buscar_dispositivo_autorizado` antes de comparar referências |
| `/sincronizacoes` (1) | `_buscar_dispositivo_autorizado` antes de gravar o sync |

### Decisão sobre o wrapper de credencial

Não foi aplicado `credentials:'omit'` globalmente. Ele quebraria contratos reais:

- `_foto_access_required` aceita `X-Device-*`, mas tem fallback legítimo para
  sessão com `tablet.manage`;
- batidas do portal dependem da sessão validada do funcionário e da permissão
  `portal.ponto.register`.

As credenciais no corpo JSON são o contrato dos serviços; não foram movidas para
headers nem centralizadas indiscriminadamente. O sublote altera somente o wrapper
de **sincronização**, cuja autoridade continua sendo validada no backend.

## 2. JS-13 — timeout e polling unificados

Em `tablet_ponto__context1_v26.js`:

- `SYNC_API_TIMEOUT_MS`: **15.000 → 120.000 ms**;
- `fetchSyncApi` passa `silent: true` por padrão, preservando `...init` e o sinal
  do `AbortController` do chamador;
- `pollRemoteSyncCommandNow` e `reportRemoteSyncCommand` deixam de usar `fetch`
  direto e passam pelo mesmo `fetchSyncApi`.

A cópia do controller no pacote Android foi atualizada; o manifesto agora registra
**162.426 bytes** e SHA-256
`7e1f49be6a4a2c19f91d41de5a719c178b63206d7efaa861350fb2f191c124be`.

## 3. Evidência de execução

### Timeout real no Chromium

Uma resposta sintética foi atrasada em **16 segundos**, portanto além do antigo
limite de 15 s:

```text
SYNC_API_TIMEOUT_MS: 120000
pollRemoteSyncCommandNow: 16.019,8 ms
resposta concluída: 1
pageerrors: 0
```

Em outra chamada com falha de rede, `fetchSyncApi` propagou `TypeError` e
`showToast` foi chamado **0** vezes, comprovando `silent: true` sem esconder o
erro do chamador.

### Cookie admin não é autoridade de dispositivo

`tests/test_e4_kiosk_sync_20261201.py` cria comando e credencial sintéticos,
abre sessão admin persistida real e envia credencial de dispositivo inválida:

| Rota | Resultado |
|---|---|
| `/sincronizacoes/comandos` | **403** |
| `/sincronizacoes/comandos/<id>/resultado` | **403** |
| `/sincronizacoes` | **403** |

O comando permaneceu `pendente`. Com a credencial sintética correta, o polling
retornou **200** e o mesmo `id` do comando no envelope `data.comando`.

## 4. Testes e controle negativo

- Contratos E4: **3 passed**.
- Controle negativo real: timeout revertido para 15 s e polling revertido para
  `fetch` → **2 failed / 1 passed**, com restauração byte a byte.
- Combinado de E3/E4, comandos, rotas/serviços de tablet, proteção, privacidade e
  offline facial: **169 passed em 204,09 s**.
- Ruff e compileall do teste; `node --check` das duas cópias do controller:
  limpos.

Backups de código e hashes: `.opencode/safety/e4-kiosk-sync-20261201/`.

## 5. Limites

- O inventário automático é somente um ponto de partida; a tabela acima vem da
  revisão dos serviços e dos testes. Não é uma prova formal de toda combinação
  de autorização.
- JS-09 (`fetch` sem `response.ok`) não pertence a este sublote e permanece
  pendente.
- APK não recompilado; a cópia e o manifesto foram validados por teste/hash.
- Não houve suíte global nem acesso a dados/serviços operacionais.
