"""Servico do piloto de tablet/quiosque.

Requer *app context* do Flask: usa ``current_app``.
"""
import base64
import hashlib
import json
import logging
import math
import re
import secrets
import sqlite3
import time
import uuid
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol, TypedDict, cast

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from modelos import auditoria_model as _auditoria_model
from modelos import funcionarios_model as _funcionarios_model
from modelos import ponto_model as _ponto_model
from nucleo import field_crypto as _field_crypto
from nucleo import paths
from nucleo import ponto_integrity as _ponto_integrity
from nucleo.database import get_conn, get_current_db_path, get_current_user
from nucleo.jornada import eh_mensalista
from nucleo.structured_logger import redact_log_details
from nucleo.tablet_data_crypto import (
    decrypt_tablet_json,
    encrypt_tablet_json,
    tablet_data_mac,
)
from servicos import android_apk_service as _android_apk_service
from servicos import kiosk_offline_facial_service as _kiosk_offline_facial_service
from servicos import ponto_import_service as _ponto_import_service
from servicos import ponto_origem_service as _ponto_origem_service
from servicos import ponto_service
from servicos import reconhecimento_facial_service as _reconhecimento_facial_service
from servicos import tablet_piloto_db as _tablet_piloto_db
from servicos.reconhecimento_facial_service import (
    MotorFacialIndisponivel,
    status_motor_facial,
    validate_face_image_bytes,
)
from servicos.tablet import _shared as _tablet_shared
from servicos.tablet import sync as _tablet_sync

# Reexports explícitos da fachada legada; nenhuma supressão de lint é necessária.
_apk_versao_payload = _tablet_shared._apk_versao_payload
_normalizar_apk_tipo = _tablet_shared._normalizar_apk_tipo
_now_iso = _tablet_shared._now_iso
_required_row_dict = _tablet_shared._required_row_dict
_row_dict = _tablet_shared._row_dict
_tablet_protected_column = _tablet_shared._tablet_protected_column
_registrar_historico_apk = _tablet_sync._registrar_historico_apk
_required_sync_log_row_dict = _tablet_sync._required_sync_log_row_dict
_sync_log_row_dict = _tablet_sync._sync_log_row_dict
listar_apk_historico = _tablet_sync.listar_apk_historico
listar_sync_logs = _tablet_sync.listar_sync_logs
registrar_sync = _tablet_sync.registrar_sync

Record = dict[str, Any]


class FotoData(TypedDict, total=False):
    data: bytes
    mimetype: str
    download_name: str
    hash: str


class FotoMeta(TypedDict):
    tem_foto: bool
    foto_hash: str
    foto_atualizada_em: str


class ApkInfo(TypedDict, total=False):
    id: str
    label: str
    available: bool
    exists: bool
    is_file: bool
    filename: str
    path: Path
    path_text: str
    version: str
    version_code: int
    package_id: str
    responsavel: str
    publicado_em: str
    modified_at: str
    size_bytes: int
    size_mb: str
    sha256: str


class OfflineValidation(TypedDict, total=False):
    nonce: str
    provision_id: int | str
    assinatura: str
    pacote_hash: str
    confianca_servidor: float
    gps_provisionamento_historico: bool
    gps_localizacao_atual_recuperada: bool
    gps_redefinido_em: str
    capturado_antes_corte_autorizacao: bool
    corte_autorizacao_em: str
    corte_autorizacao_motivo: str
    prova_evidencia: Record


class DiaBatidas(TypedDict):
    funcionario_id: int
    funcionario_nome: str
    data: str
    batidas: list[Record]


class _GetFuncionario(Protocol):
    def __call__(
        self,
        fid: int,
        force_all: bool = False,
        *,
        system_access: bool = False,
    ) -> Record | None: ...


class _LogAcao(Protocol):
    def __call__(
        self,
        usuario: str,
        acao: str,
        tabela: str,
        registro_id: int | str | None = None,
        detalhes: Mapping[str, object] | None = None,
        *,
        conn: sqlite3.Connection | None = None,
        raise_on_error: bool = False,
    ) -> bool: ...


class _UpsertRegistro(Protocol):
    def __call__(
        self,
        fid: int,
        data: str,
        e1: str | None,
        s1: str | None,
        e2: str | None,
        s2: str | None,
        e3: str | None,
        s3: str | None,
        status_dia: str = "Trabalho",
        horas_extras_50: int | float = 0,
        horas_extras_100: int | float = 0,
        horas_falta: int | float = 0,
        observacao: str = "",
        usuario: str = "system",
        *,
        conn: sqlite3.Connection | None = None,
        expected_integrity_hash: str | None | object = None,
    ) -> Record | None: ...


class _RegistrarOrigem(Protocol):
    def __call__(
        self,
        funcionario_id: int,
        data: str,
        campo: str,
        horario: str,
        origem: str,
        *,
        dispositivo_id: int | None = None,
        dispositivo_nome: str = "",
        obra_local: str = "",
        referencia_externa: str = "",
        detalhes: Mapping[str, object] | None = None,
        evento: str = "registro",
        justificativa: str = "",
        usuario: str = "system",
        conn: sqlite3.Connection | None = None,
    ) -> Record | None: ...


class _CompararRosto(Protocol):
    def __call__(
        self,
        foto_capturada: bytes,
        referencias: list[Record],
        threshold: float | None = None,
        ambiguity_margin: float | None = None,
    ) -> Record: ...


class _ReservarNonce(Protocol):
    def __call__(
        self,
        conn: sqlite3.Connection,
        dispositivo_id: int,
        uuid_batida: str,
        validation: OfflineValidation,
    ) -> None: ...


class _DecryptJson(Protocol):
    def __call__(
        self,
        value: object,
        default: Record | None = None,
    ) -> Record: ...


class _GetTabletConn(Protocol):
    def __call__(
        self,
        db_path: str | Path | None = None,
    ) -> AbstractContextManager[sqlite3.Connection]: ...


class _InitTabletDb(Protocol):
    def __call__(self, db_path: str | Path | None = None) -> None: ...


class _TabletDbPath(Protocol):
    def __call__(self, db_path: str | Path | None = None) -> Path: ...


class _CalcularMensalistaDia(Protocol):
    def __call__(
        self,
        funcionario: Mapping[str, object],
        data: str,
        entrada1: str | None,
        saida1: str | None,
        entrada2: str | None,
        saida2: str | None,
        entrada3: str | None,
        saida3: str | None,
        status_dia: str = "Trabalho",
    ) -> Record: ...


excluir_foto_funcionario = cast(
    Callable[[int], bool], _funcionarios_model.excluir_foto_funcionario
)
get_funcionario = cast(
    _GetFuncionario, _funcionarios_model.get_funcionario
)
ler_foto_funcionario = cast(
    Callable[[int], FotoData | None],
    _funcionarios_model.ler_foto_funcionario,
)
obter_foto_funcionario_meta = cast(
    Callable[[int], FotoMeta],
    _funcionarios_model.obter_foto_funcionario_meta,
)
salvar_foto_funcionario = cast(
    Callable[[int, str], Record],
    _funcionarios_model.salvar_foto_funcionario,
)
log_acao = cast(_LogAcao, _auditoria_model.log_acao)
upsert_registro = cast(_UpsertRegistro, _ponto_model.upsert_registro)
decrypt_json = cast(_DecryptJson, _field_crypto.decrypt_json)
decrypt_text = cast(Callable[[object], str], _field_crypto.decrypt_text)
encrypt_json = cast(
    Callable[[Mapping[str, object]], str | None],
    _field_crypto.encrypt_json,
)
encrypt_text = cast(Callable[[object], str], _field_crypto.encrypt_text)
decrypt_ponto_row = cast(
    Callable[[sqlite3.Row], Record | None],
    _ponto_integrity.decrypt_ponto_row,
)
android_apk_info = cast(
    Callable[[str], ApkInfo], _android_apk_service.android_apk_info
)
serializar_android_apk_info = cast(
    Callable[[ApkInfo], Record],
    _android_apk_service.serializar_android_apk_info,
)
get_tablet_conn = cast(
    _GetTabletConn, _tablet_piloto_db.get_tablet_conn
)
init_tablet_piloto_db = cast(
    _InitTabletDb,
    _tablet_piloto_db.init_tablet_piloto_db,
)
tablet_db_path = cast(
    _TabletDbPath,
    _tablet_piloto_db.tablet_db_path,
)
comparar_rosto = cast(
    _CompararRosto, _reconhecimento_facial_service.comparar_rosto
)
validar_foto_cadastro = cast(
    Callable[[bytes], list[float]],
    _reconhecimento_facial_service.validar_foto_cadastro,
)
_merge_import_slots = cast(
    Callable[[Mapping[str, object] | None, list[str]], list[str]],
    _ponto_import_service._merge_import_slots,
)
_time_to_seconds = cast(
    Callable[[object], int | None],
    _ponto_import_service._time_to_seconds,
)
registrar_origem = cast(
    _RegistrarOrigem, _ponto_origem_service.registrar_origem
)
hash_pacote_offline = cast(
    Callable[[Mapping[str, object]], str],
    _kiosk_offline_facial_service.hash_pacote_offline,
)
reservar_nonce_offline = cast(
    _ReservarNonce,
    _kiosk_offline_facial_service.reservar_nonce_offline,
)
validar_batida_kiosk_offline = cast(
    Callable[[Mapping[str, object], Mapping[str, object]], OfflineValidation],
    _kiosk_offline_facial_service.validar_batida_kiosk_offline,
)
calcular_mensalista_dia = cast(
    _CalcularMensalistaDia,
    ponto_service.calcular_mensalista_dia,
)

BASE_DIR = Path(__file__).resolve().parent.parent
BIOMETRIA_DIR = paths.data_path("tablet_biometria")
SLOTS_PONTO = ("entrada1", "saida1", "entrada2", "saida2", "entrada3", "saida3")
BATIDA_MIN_INTERVAL_MINUTES = 2
RECONHECIMENTO_TOKEN_MAX_AGE_SECONDS = 120
# Batidas offline entregues dias depois ainda podem ser comparadas no servidor
# com a foto capturada no aparelho. A janela tardia e uma decisao de produto:
# dentro dela a foto vale como prova do horario; fora dela o RH confere.
RECONHECIMENTO_TOKEN_JANELA_TARDIA_SECONDS = 7 * 24 * 60 * 60
# Foto de evidencia da batida offline: cifrada no servidor por este prazo e
# apagada automaticamente depois. O aparelho apaga no ack do servidor.
FOTO_EVIDENCIA_RETENCAO_DIAS = 30
FOTO_EVIDENCIA_MAX_BYTES = 512 * 1024
PAIRING_MAX_FAILURES = 5
PAIRING_WINDOW_SECONDS = 60
# R-04: o contador migrou para nucleo.limite_pareamento (compartilhado e com
# expiracao). As constantes acima permanecem apenas como referencia.
SLOT_LABELS = {
    "entrada1": "1a entrada",
    "saida1": "1a saida",
    "entrada2": "2a entrada",
    "saida2": "2a saida",
    "entrada3": "3a entrada",
    "saida3": "3a saida",
}
logger = logging.getLogger(__name__)


class BatidaRecenteError(ValueError):
    pass


class BatidaIdempotenciaConflitoError(ValueError):
    campos_divergentes: tuple[str, ...] = ()


class BatidaFilaBloqueadaError(BatidaIdempotenciaConflitoError):
    """A copia local de uma UUID divergiu e precisa de intervencao humana.

    Nao e um erro transitÃ³rio: reenviar o mesmo item nao pode substituir a
    prova ja persistida nem gerar outra batida. O cliente deve preservar a
    pendencia, interromper as tentativas automaticas e sinaliza-la para
    conciliacao administrativa.
    """

    code = "uuid_bloqueada_intervencao"
    retryable = False
    fila_status = "bloqueada_intervencao"

    def __init__(self, campos_divergentes: Iterable[str] | None = None):
        super().__init__(
            "A pendencia possui uma UUID ja registrada com conteudo divergente; "
            "ela foi bloqueada para intervencao administrativa."
        )
        self.campos_divergentes = tuple(sorted(set(campos_divergentes or ())))


class AplicacaoPontoPrincipalError(RuntimeError):
    pass


class ComandoSincronizacaoConflitoError(RuntimeError):
    pass


class SincronizacaoTemporariamenteIndisponivelError(RuntimeError):
    pass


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
    permitir_janela_tardia: bool=False,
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
        idade = (datetime.now() - horario).total_seconds()
        if idade < -RECONHECIMENTO_TOKEN_MAX_AGE_SECONDS:
            raise ValueError(
                "Data/hora da batida no futuro nao pode ser reconhecida."
            )
        if idade > RECONHECIMENTO_TOKEN_MAX_AGE_SECONDS:
            if (
                not permitir_janela_tardia
                or idade > RECONHECIMENTO_TOKEN_JANELA_TARDIA_SECONDS
            ):
                raise ValueError(
                    "Data/hora da batida fora da janela segura do reconhecimento."
                )
            payload["reconhecimento_tardio"] = True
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
        if not horario:
            raise ValueError(
                "Horario da batida nao corresponde ao reconhecimento facial."
            )
        if bool(payload.get("reconhecimento_tardio")):
            agora = datetime.now()
            idade_emissao = (agora - emitido_local).total_seconds()
            if (
                idade_emissao < -RECONHECIMENTO_TOKEN_MAX_AGE_SECONDS
                or idade_emissao > RECONHECIMENTO_TOKEN_MAX_AGE_SECONDS
            ):
                raise ValueError(
                    "Validacao facial tardia vencida. Capture o rosto novamente."
                )
            idade_batida = (agora - horario).total_seconds()
            if idade_batida < -RECONHECIMENTO_TOKEN_MAX_AGE_SECONDS:
                raise ValueError("Horario da batida esta no futuro.")
            if idade_batida > RECONHECIMENTO_TOKEN_JANELA_TARDIA_SECONDS:
                raise ValueError(
                    "Batida fora da janela tardia do reconhecimento facial."
                )
            return {**payload, "entrega_tardia_segura": True}
        if abs((emitido_local - horario).total_seconds()) > (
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
    item["tem_foto_evidencia"] = (
        1 if str(item.get("foto_evidencia_criptografada") or "") else 0
    )
    # O conteudo cifrado da foto nunca sai pela API; o RH usa a rota dedicada.
    item.pop("foto_evidencia_criptografada", None)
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


def _decode_foto_evidencia(data_url: object) -> tuple[str, str, bytes]:
    """Decodifica a foto frontal capturada no aparelho para evidencia cifrada."""
    raw = str(data_url or "").strip()
    match = re.match(r"^data:image/(jpeg|jpg|png);base64,(.+)$", raw, re.IGNORECASE)
    if not match:
        raise ValueError("Foto da batida invalida.")
    ext = "jpg" if match.group(1).lower() in {"jpeg", "jpg"} else "png"
    mime = "image/jpeg" if ext == "jpg" else "image/png"
    try:
        data = base64.b64decode(match.group(2), validate=True)
    except (TypeError, ValueError) as exc:
        raise ValueError("Foto da batida invalida.") from exc
    if not data or len(data) > FOTO_EVIDENCIA_MAX_BYTES:
        raise ValueError("Foto da batida vazia ou muito grande.")
    if ext == "jpg" and not data.startswith(b"\xff\xd8\xff"):
        raise ValueError("Foto da batida invalida.")
    if ext == "png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Foto da batida invalida.")
    return ext, mime, data


def _armazenar_foto_evidencia_batida(
    conn: sqlite3.Connection,
    batida_id: object,
    foto_data_url: object,
    *,
    capturada_em: object="",
) -> str:
    """Cifra a foto da batida e agenda o descarte automatico (30 dias).

    Uma foto invalida nunca pode apagar a batida: sem evidencia valida a
    batida segue normalmente e o RH confere o registro pelo historico.
    """
    raw = str(foto_data_url or "").strip()
    if not raw:
        return ""
    try:
        _ext, mime, data = _decode_foto_evidencia(raw)
    except ValueError:
        return ""
    expira_em = (
        datetime.now() + timedelta(days=FOTO_EVIDENCIA_RETENCAO_DIAS)
    ).isoformat(timespec="seconds")
    protegida = encrypt_json(
        {
            "mime": mime,
            "data_b64": base64.b64encode(data).decode("ascii"),
            "capturada_em": str(capturada_em or ""),
            "criado_em": _now_iso(),
        }
    )
    conn.execute(
        """
        UPDATE tablet_batidas
        SET foto_evidencia_criptografada=?, foto_evidencia_expira_em=?
        WHERE id=?
        """,
        (protegida, expira_em, int(str(batida_id))),
    )
    return expira_em


def _garantir_foto_evidencia_em_retry(
    item: Record | None,
    payload: Mapping[str, object] | None,
) -> Record | None:
    """Preenche a evidencia quando o ack se perdeu entre o INSERT e a foto."""
    if not item or not str((payload or {}).get("foto_evidencia_data_url") or "").strip():
        return item
    if int(str(item.get("tem_foto_evidencia") or 0)):
        return item
    batida_id = item.get("id")
    with get_tablet_conn() as conn:
        _armazenar_foto_evidencia_batida(
            conn,
            batida_id,
            (payload or {}).get("foto_evidencia_data_url"),
            capturada_em=item.get("data_hora_local"),
        )
        row = conn.execute(
            "SELECT * FROM tablet_batidas WHERE id=?",
            (int(str(batida_id)),),
        ).fetchone()
    return _required_tablet_batida_row_dict(row)


def limpar_fotos_evidencia_expiradas(agora: object=None) -> int:
    """Apaga automaticamente as fotos de evidencia vencidas (retencao 30 dias)."""
    init_tablet_piloto_db()
    limite = (
        agora if isinstance(agora, datetime) else datetime.now()
    ).isoformat(timespec="seconds")
    with get_tablet_conn() as conn:
        cur = conn.execute(
            """
            UPDATE tablet_batidas
            SET foto_evidencia_criptografada='', foto_evidencia_expira_em=''
            WHERE foto_evidencia_criptografada <> ''
              AND foto_evidencia_expira_em <> ''
              AND foto_evidencia_expira_em <= ?
            """,
            (limite,),
        )
        return int(cur.rowcount or 0)


