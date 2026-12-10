# Plano — Facial OFFLINE no Portal (PWA) igual ao quiosque fixo

> Objetivo: o PWA do celular (Portal do Funcionário, `PORTAL_PONTO_MODE`) deve
> bater ponto OFFLINE com reconhecimento facial, GPS, prova ECDSA e fila cifrada,
> sincronizando sozinho quando a conexão voltar — mesmo comportamento do APK do
> quiosque fixo hoje. Autorizado pelo usuário em 2026-12-09.

## Estado atual (evidência)

Cliente (`static/js/tablet_ponto__context1_v26.js`):
- `openFrontCamera()` (~2334): `if (!funcionariosPiloto.length) { "Nenhum funcionário autorizado"; return; }` → **câmera não abre offline** porque `funcionariosPiloto` é só em memória (`populateFuncionarios` ~1875), carregado do servidor e **não persistido**.
- `portalAccessReady()` (~1797): sem `portalDeviceContext` cacheado → "Portal aguardando autorização".
- Reconhecimento offline só para quiosque: `if (isKioskDevice() && isFixedGpsMode())` (~2844); celular não tem modelos ONNX nem embedding baixados.

Motor offline (`static/js/kiosk_offline_face.js`):
- `assertKiosk()` (39-50): exige `dispositivo.modo_kiosk` + `gps_modo=='fixo'` + credencial forte (chave ≥32). **Portal não passa.**
- `provision()` (596): POST `/api/v1/dispositivos/offline/provisionamentos` (credencial do quiosque).

Servidor (`servicos/kiosk_offline_facial_service.py`):
- `provisionar_kiosk_offline` (532) e `validar_batida_kiosk_offline` (859) exigem `modo_kiosk=1` (157, 872) e `gps_modo=='fixo'` (475, 880).
- `reservar_nonce_offline` anti-replay.

## O que precisa mudar (por camada)

### A) Servidor (coordenador — app/rotas/servicos)
1. `servicos/portal_ponto_service.criar_contexto_portal`: devolver também
   `funcionarios` (o próprio autorizado) + um flag de capacidade offline e o
   `dispositivo.identificador_unico`/`chave` do contexto, para o cliente persistir.
2. Novo endpoint `/api/v1/portal/ponto/offline/provisionar` (espelha o do quiosque):
   provisiona para o **contexto do portal** (sessão + permissão `portal.ponto.register`
   + prova do navegador), devolvendo `provision_token`, `manifesto_hash`,
   referências (embedding **somente do próprio funcionário**), thresholds e
   `expira_em`. Persiste a chave pública P-256 do navegador vinculada ao contexto.
3. `validar_batida_kiosk_offline` / `registrar_batida`: aceitar prova offline de
   origem **portal** com **GPS móvel capturado no momento** (não `fixo`), mantendo
   anti-replay (nonce) e revalidação da assinatura. Batida offline do portal entra
   como `validacao_status='aprovado_offline'`, aplicando no ponto oficial na sync
   (ou `pendente` de regularização, conforme regra vigente — **não afrouxar**).

### B) Cliente — família facial (folha-facial)
1. **Persistir offline** (`localStorage`): `portalDeviceContext`, lista de
   `funcionarios` autorizados e `PORTAL_SELF`. Em `refreshPortalContextNow` falha
   por rede (offline), carregar do cache em vez de abortar (resolve bloqueios #1/#2).
2. `kiosk_offline_face.js`: introduzir capacidade **`portal_offline`** —
   `assertKiosk` passa a aceitar dispositivo com `cap_offline_portal` (contexto do
   portal provisionado), sem exigir `modo_kiosk`/`gps_modo=='fixo'`. Provisionar
   pelo novo endpoint do portal (sessão), não pelo de quiosque.
3. `tablet_ponto__context1_v26.js`: no portal, quando offline e provisioning pronto,
   usar `recognizeOffline` + `buildSignedProof` + enfileirar (AES-GCM) com GPS móvel;
   sincronizar via `/api/v1/portal/ponto/batidas/lote` quando voltar a conexão.

### C) Service Worker (`static/funcionario_app_sw.js`)
- Precacher os modelos ONNX (já em v11) e o `kiosk_offline_face.js` (já ok).
- Bump de `CACHE_NAME` a cada entrega.

## Critérios de aceite (validação no celular real — NÃO verificável neste ambiente)
1. Abrir "Bater ponto" **online** 1x → baixa modelos + embedding + provisiona.
2. **Sem wifi/dados**: abre a câmera, reconhece o rosto, exige GPS, aceita obra/local,
   salva a batida cifrada no aparelho, mostra "Pendentes: N".
3. **Voltando a conexão**: sincroniza sozinho; some de "Pendentes"; aparece no ponto
   oficial com `origem=portal`, `modo=offline`, recibo aplicado.
4. Retenção 15 dias + limpeza pós-sync (já implementado).
5. Segurança: não reconhece outro rosto; prova rejeitada se adulterada; nonce anti-replay.

## Riscos / guardrails
- **Identidade offline**: o embedding sincronizado é só do próprio funcionário autorizado
  daquele navegador; não baixar o roster inteiro. Não afrouxar threshold sem prova.
- **Modelos no celular**: SFace ~37 MB; só baixar em HTTPS e sob demanda.
- **GPS móvel vs fixo**: a regra de auto-aplicação do quiosque (`gps_modo=='fixo'`)
  **não** deve ser estendida ao portal sem revalidação; manter regularização quando couber.
- Não pode ser provado 100% aqui (sem telefone/rosto/modelos). Validação final é do usuário.

## Stage
- **S1 (seguro, testável sintético)**: persistir contexto+funcionarios offline (A.1 + B.1).
- **S2 (núcleo de segurança)**: endpoint de provisionamento do portal + `portal_offline`
  no motor cliente (A.2 + A.3 + B.2 + B.3).
- **S3**: validação no celular real (usuário).