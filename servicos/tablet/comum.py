"""Validações, conversões e proteção de dados compartilhadas pelas partes do quiosque."""

import hashlib
import json
import math
import secrets
import sqlite3
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any, cast

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from nucleo.structured_logger import redact_log_details
from nucleo.tablet_data_crypto import decrypt_tablet_json, encrypt_tablet_json, tablet_data_mac
from servicos.tablet.tipos import (
    BATIDA_MIN_INTERVAL_MINUTES,
    RECONHECIMENTO_TOKEN_MAX_AGE_SECONDS,
    SLOT_LABELS,
    SLOTS_PONTO,
    ApkInfo,
    AplicacaoPontoPrincipalError,
    Record,
    _normalizar_apk_tipo,
    _required_row_dict,
    _row_dict,
    _tablet_protected_column,
    android_apk_info,
    decrypt_text,
    get_funcionario,
    serializar_android_apk_info,
)


def _sqlite_esta_ocupado(exc: BaseException):
    error_name = str(getattr(exc, "sqlite_errorname", "") or "")
    if error_name.startswith(("SQLITE_BUSY", "SQLITE_LOCKED")):
        return True
    message = str(exc or "").casefold()
    return "locked" in message or "database is busy" in message


def _reconhecimento_serializer():
    config = cast(Mapping[str, Any], current_app.config)
    secret = config.get("SECRET_KEY")
    if not isinstance(secret, (str, bytes)) or not secret:
        raise RuntimeError(
            "SECRET_KEY nao configurada para validar o reconhecimento facial."
        )
    return URLSafeTimedSerializer(secret, salt="tablet-piloto-reconhecimento-v1")


def _float_or_none(value: object):
    if value in (None, ""):
        return None
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def _normalizar_prova_vida_info(prova_vida: Mapping[str, object] | None=None):
    prova_vida = prova_vida or {}
    return {
        "status": str(prova_vida.get("status") or "").strip(),
        "motivo": str(prova_vida.get("motivo") or "").strip(),
        "acao": str(prova_vida.get("acao") or "").strip(),
        "confianca": _float_or_none(prova_vida.get("confianca")),
        "movimento": _float_or_none(prova_vida.get("movimento")),
    }


def _prova_vida_desativada():
    return _normalizar_prova_vida_info(
        {
            "status": "nao_exigida",
            "motivo": "desativada",
            "acao": "",
            "confianca": None,
            "movimento": None,
        }
    )


def _emitir_token_reconhecimento(
    identificador: object,
    funcionario_id: int | str | None,
    *,
    uuid_batida: object="",
    data_hora_local: object="",
):
    payload = {
        "identificador_unico": str(identificador),
        "funcionario_id_sistema": int(str(funcionario_id)),
    }
    uuid_batida = str(uuid_batida or "").strip()
    data_hora_local = str(data_hora_local or "").strip()
    if bool(uuid_batida) != bool(data_hora_local):
        raise ValueError(
            "UUID e data/hora da batida devem ser informados juntos no reconhecimento."
        )
    if uuid_batida:
        if len(uuid_batida) > 100:
            raise ValueError("UUID da batida invalido.")
        horario = _parse_iso(data_hora_local)
        if not horario:
            raise ValueError("Data/hora da batida invalida no reconhecimento.")
        if abs((datetime.now() - horario).total_seconds()) > (
            RECONHECIMENTO_TOKEN_MAX_AGE_SECONDS
        ):
            raise ValueError(
                "Data/hora da batida fora da janela segura do reconhecimento."
            )
        payload.update(
            {
                "versao": 2,
                "uuid_batida": uuid_batida,
                "data_hora_local": data_hora_local,
            }
        )
    return _reconhecimento_serializer().dumps(payload)