def obter_foto_evidencia_batida(
    batida_id: int | str | None,
) -> Record | None:
    """Devolve a foto da batida para o RH, respeitando o prazo de retencao."""
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT foto_evidencia_criptografada, foto_evidencia_expira_em
            FROM tablet_batidas WHERE id=?
            """,
            (int(str(batida_id)),),
        ).fetchone()
        if not row or not row["foto_evidencia_criptografada"]:
            return None
        token = str(row["foto_evidencia_criptografada"])
        expira_em = str(row["foto_evidencia_expira_em"] or "")
        expira = _parse_iso(expira_em)
        if expira and expira <= datetime.now():
            conn.execute(
                """
                UPDATE tablet_batidas
                SET foto_evidencia_criptografada='', foto_evidencia_expira_em=''
                WHERE id=?
                """,
                (int(str(batida_id)),),
            )
            return None
    payload = _mapping_or_empty(decrypt_json(token, default={}))
    try:
        data = base64.b64decode(str(payload.get("data_b64") or ""), validate=True)
    except (TypeError, ValueError):
        return None
    if not data:
        return None
    return {
        "data": data,
        "mimetype": str(payload.get("mime") or "image/jpeg"),
        "expira_em": expira_em,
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
        if diff_seconds < BATIDA_MIN_INTERVAL_MINUTES * 60:
            return _required_row_dict(row)
    return None


def criar_dispositivo(payload: Mapping[str, object] | None) -> Record:
    init_tablet_piloto_db()
    nome = str((payload or {}).get("nome") or "").strip()
    identificador = str((payload or {}).get("identificador_unico") or "").strip()
    local = str((payload or {}).get("local_instalacao") or "").strip()
    gps_modo = _normalizar_gps_modo((payload or {}).get("gps_modo"))
    modo_kiosk = 1 if (payload or {}).get("modo_kiosk") is True else 0
    chave = str((payload or {}).get("chave") or "").strip() or str(
        secrets.randbelow(10000)
    ).zfill(4)
    if not nome:
        raise ValueError("Nome do dispositivo e obrigatorio.")
    if not identificador:
        raise ValueError("Identificador unico do dispositivo e obrigatorio.")

    chave_hash = _sha256(chave)
    with get_tablet_conn() as conn:
        previous = conn.execute(
            "SELECT id, gps_modo FROM tablet_dispositivos WHERE identificador_unico=?",
            (identificador,),
        ).fetchone()
        conn.execute(
            """
            INSERT INTO tablet_dispositivos (
                nome, identificador_unico, chave_hash, local_instalacao,
                gps_modo, modo_kiosk, codigo_pareamento
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(identificador_unico) DO UPDATE SET
                nome=excluded.nome,
                chave_hash=excluded.chave_hash,
                local_instalacao=excluded.local_instalacao,
                gps_latitude_fixa=CASE
                    WHEN tablet_dispositivos.gps_modo=excluded.gps_modo
                    THEN tablet_dispositivos.gps_latitude_fixa ELSE NULL END,
                gps_longitude_fixa=CASE
                    WHEN tablet_dispositivos.gps_modo=excluded.gps_modo
                    THEN tablet_dispositivos.gps_longitude_fixa ELSE NULL END,
                gps_precisao_fixa=CASE
                    WHEN tablet_dispositivos.gps_modo=excluded.gps_modo
                    THEN tablet_dispositivos.gps_precisao_fixa ELSE NULL END,
                gps_localizacao_fixa_em=CASE
                    WHEN tablet_dispositivos.gps_modo=excluded.gps_modo
                    THEN tablet_dispositivos.gps_localizacao_fixa_em ELSE '' END,
                gps_modo=excluded.gps_modo,
                modo_kiosk=excluded.modo_kiosk,
                codigo_pareamento=excluded.codigo_pareamento,
                credencial_forte_hash='',
                credencial_forte_emitida_em='',
                offline_chave_publica_fingerprint='',
                offline_chave_rotacionada_em='',
                status='ativo',
                revogado_em=''
            """,
            (
                nome,
                identificador,
                chave_hash,
                local,
                gps_modo,
                modo_kiosk,
                encrypt_text(chave),
            ),
        )
        row = conn.execute(
            "SELECT * FROM tablet_dispositivos WHERE identificador_unico=?",
            (identificador,),
        ).fetchone()
        _protect_device_sensitive(
            conn,
            row["id"],
            local_instalacao=local,
            clear_gps=bool(
                previous and str(previous["gps_modo"] or "sempre") != gps_modo
            ),
        )
        row = conn.execute(
            "SELECT * FROM tablet_dispositivos WHERE identificador_unico=?",
            (identificador,),
        ).fetchone()
        conn.execute(
            """
            UPDATE tablet_offline_provisionamentos
            SET status='revogado'
            WHERE dispositivo_id=? AND status='ativo'
            """,
            (int(str(row["id"])),),
        )
        _log_auditoria(
            conn,
            "dispositivo",
            identificador,
            "salvar",
            {
                "dispositivo_id": int(str(row["id"])),
                "gps_modo": gps_modo,
                "modo_kiosk": bool(modo_kiosk),
            },
        )
    qr_payload = json.dumps(
        {
            "tipo": "tablet_piloto_pareamento",
            "identificador_unico": identificador,
            "codigo": chave,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return {
        "dispositivo": _dispositivo_row_dict(row),
        "codigo_pareamento": chave,
        "qr_payload": qr_payload,
    }


def listar_dispositivos() -> list[Record]:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        rows = conn.execute("""
            SELECT *
            FROM tablet_dispositivos
            WHERE status='ativo'
              AND identificador_unico NOT LIKE 'portal-web-%'
            ORDER BY id
            """).fetchall()
        comandos = conn.execute("""
            SELECT c.*
            FROM tablet_comandos_dispositivo c
            WHERE c.id IN (
                SELECT MAX(ultimo.id)
                FROM tablet_comandos_dispositivo ultimo
                GROUP BY ultimo.dispositivo_id
            )
            """).fetchall()
        diagnosticos_fila = conn.execute("""
            SELECT diagnostico.dispositivo_id, diagnostico.fila_pendente,
                   diagnostico.modo_conexao, diagnostico.recebido_em
            FROM tablet_diagnosticos diagnostico
            INNER JOIN (
                SELECT dispositivo_id, MAX(id) AS id
                FROM tablet_diagnosticos
                WHERE fila_pendente IS NOT NULL
                GROUP BY dispositivo_id
            ) ultimo ON ultimo.id = diagnostico.id
            """).fetchall()
        protected_sync = _tablet_protected_column(
            conn, "tablet_sync_log", "detalhes_criptografados"
        )
        sync_extra = (
            ", log.detalhes_criptografados, log.tem_erro"
            if protected_sync
            else ""
        )
        ultimos_sync = conn.execute(f"""
            SELECT log.id, log.dispositivo_id, log.fim_em, log.inicio_em,
                   log.total_enviado, log.total_aceito, log.total_rejeitado,
                   log.erro {sync_extra}
            FROM tablet_sync_log log
            INNER JOIN (
                SELECT dispositivo_id, MAX(id) AS id
                FROM tablet_sync_log
                GROUP BY dispositivo_id
            ) ultimo ON ultimo.id = log.id
            """).fetchall()
        error_predicate = "COALESCE(log.tem_erro, 0)=1" if protected_sync else "COALESCE(log.erro, '') <> ''"
        success_predicate = "COALESCE(ok.tem_erro, 0)=0" if protected_sync else "COALESCE(ok.erro, '')=''"
        falhas_sync = conn.execute(f"""
            SELECT log.dispositivo_id, COUNT(*) AS total
            FROM tablet_sync_log log
            WHERE {error_predicate}
              AND log.id > COALESCE((
                  SELECT MAX(ok.id)
                  FROM tablet_sync_log ok
                  WHERE ok.dispositivo_id=log.dispositivo_id
                    AND {success_predicate}
              ), 0)
            GROUP BY log.dispositivo_id
            """).fetchall()
    ultimo_por_dispositivo = {
        int(str(row["dispositivo_id"])): _comando_sincronizacao_row_dict(row)
        for row in comandos
    }
    fila_por_dispositivo = {
        int(str(row["dispositivo_id"])): _required_row_dict(row) for row in diagnosticos_fila
    }
    sync_por_dispositivo = {
        int(str(row["dispositivo_id"])): _required_sync_log_row_dict(row)
        for row in ultimos_sync
    }
    falhas_por_dispositivo = {
        int(str(row["dispositivo_id"])): int(str(row["total"] or 0)) for row in falhas_sync
    }
    agora = datetime.now()
    dispositivos: list[Record] = []
    for row in rows:
        item = _required_dispositivo_row_dict(row)
        dispositivo_id = int(str(row["id"]))
        ultimo_comando = ultimo_por_dispositivo.get(dispositivo_id)
        item["ultimo_comando_sync"] = ultimo_comando
        item["sync_remoto"] = ultimo_comando
        fila = fila_por_dispositivo.get(dispositivo_id) or {}
        ultimo_sync = sync_por_dispositivo.get(dispositivo_id) or {}
        ultimo_sync_em = item.get("ultimo_sync_em") or ""
        ultimo_sync_dt = _parse_iso(ultimo_sync_em)
        item["monitoramento"] = {
            "fila_pendente_reportada": (
                int(str(fila["fila_pendente"]))
                if fila.get("fila_pendente") is not None
                else None
            ),
            "fila_reportada_em": fila.get("recebido_em") or "",
            "modo_conexao_reportado": fila.get("modo_conexao") or "",
            "ultimo_sync_em": ultimo_sync_em,
            "ultimo_sync_idade_segundos": (
                max(0, int((agora - ultimo_sync_dt).total_seconds()))
                if ultimo_sync_dt
                else None
            ),
            "falhas_sync_consecutivas": falhas_por_dispositivo.get(dispositivo_id, 0),
            "ultimo_sync_resultado": (
                {
                    "fim_em": ultimo_sync.get("fim_em")
                    or ultimo_sync.get("inicio_em")
                    or "",
                    "total_enviado": int(str(ultimo_sync.get("total_enviado") or 0)),
                    "total_aceito": int(str(ultimo_sync.get("total_aceito") or 0)),
                    "total_rejeitado": int(str(ultimo_sync.get("total_rejeitado") or 0)),
                    "com_erro": bool(ultimo_sync.get("erro")),
                }
                if ultimo_sync
                else None
            ),
        }
        dispositivos.append(item)
    return dispositivos


def solicitar_sincronizacao_dispositivo(
    dispositivo_id: int | str | None,
    solicitado_por: object = "system",
) -> Record | None:
    """Cria, ou reutiliza, o unico comando de sincronizacao ativo do dispositivo."""
    init_tablet_piloto_db()
    try:
        dispositivo_id = int(str(dispositivo_id))
    except (TypeError, ValueError) as exc:
        raise ValueError("Dispositivo invalido.") from exc
    ator = str(solicitado_por or "system").strip()[:120] or "system"

    with get_tablet_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        dispositivo = conn.execute(
            "SELECT id, status FROM tablet_dispositivos WHERE id=?",
            (dispositivo_id,),
        ).fetchone()
        if not dispositivo:
            return None
        if str(dispositivo["status"] or "") != "ativo":
            raise ComandoSincronizacaoConflitoError(
                "Dispositivo revogado nao pode receber comandos."
            )

        row = conn.execute(
            """
            SELECT *
            FROM tablet_comandos_dispositivo
            WHERE dispositivo_id=? AND status IN ('pendente', 'recebido')
            ORDER BY id DESC
            LIMIT 1
            """,
            (dispositivo_id,),
        ).fetchone()
        reutilizado = bool(row)
        if not row:
            token = str(uuid.uuid4())
            agora = _now_iso()
            conn.execute(
                """
                INSERT INTO tablet_comandos_dispositivo (
                    token, dispositivo_id, tipo, status, solicitado_por,
                    solicitado_em, atualizado_em
                ) VALUES (?, ?, 'sincronizar_pendentes', 'pendente', ?, ?, ?)
                """,
                (token, dispositivo_id, ator, agora, agora),
            )
            row = conn.execute(
                "SELECT * FROM tablet_comandos_dispositivo WHERE token=?",
                (token,),
            ).fetchone()
            _log_auditoria(
                conn,
                "comando_dispositivo",
                token,
                "solicitar_sincronizacao",
                {"dispositivo_id": dispositivo_id, "tipo": "sincronizar_pendentes"},
                origem=ator,
            )

    return {
        "comando": _comando_sincronizacao_row_dict(row),
        "reutilizado": reutilizado,
    }


def _espera_comando_sincronizacao(payload: Mapping[str, object]) -> int:
    raw = payload.get("aguardar_segundos", 0)
    if isinstance(raw, bool):
        raise ValueError("Tempo de espera do comando invalido.")
    try:
        segundos = int(str(raw or 0))
    except (TypeError, ValueError) as exc:
        raise ValueError("Tempo de espera do comando invalido.") from exc
    if segundos < 0 or segundos > 10:
        raise ValueError("Tempo de espera do comando deve ficar entre 0 e 10 segundos.")
    return segundos


def obter_comando_sincronizacao_pendente(payload: Mapping[str, object] | None) -> Record | None:
    """Entrega novamente o comando ativo, aguardando brevemente quando solicitado."""
    init_tablet_piloto_db()
    payload = payload or {}
    identificador = str(payload.get("identificador_unico") or "").strip()
    chave = str(payload.get("chave") or "").strip()
    if not identificador or not chave:
        raise ValueError("Dispositivo nao informado.")
    dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    if not dispositivo:
        raise PermissionError("Dispositivo nao autorizado.")
    espera_segundos = _espera_comando_sincronizacao(payload)
    limite = time.monotonic() + espera_segundos

    while True:
        with get_tablet_conn() as conn:
            row = conn.execute(
                """
                SELECT *
                FROM tablet_comandos_dispositivo
                WHERE dispositivo_id=? AND status IN ('pendente', 'recebido')
                ORDER BY id
                LIMIT 1
                """,
                (int(str(dispositivo["id"])),),
            ).fetchone()
            if row and row["status"] == "pendente":
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM tablet_comandos_dispositivo WHERE id=?",
                    (int(str(row["id"])),),
                ).fetchone()
                if row and row["status"] == "pendente":  # pragma: no branch
                    agora = _now_iso()
                    conn.execute(
                        """
                        UPDATE tablet_comandos_dispositivo
                        SET status='recebido', recebido_em=?, atualizado_em=?
                        WHERE id=? AND status='pendente'
                        """,
                        (agora, agora, int(str(row["id"]))),
                    )
                    _log_auditoria(
                        conn,
                        "comando_dispositivo",
                        row["token"],
                        "receber_sincronizacao",
                        {"dispositivo_id": int(str(dispositivo["id"]))},
                        origem="dispositivo",
                    )
                    row = conn.execute(
                        "SELECT * FROM tablet_comandos_dispositivo WHERE id=?",
                        (int(str(row["id"])),),
                    ).fetchone()
        if row:
            return _comando_sincronizacao_row_dict(row, incluir_auditoria=False)
        restante = limite - time.monotonic()
        if restante <= 0:
            return None
        time.sleep(min(0.25, restante))


def _total_comando(payload: Mapping[str, object] | None, campo: str) -> int:
    raw = (payload or {}).get(campo, 0)
    if isinstance(raw, (bool, dict, list)):
        raise ValueError(f"{campo} invalido.")
    try:
        value = int(str(raw or 0))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{campo} invalido.") from exc
    if value < 0 or value > 2_147_483_647:
        raise ValueError(f"{campo} invalido.")
    return value


def registrar_resultado_comando_sincronizacao(
    token: object,
    payload: Mapping[str, object] | None,
    comando_id: int | str | None = None,
) -> Record | None:
    init_tablet_piloto_db()
    payload = payload or {}
    identificador = str(payload.get("identificador_unico") or "").strip()
    chave = str(payload.get("chave") or "").strip()
    if not identificador or not chave:
        raise ValueError("Dispositivo nao informado.")
    try:
        token = str(uuid.UUID(str(token or "")))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("Token do comando invalido.") from exc
    status = str(payload.get("status") or "").strip().lower()
    if status not in {"concluido", "erro"}:
        raise ValueError("Status deve ser concluido ou erro.")
    total_enviado = _total_comando(payload, "total_enviado")
    total_aceito = _total_comando(payload, "total_aceito")
    total_rejeitado = _total_comando(payload, "total_rejeitado")
    total_pendente = _total_comando(payload, "total_pendente")
    if total_aceito + total_rejeitado > total_enviado:
        raise ValueError("Totais aceito e rejeitado excedem o total enviado.")
    erro = str(payload.get("erro") or "").strip()[:1000]
    if status == "erro" and not erro:
        erro = "Falha de sincronizacao informada pelo dispositivo."
    if status == "concluido":
        erro = ""

    dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    if not dispositivo:
        raise PermissionError("Dispositivo nao autorizado.")
    with get_tablet_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        query = """
            SELECT *
            FROM tablet_comandos_dispositivo
            WHERE token=? AND dispositivo_id=?
        """
        params = [token, int(str(dispositivo["id"]))]
        if comando_id is not None:
            try:
                comando_id = int(str(comando_id))
            except (TypeError, ValueError) as exc:
                raise ValueError("Identificador do comando invalido.") from exc
            query += " AND id=?"
            params.append(comando_id)
        row = conn.execute(query, params).fetchone()
        if not row:
            return None
        if row["status"] in {"concluido", "erro"}:
            mesmo_resultado = (
                row["status"] == status
                and int(str(row["total_enviado"] or 0)) == total_enviado
                and int(str(row["total_aceito"] or 0)) == total_aceito
                and int(str(row["total_rejeitado"] or 0)) == total_rejeitado
                and int(str(row["total_pendente"] or 0)) == total_pendente
                and str(row["erro"] or "") == erro
            )
            if not mesmo_resultado:
                raise ComandoSincronizacaoConflitoError(
                    "Comando ja finalizado com outro resultado."
                )
            return _comando_sincronizacao_row_dict(row, incluir_auditoria=False)

        agora = _now_iso()
        conn.execute(
            """
            UPDATE tablet_comandos_dispositivo
            SET status=?, finalizado_em=?, total_enviado=?, total_aceito=?,
                total_rejeitado=?, total_pendente=?, erro=?, atualizado_em=?
            WHERE id=? AND status IN ('pendente', 'recebido')
            """,
            (
                status,
                agora,
                total_enviado,
                total_aceito,
                total_rejeitado,
                total_pendente,
                erro,
                agora,
                int(str(row["id"])),
            ),
        )
        _log_auditoria(
            conn,
            "comando_dispositivo",
            token,
            "finalizar_sincronizacao",
            {
                "dispositivo_id": int(str(dispositivo["id"])),
                "status": status,
                "total_enviado": total_enviado,
                "total_aceito": total_aceito,
                "total_rejeitado": total_rejeitado,
                "total_pendente": total_pendente,
            },
            origem="dispositivo",
        )
        row = conn.execute(
            "SELECT * FROM tablet_comandos_dispositivo WHERE id=?",
            (int(str(row["id"])),),
        ).fetchone()
    return _comando_sincronizacao_row_dict(row, incluir_auditoria=False)


def atualizar_dispositivo(dispositivo_id: int | str | None, payload: Mapping[str, object] | None) -> Record | None:
    init_tablet_piloto_db()
    nome = str((payload or {}).get("nome") or "").strip()
    local = str((payload or {}).get("local_instalacao") or "").strip()
    if not nome:
        raise ValueError("Nome do dispositivo e obrigatorio.")
    with get_tablet_conn() as conn:
        cur = conn.execute(
            """
            UPDATE tablet_dispositivos
            SET nome=?, local_instalacao=?
            WHERE id=?
            """,
            (nome, local, int(str(dispositivo_id))),
        )
        if not cur.rowcount:
            return None
        _protect_device_sensitive(
            conn,
            dispositivo_id,
            local_instalacao=local,
        )
        row = conn.execute(
            """
            SELECT *
            FROM tablet_dispositivos
            WHERE id=?
            """,
            (int(str(dispositivo_id)),),
        ).fetchone()
        _log_auditoria(
            conn,
            "dispositivo",
            dispositivo_id,
            "renomear",
            {"nome": nome, "local_instalacao": local},
        )
    return _dispositivo_row_dict(row)


def regenerar_codigo_pareamento(dispositivo_id: int | str | None, codigo: object=None) -> Record | None:
    init_tablet_piloto_db()
    codigo = str(codigo or "").strip() or str(secrets.randbelow(10000)).zfill(4)
    chave_hash = _sha256(codigo)
    with get_tablet_conn() as conn:
        cur = conn.execute(
            """
            UPDATE tablet_dispositivos
            SET chave_hash=?, codigo_pareamento=?, status='ativo', revogado_em='',
                credencial_forte_hash='', credencial_forte_emitida_em='',
                offline_chave_publica_fingerprint='',
                offline_chave_rotacionada_em=''
            WHERE id=?
            """,
            (chave_hash, encrypt_text(codigo), int(str(dispositivo_id))),
        )
        if not cur.rowcount:
            return None
        row = conn.execute(
            """
            SELECT *
            FROM tablet_dispositivos
            WHERE id=?
            """,
            (int(str(dispositivo_id)),),
        ).fetchone()
        conn.execute(
            """
            UPDATE tablet_offline_provisionamentos
            SET status='revogado'
            WHERE dispositivo_id=? AND status='ativo'
            """,
            (int(str(dispositivo_id)),),
        )
        _log_auditoria(
            conn,
            "dispositivo",
            dispositivo_id,
            "regenerar_codigo_pareamento",
            {"codigo_alterado": True},
        )
    qr_payload = json.dumps(
        {
            "tipo": "tablet_piloto_pareamento",
            "identificador_unico": row["identificador_unico"],
            "codigo": codigo,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return {
        "dispositivo": _dispositivo_row_dict(row),
        "codigo_pareamento": codigo,
        "qr_payload": qr_payload,
    }


def configurar_gps_dispositivo(dispositivo_id: int | str | None, modo: object, redefinir: bool=False) -> Record | None:
    init_tablet_piloto_db()
    modo = _normalizar_gps_modo(modo)
    with get_tablet_conn() as conn:
        atual = conn.execute(
            "SELECT * FROM tablet_dispositivos WHERE id=?",
            (int(str(dispositivo_id)),),
        ).fetchone()
        if not atual:
            return None
        limpar_localizacao = (
            bool(redefinir) or str(atual["gps_modo"] or "sempre") != modo
        )
        conn.execute(
            """
            UPDATE tablet_dispositivos
            SET gps_modo=?,
                gps_latitude_fixa=CASE WHEN ? THEN NULL ELSE gps_latitude_fixa END,
                gps_longitude_fixa=CASE WHEN ? THEN NULL ELSE gps_longitude_fixa END,
                gps_precisao_fixa=CASE WHEN ? THEN NULL ELSE gps_precisao_fixa END,
                gps_localizacao_fixa_em=CASE WHEN ? THEN '' ELSE gps_localizacao_fixa_em END
            WHERE id=?
            """,
            (
                modo,
                int(limpar_localizacao),
                int(limpar_localizacao),
                int(limpar_localizacao),
                int(limpar_localizacao),
                int(str(dispositivo_id)),
            ),
        )
        if limpar_localizacao:
            conn.execute(
                """
                UPDATE tablet_offline_provisionamentos
                SET status='revogado'
                WHERE dispositivo_id=? AND status='ativo'
                """,
                (int(str(dispositivo_id)),),
            )
        _protect_device_sensitive(
            conn,
            dispositivo_id,
            clear_gps=limpar_localizacao,
        )
        _log_auditoria(
            conn,
            "dispositivo",
            dispositivo_id,
            "configurar_gps",
            {"gps_modo": modo, "localizacao_redefinida": limpar_localizacao},
        )
        row = conn.execute(
            """
            SELECT * FROM tablet_dispositivos WHERE id=?
            """,
            (int(str(dispositivo_id)),),
        ).fetchone()
    return _dispositivo_row_dict(row)


def configurar_modo_terminal(dispositivo_id: int | str | None, ativo: bool | int) -> Record | None:
    init_tablet_piloto_db()
    modo_kiosk = 1 if ativo else 0
    with get_tablet_conn() as conn:
        cur = conn.execute(
            "UPDATE tablet_dispositivos SET modo_kiosk=? WHERE id=?",
            (modo_kiosk, int(str(dispositivo_id))),
        )
        if not cur.rowcount:
            return None
        if not modo_kiosk:
            conn.execute(
                """
                UPDATE tablet_offline_provisionamentos
                SET status='revogado'
                WHERE dispositivo_id=? AND status='ativo'
                """,
                (int(str(dispositivo_id)),),
            )
        _log_auditoria(
            conn,
            "dispositivo",
            dispositivo_id,
            "configurar_modo_terminal",
            {
                "modo_kiosk": bool(modo_kiosk),
                "orientacao": "portrait-primary",
            },
        )
        row = conn.execute(
            """
            SELECT * FROM tablet_dispositivos WHERE id=?
            """,
            (int(str(dispositivo_id)),),
        ).fetchone()
    return _dispositivo_row_dict(row)


def revogar_dispositivo(dispositivo_id: int | str | None):
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        cur = conn.execute(
            """
            UPDATE tablet_dispositivos
            SET status='revogado', revogado_em=?
            WHERE id=?
            """,
            (_now_iso(), int(str(dispositivo_id))),
        )
        if cur.rowcount:
            _log_auditoria(conn, "dispositivo", dispositivo_id, "revogar")
    return cur.rowcount > 0


def excluir_dispositivo(dispositivo_id: int | str | None):
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        historico = conn.execute(
            """
            SELECT
                EXISTS(
                    SELECT 1 FROM tablet_batidas WHERE dispositivo_id=?
                ) AS tem_batidas,
                EXISTS(
                    SELECT 1
                    FROM tablet_offline_provisionamentos
                    WHERE dispositivo_id=?
                ) AS tem_provisionamentos
            """,
            (int(str(dispositivo_id)), int(str(dispositivo_id))),
        ).fetchone()
        if historico and (
            int(str(historico["tem_batidas"] or 0))
            or int(str(historico["tem_provisionamentos"] or 0))
        ):
            raise ValueError(
                "Este dispositivo possui historico piloto de batidas ou provisionamento. "
                "Revogue para bloquear novos usos sem perder auditoria e provas retidas."
            )
        try:
            cur = conn.execute(
                "DELETE FROM tablet_dispositivos WHERE id=?",
                (int(str(dispositivo_id)),),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError(
                "Este dispositivo possui historico protegido. "
                "Revogue para bloquear novos usos sem apagar as provas retidas."
            ) from exc
        if cur.rowcount:
            _log_auditoria(conn, "dispositivo", dispositivo_id, "excluir")
    return cur.rowcount > 0


def autorizar_funcionario(funcionario_id: int | str | None) -> Record | None:
    init_tablet_piloto_db()
    funcionario_id = int(str(funcionario_id))
    func = _row_dict(
        get_funcionario(funcionario_id, force_all=True, system_access=True)
    )
    if not func:
        raise ValueError("Funcionario nao encontrado.")
    if not _funcionario_principal_ativo(func):
        raise ValueError("Funcionario inativo nao pode ser autorizado no ponto mobile.")

    with get_tablet_conn() as conn:
        anterior = conn.execute(
            """
            SELECT autorizado_piloto
            FROM tablet_funcionarios
            WHERE funcionario_id_sistema=?
            """,
            (funcionario_id,),
        ).fetchone()
    if anterior and int(str(anterior["autorizado_piloto"] or 0)) != 1:
        # Uma nova autorizacao nunca reaproveita a identidade facial do ciclo
        # anterior. Se a limpeza anterior ficou incompleta, ela e concluida aqui.
        excluir_biometria(funcionario_id)
        excluir_foto_funcionario(funcionario_id)

    with get_tablet_conn() as conn:
        protected_identity = _tablet_data_protection_enabled(conn)
        conn.execute(
            """
            INSERT INTO tablet_funcionarios (
                funcionario_id_sistema, nome, cargo, departamento, status,
                autorizado_piloto, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(funcionario_id_sistema) DO UPDATE SET
                nome=excluded.nome,
                cargo=excluded.cargo,
                departamento=excluded.departamento,
                status=excluded.status,
                autorizado_piloto=1,
                atualizado_em=excluded.atualizado_em
            """,
            (
                funcionario_id,
                "" if protected_identity else func.get("nome") or "",
                "" if protected_identity else func.get("cargo") or "",
                "" if protected_identity else func.get("departamento") or "",
                func.get("status") or "Ativo",
                _now_iso(),
            ),
        )
        row = conn.execute(
            """
            SELECT *
            FROM tablet_funcionarios
            WHERE funcionario_id_sistema=?
            """,
            (funcionario_id,),
        ).fetchone()
        _log_auditoria(
            conn,
            "funcionario",
            funcionario_id,
            "autorizar_piloto",
            {"funcionario_id_sistema": funcionario_id},
        )
    funcionario = _hydrate_funcionario_identity(_required_row_dict(row))
    # Uma foto de cadastro existente passa a ser uma referencia facial assim
    # que o funcionario recebe autorizacao para uso no ponto mobile.
    sincronizar_biometria_com_foto_funcionario(funcionario_id)
    return funcionario


def revogar_funcionario_piloto(
    funcionario_id: int | str | None,
    *,
    actor: object="system",
    motivo: object="revogacao_manual",
):
    """Revoga o acesso mobile e elimina a identidade facial do ciclo atual."""
    init_tablet_piloto_db()
    fid = int(str(funcionario_id))
    now = _now_iso()
    status = "Inativo" if motivo == "funcionario_inativado" else "Revogado"
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT id, nome, autorizado_piloto
            FROM tablet_funcionarios
            WHERE funcionario_id_sistema=?
            """,
            (fid,),
        ).fetchone()
        biometria = conn.execute(
            """
            SELECT id
            FROM tablet_biometrias
            WHERE funcionario_id_sistema=?
            """,
            (fid,),
        ).fetchone()
        if row:
            conn.execute(
                """
                UPDATE tablet_funcionarios
                SET autorizado_piloto=0, status=?, atualizado_em=?
                WHERE funcionario_id_sistema=?
                """,
                (status, now, fid),
            )
        if biometria:
            # Bloqueio imediato, antes da eliminacao fisica coordenada abaixo.
            conn.execute(
                """
                UPDATE tablet_biometrias
                SET status='revogado', atualizado_em=?
                WHERE funcionario_id_sistema=?
                """,
                (now, fid),
            )
        if row or biometria:
            _log_auditoria(
                conn,
                "funcionario",
                fid,
                "revogar_piloto",
                {
                    "motivo": motivo,
                    "biometria_invalidada": bool(biometria),
                },
                origem=actor or "system",
            )

    foto_existia = bool(obter_foto_funcionario_meta(fid).get("tem_foto"))
    biometria_eliminada = excluir_biometria(fid) if biometria else False
    foto_eliminada = excluir_foto_funcionario(fid) if foto_existia else False
    log_acao(
        str(actor or "system"),
        "REVOKE_FACIAL_ACCESS",
        "tablet_funcionarios",
        registro_id=fid,
        detalhes={
            "funcionario_id": fid,
            "motivo": motivo,
            "biometria_eliminada": bool(biometria_eliminada),
            "foto_eliminada": bool(foto_eliminada),
            "exige_novo_cadastro_facial": True,
        },
        raise_on_error=True,
    )
    return {
        "funcionario_id_sistema": fid,
        "nome": row["nome"] if row else "",
        "status": status,
        "autorizado_piloto": 0,
        "biometria_eliminada": bool(biometria_eliminada),
        "foto_eliminada": bool(foto_eliminada),
        "exige_novo_cadastro_facial": True,
    }


def listar_funcionarios_piloto() -> list[Record]:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        rows = conn.execute("""
            SELECT *
            FROM tablet_funcionarios
            ORDER BY nome
            """).fetchall()
    return [
        _hydrate_funcionario_identity(_required_row_dict(row)) for row in rows
    ]


def listar_funcionarios_terminal() -> list[Record]:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        rows = conn.execute("""
            SELECT f.*, b.foto_cadastro_path, b.foto_cadastro_hash,
                   CASE WHEN b.id IS NULL OR b.status != 'ativo' THEN 0 ELSE 1 END AS tem_biometria
            FROM tablet_funcionarios f
            LEFT JOIN tablet_biometrias b
              ON b.funcionario_id_sistema = f.funcionario_id_sistema
            WHERE f.autorizado_piloto=1 AND f.status='Ativo'
            ORDER BY f.nome
            """).fetchall()
    funcionarios: list[Record] = []
    for row in rows:
        item = _hydrate_funcionario_identity(_required_row_dict(row))
        principal = _row_dict(
            get_funcionario(
                int(str(item["funcionario_id_sistema"])),
                force_all=True,
                system_access=True,
            )
        )
        if not _funcionario_principal_ativo(principal):
            continue
        foto_oficial = obter_foto_funcionario_meta(
            int(str(item["funcionario_id_sistema"]))
        )
        tem_foto_oficial = bool(foto_oficial.get("tem_foto"))
        item["tem_foto_oficial"] = 1 if tem_foto_oficial else 0
        item["foto_url"] = ""
        if tem_foto_oficial:
            item["foto_url"] = (
                f"/api/v1/dispositivos/funcionarios/"
                f"{item['funcionario_id_sistema']}/foto"
            )
        elif item.get("tem_biometria"):
            item["foto_url"] = (
                f"/api/v1/dispositivos/biometrias/"
                f"{item['funcionario_id_sistema']}/foto"
            )
        item.pop("foto_cadastro_path", None)
        item.pop("foto_cadastro_hash", None)
        funcionarios.append(item)
    return funcionarios


def funcionario_autorizado_piloto(funcionario_id: int | str | None):
    init_tablet_piloto_db()
    funcionario_id = int(str(funcionario_id))
    principal = _row_dict(
        get_funcionario(funcionario_id, force_all=True, system_access=True)
    )
    if not _funcionario_principal_ativo(principal):
        return False
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT 1
            FROM tablet_funcionarios
            WHERE funcionario_id_sistema=? AND autorizado_piloto=1 AND status='Ativo'
            """,
            (funcionario_id,),
        ).fetchone()
    return bool(row)


def _candidatos_reconhecimento() -> list[Record]:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        rows = conn.execute("""
            SELECT f.*, b.foto_cadastro_hash, b.versao_modelo,
                   b.embedding_criptografado,
                   CASE WHEN b.id IS NULL OR b.status != 'ativo' THEN 0 ELSE 1 END AS tem_biometria
            FROM tablet_funcionarios f
            LEFT JOIN tablet_biometrias b
              ON b.funcionario_id_sistema = f.funcionario_id_sistema
            WHERE f.autorizado_piloto=1 AND f.status='Ativo'
            ORDER BY f.nome
            """).fetchall()
    candidatos: list[Record] = []
    for row in rows:
        item = _hydrate_funcionario_identity(_required_row_dict(row))
        if not funcionario_autorizado_piloto(item["funcionario_id_sistema"]):
            continue
        foto_oficial = obter_foto_funcionario_meta(
            int(str(item["funcionario_id_sistema"]))
        )
        item["tem_foto_oficial"] = 1 if foto_oficial.get("tem_foto") else 0
        item["foto_oficial_hash"] = foto_oficial.get("foto_hash") or ""
        if item.get("tem_biometria") or item.get("tem_foto_oficial"):
            candidatos.append(item)
    return candidatos


def _funcionario_terminal(funcionario_id: int | str | None) -> Record | None:
    for item in listar_funcionarios_terminal():
        if int(str(item.get("funcionario_id_sistema") or 0)) == int(str(funcionario_id)):
            return item
    return None


def parear_dispositivo(payload: Mapping[str, object] | None, ip_origem: object="") -> Record:
    init_tablet_piloto_db()
    payload = payload or {}
    identificador = str(payload.get("identificador_unico") or "").strip()
    codigo = str(payload.get("codigo") or payload.get("chave") or "").strip()
    if not identificador or not codigo:
        raise ValueError("Identificador e codigo de pareamento sao obrigatorios.")
    _pairing_rate_check(identificador, ip_origem)
    chave_hash = _sha256(codigo)
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT * FROM tablet_dispositivos
            WHERE identificador_unico=? AND chave_hash=? AND status='ativo'
            """,
            (identificador, chave_hash),
        ).fetchone()
    # R-04: credencial invalida conta como falha de pareamento.
    if row is None:
        _pairing_rate_failure(identificador, ip_origem)
    dispositivo = _required_dispositivo_row_dict(row)
    _pairing_rate_success(identificador, ip_origem)

    credencial_dispositivo = ""
    # O serializador publico remove este hash; a decisao de emitir uma nova
    # credencial deve usar a linha interna lida antes da serializacao.
    if not str(row["credencial_forte_hash"] or ""):
        credencial_dispositivo = secrets.token_urlsafe(32)
        credencial_hash = _sha256(credencial_dispositivo)
        emitida_em = _now_iso()
        with get_tablet_conn() as conn:
            updated = conn.execute(
                """
                UPDATE tablet_dispositivos
                SET chave_hash=?, credencial_forte_hash=?,
                    credencial_forte_emitida_em=?, codigo_pareamento=''
                WHERE id=? AND chave_hash=?
                  AND COALESCE(credencial_forte_hash, '')=''
                """,
                (
                    credencial_hash,
                    credencial_hash,
                    emitida_em,
                    int(str(dispositivo["id"])),
                    chave_hash,
                ),
            )
            if not updated.rowcount:
                raise PermissionError(
                    "O codigo de pareamento ja foi utilizado. Atualize os dados do terminal."
                )
            conn.execute(
                """
                INSERT INTO tablet_auditoria (
                    entidade, entidade_id, acao, detalhes_json, origem
                ) VALUES ('dispositivo', ?, 'ativar_credencial_forte', ?, 'pareamento')
                """,
                (
                    str(dispositivo["id"]),
                    json.dumps(
                        {"emitida_em": emitida_em},
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                ),
            )
            dispositivo = _required_row_dict(
                conn.execute(
                    "SELECT * FROM tablet_dispositivos WHERE id=?",
                    (int(str(dispositivo["id"])),),
                ).fetchone()
            )
    return {
        "dispositivo": {
            "id": dispositivo["id"],
            "nome": dispositivo["nome"],
            "identificador_unico": dispositivo["identificador_unico"],
            "status": dispositivo["status"],
            "local_instalacao": dispositivo.get("local_instalacao") or "",
            "gps_modo": _normalizar_gps_modo(dispositivo.get("gps_modo")),
            "gps_latitude_fixa": dispositivo.get("gps_latitude_fixa"),
            "gps_longitude_fixa": dispositivo.get("gps_longitude_fixa"),
            "gps_precisao_fixa": dispositivo.get("gps_precisao_fixa"),
            "gps_localizacao_fixa_em": dispositivo.get("gps_localizacao_fixa_em") or "",
            "modo_kiosk": bool(dispositivo.get("modo_kiosk")),
        },
        "funcionarios": listar_funcionarios_terminal(),
        "servidor_hora": _now_iso(),
        "credencial_dispositivo": credencial_dispositivo,
    }


def _buscar_dispositivo_autorizado(identificador: object, chave: object) -> Record:
    chave_hash = _sha256(chave)
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM tablet_dispositivos
            WHERE identificador_unico=? AND chave_hash=?
              AND (
                    credencial_forte_hash=?
                    OR COALESCE(credencial_forte_hash, '')=''
                  )
              AND status='ativo'
            """,
            (identificador, chave_hash, chave_hash),
        ).fetchone()
    if row is None:
        return {}
    dispositivo = _required_dispositivo_row_dict(row)
    # O serializador público remove fingerprints e hashes. A validação da prova
    # offline, porém, precisa do vínculo atual para distinguir uma chave ativa
    # de uma chave histórica. Restaure somente este valor no objeto interno.
    dispositivo["offline_chave_publica_fingerprint"] = str(
        row["offline_chave_publica_fingerprint"] or ""
    )
    return dispositivo


def validar_dispositivo_pareado(identificador: object, chave: object):
    """Valida a credencial ativa e admite o PIN apenas durante a migracao.

    O PIN antigo deixa de funcionar de forma atomica assim que ``parear_dispositivo``
    emite a credencial forte. O provisionamento facial offline possui validacao
    propria e nunca aceita essa compatibilidade temporaria.
    """

    return bool(_buscar_dispositivo_autorizado(identificador, chave))


def validar_dispositivo_quiosque_fixo(identificador: object, chave: object):
    """Aceita cadastro facial somente de um dispositivo ativo em modo Kiosk."""
    dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    return bool(dispositivo and _dispositivo_aplica_direto(dispositivo))


def _validar_autoridade_dispositivo(dispositivo: Mapping[str, object] | None, *, exigir_modo_kiosk: object=False):
    if exigir_modo_kiosk and not _dispositivo_aplica_direto(dispositivo):
        raise PermissionError(
            "Batidas sem sessao do portal exigem um quiosque fixo autorizado."
        )


def _aplicacao_principal_habilitada():
    with get_tablet_conn() as conn:
        row = conn.execute(
            "SELECT valor FROM tablet_configuracoes WHERE chave='aplicacao_producao_habilitada'"
        ).fetchone()
    return bool(row and str(row["valor"]) == "1")


def _calcular_saldos_ponto_principal(
    funcionario_id: int | str | None,
    iso_date: str,
    slots: Iterable[str | None],
    status_dia: str = "Trabalho",
) -> tuple[float, float, float]:
    """Recalcula HE/falta depois de qualquer mudanca nos slots oficiais."""
    funcionario = _row_dict(
        get_funcionario(int(str(funcionario_id)), force_all=True, system_access=True)
    )
    if not funcionario or not eh_mensalista(funcionario):
        return 0.0, 0.0, 0.0

    slot_values = list(slots)
    if len(slot_values) != len(SLOTS_PONTO):
        raise ValueError("Quantidade de horarios invalida para recalculo do ponto.")
    calculo = calcular_mensalista_dia(
        funcionario,
        iso_date,
        slot_values[0],
        slot_values[1],
        slot_values[2],
        slot_values[3],
        slot_values[4],
        slot_values[5],
        status_dia=status_dia,
    )
    return (
        float(str(calculo["extras_50_min"])) / 60.0,
        float(str(calculo["extras_100_min"])) / 60.0,
        float(str(calculo["faltas_min"])) / 60.0,
    )


def _agendar_refresh_analytics_ponto_principal(
    operacao: object,
    funcionario_id: int | str | None=None,
    data_registro: object=None,
):
    """Agenda a atualizacao derivada sem comprometer a batida oficial."""
    try:
        from servicos.jobs_service import jobs_service

        referencia = (
            datetime.fromisoformat(str(data_registro)).date()
            if funcionario_id and data_registro
            else None
        )
        return jobs_service.enqueue_analytics_refresh(
            created_by="tablet-piloto",
            source=f"tablet-ponto-principal:{operacao}",
            funcionario_id=funcionario_id if referencia else None,
            mes=referencia.month if referencia else None,
            ano=referencia.year if referencia else None,
        )
    except Exception:
        logger.exception(
            "Falha ao agendar refresh do Analytics apos %s do ponto facial",
            operacao,
        )
        return None


def _delete_registro_ponto_for_batida(
    batida: Mapping[str, object] | None,
) -> bool:
    batida = _required_row_dict(batida) if batida and not isinstance(batida, dict) else batida
    if not batida:
        return False
    funcionario_id = int(str(batida.get("funcionario_id_sistema") or 0))
    if not funcionario_id:
        return False
    parsed = _parse_iso(str(batida.get("data_hora_local") or ""))
    if not parsed:
        return False
    iso_date = parsed.date().isoformat()
    mark = parsed.strftime("%H:%M:%S")

    with get_conn() as conn:
        raw = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (funcionario_id, iso_date),
        ).fetchone()
    if not raw:
        return False

    existing = decrypt_ponto_row(raw) if raw else None
    if not existing:
        return False

    slots = [str((existing or {}).get(slot) or "").strip() for slot in SLOTS_PONTO]
    removed = False
    for index, value in enumerate(slots):
        if value == mark:
            slots[index] = ""
            removed = True
            break

    if not removed:
        mark_seconds = _time_to_seconds(mark)
        for index, value in enumerate(slots):
            if value:
                existing_seconds = _time_to_seconds(value)
                if (
                    existing_seconds is not None
                    and abs(existing_seconds - mark_seconds) <= 3 * 60
                ):
                    slots[index] = ""
                    removed = True
                    break

    if not removed:
        return False

    status_dia = str((existing or {}).get("status_dia") or "Trabalho")
    observacao = str((existing or {}).get("observacao") or "")
    horas_extras_50, horas_extras_100, horas_falta = _calcular_saldos_ponto_principal(
        int(str(funcionario_id)),
        iso_date,
        slots,
        status_dia,
    )
    upsert_registro(
        funcionario_id,
        iso_date,
        slots[0],
        slots[1],
        slots[2],
        slots[3],
        slots[4],
        slots[5],
        status_dia=status_dia,
        horas_extras_50=horas_extras_50,
        horas_extras_100=horas_extras_100,
        horas_falta=horas_falta,
        observacao=observacao,
        usuario="tablet-piloto",
    )
    _agendar_refresh_analytics_ponto_principal(
        "remocao",
        funcionario_id,
        iso_date,
    )
    return True


ORIGIN_SLOT_LABELS = {
    "entrada1": "Entrada 1",
    "saida1": "Saída 1",
    "entrada2": "Entrada 2",
    "saida2": "Saída 2",
    "entrada3": "Entrada 3",
    "saida3": "Saída 3",
}


def _mobile_origin_notes(
    funcionario_id: int | str | None,
    iso_date: str,
    official_slots: Iterable[str | None],
) -> list[str]:
    day_start = str(iso_date)
    day_end = (datetime.fromisoformat(day_start).date() + timedelta(days=1)).isoformat()
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT b.data_hora_local, b.obra_local,
                   d.id AS dispositivo_id, d.nome, d.identificador_unico
            FROM tablet_batidas b
            JOIN tablet_dispositivos d ON d.id=b.dispositivo_id
            WHERE b.funcionario_id_sistema=?
              AND b.data_hora_local >= ?
              AND b.data_hora_local < ?
              AND b.validacao_status IN ('aprovado', 'aprovado_offline')
              AND b.status_revisao <> 'rejeitada'
              AND COALESCE(d.modo_kiosk, 0)=0
            ORDER BY b.data_hora_local, b.id
            """,
            (int(str(funcionario_id)), day_start, day_end),
        ).fetchall()

    slot_by_time = {
        str(value or "").strip(): slot
        for slot, value in zip(SLOTS_PONTO, official_slots, strict=False)
        if str(value or "").strip()
    }
    groups: dict[tuple[int, str, str], list[str]] = {}
    for row in rows:
        parsed = _parse_iso(str(row["data_hora_local"] or ""))
        if not parsed:
            continue
        slot = slot_by_time.get(parsed.strftime("%H:%M:%S"))
        if not slot:
            continue
        nome = str(row["nome"] or row["identificador_unico"] or "nao identificado")
        nome = " ".join(nome.replace("|", "/").split())[:80]
        obra_local = _normalizar_obra_local(row["obra_local"])
        key = (int(str(row["dispositivo_id"])), nome, obra_local)
        groups.setdefault(key, [])
        if slot not in groups[key]:
            groups[key].append(slot)

    notes: list[str] = []
    for (_, nome, obra_local), slots in groups.items():
        labels = [ORIGIN_SLOT_LABELS[slot] for slot in SLOTS_PONTO if slot in slots]
        fields = (
            ", ".join(labels[:-1]) + f" e {labels[-1]}" if len(labels) > 1 else labels[0]
        )
        note = f"{fields}: Ponto móvel - Dispositivo: {nome}"
        if obra_local:
            note += f" - Obra/local: {obra_local}"
        notes.append(note)
    return notes


