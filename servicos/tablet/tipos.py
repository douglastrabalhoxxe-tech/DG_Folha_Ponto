"""Tipos, erros, constantes e adaptadores usados pelas partes do quiosque."""

import logging
import sqlite3
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Protocol, TypedDict, cast

from modelos import auditoria_model as _auditoria_model
from modelos import funcionarios_model as _funcionarios_model
from modelos import ponto_model as _ponto_model
from nucleo import field_crypto as _field_crypto
from nucleo import paths
from nucleo import ponto_integrity as _ponto_integrity
from servicos import android_apk_service as _android_apk_service
from servicos import kiosk_offline_facial_service as _kiosk_offline_facial_service
from servicos import ponto_import_service as _ponto_import_service
from servicos import ponto_origem_service as _ponto_origem_service
from servicos import ponto_service
from servicos import reconhecimento_facial_service as _reconhecimento_facial_service
from servicos import tablet_piloto_db as _tablet_piloto_db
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
_proximo_slot = cast(
    Callable[[list[str], str], int | None],
    _ponto_import_service._proximo_slot,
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
BASE_DIR = Path(__file__).resolve().parents[2]
BIOMETRIA_DIR = paths.data_path("tablet_biometria")
SLOTS_PONTO = ("entrada1", "saida1", "entrada2", "saida2", "entrada3", "saida3")
BATIDA_MIN_INTERVAL_MINUTES = 3
SAIDA_CEDO_MINUTES = 60
RECONHECIMENTO_TOKEN_MAX_AGE_SECONDS = 120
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
logger = logging.getLogger("servicos.tablet_piloto_service")


class ConfirmarSaidaError(ValueError):
    """Saida pouco depois da entrada: a pessoa precisa confirmar que nao foi engano."""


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
