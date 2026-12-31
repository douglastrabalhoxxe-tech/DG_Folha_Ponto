"""Provisionamento e validacao do reconhecimento facial offline do quiosque.

O navegador executa YuNet + SFace localmente. Uma batida assinada pelo
quiosque so e aceita na sincronizacao depois de validar toda a cadeia de
dispositivo, provisionamento, snapshot, tempo, GPS, integridade e assinatura
ECDSA. Nada deste modulo habilita o modo offline para tablets comuns: todas as
entradas exigem ``modo_kiosk=1``.

Requer *app context* do Flask: usa ``current_app``/``has_request_context``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import re
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from flask import current_app
from itsdangerous import BadSignature, URLSafeSerializer

from nucleo.field_crypto import decrypt_json, encrypt_json
from nucleo.tablet_data_crypto import decrypt_tablet_json
from servicos.reconhecimento_facial_service import (
    DEFAULT_AMBIGUITY_MARGIN,
    DEFAULT_COSINE_THRESHOLD,
    DETECTOR_MODEL,
    RECOGNIZER_MODEL,
    status_motor_facial,
)
from servicos.tablet_piloto_db import get_tablet_conn, init_tablet_piloto_db

PROVISION_VERSION = 1
OFFLINE_MODEL_VERSION = "yunet-2023mar+sface-2021dec-v1"
OFFLINE_PROOF_ALGORITHM = "ECDSA-P256-SHA256"
MAX_OFFLINE_PHOTO_BYTES = 3 * 1024 * 1024
EXPECTED_MODELS: dict[str, dict[str, Any]] = {
    "yunet": {
        "filename": "face_detection_yunet_2023mar.onnx",
        "path": DETECTOR_MODEL,
        "sha256": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    },
    "sface": {
        "filename": "face_recognition_sface_2021dec.onnx",
        "path": RECOGNIZER_MODEL,
        "sha256": "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    },
}
_B64URL_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _iso(value: Any) -> str:
    return value.isoformat(timespec="seconds")


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _sha256_bytes(value: Any) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_text(value: Any) -> str:
    return _sha256_bytes(str(value or "").encode("utf-8"))


def _b64url_decode(value: Any) -> bytes:
    text = str(value or "").strip()
    if not text or len(text) > 512 or not _B64URL_RE.fullmatch(text):
        raise ValueError("Prova offline em formato invalido.")
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError) as exc:
        raise ValueError("Prova offline em formato invalido.") from exc


def _provision_expires_at(issued_at: datetime) -> datetime:
    """Mantem o pacote facial local disponivel por um ano-calendario."""
    try:
        return issued_at.replace(year=issued_at.year + 1)
    except ValueError:
        # 29 de fevereiro nao existe em todos os anos; use o ultimo dia de fevereiro.
        return issued_at.replace(year=issued_at.year + 1, month=2, day=28)


def _serializer() -> URLSafeSerializer:
    config = cast(Mapping[str, Any], current_app.config)
    secret = str(config.get("SECRET_KEY") or "")
    if not secret:
        raise RuntimeError("SECRET_KEY nao configurada para o quiosque offline.")
    return URLSafeSerializer(secret, salt="tablet-kiosk-offline-provision-v1")


def _carregar_token_provisionamento(token: str) -> Any:
    """Le o token; na troca da SECRET, aceita tambem os emitidos com a anterior.

    A autoria da batida continua provada pela assinatura da chave do aparelho,
    conferida logo depois. Sem isso, a fila sem internet do quiosque se perderia.
    """
    serializer = _serializer()
    try:
        return serializer.loads(token)
    except BadSignature:
        anterior = os.getenv("FOLHA_PONTO_SECRET_ANTERIOR", "").strip()
        if not anterior:
            raise
        return URLSafeSerializer(anterior, salt="tablet-kiosk-offline-provision-v1").loads(token)


def _device_authorized(payload: Any) -> dict[str, Any]:
    init_tablet_piloto_db()
    payload_map = cast(dict[str, Any], payload or {})
    identificador = str(payload_map.get("identificador_unico") or "").strip()
    chave = str(
        payload_map.get("chave") or payload_map.get("codigo") or ""
    ).strip()
    if not identificador or not chave:
        raise ValueError("Dispositivo nao informado.")
    if len(chave) < 32:
        raise PermissionError(
            "Ative primeiro a credencial forte do quiosque pelo pareamento de uso unico."
        )
    chave_hash = _sha256_text(chave)
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT * FROM tablet_dispositivos
            WHERE identificador_unico=? AND chave_hash=?
              AND credencial_forte_hash=? AND status='ativo'
            """,
            (identificador, chave_hash, chave_hash),
        ).fetchone()
    if not row:
        raise PermissionError("Dispositivo nao autorizado.")
    device = dict(row)
    # A localização fixa do quiosque é protegida no banco principal. O
    # provisionamento é uma fronteira interna e precisa reidratá-la antes de
    # calcular o vínculo GPS assinado; os dados não são serializados na resposta.
    protected_token = str(device.get("dados_sensiveis_criptografados") or "")
    if protected_token:
        device.update(
            decrypt_tablet_json(
                protected_token,
                table="tablet_dispositivos",
                record=device["id"],
                field="dados_sensiveis",
            )
        )
    if not int(device.get("modo_kiosk") or 0):
        raise PermissionError(
            "Reconhecimento facial offline permitido somente no quiosque fixo autorizado."
        )
    return device


def _public_key_from_jwk(jwk: Any) -> Any:
    if not isinstance(jwk, dict):
        raise ValueError("Chave publica offline obrigatoria.")
    jwk = cast(dict[str, Any], jwk)
    if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256":
        raise ValueError("A chave offline deve usar ECDSA P-256.")
    x = _b64url_decode(jwk.get("x"))
    y = _b64url_decode(jwk.get("y"))
    if len(x) != 32 or len(y) != 32:
        raise ValueError("Chave publica offline invalida.")
    try:
        return ec.EllipticCurvePublicNumbers(
            int.from_bytes(x, "big"),
            int.from_bytes(y, "big"),
            ec.SECP256R1(),
        ).public_key()
    except ValueError as exc:
        raise ValueError("Chave publica offline invalida.") from exc


def _normalize_public_jwk(jwk: Any) -> dict[str, Any]:
    _public_key_from_jwk(jwk)
    return {
        "crv": "P-256",
        "ext": True,
        "key_ops": ["verify"],
        "kty": "EC",
        "x": str(jwk["x"]),
        "y": str(jwk["y"]),
    }