def _merge_observacao_facial(
    existing: Mapping[str, object] | None,
    mobile_origin_notes: Iterable[str] | None = None,
) -> str:
    current = str((existing or {}).get("observacao") or "").strip()
    parts = [
        part.strip()
        for part in current.split(" | ")
        if part.strip()
        and not part.strip().casefold().startswith("ponto por facial")
        and not part.strip().casefold().startswith("ponto móvel")
        and not part.strip().casefold().startswith("ponto movel")
        and not re.match(
            r"^(?:entrada|sa[ií]da)\s*[123].*:\s*ponto\s+m[oó]vel\b",
            part.strip(),
            flags=re.IGNORECASE,
        )
    ]
    parts.extend(
        str(note).strip() for note in (mobile_origin_notes or []) if str(note).strip()
    )
    return " | ".join(parts)


def _aplicar_batida_facial_principal(
    funcionario_id: int | str | None,
    data_hora_local: object,
    batida: Mapping[str, object] | None = None,
    usuario: str = "tablet-facial",
) -> Record:
    parsed = _parse_iso(data_hora_local)
    if not parsed:
        raise ValueError("Data/hora facial invalida para o ponto principal.")
    iso_date = parsed.date().isoformat()
    mark = parsed.strftime("%H:%M:%S")
    with get_conn() as conn:
        raw = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (int(str(funcionario_id)), iso_date),
        ).fetchone()
    existing = decrypt_ponto_row(raw) if raw else None
    current_slots = [
        str((existing or {}).get(slot) or "").strip() for slot in SLOTS_PONTO
    ]
    mark_seconds = _time_to_seconds(mark)
    near_existing = any(
        existing_seconds is not None
        and mark_seconds is not None
        and abs(mark_seconds - existing_seconds) <= 3 * 60
        for existing_seconds in (_time_to_seconds(value) for value in current_slots)
    )
    tipo_sugerido = str(batida.get("tipo_sugerido") or "").strip().upper()
    tipo = "E" if tipo_sugerido.startswith(("E", "I", "IN", "ENTRADA")) else ("S" if tipo_sugerido.startswith(("S", "O", "OUT", "SAIDA")) else "")
    merged_slots = _merge_import_slots(existing, [mark], [tipo] if tipo else None)
    if merged_slots == current_slots and not near_existing:
        raise ValueError(
            "O registro principal ja possui todas as marcacoes do dia; a batida facial ficou no historico para revisao."
        )

    mapped_slot = next(
        (
            slot
            for slot, before, after in zip(SLOTS_PONTO, current_slots, merged_slots, strict=False)
            if before != after and after == mark
        ),
        None,
    )
    if not mapped_slot and near_existing:
        candidates = [
            (abs(mark_seconds - existing_seconds), slot)
            for slot, value in zip(SLOTS_PONTO, merged_slots, strict=False)
            for existing_seconds in [_time_to_seconds(value)]
            if existing_seconds is not None and mark_seconds is not None
        ]
        # near_existing implica candidatos não-vazios
        mapped_slot = min(candidates)[1]

    mobile_origin_notes = _mobile_origin_notes(
        funcionario_id,
        iso_date,
        merged_slots,
    )
    status_dia = str((existing or {}).get("status_dia") or "Trabalho")
    horas_extras_50, horas_extras_100, horas_falta = _calcular_saldos_ponto_principal(
        int(str(funcionario_id)),
        iso_date,
        merged_slots,
        status_dia,
    )
    upsert_registro(
        int(str(funcionario_id)),
        iso_date,
        merged_slots[0],
        merged_slots[1],
        merged_slots[2],
        merged_slots[3],
        merged_slots[4],
        merged_slots[5],
        status_dia=status_dia,
        horas_extras_50=horas_extras_50,
        horas_extras_100=horas_extras_100,
        horas_falta=horas_falta,
        observacao=_merge_observacao_facial(
            existing,
            mobile_origin_notes,
        ),
        usuario=usuario,
    )
    batida = batida or {}
    dispositivo = None
    dispositivo_id = batida.get("dispositivo_id")
    if dispositivo_id:
        with get_tablet_conn() as conn:
            row_dispositivo = conn.execute(
                "SELECT * FROM tablet_dispositivos WHERE id=?",
                (int(str(dispositivo_id)),),
            ).fetchone()
            dispositivo = _required_dispositivo_row_dict(row_dispositivo)
    origem = (
        "kiosque_fixo"
        if int(str((dispositivo or {}).get("modo_kiosk") or 0))
        else "ponto_movel"
    )
    registrar_origem(
        int(str(funcionario_id)),
        iso_date,
        mapped_slot,
        merged_slots[SLOTS_PONTO.index(mapped_slot)],
        origem,
        dispositivo_id=int(str(dispositivo_id)) if dispositivo_id else None,
        dispositivo_nome=str(
            (dispositivo or {}).get("nome")
            or (dispositivo or {}).get("identificador_unico")
            or ""
        ),
        obra_local=(
            ""
            if origem == "kiosque_fixo"
            else _normalizar_obra_local(batida.get("obra_local"))
        ),
        referencia_externa=str(batida.get("uuid_batida") or ""),
        detalhes={
            "validacao_status": batida.get("validacao_status") or "",
            "modo": batida.get("modo") or "",
        },
        evento="batida_facial",
        usuario=usuario,
    )
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (int(str(funcionario_id)), iso_date),
        ).fetchone()
    _agendar_refresh_analytics_ponto_principal(
        "aplicacao",
        funcionario_id,
        iso_date,
    )
    return {
        "registro_ponto_id": int(str(row["id"])),
        "data": iso_date,
        "hora": mark,
        "campo": mapped_slot,
        "acao": "duplicada_proxima" if near_existing else "gravada",
    }


