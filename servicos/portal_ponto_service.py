"""Contexto interno do Portal: a permissao da sessao substitui o pareamento.

A credencial de dispositivo nunca sai do servidor. O token do navegador apenas
identifica o contexto; as rotas precisam validar a sessao e sua permissao atual.

Requer *app context* do Flask: usa ``current_app``/``has_request_context``.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeSerializer, URLSafeTimedSerializer

from servicos.tablet_piloto_db import get_tablet_conn, init_tablet_piloto_db
from servicos.tablet_piloto_service import listar_funcionarios_terminal

PORTAL_DEVICE_PREFIX = "portal-web-"
_TOKEN_SALT = "portal-ponto-browser-context-v1"
_TIMED_TOKEN_SALT = "portal-ponto-browser-context-v2"
_CONTEXTO_DIAS_PADRAO = 30


def contexto_max_age() -> int:
    """Validade da prova do navegador (FOLHA_PONTO_PORTAL_CONTEXTO_DIAS, 1..90)."""
    try:
        dias = int(os.getenv("FOLHA_PONTO_PORTAL_CONTEXTO_DIAS", _CONTEXTO_DIAS_PADRAO))
    except ValueError:
        dias = _CONTEXTO_DIAS_PADRAO
    return min(max(dias, 1), 90) * 86400


def _secret_anterior() -> str:
    """Chave de sessao substituida, aceita so para migrar aparelhos ja autorizados.

    Vale apenas durante a troca programada: retire ``FOLHA_PONTO_SECRET_ANTERIOR``
    depois que a validade da prova do navegador (``contexto_max_age``) passar.
    """
    return os.getenv("FOLHA_PONTO_SECRET_ANTERIOR", "").strip()


def _secret() -> bytes:
    value = current_app.config.get("SECRET_KEY")
    if not isinstance(value, (str, bytes)) or not value:
        raise RuntimeError("Chave de sessao do Portal nao configurada.")
    return value.encode("utf-8") if isinstance(value, str) else value


def _browser_uuid(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 36:
        raise ValueError("Identificador do navegador invalido.")
    try:
        browser_id = str(UUID(value))
    except (ValueError, AttributeError) as exc:
        raise ValueError("Identificador do navegador invalido.") from exc
    if value != browser_id:
        raise ValueError("Identificador do navegador invalido.")
    return browser_id


def _credential(browser_id: str, *, legacy: bool = False, secret: bytes | None = None) -> str:
    # SA-07: v2 usa subchave HKDF propria; v1 (SECRET_KEY direta) so e lida
    # para migrar no primeiro uso os dispositivos ja cadastrados.
    secret = secret or _secret()
    key = secret if legacy else HKDF(
        algorithm=hashes.SHA256(), length=32, salt=None,
        info=b"portal-web-credential-v2",
    ).derive(secret)
    return hmac.new(
        key,
        ("portal-ponto-internal-device-v1:" + browser_id).encode("ascii"),
        hashlib.sha256,
    ).hexdigest()


def _credential_digest(
    browser_id: str, *, legacy: bool = False, secret: bytes | None = None,
) -> str:
    credential = _credential(browser_id, legacy=legacy, secret=secret)
    return hashlib.sha256(credential.encode("ascii")).hexdigest()


def _digests_migraveis(browser_id: str) -> list[str]:
    """Credenciais antigas ja gravadas, trocadas pela atual no primeiro uso."""
    digests = [_credential_digest(browser_id, legacy=True)]
    anterior = _secret_anterior().encode()
    if anterior:
        digests += [
            _credential_digest(browser_id, legacy=legacy, secret=anterior)
            for legacy in (False, True)
        ]
    return digests


def _hashes_match(row: Any, digest: str) -> bool:
    return hmac.compare_digest(str(row["chave_hash"] or ""), digest) and hmac.compare_digest(
        str(row["credencial_forte_hash"] or ""), digest
    )


def _context_key(secret: bytes | None = None) -> bytes:
    # SA-07: subchave HKDF propria da prova do navegador, separada da sessao.
    return HKDF(
        algorithm=hashes.SHA256(), length=32, salt=None,
        info=b"folha-ponto/portal-context-v2",
    ).derive(secret or _secret())


def _serializer(secret: bytes | None = None) -> URLSafeTimedSerializer:
    # SA-02: a prova expira (contexto_max_age) e, sem sessao, so autoriza as
    # rotas de fila offline; contexto, foto e provisionamento exigem sessao.
    return URLSafeTimedSerializer(_context_key(secret), salt=_TIMED_TOKEN_SALT)


def _legacy_serializer() -> URLSafeSerializer:
    # Provas v1 (sem validade) so sao aceitas com sessao valida, para migrar o
    # aparelho para a prova com validade sem perder a fila local.
    return URLSafeSerializer(_secret(), salt=_TOKEN_SALT)


def _device(browser_id: str, *, create: bool = False) -> dict[str, Any]:
    identifier = PORTAL_DEVICE_PREFIX + browser_id
    digest = _credential_digest(browser_id)
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        if create:
            # Nao atualiza registros existentes, especialmente dispositivos do
            # Kiosque. Conflitos precisam passar por todas as verificacoes abaixo.
            conn.execute(
                """INSERT INTO tablet_dispositivos (
                    nome, identificador_unico, chave_hash, credencial_forte_hash,
                    credencial_forte_emitida_em, gps_modo, modo_kiosk,
                    codigo_pareamento, status
                ) VALUES (?, ?, ?, ?, ?, 'sempre', 0, '', 'ativo')
                ON CONFLICT(identificador_unico) DO NOTHING""",
                (
                    "Portal do Funcionario", identifier, digest, digest,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
        row = conn.execute(
            """SELECT id, identificador_unico, chave_hash, credencial_forte_hash,
                      status, modo_kiosk, gps_modo, codigo_pareamento
                 FROM tablet_dispositivos WHERE identificador_unico=?""",
            (identifier,),
        ).fetchone()
        legacy = row is not None and any(
            _hashes_match(row, antigo) for antigo in _digests_migraveis(browser_id)
        )
        if (
            row is None
            or row["status"] != "ativo"
            or int(row["modo_kiosk"] or 0) != 0
            or row["gps_modo"] != "sempre"
            or row["codigo_pareamento"]
            or not (legacy or _hashes_match(row, digest))
        ):
            raise PermissionError("Contexto do Portal invalido. Abra novamente a tela de batida.")
        if legacy:
            conn.execute(
                "UPDATE tablet_dispositivos SET chave_hash=?, credencial_forte_hash=?, "
                "credencial_forte_emitida_em=? WHERE id=?",
                (digest, digest, datetime.now().isoformat(timespec="seconds"), row["id"]),
            )
        return {
            "id": int(row["id"]),
            "nome": "Portal do Funcionario",
            "identificador_unico": identifier,
            "status": "ativo",
            "gps_modo": "sempre",
            "modo_kiosk": False,
        }


def _portal_photo_url(employee: dict[str, Any]) -> dict[str, Any]:
    result = dict(employee)
    if result.get("foto_url"):
        employee_id = int(result["funcionario_id_sistema"])
        result["foto_url"] = f"/api/v1/portal/ponto/foto/{employee_id}"
    return result


def _load_proof(token: Any, *, legacy: bool) -> tuple[dict[str, Any], float | None]:
    try:
        context, emitted = _serializer().loads(
            token, max_age=contexto_max_age(), return_timestamp=True,
        )
        return context, emitted.timestamp()
    except SignatureExpired:
        raise
    except BadSignature:
        if not legacy:
            raise
    anterior = _secret_anterior().encode()
    if anterior:
        try:
            # Sem horario de emissao: o chamador entrega uma prova nova.
            return _serializer(anterior).loads(token, max_age=contexto_max_age()), None
        except SignatureExpired:
            raise
        except BadSignature:
            pass
    return _legacy_serializer().loads(token), None


def _browser_from_proof(token: Any, *, legacy: bool = True) -> str:
    return _proof_info(token, legacy=legacy)[0]


def _proof_info(token: Any, *, legacy: bool = True) -> tuple[str, float | None]:
    if not isinstance(token, str) or not token or len(token) > 1024:
        raise PermissionError("Contexto do Portal ausente ou invalido.")
    try:
        context, emitted = _load_proof(token, legacy=legacy)
        if not isinstance(context, dict) or set(context) != {"v", "browser_id"}:
            raise ValueError("Contexto invalido.")
        if type(context["v"]) is not int or context["v"] != 1:
            raise ValueError("Versao de contexto invalida.")
        return _browser_uuid(context["browser_id"]), emitted
    except (BadSignature, ValueError, TypeError) as exc:
        raise PermissionError("Contexto do Portal invalido. Abra novamente a tela de batida.") from exc


def prova_contexto_valida(token: object) -> bool:
    """True se o token e uma prova de contexto do Portal assinada e integra.

    Usada pelo fallback offline das rotas de ponto: com a sessao expirada, a
    prova persistida no navegador continua autorizando o DISPOSITIVO (a face
    identifica o funcionario na prova da batida) ate expirar. Provas legadas
    sem validade nao valem sem sessao.
    """
    try:
        _browser_from_proof(token, legacy=False)
        return True
    except (PermissionError, ValueError):
        return False


def _own_photo_only(employee: dict[str, Any], funcionario_id: int | None) -> dict[str, Any]:
    # SA-03 (LGPD art. 11): o Portal e aparelho pessoal; so a foto do proprio
    # cadastro e oferecida. Colegas seguem identificados pela face no servidor.
    result = _portal_photo_url(employee)
    if result.get("foto_url") and (
        funcionario_id is None or int(result["funcionario_id_sistema"]) != int(funcionario_id)
    ):
        result["foto_url"] = ""
    return result


def criar_contexto_portal(
    payload: dict[str, Any], funcionario_id: int | None = None,
) -> dict[str, Any]:
    # Um UUID conhecido nao prova posse de um contexto existente. Recuperar o
    # aparelho exige a prova assinada anterior; novas identidades sao do servidor.
    # Prova presente mas invalida falha sem trocar o aparelho de uma fila antiga.
    proof = payload.get("contexto_portal")
    emitted: float | None = None
    if proof is None or proof == "":
        browser_id = str(uuid4())
    else:
        browser_id, emitted = _proof_info(proof)
    device = _device(browser_id, create=True)
    # Reusa a prova enquanto estiver na primeira metade da validade: evita
    # trocar o valor salvo a cada abertura (abas sincronizadas pelo storage).
    if emitted is not None and time.time() - emitted < contexto_max_age() / 2:
        token = proof
    else:
        token = _serializer().dumps({"v": 1, "browser_id": browser_id})
    return {
        "dispositivo": device,
        "funcionarios": [
            _own_photo_only(employee, funcionario_id)
            for employee in listar_funcionarios_terminal()
        ],
        "servidor_hora": datetime.now().isoformat(timespec="seconds"),
        "contexto_portal": token,
    }


def preparar_payload_portal(
    payload: dict[str, Any], *, legacy: bool = True,
) -> dict[str, Any]:
    """Confere o contexto e injeta autoridade interna sem restringir funcionario.

    ``legacy=False`` (fallback sem sessao) recusa provas v1 sem validade.
    """
    token = payload.get("chave")
    browser_id = _browser_from_proof(token, legacy=legacy)
    identifier = PORTAL_DEVICE_PREFIX + browser_id
    if payload.get("identificador_unico") != identifier:
        raise PermissionError("O dispositivo nao corresponde ao contexto do Portal.")
    _device(browser_id)
    credential = _credential(browser_id)

    def inject(item: dict[str, Any]) -> dict[str, Any]:
        result = dict(item)
        result.update(
            identificador_unico=identifier, chave=credential,
            origem="portal", modo_kiosk=False,
        )
        return result

    result = inject(payload)
    if "batidas" in payload:
        items = payload["batidas"]
        if not isinstance(items, list) or not 1 <= len(items) <= 10:
            raise ValueError("Envie de 1 a 10 batidas por lote.")
        prepared = []
        for item in items:
            if not isinstance(item, dict):
                raise ValueError("Batida deve ser um objeto JSON.")
            item_identifier = item.get("identificador_unico")
            item_token = item.get("chave")
            if (item_identifier and item_identifier != identifier) or (
                item_token and item_token != token
            ):
                raise PermissionError("Batida nao corresponde ao contexto do lote.")
            prepared.append(inject(item))
        result["batidas"] = prepared
    return result


def resultado_reconhecimento_portal(
    resultado: dict[str, Any], funcionario_id: int | None = None,
) -> dict[str, Any]:
    result = dict(resultado)
    if isinstance(result.get("funcionario"), dict):
        result["funcionario"] = (
            _portal_photo_url(result["funcionario"]) if funcionario_id is None
            else _own_photo_only(result["funcionario"], funcionario_id)
        )
    return result


def obter_dispositivo_portal(payload: dict[str, Any]) -> dict[str, Any]:
    """Resolve o dispositivo do Portal (com ``id``) a partir do token do contexto.

    Usado pelo provisionamento facial offline: reutiliza a mesma autoridade do
    contexto (prova assinada do navegador) sem repetir validacao de sessao —
    a rota segue garantindo sessao + permissao ``portal.ponto.register``.
    """

    token = payload.get("chave")
    browser_id = _browser_from_proof(token)
    identifier = PORTAL_DEVICE_PREFIX + browser_id
    if payload.get("identificador_unico") != identifier:
        raise PermissionError("O dispositivo nao corresponde ao contexto do Portal.")
    return _device(browser_id)