def _validar_token_reconhecimento(
    token: object,
    identificador: object,
    funcionario_id: int | str | None,
    *,
    uuid_batida: object="",
    data_hora_local: object="",
) -> Record:
    if not token:
        raise ValueError("Validacao facial ausente. Capture o rosto novamente.")
    try:
        raw_payload, emitido_em = cast(
            tuple[object, object],
            _reconhecimento_serializer().loads(str(token), return_timestamp=True),
        )
    except SignatureExpired as exc:
        raise ValueError(
            "Validacao facial expirada. Capture o rosto novamente."
        ) from exc
    except BadSignature as exc:
        raise ValueError(
            "Validacao facial invalida. Capture o rosto novamente."
        ) from exc
    payload = _mapping_or_empty(raw_payload)
    if not isinstance(emitido_em, datetime):
        raise ValueError("Data de emissao da validacao facial invalida.")
    if str(payload.get("identificador_unico") or "") != str(identificador) or int(
        str(payload.get("funcionario_id_sistema") or 0)
    ) != int(str(funcionario_id or 0)):
        raise ValueError("Validacao facial nao corresponde a esta batida.")
    if int(str(payload.get("versao") or 1)) >= 2:
        uuid_esperada = str(uuid_batida or "").strip()
        horario_esperado = str(data_hora_local or "").strip()
        if (
            not uuid_esperada
            or not horario_esperado
            or str(payload.get("uuid_batida") or "") != uuid_esperada
            or str(payload.get("data_hora_local") or "") != horario_esperado
        ):
            raise ValueError("Validacao facial nao corresponde a esta batida.")
        horario = _parse_iso(horario_esperado)
        emitido_local = emitido_em.astimezone().replace(tzinfo=None)
        if not horario or abs((emitido_local - horario).total_seconds()) > (
            RECONHECIMENTO_TOKEN_MAX_AGE_SECONDS
        ):
            raise ValueError(
                "Horario da batida nao corresponde ao reconhecimento facial."
            )
        return {**payload, "entrega_tardia_segura": True}

    # Compatibilidade temporaria com clientes anteriores: tokens sem UUID e
    # horario vinculados continuam estritamente limitados a dois minutos.
    try:
        _reconhecimento_serializer().loads(
            str(token), max_age=RECONHECIMENTO_TOKEN_MAX_AGE_SECONDS
        )
    except SignatureExpired as exc:
        raise ValueError(
            "Validacao facial expirada. Capture o rosto novamente."
        ) from exc
    except BadSignature as exc:
        raise ValueError(
            "Validacao facial invalida. Capture o rosto novamente."
        ) from exc
    return payload


def _sha256(value: object):
    return hashlib.sha256(str(value or "").encode("utf-8")).hexdigest()


def _pairing_hmac_key() -> bytes:
    """Chave HMAC para códigos de pareamento (F-04: HMAC com chave do servidor).

    A chave fica no .env, fora do banco e dos backups. Quem vazar só o banco
    não consegue testar candidatos offline.
    """
    import os

    k = os.environ.get("FOLHA_PONTO_PAIRING_KEY")
    if not k:
        raise RuntimeError("FOLHA_PONTO_PAIRING_KEY nao definida")
    return k.encode()


def _hash_codigo_pareamento(codigo: str) -> str:
    """HMAC-SHA256 do código de pareamento com chave do servidor."""
    import hashlib
    import hmac

    return hmac.new(_pairing_hmac_key(), codigo.encode(), hashlib.sha256).hexdigest()


def _codigo_pareamento_expirado(pareamento_expira_em: str | None) -> bool:
    """Verifica se o código de pareamento expirou."""
    if not pareamento_expira_em:
        return True
    try:
        expira = datetime.fromisoformat(pareamento_expira_em)
    except (TypeError, ValueError):
        return True
    return datetime.now() >= expira


def _gerar_codigo_pareamento(tamanho: int = 8) -> str:
    """Gera código de pareamento com mais entropia (F-04: 8 dígitos)."""
    return "".join(secrets.choice("0123456789") for _ in range(tamanho))


def _pairing_attempt_keys(identificador: object, ip_origem: object):
    from nucleo.limite_pareamento import attempt_keys

    return attempt_keys(identificador, ip_origem)


def _pairing_rate_check(identificador: object, ip_origem: object):
    # R-04: limite compartilhado, com expiracao e limite de tamanho das
    # chaves; em caso de indisponibilidade do armazenamento compartilhado o
    # contador local permanece em uso (fail-safe, sem bloquear o Kiosque).
    from nucleo.limite_pareamento import verificar

    verificar(identificador, ip_origem)


def _pairing_rate_failure(identificador: object, ip_origem: object):
    from nucleo.limite_pareamento import registrar_falha

    registrar_falha(identificador, ip_origem)


def _pairing_rate_success(identificador: object, ip_origem: object):
    from nucleo.limite_pareamento import registrar_sucesso

    registrar_sucesso(identificador, ip_origem)