def _sincronizar_batida_facial_principal(
    batida: Mapping[str, object],
    usuario: str = "tablet-facial",
) -> Record:
    if not _validacao_facial_aprovada(batida.get("validacao_status")):
        return dict(batida)
    if not _aplicacao_principal_habilitada():
        raise AplicacaoPontoPrincipalError(
            "Gravacao facial no ponto principal esta desabilitada."
        )
    try:
        result = _aplicar_batida_facial_principal(
            int(str(batida.get("funcionario_id_sistema"))),
            batida.get("data_hora_local"),
            batida=batida,
            usuario=usuario,
        )
    except Exception as exc:
        with get_tablet_conn() as conn:
            conn.execute(
                """
                UPDATE tablet_batidas
                SET status_aplicacao='erro', erro_aplicacao=?,
                    mapeamento_status='divergente', mapeamento_observacao=?
                WHERE uuid_batida=?
                """,
                (str(exc)[:500], str(exc)[:500], batida["uuid_batida"]),
            )
            failed = conn.execute(
                "SELECT id FROM tablet_batidas WHERE uuid_batida=?",
                (batida["uuid_batida"],),
            ).fetchone()
            if failed:  # pragma: no branch
                _protect_batida_sensitive(
                    conn,
                    failed["id"],
                    updates={
                        "erro_aplicacao": str(exc)[:500],
                        "mapeamento_observacao": str(exc)[:500],
                    },
                )
        raise AplicacaoPontoPrincipalError(str(exc)) from exc

    applied_at = _now_iso()
    with get_tablet_conn() as conn:
        conn.execute(
            """
            UPDATE tablet_batidas
            SET registro_ponto_id=?, status_aplicacao='aplicado',
                aplicado_principal_em=?, erro_aplicacao='', campo_ponto=?,
                mapeamento_status='mapeado', mapeamento_observacao='',
                status_revisao=CASE
                    WHEN origem='portal' THEN 'aprovada'
                    ELSE status_revisao
                END,
                revisado_por=CASE
                    WHEN origem='portal' THEN ?
                    ELSE revisado_por
                END,
                revisado_em=CASE
                    WHEN origem='portal' THEN ?
                    ELSE revisado_em
                END,
                revisao_tipo=CASE
                    WHEN origem='portal' THEN 'automatica_portal_funcionario'
                    ELSE revisao_tipo
                END
            WHERE uuid_batida=?
            """,
            (
                result["registro_ponto_id"],
                applied_at,
                result["campo"],
                usuario,
                applied_at,
                batida["uuid_batida"],
            ),
        )
        row = conn.execute(
            "SELECT * FROM tablet_batidas WHERE uuid_batida=?",
            (batida["uuid_batida"],),
        ).fetchone()
        _protect_batida_sensitive(
            conn,
            row["id"],
            updates={
                "erro_aplicacao": "",
                "mapeamento_observacao": "",
                "revisado_por": (
                    usuario if str(row["origem"] or "") == "portal" else batida.get("revisado_por") or ""
                ),
            },
        )
        row = conn.execute(
            "SELECT * FROM tablet_batidas WHERE id=?",
            (int(str(row["id"])),),
        ).fetchone()
        _log_auditoria(
            conn,
            "batida",
            str(batida["uuid_batida"]),
            "aplicar_ponto_principal",
            result,
            origem=usuario,
        )
    return _required_tablet_batida_row_dict(row)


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
        campos_divergentes = getattr(exc, "campos_divergentes", ())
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
        if not item.get("offline_pacote_hash") or not secrets.compare_digest(
            str(item.get("offline_pacote_hash")), pacote_hash
        ):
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


