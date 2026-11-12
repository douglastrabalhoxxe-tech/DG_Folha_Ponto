---
name: folha-ponto-kiosk
description: Arquitetura do Kiosque/tablet offline facial do DG Folha Ponto: pareamento, provision ECDSA P-256, YuNet/SFace via cv2, GPS fixo, nonce anti-replay, fila de regularização manual. Use ao tocar bate-o ponto, reconhecimento facial, biometria, tablet ou sincronização offline.
---

# Skill: Kiosque/Tablet offline facial do DG Folha Ponto

## Componentes

| Peça | Papel |
|---|---|
| `servicos/tablet_piloto_service.py` | fluxo de batida: `registrar_batida`, `registrar_lote_batidas`, revisão, recibo, regularização manual |
| `servicos/tablet_piloto_db.py` | schema do tablet (`tablet_dispositivos`, `tablet_biometrias`, `tablet_batidas`, `tablet_funcionarios`, `tablet_auditoria`) |
| `servicos/kiosk_offline_facial_service.py` | provisionamento + validação da prova ECDSA P-256 (assinatura 64 bytes R‖S, SHA-256, P-256, comparação exif/lógico via `_canonical_json`) |
| `servicos/reconhecimento_facial_service.py` | motor facial YuNet/SFace via `cv2` + modelos reais em `dados/modelos_face/` |
| `servicos/assinatura_foto_migration_service.py` | SEC-021: migração de fotos legadas para envelope `.fpae` cifrado |
| `nucleo/signature_photo_crypto.py` | envelope/backup/rollback, write/read de `.fpae`, keyring provisionado |
| `models` | `tablet_biometrias` (embedding criptografado 128 dims), snapshot offline referenciado por `provision_id` |

## Fluxo da validação offline

1. RH cadastra biometria (foto → YuNet/SFace → embedding cifrado de 128 dims) → tablet autorizado.
2. `provisionar_kiosk_offline(payload)` (dispositivo com **GPS fixo**, chave pública P-256 do aparelho, referências e thresholds) → devolve `provision_token` (itsdangerous, SHA-256) + `manifesto_hash`.
3. Aparelho grava: snapshot de referências cifrado; nomeia época — o servidor **só** reconhece **snapshot imutável** daquele provision (GPS não pode mudar, fingerprint binding, expira ~3 dias).
4. O aparelho bate ponto offline assinando `proof` (P-256, SHA-256) com mesma chave; servidores confrontar provision no tablet DB.
5. Sincronização: prova revalidada server-side (assinatura, snapshot, GPS fixo, âncora temporal), nonce anti-replay registrado, e a batida lotes/gera o registro oficial no sistema principal.

## Casos cobertos por testes

- `tests/test_cob_kiosque_e2e.py` — batida ponta a ponta (recibo, lote, listagem, diagnóstico).
- `tests/test_cob_offline_provisionamento.py` / `test_cob_offline_validacao.py` — provisionamento, manifesto, assinatura, erro de GPS, revogação, replay (nonce).
- `tests/test_cob_regularizacao_fila_offline.py` — regularização manual da fila (assinatura ECDSA válida).
- `tests/test_cob_motor_facial_cobertura.py` — motor facial com imagens sintéticas (YuNet não detecta rosto sintético → ramos zero-face).
- `tests/test_cob_migracao_fotos_ciclo.py` — ciclo SEC-021 completo (envelope, ativação, remoção com backup).

## O que **não** se pode fazer

- Usar foto real de pessoa (privacidade) — YuNet falha com sintético por design;
- alterar `mode_kiosk`/GPS de um dispositivo real sem autorização;
- declarar cobertura facial-conclusão sem a foto/validação real;
- simplificar o anti-replay/GPS/hash por conveniência;
- habilitar a porta/serviço do Kiosque fora do escopo aprovado.

## Comandos úteis

```bash
# apenas testes de Kiosque/tablet
.venv/bin/python -m pytest -q tests/test_cob_kiosque_e2e.py tests/test_cob_tablet_fluxo.py tests/test_cob_offline_validacao.py tests/test_cob_regularizacao_fila_offline.py
# cobertura apenas kiosk_offline_facial_service
.venv/bin/python -m pytest -q --cov=servicos.kiosk_offline_facial_service --cov-report=term tests/test_cob_offline_validacao.py
```

Escreva/rode cada teste novo até verde; **nenhum teste pode falhar antes de prosseguir** (o usuário não aceita skips).