def _tablet_data_protection_enabled(conn: sqlite3.Connection) -> bool:
    if not _tablet_protected_column(
        conn, "tablet_batidas", "dados_sensiveis_criptografados"
    ):
        return False
    row = conn.execute(
        "SELECT valor FROM tablet_configuracoes WHERE chave='versao_schema'"
    ).fetchone()
    try:
        return bool(row and int(str(row["valor"] or 0)) >= 15)
    except (TypeError, ValueError):
        return False


def _merge_tablet_protected(
    item: Record,
    *,
    table: str,
    record: object,
    token_field: str,
    field: str,
) -> Record:
    token = str(item.get(token_field) or "")
    if token:
        protected = decrypt_tablet_json(
            token,
            table=table,
            record=record,
            field=field,
        )
        item.update(protected)
    item.pop(token_field, None)
    return item


def _tablet_batida_row_dict(row: object) -> Record | None:
    item = _row_dict(row)
    if not item:
        return None
    record = item.get("uuid_batida") or item.get("id")
    if item.get("dados_sensiveis_criptografados"):
        _merge_tablet_protected(
            item,
            table="tablet_batidas",
            record=record,
            token_field="dados_sensiveis_criptografados",
            field="dados_sensiveis",
        )
    item.pop("integridade_mac", None)
    return item


def _required_tablet_batida_row_dict(row: object) -> Record:
    item = _tablet_batida_row_dict(row)
    if item is None:
        raise ValueError("Batida tablet esperada nao foi encontrada.")
    return item


def _hydrate_funcionario_identity(item: Record) -> Record:
    fid = item.get("funcionario_id_sistema")
    if fid in (None, ""):
        return item
    if str(item.get("nome") or item.get("funcionario_nome") or "").strip():
        return item
    principal = _row_dict(
        get_funcionario(int(str(fid)), force_all=True, system_access=True)
    )
    if principal:
        item["nome"] = principal.get("nome") or ""
        item["cargo"] = principal.get("cargo") or ""
        item["departamento"] = principal.get("departamento") or ""
        item["funcionario_nome"] = principal.get("nome") or ""
        item["funcionario_cargo"] = principal.get("cargo") or ""
    return item


def _mapping_or_empty(value: object) -> Record:
    if not isinstance(value, Mapping):
        return {}
    mapping = cast(Mapping[object, object], value)
    return {str(key): item for key, item in mapping.items()}


def _comando_sincronizacao_row_dict(
    row: object,
    incluir_auditoria: bool = True,
) -> Record | None:
    item = _row_dict(row)
    if not item:
        return None
    item.pop("dispositivo_id", None)
    if not incluir_auditoria:
        item.pop("solicitado_por", None)
    item["concluido_em"] = item.get("finalizado_em") or ""
    item["erro_em"] = (
        item.get("finalizado_em") or "" if item.get("status") == "erro" else ""
    )
    item["resultado"] = {
        "enviados": int(str(item.get("total_enviado") or 0)),
        "aceitos": int(str(item.get("total_aceito") or 0)),
        "rejeitados": int(str(item.get("total_rejeitado") or 0)),
        "pendentes": int(str(item.get("total_pendente") or 0)),
        "batidas_sincronizadas": int(str(item.get("total_aceito") or 0)),
        "pendentes_restantes": int(str(item.get("total_pendente") or 0)),
    }
    return item


def _dispositivo_row_dict(row: object) -> Record | None:
    item = _row_dict(row)
    if not item:
        return None
    if item.get("dados_sensiveis_criptografados"):
        _merge_tablet_protected(
            item,
            table="tablet_dispositivos",
            record=item.get("id"),
            token_field="dados_sensiveis_criptografados",
            field="dados_sensiveis",
        )
    item.pop("chave_hash", None)
    item.pop("credencial_forte_hash", None)
    item.pop("offline_chave_publica_fingerprint", None)
    codigo = str(item.get("codigo_pareamento") or "")
    item["codigo_pareamento"] = decrypt_text(codigo) if codigo else ""
    apk_tipo_status = item.get("apk_tipo") or "ponto"
    item["apk_publicado"] = _apk_publicado_serializado(apk_tipo_status)
    item["apk_status"] = _apk_status_dispositivo(
        apk_tipo_status,
        item.get("apk_versao"),
    )
    return item


def _required_dispositivo_row_dict(row: object) -> Record:
    item = _dispositivo_row_dict(row)
    if item is None:
        raise ValueError("Dispositivo esperado nao foi encontrado.")
    return item


