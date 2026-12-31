"""Conferência de batidas repetidas e regularizações da fila."""

import secrets
from collections.abc import Mapping
from typing import cast

from nucleo.database import get_conn
from servicos.tablet.aplicacao import _sincronizar_batida_facial_principal
from servicos.tablet.comum import (
    _batida_pode_aplicar_principal,
    _log_auditoria,
    _mapping_or_empty,
    _normalizar_gps_modo,
    _normalizar_localizacao,
    _parse_iso,
    _protect_batida_sensitive,
    _required_tablet_batida_row_dict,
    _sha256,
)
from servicos.tablet.tipos import (
    SLOTS_PONTO,
    BatidaFilaBloqueadaError,
    BatidaIdempotenciaConflitoError,
    OfflineValidation,
    Record,
    _now_iso,
    _required_row_dict,
    _time_to_seconds,
    decrypt_ponto_row,
    encrypt_json,
    get_tablet_conn,
    hash_pacote_offline,
    reservar_nonce_offline,
    validar_batida_kiosk_offline,
)


def _resolver_batida_idempotente(
    payload: Mapping[str, object],
    dispositivo: Mapping[str, object],
    *,
    funcionario_id_permitido: object=None,
) -> Record | None:
    uuid_batida = str((payload or {}).get("uuid_batida") or "").strip()
    if not uuid_batida:
        return None
    with get_tablet_conn() as conn:
        row = conn.execute(
            "SELECT * FROM tablet_batidas WHERE uuid_batida=?",
            (uuid_batida,),
        ).fetchone()
    if not row:
        return None

    item = _required_tablet_batida_row_dict(row)
    if int(str(item.get("dispositivo_id") or 0)) != int(str(dispositivo["id"])):
        raise ValueError("UUID da batida pertence a outro dispositivo.")
    if funcionario_id_permitido is not None and int(
        str(item.get("funcionario_id_sistema") or 0)
    ) != int(str(funcionario_id_permitido)):
        raise PermissionError(
            "O funcionario do portal so pode consultar o proprio ponto."
        )
    regularizada = _consumir_regularizacao_manual_fila(
        payload,
        item,
        dispositivo,
    )
    if regularizada:
        return regularizada
    try:
        _validar_conteudo_batida_idempotente(payload, item, dispositivo)
    except BatidaIdempotenciaConflitoError as exc:
        campos_divergentes = tuple(getattr(exc, "campos_divergentes", ()))
        # Divergir APENAS em modo/validacao_status nao altera o conteudo
        # imutavel da batida (uuid, data/hora local, GPS e funcionario estao
        # identicos): e o reenvio da fila offline da mesma UUID apos queda da
        # resposta online. Trata como idempotente em vez de bloquear.
        if set(campos_divergentes) <= {"modo", "validacao_status"}:
            with get_tablet_conn() as conn:
                _log_auditoria(
                    conn,
                    "batida",
                    uuid_batida,
                    "reenvio_idempotente_modo_divergente",
                    {
                        "motivo": "mesmo_conteudo_imutavel_reenviado_pela_fila_offline",
                        "campos_divergentes": list(campos_divergentes),
                        "dispositivo_id": int(str(dispositivo["id"])),
                    },
                    origem="sistema:reconciliacao-fila",
                )
        else:
            # Registra somente o motivo estrutural da divergencia. Nao persiste
            # foto, coordenadas, credenciais ou o payload recebido na auditoria.
            with get_tablet_conn() as conn:
                ja_auditado = conn.execute(
                    """
                    SELECT 1 FROM tablet_auditoria
                    WHERE entidade='batida' AND entidade_id=?
                      AND acao='bloquear_reenvio_uuid_divergente'
                    LIMIT 1
                    """,
                    (uuid_batida,),
                ).fetchone()
                if not ja_auditado:
                    _log_auditoria(
                        conn,
                        "batida",
                        uuid_batida,
                        "bloquear_reenvio_uuid_divergente",
                        {
                            "motivo": "conteudo_imutavel_divergente",
                            "campos_divergentes": list(campos_divergentes),
                            "dispositivo_id": int(str(dispositivo["id"])),
                        },
                        origem="sistema:reconciliacao-fila",
                    )
            raise BatidaFilaBloqueadaError(campos_divergentes) from exc
    # Se a mesma UUID ja foi aplicada (ou pode ser reaplicada), devolve o
    # recibo existente. Isso cobre a queda da resposta online seguida pela
    # contingencia assinada no aparelho, sem criar uma segunda batida.
    if _batida_pode_aplicar_principal(item, dispositivo):
        return _sincronizar_batida_facial_principal(
            item,
            usuario=(
                "sistema:portal_retry"
                if str(item.get("origem") or "") == "portal"
                else "tablet-facial"
            ),
        )
    if str(item.get("status_aplicacao") or "") == "aplicado":
        return item
    if str((payload or {}).get("validacao_status") or "") == "aprovado_offline":
        pacote_hash = hash_pacote_offline(payload)
        pacote_antigo = str(item.get("offline_pacote_hash") or "")
        # Se a linha foi criada online (sem prova offline persistida), o reenvio
        #assinado pela fila offline e a mesma batida: aceita como idempotente.
        # So bloqueia quando ja existe outra prova offline divergente.
        if pacote_antigo and not secrets.compare_digest(pacote_antigo, pacote_hash):
            raise ValueError(
                "UUID da batida offline ja existe com outro pacote de prova."
            )
    return item