def registrar_batida(
    payload: Mapping[str, object] | None,
    *,
    origem_confiavel: str = "tablet",
    funcionario_id_permitido: int | str | None = None,
    exigir_modo_kiosk: bool = False,
) -> Record:
    init_tablet_piloto_db()
    payload = payload or {}
    origem_confiavel = (
        "portal"
        if str(origem_confiavel or "").strip().lower() == "portal"
        else "tablet"
    )
    identificador = str(payload.get("identificador_unico") or "").strip()
    chave = str(payload.get("chave") or "").strip()
    uuid_batida = str(payload.get("uuid_batida") or "").strip()
    data_hora_local = str(payload.get("data_hora_local") or "").strip()
    if not identificador or not chave:
        raise ValueError("Dispositivo nao informado.")
    if not uuid_batida:
        raise ValueError("UUID da batida e obrigatorio.")
    if not data_hora_local:
        raise ValueError("Data/hora local da batida e obrigatoria.")

    dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    if not dispositivo:
        raise PermissionError("Dispositivo nao autorizado.")
    _validar_autoridade_dispositivo(
        dispositivo,
        exigir_modo_kiosk=exigir_modo_kiosk,
    )

    funcionario_id = payload.get("funcionario_id_sistema")
    funcionario_id = int(str(funcionario_id)) if funcionario_id not in (None, "") else None
    if funcionario_id_permitido is not None:
        funcionario_id_permitido = int(str(funcionario_id_permitido))
        if funcionario_id is None:
            funcionario_id = funcionario_id_permitido
        elif funcionario_id != funcionario_id_permitido:
            raise PermissionError(
                "O funcionario do portal so pode registrar o proprio ponto."
            )

    existing_item = _resolver_batida_idempotente(
        payload,
        dispositivo,
        funcionario_id_permitido=funcionario_id_permitido,
    )
    if existing_item:
        existing_item = _garantir_foto_evidencia_em_retry(existing_item, payload)
        return _exigir_recibo_oficial_portal(existing_item)

    if funcionario_id and not funcionario_autorizado_piloto(funcionario_id):
        raise ValueError("Funcionario nao autorizado no piloto.")

    validacao_status = str(payload.get("validacao_status") or "pendente")
    offline_validation: OfflineValidation | None = None
    reconhecimento_validation: Record | None = None
    if validacao_status == "aprovado_offline":
        offline_validation = validar_batida_kiosk_offline(
            payload,
            dispositivo,
        )
        payload = dict(payload)
        payload["confianca"] = offline_validation.get("confianca_servidor", 0.0)
    if validacao_status == "aprovado":
        reconhecimento_validation = _validar_token_reconhecimento(
            payload.get("reconhecimento_token"),
            identificador,
            funcionario_id,
            uuid_batida=uuid_batida,
            data_hora_local=data_hora_local,
        )
    data_hora_servidor = _now_iso()
    horario_suspeito = (
        0
        if origem_confiavel == "portal"
        and reconhecimento_validation
        and reconhecimento_validation.get("entrega_tardia_segura")
        else (
            _horario_suspeito(
                data_hora_local,
                payload.get("ultima_hora_servidor_conhecida") or "",
            )
            if origem_confiavel == "portal"
            else 0
        )
    )
    gps_modo = _normalizar_gps_modo(dispositivo.get("gps_modo"))
    aplica_direto = _dispositivo_aplica_direto(dispositivo) or bool(
        origem_confiavel == "portal" and _validacao_facial_aprovada(validacao_status)
    )
    contingencia_offline_aplica_direto = bool(
        offline_validation
        and aplica_direto
        and gps_modo == "fixo"
        and _aplicacao_principal_habilitada()
    )
    obra_local = _normalizar_obra_local(payload.get("obra_local"))
    if contingencia_offline_aplica_direto:
        # A prova facial e novamente validada no servidor antes desta aprovacao.
        # Quiosque fixo usa a origem confiavel do terminal e nao recebe a
        # classificacao de horario suspeito reservada ao portal.
        status_revisao = "aprovada"
    elif (
        _validacao_facial_aprovada(validacao_status)
        and aplica_direto
        and not horario_suspeito
    ):
        status_revisao = "aprovada"
    else:
        status_revisao = "horario_suspeito" if horario_suspeito else "pendente"
    localizacao = _normalizar_localizacao(payload)
    geolocalizacao_justificativa = str(
        payload.get("geolocalizacao_justificativa") or ""
    )
    localizacao_origem = str(payload.get("localizacao_origem") or "").strip()
    if localizacao_origem in {
        "portal_capturada_lease_10m",
        "portal_compartilhada_10m",
    }:
        if origem_confiavel != "portal":
            raise ValueError("GPS temporario compartilhado e exclusivo do portal.")
        capturada_em = _parse_iso(localizacao.get("capturada_em"))
        expira_em = _parse_iso(payload.get("localizacao_lease_expira_em"))
        servidor_em = _parse_iso(data_hora_servidor)
        referencia_em = (
            _parse_iso(data_hora_local)
            if reconhecimento_validation
            and reconhecimento_validation.get("entrega_tardia_segura")
            else servidor_em
        )
        if not capturada_em or not expira_em or not referencia_em:
            raise ValueError("Janela temporaria de GPS invalida.")
        duracao = (expira_em - capturada_em).total_seconds()
        idade = (referencia_em - capturada_em).total_seconds()
        if duracao <= 0 or duracao > 10 * 60 + 5:
            raise ValueError("Janela temporaria de GPS excede 10 minutos.")
        if idade < -60 or referencia_em > expira_em:
            raise ValueError("Janela temporaria de GPS expirada ou futura.")
        geolocalizacao_justificativa = _join_unique_notes(
            geolocalizacao_justificativa,
            (
                "GPS temporario do portal capturado neste aparelho; "
                f"origem={localizacao_origem}; validade maxima de 10 minutos."
            ),
        )
    elif payload.get("localizacao_lease_expira_em"):
        raise ValueError("Origem da janela temporaria de GPS nao informada.")
    if _validacao_facial_aprovada(validacao_status) and gps_modo == "fixo":
        gps_historico = bool(
            offline_validation
            and offline_validation.get("gps_provisionamento_historico")
        )
        gps_atual_recuperado = bool(
            offline_validation
            and offline_validation.get("gps_localizacao_atual_recuperada")
        )
        if gps_historico:
            if localizacao["status"] != "obtida":
                raise ValueError(
                    "Localizacao historica da batida offline nao foi informada."
                )
            geolocalizacao_justificativa = _join_unique_notes(
                geolocalizacao_justificativa,
                "Localizacao fixa historica validada pelo provisionamento offline; "
                "batida anterior a redefinicao do quiosque.",
            )
        else:
            localizacao_fixa = _localizacao_fixa_dispositivo(dispositivo)
            if localizacao_fixa:
                localizacao = localizacao_fixa
            elif localizacao["status"] == "obtida":
                with get_tablet_conn() as conn:
                    conn.execute(
                        """
                        UPDATE tablet_dispositivos
                        SET gps_latitude_fixa=?, gps_longitude_fixa=?,
                            gps_precisao_fixa=?, gps_localizacao_fixa_em=?
                        WHERE id=? AND gps_modo='fixo'
                        """,
                        (
                            localizacao["latitude"],
                            localizacao["longitude"],
                            localizacao["precisao_metros"],
                            localizacao["capturada_em"] or data_hora_servidor,
                            int(str(dispositivo["id"])),
                        ),
                    )
                    _protect_device_sensitive(
                        conn,
                        dispositivo["id"],
                        gps=localizacao,
                    )
                    _log_auditoria(
                        conn,
                        "dispositivo",
                        dispositivo["id"],
                        "gravar_localizacao_fixa",
                        {
                            "latitude": localizacao["latitude"],
                            "longitude": localizacao["longitude"],
                            "precisao_metros": localizacao["precisao_metros"],
                        },
                    )
            else:
                raise ValueError(
                    "Defina a localizacao fixa deste tablet na primeira batida."
                )
            if gps_atual_recuperado:
                geolocalizacao_justificativa = _join_unique_notes(
                    geolocalizacao_justificativa,
                    "Localizacao fixa atual validada pelo servidor; prova facial "
                    "gerada durante o reprovisionamento do quiosque.",
                )
            else:
                geolocalizacao_justificativa = (
                    "Localizacao fixa do dispositivo reutilizada; "
                    "sem rastreamento continuo."
                )
    elif (
        _validacao_facial_aprovada(validacao_status)
        and localizacao["status"] != "obtida"
    ):
        raise ValueError("Localizacao GPS obrigatoria para gravar a batida facial.")
    if _batida_exige_obra_local(dispositivo, localizacao):
        if not obra_local:
            raise ValueError("Informe a obra/local para batida fora do quiosque fixo.")
        geolocalizacao_justificativa = _join_unique_notes(
            geolocalizacao_justificativa,
            f"Obra/local informado: {obra_local}.",
        )
    observacao = str(payload.get("observacao") or "")
    if obra_local and _batida_exige_obra_local(dispositivo, localizacao):
        observacao = _join_unique_notes(observacao, f"Obra/local: {obra_local}")

    # A validacao facial pode ser mais demorada que o reenvio do cliente. Uma
    # requisicao concorrente pode ter gravado a UUID desde a primeira consulta;
    # nesse caso o retry deve receber o mesmo recibo, nao o bloqueio de 2 minutos.
    existing_item = _resolver_batida_idempotente(
        payload,
        dispositivo,
        funcionario_id_permitido=funcionario_id_permitido,
    )
    if existing_item:  # pragma: no branch
        existing_item = _garantir_foto_evidencia_em_retry(existing_item, payload)
        return existing_item

    with get_tablet_conn() as conn:
        batida_recente = _batida_recente_funcionario(
            conn,
            funcionario_id,
            data_hora_local,
        )
        if batida_recente:
            raise BatidaRecenteError(
                "Ponto já registrado. Aguarde 2 minutos para registrar novamente."
            )

        if offline_validation:
            reservar_nonce_offline(
                conn,
                dispositivo["id"],
                uuid_batida,
                offline_validation,
            )

        conn.execute(
            """
            INSERT INTO tablet_batidas (
                uuid_batida, funcionario_id_sistema, dispositivo_id,
                data_hora_local, data_hora_servidor, timezone_dispositivo,
                ultima_hora_servidor_conhecida, tipo_sugerido,
                validacao_status, confianca, modo, status_sync,
                status_revisao, revisado_por, revisado_em, revisao_tipo,
                origem, obra_local, geolocalizacao_justificativa,
                latitude, longitude, precisao_metros, localizacao_status,
                localizacao_capturada_em, localizacao_erro,
                horario_suspeito, observacao, hash_integridade, sincronizado_em,
                status_aplicacao, offline_provision_id, offline_nonce,
                offline_assinatura, offline_pacote_hash,
                offline_prova_criptografada
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uuid_batida,
                funcionario_id,
                int(str(dispositivo["id"])),
                data_hora_local,
                data_hora_servidor,
                str(payload.get("timezone_dispositivo") or ""),
                str(payload.get("ultima_hora_servidor_conhecida") or ""),
                str(payload.get("tipo_sugerido") or ""),
                validacao_status,
                payload.get("confianca"),
                str(payload.get("modo") or "online"),
                "sincronizado",
                status_revisao,
                "sistema:kiosque_fixo" if status_revisao == "aprovada" else "",
                data_hora_servidor if status_revisao == "aprovada" else "",
                "automatica_kiosque_fixo" if status_revisao == "aprovada" else "",
                origem_confiavel,
                obra_local,
                geolocalizacao_justificativa,
                localizacao["latitude"],
                localizacao["longitude"],
                localizacao["precisao_metros"],
                localizacao["status"],
                localizacao["capturada_em"],
                localizacao["erro"],
                horario_suspeito,
                observacao,
                _sha256(
                    f"{uuid_batida}|{funcionario_id}|{data_hora_local}|{dispositivo['id']}|"
                    f"{localizacao['latitude']}|{localizacao['longitude']}"
                ),
                data_hora_servidor,
                (
                    "pendente"
                    if _validacao_facial_aprovada(validacao_status) and aplica_direto
                    else (
                        "pendente_aprovacao"
                        if _validacao_facial_aprovada(validacao_status)
                        else "nao_aplicavel"
                    )
                ),
                offline_validation.get("provision_id", "") if offline_validation else "",
                offline_validation.get("nonce", "") if offline_validation else "",
                offline_validation.get("assinatura", "") if offline_validation else "",
                offline_validation.get("pacote_hash", "") if offline_validation else "",
                (
                    encrypt_json(_mapping_or_empty(offline_validation.get("prova_evidencia")))
                    if offline_validation
                    else ""
                ),
            ),
        )
        conn.execute(
            """
            UPDATE tablet_dispositivos
            SET ultimo_sync_em=?
            WHERE id=?
            """,
            (data_hora_servidor, int(str(dispositivo["id"]))),
        )
        row = conn.execute(
            """
            SELECT *
            FROM tablet_batidas
            WHERE uuid_batida=?
            """,
            (uuid_batida,),
        ).fetchone()
        _armazenar_foto_evidencia_batida(
            conn,
            row["id"],
            payload.get("foto_evidencia_data_url"),
            capturada_em=data_hora_local,
        )
        _protect_batida_sensitive(conn, row["id"])
        row = conn.execute(
            "SELECT * FROM tablet_batidas WHERE id=?",
            (int(str(row["id"])),),
        ).fetchone()
        _log_auditoria(
            conn,
            "batida",
            uuid_batida,
            "registrar",
            {
                "funcionario_id_sistema": funcionario_id,
                "modo": str(payload.get("modo") or "online"),
                "horario_suspeito": horario_suspeito,
                "status_revisao": status_revisao,
                "localizacao_status": localizacao["status"],
                "obra_local_obrigatorio": _batida_exige_obra_local(
                    dispositivo,
                    localizacao,
                ),
                "obra_local": obra_local,
                "gps_modo": gps_modo,
                "modo_kiosk": bool(dispositivo.get("modo_kiosk")),
                "aplicacao_direta": aplica_direto,
            },
        )
    item = _required_tablet_batida_row_dict(row)
    if _batida_pode_aplicar_principal(item, dispositivo):
        item = _sincronizar_batida_facial_principal(
            item,
            usuario=(
                "sistema:portal_funcionario"
                if origem_confiavel == "portal"
                else "sistema:kiosque_fixo"
            ),
        )
    return _exigir_recibo_oficial_portal(item)


def registrar_lote_batidas(
    payload: Mapping[str, object] | None,
    *,
    origem_confiavel: str = "tablet",
    funcionario_id_permitido: int | str | None = None,
    exigir_modo_kiosk: bool = False,
) -> Record:
    """Registra ate dez batidas, isolando o resultado e a transacao de cada item."""
    try:
        init_tablet_piloto_db()
    except sqlite3.OperationalError as exc:
        if _sqlite_esta_ocupado(exc):
            raise SincronizacaoTemporariamenteIndisponivelError(
                "Persistencia temporariamente ocupada; tente sincronizar novamente."
            ) from exc
        raise
    payload = payload or {}
    identificador = str(payload.get("identificador_unico") or "").strip()
    chave = str(payload.get("chave") or "").strip()
    batidas = payload.get("batidas")
    if not identificador or not chave:
        raise ValueError("Dispositivo nao informado.")
    if not isinstance(batidas, list) or not batidas:
        raise ValueError("Informe ao menos uma batida para sincronizar.")
    batidas_items = cast(list[object], batidas)
    if len(batidas_items) > 10:
        raise ValueError("Envie no maximo 10 batidas por lote.")
    try:
        dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    except sqlite3.OperationalError as exc:
        if _sqlite_esta_ocupado(exc):
            raise SincronizacaoTemporariamenteIndisponivelError(
                "Persistencia temporariamente ocupada; tente sincronizar novamente."
            ) from exc
        raise
    if not dispositivo:
        raise PermissionError("Dispositivo nao autorizado.")
    _validar_autoridade_dispositivo(
        dispositivo,
        exigir_modo_kiosk=exigir_modo_kiosk,
    )

    resultados: list[Record] = []
    batidas_items = cast(list[object], batidas)
    for indice, raw in enumerate(batidas_items):
        raw_mapping = _mapping_or_empty(raw)
        uuid_batida = str(raw_mapping.get("uuid_batida") or "").strip()
        resultado: Record = {"indice": indice, "uuid_batida": uuid_batida}
        if not isinstance(raw, Mapping):
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 400,
                    "erro": {
                        "code": "payload_invalido",
                        "message": "Batida deve ser um objeto JSON.",
                    },
                }
            )
            continue

        identificador_item = str(raw_mapping.get("identificador_unico") or "").strip()
        chave_item = str(raw_mapping.get("chave") or "").strip()
        if (identificador_item and identificador_item != identificador) or (
            chave_item and not secrets.compare_digest(chave_item, chave)
        ):
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 400,
                    "erro": {
                        "code": "credencial_incoerente",
                        "message": "Batida nao corresponde ao dispositivo do lote.",
                    },
                }
            )
            continue

        batida_payload: Record = dict(raw_mapping)
        # A identidade do lote e soberana; um item nao pode trocar de dispositivo.
        batida_payload["identificador_unico"] = identificador
        batida_payload["chave"] = chave
        try:
            batida = registrar_batida(
                batida_payload,
                origem_confiavel=origem_confiavel,
                funcionario_id_permitido=funcionario_id_permitido,
                exigir_modo_kiosk=exigir_modo_kiosk,
            )
            resultados.append(
                {**resultado, "ok": True, "status": 200, "batida": batida}
            )
        except BatidaRecenteError as exc:
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 409,
                    "erro": {"code": "batida_recente", "message": str(exc)},
                }
            )
        except AplicacaoPontoPrincipalError as exc:
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 503,
                    "erro": {
                        "code": "ponto_principal_indisponivel",
                        "message": str(exc),
                    },
                }
            )
        except BatidaIdempotenciaConflitoError as exc:
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 409,
                    "erro": {
                        "code": getattr(exc, "code", "uuid_conflitante"),
                        "message": str(exc),
                        "retryable": getattr(exc, "retryable", False),
                        "fila_status": getattr(exc, "fila_status", ""),
                        "intervencao_requerida": isinstance(
                            exc, BatidaFilaBloqueadaError
                        ),
                    },
                }
            )
        except PermissionError as exc:
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 403,
                    "erro": {
                        "code": "dispositivo_nao_autorizado",
                        "message": str(exc),
                    },
                }
            )
        except ValueError as exc:
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 400,
                    "erro": {"code": "batida_invalida", "message": str(exc)},
                }
            )
        except sqlite3.IntegrityError as exc:
            if "tablet_batidas.uuid_batida" not in str(exc):
                raise
            try:
                batida = _resolver_batida_idempotente(
                    batida_payload,
                    dispositivo,
                    funcionario_id_permitido=funcionario_id_permitido,
                )
            except AplicacaoPontoPrincipalError as receipt_exc:
                resultados.append(
                    {
                        **resultado,
                        "ok": False,
                        "status": 503,
                        "erro": {
                            "code": "ponto_principal_indisponivel",
                            "message": str(receipt_exc),
                        },
                    }
                )
            except BatidaIdempotenciaConflitoError as conflict_exc:
                resultados.append(
                    {
                        **resultado,
                        "ok": False,
                        "status": 409,
                        "erro": {
                            "code": getattr(
                                conflict_exc, "code", "uuid_conflitante"
                            ),
                            "message": str(conflict_exc),
                            "retryable": getattr(conflict_exc, "retryable", False),
                            "fila_status": getattr(conflict_exc, "fila_status", ""),
                            "intervencao_requerida": isinstance(
                                conflict_exc, BatidaFilaBloqueadaError
                            ),
                        },
                    }
                )
            else:
                if not batida:
                    raise
                resultados.append(
                    {**resultado, "ok": True, "status": 200, "batida": batida}
                )
        except sqlite3.OperationalError as exc:
            if not _sqlite_esta_ocupado(exc):
                raise
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 503,
                    "erro": {
                        "code": "persistencia_temporariamente_ocupada",
                        "message": (
                            "Persistencia temporariamente ocupada; "
                            "a batida permanece segura para novo envio."
                        ),
                    },
                }
            )
        except Exception:
            logger.exception(
                "Falha inesperada ao registrar item %s do lote de batidas.",
                indice,
            )
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 500,
                    "erro": {
                        "code": "falha_interna",
                        "message": "Falha interna ao registrar a batida.",
                    },
                }
            )

    total_aceito = sum(1 for item in resultados if item["ok"])
    return {
        "resultados": resultados,
        "total_enviado": len(resultados),
        "total_aceito": total_aceito,
        "total_rejeitado": len(resultados) - total_aceito,
    }


def obter_cursor_eventos_batidas():
    """Retorna o cursor persistente atual, sem estado local do worker."""
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        row = conn.execute(
            "SELECT COALESCE(MAX(id), 0) AS id FROM tablet_batidas"
        ).fetchone()
    return int(str(row["id"] or 0))


def listar_eventos_batidas_desde(cursor: int | str | None=0, limit: int | str | None=50) -> list[Record]:
    """Leitura incremental minima usada pelo canal SSE administrativo."""
    init_tablet_piloto_db()
    cursor = max(0, int(str(cursor or 0)))
    limit = max(1, min(int(str(limit or 50)), 100))
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, uuid_batida, dispositivo_id, data_hora_servidor,
                   status_sync, status_revisao, status_aplicacao
            FROM tablet_batidas
            WHERE id > ?
            ORDER BY id
            LIMIT ?
            """,
            (cursor, limit),
        ).fetchall()
    return [_required_row_dict(row) for row in rows]


