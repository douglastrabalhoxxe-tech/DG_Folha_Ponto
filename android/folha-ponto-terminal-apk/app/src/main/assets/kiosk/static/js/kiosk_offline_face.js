/* Reconhecimento facial offline seguro, exclusivo do quiosque fixo.
 *
 * Executa os mesmos modelos YuNet + SFace do servidor com ONNX Runtime Web.
 * Referencias e fotos pendentes ficam cifradas por AES-GCM com CryptoKey nao
 * extraivel. Cada prova e assinada por ECDSA P-256 e revalidada no servidor.
 */
(function kioskOfflineFaceFactory(global) {
  'use strict';

  const DB_NAME = 'folhaPontoTabletPiloto';
  const DB_VERSION = Number(global.FOLHA_PONTO_TABLET_DB_VERSION || 4);
  const QUEUE_STORE = 'offlinePunches';
  const KEY_STORE = 'kioskSecrets';
  const SECURE_STORE = 'kioskSecure';
  const MODEL_CACHE = 'tablet-kiosk-face-models-v1';
  const ENCRYPTION_VERSION = 'kiosk-aes-gcm-v1';
  const MODEL_VERSION = 'yunet-2023mar+sface-2021dec-v1';
  const RUNTIME_PATH = '/static/vendor/onnxruntime-web/';
  const MODEL_SESSION_TIMEOUT_MS = 90 * 1000;
  const DETECTION_INPUT_SIZE = 640;
  const DETECTION_SCORE = 0.90;
  const NMS_THRESHOLD = 0.30;
  const SFACE_SIZE = 112;
  const ALIGN_POINTS = [
    [38.2946, 51.6963],
    [73.5318, 51.5014],
    [56.0252, 71.7366],
    [41.5493, 92.3655],
    [70.7299, 92.2041]
  ];
  const encoder = new TextEncoder();
  const decoder = new TextDecoder();
  let sessions = null;
  let sessionsModelFingerprint = '';
  let sessionsLoadInFlight = null;
  let sessionsLoadFingerprint = '';
  let bundleSaveQueue = Promise.resolve();

  function assertKiosk(device) {
    if (!device?.dispositivo?.modo_kiosk) {
      throw new Error('Contingencia facial offline disponivel somente no quiosque fixo.');
    }
    if (device.dispositivo.gps_modo !== 'fixo') {
      throw new Error('O quiosque offline exige localizacao fixa configurada.');
    }
    if (!device.identificador_unico || !device.chave || String(device.chave).length < 32) {
      throw new Error('Credencial forte do quiosque ainda nao foi ativada.');
    }
  }

  function portalMode(device) {
    return String(device?.identificador_unico || '').startsWith('portal-web-');
  }

  function csrfHeader() {
    const meta = global.document?.querySelector?.('meta[name="csrf-token"]');
    return meta && meta.content ? {'X-CSRFToken': meta.content} : {};
  }

  function assertCapability(device) {
    // Portal do Funcionario (mobile): GPS por batida, sem localizacao fixa.
    // Quiosque fixo: mantem modo_kiosk + GPS fixo.
    if (portalMode(device)) {
      assertPlatform();
      if (!device.identificador_unico || !device.chave || String(device.chave).length < 16) {
        throw new Error('Autorizacao do Portal para batida offline ausente. Abra "Bater ponto" online uma vez.');
      }
      return;
    }
    assertKiosk(device);
  }

  function assertPlatform() {
    if (!global.isSecureContext && !['localhost', '127.0.0.1'].includes(global.location?.hostname)) {
      throw new Error('A contingencia facial offline exige HTTPS.');
    }
    if (!global.crypto?.subtle || !global.crypto?.getRandomValues || !global.crypto?.randomUUID) {
      throw new Error('WebCrypto seguro indisponivel neste aparelho.');
    }
    if (!global.indexedDB || !global.caches || !global.ort) {
      throw new Error('Runtime facial offline incompleto neste aparelho.');
    }
  }

  function emitStatus(state, message, expiresAt = '', referenceCount = null, progress = null) {
    global.dispatchEvent(new CustomEvent('kiosk-offline-status', {
      detail: {state, message, expiresAt, referenceCount, progress}
    }));
  }

  function openDb() {
    return new Promise((resolve, reject) => {
      if (!global.indexedDB) {
        reject(new Error('IndexedDB indisponivel.'));
        return;
      }
      const request = indexedDB.open(DB_NAME, DB_VERSION);
      request.onupgradeneeded = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains(QUEUE_STORE)) {
          db.createObjectStore(QUEUE_STORE, {keyPath: 'uuid_batida'});
        }
        if (!db.objectStoreNames.contains(KEY_STORE)) {
          db.createObjectStore(KEY_STORE, {keyPath: 'id'});
        }
        if (!db.objectStoreNames.contains(SECURE_STORE)) {
          db.createObjectStore(SECURE_STORE, {keyPath: 'id'});
        }
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error || new Error('Falha ao abrir armazenamento seguro.'));
      request.onblocked = () => reject(new Error('Atualizacao do armazenamento offline bloqueada. Reabra o quiosque.'));
    });
  }

  async function storeOperation(storeName, mode, operation) {
    const db = await openDb();
    try {
      return await new Promise((resolve, reject) => {
        const tx = db.transaction(storeName, mode);
        const store = tx.objectStore(storeName);
        let result;
        try {
          result = operation(store);
        } catch (error) {
          reject(error);
          return;
        }
        tx.oncomplete = () => resolve(result);
        tx.onerror = () => reject(tx.error || new Error('Falha no armazenamento seguro.'));
        tx.onabort = () => reject(tx.error || new Error('Operacao segura cancelada.'));
      });
    } finally {
      db.close();
    }
  }

  async function requestResult(request) {
    return new Promise((resolve, reject) => {
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error || new Error('Falha ao ler armazenamento seguro.'));
    });
  }

  async function getRecord(storeName, id) {
    const db = await openDb();
    try {
      const tx = db.transaction(storeName, 'readonly');
      return await requestResult(tx.objectStore(storeName).get(id));
    } finally {
      db.close();
    }
  }

  async function putRecord(storeName, record) {
    return storeOperation(storeName, 'readwrite', store => store.put(record));
  }

  async function deleteRecord(storeName, id) {
    return storeOperation(storeName, 'readwrite', store => store.delete(id));
  }

  function keyRecordId(device) {
    return `kiosk-keys:${device.identificador_unico}`;
  }

  function bundleRecordId(device) {
    return `kiosk-provision:${device.identificador_unico}`;
  }

  function recentPunchesRecordId(device) {
    return `kiosk-recent-punches:${device.identificador_unico}`;
  }

  async function hasOrphanedKioskQueue() {
    const db = await openDb();
    try {
      const tx = db.transaction(QUEUE_STORE, 'readonly');
      const records = await requestResult(tx.objectStore(QUEUE_STORE).getAll());
      return (records || []).some(record => record?.encrypted === ENCRYPTION_VERSION);
    } finally {
      db.close();
    }
  }

  async function ensureKeys(device) {
    const id = keyRecordId(device);
    const existing = await getRecord(KEY_STORE, id);
    if (existing?.aesKey && existing?.signingPrivateKey && existing?.signingPublicKey) {
      return existing;
    }
    if (await hasOrphanedKioskQueue()) {
      throw new Error('Chave local ausente com batidas pendentes. Nao reprovisione; procure o RH para recuperar o terminal.');
    }
    const aesKey = await crypto.subtle.generateKey(
      {name: 'AES-GCM', length: 256},
      false,
      ['encrypt', 'decrypt']
    );
    const signing = await crypto.subtle.generateKey(
      {name: 'ECDSA', namedCurve: 'P-256'},
      false,
      ['sign', 'verify']
    );
    const record = {
      id,
      aesKey,
      signingPrivateKey: signing.privateKey,
      signingPublicKey: signing.publicKey,
      criado_em: new Date().toISOString()
    };
    await putRecord(KEY_STORE, record);
    const persisted = await getRecord(KEY_STORE, id);
    if (!persisted?.aesKey || !persisted?.signingPrivateKey) {
      throw new Error('O aparelho nao preservou as chaves seguras do quiosque.');
    }
    return persisted;
  }

  function bytesToBase64(bytes) {
    let binary = '';
    const chunk = 0x8000;
    for (let offset = 0; offset < bytes.length; offset += chunk) {
      binary += String.fromCharCode(...bytes.subarray(offset, offset + chunk));
    }
    return btoa(binary);
  }

  function base64ToBytes(value) {
    const binary = atob(String(value || ''));
    const bytes = new Uint8Array(binary.length);
    for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
    return bytes;
  }

  function bytesToBase64Url(bytes) {
    return bytesToBase64(bytes).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
  }

  function canonicalJson(value) {
    if (Array.isArray(value)) return `[${value.map(canonicalJson).join(',')}]`;
    if (value && typeof value === 'object') {
      return `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${canonicalJson(value[key])}`).join(',')}}`;
    }
    return JSON.stringify(value);
  }

  async function sha256Hex(value) {
    const bytes = value instanceof ArrayBuffer
      ? new Uint8Array(value)
      : value instanceof Uint8Array
        ? value
        : encoder.encode(String(value));
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
    return Array.from(digest, byte => byte.toString(16).padStart(2, '0')).join('');
  }

  function aad(device, purpose) {
    return encoder.encode(`${device.identificador_unico}|${purpose}|v1`);
  }

  async function encryptObject(device, purpose, value) {
    const keys = await ensureKeys(device);
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const cipher = await crypto.subtle.encrypt(
      {name: 'AES-GCM', iv, additionalData: aad(device, purpose), tagLength: 128},
      keys.aesKey,
      encoder.encode(JSON.stringify(value))
    );
    return {
      encrypted: ENCRYPTION_VERSION,
      iv: bytesToBase64(iv),
      data: bytesToBase64(new Uint8Array(cipher))
    };
  }

  async function decryptObject(device, purpose, record) {
    if (record?.encrypted !== ENCRYPTION_VERSION) {
      throw new Error('Registro do quiosque nao esta cifrado no formato obrigatorio.');
    }
    const keys = await ensureKeys(device);
    const plain = await crypto.subtle.decrypt(
      {
        name: 'AES-GCM',
        iv: base64ToBytes(record.iv),
        additionalData: aad(device, purpose),
        tagLength: 128
      },
      keys.aesKey,
      base64ToBytes(record.data)
    );
    return JSON.parse(decoder.decode(plain));
  }

  async function encryptQueuePayload(payload, device) {
    assertKiosk(device);
    assertPlatform();
    if (!payload?.uuid_batida || payload.validacao_status !== 'aprovado_offline') {
      throw new Error('Somente batida facial offline aprovada pode entrar na fila segura.');
    }
    const encrypted = await encryptObject(device, `queue:${payload.uuid_batida}`, payload);
    return {
      uuid_batida: payload.uuid_batida,
      created_at: new Date().toISOString(),
      ...encrypted
    };
  }

  async function decryptQueueRecord(record, device) {
    assertKiosk(device);
    return decryptObject(device, `queue:${record.uuid_batida}`, record);
  }

  function normalizeRecentPunches(items) {
    return (Array.isArray(items) ? items : []).slice(0, 5).map(item => ({
      uuid_batida: String(item?.uuid_batida || '').slice(0, 100),
      nome: String(item?.nome || 'Funcionário').slice(0, 120),
      data_hora_local: String(item?.data_hora_local || '').slice(0, 40),
      status: item?.status === 'sincronizado' ? 'sincronizado' : 'pendente'
    })).filter(item => item.uuid_batida && item.data_hora_local);
  }

  async function saveRecentPunches(device, items) {
    assertKiosk(device);
    const encrypted = await encryptObject(device, 'recent-punches:v1', normalizeRecentPunches(items));
    await putRecord(SECURE_STORE, {
      id: recentPunchesRecordId(device),
      atualizado_em: new Date().toISOString(),
      ...encrypted
    });
  }

  async function loadRecentPunches(device) {
    assertKiosk(device);
    const record = await getRecord(SECURE_STORE, recentPunchesRecordId(device));
    if (!record) return [];
    return normalizeRecentPunches(await decryptObject(device, 'recent-punches:v1', record));
  }

  async function exportPublicJwk(keys) {
    const jwk = await crypto.subtle.exportKey('jwk', keys.signingPublicKey);
    return {
      kty: 'EC',
      crv: 'P-256',
      x: jwk.x,
      y: jwk.y,
      ext: true,
      key_ops: ['verify']
    };
  }

  async function readJson(response) {
    const envelope = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = envelope.error || {};
      throw new Error(error.message || `Erro ${response.status}`);
    }
    return envelope.meta?.api_version === 'v1' ? (envelope.data || {}) : envelope;
  }

  function modelCacheRequest(model) {
    return new Request(`/static/kiosk-model-cache/${model.id}-${model.sha256}.onnx`);
  }

  function embeddedModelUrl(model) {
    if (!global.KioskNative?.isStandaloneShell?.()) return '';
    if (model.id === 'yunet') return '/static/kiosk-models/yunet.onnx';
    if (model.id === 'sface') return '/static/kiosk-models/sface.onnx';
    throw new Error(`Modelo offline desconhecido: ${model.id}.`);
  }

  async function downloadAndCacheModel(device, model, onProgress) {
    const cache = await caches.open(MODEL_CACHE);
    const cacheKey = modelCacheRequest(model);
    const cached = await cache.match(cacheKey);
    if (cached) {
      const bytes = await cached.arrayBuffer();
      if (bytes.byteLength === Number(model.size) && await sha256Hex(bytes) === model.sha256) return bytes;
      await cache.delete(cacheKey);
    }
    const localUrl = embeddedModelUrl(model);
    // Sem internet, nunca tentar baixar o modelo: se nao esta no cache local,
    // falha depressa com motivo claro em vez de "Failed to fetch" generico.
    if (!localUrl && !global.navigator?.onLine) {
      const offlineError = new Error('Modelos faciais offline ainda nao estao neste aparelho. Abra "Bater ponto" com internet uma vez para baixa-los.');
      offlineError.modelosOfflineNaoCacheados = true;
      throw offlineError;
    }
    const isPortal = portalMode(device);
    const response = await fetch(
      localUrl || model.download_url,
      localUrl
        ? {method: 'GET', cache: 'no-store'}
        : {
            method: 'POST',
            cache: 'no-store',
            credentials: 'same-origin',
            headers: Object.assign({'Content-Type': 'application/json'}, isPortal ? csrfHeader() : {}),
            body: JSON.stringify({
              identificador_unico: device.identificador_unico,
              chave: device.chave
            })
          }
    );
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.error || `Falha ao baixar ${model.id}.`);
    }
    let bytes;
    const total = Number(response.headers.get('content-length') || model.size || 0);
    if (response.body && typeof response.body.getReader === 'function' && total) {
      const reader = response.body.getReader();
      const chunks = [];
      let loaded = 0;
      for (;;) {
        const part = await reader.read();
        if (part.done) break;
        chunks.push(part.value);
        loaded += part.value.length;
        if (onProgress) onProgress(loaded, total);
      }
      const merged = new Uint8Array(loaded);
      let offset = 0;
      for (const chunk of chunks) { merged.set(chunk, offset); offset += chunk.length; }
      bytes = merged.buffer;
      if (onProgress) onProgress(loaded, total);
    } else {
      bytes = await response.arrayBuffer();
      if (onProgress) onProgress(bytes.byteLength, bytes.byteLength || total || 1);
    }
    if (bytes.byteLength !== Number(model.size) || await sha256Hex(bytes) !== model.sha256) {
      throw new Error(`Integridade do modelo ${model.id} invalida.`);
    }
    await cache.put(cacheKey, new Response(bytes.slice(0), {
      headers: {
        'Content-Type': 'application/octet-stream',
        'X-Model-SHA256': model.sha256
      }
    }));
    return bytes;
  }

  function configureOrt() {
    if (!global.ort?.env?.wasm) throw new Error('ONNX Runtime Web nao carregado.');
    global.ort.env.wasm.wasmPaths = RUNTIME_PATH;
    global.ort.env.wasm.numThreads = 1;
    global.ort.env.wasm.proxy = false;
  }

  async function withTimeout(promise, timeoutMs, message) {
    let timeoutId;
    try {
      return await Promise.race([
        promise,
        new Promise((_, reject) => {
          timeoutId = global.setTimeout(() => reject(new Error(message)), timeoutMs);
        })
      ]);
    } finally {
      global.clearTimeout(timeoutId);
    }
  }

  function modelFingerprint(bundle) {
    const models = (Array.isArray(bundle?.modelos) ? bundle.modelos : [])
      .map(model => ({
        id: String(model?.id || ''),
        sha256: String(model?.sha256 || ''),
        url: String(embeddedModelUrl(model) || model?.download_url || '')
      }))
      .sort((left, right) => left.id.localeCompare(right.id));
    return canonicalJson({
      modelo_versao: String(bundle?.modelo_versao || ''),
      modelos: models
    });
  }

  async function loadSessions(device, bundle) {
    const fingerprint = modelFingerprint(bundle);
    if (sessions && sessionsModelFingerprint === fingerprint) return sessions;
    if (sessionsLoadInFlight) {
      await sessionsLoadInFlight;
      if (sessions && sessionsModelFingerprint === fingerprint) return sessions;
    }
    sessionsLoadFingerprint = fingerprint;
    sessionsLoadInFlight = (async () => {
      configureOrt();
      const models = Object.fromEntries(bundle.modelos.map(model => [model.id, model]));
      if (!models.yunet || !models.sface) throw new Error('Pacote facial offline sem os dois modelos obrigatorios.');
      const totalSize = Number(models.yunet.size) + Number(models.sface.size);
      let yunetLoaded = 0;
      let sfaceLoaded = 0;
      const reportProgress = () => {
        const pct = totalSize ? Math.min(0.99, (yunetLoaded + sfaceLoaded) / totalSize) : 0;
        emitStatus('loading', 'Baixando reconhecimento facial offline…', '', null, Math.round(pct * 100) / 100);
      };
      emitStatus('loading', 'Baixando reconhecimento facial offline…', '', null, 0);
      const [yunetBytes, sfaceBytes] = await Promise.all([
        downloadAndCacheModel(device, models.yunet, (loaded) => { yunetLoaded = loaded; reportProgress(); }),
        downloadAndCacheModel(device, models.sface, (loaded) => { sfaceLoaded = loaded; reportProgress(); })
      ]);
      const options = {executionProviders: ['wasm'], graphOptimizationLevel: 'all'};
      // ONNX Runtime Web compartilha uma unica instancia WASM no WebView Android.
      // Criar as duas sessoes em paralelo pode bloquear a inicializacao inteira.
      const yunet = await withTimeout(
        global.ort.InferenceSession.create(yunetBytes, options),
        MODEL_SESSION_TIMEOUT_MS,
        'Tempo esgotado ao preparar o detector facial offline.'
      );
      const sface = await withTimeout(
        global.ort.InferenceSession.create(sfaceBytes, options),
        MODEL_SESSION_TIMEOUT_MS,
        'Tempo esgotado ao preparar o reconhecedor facial offline.'
      );
      sessions = {yunet, sface};
      sessionsModelFingerprint = fingerprint;
      return sessions;
    })();
    try {
      return await sessionsLoadInFlight;
    } finally {
      if (sessionsLoadFingerprint === fingerprint) {
        sessionsLoadInFlight = null;
        sessionsLoadFingerprint = '';
      }
    }
  }

  function assertProvisionCommitAllowed(shouldCommit) {
    if (typeof shouldCommit === 'function' && !shouldCommit()) {
      const error = new Error('Atualizacao dos cadastros faciais cancelada antes da gravacao.');
      error.faceRefreshCancelled = true;
      throw error;
    }
  }

  async function saveBundle(device, bundle, shouldCommit = null) {
    const recordId = bundleRecordId(device);
    const previousRecord = await getRecord(SECURE_STORE, recordId);
    if (previousRecord) {
      const previousBundle = await decryptObject(device, 'provision', previousRecord);
      const previousIssuedAt = Date.parse(String(previousBundle?.emitido_em || ''));
      const incomingIssuedAt = Date.parse(String(bundle.emitido_em || ''));
      if (Number.isFinite(previousIssuedAt) && incomingIssuedAt < previousIssuedAt) {
        throw new Error('O servidor devolveu um pacote facial anterior ao que ja esta gravado.');
      }
    }
    assertProvisionCommitAllowed(shouldCommit);
    const encrypted = await encryptObject(device, 'provision', bundle);
    try {
      assertProvisionCommitAllowed(shouldCommit);
      await putRecord(SECURE_STORE, {
        id: recordId,
        updated_at: new Date().toISOString(),
        ...encrypted
      });
      assertProvisionCommitAllowed(shouldCommit);
      const persisted = await loadBundle(device);
      if (
        String(persisted.provision_id || '') !== String(bundle.provision_id || '')
        || String(persisted.referencias_hash || '') !== String(bundle.referencias_hash || '')
      ) {
        throw new Error('O aparelho nao confirmou a gravacao do pacote facial atualizado.');
      }
      assertProvisionCommitAllowed(shouldCommit);
      return persisted;
    } catch (error) {
      // A troca do pacote e conservadora: qualquer falha de confirmacao restaura
      // o registro anterior, que continuara disponivel para as batidas locais.
      try {
        if (previousRecord) await putRecord(SECURE_STORE, previousRecord);
        else await deleteRecord(SECURE_STORE, recordId);
      } catch (restoreError) {
        // Preserve o erro original, que descreve a atualizacao que nao confirmou.
      }
      throw error;
    }
  }

  function queueBundleSave(device, bundle, shouldCommit = null) {
    const queuedSave = bundleSaveQueue
      .catch(() => null)
      .then(() => saveBundle(device, bundle, shouldCommit));
    bundleSaveQueue = queuedSave.catch(() => null);
    return queuedSave;
  }

  function validateBundle(bundle) {
    const models = Array.isArray(bundle?.modelos) ? bundle.modelos : [];
    const modelIds = models.map(model => String(model?.id || ''));
    const expectedModelIds = new Set(['yunet', 'sface']);
    const validModelDownloadUrl = model => {
      const modelId = String(model?.id || '');
      const downloadUrl = String(model?.download_url || '');
      return downloadUrl === `/api/v1/dispositivos/offline/modelos/${modelId}`
        || downloadUrl === `/api/v1/portal/ponto/offline/modelos/${modelId}`;
    };
    const validModels = models.length === expectedModelIds.size
      && new Set(modelIds).size === expectedModelIds.size
      && modelIds.every(id => expectedModelIds.has(id))
      && models.every(model => (
        /^[a-f0-9]{64}$/i.test(String(model?.sha256 || ''))
        && Number.isSafeInteger(Number(model?.size))
        && Number(model.size) > 0
        && validModelDownloadUrl(model)
      ));
    if (
      !bundle
      || !String(bundle.provision_id || '')
      || !String(bundle.provision_token || '')
      || typeof bundle.gps_fixo_hash !== 'string'
      || bundle.modelo_versao !== MODEL_VERSION
      || !validModels
    ) {
      throw new Error('Pacote facial offline invalido ou incompativel.');
    }
    if (!Array.isArray(bundle.referencias) || bundle.referencias.length === 0) {
      throw new Error('Pacote facial offline sem funcionarios autorizados.');
    }
    const invalidReference = bundle.referencias.some(reference => (
      !Number.isInteger(Number(reference?.funcionario_id_sistema))
      || !String(reference?.referencia_hash || '')
      || !String(reference?.embedding_hash || '')
      || !Array.isArray(reference?.embedding)
      || reference.embedding.length !== 128
      || reference.embedding.some(value => !Number.isFinite(Number(value)))
    ));
    if (invalidReference || !String(bundle.referencias_hash || '')) {
      throw new Error('Referencias faciais offline invalidas.');
    }
    const issuedAt = new Date(bundle.emitido_em);
    const expires = new Date(bundle.expira_em);
    if (
      !Number.isFinite(issuedAt.getTime())
      || !Number.isFinite(expires.getTime())
      || expires.getTime() <= issuedAt.getTime()
      || expires.getTime() <= Date.now()
    ) {
      throw new Error('Provisionamento facial offline expirado. Reconecte o quiosque.');
    }
    return bundle;
  }

  async function loadBundle(device) {
    const record = await getRecord(SECURE_STORE, bundleRecordId(device));
    if (!record) throw new Error('Quiosque ainda nao provisionado para contingencia facial.');
    return validateBundle(await decryptObject(device, 'provision', record));
  }

  async function cacheKioskShell() {
    if (!navigator.serviceWorker?.controller && !navigator.serviceWorker?.ready) return;
    const registration = await navigator.serviceWorker.ready;
    const worker = registration.active || navigator.serviceWorker.controller;
    worker?.postMessage({type: 'CACHE_KIOSK_SHELL'});
  }

  async function provision(device, options = {}) {
    assertCapability(device);
    assertPlatform();
    emitStatus('loading', 'Preparando contingencia facial em segundo plano...');
    try {
      const keys = await ensureKeys(device);
      const portal = portalMode(device);
      const data = await fetch(
        portal
          ? '/api/v1/portal/ponto/offline/provisionar'
          : '/api/v1/dispositivos/offline/provisionamentos',
        {
          method: 'POST',
          cache: 'no-store',
          headers: Object.assign({'Content-Type': 'application/json'}, portal ? csrfHeader() : {}),
          body: JSON.stringify({
            identificador_unico: device.identificador_unico,
            chave: device.chave,
            chave_publica_jwk: await exportPublicJwk(keys)
          })
        }
      ).then(readJson);
      const bundle = validateBundle(data.provisionamento);
      const persistedBundle = await queueBundleSave(device, bundle, options.shouldCommit);
      emitStatus(
        'ready',
        'Facial offline pronto',
        bundle.expira_em,
        bundle.referencias.length
      );
      // O cache da interface nao faz parte da confirmacao dos cadastros. Nao
      // mantenha a atualizacao manual aguardando esse trabalho secundario.
      void cacheKioskShell().catch(() => null);
      return persistedBundle;
    } catch (error) {
      const commitCancelled = typeof options.shouldCommit === 'function'
        && !options.shouldCommit();
      if (!error?.faceRefreshCancelled && !commitCancelled) {
        emitStatus('error', error.message || 'Contingencia facial indisponivel.');
      }
      throw error;
    }
  }

  async function readiness(device, loadModels = false) {
    try {
      assertCapability(device);
      assertPlatform();
      const bundle = await loadBundle(device);
      if (loadModels) await loadSessions(device, bundle);
      return {ready: true, bundle, message: 'Facial offline pronto'};
    } catch (error) {
      return {ready: false, bundle: null, message: error.message || 'Facial offline indisponivel'};
    }
  }

  function createCanvas(width, height) {
    if (typeof OffscreenCanvas !== 'undefined') return new OffscreenCanvas(width, height);
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    return canvas;
  }

  async function dataUrlToBitmap(dataUrl) {
    const response = await fetch(dataUrl);
    const blob = await response.blob();
    return createImageBitmap(blob);
  }

  function buildYunetTensor(imageData, width, height) {
    const pixels = imageData.data;
    const plane = width * height;
    const output = new Float32Array(plane * 3);
    for (let index = 0; index < plane; index += 1) {
      const source = index * 4;
      output[index] = pixels[source + 2];
      output[plane + index] = pixels[source + 1];
      output[plane * 2 + index] = pixels[source];
    }
    return output;
  }

  function clamp01(value) {
    return Math.max(0, Math.min(1, Number(value) || 0));
  }

  function boxIou(first, second) {
    const x1 = Math.max(first.x, second.x);
    const y1 = Math.max(first.y, second.y);
    const x2 = Math.min(first.x + first.width, second.x + second.width);
    const y2 = Math.min(first.y + first.height, second.y + second.height);
    const intersection = Math.max(0, x2 - x1) * Math.max(0, y2 - y1);
    const union = first.width * first.height + second.width * second.height - intersection;
    return union > 0 ? intersection / union : 0;
  }

  function decodeYunetOutputs(outputs, paddedWidth, paddedHeight, scoreThreshold = DETECTION_SCORE) {
    const faces = [];
    for (const stride of [8, 16, 32]) {
      const cls = outputs[`cls_${stride}`]?.data || [];
      const obj = outputs[`obj_${stride}`]?.data || [];
      const bbox = outputs[`bbox_${stride}`]?.data || [];
      const kps = outputs[`kps_${stride}`]?.data || [];
      const cols = Math.floor(paddedWidth / stride);
      const rows = Math.floor(paddedHeight / stride);
      for (let row = 0; row < rows; row += 1) {
        for (let col = 0; col < cols; col += 1) {
          const index = row * cols + col;
          const score = Math.sqrt(clamp01(cls[index]) * clamp01(obj[index]));
          if (score < scoreThreshold) continue;
          const cx = (col + bbox[index * 4]) * stride;
          const cy = (row + bbox[index * 4 + 1]) * stride;
          const width = Math.exp(Math.min(12, bbox[index * 4 + 2])) * stride;
          const height = Math.exp(Math.min(12, bbox[index * 4 + 3])) * stride;
          if (![cx, cy, width, height].every(Number.isFinite) || width <= 0 || height <= 0) continue;
          const landmarks = [];
          for (let point = 0; point < 5; point += 1) {
            landmarks.push([
              (kps[index * 10 + point * 2] + col) * stride,
              (kps[index * 10 + point * 2 + 1] + row) * stride
            ]);
          }
          faces.push({x: cx - width / 2, y: cy - height / 2, width, height, landmarks, score});
        }
      }
    }
    const kept = [];
    for (const face of faces.sort((a, b) => b.score - a.score).slice(0, 5000)) {
      if (!kept.some(existing => boxIou(face, existing) > NMS_THRESHOLD)) kept.push(face);
    }
    return kept;
  }

  function similarityTransform(source, destination = ALIGN_POINTS) {
    if (!Array.isArray(source) || source.length !== 5) throw new Error('Landmarks faciais invalidos.');
    const srcMean = [0, 1].map(axis => source.reduce((sum, point) => sum + point[axis], 0) / 5);
    const dstMean = [0, 1].map(axis => destination.reduce((sum, point) => sum + point[axis], 0) / 5);
    let denominator = 0;
    let real = 0;
    let imaginary = 0;
    for (let index = 0; index < 5; index += 1) {
      const x = source[index][0] - srcMean[0];
      const y = source[index][1] - srcMean[1];
      const u = destination[index][0] - dstMean[0];
      const v = destination[index][1] - dstMean[1];
      denominator += x * x + y * y;
      real += x * u + y * v;
      imaginary += x * v - y * u;
    }
    if (denominator <= 1e-8) throw new Error('Landmarks faciais degenerados.');
    const a = real / denominator;
    const b = imaginary / denominator;
    return {
      a,
      b,
      c: -b,
      d: a,
      e: dstMean[0] - a * srcMean[0] + b * srcMean[1],
      f: dstMean[1] - b * srcMean[0] - a * srcMean[1]
    };
  }

  function alignFace(sourceCanvas, landmarks) {
    const transform = similarityTransform(landmarks);
    const canvas = createCanvas(SFACE_SIZE, SFACE_SIZE);
    const context = canvas.getContext('2d', {willReadFrequently: true});
    context.fillStyle = '#000';
    context.fillRect(0, 0, SFACE_SIZE, SFACE_SIZE);
    context.setTransform(transform.a, transform.b, transform.c, transform.d, transform.e, transform.f);
    context.drawImage(sourceCanvas, 0, 0);
    context.setTransform(1, 0, 0, 1, 0, 0);
    return context.getImageData(0, 0, SFACE_SIZE, SFACE_SIZE);
  }

  function buildSfaceTensor(imageData) {
    const pixels = imageData.data;
    const plane = SFACE_SIZE * SFACE_SIZE;
    const output = new Float32Array(plane * 3);
    for (let index = 0; index < plane; index += 1) {
      const source = index * 4;
      output[index] = pixels[source];
      output[plane + index] = pixels[source + 1];
      output[plane * 2 + index] = pixels[source + 2];
    }
    return output;
  }

  function imageQuality(imageData) {
    const pixels = imageData.data;
    const width = imageData.width;
    const height = imageData.height;
    const gray = new Float32Array(width * height);
    let brightness = 0;
    for (let index = 0; index < gray.length; index += 1) {
      const source = index * 4;
      const value = 0.299 * pixels[source] + 0.587 * pixels[source + 1] + 0.114 * pixels[source + 2];
      gray[index] = value;
      brightness += value;
    }
    let laplacianSum = 0;
    let laplacianSquare = 0;
    let count = 0;
    for (let y = 1; y < height - 1; y += 1) {
      for (let x = 1; x < width - 1; x += 1) {
        const index = y * width + x;
        const value = gray[index - width] + gray[index + width] + gray[index - 1] + gray[index + 1] - 4 * gray[index];
        laplacianSum += value;
        laplacianSquare += value * value;
        count += 1;
      }
    }
    const mean = count ? laplacianSum / count : 0;
    return {
      brightness: brightness / Math.max(1, gray.length),
      sharpness: count ? laplacianSquare / count - mean * mean : 0
    };
  }

  function cosine(first, second) {
    if (!first || !second || first.length !== second.length) return 0;
    let dot = 0;
    let normFirst = 0;
    let normSecond = 0;
    for (let index = 0; index < first.length; index += 1) {
      const a = Number(first[index]);
      const b = Number(second[index]);
      dot += a * b;
      normFirst += a * a;
      normSecond += b * b;
    }
    const denominator = Math.sqrt(normFirst) * Math.sqrt(normSecond);
    return denominator > 0 ? dot / denominator : 0;
  }

  async function analyzeFace(dataUrl, device, bundle) {
    const runtime = await loadSessions(device, bundle);
    const bitmap = await dataUrlToBitmap(dataUrl);
    try {
      const scale = Math.min(1, DETECTION_INPUT_SIZE / Math.max(bitmap.width, bitmap.height));
      const width = Math.max(1, Math.round(bitmap.width * scale));
      const height = Math.max(1, Math.round(bitmap.height * scale));
      // O YuNet empacotado foi exportado com entrada fixa 640x640. A imagem
      // permanece proporcional e o espaco restante recebe padding preto.
      const paddedWidth = DETECTION_INPUT_SIZE;
      const paddedHeight = DETECTION_INPUT_SIZE;
      const canvas = createCanvas(paddedWidth, paddedHeight);
      const context = canvas.getContext('2d', {willReadFrequently: true});
      context.fillStyle = '#000';
      context.fillRect(0, 0, paddedWidth, paddedHeight);
      context.drawImage(bitmap, 0, 0, width, height);
      const imageData = context.getImageData(0, 0, paddedWidth, paddedHeight);
      const tensor = new global.ort.Tensor(
        'float32',
        buildYunetTensor(imageData, paddedWidth, paddedHeight),
        [1, 3, paddedHeight, paddedWidth]
      );
      const detection = await runtime.yunet.run({[runtime.yunet.inputNames[0]]: tensor});
      const faces = decodeYunetOutputs(detection, paddedWidth, paddedHeight)
        .filter(face => face.x < width && face.y < height);
      if (faces.length === 0) throw new Error('Nenhum rosto detectado pelo YuNet local.');
      if (faces.length !== 1) throw new Error('Apenas uma pessoa pode aparecer na camera.');
      const face = faces[0];
      if (Math.min(face.width, face.height) < 80) throw new Error('Aproxime o rosto da camera.');
      const aligned = alignFace(canvas, face.landmarks);
      const sfaceTensor = new global.ort.Tensor(
        'float32',
        buildSfaceTensor(aligned),
        [1, 3, SFACE_SIZE, SFACE_SIZE]
      );
      const recognition = await runtime.sface.run({[runtime.sface.inputNames[0]]: sfaceTensor});
      const output = recognition[runtime.sface.outputNames[0]]?.data;
      if (!output || output.length !== 128) throw new Error('Embedding SFace local invalido.');
      const firstEye = face.landmarks[0];
      const secondEye = face.landmarks[1];
      const eyeDistance = Math.max(Math.abs(secondEye[0] - firstEye[0]), 1);
      const eyeCenter = (firstEye[0] + secondEye[0]) / 2;
      const quality = imageQuality(aligned);
      return {
        embedding: Array.from(output),
        faceScale: Math.sqrt((face.width * face.height) / Math.max(1, width * height)),
        yawProxy: (face.landmarks[2][0] - eyeCenter) / eyeDistance,
        sharpness: quality.sharpness,
        brightness: quality.brightness
      };
    } finally {
      bitmap.close?.();
    }
  }

  async function recognizeOffline(frontalDataUrl, device) {
    assertCapability(device);
    assertPlatform();
    const bundle = await loadBundle(device);
    const frontal = await analyzeFace(frontalDataUrl, device, bundle);
    const threshold = Number(bundle.limiares?.cosseno ?? 0.45);
    if (Math.abs(frontal.yawProxy) > 0.45) throw new Error('Olhe de frente para a camera e tente novamente.');
    if (frontal.sharpness < 15) throw new Error('Imagem desfocada. Limpe a camera e tente novamente.');
    if (frontal.brightness < 25 || frontal.brightness > 235) {
      throw new Error('Iluminacao inadequada para reconhecimento offline.');
    }

    const scores = bundle.referencias.map(reference => ({
      reference,
      score: cosine(frontal.embedding, reference.embedding)
    })).sort((a, b) => b.score - a.score);
    if (!scores.length || scores[0].score < threshold) throw new Error('Rosto nao reconhecido no pacote offline.');
    const ambiguity = Number(bundle.limiares?.margem_ambiguidade ?? 0.08);
    if (scores[1] && scores[0].score - scores[1].score < ambiguity) {
      throw new Error('Reconhecimento facial ambiguo. Aguarde a conexao ou procure o RH.');
    }
    return {
      aprovado: true,
      status: 'aprovado_offline',
      confianca: Math.round(scores[0].score * 10000) / 10000,
      funcionario_id_sistema: Number(scores[0].reference.funcionario_id_sistema),
      referencia_hash: scores[0].reference.referencia_hash,
      bundle,
      frontalDataUrl
    };
  }

  async function dataUrlHash(dataUrl) {
    const response = await fetch(dataUrl);
    return sha256Hex(await response.arrayBuffer());
  }

  async function buildSignedProof(device, recognition, punch) {
    assertCapability(device);
    const keys = await ensureKeys(device);
    const bundle = recognition.bundle || await loadBundle(device);
    const nonce = crypto.getRandomValues(new Uint8Array(32));
    const confidencePpm = Math.round(Number(recognition.confianca) * 1_000_000);
    if (!Number.isInteger(confidencePpm)) {
      throw new Error('Metricas faciais offline invalidas.');
    }
    const data = {
      confianca_ppm: confidencePpm,
      data_hora_local: punch.data_hora_local,
      foto_hash: await dataUrlHash(recognition.frontalDataUrl),
      funcionario_id_sistema: Number(recognition.funcionario_id_sistema),
      gps_fixo_hash: bundle.gps_fixo_hash,
      modelo: MODEL_VERSION,
      nonce: bytesToBase64Url(nonce),
      provision_id: bundle.provision_id,
      provision_token: bundle.provision_token,
      referencia_hash: recognition.referencia_hash,
      status_revisao_derivado: 'horario_suspeito',
      timezone_dispositivo: punch.timezone_dispositivo,
      ultima_hora_servidor_conhecida: punch.ultima_hora_servidor_conhecida,
      uuid_batida: punch.uuid_batida,
      versao: 1
    };
    const signature = new Uint8Array(await crypto.subtle.sign(
      {name: 'ECDSA', hash: 'SHA-256'},
      keys.signingPrivateKey,
      encoder.encode(canonicalJson(data))
    ));
    if (signature.length !== 64) throw new Error('Assinatura ECDSA local invalida.');
    return {
      algoritmo: 'ECDSA-P256-SHA256',
      assinatura: bytesToBase64Url(signature),
      dados: data
    };
  }

  global.KioskOfflineFace = Object.freeze({
    provision,
    readiness,
    recognizeOffline,
    buildSignedProof,
    encryptQueuePayload,
    decryptQueueRecord,
    saveRecentPunches,
    loadRecentPunches,
    cacheKioskShell,
    __test__: Object.freeze({
      dbVersion: DB_VERSION,
      canonicalJson,
      cosine,
      decodeYunetOutputs,
      similarityTransform,
      buildYunetTensor,
      buildSfaceTensor,
      imageQuality,
      boxIou
    })
  });
})(window);