def _consumir_regularizacao_manual_fila(
    payload: Mapping[str, object] | None,
    item: Mapping[str, object],
    dispositivo: Mapping[str, object],
) -> Record | None:
    """Conclui uma conciliacao pontual usando o payload original do quiosque.

    A linha precisa ter sido criada previamente pelo fluxo administrativo com
    recibo oficial, dispositivo, funcionario e campo ja fixados. A primeira
    entrega posterior da mesma UUID completa os campos imutaveis com os valores
    assinados do aparelho e consome a autorizacao. Nenhuma outra UUID entra
    neste caminho.
    """

    if str(item.get("revisao_tipo") or "") != "regularizacao_manual_fila":
        return None
    if str(item.get("status_aplicacao") or "") != "aplicado":
        raise ValueError("Regularizacao manual da fila ainda nao foi aplicada.")

    payload = payload or {}
    if str(payload.get("validacao_status") or "") != "aprovado_offline":
        raise ValueError("Regularizacao exige a prova facial offline original.")
    if str(payload.get("modo") or "") != "offline":
        raise ValueError("Regularizacao exige a batida offline original.")
    try:
        funcionario_id = int(str(payload.get("funcionario_id_sistema") or 0))
    except (TypeError, ValueError) as exc:
        raise ValueError("Funcionario da regularizacao e invalido.") from exc
    if funcionario_id != int(str(item.get("funcionario_id_sistema") or 0)):
        raise PermissionError("A regularizacao pertence a outro funcionario.")

    data_hora_local = str(payload.get("data_hora_local") or "").strip()
    punch_at = _parse_iso(data_hora_local)
    campo = str(item.get("campo_ponto") or "")
    registro_id = int(str(item.get("registro_ponto_id") or 0))
    if not punch_at or campo not in SLOTS_PONTO or not registro_id:
        raise ValueError("Vinculo oficial da regularizacao e invalido.")
    with get_conn() as conn:
        raw_official = conn.execute(
            "SELECT * FROM registros_ponto WHERE id=? AND funcionario_id=?",
            (registro_id, funcionario_id),
        ).fetchone()
    official = decrypt_ponto_row(raw_official) if raw_official else None
    official_time = str((official or {}).get(campo) or "").strip()
    official_seconds = _time_to_seconds(official_time)
    punch_seconds = _time_to_seconds(punch_at.strftime("%H:%M:%S"))
    if (
        not official
        or str(official.get("data") or "") != punch_at.date().isoformat()
        or official_seconds is None
        or punch_seconds is None
        or abs(official_seconds - punch_seconds) > 3 * 60
    ):
        raise ValueError(
            "A batida pendente nao corresponde ao horario oficial regularizado."
        )

    manual_face_override = False
    try:
        validation = validar_batida_kiosk_offline(payload, dispositivo)
    except PermissionError as exc:
        message = str(exc)
        if "motivo=rosto_nao_detectado" not in message:
            raise
        # Todos os controles anteriores (dispositivo, assinatura, foto, nonce,
        # provisionamento, GPS, horario e referencia) foram validados antes da
        # comparacao que falhou. A autorizacao manual ja vinculou esta UUID a
        # um campo oficial dentro da tolerancia de tres minutos.
        package = _mapping_or_empty(payload.get("offline_pacote"))
        proof = _mapping_or_empty(package.get("dados"))
        validation = cast(OfflineValidation, {
            "nonce": str(proof.get("nonce") or ""),
            "provision_id": str(proof.get("provision_id") or ""),
            "assinatura": str(package.get("assinatura") or ""),
            "pacote_hash": hash_pacote_offline(payload),
            "confianca_servidor": float(str(payload.get("confianca") or 0.0)),
            "prova_evidencia": {
                "algoritmo": str(package.get("algoritmo") or ""),
                "assinatura": str(package.get("assinatura") or ""),
                "dados": proof,
                "regularizacao_manual": True,
                "falha_revalidacao": "rosto_nao_detectado",
                "regularizado_em": _now_iso(),
            },
        })
        manual_face_override = True

    package = _mapping_or_empty(payload.get("offline_pacote"))
    proof = _mapping_or_empty(package.get("dados"))
    sincronizado_em = _now_iso()
    localizacao = _normalizar_localizacao(payload)
    with get_tablet_conn() as conn:
        reservar_nonce_offline(
            conn,
            int(str(dispositivo["id"])),
            str(item.get("uuid_batida") or ""),
            validation,
        )
        conn.execute(
            """
            UPDATE tablet_batidas
            SET data_hora_local=?, timezone_dispositivo=?,
                ultima_hora_servidor_conhecida=?, validacao_status=?,
                confianca=?, modo=?, latitude=?, longitude=?,
                precisao_metros=?, localizacao_status=?,
                localizacao_capturada_em=?, localizacao_erro=?,
                hash_integridade=?, sincronizado_em=?,
                offline_provision_id=?, offline_nonce=?, offline_assinatura=?,
                offline_pacote_hash=?, offline_prova_criptografada=?,
                revisao_tipo='regularizacao_manual_fila_consumida',
                mapeamento_observacao='', erro_aplicacao=''
            WHERE uuid_batida=? AND dispositivo_id=?
              AND revisao_tipo='regularizacao_manual_fila'
            """,
            (
                data_hora_local,
                str(payload.get("timezone_dispositivo") or ""),
                str(payload.get("ultima_hora_servidor_conhecida") or ""),
                "aprovado_offline",
                float(str(payload.get("confianca") or 0.0)),
                "offline",
                localizacao["latitude"],
                localizacao["longitude"],
                localizacao["precisao_metros"],
                localizacao["status"],
                localizacao["capturada_em"],
                localizacao["erro"],
                _sha256(
                    f"{item.get('uuid_batida')}|{funcionario_id}|{data_hora_local}|"
                    f"{dispositivo['id']}|{localizacao['latitude']}|{localizacao['longitude']}"
                ),
                sincronizado_em,
                str(proof.get("provision_id") or validation.get("provision_id") or ""),
                str(proof.get("nonce") or validation.get("nonce") or ""),
                str(package.get("assinatura") or validation.get("assinatura") or ""),
                str(validation.get("pacote_hash") or ""),
                encrypt_json(_mapping_or_empty(validation.get("prova_evidencia"))),
                str(item.get("uuid_batida") or ""),
                int(str(dispositivo["id"])),
            ),
        )
        updated = conn.execute(
            "SELECT * FROM tablet_batidas WHERE uuid_batida=?",
            (str(item.get("uuid_batida") or ""),),
        ).fetchone()
        if not updated or str(updated["revisao_tipo"] or "") != (
            "regularizacao_manual_fila_consumida"
        ):
            raise ValueError("A regularizacao da fila ja foi consumida.")
        _protect_batida_sensitive(
            conn,
            updated["id"],
            updates={
                "latitude": localizacao["latitude"],
                "longitude": localizacao["longitude"],
                "precisao_metros": localizacao["precisao_metros"],
                "localizacao_erro": localizacao["erro"],
                "mapeamento_observacao": "",
                "erro_aplicacao": "",
            },
        )
        updated = conn.execute(
            "SELECT * FROM tablet_batidas WHERE id=?",
            (int(str(updated["id"])),),
        ).fetchone()
        _log_auditoria(
            conn,
            "batida",
            str(item.get("uuid_batida") or ""),
            "consumir_regularizacao_manual_fila",
            {
                "registro_ponto_id": registro_id,
                "campo_ponto": campo,
                "data_hora_local": data_hora_local,
                "revalidacao_facial_manual": manual_face_override,
            },
            origem="sistema:regularizacao-fila",
        )
    return _required_row_dict(updated)