def obter_recibo_batida(
    payload: Mapping[str, object] | None,
    *,
    funcionario_id_permitido: object=None,
    exigir_modo_kiosk: object=False,
):
    """Confirma que uma UUID pertence ao dispositivo e chegou ao ponto oficial."""
    init_tablet_piloto_db()
    payload = payload or {}
    identificador = str(payload.get("identificador_unico") or "").strip()
    chave = str(payload.get("chave") or "").strip()
    uuid_batida = str(payload.get("uuid_batida") or "").strip()
    if not identificador or not chave:
        raise ValueError("Dispositivo nao informado.")
    if not uuid_batida:
        raise ValueError("UUID da batida e obrigatorio.")
    dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    if not dispositivo:
        raise PermissionError("Dispositivo nao autorizado.")
    _validar_autoridade_dispositivo(
        dispositivo,
        exigir_modo_kiosk=exigir_modo_kiosk,
    )
    if funcionario_id_permitido is not None:
        funcionario_id_permitido = int(str(funcionario_id_permitido))
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM tablet_batidas
            WHERE uuid_batida=? AND dispositivo_id=?
              AND (? IS NULL OR funcionario_id_sistema=?)
            """,
            (
                uuid_batida,
                int(str(dispositivo["id"])),
                funcionario_id_permitido,
                funcionario_id_permitido,
            ),
        ).fetchone()
    if not row:
        return None
    item = _required_tablet_batida_row_dict(row)
    if _batida_pode_aplicar_principal(item, dispositivo):
        item = _sincronizar_batida_facial_principal(
            item,
            usuario=(
                "sistema:portal_recibo"
                if str(item.get("origem") or "") == "portal"
                else "sistema:kiosque_recibo"
            ),
        )
    return _exigir_recibo_oficial_portal(item)


def registrar_diagnosticos_dispositivo(payload: Mapping[str, object] | None) -> Record:
    init_tablet_piloto_db()
    payload = payload or {}
    identificador = str(payload.get("identificador_unico") or "").strip()
    chave = str(payload.get("chave") or "").strip()
    if not identificador or not chave:
        raise ValueError("Dispositivo nao informado.")
    dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    if not dispositivo:
        raise PermissionError("Dispositivo nao autorizado.")
    eventos_value: object = payload.get("eventos") or []
    if not isinstance(eventos_value, list):
        raise ValueError("Lista de diagnosticos invalida.")
    eventos_items = cast(list[object], eventos_value)
    if len(eventos_items) > 100:
        raise ValueError("Envie no maximo 100 diagnosticos por lote.")

    aceitos: list[str] = []
    with get_tablet_conn() as conn:
        protected_diagnostics = _tablet_protected_column(
            conn, "tablet_diagnosticos", "detalhes_criptografados"
        )
        for raw_value in eventos_items:
            if not isinstance(raw_value, Mapping):
                continue
            raw = _mapping_or_empty(cast(object, raw_value))
            evento_id = str(raw.get("evento_id") or "").strip()[:100]
            evento = str(raw.get("evento") or "").strip()[:100]
            if not evento_id or not evento:
                continue
            detalhes_raw = raw.get("detalhes")
            detalhes = _mapping_or_empty(detalhes_raw)
            if not detalhes:
                detalhes = {"mensagem": str(detalhes_raw or "")[:1000]}
            detalhes.pop("chave", None)
            detalhes.pop("foto_data_url", None)
            detalhes.pop("foto_movimento_data_url", None)
            detalhes.pop("offline_pacote", None)
            detalhes = redact_log_details(detalhes)
            base_values = (
                int(str(dispositivo["id"])),
                evento_id,
                str(raw.get("app_versao") or "")[:60],
                str(raw.get("nivel") or "info")[:20],
                evento,
                str(raw.get("uuid_batida") or "")[:100],
                (
                    max(0, int(str(raw["fila_pendente"])))
                    if raw.get("fila_pendente") not in (None, "")
                    else None
                ),
                str(raw.get("modo_conexao") or "")[:30],
                str(raw.get("criado_em") or "")[:60],
            )
            if protected_diagnostics:
                token = encrypt_tablet_json(
                    detalhes,
                    table="tablet_diagnosticos",
                    record=f"{dispositivo['id']}:{evento_id}",
                    field="detalhes",
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO tablet_diagnosticos (
                        dispositivo_id, evento_id, app_versao, nivel, evento,
                        detalhes_json, detalhes_criptografados, uuid_batida,
                        fila_pendente, modo_conexao, criado_dispositivo_em
                    ) VALUES (?, ?, ?, ?, ?, '{}', ?, ?, ?, ?, ?)
                    """,
                    (*base_values[:5], token, *base_values[5:]),
                )
            else:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO tablet_diagnosticos (
                        dispositivo_id, evento_id, app_versao, nivel, evento,
                        detalhes_json, uuid_batida, fila_pendente, modo_conexao,
                        criado_dispositivo_em
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*base_values[:5], json.dumps(detalhes, ensure_ascii=True)[:8000], *base_values[5:]),
                )
            aceitos.append(evento_id)
        conn.execute(
            "UPDATE tablet_dispositivos SET ultimo_sync_em=? WHERE id=?",
            (_now_iso(), int(str(dispositivo["id"]))),
        )
    return {"evento_ids": aceitos, "total_aceito": len(aceitos)}


def listar_diagnosticos_dispositivo(limit: int | str | None=100) -> list[Record]:
    init_tablet_piloto_db()
    limit = max(1, min(int(str(limit or 100)), 500))
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT l.*, d.nome AS dispositivo_nome,
                   d.identificador_unico
            FROM tablet_diagnosticos l
            JOIN tablet_dispositivos d ON d.id=l.dispositivo_id
            ORDER BY l.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    itens: list[Record] = []
    for row in rows:
        item = _required_row_dict(row)
        token = str(item.pop("detalhes_criptografados", "") or "")
        if token:
            item["detalhes"] = decrypt_tablet_json(
                token,
                table="tablet_diagnosticos",
                record=f"{item['dispositivo_id']}:{item['evento_id']}",
                field="detalhes",
            )
            item.pop("detalhes_json", None)
        else:
            try:
                item["detalhes"] = json.loads(item.pop("detalhes_json") or "{}")
            except (TypeError, ValueError):
                item["detalhes"] = {}
                item.pop("detalhes_json", None)
        itens.append(item)
    return itens


def reconhecer_rosto_piloto(payload: Mapping[str, object] | None) -> Record:
    init_tablet_piloto_db()
    payload = payload or {}
    identificador = str(payload.get("identificador_unico") or "").strip()
    chave = str(payload.get("chave") or "").strip()
    funcionario_id_informado = payload.get("funcionario_id_sistema")
    uuid_batida = str(payload.get("uuid_batida") or "").strip()
    data_hora_local = str(payload.get("data_hora_local") or "").strip()
    if not identificador or not chave:
        raise ValueError("Dispositivo nao informado.")
    dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    if not dispositivo:
        raise PermissionError("Dispositivo nao autorizado.")

    try:
        _ext, _mime, foto_data = _decode_data_url_image(
            payload.get("foto_data_url") or payload.get("foto_frontal_data_url") or ""
        )
    except ValueError:
        comparacao: Record = {
            "aprovado": False,
            "confianca": 0.0,
            "motivo": "foto_invalida",
            "funcionario_id_sistema": None,
        }
    else:
        candidatos = _candidatos_reconhecimento()
        if funcionario_id_informado not in (None, ""):
            funcionario_id_informado = int(str(funcionario_id_informado))
            candidatos = [
                item
                for item in candidatos
                if int(str(item.get("funcionario_id_sistema") or 0))
                == funcionario_id_informado
            ]
        referencias: list[Record] = []
        for candidato in candidatos:
            candidato_id = int(str(candidato["funcionario_id_sistema"]))
            embedding_payload = {}
            if (
                candidato.get("tem_biometria")
                and candidato.get("versao_modelo") == "sface-2021dec-v1"
            ):
                embedding_payload = decrypt_json(
                    candidato.get("embedding_criptografado") or "",
                    default={},
                )
            embedding = embedding_payload.get("valores")
            if isinstance(embedding, list) and embedding:
                embedding_values = [
                    float(str(value)) for value in cast(list[object], embedding)
                ]
                referencias.append(
                    {
                        "funcionario_id_sistema": candidato_id,
                        "embedding": embedding_values,
                    }
                )
                continue
            foto = None
            if candidato.get("tem_biometria"):
                foto = ler_foto_biometria(candidato_id)
            if not foto and candidato.get("tem_foto_oficial"):
                foto = ler_foto_funcionario(candidato_id)
            foto_bytes = foto.get("data") if foto else None
            if isinstance(foto_bytes, bytes):
                referencias.append(
                    {
                        "funcionario_id_sistema": candidato_id,
                        "foto_data": foto_bytes,
                    }
                )
        comparacao = comparar_rosto(foto_data, referencias)

    aprovado = bool(comparacao.get("aprovado"))
    funcionario_id = (
        int(str(comparacao["funcionario_id_sistema"]))
        if aprovado and comparacao.get("funcionario_id_sistema")
        else None
    )
    funcionario = _funcionario_terminal(funcionario_id) if funcionario_id else None
    if aprovado and not funcionario:
        aprovado = False
        funcionario_id = None
        comparacao = {
            **comparacao,
            "aprovado": False,
            "motivo": "funcionario_nao_autorizado",
            "confianca": 0.0,
        }

    reconhecimento_token = ""
    janela_reconhecimento = "sem_batida"
    if aprovado:
        if uuid_batida:
            horario = _parse_iso(data_hora_local)
            idade = (
                (datetime.now() - horario).total_seconds() if horario else None
            )
            if idade is None:
                janela_reconhecimento = "invalida"
            elif idade < -RECONHECIMENTO_TOKEN_MAX_AGE_SECONDS:
                janela_reconhecimento = "futura"
            elif idade <= RECONHECIMENTO_TOKEN_MAX_AGE_SECONDS:
                janela_reconhecimento = "imediata"
            elif idade <= RECONHECIMENTO_TOKEN_JANELA_TARDIA_SECONDS:
                janela_reconhecimento = "tardia"
            else:
                janela_reconhecimento = "expirada"
            if janela_reconhecimento in {"imediata", "tardia"}:
                reconhecimento_token = _emitir_token_reconhecimento(
                    identificador,
                    funcionario_id,
                    uuid_batida=uuid_batida,
                    data_hora_local=data_hora_local,
                    permitir_janela_tardia=janela_reconhecimento == "tardia",
                )
        else:
            # Compatibilidade com clientes anteriores que reconhecem sem
            # vincular a captura a uma batida (token estritamente de 2 min).
            janela_reconhecimento = "sem_vinculo"
            reconhecimento_token = _emitir_token_reconhecimento(
                identificador,
                funcionario_id,
            )

    resultado = {
        "aprovado": aprovado,
        "status": "aprovado" if aprovado else "nao_reconhecido",
        "confianca": float(str(comparacao.get("confianca") or 0.0)),
        "motivo": comparacao.get("motivo") or "nao_reconhecido",
        "funcionario_id_sistema": funcionario_id,
        "funcionario": funcionario if aprovado else None,
        "reconhecimento_token": reconhecimento_token,
        "janela_reconhecimento": janela_reconhecimento,
        "reconhecimento_tardio": janela_reconhecimento == "tardia",
        "uuid_batida": uuid_batida,
        "data_hora_local": data_hora_local,
        "servidor_hora": _now_iso(),
    }
    with get_tablet_conn() as conn:
        _log_auditoria(
            conn,
            "reconhecimento",
            funcionario_id or "auto",
            "validar_online",
            {
                "identificador_unico": identificador,
                "status": resultado["status"],
                "confianca": resultado["confianca"],
                "motivo": resultado["motivo"],
                "janela_reconhecimento": resultado["janela_reconhecimento"],
            },
        )
    return resultado


def listar_batidas(
    limit: int | str | None = 100,
    dias: int | str | None = None,
    *,
    data: str | None = None,
    funcionario_id: int | str | None = None,
) -> list[Record]:
    """Lista batidas com filtro opcional por dia exato e/ou funcionario.

    `data` (AAAA-MM-DD) tem precedencia sobre a janela relativa `dias`, para
    que a tela de consulta possa fixar um unico dia sem combinacoes ambiguas.
    Uma data invalida levanta ValueError antes de qualquer consulta, permitindo
    que a fronteira HTTP responda 400 sem tocar no banco. Identificadores de
    funcionario nao positivos sao ignorados (nao viram condicao impossivel).
    """
    init_tablet_piloto_db()
    limpar_fotos_evidencia_expiradas()
    limit = max(1, min(int(str(limit or 100)), 500))
    condicoes: list[str] = []
    params: list[object] = []
    if data not in (None, ""):
        dia = date.fromisoformat(str(data))
        condicoes.append("substr(b.data_hora_local, 1, 10) = ?")
        params.append(dia.isoformat())
    elif dias not in (None, ""):
        janela = max(1, min(int(str(dias)), 365))
        corte = (datetime.now().date() - timedelta(days=janela - 1)).isoformat()
        condicoes.append("b.data_hora_local >= ?")
        params.append(corte)
    titular = None
    if funcionario_id not in (None, ""):
        try:
            titular = int(str(funcionario_id))
        except (TypeError, ValueError):
            titular = None
    if titular is not None and titular > 0:
        condicoes.append("b.funcionario_id_sistema = ?")
        params.append(titular)
    filtro = ("WHERE " + " AND ".join(condicoes)) if condicoes else ""
    params.append(limit)
    with get_tablet_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT b.*, f.nome AS funcionario_nome, f.cargo AS funcionario_cargo,
                   d.nome AS dispositivo_nome, d.identificador_unico, d.modo_kiosk
            FROM tablet_batidas b
            LEFT JOIN tablet_funcionarios f
              ON f.funcionario_id_sistema = b.funcionario_id_sistema
            JOIN tablet_dispositivos d
              ON d.id = b.dispositivo_id
            {filtro}
            ORDER BY b.id DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
    return [
        _hydrate_funcionario_identity(_required_tablet_batida_row_dict(row))
        for row in rows
    ]


def listar_divergencias_mapeamento(limit: int | str | None=100) -> list[Record]:
    init_tablet_piloto_db()
    limit = max(1, min(int(str(limit or 100)), 300))
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT b.*, f.nome AS funcionario_nome, f.cargo AS funcionario_cargo,
                   d.nome AS dispositivo_nome, d.identificador_unico, d.modo_kiosk
            FROM tablet_batidas b
            LEFT JOIN tablet_funcionarios f
              ON f.funcionario_id_sistema=b.funcionario_id_sistema
            JOIN tablet_dispositivos d ON d.id=b.dispositivo_id
            WHERE b.mapeamento_status='divergente'
            ORDER BY b.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    result: list[Record] = []
    for row in rows:
        item = _hydrate_funcionario_identity(_required_tablet_batida_row_dict(row))
        parsed = _parse_iso(item.get("data_hora_local"))
        official = None
        if parsed and item.get("funcionario_id_sistema"):
            with get_conn() as conn:
                raw = conn.execute(
                    "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?",
                    (int(str(item["funcionario_id_sistema"])), parsed.date().isoformat()),
                ).fetchone()
            official = decrypt_ponto_row(raw) if raw else {}
        item["campos_oficiais"] = {
            campo: str((official or {}).get(campo) or "") for campo in SLOTS_PONTO
        }
        result.append(item)
    return result


