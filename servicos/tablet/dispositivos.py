"""Cadastro, configuração e sincronização dos aparelhos."""

import json
import sqlite3
import time
import uuid
from collections.abc import Mapping
from datetime import datetime, timedelta

from servicos.tablet.acesso import _buscar_dispositivo_autorizado
from servicos.tablet.comum import (
    _comando_sincronizacao_row_dict,
    _dispositivo_row_dict,
    _gerar_codigo_pareamento,
    _hash_codigo_pareamento,
    _log_auditoria,
    _normalizar_gps_modo,
    _parse_iso,
    _protect_device_sensitive,
    _required_dispositivo_row_dict,
)
from servicos.tablet.tipos import (
    ComandoSincronizacaoConflitoError,
    Record,
    _now_iso,
    _required_row_dict,
    _required_sync_log_row_dict,
    _tablet_protected_column,
    encrypt_text,
    get_tablet_conn,
    init_tablet_piloto_db,
)


def criar_dispositivo(payload: Mapping[str, object] | None) -> Record:
    init_tablet_piloto_db()
    nome = str((payload or {}).get("nome") or "").strip()
    identificador = str((payload or {}).get("identificador_unico") or "").strip()
    local = str((payload or {}).get("local_instalacao") or "").strip()
    gps_modo = _normalizar_gps_modo((payload or {}).get("gps_modo"))
    modo_kiosk = 1 if (payload or {}).get("modo_kiosk") is True else 0
    chave = _gerar_codigo_pareamento()
    if not nome:
        raise ValueError("Nome do dispositivo e obrigatorio.")
    if not identificador:
        raise ValueError("Identificador unico do dispositivo e obrigatorio.")

    chave_hash = _hash_codigo_pareamento(chave)
    expira_em = (datetime.now() + timedelta(minutes=5)).isoformat()
    with get_tablet_conn() as conn:
        previous = conn.execute(
            "SELECT id, gps_modo FROM tablet_dispositivos WHERE identificador_unico=?",
            (identificador,),
        ).fetchone()
        conn.execute(
            """
            INSERT INTO tablet_dispositivos (
                nome, identificador_unico, chave_hash, local_instalacao,
                gps_modo, modo_kiosk, codigo_pareamento, pareamento_expira_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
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
                pareamento_expira_em=excluded.pareamento_expira_em,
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
                expira_em,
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
    codigo = _gerar_codigo_pareamento()
    chave_hash = _hash_codigo_pareamento(codigo)
    expira_em = (datetime.now() + timedelta(minutes=5)).isoformat()
    with get_tablet_conn() as conn:
        cur = conn.execute(
            """
            UPDATE tablet_dispositivos
            SET chave_hash=?, codigo_pareamento=?, pareamento_expira_em=?,
                status='ativo', revogado_em='',
                credencial_forte_hash='', credencial_forte_emitida_em='',
                offline_chave_publica_fingerprint='',
                offline_chave_rotacionada_em=''
            WHERE id=?
            """,
            (chave_hash, encrypt_text(codigo), expira_em, int(str(dispositivo_id))),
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