def _dispositivo_aplica_direto(dispositivo: Mapping[str, object] | None):
    return bool(dispositivo and int(str(dispositivo.get("modo_kiosk") or 0)))


def _validacao_facial_aprovada(status: object):
    return str(status or "") in {"aprovado", "aprovado_offline"}


def _funcionario_principal_ativo(
    funcionario: Mapping[str, object] | None,
) -> bool:
    if not funcionario:
        return False
    ativo = funcionario.get("ativo")
    return (
        int(str(ativo if ativo is not None else 1)) == 1
        and str(funcionario.get("status") or "Ativo").strip().lower() == "ativo"
    )


def _batida_pode_aplicar_principal(batida: Mapping[str, object] | None, dispositivo: Mapping[str, object] | None=None):
    if not _validacao_facial_aprovada((batida or {}).get("validacao_status")):
        return False
    if str((batida or {}).get("status_revisao") or "") == "rejeitada":
        return False
    if str((batida or {}).get("status_aplicacao") or "") == "aplicado":
        return False
    if str((batida or {}).get("origem") or "") == "portal":
        return not bool(int(str((batida or {}).get("horario_suspeito") or 0)))
    if str((batida or {}).get("status_revisao") or "") in {"aprovada", "revisada"}:
        return True
    if dispositivo is not None and _dispositivo_aplica_direto(dispositivo):
        return not bool(int(str((batida or {}).get("horario_suspeito") or 0)))
    return False


def _exigir_recibo_oficial_portal(
    batida: Mapping[str, object],
) -> Record:
    """Nao confirma uma batida facial do portal antes do ponto oficial."""
    item = dict(batida)
    if (
        str(item.get("origem") or "") == "portal"
        and _validacao_facial_aprovada(item.get("validacao_status"))
        and (
            str(item.get("status_aplicacao") or "") != "aplicado"
            or not item.get("registro_ponto_id")
            or not str(item.get("campo_ponto") or "").strip()
        )
    ):
        raise AplicacaoPontoPrincipalError(
            "A batida facial permanece segura, mas o ponto oficial ainda nao confirmou a aplicacao."
        )
    return dict(batida)


def _normalizar_gps_modo(value: object):
    modo = str(value or "sempre").strip().lower()
    if modo not in {"sempre", "fixo"}:
        raise ValueError("Modo de GPS invalido.")
    return modo


def _apk_publicado_info(apk_tipo: object) -> ApkInfo:
    try:
        return android_apk_info(_normalizar_apk_tipo(apk_tipo))
    except ValueError:
        return android_apk_info("ponto")


def _apk_status_dispositivo(apk_tipo: object, apk_versao: object) -> Record:
    tipo = _normalizar_apk_tipo(apk_tipo)
    instalada = str(apk_versao or "").strip()
    publicado = _apk_publicado_info(tipo)
    esperada = str(publicado.get("version") or "").strip()
    if not instalada:
        status = "nao_informado"
        detalhe = (
            f"Esperado {esperada}."
            if esperada
            else "Versao esperada ainda nao configurada."
        )
    elif esperada and instalada != esperada:
        status = "desatualizado"
        detalhe = f"Instalado {instalada}; esperado {esperada}."
    elif not publicado.get("available"):
        status = "publicacao_indisponivel"
        detalhe = (
            "Versao informada, mas o APK publicado nao foi encontrado no servidor."
        )
    else:
        status = "atualizado"
        detalhe = f"Instalado {instalada}."
    return {
        "tipo": tipo,
        "status": status,
        "ok": status == "atualizado",
        "instalada": instalada,
        "esperada": esperada,
        "sha256_publicado": publicado.get("sha256") or "",
        "responsavel": publicado.get("responsavel") or "",
        "publicado_em": publicado.get("publicado_em") or "",
        "detalhe": detalhe,
    }


def _apk_publicado_serializado(apk_tipo: object) -> Record:
    info = serializar_android_apk_info(_apk_publicado_info(apk_tipo))
    info.pop("path_text", None)
    return info