def confirmar_divergencias_historicas(data_limite: object, usuario: object="admin"):
    """Encerra divergencias antigas sem alterar batidas ou registros oficiais."""
    init_tablet_piloto_db()
    limite = datetime.fromisoformat(str(data_limite)).date().isoformat()
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, uuid_batida, funcionario_id_sistema, data_hora_local
            FROM tablet_batidas
            WHERE mapeamento_status='divergente'
              AND substr(data_hora_local, 1, 10) <= ?
            ORDER BY id
            """,
            (limite,),
        ).fetchall()
        for row in rows:
            conn.execute(
                """
                UPDATE tablet_batidas
                SET mapeamento_status='confirmado_historico',
                    mapeamento_observacao='', erro_aplicacao='',
                    status_aplicacao='confirmado_historico'
                WHERE id=?
                """,
                (int(str(row["id"])),),
            )
            _log_auditoria(
                conn,
                "batida",
                row["uuid_batida"],
                "confirmar_divergencia_historica",
                {
                    "batida_id": int(str(row["id"])),
                    "funcionario_id_sistema": row["funcionario_id_sistema"],
                    "data_hora_local": row["data_hora_local"],
                    "data_limite": limite,
                    "criterio": "Pontos anteriores considerados corretos pelo administrador.",
                },
                origem=usuario,
            )
    return len(rows)


def resolver_divergencia_mapeamento(batida_id: int | str | None, campo: object, usuario: object="admin") -> Record | None:
    init_tablet_piloto_db()
    campo = str(campo or "").strip()
    if campo not in SLOTS_PONTO:
        raise ValueError("Selecione um campo oficial válido.")
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT b.*, d.nome AS dispositivo_nome, d.identificador_unico, d.modo_kiosk
            FROM tablet_batidas b
            JOIN tablet_dispositivos d ON d.id=b.dispositivo_id
            WHERE b.id=?
            """,
            (int(str(batida_id)),),
        ).fetchone()
    if not row:
        return None
    batida = _required_tablet_batida_row_dict(row)
    if not batida.get("funcionario_id_sistema"):
        raise ValueError("A batida não possui funcionário identificado.")
    parsed = _parse_iso(batida.get("data_hora_local"))
    if not parsed:
        raise ValueError("A batida possui data/hora inválida.")
    funcionario_id = int(str(batida["funcionario_id_sistema"]))
    iso_date = parsed.date().isoformat()
    mark = parsed.strftime("%H:%M:%S")
    with get_conn() as conn:
        raw = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (funcionario_id, iso_date),
        ).fetchone()
    existing = (decrypt_ponto_row(raw) if raw else None) or {}
    slots = [str(existing.get(slot) or "") for slot in SLOTS_PONTO]
    index = SLOTS_PONTO.index(campo)
    current = slots[index]
    current_seconds = _time_to_seconds(current)
    mark_seconds = _time_to_seconds(mark)
    if current and (
        current_seconds is None
        or mark_seconds is None
        or abs(current_seconds - mark_seconds) > 3 * 60
    ):
        raise ValueError(
            f"{ORIGIN_SLOT_LABELS[campo]} já contém {current[:5]}; escolha outro campo ou corrija o registro oficial."
        )
    slots[index] = current or mark
    status_dia = existing.get("status_dia") or "Trabalho"
    h50, h100, hf = _calcular_saldos_ponto_principal(
        funcionario_id, iso_date, slots, status_dia
    )
    upsert_registro(
        funcionario_id,
        iso_date,
        slots[0],
        slots[1],
        slots[2],
        slots[3],
        slots[4],
        slots[5],
        status_dia=status_dia,
        horas_extras_50=h50,
        horas_extras_100=h100,
        horas_falta=hf,
        observacao=str(existing.get("observacao") or ""),
        usuario=str(usuario),
    )
    origem = "kiosque_fixo" if int(str(batida.get("modo_kiosk") or 0)) else "ponto_movel"
    registrar_origem(
        funcionario_id,
        iso_date,
        campo,
        slots[index],
        origem,
        dispositivo_id=batida.get("dispositivo_id"),
        dispositivo_nome=batida.get("dispositivo_nome")
        or batida.get("identificador_unico")
        or "",
        obra_local=(
            ""
            if origem == "kiosque_fixo"
            else _normalizar_obra_local(batida.get("obra_local"))
        ),
        referencia_externa=str(batida.get("uuid_batida") or ""),
        detalhes={"resolucao_manual": True},
        evento="resolucao_divergencia",
        justificativa="Batida vinculada manualmente ao campo oficial.",
        usuario=str(usuario),
    )
    with get_conn() as conn:
        official = conn.execute(
            "SELECT id FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (funcionario_id, iso_date),
        ).fetchone()
    with get_tablet_conn() as conn:
        conn.execute(
            """
            UPDATE tablet_batidas
            SET registro_ponto_id=?, campo_ponto=?, mapeamento_status='mapeado',
                mapeamento_observacao='', status_aplicacao='aplicado',
                aplicado_principal_em=?, erro_aplicacao=''
            WHERE id=?
            """,
            (int(str(official["id"])), campo, _now_iso(), int(str(batida_id))),
        )
        _log_auditoria(
            conn,
            "batida",
            batida_id,
            "resolver_divergencia_mapeamento",
            {"campo": campo, "data": iso_date, "horario": slots[index]},
            origem=usuario,
        )
        updated = conn.execute(
            "SELECT * FROM tablet_batidas WHERE id=?", (int(str(batida_id)),)
        ).fetchone()
    _agendar_refresh_analytics_ponto_principal(
        "resolucao_divergencia",
        funcionario_id,
        iso_date,
    )
    return _required_row_dict(updated)


def listar_quem_bateu_hoje(limit: int | str | None=200) -> Record:
    """Mapa ao vivo: pessoas únicas que registraram batida hoje (mais recente primeiro)."""
    batidas = listar_batidas(limit=limit, dias=1)
    hoje = datetime.now().date().isoformat()
    por_pessoa: dict[str, Record] = {}
    for item in batidas:
        data_hora = str(
            item.get("data_hora_local") or item.get("data_hora_servidor") or ""
        )
        # Garante recorte do dia corrente mesmo se o filtro de dias for frouxo no SQLite
        if data_hora and not data_hora.startswith(hoje):
            continue
        fid = item.get("funcionario_id_sistema")
        chave = str(fid) if fid not in (None, "") else f"anon:{item.get('id')}"
        atual = por_pessoa.get(chave)
        if not atual:
            por_pessoa[chave] = {
                "funcionario_id_sistema": fid,
                "funcionario_nome": item.get("funcionario_nome") or "Não identificado",
                "funcionario_cargo": item.get("funcionario_cargo") or "",
                "qtd_batidas": 1,
                "horarios_batidas": [data_hora] if data_hora else [],
                "ultima_batida_id": item.get("id"),
                "ultima_data_hora_local": item.get("data_hora_local")
                or item.get("data_hora_servidor"),
                "ultimo_dispositivo": item.get("dispositivo_nome")
                or item.get("identificador_unico")
                or "-",
                "ultimo_validacao_status": item.get("validacao_status"),
                "ultimo_status_revisao": item.get("status_revisao"),
                "ultimo_status_aplicacao": item.get("status_aplicacao"),
                "ultimo_horario_suspeito": int(str(item.get("horario_suspeito") or 0)),
            }
            continue
        atual["qtd_batidas"] = int(str(atual.get("qtd_batidas") or 0)) + 1
        horarios = atual.get("horarios_batidas")
        cast(list[str], horarios).append(data_hora)
        # lista já vem ORDER BY id DESC; primeira ocorrência é a mais recente
    pessoas: list[Record] = list(por_pessoa.values())
    for pessoa in pessoas:
        horarios = pessoa.get("horarios_batidas")
        cast(list[str], horarios).sort(
            key=lambda valor: valor.replace("T", " ")
        )
    pessoas.sort(
        key=lambda p: str(p.get("ultima_data_hora_local") or ""),
        reverse=True,
    )
    return {
        "data": hoje,
        "total_pessoas": len(pessoas),
        "total_batidas": sum(int(str(p.get("qtd_batidas") or 0)) for p in pessoas),
        "pessoas": pessoas,
    }


def excluir_batida(batida_id: int | str | None, origem: object="admin") -> Record | None:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM tablet_batidas
            WHERE id=?
            """,
            (int(str(batida_id)),),
        ).fetchone()
        if not row:
            return None
        item = _required_tablet_batida_row_dict(row)
        if item.get("registro_ponto_id") or str(item.get("status_aplicacao") or "") == "aplicado":
            raise ValueError(
                "Batida aplicada possui evidencia historica protegida e nao pode ser excluida."
            )
        _log_auditoria(
            conn,
            "batida",
            batida_id,
            "excluir",
            {
                "batida_id": int(str(batida_id)),
                "uuid_batida": item.get("uuid_batida") or "",
                "funcionario_id_sistema": item.get("funcionario_id_sistema"),
                "dispositivo_id": item.get("dispositivo_id"),
                "status_aplicacao": item.get("status_aplicacao") or "",
                "status_revisao": item.get("status_revisao") or "",
            },
            origem=origem or "admin",
        )
        conn.execute("DELETE FROM tablet_batidas WHERE id=?", (int(str(batida_id)),))
    return item


def listar_alertas_operacionais_fila(limit: int | str | None=50) -> Record:
    """Lista excecoes de fila que exigem tratamento operacional.

    A consulta agrega o diagnostico controlado enviado pelo quiosque. Ela nao
    devolve UUID, funcionario, dispositivo, fotos, credenciais, payloads nem
    os detalhes tecnicos guardados no diagnostico.
    """
    init_tablet_piloto_db()
    limit = max(1, min(int(str(limit or 50)), 200))
    with get_tablet_conn() as conn:
        total = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM (
                SELECT 1
                FROM tablet_diagnosticos d
                LEFT JOIN tablet_batidas b ON b.uuid_batida=d.uuid_batida
                WHERE d.evento='sincronizacao_batida_bloqueada_para_regularizacao'
                  AND d.uuid_batida <> ''
                  AND COALESCE(b.status_aplicacao, '') <> 'aplicado'
                GROUP BY d.dispositivo_id, d.uuid_batida
            ) alertas
            """
        ).fetchone()["total"]
        rows = conn.execute(
            """
            SELECT
                MAX(d.recebido_em) AS ocorrido_em,
                'pendencia_bloqueada_no_quiosque' AS motivo,
                'Revise a pendencia no quiosque e regularize a marcacao pelo fluxo administrativo.'
                    AS acao_recomendada
            FROM tablet_diagnosticos d
            LEFT JOIN tablet_batidas b ON b.uuid_batida=d.uuid_batida
            WHERE d.evento='sincronizacao_batida_bloqueada_para_regularizacao'
              AND d.uuid_batida <> ''
              AND COALESCE(b.status_aplicacao, '') <> 'aplicado'
            GROUP BY d.dispositivo_id, d.uuid_batida
            ORDER BY ocorrido_em DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return {
        "total": int(str(total or 0)),
        "itens": [_required_row_dict(row) for row in rows],
    }


def atualizar_revisao_batida(batida_id: int | str | None, payload: Mapping[str, object] | None, origem: object="admin") -> Record | None:
    init_tablet_piloto_db()
    status = str((payload or {}).get("status_revisao") or "").strip()
    if status not in {
        "pendente",
        "revisada",
        "rejeitada",
        "aprovada",
        "horario_suspeito",
    }:
        raise ValueError("Status de revisao invalido.")
    motivo = str((payload or {}).get("motivo_rejeicao") or "").strip()
    observacao = str((payload or {}).get("observacao") or "").strip()
    revisado_em = _now_iso()
    revisor = str(origem or "admin").strip() or "admin"
    remover_ponto_oficial = False
    with get_tablet_conn() as conn:
        cur = conn.execute(
            """
            UPDATE tablet_batidas
            SET status_revisao=?, motivo_rejeicao=?, observacao=?,
                revisado_por=?, revisado_em=?, revisao_tipo='manual'
            WHERE id=?
            """,
            (status, motivo, observacao, revisor, revisado_em, int(str(batida_id))),
        )
        if not cur.rowcount:
            return None
        row = conn.execute(
            "SELECT * FROM tablet_batidas WHERE id=?", (int(str(batida_id)),)
        ).fetchone()
        _protect_batida_sensitive(
            conn,
            batida_id,
            updates={
                "motivo_rejeicao": motivo,
                "observacao": observacao,
                "revisado_por": revisor,
            },
        )
        row = conn.execute(
            "SELECT * FROM tablet_batidas WHERE id=?", (int(str(batida_id)),)
        ).fetchone()
        _log_auditoria(
            conn,
            "batida",
            batida_id,
            "atualizar_revisao",
            {
                "status_revisao": status,
                "motivo_rejeicao": motivo,
                "observacao": observacao,
                "revisado_por": revisor,
                "revisado_em": revisado_em,
            },
            origem=revisor,
        )
        if status == "rejeitada" and row and row["registro_ponto_id"]:
            remover_ponto_oficial = True
    item = _required_tablet_batida_row_dict(row)
    if status == "rejeitada" and remover_ponto_oficial and item:
        _delete_registro_ponto_for_batida(item)
        with get_tablet_conn() as conn:
            conn.execute(
                "UPDATE tablet_batidas SET registro_ponto_id=NULL, status_aplicacao='nao_aplicavel', aplicado_principal_em='', erro_aplicacao='' WHERE id=?",
                (int(str(batida_id)),),
            )
            row = conn.execute(
                "SELECT * FROM tablet_batidas WHERE id=?", (int(str(batida_id)),)
            ).fetchone()
        item = _required_tablet_batida_row_dict(row)
    log_acao(
        revisor,
        "REVISAO_PONTO_MOVEL",
        "tablet_batidas",
        registro_id=int(str(batida_id)),
        detalhes={
            "batida_id": int(str(batida_id)),
            "funcionario_id_sistema": item.get("funcionario_id_sistema"),
            "dispositivo_id": item.get("dispositivo_id"),
            "status_revisao": status,
            "motivo_rejeicao": motivo,
            "observacao": observacao,
            "obra_local": item.get("obra_local") or "",
            "revisado_por": revisor,
            "revisado_em": revisado_em,
        },
    )
    if status in {"revisada", "aprovada"} and _batida_pode_aplicar_principal(item):
        item = _sincronizar_batida_facial_principal(item, usuario=revisor)
    return item


def resumo_piloto() -> Record:
    init_tablet_piloto_db()
    hoje = datetime.now().date().isoformat()
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM tablet_dispositivos) AS dispositivos,
                (SELECT COUNT(*) FROM tablet_dispositivos WHERE status='ativo') AS dispositivos_ativos,
                (SELECT COUNT(*) FROM tablet_funcionarios WHERE autorizado_piloto=1) AS funcionarios,
                (SELECT COUNT(*) FROM tablet_biometrias WHERE status='ativo') AS biometrias,
                (SELECT COUNT(*) FROM tablet_batidas) AS batidas,
                (SELECT COUNT(*) FROM tablet_batidas WHERE modo='offline') AS batidas_offline,
                (SELECT COUNT(*) FROM tablet_batidas WHERE horario_suspeito=1) AS horario_suspeito,
                (SELECT COUNT(*) FROM tablet_batidas WHERE status_revisao IN ('pendente', 'horario_suspeito')) AS pendentes_revisao,
                (SELECT COUNT(*) FROM tablet_batidas WHERE mapeamento_status='divergente') AS divergencias_mapeamento,
                (SELECT COUNT(*) FROM tablet_batidas WHERE data_hora_local >= ?) AS batidas_hoje,
                (
                    SELECT COUNT(DISTINCT COALESCE(CAST(funcionario_id_sistema AS TEXT), 'anon-' || CAST(id AS TEXT)))
                    FROM tablet_batidas
                    WHERE data_hora_local >= ?
                ) AS pessoas_hoje
            """,
            (hoje, hoje),
        ).fetchone()
    resumo = _required_row_dict(row)
    dispositivos = listar_dispositivos()
    resumo["apk_atencao"] = sum(
        1
        for item in dispositivos
        if _mapping_or_empty(item.get("apk_status")).get("status") != "atualizado"
    )
    filas_reportadas = [
        _mapping_or_empty(item.get("monitoramento")).get("fila_pendente_reportada")
        for item in dispositivos
        if _mapping_or_empty(item.get("monitoramento")).get(
            "fila_pendente_reportada"
        )
        is not None
    ]
    resumo["monitoramento_sync"] = {
        "dispositivos_com_fila_reportada": sum(
            1 for fila in filas_reportadas if int(str(fila or 0)) > 0
        ),
        "fila_pendente_reportada_total": sum(
            int(str(fila or 0)) for fila in filas_reportadas
        ),
        "dispositivos_sem_relato_de_fila": len(dispositivos) - len(filas_reportadas),
        "falhas_sync_consecutivas_total": sum(
            int(
                str(
                    _mapping_or_empty(item.get("monitoramento")).get(
                        "falhas_sync_consecutivas"
                    )
                    or 0
                )
            )
            for item in dispositivos
        ),
        "apurado_em": _now_iso(),
    }
    alertas_fila = listar_alertas_operacionais_fila()
    resumo["alertas_operacionais"] = {
        "pendencias_bloqueadas": alertas_fila["total"],
        "itens": alertas_fila["itens"],
        "apurado_em": _now_iso(),
    }
    resumo["apks_publicados"] = {
        apk_tipo: _apk_publicado_serializado(apk_tipo)
        for apk_tipo in ("portal", "ponto")
    }
    resumo["motor_facial"] = status_motor_facial()
    return resumo