@lru_cache(maxsize=8)
def _model_hash_cached(path_text: Any, size: Any, modified_ns: Any) -> str:
    del size, modified_ns
    digest = hashlib.sha256()
    with Path(path_text).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _model_manifest() -> list[dict[str, Any]]:
    status = status_motor_facial(force=True)
    if not status.get("disponivel"):
        raise RuntimeError(status.get("erro") or "Motor facial indisponivel.")
    models: list[dict[str, Any]] = []
    for model_id, spec in EXPECTED_MODELS.items():
        path = Path(spec["path"])
        if not path.is_file():
            raise RuntimeError(f"Modelo facial ausente: {spec['filename']}.")
        stat = path.stat()
        digest = _model_hash_cached(str(path), stat.st_size, stat.st_mtime_ns)
        if digest != spec["sha256"]:
            raise RuntimeError(
                f"Integridade invalida do modelo facial: {spec['filename']}."
            )
        models.append(
            {
                "id": model_id,
                "filename": spec["filename"],
                "sha256": digest,
                "size": stat.st_size,
                "download_url": f"/api/tablet-piloto/offline/modelos/{model_id}",
            }
        )
    return models


def _active_references() -> list[dict[str, Any]]:
    with get_tablet_conn() as conn:
        rows = conn.execute("""
            SELECT f.funcionario_id_sistema,
                   b.embedding_criptografado, b.foto_cadastro_hash
            FROM tablet_funcionarios f
            JOIN tablet_biometrias b
              ON b.funcionario_id_sistema=f.funcionario_id_sistema
            WHERE f.autorizado_piloto=1
              AND f.status='Ativo'
              AND b.status='ativo'
              AND b.versao_modelo='sface-2021dec-v1'
            ORDER BY f.funcionario_id_sistema
            """).fetchall()
    references: list[dict[str, Any]] = []
    for row in rows:
        encrypted = decrypt_json(row["embedding_criptografado"] or "", default={})
        values = (
            cast(dict[str, Any], encrypted).get("valores")
            if isinstance(encrypted, dict)
            else None
        )
        if not isinstance(values, list):
            continue
        typed_values = cast(list[Any], values)
        if len(typed_values) != 128:
            continue
        try:
            embedding = [float(value) for value in typed_values]
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(value) for value in embedding):
            continue
        reference_hash = str(row["foto_cadastro_hash"] or "").strip()
        if not reference_hash:
            # Sem o hash do cadastro nao ha como detectar uma referencia trocada
            # entre a captura offline e a sincronizacao posterior.
            continue
        references.append(
            {
                "funcionario_id_sistema": int(row["funcionario_id_sistema"]),
                "modelo": "sface-2021dec-v1",
                "referencia_hash": reference_hash,
                "embedding_hash": _sha256_text(_canonical_json(embedding)),
                "embedding": embedding,
            }
        )
    if not references:
        raise ValueError(
            "Nenhuma biometria facial valida esta pronta para uso offline."
        )
    return references


def _references_hash(references: list[dict[str, Any]]) -> str:
    return _sha256_text(
        _canonical_json(
            [
                {
                    "embedding_hash": item["embedding_hash"],
                    "funcionario_id_sistema": item["funcionario_id_sistema"],
                    "referencia_hash": item["referencia_hash"],
                }
                for item in references
            ]
        )
    )


def _decode_reference_snapshot_rows(rows: Any) -> list[dict[str, Any]]:
    references: list[dict[str, Any]] = []
    for row in rows:
        if str(row["modelo_versao"] or "") != "sface-2021dec-v1":
            raise RuntimeError("Modelo do snapshot facial offline invalido.")
        payload = decrypt_json(row["embedding_criptografado"] or "", default={})
        values = (
            cast(dict[str, Any], payload).get("valores")
            if isinstance(payload, dict)
            else None
        )
        if not isinstance(values, list):
            raise RuntimeError("Snapshot facial offline corrompido.")
        typed_values = cast(list[Any], values)
        if len(typed_values) != 128:
            raise RuntimeError("Snapshot facial offline corrompido.")
        try:
            embedding = [float(value) for value in typed_values]
        except (TypeError, ValueError) as exc:
            raise RuntimeError("Snapshot facial offline corrompido.") from exc
        if not all(math.isfinite(value) for value in embedding):
            raise RuntimeError("Snapshot facial offline corrompido.")
        embedding_hash = _sha256_text(_canonical_json(embedding))
        if not hmac.compare_digest(
            embedding_hash,
            str(row["embedding_hash"] or ""),
        ):
            raise RuntimeError("Integridade do snapshot facial offline invalida.")
        references.append(
            {
                "funcionario_id_sistema": int(row["funcionario_id_sistema"]),
                "modelo": str(row["modelo_versao"] or ""),
                "referencia_hash": str(row["referencia_hash"] or ""),
                "embedding_hash": embedding_hash,
                "embedding": embedding,
            }
        )
    return references


def _persist_reference_snapshot(
    conn: Any,
    provision_id: Any,
    references: list[dict[str, Any]],
    expected_hash: Any,
) -> list[dict[str, Any]]:
    existing_rows = conn.execute(
        """
        SELECT funcionario_id_sistema, modelo_versao, referencia_hash,
               embedding_hash, embedding_criptografado
        FROM tablet_offline_referencias_snapshot
        WHERE provision_id=?
        ORDER BY funcionario_id_sistema
        """,
        (str(provision_id),),
    ).fetchall()
    if existing_rows:
        existing = _decode_reference_snapshot_rows(existing_rows)
        if not hmac.compare_digest(_references_hash(existing), str(expected_hash)):
            raise RuntimeError("Snapshot facial offline divergente do provisionamento.")
        return existing

    for reference in references:
        conn.execute(
            """
            INSERT INTO tablet_offline_referencias_snapshot (
                provision_id, funcionario_id_sistema, modelo_versao,
                referencia_hash, embedding_hash, embedding_criptografado
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                str(provision_id),
                int(reference["funcionario_id_sistema"]),
                str(reference["modelo"]),
                str(reference["referencia_hash"]),
                str(reference["embedding_hash"]),
                encrypt_json({"valores": reference["embedding"]}),
            ),
        )
    stored_rows = conn.execute(
        """
        SELECT funcionario_id_sistema, modelo_versao, referencia_hash,
               embedding_hash, embedding_criptografado
        FROM tablet_offline_referencias_snapshot
        WHERE provision_id=?
        ORDER BY funcionario_id_sistema
        """,
        (str(provision_id),),
    ).fetchall()
    stored = _decode_reference_snapshot_rows(stored_rows)
    if not stored or not hmac.compare_digest(
        _references_hash(stored),
        str(expected_hash),
    ):
        raise RuntimeError("Snapshot facial offline nao foi confirmado.")
    return stored


def _reference_snapshot_for_validation(
    provision: dict[str, Any],
) -> list[dict[str, Any]]:
    provision_id = str(provision["provision_id"])
    expected_hash = str(provision["referencias_hash"])
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT funcionario_id_sistema, modelo_versao, referencia_hash,
                   embedding_hash, embedding_criptografado
            FROM tablet_offline_referencias_snapshot
            WHERE provision_id=?
            ORDER BY funcionario_id_sistema
            """,
            (provision_id,),
        ).fetchall()
    if rows:
        references = _decode_reference_snapshot_rows(rows)
        if not hmac.compare_digest(_references_hash(references), expected_hash):
            raise PermissionError(
                "Snapshot facial offline divergente do provisionamento."
            )
        return references

    # Migra somente provisionamentos legados ainda reproduziveis exatamente.
    # Se qualquer referencia mudou, nao ha material historico suficiente para
    # inventar o snapshot antigo com seguranca.
    current_references = _active_references()
    if not hmac.compare_digest(
        _references_hash(current_references),
        expected_hash,
    ):
        raise PermissionError(
            "Snapshot facial historico indisponivel para este provisionamento legado."
        )
    with get_tablet_conn() as conn:
        return _persist_reference_snapshot(
            conn,
            provision_id,
            current_references,
            expected_hash,
        )