def _localizacao_fixa_dispositivo(dispositivo: Mapping[str, object] | None):
    if not dispositivo or _normalizar_gps_modo(dispositivo.get("gps_modo")) != "fixo":
        return None
    latitude = dispositivo.get("gps_latitude_fixa")
    longitude = dispositivo.get("gps_longitude_fixa")
    if latitude in (None, "") or longitude in (None, ""):
        return None
    try:
        latitude = float(str(latitude))
        longitude = float(str(longitude))
        precisao = dispositivo.get("gps_precisao_fixa")
        precisao = float(str(precisao)) if precisao not in (None, "") else None
    except (TypeError, ValueError):
        return None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    return {
        "latitude": latitude,
        "longitude": longitude,
        "precisao_metros": precisao,
        "status": "obtida",
        "capturada_em": str(dispositivo.get("gps_localizacao_fixa_em") or ""),
        "erro": "",
    }


def _protect_device_sensitive(
    conn: sqlite3.Connection,
    dispositivo_id: object,
    *,
    local_instalacao: object | None = None,
    gps: Mapping[str, object] | None = None,
    clear_gps: bool = False,
) -> None:
    if not _tablet_protected_column(
        conn, "tablet_dispositivos", "dados_sensiveis_criptografados"
    ):
        return
    row = conn.execute(
        "SELECT * FROM tablet_dispositivos WHERE id=?",
        (int(str(dispositivo_id)),),
    ).fetchone()
    item = _row_dict(row) or {}
    token = str(item.get("dados_sensiveis_criptografados") or "")
    protected: Record = {}
    if token:
        protected = decrypt_tablet_json(
            token,
            table="tablet_dispositivos",
            record=dispositivo_id,
            field="dados_sensiveis",
        )
    else:
        protected = {
            "local_instalacao": item.get("local_instalacao") or "",
            "gps_latitude_fixa": item.get("gps_latitude_fixa"),
            "gps_longitude_fixa": item.get("gps_longitude_fixa"),
            "gps_precisao_fixa": item.get("gps_precisao_fixa"),
        }
    if local_instalacao is not None:
        protected["local_instalacao"] = str(local_instalacao or "")
    if clear_gps:
        protected.update(
            {
                "gps_latitude_fixa": None,
                "gps_longitude_fixa": None,
                "gps_precisao_fixa": None,
            }
        )
    if gps is not None:
        protected.update(
            {
                "gps_latitude_fixa": gps.get("latitude"),
                "gps_longitude_fixa": gps.get("longitude"),
                "gps_precisao_fixa": gps.get("precisao_metros"),
            }
        )
    encrypted = encrypt_tablet_json(
        protected,
        table="tablet_dispositivos",
        record=dispositivo_id,
        field="dados_sensiveis",
    )
    conn.execute(
        """
        UPDATE tablet_dispositivos
        SET dados_sensiveis_criptografados=?, local_instalacao='',
            gps_latitude_fixa=NULL, gps_longitude_fixa=NULL,
            gps_precisao_fixa=NULL
        WHERE id=?
        """,
        (encrypted, int(str(dispositivo_id))),
    )


_TABLET_PUNCH_SENSITIVE_FIELDS = (
    "obra_local",
    "geolocalizacao_justificativa",
    "latitude",
    "longitude",
    "precisao_metros",
    "localizacao_erro",
    "motivo_rejeicao",
    "observacao",
    "revisado_por",
    "erro_aplicacao",
    "mapeamento_observacao",
)


def _protect_batida_sensitive(
    conn: sqlite3.Connection,
    batida_id: object,
    *,
    updates: Mapping[str, object] | None = None,
) -> None:
    if not _tablet_protected_column(
        conn, "tablet_batidas", "dados_sensiveis_criptografados"
    ):
        return
    row = conn.execute(
        "SELECT * FROM tablet_batidas WHERE id=?",
        (int(str(batida_id)),),
    ).fetchone()
    item = _row_dict(row) or {}
    record = item.get("uuid_batida") or item.get("id")
    token = str(item.get("dados_sensiveis_criptografados") or "")
    if token:
        protected = decrypt_tablet_json(
            token,
            table="tablet_batidas",
            record=record,
            field="dados_sensiveis",
        )
    else:
        protected = {
            field: item.get(field)
            for field in _TABLET_PUNCH_SENSITIVE_FIELDS
            if item.get(field) not in (None, "")
        }
    if updates:
        for field, value in updates.items():
            if field in _TABLET_PUNCH_SENSITIVE_FIELDS:
                protected[field] = value
    encrypted = encrypt_tablet_json(
        protected,
        table="tablet_batidas",
        record=record,
        field="dados_sensiveis",
    )
    mac = tablet_data_mac(
        json.dumps(
            {
                "uuid": record,
                "funcionario_id": item.get("funcionario_id_sistema"),
                "dispositivo_id": item.get("dispositivo_id"),
                "data_hora_local": item.get("data_hora_local"),
                "dados_sensiveis": protected,
            },
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        ),
        domain=f"tablet_batidas:{record}",
    )
    conn.execute(
        """
        UPDATE tablet_batidas
        SET dados_sensiveis_criptografados=?, integridade_mac=?,
            obra_local='', geolocalizacao_justificativa='',
            latitude=NULL, longitude=NULL, precisao_metros=NULL,
            localizacao_erro='', motivo_rejeicao='', observacao='',
            revisado_por='', erro_aplicacao='', mapeamento_observacao='',
            hash_integridade=''
        WHERE id=?
        """,
        (encrypted, mac, int(str(batida_id))),
    )