def _validar_conteudo_batida_idempotente(
    payload: Mapping[str, object] | None,
    item: Mapping[str, object],
    dispositivo: Mapping[str, object],
) -> None:
    """A mesma UUID so pode repetir o conteudo imutavel da primeira batida."""
    payload = payload or {}
    divergencias: list[str] = []
    campos_texto = {
        "data_hora_local": str(payload.get("data_hora_local") or "").strip(),
        "validacao_status": str(payload.get("validacao_status") or "pendente"),
        "modo": str(payload.get("modo") or "online"),
    }
    for campo, esperado in campos_texto.items():
        if str(item.get(campo) or "") != esperado:
            divergencias.append(campo)

    funcionario_id = payload.get("funcionario_id_sistema")
    if funcionario_id not in (None, ""):
        try:
            if int(str(item.get("funcionario_id_sistema") or 0)) != int(str(funcionario_id)):
                divergencias.append("funcionario_id_sistema")
        except (TypeError, ValueError):
            divergencias.append("funcionario_id_sistema")

    if _normalizar_gps_modo(dispositivo.get("gps_modo")) != "fixo":
        localizacao = _normalizar_localizacao(payload)
        campos_localizacao = {
            "latitude": localizacao["latitude"],
            "longitude": localizacao["longitude"],
            "precisao_metros": localizacao["precisao_metros"],
            "localizacao_status": localizacao["status"],
            "localizacao_capturada_em": localizacao["capturada_em"],
        }
        for campo, esperado in campos_localizacao.items():
            atual = item.get(campo)
            if campo in {"latitude", "longitude", "precisao_metros"}:
                atual = float(str(atual)) if atual not in (None, "") else None
            if atual != esperado:
                divergencias.append(campo)

    if divergencias:
        exc = BatidaIdempotenciaConflitoError(
            "UUID da batida ja existe com conteudo imutavel divergente."
        )
        exc.campos_divergentes = tuple(sorted(set(divergencias)))
        raise exc
