"""Fila transversal de pendências e próximas ações administrativas."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import date, timedelta
from typing import NotRequired, TypedDict, cast

import modelos.auditoria_model as auditoria_model
import modelos.backup_model as backup_model
import nucleo.access_scope as access_scope
import nucleo.field_crypto as field_crypto
import servicos.tablet_piloto_db as tablet_piloto_db
from nucleo.access_scope import EmployeeScope
from nucleo.database import get_conn
from nucleo.time_utils import (
    local_date_start_utc_iso,
    local_today,
    parse_stored_datetime,
    utc_now,
    utc_now_iso,
)
from servicos.backup_service import backup_encryption_configured


class WorkItem(TypedDict):
    chave: str
    origem: str
    tipo: str
    titulo: str
    descricao: str
    prioridade: str
    responsavel: str
    prazo: str
    sla_horas: int
    funcionario_id: int | None
    setor: str
    evidencia: str
    proximo_passo: str
    url_acao: str
    detectado_em: str
    atualizado_em: str
    ultima_ocorrencia_em: str
    id: NotRequired[int]
    status: NotRequired[str]
    atrasada: NotRequired[bool]


JsonObject = dict[str, object]
log_acao = cast(Callable[..., bool], getattr(auditoria_model, "log_acao"))
ultimo_backup_evento = cast(
    Callable[..., JsonObject | None], getattr(backup_model, "ultimo_backup_evento")
)
can_access_employee = cast(
    Callable[[sqlite3.Connection, int], bool],
    getattr(access_scope, "can_access_employee"),
)
resolve_employee_scope = cast(
    Callable[[sqlite3.Connection], EmployeeScope],
    getattr(access_scope, "resolve_employee_scope"),
)
decrypt_text = cast(
    Callable[[object], str], getattr(field_crypto, "decrypt_text")
)
get_tablet_conn = cast(
    Callable[[], AbstractContextManager[sqlite3.Connection]],
    getattr(tablet_piloto_db, "get_tablet_conn"),
)

PRIORITY_ORDER = {"critica": 0, "alta": 1, "media": 2, "baixa": 3}
VALID_STATUS = {"aberta", "em_andamento", "resolvida"}
PROFILE_ORIGINS = {
    "rh": {"ponto", "documentos", "fechamento", "analytics", "ponto_facial"},
    "gestor_setor": {"ponto", "documentos", "fechamento", "analytics"},
    "financeiro": {"fechamento", "documentos"},
    "suporte_tecnico": {"sistema", "ponto_facial"},
    "auditoria": {
        "ponto",
        "documentos",
        "fechamento",
        "analytics",
        "sistema",
        "ponto_facial",
    },
}
DEFAULT_WORK_CENTER_START_DATE = date(2026, 7, 1)


def work_center_start_date() -> date:
    """Primeira data que pode gerar novas pendencias operacionais."""
    raw = os.getenv("FOLHA_PONTO_CENTRAL_START_DATE", "").strip()
    if raw:
        try:
            return date.fromisoformat(raw)
        except ValueError:
            pass
    return DEFAULT_WORK_CENTER_START_DATE


def _now() -> str:
    return utc_now_iso()


def _base_item(
    key: object,
    source: str,
    kind: str,
    title: object,
    **extra: object,
) -> WorkItem:
    now = _now()
    return {
        "chave": str(key),
        "origem": source,
        "tipo": kind,
        "titulo": str(title),
        "descricao": str(extra.get("descricao") or ""),
        "prioridade": str(extra.get("prioridade") or "media"),
        "responsavel": str(extra.get("responsavel") or ""),
        "prazo": str(extra.get("prazo") or ""),
        "sla_horas": int(str(extra.get("sla_horas") or 24)),
        "funcionario_id": (
            int(str(extra["funcionario_id"]))
            if extra.get("funcionario_id") not in (None, "")
            else None
        ),
        "setor": str(extra.get("setor") or ""),
        "evidencia": str(extra.get("evidencia") or ""),
        "proximo_passo": str(extra.get("proximo_passo") or ""),
        "url_acao": str(extra.get("url_acao") or ""),
        "detectado_em": str(extra.get("detectado_em") or now),
        "atualizado_em": now,
        "ultima_ocorrencia_em": now,
    }


def _collect_main(conn: sqlite3.Connection, cutoff: date) -> list[WorkItem]:
    items: list[WorkItem] = []
    today = local_today().isoformat()
    cutoff_iso = cutoff.isoformat()
    cutoff_timestamp = local_date_start_utc_iso(cutoff)
    point_rows = conn.execute(
        """
        SELECT rp.funcionario_id, rp.data, f.nome, f.departamento
        FROM registros_ponto rp
        JOIN funcionarios f ON f.id=rp.funcionario_id
        WHERE rp.data >= ? AND rp.data < ?
          AND COALESCE(f.ativo, 1)=1
          AND LOWER(TRIM(COALESCE(f.status, 'Ativo')))
              NOT IN ('inativo', 'inactive', 'desligado')
          AND COALESCE(rp.status_dia, '') <> 'Falta'
          AND (
              (COALESCE(rp.entrada1,'') <> '' AND COALESCE(rp.saida1,'') = '') OR
              (COALESCE(rp.entrada1,'') = '' AND COALESCE(rp.saida1,'') <> '') OR
              (COALESCE(rp.entrada2,'') <> '' AND COALESCE(rp.saida2,'') = '') OR
              (COALESCE(rp.entrada2,'') = '' AND COALESCE(rp.saida2,'') <> '') OR
              (COALESCE(rp.entrada3,'') <> '' AND COALESCE(rp.saida3,'') = '') OR
              (COALESCE(rp.entrada3,'') = '' AND COALESCE(rp.saida3,'') <> '')
          )
        ORDER BY rp.data DESC
        LIMIT 250
        """,
        (cutoff_iso, today),
    ).fetchall()
    for row in point_rows:
        fid = int(row["funcionario_id"])
        if not can_access_employee(conn, fid):
            continue
        name = decrypt_text(row["nome"])
        items.append(
            _base_item(
                f"ponto_incompleto:{fid}:{row['data']}",
                "ponto",
                "ponto_incompleto",
                f"Ponto incompleto — {name}",
                descricao=f"Existe um turno incompleto em {row['data']}.",
                prioridade="alta",
                funcionario_id=fid,
                setor=row["departamento"],
                evidencia=f"funcionario_id={fid}; data={row['data']}",
                proximo_passo="Conferir a marcação e registrar a justificativa da correção.",
                url_acao=f"/ponto?fid={fid}&data={row['data']}",
                detectado_em=row["data"],
            )
        )

    for row in conn.execute(
        """
        SELECT j.id, j.funcionario_id, j.data, j.tipo, j.criado_em,
               f.nome, f.departamento
        FROM justificativas_ponto j
        JOIN funcionarios f ON f.id=j.funcionario_id
        WHERE j.status='pendente'
          AND j.data >= ?
          AND COALESCE(f.ativo, 1)=1
          AND LOWER(TRIM(COALESCE(f.status, 'Ativo')))
              NOT IN ('inativo', 'inactive', 'desligado')
        ORDER BY j.criado_em
        LIMIT 250
        """,
        (cutoff_iso,),
    ).fetchall():
        fid = int(row["funcionario_id"])
        if not can_access_employee(conn, fid):
            continue
        items.append(
            _base_item(
                f"justificativa:{row['id']}",
                "documentos",
                "justificativa_pendente",
                f"Justificativa pendente — {decrypt_text(row['nome'])}",
                descricao=f"{row['tipo']} referente a {row['data']} aguarda revisão.",
                funcionario_id=fid,
                setor=row["departamento"],
                evidencia=f"justificativa_id={row['id']}",
                proximo_passo="Validar o documento e registrar o parecer.",
                url_acao="/analytics/gestao#gestao-justificativas",
                detectado_em=row["data"],
            )
        )

    for row in conn.execute(
        """
        SELECT s.id, s.protocolo, s.funcionario_id, s.campo, s.criado_em,
               f.nome, f.departamento
        FROM portal_solicitacoes_cadastrais s
        JOIN funcionarios f ON f.id=s.funcionario_id
        WHERE s.status IN ('pendente', 'em_analise')
          AND datetime(s.criado_em) >= datetime(?)
          AND COALESCE(f.ativo, 1)=1
        ORDER BY s.criado_em
        LIMIT 250
        """,
        (cutoff_timestamp,),
    ).fetchall():
        fid = int(row["funcionario_id"])
        if not can_access_employee(conn, fid):
            continue
        items.append(
            _base_item(
                f"solicitacao_cadastral:{row['id']}",
                "documentos",
                "solicitacao_cadastral",
                f"Alteração cadastral — {decrypt_text(row['nome'])}",
                descricao=(
                    f"O funcionário solicitou alteração de {row['campo']}. "
                    f"Protocolo {row['protocolo']}."
                ),
                prioridade="media",
                funcionario_id=fid,
                setor=row["departamento"],
                evidencia=f"solicitacao_id={row['id']}; protocolo={row['protocolo']}",
                proximo_passo="Conferir o valor solicitado e aprovar ou recusar.",
                url_acao=f"/trabalho#solicitacao-cadastral-{row['id']}",
                detectado_em=row["criado_em"],
            )
        )

    for row in conn.execute(
        """
        SELECT c.id, c.funcionario_id, c.mes, c.ano, c.motivo, c.criado_em,
               f.nome, f.departamento
        FROM contestacoes_espelho c
        JOIN funcionarios f ON f.id=c.funcionario_id
        WHERE c.status IN ('aberta', 'em_analise', 'pendente')
          AND printf('%04d-%02d-01', c.ano, c.mes) >= ?
          AND COALESCE(f.ativo, 1)=1
          AND LOWER(TRIM(COALESCE(f.status, 'Ativo')))
              NOT IN ('inativo', 'inactive', 'desligado')
        ORDER BY c.criado_em
        LIMIT 250
        """,
        (cutoff_iso,),
    ).fetchall():
        fid = int(row["funcionario_id"])
        if not can_access_employee(conn, fid):
            continue
        items.append(
            _base_item(
                f"contestacao:{row['id']}",
                "fechamento",
                "contestacao_aberta",
                f"Contestação de espelho — {decrypt_text(row['nome'])}",
                descricao=str(row["motivo"] or "Contestação sem descrição."),
                prioridade="alta",
                funcionario_id=fid,
                setor=row["departamento"],
                evidencia=f"contestacao_id={row['id']}; periodo={row['mes']}/{row['ano']}",
                proximo_passo="Analisar a contestação e responder ao funcionário.",
                url_acao="/relatorios/fechamento#fechamento-pendencias",
                detectado_em=f"{int(row['ano']):04d}-{int(row['mes']):02d}-01",
            )
        )

    for row in conn.execute(
        """
        SELECT a.id, a.funcionario_id, a.departamento, a.severidade, a.titulo,
               a.descricao, a.data_criacao, a.mes, a.ano
        FROM alertas_analytics a
        LEFT JOIN funcionarios f ON f.id=a.funcionario_id
        WHERE COALESCE(a.resolvido, 0)=0
          AND CASE
                WHEN a.ano IS NOT NULL AND a.mes IS NOT NULL
                THEN printf('%04d-%02d-01', a.ano, a.mes)
                ELSE substr(a.data_criacao, 1, 10)
              END >= ?
          AND (
                a.funcionario_id IS NULL OR (
                    COALESCE(f.ativo, 1)=1
                    AND LOWER(TRIM(COALESCE(f.status, 'Ativo')))
                        NOT IN ('inativo', 'inactive', 'desligado')
                )
              )
        ORDER BY a.data_criacao
        LIMIT 250
        """,
        (cutoff_iso,),
    ).fetchall():
        fid = row["funcionario_id"]
        if fid and not can_access_employee(conn, int(fid)):
            continue
        severity = str(row["severidade"] or "warning").lower()
        items.append(
            _base_item(
                f"analytics:{row['id']}",
                "analytics",
                "alerta_analytics",
                row["titulo"],
                descricao=row["descricao"],
                prioridade="critica" if severity == "critical" else "alta",
                funcionario_id=fid,
                setor=row["departamento"],
                evidencia=f"alerta_analytics_id={row['id']}",
                proximo_passo="Revisar a evidência e classificar a ocorrência.",
                url_acao="/analytics/executivo#executivo-acoes",
                detectado_em=(
                    f"{int(row['ano']):04d}-{int(row['mes']):02d}-01"
                    if row["ano"] is not None and row["mes"] is not None
                    else row["data_criacao"]
                ),
            )
        )

    for row in conn.execute(
        """
        SELECT id, job_type, last_error, updated_at
        FROM job_queue
        WHERE status='failed' AND substr(updated_at, 1, 10) >= ?
        ORDER BY updated_at DESC
        LIMIT 50
        """,
        (cutoff_iso,),
    ).fetchall():
        items.append(
            _base_item(
                f"job_failed:{row['id']}",
                "sistema",
                "job_falho",
                f"Job com falha — {row['job_type']}",
                descricao=str(row["last_error"] or "Falha sem detalhe."),
                prioridade="alta",
                evidencia=f"job_id={row['id']}",
                proximo_passo="Revisar a causa, corrigir e reenfileirar o processamento.",
                url_acao="/sistema/saude#saude-desempenho",
                detectado_em=row["updated_at"],
            )
        )
    return items


def _employee_is_active(conn: sqlite3.Connection, funcionario_id: int) -> bool:
    row = conn.execute(
        "SELECT ativo, status FROM funcionarios WHERE id=?",
        (int(funcionario_id),),
    ).fetchone()
    if not row or int(row["ativo"] if row["ativo"] is not None else 1) != 1:
        return False
    return str(row["status"] or "Ativo").strip().lower() not in {
        "inativo",
        "inactive",
        "desligado",
    }


def _collect_tablet(
    main_conn: sqlite3.Connection, cutoff: date
) -> list[WorkItem]:
    items: list[WorkItem] = []
    with get_tablet_conn() as conn:
        rows = conn.execute("""
            SELECT id, funcionario_id_sistema, data_hora_local, status_revisao,
                   status_aplicacao, erro_aplicacao, criado_em
            FROM tablet_batidas
            WHERE status_revisao IN ('pendente', 'horario_suspeito')
               OR status_aplicacao IN ('pendente_aprovacao', 'pendente', 'erro')
            ORDER BY criado_em
            LIMIT 250
            """).fetchall()
    for row in rows:
        reference = str(row["data_hora_local"] or row["criado_em"] or "")[:10]
        if reference < cutoff.isoformat():
            continue
        fid = row["funcionario_id_sistema"]
        if fid:
            if not _employee_is_active(main_conn, int(fid)):
                continue
            if not can_access_employee(main_conn, int(fid)):
                continue
        items.append(
            _base_item(
                f"tablet_batida:{row['id']}",
                "ponto_facial",
                "batida_externa_pendente",
                "Batida externa aguardando revisão",
                descricao=str(row["erro_aplicacao"] or row["data_hora_local"]),
                prioridade="alta" if row["status_aplicacao"] == "erro" else "media",
                funcionario_id=fid,
                evidencia=(
                    f"batida_id={row['id']}; revisao={row['status_revisao']}; "
                    f"aplicacao={row['status_aplicacao']}"
                ),
                proximo_passo="Revisar origem, GPS, horário e aplicação no ponto oficial.",
                url_acao="/tablet/piloto#piloto-batidas",
                detectado_em=reference,
            )
        )
    return items


def _collect_operational() -> list[WorkItem]:
    items: list[WorkItem] = []
    if not backup_encryption_configured():
        items.append(
            _base_item(
                "backup:encryption_missing",
                "sistema",
                "backup_sem_criptografia",
                "Chave dedicada de backup não configurada",
                prioridade="critica",
                proximo_passo="Configurar FOLHA_PONTO_BACKUP_KEY antes do próximo backup.",
                url_acao="/configuracoes#config-sistema",
            )
        )
    latest = ultimo_backup_evento(tipo="geracao", status="ok")
    if latest:
        try:
            created = parse_stored_datetime(latest["criado_em"])
            if utc_now() - created > timedelta(hours=26):
                items.append(
                    _base_item(
                        "backup:stale",
                        "sistema",
                        "backup_atrasado",
                        "Backup operacional atrasado",
                        descricao=f"Último backup válido: {latest['criado_em']}.",
                        prioridade="alta",
                        proximo_passo="Executar e validar um novo backup criptografado.",
                        url_acao="/configuracoes#config-sistema",
                        detectado_em=latest["criado_em"],
                    )
                )
        except (TypeError, ValueError):
            pass
    else:
        items.append(
            _base_item(
                "backup:missing",
                "sistema",
                "backup_ausente",
                "Nenhum backup válido registrado",
                prioridade="critica",
                proximo_passo="Gerar e validar o primeiro backup criptografado.",
                url_acao="/configuracoes#config-sistema",
            )
        )
    return items


def _auto_resolve_rows(
    conn: sqlite3.Connection,
    rows: Sequence[sqlite3.Row],
    *,
    cutoff: date,
    reason: str,
) -> int:
    rows = list(rows)
    if not rows:
        return 0
    now = _now()
    ids = [int(row["id"]) for row in rows]
    placeholders = ",".join("?" for _ in ids)
    conn.execute(
        f"""
        UPDATE central_trabalho_itens
        SET ativo_na_origem=0,
            status='resolvida',
            concluido_em=CASE WHEN concluido_em='' THEN ? ELSE concluido_em END,
            concluido_por=CASE
                WHEN concluido_por='' THEN 'sistema:corte_operacional'
                ELSE concluido_por
            END,
            atualizado_em=?
        WHERE id IN ({placeholders}) AND status<>'resolvida'
        """,
        (now, now, *ids),
    )
    log_acao(
        "system",
        "CENTRAL_TRABALHO_FINALIZACAO_AUTOMATICA",
        "central_trabalho_itens",
        detalhes={
            "motivo": reason,
            "inicio_operacional": cutoff.isoformat(),
            "quantidade": len(ids),
            "itens": [str(row["chave"]) for row in rows[:50]],
        },
        conn=conn,
        raise_on_error=True,
    )
    return len(ids)


def _finalize_before_cutoff_or_inactive(
    conn: sqlite3.Connection, cutoff: date
) -> int:
    rows = conn.execute(
        """
        SELECT c.id, c.chave
        FROM central_trabalho_itens c
        LEFT JOIN funcionarios f ON f.id=c.funcionario_id
        WHERE c.status<>'resolvida'
          AND (
                substr(c.detectado_em, 1, 10) < ?
                OR (
                    c.funcionario_id IS NOT NULL
                    AND (
                        f.id IS NULL
                        OR COALESCE(f.ativo, 1)<>1
                        OR LOWER(TRIM(COALESCE(f.status, 'Ativo')))
                            IN ('inativo', 'inactive', 'desligado')
                    )
                )
              )
        """,
        (cutoff.isoformat(),),
    ).fetchall()
    return _auto_resolve_rows(
        conn,
        rows,
        cutoff=cutoff,
        reason="Anterior ao inicio operacional ou funcionario inativo.",
    )


def refresh_work_center() -> list[WorkItem]:
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        cutoff = work_center_start_date()
        _finalize_before_cutoff_or_inactive(conn, cutoff)
        scope = resolve_employee_scope(conn)
        items = (
            _collect_main(conn, cutoff)
            + _collect_tablet(conn, cutoff)
            + _collect_operational()
        )
        seen: set[str] = set()
        for item in items:
            seen.add(item["chave"])
            conn.execute(
                """
                INSERT INTO central_trabalho_itens (
                    chave, origem, tipo, titulo, descricao, prioridade,
                    responsavel, prazo, sla_horas, funcionario_id, setor,
                    evidencia, proximo_passo, url_acao, detectado_em,
                    atualizado_em, ultima_ocorrencia_em, ativo_na_origem
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(chave) DO UPDATE SET
                    origem=excluded.origem,
                    tipo=excluded.tipo,
                    titulo=excluded.titulo,
                    descricao=excluded.descricao,
                    prioridade=CASE
                        WHEN central_trabalho_itens.status='resolvida'
                        THEN central_trabalho_itens.prioridade
                        ELSE excluded.prioridade
                    END,
                    funcionario_id=excluded.funcionario_id,
                    setor=excluded.setor,
                    evidencia=excluded.evidencia,
                    proximo_passo=excluded.proximo_passo,
                    url_acao=excluded.url_acao,
                    atualizado_em=excluded.atualizado_em,
                    ultima_ocorrencia_em=excluded.ultima_ocorrencia_em,
                    ativo_na_origem=1
                """,
                tuple(
                    item[key]
                    for key in (
                        "chave",
                        "origem",
                        "tipo",
                        "titulo",
                        "descricao",
                        "prioridade",
                        "responsavel",
                        "prazo",
                        "sla_horas",
                        "funcionario_id",
                        "setor",
                        "evidencia",
                        "proximo_passo",
                        "url_acao",
                        "detectado_em",
                        "atualizado_em",
                        "ultima_ocorrencia_em",
                    )
                ),
            )

        current_rows = conn.execute("""
            SELECT * FROM central_trabalho_itens
            WHERE ativo_na_origem=1 AND status<>'resolvida'
            """).fetchall()
        missing_rows = [
            row
            for row in current_rows
            if str(row["chave"]) not in seen and _row_visible(conn, row, scope)
        ]
        _auto_resolve_rows(
            conn,
            missing_rows,
            cutoff=cutoff,
            reason="A pendencia deixou de existir na origem ou ficou fora do periodo operacional.",
        )
        conn.commit()
    return list_work_items(status="todas")


def _row_visible(
    conn: sqlite3.Connection, row: sqlite3.Row, scope: EmployeeScope
) -> bool:
    allowed_origins = PROFILE_ORIGINS.get(scope.profile_key)
    if allowed_origins is not None and row["origem"] not in allowed_origins:
        return False
    if scope.global_access:
        return True
    if row["funcionario_id"]:
        return can_access_employee(conn, int(row["funcionario_id"]))
    setor = str(row["setor"] or "").strip()
    return bool(setor and setor in scope.sectors)


def list_work_items(status: str = "aberta", limit: int = 200) -> list[WorkItem]:
    with get_conn() as conn:
        scope = resolve_employee_scope(conn)
        params: list[object] = []
        query = "SELECT * FROM central_trabalho_itens WHERE 1=1"
        if status and status != "todas":
            statuses = [status]
            if status == "ativas":
                statuses = ["aberta", "em_andamento"]
            placeholders = ",".join("?" for _ in statuses)
            query += f" AND status IN ({placeholders})"
            params.extend(statuses)
        query += " ORDER BY atualizado_em DESC LIMIT ?"
        params.append(max(1, min(int(limit), 500)))
        rows = conn.execute(query, params).fetchall()
        items = [
            cast(WorkItem, dict(row))
            for row in rows
            if _row_visible(conn, row, scope)
        ]
    items.sort(
        key=lambda item: (
            PRIORITY_ORDER.get(str(item.get("prioridade") or ""), 9),
            str(item.get("prazo") or "9999"),
            str(item.get("detectado_em") or ""),
        )
    )
    now = utc_now()
    for item in items:
        item["atrasada"] = False
        if item.get("prazo") and item.get("status") != "resolvida":
            try:
                item["atrasada"] = parse_stored_datetime(item["prazo"]) < now
            except ValueError:
                pass
    return items


def update_work_item(
    item_id: int, payload: Mapping[str, object], *, actor: str
) -> WorkItem:
    status = str(payload.get("status") or "").strip().lower()
    if status and status not in VALID_STATUS:
        raise ValueError("Status invalido.")
    priority = str(payload.get("prioridade") or "").strip().lower()
    if priority and priority not in PRIORITY_ORDER:
        raise ValueError("Prioridade invalida.")
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = conn.execute(
            "SELECT * FROM central_trabalho_itens WHERE id=?",
            (int(item_id),),
        ).fetchone()
        if not current:
            raise ValueError("Item nao encontrado.")
        scope = resolve_employee_scope(conn)
        if not _row_visible(conn, current, scope):
            raise PermissionError("Item fora do escopo do usuario.")
        next_status = status or current["status"]
        completed_at = _now() if next_status == "resolvida" else ""
        completed_by = actor if next_status == "resolvida" else ""
        values: dict[str, str] = {
            "status": next_status,
            "prioridade": priority or current["prioridade"],
            "responsavel": str(
                payload.get("responsavel", current["responsavel"]) or ""
            ).strip(),
            "prazo": str(payload.get("prazo", current["prazo"]) or "").strip(),
            "proximo_passo": str(
                payload.get("proximo_passo", current["proximo_passo"]) or ""
            ).strip(),
        }
        conn.execute(
            """
            UPDATE central_trabalho_itens
            SET status=?, prioridade=?, responsavel=?, prazo=?, proximo_passo=?,
                concluido_em=?, concluido_por=?, atualizado_em=?
            WHERE id=?
            """,
            (
                values["status"],
                values["prioridade"],
                values["responsavel"],
                values["prazo"],
                values["proximo_passo"],
                completed_at,
                completed_by,
                _now(),
                int(item_id),
            ),
        )
        log_acao(
            actor,
            "UPDATE_WORK_ITEM",
            "central_trabalho_itens",
            registro_id=int(item_id),
            detalhes=values,
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM central_trabalho_itens WHERE id=?",
            (int(item_id),),
        ).fetchone()
    if row is None:
        raise RuntimeError("Item atualizado nao foi reencontrado.")
    return cast(WorkItem, dict(row))


def decide_profile_request_scoped(
    request_id: int, decision: str, *, actor: str
) -> JsonObject:
    """Aplica decisão somente quando o pedido pertence ao escopo do operador."""
    import servicos.portal_solicitacoes_service as portal_solicitacoes_service

    decide_profile_request = cast(
        Callable[..., JsonObject],
        getattr(portal_solicitacoes_service, "decide_profile_request"),
    )

    with get_conn() as conn:
        row = conn.execute(
            "SELECT funcionario_id FROM portal_solicitacoes_cadastrais WHERE id=?",
            (int(request_id),),
        ).fetchone()
        if not row:
            raise ValueError("Solicitação não encontrada.")
        if not can_access_employee(conn, int(row["funcionario_id"])):
            raise PermissionError("Solicitação fora do escopo do usuário.")
    return decide_profile_request(int(request_id), decision, actor=actor)


def get_profile_request_scoped(request_id: int) -> JsonObject | None:
    """Exibe o valor solicitado somente a operador com escopo sobre a pessoa."""
    import servicos.portal_solicitacoes_service as portal_solicitacoes_service

    get_profile_request_detail = cast(
        Callable[[int], JsonObject | None],
        getattr(portal_solicitacoes_service, "get_profile_request_detail"),
    )

    with get_conn() as conn:
        row = conn.execute(
            "SELECT funcionario_id FROM portal_solicitacoes_cadastrais WHERE id=?",
            (int(request_id),),
        ).fetchone()
        if not row:
            raise ValueError("Solicitação não encontrada.")
        if not can_access_employee(conn, int(row["funcionario_id"])):
            raise PermissionError("Solicitação fora do escopo do usuário.")
    return get_profile_request_detail(int(request_id))


def work_summary(items: Sequence[WorkItem] | None = None) -> dict[str, int]:
    items = items if items is not None else list_work_items(status="todas")
    active = [item for item in items if item.get("status") != "resolvida"]
    return {
        "abertas": sum(item.get("status") == "aberta" for item in active),
        "em_andamento": sum(
            item.get("status") == "em_andamento" for item in active
        ),
        "criticas": sum(item["prioridade"] == "critica" for item in active),
        "atrasadas": sum(bool(item.get("atrasada")) for item in active),
        "resolvidas": sum(item.get("status") == "resolvida" for item in items),
        "total_ativo": len(active),
    }