def _normalizar_obra_local(value: object):
    return " ".join(str(value or "").split())[:120]


def _join_unique_notes(*notes: object) -> str:
    parts: list[str] = []
    seen: set[str] = set()
    for note in notes:
        for part in str(note or "").split(" | "):
            clean = " ".join(part.split())
            key = clean.casefold()
            if clean and key not in seen:
                parts.append(clean)
                seen.add(key)
    return " | ".join(parts)


def _batida_exige_obra_local(dispositivo: Mapping[str, object] | None, localizacao: Mapping[str, object] | None):
    if not dispositivo or _dispositivo_aplica_direto(dispositivo):
        return False
    if _normalizar_gps_modo(dispositivo.get("gps_modo")) == "fixo":
        return False
    return str((localizacao or {}).get("status") or "") == "obtida"


def _log_auditoria(
    conn: sqlite3.Connection,
    entidade: object,
    entidade_id: int | str | None,
    acao: object,
    detalhes: Mapping[str, object] | None=None,
    origem: object="system",
    schema: object="",
):
    table = f"{schema}.tablet_auditoria" if schema else "tablet_auditoria"
    pragma = (
        f"PRAGMA {schema}.table_info(tablet_auditoria)"
        if schema
        else "PRAGMA table_info(tablet_auditoria)"
    )
    protected = any(
        str(row["name"]) == "detalhes_criptografados"
        for row in conn.execute(pragma).fetchall()
    )
    safe_details = redact_log_details(dict(detalhes or {}))
    cur = conn.execute(
        f"""
        INSERT INTO {table} (
            entidade, entidade_id, acao, detalhes_json, origem
        ) VALUES (?, ?, ?, ?, ?)
        """,
        (
            str(entidade or ""),
            str(entidade_id or ""),
            str(acao or ""),
            (
                "{}"
                if protected
                else json.dumps(safe_details, ensure_ascii=False, sort_keys=True)
            ),
            str(origem or "system"),
        ),
    )
    if protected:
        token = encrypt_tablet_json(
            safe_details,
            table="tablet_auditoria",
            record=cur.lastrowid,
            field="detalhes",
        )
        conn.execute(
            f"UPDATE {table} SET detalhes_criptografados=? WHERE id=?",
            (token, cur.lastrowid),
        )


def _parse_iso(value: object):
    raw = str(value or "").strip()
    if not raw:
        return None
    parsed = None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00").replace("T", " "))
    except ValueError:
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed and parsed.tzinfo is not None:
        return parsed.astimezone().replace(tzinfo=None)
    return parsed


def _normalizar_localizacao(payload: Mapping[str, object]) -> Record:
    latitude_raw = payload.get("latitude")
    longitude_raw = payload.get("longitude")
    status = str(payload.get("localizacao_status") or "").strip().lower()
    capturada_em = str(payload.get("localizacao_capturada_em") or "").strip()
    erro = str(payload.get("localizacao_erro") or "").strip()[:500]

    sem_latitude = latitude_raw in (None, "")
    sem_longitude = longitude_raw in (None, "")
    if sem_latitude and sem_longitude:
        if status == "obtida":
            raise ValueError("Localizacao marcada como obtida sem coordenadas.")
        return {
            "latitude": None,
            "longitude": None,
            "precisao_metros": None,
            "status": status or "nao_informada",
            "capturada_em": capturada_em,
            "erro": erro,
        }
    if sem_latitude != sem_longitude:
        raise ValueError("Latitude e longitude devem ser informadas juntas.")

    try:
        latitude = float(str(latitude_raw))
        longitude = float(str(longitude_raw))
    except (TypeError, ValueError) as exc:
        raise ValueError("Coordenadas de localizacao invalidas.") from exc
    if not math.isfinite(latitude) or not -90 <= latitude <= 90:
        raise ValueError("Latitude de localizacao invalida.")
    if not math.isfinite(longitude) or not -180 <= longitude <= 180:
        raise ValueError("Longitude de localizacao invalida.")

    precisao_raw = payload.get("precisao_metros")
    precisao = None
    if precisao_raw not in (None, ""):
        try:
            precisao = float(str(precisao_raw))
        except (TypeError, ValueError) as exc:
            raise ValueError("Precisao da localizacao invalida.") from exc
        if not math.isfinite(precisao) or precisao < 0:
            raise ValueError("Precisao da localizacao invalida.")
    if capturada_em and not _parse_iso(capturada_em):
        raise ValueError("Data/hora da localizacao invalida.")

    return {
        "latitude": latitude,
        "longitude": longitude,
        "precisao_metros": precisao,
        "status": "obtida",
        "capturada_em": capturada_em,
        "erro": "",
    }


