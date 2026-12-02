"""Log de sincronizacao do tablet piloto (unidade extraida da fachada).

Esta unidade concentra o registro do log de sincronizacao do dispositivo e a
consulta do historico de logs e do historico de APK. A fachada
``servicos.tablet_piloto_service`` permanece como ponto de entrada e
reexporta os mesmos nomes publicos e privados; a implementacao vive aqui.

Os colaboradores que a fachada possui e que a suite monkeypatcha
(``init_tablet_piloto_db``, ``get_tablet_conn``,
``_buscar_dispositivo_autorizado``, ``_log_auditoria``,
``_apk_publicado_info``, ``_apk_status_dispositivo`` e
``_registrar_historico_apk``) sao resolvidos em tempo de chamada por
``_facade()``. Essa ligacao tardia evita ciclo de import entre os modulos e
preserva exatamente o comportamento observavel da fachada original (inclusive
o monkeypatch aplicado nos testes).
"""

import importlib
import sqlite3
from collections.abc import Mapping

from nucleo.tablet_data_crypto import decrypt_tablet_json, encrypt_tablet_json
from servicos.tablet._shared import (
    Record,
    _apk_versao_payload,
    _normalizar_apk_tipo,
    _now_iso,
    _required_row_dict,
    _row_dict,
    _tablet_protected_column,
)

_FACADE_MODULE = "servicos.tablet_piloto_service"


def _facade():
    """Resolve a fachada legada em tempo de chamada (late binding).

    A fachada e dona de colaboradores que a suite monkeypatcha. Resolver por
    chamada mantem o mesmo comportamento observavel e evita que este modulo
    dependa da fachada no momento da importacao (o que criaria ciclo).
    """
    return importlib.import_module(_FACADE_MODULE)


def _sync_log_row_dict(row: object) -> Record | None:
    item = _row_dict(row)
    if not item:
        return None
    token = str(item.pop("detalhes_criptografados", "") or "")
    if token:
        item.update(
            decrypt_tablet_json(
                token,
                table="tablet_sync_log",
                record=item.get("id"),
                field="detalhes",
            )
        )
    return item


def _required_sync_log_row_dict(row: object) -> Record:
    item = _sync_log_row_dict(row)
    if item is None:
        raise ValueError("Log de sincronizacao esperado nao foi encontrado.")
    return item