def _gps_fixed_hash_values(
    latitude: Any, longitude: Any, captured_at: Any
) -> str:
    if latitude is None or longitude is None:
        return ""
    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except (TypeError, ValueError):
        return ""
    if (
        not math.isfinite(latitude)
        or not math.isfinite(longitude)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        return ""
    return _sha256_text(
        _canonical_json(
            {
                "gps_latitude_fixa": format(latitude, ".8f"),
                "gps_localizacao_fixa_em": str(captured_at or ""),
                "gps_longitude_fixa": format(longitude, ".8f"),
                "gps_modo": "fixo",
            }
        )
    )


def _gps_fixed_hash(device: Any) -> str:
    device_map = cast(dict[str, Any], device or {})
    if str(device_map.get("gps_modo") or "") != "fixo":
        return ""
    return _gps_fixed_hash_values(
        device_map.get("gps_latitude_fixa"),
        device_map.get("gps_longitude_fixa"),
        device_map.get("gps_localizacao_fixa_em"),
    )


def _payload_fixed_gps_hash(payload: Any) -> str:
    payload_map = cast(dict[str, Any], payload or {})
    if str(payload_map.get("localizacao_status") or "") != "obtida":
        return ""
    return _gps_fixed_hash_values(
        payload_map.get("latitude"),
        payload_map.get("longitude"),
        payload_map.get("localizacao_capturada_em"),
    )


def _provision_token_payload(row: Any) -> dict[str, Any]:
    return {
        "dispositivo_id": int(row["dispositivo_id"]),
        "emitido_em": str(row["emitido_em"]),
        "expira_em": str(row["expira_em"]),
        "gps_fixo_hash": str(row["gps_fixo_hash"]),
        "manifesto_hash": str(row["manifesto_hash"]),
        "provision_id": str(row["provision_id"]),
        "public_key_fingerprint": str(row["chave_publica_fingerprint"]),
        "referencias_hash": str(row["referencias_hash"]),
        "versao": int(row["versao"]),
    }


def _offline_thresholds() -> dict[str, float]:
    try:
        cosine = float(
            os.getenv(
                "FOLHA_PONTO_FACE_COSINE_THRESHOLD",
                str(DEFAULT_COSINE_THRESHOLD),
            )
        )
        ambiguity = float(
            os.getenv(
                "FOLHA_PONTO_FACE_AMBIGUITY_MARGIN",
                str(DEFAULT_AMBIGUITY_MARGIN),
            )
        )
    except ValueError as exc:
        raise RuntimeError("Limiares do reconhecimento facial invalidos.") from exc
    if not math.isfinite(cosine) or not 0 < cosine <= 1:
        raise RuntimeError("Limiar de cosseno do reconhecimento facial invalido.")
    if not math.isfinite(ambiguity) or not 0 <= ambiguity <= 1:
        raise RuntimeError("Margem de ambiguidade do reconhecimento facial invalida.")
    return {"cosseno": cosine, "margem_ambiguidade": ambiguity}


def _portal_offline_facial_enabled() -> bool:
    return str(os.getenv("FOLHA_PONTO_PORTAL_OFFLINE_FACIAL", "")).strip().lower() in {
        "1", "true", "yes", "on"
    }


def _validar_gps_movel_portal(payload_map: Any) -> None:
    data = cast(dict[str, Any], payload_map or {})
    if str(data.get("localizacao_status") or "") != "obtida":
        raise ValueError("Localizacao GPS da batida offline do Portal e obrigatoria.")
    try:
        lat = float(data.get("latitude"))
        lon = float(data.get("longitude"))
    except (TypeError, ValueError) as exc:
        raise ValueError("Coordenadas GPS da batida offline do Portal invalidas.") from exc
    if (
        not math.isfinite(lat) or not math.isfinite(lon)
        or not -90.0 <= lat <= 90.0 or not -180.0 <= lon <= 180.0
    ):
        raise ValueError("Coordenadas GPS da batida offline do Portal fora de faixa.")


def provisionar_kiosk_offline(payload: Any) -> dict[str, Any]:
    """Autentica o quiosque e entrega referencias/modelos para uso local."""

    payload_map = cast(dict[str, Any], payload or {})
    device = _device_authorized(payload_map)
    public_jwk = _normalize_public_jwk(payload_map.get("chave_publica_jwk"))
    public_jwk_json = _canonical_json(public_jwk)
    public_fingerprint = _sha256_text(public_jwk_json)
    bound_fingerprint = str(
        device.get("offline_chave_publica_fingerprint") or ""
    ).strip()
    if bound_fingerprint and not hmac.compare_digest(
        bound_fingerprint, public_fingerprint
    ):
        raise PermissionError(
            "Chave forte do quiosque divergente. O RH deve regenerar o codigo de pareamento para autorizar a rotacao."
        )
    gps_fixed_hash = _gps_fixed_hash(device)
    if not gps_fixed_hash:
        raise PermissionError(
            "Defina a localizacao fixa do quiosque antes do provisionamento offline."
        )
    models = _model_manifest()
    references = _active_references()
    references_hash = _references_hash(references)
    thresholds = _offline_thresholds()
    now = _now()
    expires = _provision_expires_at(now)
    model_hashes = {item["id"]: item["sha256"] for item in models}

    manifest_content: dict[str, object] = {
        "dispositivo_id": int(device["id"]),
        "gps_fixo_hash": gps_fixed_hash,
        "limiares": thresholds,
        "modelos": model_hashes,
        "modelo_versao": OFFLINE_MODEL_VERSION,
        "public_key_fingerprint": public_fingerprint,
        "referencias_hash": references_hash,
        "versao": PROVISION_VERSION,
    }

    def manifest_hash(provision_id: Any, emitted_at: Any, expires_at: Any) -> str:
        return _sha256_text(
            _canonical_json(
                {
                    **manifest_content,
                    "emitido_em": emitted_at,
                    "expira_em": expires_at,
                    "provision_id": provision_id,
                }
            )
        )

    with get_tablet_conn() as conn:
        bind = conn.execute(
            """
            UPDATE tablet_dispositivos
            SET offline_chave_publica_fingerprint=?,
                offline_chave_rotacionada_em=CASE
                    WHEN COALESCE(offline_chave_publica_fingerprint, '')=''
                    THEN ? ELSE offline_chave_rotacionada_em END
            WHERE id=? AND (
                COALESCE(offline_chave_publica_fingerprint, '')=''
                OR offline_chave_publica_fingerprint=?
            )
            """,
            (public_fingerprint, _iso(now), int(device["id"]), public_fingerprint),
        )
        if not bind.rowcount:
            raise PermissionError(
                "Chave forte do quiosque nao autorizada. Regere o pareamento no painel do RH."
            )
        reusable = conn.execute(
            """
            SELECT * FROM tablet_offline_provisionamentos
            WHERE dispositivo_id=? AND status='ativo'
              AND chave_publica_fingerprint=?
              AND referencias_hash=?
              AND gps_fixo_hash=?
              AND expira_em>?
            ORDER BY id DESC LIMIT 1
            """,
            (
                int(device["id"]),
                public_fingerprint,
                references_hash,
                gps_fixed_hash,
                # Provisionamentos antigos de tres dias devem ser substituidos na
                # proxima consulta, sem apagar as referencias locais existentes.
                _iso(_provision_expires_at(now) - timedelta(days=30)),
            ),
        ).fetchone()
        if reusable and hmac.compare_digest(
            str(reusable["manifesto_hash"]),
            manifest_hash(
                str(reusable["provision_id"]),
                str(reusable["emitido_em"]),
                str(reusable["expira_em"]),
            ),
        ):
            provision_row: dict[str, Any] = dict(reusable)
        else:
            provision_id = str(uuid.uuid4())
            emitted_iso = _iso(now)
            expires_iso = _iso(expires)
            manifesto_hash = manifest_hash(provision_id, emitted_iso, expires_iso)
            conn.execute(
                """
                UPDATE tablet_offline_provisionamentos
                SET status='revogado'
                WHERE dispositivo_id=? AND status='ativo'
                  AND chave_publica_fingerprint<>?
                """,
                (int(device["id"]), public_fingerprint),
            )
            conn.execute(
                """
                INSERT INTO tablet_offline_provisionamentos (
                    provision_id, dispositivo_id, versao,
                    chave_publica_jwk, chave_publica_fingerprint,
                    referencias_hash, gps_fixo_hash, manifesto_hash,
                    emitido_em, expira_em,
                    status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ativo')
                """,
                (
                    provision_id,
                    int(device["id"]),
                    PROVISION_VERSION,
                    public_jwk_json,
                    public_fingerprint,
                    references_hash,
                    gps_fixed_hash,
                    manifesto_hash,
                    emitted_iso,
                    expires_iso,
                ),
            )
            provision_row = dict(
                conn.execute(
                    "SELECT * FROM tablet_offline_provisionamentos WHERE provision_id=?",
                    (provision_id,),
                ).fetchone()
            )
            conn.execute(
                """
                INSERT INTO tablet_auditoria (
                    entidade, entidade_id, acao, detalhes_json, origem
                ) VALUES ('dispositivo', ?, 'provisionar_facial_offline', ?, 'kiosk')
                """,
                (
                    str(device["id"]),
                    _canonical_json(
                        {
                            "provision_id": provision_id,
                            "expira_em": expires_iso,
                            "referencias": len(references),
                            "manifesto_hash": manifesto_hash,
                        }
                    ),
                    ),
                )
        _persist_reference_snapshot(
            conn,
            provision_row["provision_id"],
            references,
            provision_row["referencias_hash"],
        )

    token_payload = _provision_token_payload(provision_row)
    return {
        "provision_id": provision_row["provision_id"],
        "provision_token": _serializer().dumps(token_payload),
        "versao": PROVISION_VERSION,
        "modelo_versao": OFFLINE_MODEL_VERSION,
        "emitido_em": provision_row["emitido_em"],
        "expira_em": provision_row["expira_em"],
        "manifesto_hash": provision_row["manifesto_hash"],
        "gps_fixo_hash": gps_fixed_hash,
        "referencias_hash": references_hash,
        "limiares": thresholds,
        "modelos": models,
        "referencias": references,
    }


def provisionar_portal_offline(
    device: Any, payload: Any, funcionario_id: int | None = None,
) -> dict[str, Any]:
    """Provisiona a contingencia facial offline para o contexto do Portal.

    Espelha ``provisionar_kiosk_offline`` (mesmos controles criptograficos:
    chave P-256 do navegador vinculada ao dispositivo, manifesto hash, snapshot
    de referencias do roster autorizado, limiares, modelos), porem sem exigir
    localizacao fixa: o Portal e mobile e o GPS efetivo e capturado no momento
    de cada batida e revalidado na sincronizacao. ``device`` ja vem autorizado
    pela sessao do Portal (permissao ``portal.ponto.register`` + prova do
    navegador) — esta funcao NAO reautentica o quiosque.
    """

    device_map = cast(dict[str, Any], device or {})
    if not device_map.get("id"):
        raise PermissionError("Contexto do Portal invalido para provisionar offline.")
    if int(device_map.get("modo_kiosk") or 0):
        # O quiosque fixo continua usando provisionar_kiosk_offline (GPS fixo).
        raise PermissionError("Dispositivo do Portal nao deve ser um quiosque.")
    payload_map = cast(dict[str, Any], payload or {})
    public_jwk = _normalize_public_jwk(payload_map.get("chave_publica_jwk"))
    public_jwk_json = _canonical_json(public_jwk)
    public_fingerprint = _sha256_text(public_jwk_json)
    bound_fingerprint = str(
        device_map.get("offline_chave_publica_fingerprint") or ""
    ).strip()
    if bound_fingerprint and not hmac.compare_digest(
        bound_fingerprint, public_fingerprint
    ):
        raise PermissionError(
            "Chave forte do navegador divergente. Saia e entre novamente no Portal."
        )
    references = _active_references()
    if funcionario_id is not None:
        # SA-03: o Portal (aparelho pessoal) recebe so a referencia do proprio
        # funcionario; o snapshot persistido segue o mesmo recorte.
        references = [
            item for item in references
            if item["funcionario_id_sistema"] == int(funcionario_id)
        ]
        if not references:
            raise ValueError(
                "Nenhuma biometria facial valida esta pronta para uso offline."
            )
    references_hash = _references_hash(references)
    thresholds = _offline_thresholds()
    models = _model_manifest()
    # O Portal baixa os modelos pelo próprio endpoint (contexto do Portal),
    # nao pelo do quiosque.
    models = [
        dict(item, download_url=f"/api/v1/portal/ponto/offline/modelos/{item['id']}")
        for item in models
    ]
    now = _now()
    expires = _provision_expires_at(now)
    model_hashes = {item["id"]: item["sha256"] for item in models}

    manifest_content: dict[str, object] = {
        "dispositivo_id": int(device_map["id"]),
        "gps_fixo_hash": "",
        "limiares": thresholds,
        "modelos": model_hashes,
        "modelo_versao": OFFLINE_MODEL_VERSION,
        "origem": "portal",
        "public_key_fingerprint": public_fingerprint,
        "referencias_hash": references_hash,
        "versao": PROVISION_VERSION,
    }

    def manifest_hash(provision_id: Any, emitted_at: Any, expires_at: Any) -> str:
        return _sha256_text(
            _canonical_json(
                {
                    **manifest_content,
                    "emitido_em": emitted_at,
                    "expira_em": expires_at,
                    "provision_id": provision_id,
                }
            )
        )

    with get_tablet_conn() as conn:
        bind = conn.execute(
            """
            UPDATE tablet_dispositivos
            SET offline_chave_publica_fingerprint=?,
                offline_chave_rotacionada_em=CASE
                    WHEN COALESCE(offline_chave_publica_fingerprint, '')=''
                    THEN ? ELSE offline_chave_rotacionada_em END
            WHERE id=? AND (
                COALESCE(offline_chave_publica_fingerprint, '')=''
                OR offline_chave_publica_fingerprint=?
            )
            """,
            (public_fingerprint, _iso(now), int(device_map["id"]), public_fingerprint),
        )
        if not bind.rowcount:
            raise PermissionError(
                "Chave forte do navegador nao autorizada. Saia e entre novamente no Portal."
            )
        reusable = conn.execute(
            """
            SELECT * FROM tablet_offline_provisionamentos
            WHERE dispositivo_id=? AND status='ativo'
              AND chave_publica_fingerprint=?
              AND referencias_hash=?
              AND COALESCE(gps_fixo_hash, '')=''
              AND expira_em>?
            ORDER BY id DESC LIMIT 1
            """,
            (
                int(device_map["id"]),
                public_fingerprint,
                references_hash,
                _iso(_provision_expires_at(now) - timedelta(days=30)),
            ),
        ).fetchone()
        if reusable and hmac.compare_digest(
            str(reusable["manifesto_hash"]),
            manifest_hash(
                str(reusable["provision_id"]),
                str(reusable["emitido_em"]),
                str(reusable["expira_em"]),
            ),
        ):
            provision_row: dict[str, Any] = dict(reusable)
        else:
            provision_id = str(uuid.uuid4())
            emitted_iso = _iso(now)
            expires_iso = _iso(expires)
            manifesto_hash = manifest_hash(provision_id, emitted_iso, expires_iso)
            conn.execute(
                """
                UPDATE tablet_offline_provisionamentos
                SET status='revogado'
                WHERE dispositivo_id=? AND status='ativo'
                  AND chave_publica_fingerprint<>?
                """,
                (int(device_map["id"]), public_fingerprint),
            )
            conn.execute(
                """
                INSERT INTO tablet_offline_provisionamentos (
                    provision_id, dispositivo_id, versao,
                    chave_publica_jwk, chave_publica_fingerprint,
                    referencias_hash, gps_fixo_hash, manifesto_hash,
                    emitido_em, expira_em, status
                ) VALUES (?, ?, ?, ?, ?, ?, '', ?, ?, ?, 'ativo')
                """,
                (
                    provision_id,
                    int(device_map["id"]),
                    PROVISION_VERSION,
                    public_jwk_json,
                    public_fingerprint,
                    references_hash,
                    manifesto_hash,
                    emitted_iso,
                    expires_iso,
                ),
            )
            provision_row = dict(
                conn.execute(
                    "SELECT * FROM tablet_offline_provisionamentos WHERE provision_id=?",
                    (provision_id,),
                ).fetchone()
            )
            conn.execute(
                """
                INSERT INTO tablet_auditoria (
                    entidade, entidade_id, acao, detalhes_json, origem
                ) VALUES ('dispositivo', ?, 'provisionar_facial_offline_portal', ?, 'portal')
                """,
                (
                    str(device_map["id"]),
                    _canonical_json(
                        {
                            "provision_id": provision_id,
                            "expira_em": expires_iso,
                            "referencias": len(references),
                            "manifesto_hash": manifesto_hash,
                        }
                    ),
                ),
            )
        _persist_reference_snapshot(
            conn,
            provision_row["provision_id"],
            references,
            provision_row["referencias_hash"],
        )

    return {
        "provision_id": provision_row["provision_id"],
        "provision_token": _serializer().dumps(_provision_token_payload(provision_row)),
        "versao": PROVISION_VERSION,
        "modelo_versao": OFFLINE_MODEL_VERSION,
        "emitido_em": provision_row["emitido_em"],
        "expira_em": provision_row["expira_em"],
        "manifesto_hash": provision_row["manifesto_hash"],
        "gps_fixo_hash": "",
        "referencias_hash": references_hash,
        "limiares": thresholds,
        "modelos": models,
        "referencias": references,
    }


def obter_modelo_kiosk_offline(
    payload: Any, model_id: Any
) -> tuple[Path, dict[str, Any]]:
    """Retorna um modelo oficial somente depois de autenticar o quiosque."""

    _device_authorized(payload)
    model_id = str(model_id or "").strip().lower()
    spec = EXPECTED_MODELS.get(model_id)
    if not spec:
        raise ValueError("Modelo facial offline invalido.")
    manifest = {item["id"]: item for item in _model_manifest()}
    return Path(spec["path"]), manifest[model_id]


def obter_modelo_portal_offline(model_id: Any) -> tuple[Path, dict[str, Any]]:
    """Resolve o caminho de um modelo oficial do Portal.

    A autorizacao (sessao + permissao ``portal.ponto.register`` + prova do
    navegador) e feita na rota; aqui só resolvemos o arquivo, como no quiosque.
    """

    model_id = str(model_id or "").strip().lower()
    spec = EXPECTED_MODELS.get(model_id)
    if not spec:
        raise ValueError("Modelo facial offline invalido.")
    manifest = {item["id"]: item for item in _model_manifest()}
    return Path(spec["path"]), manifest[model_id]


def _parse_photo_data_url(value: Any) -> bytes:
    text = str(value or "")
    prefix = "data:image/jpeg;base64,"
    if not text.lower().startswith(prefix):
        raise ValueError("Foto facial offline invalida.")
    encoded = text.split(",", 1)[1]
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("Foto facial offline invalida.") from exc
    if not data or len(data) > MAX_OFFLINE_PHOTO_BYTES:
        raise ValueError("Foto facial offline vazia ou muito grande.")
    if len(data) < 4 or not data.startswith(b"\xff\xd8\xff"):
        raise ValueError("Foto facial offline nao e um JPEG valido.")
    return data


def _parse_local_datetime(value: Any) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Data/hora da prova offline invalida.") from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


def _parse_sqlite_utc_datetime(value: Any) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Data/hora de auditoria invalida.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone().replace(tzinfo=None)


def _capture_authority_cut(
    dispositivo: dict[str, Any], provision: dict[str, Any]
) -> tuple[datetime | None, str]:
    """Return the first administrative cut after this provision was issued.

    Provision rows currently have no ``revogado_em`` column.  Credential
    regeneration, device revocation and recreation are nevertheless recorded
    in the append-only tablet audit.  Keep using that server-side timestamp as
    the best available cut instead of the delivery time or the device clock.

    GPS redefinition has its own stricter historical-location validation below
    and is intentionally not folded into this credential/device cut.
    """

    device_id = str(int(dispositivo["id"]))
    identifier = str(dispositivo.get("identificador_unico") or "")
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT acao, detalhes_json, criado_em
            FROM tablet_auditoria
            WHERE entidade='dispositivo'
              AND entidade_id IN (?, ?)
              AND acao IN (
                    'regenerar_codigo_pareamento',
                    'revogar',
                    'salvar'
              )
            ORDER BY id
            """,
            (device_id, identifier),
        ).fetchall()
        next_key_provision = conn.execute(
            """
            SELECT emitido_em
            FROM tablet_offline_provisionamentos
            WHERE dispositivo_id=? AND id>?
              AND chave_publica_fingerprint<>?
            ORDER BY id
            LIMIT 1
            """,
            (
                int(dispositivo["id"]),
                int(provision["id"]),
                str(provision["chave_publica_fingerprint"]),
            ),
        ).fetchone()

    emitted = _parse_local_datetime(provision["emitido_em"])
    cuts: list[tuple[datetime, str]] = []
    for row in rows:
        try:
            cut_at = _parse_sqlite_utc_datetime(row["criado_em"])
        except ValueError:
            continue
        # ``salvar`` also records the initial device creation, which necessarily
        # precedes the provision.  Only later audit entries close this epoch.
        if cut_at <= emitted:
            continue
        cuts.append((cut_at, str(row["acao"] or "")))
    if next_key_provision:
        try:
            next_key_at = _parse_local_datetime(next_key_provision["emitido_em"])
        except ValueError:
            next_key_at = None
        if next_key_at is not None and next_key_at > emitted:
            cuts.append((next_key_at, "provisionar_nova_chave_offline"))
    if not cuts:
        return None, ""
    return min(cuts, key=lambda item: item[0])


def hash_pacote_offline(payload: Any) -> str:
    payload_map = cast(dict[str, Any], payload or {})
    proof_package: Any = payload_map.get("offline_pacote") or {}
    return _sha256_text(
        _canonical_json(
            {
                "data_hora_local": str(payload_map.get("data_hora_local") or ""),
                "funcionario_id_sistema": int(
                    payload_map.get("funcionario_id_sistema") or 0
                ),
                "offline_pacote": proof_package,
                "uuid_batida": str(payload_map.get("uuid_batida") or ""),
                "validacao_status": str(payload_map.get("validacao_status") or ""),
            }
        )
    )


def validar_batida_kiosk_offline(
    payload: Any, dispositivo: Any
) -> dict[str, Any]:
    """Valida a prova offline assinada antes de aceitar a batida.

    A identidade e decidida no quiosque pelo snapshot provisionado e fica
    vinculada ao pacote ECDSA. O servidor confere esse vinculo e todos os
    controles de autoridade, mas nao inicializa nem repete YuNet/SFace durante
    a sincronizacao posterior.
    """

    payload_map = cast(dict[str, Any], payload or {})
    dispositivo_map = cast(dict[str, Any], dispositivo or {})
    # Portal do Funcionario (mobile): reconhecimento offline com GPS por batida,
    # liberado SOMENTE atras da feature flag (padrao desligado => gate do quiosque).
    portal_offline = bool(
        _portal_offline_facial_enabled()
        and str(payload_map.get("origem") or "") == "portal"
        and not int(dispositivo_map.get("modo_kiosk") or 0)
    )
    if not portal_offline and (
        not dispositivo_map or not int(dispositivo_map.get("modo_kiosk") or 0)
    ):
        raise PermissionError(
            "Aprovacao facial offline permitida somente no quiosque fixo autorizado."
        )
    if str(payload_map.get("validacao_status") or "") != "aprovado_offline":
        raise ValueError("Status facial offline invalido.")
    if str(payload_map.get("modo") or "") != "offline":
        raise ValueError("Batida facial offline deve informar modo offline.")
    if portal_offline:
        # GPS movel: cada batida carrega a localizacao capturada no momento,
        # igual ao online (nao ha localizacao fixa no Portal).
        _validar_gps_movel_portal(payload_map)
    else:
        if str(dispositivo_map.get("gps_modo") or "") != "fixo":
            raise PermissionError(
                "Reconhecimento facial offline exige quiosque com localizacao fixa."
            )
        if (
            dispositivo_map.get("gps_latitude_fixa") is None
            or dispositivo_map.get("gps_longitude_fixa") is None
        ):
            raise PermissionError(
                "Defina a localizacao fixa do quiosque antes de usar a contingencia offline."
            )

    package = payload_map.get("offline_pacote")
    if not isinstance(package, dict):
        raise ValueError("Pacote de prova facial offline obrigatorio.")
    package = cast(dict[str, Any], package)
    if package.get("algoritmo") != OFFLINE_PROOF_ALGORITHM:
        raise ValueError("Algoritmo da prova facial offline invalido.")
    proof = package.get("dados")
    if not isinstance(proof, dict):
        raise ValueError("Dados da prova facial offline invalidos.")
    proof = cast(dict[str, Any], proof)
    expected_keys = {
        "confianca_ppm",
        "data_hora_local",
        "foto_hash",
        "funcionario_id_sistema",
        "gps_fixo_hash",
        "modelo",
        "nonce",
        "provision_id",
        "provision_token",
        "referencia_hash",
        "status_revisao_derivado",
        "timezone_dispositivo",
        "ultima_hora_servidor_conhecida",
        "uuid_batida",
        "versao",
    }
    legacy_liveness_keys = {
        "foto_movimento_hash",
        "prova_vida_acao",
        "prova_vida_movimento_ppm",
    }
    proof_keys = set(proof)
    legacy_liveness = proof_keys == expected_keys | legacy_liveness_keys
    if proof_keys != expected_keys and not legacy_liveness:
        raise ValueError("Campos da prova facial offline invalidos.")
    if int(proof.get("versao") or 0) != PROVISION_VERSION:
        raise ValueError("Versao da prova facial offline invalida.")
    if proof.get("modelo") != OFFLINE_MODEL_VERSION:
        raise ValueError("Versao do modelo facial offline invalida.")

    uuid_text = str(payload_map.get("uuid_batida") or "")
    try:
        parsed_uuid = uuid.UUID(uuid_text)
    except (ValueError, AttributeError) as exc:
        raise ValueError("UUID seguro da batida offline obrigatorio.") from exc
    if parsed_uuid.version != 4 or str(parsed_uuid) != uuid_text.lower():
        raise ValueError("UUID seguro da batida offline obrigatorio.")
    nonce = str(proof.get("nonce") or "")
    nonce_bytes = _b64url_decode(nonce)
    if len(nonce_bytes) != 32:
        raise ValueError("Nonce da batida offline invalido.")

    funcionario_id = int(payload_map.get("funcionario_id_sistema") or 0)
    try:
        confidence_value = float(str(payload_map.get("confianca") or ""))
    except (TypeError, ValueError) as exc:
        raise ValueError("Confianca facial offline invalida.") from exc
    minimum_confidence = float(
        os.getenv(
            "FOLHA_PONTO_FACE_COSINE_THRESHOLD",
            str(DEFAULT_COSINE_THRESHOLD),
        )
    )
    if (
        not math.isfinite(confidence_value)
        or confidence_value < minimum_confidence
        or confidence_value > 1.0
    ):
        raise ValueError("Confianca facial offline invalida.")
    confidence_ppm = int(round(confidence_value * 1_000_000))
    try:
        proof_confidence_ppm = int(str(proof.get("confianca_ppm") or ""))
    except (TypeError, ValueError) as exc:
        raise ValueError("Metrica facial offline invalida.") from exc
    if proof_confidence_ppm != confidence_ppm:
        raise ValueError("A prova facial nao corresponde a confianca da batida.")
    if proof.get("status_revisao_derivado") != "horario_suspeito":
        raise ValueError("Status derivado da batida facial offline invalido.")
    mirrored: dict[str, object] = {
        "uuid_batida": uuid_text,
        "funcionario_id_sistema": funcionario_id,
        "data_hora_local": str(payload_map.get("data_hora_local") or ""),
        "timezone_dispositivo": str(payload_map.get("timezone_dispositivo") or ""),
        "ultima_hora_servidor_conhecida": str(
            payload_map.get("ultima_hora_servidor_conhecida") or ""
        ),
    }
    for key, value in mirrored.items():
        if proof.get(key) != value:
            raise ValueError("A prova facial nao corresponde aos dados da batida.")

    photo = _parse_photo_data_url(payload_map.get("foto_data_url"))
    if _sha256_bytes(photo) != str(proof.get("foto_hash") or ""):
        raise ValueError("Integridade da foto facial offline invalida.")
    provision_id = str(proof.get("provision_id") or "")

    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT * FROM tablet_offline_provisionamentos
            WHERE provision_id=? AND dispositivo_id=?
            """,
            (provision_id, int(dispositivo["id"])),
        ).fetchone()
        gps_redefinition_rows = conn.execute(
            """
            SELECT *
            FROM tablet_auditoria
            WHERE entidade='dispositivo' AND entidade_id=?
              AND acao='configurar_gps'
            ORDER BY id DESC
            LIMIT 20
            """,
            (str(dispositivo["id"]),),
        ).fetchall()
        active_provision_rows = conn.execute(
            """
            SELECT id, gps_fixo_hash, emitido_em
            FROM tablet_offline_provisionamentos
            WHERE dispositivo_id=? AND status='ativo'
            ORDER BY id DESC
            """,
            (int(dispositivo["id"]),),
        ).fetchall()
    if not row:
        raise PermissionError("Provisionamento facial offline inexistente ou revogado.")
    provision = dict(row)
    punch_time = _parse_local_datetime(mirrored["data_hora_local"])
    capture_cut_at, capture_cut_reason = _capture_authority_cut(
        dispositivo,
        provision,
    )
    captured_before_authority_cut = bool(
        capture_cut_at is not None and punch_time <= capture_cut_at
    )
    if capture_cut_at is not None and punch_time > capture_cut_at:
        raise PermissionError(
            "A captura facial ocorreu depois do corte de autorizacao do quiosque."
        )
    bound_fingerprint = str(dispositivo.get("offline_chave_publica_fingerprint") or "")
    same_current_fingerprint = bool(
        bound_fingerprint
        and hmac.compare_digest(
            bound_fingerprint,
            str(provision["chave_publica_fingerprint"]),
        )
    )
    if not same_current_fingerprint:
        current_app.logger.warning(
            "Validacao offline com chave historica: corte_presente=%s, "
            "captura_pre_corte=%s, provisionamento_status=%s",
            capture_cut_at is not None,
            captured_before_authority_cut,
            str(provision.get("status") or ""),
        )
    if not same_current_fingerprint and not captured_before_authority_cut:
        raise PermissionError("Chave forte do provisionamento offline foi revogada.")
    provision_gps_hash = str(provision.get("gps_fixo_hash") or "")
    proof_gps_hash = str(proof.get("gps_fixo_hash") or "")
    if not portal_offline and (
        not provision_gps_hash or not hmac.compare_digest(
            proof_gps_hash, provision_gps_hash
        )
    ):
        raise PermissionError(
            "Localizacao fixa do provisionamento offline foi alterada."
        )
    now = _now()
    emitted = _parse_local_datetime(provision["emitido_em"])
    expires = _parse_local_datetime(provision["expira_em"])
    anchor_time = _parse_local_datetime(mirrored["ultima_hora_servidor_conhecida"])
    if punch_time > expires or punch_time < emitted - timedelta(minutes=5):
        raise PermissionError("Provisionamento facial offline expirado.")
    if punch_time > now + timedelta(minutes=5):
        raise ValueError("Horario futuro invalido na batida facial offline.")
    if anchor_time > now + timedelta(minutes=5):
        raise ValueError("Ancora de tempo do quiosque offline invalida.")
    if anchor_time < emitted - timedelta(
        minutes=5
    ) or anchor_time > punch_time + timedelta(minutes=5):
        raise ValueError("Ancora de tempo incoerente na batida facial offline.")

    current_gps_hash = "" if portal_offline else _gps_fixed_hash(dispositivo)
    historical_fixed_location = False
    recovered_current_location = False
    gps_redefined_at = ""
    if not portal_offline and current_gps_hash and hmac.compare_digest(provision_gps_hash, current_gps_hash):
        if (
            str(provision.get("status") or "") != "ativo"
            and not captured_before_authority_cut
        ):
            raise PermissionError(
                "Provisionamento facial offline inexistente ou revogado."
            )
    elif not portal_offline:
        payload_gps_hash = _payload_fixed_gps_hash(payload)
        current_provision_already_issued = False
        for active_row in active_provision_rows:
            if (
                int(active_row["id"]) <= int(provision["id"])
                or not current_gps_hash
                or not hmac.compare_digest(
                    str(active_row["gps_fixo_hash"] or ""),
                    current_gps_hash,
                )
            ):
                continue
            active_emitted = _parse_local_datetime(active_row["emitido_em"])
            if punch_time >= active_emitted - timedelta(minutes=5):
                current_provision_already_issued = True
                break
        if str(provision.get("status") or "") == "revogado":
            for raw_audit_row in gps_redefinition_rows:
                audit_row = dict(raw_audit_row)
                protected_details = str(audit_row.get("detalhes_criptografados") or "")
                if protected_details:
                    # Schema15 remove o JSON plaintext; autenticar o envelope
                    # com o id da auditoria, sem fallback em caso de adulteração.
                    details = decrypt_tablet_json(
                        protected_details,
                        table="tablet_auditoria",
                        record=audit_row["id"],
                        field="detalhes",
                    )
                else:
                    try:
                        details = json.loads(str(audit_row["detalhes_json"] or "{}"))
                    except (TypeError, ValueError, json.JSONDecodeError):
                        continue
                if (
                    not isinstance(details, dict)
                    or cast(dict[str, Any], details).get("localizacao_redefinida") is not True
                    or str(cast(dict[str, Any], details).get("gps_modo") or "") != "fixo"
                ):
                    continue
                try:
                    redefined_at = _parse_sqlite_utc_datetime(audit_row["criado_em"])
                except ValueError:
                    continue
                if redefined_at < emitted - timedelta(minutes=5):
                    continue
                if hmac.compare_digest(
                    payload_gps_hash, provision_gps_hash
                ) and punch_time <= redefined_at + timedelta(minutes=5):
                    historical_fixed_location = True
                    gps_redefined_at = _iso(redefined_at)
                    break
                if (
                    current_gps_hash
                    and hmac.compare_digest(payload_gps_hash, current_gps_hash)
                    and punch_time >= redefined_at - timedelta(minutes=5)
                    and not current_provision_already_issued
                ):
                    recovered_current_location = True
                    gps_redefined_at = _iso(redefined_at)
                    break
        if not historical_fixed_location and not recovered_current_location:
            raise PermissionError(
                "Localizacao fixa do quiosque mudou; sincronize apenas batidas "
                "vinculadas a localizacao anterior ou atual e reprovisione o terminal."
            )

    token_payload = _provision_token_payload(provision)
    try:
        signed_token_payload = _carregar_token_provisionamento(
            str(proof.get("provision_token") or "")
        )
    except BadSignature as exc:
        raise PermissionError(
            "Token do provisionamento facial offline invalido."
        ) from exc
    if signed_token_payload != token_payload:
        raise PermissionError("Token do provisionamento facial offline divergente.")

    signature = _b64url_decode(package.get("assinatura"))
    if len(signature) != 64:
        raise ValueError("Assinatura da prova facial offline invalida.")
    public_jwk = json.loads(provision["chave_publica_jwk"])
    public_key = _public_key_from_jwk(public_jwk)
    r = int.from_bytes(signature[:32], "big")
    s = int.from_bytes(signature[32:], "big")
    try:
        public_key.verify(
            encode_dss_signature(r, s),
            _canonical_json(proof).encode("utf-8"),
            ec.ECDSA(hashes.SHA256()),
        )
    except InvalidSignature as exc:
        raise PermissionError("Assinatura da prova facial offline invalida.") from exc

    references = _reference_snapshot_for_validation(provision)

    # A identificacao 1:N e a margem de ambiguidade foram verificadas no
    # quiosque e fazem parte do pacote ECDSA. Antes de confiar nessa identidade,
    # o servidor ancora a referencia declarada no snapshot historico e imutavel
    # daquele provisionamento. Nao ha reexecucao de YuNet/SFace neste caminho:
    # runtimes distintos podem divergir numericamente e prender uma prova
    # assinada valida em reenvio infinito.
    claimed_references = [
        reference
        for reference in references
        if (
            int(reference["funcionario_id_sistema"]) == funcionario_id
            and hmac.compare_digest(
                str(reference["referencia_hash"]),
                str(proof.get("referencia_hash") or ""),
            )
        )
    ]
    if len(claimed_references) != 1:
        raise PermissionError(
            "Referencia facial nao pertence ao snapshot do provisionamento."
        )
    return {
        "nonce": nonce,
        "provision_id": provision_id,
        "assinatura": str(package.get("assinatura") or ""),
        "pacote_hash": hash_pacote_offline(payload),
        # A confianca abaixo e a metrica assinada do quiosque; nao e uma nova
        # comparacao executada pelo servidor durante a entrega tardia.
        "confianca_servidor": round(confidence_value, 4),
        "gps_provisionamento_historico": historical_fixed_location,
        "gps_localizacao_atual_recuperada": recovered_current_location,
        "gps_redefinido_em": gps_redefined_at,
        "capturado_antes_corte_autorizacao": captured_before_authority_cut,
        "corte_autorizacao_em": (
            _iso(capture_cut_at) if capture_cut_at is not None else ""
        ),
        "corte_autorizacao_motivo": capture_cut_reason,
        "prova_evidencia": {
            "algoritmo": OFFLINE_PROOF_ALGORITHM,
            "assinatura": str(package.get("assinatura") or ""),
            "dados": proof,
            "gps_provisionamento_historico": historical_fixed_location,
            "gps_localizacao_atual_recuperada": recovered_current_location,
            "gps_redefinido_em": gps_redefined_at,
            "capturado_antes_corte_autorizacao": captured_before_authority_cut,
            "corte_autorizacao_em": (
                _iso(capture_cut_at) if capture_cut_at is not None else ""
            ),
            "corte_autorizacao_motivo": capture_cut_reason,
            "confianca_assinada_ppm": confidence_ppm,
            "identidade_assinada_quiosque": True,
            "validado_em": _iso(_now()),
        },
    }


def reservar_nonce_offline(conn: Any, dispositivo_id: Any, uuid_batida: Any, validation: Any):
    """Reserva o nonce na mesma transacao do INSERT da batida."""

    try:
        conn.execute(
            """
            INSERT INTO tablet_offline_nonces (
                dispositivo_id, provision_id, nonce, uuid_batida, pacote_hash
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                int(dispositivo_id),
                validation["provision_id"],
                validation["nonce"],
                str(uuid_batida),
                validation["pacote_hash"],
            ),
        )
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise ValueError("Replay de batida facial offline bloqueado.") from exc
        raise