def _date_part(value: object):
    dt = _parse_iso(value)
    if dt:
        return dt.date().isoformat()
    raw = str(value or "").strip()
    return raw[:10] if len(raw) >= 10 else ""


def _time_part(value: object):
    dt = _parse_iso(value)
    if dt:
        return dt.strftime("%H:%M:%S")
    raw = str(value or "").strip()
    return raw[11:19] if len(raw) >= 19 else ""


def _time_to_min(value: object):
    raw = str(value or "").strip()
    if not raw:
        return 0
    try:
        hour, minute = raw.split(":", 2)[:2]
        return int(str(hour)) * 60 + int(str(minute))
    except (TypeError, ValueError):
        return 0


def _valid_month_year(
    mes: int | str | None,
    ano: int | str | None,
) -> tuple[int, int]:
    mes = int(str(mes or datetime.now().month))
    ano = int(str(ano or datetime.now().year))
    if mes < 1 or mes > 12:
        raise ValueError("Mes invalido.")
    if ano < 2000 or ano > 2100:
        raise ValueError("Ano invalido.")
    return mes, ano


def _slots_from_times(times: list[str]) -> dict[str, str]:
    """Distribui batidas sem deslocar turno da tarde para o turno da manha."""
    morning = sorted(
        t for t in times if _time_to_min(t) and _time_to_min(t) < 12 * 60 + 45
    )
    afternoon = sorted(t for t in times if _time_to_min(t) >= 12 * 60 + 45)
    result = {slot: "" for slot in SLOTS_PONTO}
    for slot, value in zip(("entrada1", "saida1"), morning[:2], strict=False):
        result[slot] = value
    for slot, value in zip(("entrada2", "saida2"), afternoon[:2], strict=False):
        result[slot] = value
    extras = morning[2:] + afternoon[2:]
    for slot, value in zip(("entrada3", "saida3"), sorted(extras), strict=False):
        result[slot] = value
    return result


def _slot_label(slot: str) -> str:
    return SLOT_LABELS.get(slot, slot)


def _horario_suspeito(data_hora_local: object, ultima_hora_servidor_conhecida: object=""):
    local_dt = _parse_iso(data_hora_local)
    last_server_dt = _parse_iso(ultima_hora_servidor_conhecida)
    now = datetime.now()
    if not local_dt:
        return 1
    if last_server_dt and local_dt + timedelta(minutes=5) < last_server_dt:
        return 1
    if abs((now - local_dt.replace(tzinfo=None)).total_seconds()) > 30 * 24 * 3600:
        return 1
    return 0


def _batida_recente_funcionario(conn: sqlite3.Connection, funcionario_id: int | str | None, data_hora_local: object) -> Record | None:
    if not funcionario_id:
        return None
    atual = _parse_iso(data_hora_local)
    if not atual:
        return None

    rows = conn.execute(
        """
        SELECT id, data_hora_local
        FROM tablet_batidas
        WHERE funcionario_id_sistema=?
        ORDER BY id DESC
        LIMIT 20
        """,
        (int(str(funcionario_id)),),
    ).fetchall()

    for row in rows:
        anterior = _parse_iso(row["data_hora_local"])
        if not anterior:
            continue
        diff_seconds = abs((atual - anterior).total_seconds())
        if diff_seconds <= BATIDA_MIN_INTERVAL_MINUTES * 60:
            return _required_row_dict(row)
    return None