def _batidas_por_dia(mes: int | str | None, ano: int | str | None) -> dict[tuple[int, str], Record]:
    mes = int(str(mes))
    ano = int(str(ano))
    inicio = f"{ano:04d}-{mes:02d}-01"
    fim = f"{ano + 1:04d}-01-01" if mes == 12 else f"{ano:04d}-{mes + 1:02d}-01"
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT b.*, f.nome AS funcionario_nome, f.cargo AS funcionario_cargo,
                   d.nome AS dispositivo_nome
            FROM tablet_batidas b
            LEFT JOIN tablet_funcionarios f
              ON f.funcionario_id_sistema = b.funcionario_id_sistema
            JOIN tablet_dispositivos d
              ON d.id = b.dispositivo_id
            WHERE b.data_hora_local >= ?
              AND b.data_hora_local < ?
              AND b.status_revisao <> 'rejeitada'
              AND NOT (
                  b.validacao_status IN ('aprovado', 'aprovado_offline')
                  AND b.status_aplicacao IN ('pendente', 'pendente_aprovacao', 'erro')
              )
            ORDER BY b.funcionario_id_sistema, b.data_hora_local
            """,
            (inicio, fim),
        ).fetchall()
    grupos: dict[tuple[int, str], Record] = {}
    for row in rows:
        item = _hydrate_funcionario_identity(_required_tablet_batida_row_dict(row))
        data = _date_part(item.get("data_hora_local"))
        if not data or not item.get("funcionario_id_sistema"):
            continue
        key = (int(str(item["funcionario_id_sistema"])), data)
        grupos.setdefault(
            key,
            {
                "funcionario_id": int(str(item["funcionario_id_sistema"])),
                "funcionario_nome": item.get("funcionario_nome") or "Nao identificado",
                "data": data,
                "batidas": [],
            },
        )
        cast(list[Record], grupos[key]["batidas"]).append(item)
    return grupos


def _registros_oficiais(keys: Iterable[tuple[int, str]]) -> dict[tuple[int, str], Record]:
    if not keys:
        return {}
    por_funcionario: dict[int, list[str]] = {}
    for funcionario_id, data in keys:
        por_funcionario.setdefault(funcionario_id, []).append(data)
    result: dict[tuple[int, str], Record] = {}
    with get_conn() as conn:
        for funcionario_id, datas in por_funcionario.items():
            placeholders = ",".join("?" for _ in datas)
            rows = conn.execute(
                f"""
                SELECT *
                FROM registros_ponto
                WHERE funcionario_id=?
                  AND data IN ({placeholders})
                """,
                [funcionario_id, *datas],
            ).fetchall()
            for row in rows:
                item = decrypt_ponto_row(row)
                if item is None:
                    continue
                result[(int(str(item["funcionario_id"])), item["data"])] = item
    return result


def comparar_com_ponto_oficial(mes: int | str | None=None, ano: int | str | None=None) -> Record:
    mes, ano = _valid_month_year(mes, ano)
    init_tablet_piloto_db()
    grupos = _batidas_por_dia(mes, ano)
    oficiais = _registros_oficiais(grupos.keys())
    itens: list[Record] = []
    for key, grupo in sorted(
        grupos.items(), key=lambda item: (item[0][1], item[1]["funcionario_nome"])
    ):
        batidas_grupo = cast(list[Record], grupo["batidas"])
        times: list[str] = sorted(
            filter(
                None, (_time_part(b.get("data_hora_local")) for b in batidas_grupo)
            )
        )
        sugerido = _slots_from_times(times)
        oficial = oficiais.get(key)
        oficial_slots = {
            slot: (oficial or {}).get(slot, "") or "" for slot in SLOTS_PONTO
        }
        conflitos: list[Record] = []
        preenchimentos: list[Record] = []
        iguais: list[str] = []
        for slot in SLOTS_PONTO:
            if (
                sugerido[slot]
                and oficial_slots[slot]
                and sugerido[slot][:5] != oficial_slots[slot][:5]
            ):
                conflitos.append(
                    {
                        "campo": slot,
                        "campo_label": _slot_label(slot),
                        "oficial": oficial_slots[slot],
                        "piloto": sugerido[slot],
                    }
                )
            elif sugerido[slot] and not oficial_slots[slot]:
                preenchimentos.append(
                    {
                        "campo": slot,
                        "campo_label": _slot_label(slot),
                        "piloto": sugerido[slot],
                    }
                )
            elif sugerido[slot] and oficial_slots[slot]:
                iguais.append(slot)
        status = "sem_registro_oficial" if not oficial else "compativel"
        if conflitos:
            status = "conflito"
        elif preenchimentos and oficial:
            status = "oficial_incompleto"
        elif not preenchimentos and not conflitos and iguais:
            status = "igual"
        itens.append(
            {
                "funcionario_id": grupo["funcionario_id"],
                "funcionario_nome": grupo["funcionario_nome"],
                "data": grupo["data"],
                "status": status,
                "batidas_piloto": times,
                "sugerido": sugerido,
                "oficial": oficial_slots,
                "tem_registro_oficial": bool(oficial),
                "conflitos": conflitos,
                "preenchimentos": preenchimentos,
                "batidas_suspeitas": sum(
                    1
                    for b in batidas_grupo
                    if int(str(b.get("horario_suspeito") or 0)) == 1
                ),
                "batidas_offline": sum(
                    1 for b in batidas_grupo if b.get("modo") == "offline"
                ),
            }
        )
    resumo = {
        "total_dias": len(itens),
        "sem_registro_oficial": sum(
            1 for item in itens if item["status"] == "sem_registro_oficial"
        ),
        "oficial_incompleto": sum(
            1 for item in itens if item["status"] == "oficial_incompleto"
        ),
        "conflitos": sum(1 for item in itens if item["status"] == "conflito"),
        "iguais": sum(1 for item in itens if item["status"] == "igual"),
        "horario_suspeito": sum(item["batidas_suspeitas"] for item in itens),
        "batidas_offline": sum(item["batidas_offline"] for item in itens),
    }
    return {"mes": mes, "ano": ano, "resumo": resumo, "itens": itens}


def simular_mescla_piloto(mes: int | str | None=None, ano: int | str | None=None) -> Record:
    comparacao = comparar_com_ponto_oficial(mes, ano)
    acoes: list[Record] = []
    bloqueios: list[Record] = []
    for item in cast(list[Record], comparacao["itens"]):
        if item["conflitos"]:
            bloqueios.append(
                {
                    "funcionario_id": item["funcionario_id"],
                    "funcionario_nome": item["funcionario_nome"],
                    "data": item["data"],
                    "motivo": "Registro oficial ja possui horario diferente. Simulacao nao sobrescreve.",
                    "conflitos": item["conflitos"],
                }
            )
        for campo in cast(list[Record], item["preenchimentos"]):
            acoes.append(
                {
                    "funcionario_id": item["funcionario_id"],
                    "funcionario_nome": item["funcionario_nome"],
                    "data": item["data"],
                    "campo": campo["campo"],
                    "campo_label": campo["campo_label"],
                    "valor": campo["piloto"],
                    "acao": (
                        "criaria_registro"
                        if not item["tem_registro_oficial"]
                        else "preencheria_campo_vazio"
                    ),
                }
            )
    return {
        "mes": comparacao["mes"],
        "ano": comparacao["ano"],
        "resumo": {
            "acoes_seguras": len(acoes),
            "bloqueios_sobrescrita": len(bloqueios),
            "escrita_oficial_habilitada": False,
        },
        "acoes": acoes,
        "bloqueios": bloqueios,
        "observacao": "Simulacao apenas. Nenhum registro oficial foi criado ou alterado.",
    }


def aplicar_mescla_controlada_piloto(payload: Mapping[str, object] | None=None):
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        config = conn.execute("""
            SELECT valor
            FROM tablet_configuracoes
            WHERE chave='aplicacao_producao_habilitada'
            """).fetchone()
        _log_auditoria(
            conn,
            "mescla",
            "producao",
            "tentativa_bloqueada",
            {"motivo": "aplicacao_producao_habilitada=0"},
        )
    if not config or str(config["valor"]) != "1":
        raise PermissionError(
            "Aplicacao no ponto oficial esta desativada no piloto. "
            "Use apenas a simulacao de mescla ate a validacao final."
        )
    raise PermissionError(
        "Aplicacao no ponto oficial ainda nao foi liberada neste ambiente."
    )


def _decode_data_url_image(data_url: object):
    raw = str(data_url or "").strip()
    match = re.match(r"^data:image/(jpeg|jpg|png);base64,(.+)$", raw, re.IGNORECASE)
    if not match:
        raise ValueError("Imagem de cadastro invalida.")
    ext = "jpg" if match.group(1).lower() in {"jpeg", "jpg"} else "png"
    mime = "image/jpeg" if ext == "jpg" else "image/png"
    encoded = match.group(2)
    max_encoded_chars = ((2_500_000 + 2) // 3) * 4
    if len(encoded) > max_encoded_chars:
        raise ValueError("Imagem de cadastro vazia ou muito grande.")
    try:
        data = base64.b64decode(encoded, validate=True)
    except Exception as exc:
        raise ValueError("Imagem de cadastro invalida.") from exc
    if not data or len(data) > 2_500_000:
        raise ValueError("Imagem de cadastro vazia ou muito grande.")
    try:
        validate_face_image_bytes(data)
    except ValueError as exc:
        raise ValueError("Imagem de cadastro invalida ou muito grande.") from exc
    return ext, mime, data


def cadastrar_biometria_facial(
    funcionario_id: int | str | None,
    foto_data_url: object,
    foto_movimento_data_url: object=None,
    prova_vida_acao: object=None,
    origem: object="admin",
) -> Record:
    init_tablet_piloto_db()
    funcionario_id = int(str(funcionario_id))
    if not funcionario_autorizado_piloto(funcionario_id):
        raise ValueError("Funcionario nao autorizado no piloto.")

    ext, mime, data = _decode_data_url_image(foto_data_url)
    # Mantem os parametros legados da API para compatibilidade, mas o cadastro
    # facial do quiosque utiliza somente a foto frontal.
    _ = foto_movimento_data_url, prova_vida_acao
    prova_vida = _prova_vida_desativada()
    try:
        embedding_sface = validar_foto_cadastro(data)
    except MotorFacialIndisponivel as exc:
        raise ValueError(str(exc)) from exc
    foto_oficial = salvar_foto_funcionario(funcionario_id, str(foto_data_url))
    BIOMETRIA_DIR.mkdir(parents=True, exist_ok=True)
    digest = _sha256(data.hex())
    filename = f"funcionario_{funcionario_id}_{digest[:12]}.{ext}.enc"
    filepath = BIOMETRIA_DIR / filename
    foto_criptografada = encrypt_json(
        {
            "mime": mime,
            "ext": ext,
            "data_b64": base64.b64encode(data).decode("ascii"),
        }
    )
    if not isinstance(foto_criptografada, str):
        raise RuntimeError("Nao foi possivel cifrar a foto biometrica.")
    filepath.write_text(foto_criptografada, encoding="utf-8")
    rel_path = filepath.resolve().relative_to(BIOMETRIA_DIR.resolve()).as_posix()
    embedding_criptografado = encrypt_json(
        {
            "modelo": "sface-2021dec-v1",
            "valores": embedding_sface,
        }
    )

    with get_tablet_conn() as conn:
        conn.execute(
            """
            INSERT INTO tablet_biometrias (
                funcionario_id_sistema, versao_modelo, foto_cadastro_path,
                foto_cadastro_hash, embedding_criptografado,
                prova_vida_status, prova_vida_motivo, prova_vida_acao,
                prova_vida_confianca, prova_vida_movimento, status,
                origem_cadastro, atualizado_em, excluido_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ativo', ?, ?, '')
            ON CONFLICT(funcionario_id_sistema) DO UPDATE SET
                versao_modelo=excluded.versao_modelo,
                foto_cadastro_path=excluded.foto_cadastro_path,
                foto_cadastro_hash=excluded.foto_cadastro_hash,
                embedding_criptografado=excluded.embedding_criptografado,
                prova_vida_status=excluded.prova_vida_status,
                prova_vida_motivo=excluded.prova_vida_motivo,
                prova_vida_acao=excluded.prova_vida_acao,
                prova_vida_confianca=excluded.prova_vida_confianca,
                prova_vida_movimento=excluded.prova_vida_movimento,
                status='ativo',
                origem_cadastro=excluded.origem_cadastro,
                atualizado_em=excluded.atualizado_em,
                excluido_em=''
            """,
            (
                funcionario_id,
                "sface-2021dec-v1",
                rel_path,
                digest,
                embedding_criptografado,
                prova_vida["status"],
                prova_vida["motivo"],
                prova_vida["acao"],
                prova_vida["confianca"],
                prova_vida["movimento"],
                origem or "admin",
                _now_iso(),
            ),
        )
        row = conn.execute(
            """
            SELECT id, funcionario_id_sistema, versao_modelo, foto_cadastro_hash,
                   prova_vida_status, prova_vida_motivo, prova_vida_acao,
                   prova_vida_confianca, prova_vida_movimento,
                   status, origem_cadastro, criado_em, atualizado_em
            FROM tablet_biometrias
            WHERE funcionario_id_sistema=?
            """,
            (funcionario_id,),
        ).fetchone()
        _log_auditoria(
            conn,
            "biometria",
            funcionario_id,
            "cadastrar_ou_atualizar",
            {
                "foto_hash": digest,
                "versao_modelo": "sface-2021dec-v1",
                "foto_oficial_url": foto_oficial["foto_url"],
                "prova_vida_status": prova_vida["status"],
                "prova_vida_motivo": prova_vida["motivo"],
                "prova_vida_acao": prova_vida["acao"],
            },
            origem=origem or "admin",
        )
    item = _required_row_dict(row)
    item["foto_url"] = f"/api/tablet-piloto/funcionarios/{funcionario_id}/foto"
    return item


def sincronizar_biometria_com_foto_funcionario(
    funcionario_id: int | str | None,
    foto_data_url: object | None = None,
) -> bool:
    """Cria/atualiza a referencia SFace a partir da unica foto de cadastro.

    E um no-op para funcionarios sem autorizacao ativa. Quando chamado apos
    uma autorizacao, usa a foto oficial ja armazenada se nao recebeu o conteudo
    original do formulario.
    """
    fid = int(str(funcionario_id))
    if not funcionario_autorizado_piloto(fid):
        return False

    data_url = str(foto_data_url or "").strip()
    if not data_url:
        foto = ler_foto_funcionario(fid)
        if not foto or not isinstance(foto.get("data"), bytes):
            return False
        mime = str(foto.get("mimetype") or "image/jpeg").lower()
        if mime not in {"image/jpeg", "image/png"}:
            raise ValueError("Formato da foto facial nao suportado.")
        encoded_photo = base64.b64encode(cast(bytes, foto["data"])).decode("ascii")
        data_url = f"data:{mime};base64,{encoded_photo}"

    cadastrar_biometria_facial(fid, data_url, origem="foto_cadastro_funcionario")
    return True


def listar_biometrias() -> list[Record]:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        rows = conn.execute("""
            SELECT b.id, b.funcionario_id_sistema, f.nome, f.cargo,
                   b.versao_modelo, b.status, b.origem_cadastro,
                   b.prova_vida_status, b.prova_vida_motivo, b.prova_vida_acao,
                   b.prova_vida_confianca, b.prova_vida_movimento,
                   b.criado_em, b.atualizado_em
            FROM tablet_biometrias b
            JOIN tablet_funcionarios f
              ON f.funcionario_id_sistema = b.funcionario_id_sistema
            ORDER BY f.nome
            """).fetchall()
    items: list[Record] = []
    for row in rows:
        item = _hydrate_funcionario_identity(_required_row_dict(row))
        if str(item.get("status") or "").lower() != "ativo":
            item["foto_url"] = ""
            items.append(item)
            continue
        item["foto_url"] = (
            f"/api/tablet-piloto/biometrias/{item['funcionario_id_sistema']}/foto"
        )
        items.append(item)
    items.sort(key=lambda item: str(item.get("nome") or "").casefold())
    return items


def migrar_fotos_biometricas_para_cadastro_principal() -> dict[str, int]:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        rows = conn.execute("""
            SELECT funcionario_id_sistema
            FROM tablet_biometrias
            WHERE status='ativo'
            ORDER BY funcionario_id_sistema
            """).fetchall()
    result = {"migradas": 0, "ja_existentes": 0, "sem_arquivo": 0}
    for row in rows:
        funcionario_id = int(str(row["funcionario_id_sistema"]))
        if obter_foto_funcionario_meta(funcionario_id).get("tem_foto"):
            result["ja_existentes"] += 1
            continue
        foto = ler_foto_biometria(funcionario_id)
        if foto is None:
            result["sem_arquivo"] += 1
            continue
        foto_bytes = foto.get("data")
        if not isinstance(foto_bytes, bytes):
            result["sem_arquivo"] += 1
            continue
        data_url = (
            f"data:{foto.get('mimetype') or 'image/jpeg'};base64,"
            + base64.b64encode(foto_bytes).decode("ascii")
        )
        salvar_foto_funcionario(funcionario_id, data_url)
        result["migradas"] += 1
    return result


def caminho_foto_biometria(funcionario_id: int | str | None) -> Path | None:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT foto_cadastro_path
            FROM tablet_biometrias
            WHERE funcionario_id_sistema=? AND status='ativo'
            """,
            (int(str(funcionario_id)),),
        ).fetchone()
    if not row or not row["foto_cadastro_path"]:
        return None
    path = paths.resolve_stored_path(
        row["foto_cadastro_path"],
        root=BIOMETRIA_DIR,
        legacy_root=BASE_DIR,
    )
    if path is None:
        return None
    return path if path.exists() else None


def ler_foto_biometria(
    funcionario_id: int | str | None,
) -> FotoData | None:
    path = caminho_foto_biometria(funcionario_id)
    if not path:
        return None
    if path.suffix.lower() == ".enc":
        payload = decrypt_json(path.read_text(encoding="utf-8"), default={})
        try:
            data = base64.b64decode(
                str(payload.get("data_b64") or ""),
                validate=True,
            )
        except Exception:
            return None
        return {
            "data": data,
            "mimetype": str(payload.get("mime") or "image/jpeg"),
            "download_name": path.stem,
        }
    raw = path.read_bytes()
    suffix = path.suffix.lower()
    mimetype = "image/png" if suffix == ".png" else "image/jpeg"
    return {"data": raw, "mimetype": mimetype, "download_name": path.name}


def obter_referencias_biometria_funcionario(funcionario_id: int | str | None) -> list[Record]:
    """
    Referencias faciais ativas de um unico funcionario (para ciencia digital).

    Prefere embedding SFace criptografado; se ausente, usa a foto de cadastro.
    """
    init_tablet_piloto_db()
    fid = int(str(funcionario_id))
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT embedding_criptografado, foto_cadastro_path, status
            FROM tablet_biometrias
            WHERE funcionario_id_sistema=? AND status='ativo'
            LIMIT 1
            """,
            (fid,),
        ).fetchone()
    if not row:
        return []

    referencias: list[Record] = []
    embedding_payload = decrypt_json(row["embedding_criptografado"] or "", default={})
    embedding = embedding_payload.get("valores")
    if isinstance(embedding, list) and embedding:
        embedding_values = [
            float(str(value)) for value in cast(list[object], embedding)
        ]
        referencias.append(
            {
                "funcionario_id_sistema": fid,
                "embedding": embedding_values,
            }
        )
    else:
        foto = ler_foto_biometria(fid)
        foto_bytes = foto.get("data") if foto else None
        if isinstance(foto_bytes, bytes):
            referencias.append(
                {
                    "funcionario_id_sistema": fid,
                    "foto_data": foto_bytes,
                }
            )
    return referencias


_TABLET_SCHEMA_PREFIXES = {"": "", "tablet_store": "tablet_store."}


def _table_prefix(tablet_schema: str) -> str:
    """Prefixo SQL a partir de uma lista fechada de schemas anexados.

    Nunca interpolar ``tablet_schema`` diretamente: se um dia o valor vier de
    fora, a lista fechada recusa qualquer schema não previsto.
    """
    try:
        return _TABLET_SCHEMA_PREFIXES[tablet_schema]
    except KeyError:
        raise ValueError(
            f"schema do tablet desconhecido: {tablet_schema!r}"
        ) from None


def excluir_biometria(funcionario_id: int | str | None):
    from modelos.auditoria_model import audit_key_configured

    if not audit_key_configured():
        raise RuntimeError("Exclusao bloqueada: configure FOLHA_PONTO_AUDIT_KEY.")
    init_tablet_piloto_db()
    fid = int(str(funcionario_id))
    photo_path = None
    quarantine_path = None
    try:
        main_path = Path(get_current_db_path()).resolve()
        biometric_db_path = tablet_db_path().resolve()
        separate_tablet_db = biometric_db_path != main_path
        with get_conn() as conn:
            tablet_schema = ""
            if separate_tablet_db:
                conn.execute(
                    "ATTACH DATABASE ? AS tablet_store", (str(biometric_db_path),)
                )
                tablet_schema = "tablet_store"
            table_prefix = _table_prefix(tablet_schema)
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                f"""
                SELECT id, foto_cadastro_path
                FROM {table_prefix}tablet_biometrias
                WHERE funcionario_id_sistema=?
                """,
                (fid,),
            ).fetchone()
            if not row:
                conn.rollback()
                return False

            raw_path = str(row["foto_cadastro_path"] or "").strip()
            if raw_path:
                photo_path = paths.resolve_stored_path(
                    raw_path,
                    root=BIOMETRIA_DIR,
                    legacy_root=BASE_DIR,
                )
                if photo_path is None:
                    conn.rollback()
                    raise RuntimeError(
                        "Caminho de biometria fora do diretorio permitido."
                    )
                if photo_path.exists():
                    quarantine_path = photo_path.with_name(
                        f".{photo_path.name}.delete-{secrets.token_hex(6)}"
                    )
                    photo_path.replace(quarantine_path)

            now = _now_iso()
            cur = conn.execute(
                f"""
                UPDATE {table_prefix}tablet_biometrias
                SET status='excluido',
                    embedding_criptografado='',
                    foto_cadastro_path='',
                    foto_cadastro_hash='',
                    prova_vida_status='eliminada',
                    prova_vida_motivo='',
                    prova_vida_acao='',
                    prova_vida_confianca=NULL,
                    prova_vida_movimento=NULL,
                    excluido_em=?, atualizado_em=?
                WHERE funcionario_id_sistema=?
                """,
                (now, now, fid),
            )
            if cur.rowcount:
                _log_auditoria(
                    conn,
                    "biometria",
                    fid,
                    "eliminar_dados_sensiveis",
                    detalhes={"arquivo_removido": bool(quarantine_path)},
                    schema=tablet_schema,
                )
                log_acao(
                    get_current_user() or "system",
                    "DELETE_BIOMETRIC_DATA",
                    "tablet_biometrias",
                    registro_id=int(str(row["id"])),
                    detalhes={
                        "funcionario_id": fid,
                        "arquivo_removido": bool(quarantine_path),
                    },
                    conn=conn,
                    raise_on_error=True,
                )
            conn.commit()
    except Exception:
        if quarantine_path and quarantine_path.exists() and photo_path:
            quarantine_path.replace(photo_path)
        raise
    if quarantine_path and quarantine_path.exists():
        if cur.rowcount:
            quarantine_path.unlink()
        else:
            quarantine_path.replace(photo_path)
    return cur.rowcount > 0