def _registrar_historico_apk(
    conn: sqlite3.Connection,
    dispositivo: Mapping[str, object] | None,
    apk_tipo: object,
    apk_versao: object,
    origem: object = "sync",
):
    facade = _facade()
    versao_anterior = str((dispositivo or {}).get("apk_versao") or "").strip()
    tipo_anterior = str((dispositivo or {}).get("apk_tipo") or "").strip().lower()
    if versao_anterior == apk_versao and (tipo_anterior or apk_tipo) == apk_tipo:
        return

    publicado = facade._apk_publicado_info(apk_tipo)
    status = facade._apk_status_dispositivo(apk_tipo, apk_versao)
    conn.execute(
        """
        INSERT INTO tablet_apk_historico (
            dispositivo_id, apk_tipo, versao_anterior, versao_nova,
            versao_publicada, sha256_publicado, responsavel, status, origem
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(str((dispositivo or {}).get("id") or 0)) or None,
            apk_tipo,
            versao_anterior,
            apk_versao,
            publicado.get("version") or "",
            publicado.get("sha256") or "",
            publicado.get("responsavel") or "",
            status["status"],
            origem or "sync",
        ),
    )


def registrar_sync(payload: Mapping[str, object] | None, ip_origem: object = "") -> Record:
    facade = _facade()
    facade.init_tablet_piloto_db()
    payload = payload or {}
    identificador = str(payload.get("identificador_unico") or "").strip()
    chave = str(payload.get("chave") or "").strip()
    dispositivo = facade._buscar_dispositivo_autorizado(identificador, chave)
    if not dispositivo:
        raise PermissionError("Dispositivo nao autorizado.")

    fim = _now_iso()
    apk_versao = _apk_versao_payload(payload)
    apk_tipo = _normalizar_apk_tipo(
        payload.get("apk_tipo") or payload.get("app_type") or payload.get("tipo_apk")
    )
    with facade.get_tablet_conn() as conn:
        conn.execute(
            """
            INSERT INTO tablet_sync_log (
                dispositivo_id, fim_em, total_enviado, total_aceito,
                total_rejeitado, erro, ip_origem
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(str(dispositivo["id"])),
                fim,
                int(str(payload.get("total_enviado") or 0)),
                int(str(payload.get("total_aceito") or 0)),
                int(str(payload.get("total_rejeitado") or 0)),
                str(payload.get("erro") or ""),
                ip_origem or "",
            ),
        )
        if apk_versao:
            conn.execute(
                """
                UPDATE tablet_dispositivos
                SET ultimo_sync_em=?,
                    apk_tipo=?,
                    apk_versao=?,
                    apk_atualizado_em=?
                WHERE id=?
                """,
                (fim, apk_tipo, apk_versao, fim, int(str(dispositivo["id"]))),
            )
        else:
            conn.execute(
                """
                UPDATE tablet_dispositivos
                SET ultimo_sync_em=?
                WHERE id=?
                """,
                (fim, int(str(dispositivo["id"]))),
            )
        row = conn.execute("""
            SELECT *
            FROM tablet_sync_log
            WHERE id=last_insert_rowid()
            """).fetchone()
        if row and _tablet_protected_column(
            conn, "tablet_sync_log", "detalhes_criptografados"
        ):
            sync_details = {
                "erro": str(payload.get("erro") or ""),
                "ip_origem": str(ip_origem or ""),
            }
            token = encrypt_tablet_json(
                sync_details,
                table="tablet_sync_log",
                record=row["id"],
                field="detalhes",
            )
            conn.execute(
                """
                UPDATE tablet_sync_log
                SET detalhes_criptografados=?, tem_erro=?, erro='', ip_origem=''
                WHERE id=?
                """,
                (token, int(bool(sync_details["erro"])), int(str(row["id"]))),
            )
            row = conn.execute(
                "SELECT * FROM tablet_sync_log WHERE id=?",
                (int(str(row["id"])),),
            ).fetchone()
        facade._log_auditoria(
            conn,
            "sync",
            row["id"] if row else "",
            "registrar",
            {
                "identificador_unico": identificador,
                "total_enviado": int(str(payload.get("total_enviado") or 0)),
                "total_aceito": int(str(payload.get("total_aceito") or 0)),
                "total_rejeitado": int(str(payload.get("total_rejeitado") or 0)),
                "apk_tipo": apk_tipo,
                "apk_versao": apk_versao,
            },
        )
        if apk_versao:
            facade._registrar_historico_apk(
                conn,
                dispositivo,
                apk_tipo,
                apk_versao,
                origem=str(payload.get("origem") or "sync"),
            )
    return _required_sync_log_row_dict(row)


def listar_sync_logs(limit: int | str | None = 50) -> list[Record]:
    facade = _facade()
    facade.init_tablet_piloto_db()
    limit = max(1, min(int(str(limit or 50)), 200))
    with facade.get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT s.*, d.nome AS dispositivo_nome, d.identificador_unico
            FROM tablet_sync_log s
            LEFT JOIN tablet_dispositivos d
              ON d.id = s.dispositivo_id
            ORDER BY s.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [_required_sync_log_row_dict(row) for row in rows]


def listar_apk_historico(
    dispositivo_id: int | str | None = None,
    limit: int | str | None = 50,
) -> list[Record]:
    facade = _facade()
    facade.init_tablet_piloto_db()
    limit = max(1, min(int(str(limit or 50)), 200))
    where_sql = ""
    params: list[object] = []
    if dispositivo_id:
        where_sql = "WHERE h.dispositivo_id=?"
        params.append(int(str(dispositivo_id)))
    params.append(limit)
    with facade.get_tablet_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT h.*, d.nome AS dispositivo_nome, d.identificador_unico
            FROM tablet_apk_historico h
            LEFT JOIN tablet_dispositivos d
              ON d.id = h.dispositivo_id
            {where_sql}
            ORDER BY h.id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
    return [_required_row_dict(row) for row in rows]
