from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Protocol, TypedDict, cast

import modelos.auditoria_model as auditoria_model
import nucleo.database as database
import nucleo.field_crypto as field_crypto


class EtapaDefinicao(TypedDict):
    key: str
    titulo: str
    categoria: str
    critica: bool
    acao_href: str


class EtapaDetectada(TypedDict):
    status_detectado: str
    total: int
    detalhe: str


class PeriodoFechamento(TypedDict):
    mes: int
    ano: int
    label: str


class CockpitFechamento(TypedDict):
    ponto_incompleto: list[dict[str, object]]
    contestacoes: list[dict[str, object]]
    assinaturas_pendentes: list[dict[str, object]]


class SnapshotFechamento(TypedDict):
    periodo: PeriodoFechamento
    fechamento: dict[str, object]
    etapas: list[dict[str, object]]
    bloqueios: list[dict[str, object]]
    pode_finalizar: bool
    mes_bloqueado_edicao: bool
    cockpit: CockpitFechamento
    historico_reaberturas: list[dict[str, object]]


class LogAcaoProtocol(Protocol):
    def __call__(
        self,
        usuario: str,
        acao: str,
        tabela: str,
        registro_id: object | None = None,
        detalhes: Mapping[str, object] | None = None,
        *,
        conn: sqlite3.Connection | None = None,
        raise_on_error: bool = False,
    ) -> None: ...


_GET_CONN = cast(Callable[[], sqlite3.Connection], database.get_conn)
_DECRYPT_TEXT = cast(Callable[[object], str], field_crypto.decrypt_text)
_LOG_ACAO = cast(LogAcaoProtocol, auditoria_model.log_acao)

ETAPAS_FECHAMENTO: list[EtapaDefinicao] = [
    {
        "key": "ponto_incompleto",
        "titulo": "Ponto incompleto",
        "categoria": "Ponto",
        "critica": True,
        "acao_href": "/ponto/pendencias",
    },
    {
        "key": "justificativas_pendentes",
        "titulo": "Justificativas pendentes",
        "categoria": "Ponto",
        "critica": True,
        "acao_href": "/analytics/gestao",
    },
    {
        "key": "contingencias_abertas",
        "titulo": "Contingências abertas",
        "categoria": "Operação",
        "critica": True,
        "acao_href": "/contingencia",
    },
    {
        "key": "assinaturas_espelho",
        "titulo": "Assinaturas do espelho",
        "categoria": "Relatórios",
        "critica": False,
        "acao_href": "/relatorios",
    },
    {
        "key": "vales_conferidos",
        "titulo": "Vales e descontos",
        "categoria": "Financeiro",
        "critica": False,
        "acao_href": "/vales",
    },
    {
        "key": "pacote_mensal",
        "titulo": "Pacote mensal",
        "categoria": "Evidências",
        "critica": False,
        "acao_href": "/relatorios",
    },
    {
        "key": "backup_recente",
        "titulo": "Backup recente",
        "categoria": "Operação",
        "critica": False,
        "acao_href": "/sistema/saude",
    },
    {
        "key": "contestacoes_espelho",
        "titulo": "Contestações do espelho",
        "categoria": "Relatórios",
        "critica": True,
        "acao_href": "/relatorios/fechamento",
    },
]

STATUS_ETAPA: set[str] = {"pendente", "conferido", "dispensado"}
STATUS_FECHAMENTO: set[str] = {"aberto", "em_conferencia", "fechado", "reaberto"}


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _to_int(value: object) -> int:
    if isinstance(value, (str, bytes, bytearray, int, float)):
        return int(value)
    raise TypeError(f"Valor inteiro invalido: {type(value).__name__}")


def _to_float(value: object, default: float = 0.0) -> float:
    if value in (None, ""):
        return default
    if isinstance(value, (str, bytes, bytearray, int, float)):
        return float(value)
    raise TypeError(f"Valor numerico invalido: {type(value).__name__}")


def _row_dict(row: sqlite3.Row | None) -> dict[str, object]:
    if row is None:
        raise RuntimeError("Registro esperado nao foi encontrado.")
    return {str(key): row[key] for key in dict(row)}


def _validar_periodo(mes: object, ano: object) -> tuple[int, int]:
    try:
        mes_validado = _to_int(mes)
        ano_validado = _to_int(ano)
    except (TypeError, ValueError) as exc:
        raise ValueError("Informe mes e ano validos.") from exc
    if (
        mes_validado < 1
        or mes_validado > 12
        or ano_validado < 2000
        or ano_validado > 2100
    ):
        raise ValueError("Periodo de fechamento invalido.")
    return mes_validado, ano_validado


def _periodo_like(mes: int, ano: int) -> str:
    return f"{ano:04d}-{mes:02d}-%"


def _get_or_create_fechamento(
    conn: sqlite3.Connection, mes: int, ano: int
) -> dict[str, object]:
    now = _now_iso()
    conn.execute(
        """
        INSERT OR IGNORE INTO fechamento_mensal_guiado (
            mes, ano, status, criado_em, atualizado_em
        ) VALUES (?, ?, 'aberto', ?, ?)
        """,
        (mes, ano, now, now),
    )
    row = conn.execute(
        "SELECT * FROM fechamento_mensal_guiado WHERE mes=? AND ano=?",
        (mes, ano),
    ).fetchone()
    return _row_dict(row)


def _manual_etapas(
    conn: sqlite3.Connection, mes: int, ano: int
) -> dict[str, dict[str, object]]:
    rows = conn.execute(
        """
        SELECT *
        FROM fechamento_mensal_etapas
        WHERE mes=? AND ano=?
        """,
        (mes, ano),
    ).fetchall()
    return {str(row["etapa_key"]): _row_dict(row) for row in rows}


def _count_ponto_incompleto(conn: sqlite3.Connection, mes: int, ano: int) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS total
        FROM registros_ponto
        WHERE mes=? AND ano=?
          AND COALESCE(status_dia, 'Trabalho')='Trabalho'
          AND (
            (COALESCE(entrada1, '') != '' AND COALESCE(saida1, '') = '') OR
            (COALESCE(entrada2, '') != '' AND COALESCE(saida2, '') = '') OR
            (COALESCE(entrada3, '') != '' AND COALESCE(saida3, '') = '') OR
            (COALESCE(entrada1, '') = '' AND COALESCE(saida1, '') != '') OR
            (COALESCE(entrada2, '') = '' AND COALESCE(saida2, '') != '') OR
            (COALESCE(entrada3, '') = '' AND COALESCE(saida3, '') != '')
          )
        """,
        (mes, ano),
    ).fetchone()
    return 0 if row is None else _to_int(row["total"] or 0)


def _count_justificativas_pendentes(
    conn: sqlite3.Connection, mes: int, ano: int
) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS total
        FROM justificativas_ponto
        WHERE data LIKE ?
          AND status IN ('pendente', 'manual')
        """,
        (_periodo_like(mes, ano),),
    ).fetchone()
    return 0 if row is None else _to_int(row["total"] or 0)


def _count_contingencias_abertas(
    conn: sqlite3.Connection, mes: int, ano: int
) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS total
        FROM contingencia_operacional
        WHERE data_ocorrencia LIKE ?
          AND status IN ('aberta', 'em_revisao')
        """,
        (_periodo_like(mes, ano),),
    ).fetchone()
    return 0 if row is None else _to_int(row["total"] or 0)


def _assinaturas_pendentes(conn: sqlite3.Connection, mes: int, ano: int) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS total
        FROM funcionarios f
        LEFT JOIN assinaturas_espelho_ponto a
          ON a.funcionario_id=f.id AND a.mes=? AND a.ano=?
        WHERE f.ativo=1
          AND COALESCE(f.assinatura_digital_ativa, 0)=1
          AND a.id IS NULL
        """,
        (mes, ano),
    ).fetchone()
    return 0 if row is None else _to_int(row["total"] or 0)


def _vales_resumo(
    conn: sqlite3.Connection, mes: int, ano: int
) -> tuple[int, float]:
    row = conn.execute(
        """
        SELECT COUNT(*) AS total, COALESCE(SUM(CAST(valor AS REAL)), 0) AS valor
        FROM vales
        WHERE mes_desconto=? AND ano_desconto=?
        """,
        (mes, ano),
    ).fetchone()
    if row is None:
        return 0, 0.0
    return _to_int(row["total"] or 0), _to_float(row["valor"] or 0)


def _backup_recente(conn: sqlite3.Connection) -> tuple[bool, str]:
    row = conn.execute("""
        SELECT criado_em, status, arquivo
        FROM backup_eventos
        WHERE tipo IN ('backup', 'manual', 'automatico')
        ORDER BY criado_em DESC, id DESC
        LIMIT 1
        """).fetchone()
    if not row:
        return False, "Nenhum backup registrado."
    try:
        criado = datetime.fromisoformat(str(row["criado_em"]).replace("Z", ""))
        age_hours = (datetime.now() - criado).total_seconds() / 3600
    except ValueError:
        age_hours = 9999
    ok = row["status"] == "ok" and age_hours <= 72
    return ok, f"Ultimo backup: {row['criado_em']} ({row['status']})."


def _count_contestacoes_abertas(
    conn: sqlite3.Connection, mes: int, ano: int
) -> int:
    try:
        row = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM contestacoes_espelho
            WHERE mes=? AND ano=?
              AND status IN ('aberta', 'em_analise')
            """,
            (mes, ano),
        ).fetchone()
        return 0 if row is None else _to_int(row["total"] or 0)
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "fechamento_guiado", "etapa": "contestacoes"})
        return 0


def _nome_func(row: sqlite3.Row | None) -> str:
    try:
        return _DECRYPT_TEXT(row["nome"]) if row and row["nome"] is not None else ""
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "fechamento_guiado", "etapa": "nome_func"})
        return str(row["nome"] or "") if row else ""


def _cockpit_itens(
    conn: sqlite3.Connection, mes: int, ano: int
) -> CockpitFechamento:
    """Filas embutidas no painel de fechamento (mes a fechar)."""
    ponto: list[dict[str, object]] = []
    try:
        rows = conn.execute(
            """
            SELECT rp.id, rp.funcionario_id, rp.data, f.nome,
                   rp.entrada1, rp.saida1, rp.entrada2, rp.saida2
            FROM registros_ponto rp
            JOIN funcionarios f ON f.id = rp.funcionario_id
            WHERE rp.mes=? AND rp.ano=?
              AND COALESCE(rp.status_dia, 'Trabalho')='Trabalho'
              AND (
                (COALESCE(rp.entrada1, '') != '' AND COALESCE(rp.saida1, '') = '') OR
                (COALESCE(rp.entrada2, '') != '' AND COALESCE(rp.saida2, '') = '') OR
                (COALESCE(rp.entrada3, '') != '' AND COALESCE(rp.saida3, '') = '') OR
                (COALESCE(rp.entrada1, '') = '' AND COALESCE(rp.saida1, '') != '') OR
                (COALESCE(rp.entrada2, '') = '' AND COALESCE(rp.saida2, '') != '') OR
                (COALESCE(rp.entrada3, '') = '' AND COALESCE(rp.saida3, '') != '')
              )
            ORDER BY rp.data DESC
            LIMIT 40
            """,
            (mes, ano),
        ).fetchall()
        for row in rows:
            ponto.append(
                {
                    "funcionario_id": row["funcionario_id"],
                    "funcionario_nome": _nome_func(row),
                    "data": row["data"],
                    "detalhe": "Batida incompleta",
                    "href": f"/ponto?fid={row['funcionario_id']}&mes={mes}&ano={ano}",
                }
            )
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "fechamento_guiado", "etapa": "batidas_incompletas"})
        pass

    contestacoes: list[dict[str, object]] = []
    try:
        rows = conn.execute(
            """
            SELECT c.id, c.funcionario_id, c.mes, c.ano, c.motivo, c.status, c.criado_em, f.nome
            FROM contestacoes_espelho c
            LEFT JOIN funcionarios f ON f.id = c.funcionario_id
            WHERE c.mes=? AND c.ano=?
              AND c.status IN ('aberta', 'em_analise')
            ORDER BY c.criado_em DESC
            LIMIT 40
            """,
            (mes, ano),
        ).fetchall()
        for row in rows:
            contestacoes.append(
                {
                    "id": row["id"],
                    "funcionario_id": row["funcionario_id"],
                    "funcionario_nome": _nome_func(row),
                    "status": row["status"],
                    "motivo": str(row["motivo"] or "")[:160],
                    "criado_em": row["criado_em"],
                    "href": f"/relatorio/imprimir/{row['funcionario_id']}/{mes}/{ano}",
                }
            )
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "fechamento_guiado", "etapa": "justificativas"})
        pass

    assinaturas: list[dict[str, object]] = []
    try:
        rows = conn.execute(
            """
            SELECT f.id, f.nome
            FROM funcionarios f
            LEFT JOIN assinaturas_espelho_ponto a
              ON a.funcionario_id=f.id AND a.mes=? AND a.ano=?
            WHERE f.ativo=1
              AND COALESCE(f.assinatura_digital_ativa, 0)=1
              AND a.id IS NULL
            ORDER BY f.id
            LIMIT 40
            """,
            (mes, ano),
        ).fetchall()
        for row in rows:
            assinaturas.append(
                {
                    "funcionario_id": row["id"],
                    "funcionario_nome": _nome_func(row),
                    "detalhe": "Sem ciência digital",
                    "href": f"/relatorio/imprimir/{row['id']}/{mes}/{ano}",
                }
            )
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "fechamento_guiado", "etapa": "sem_ciencia"})
        pass

    return {
        "ponto_incompleto": ponto,
        "contestacoes": contestacoes,
        "assinaturas_pendentes": assinaturas,
    }


def _historico_reaberturas(
    conn: sqlite3.Connection, mes: int, ano: int
) -> list[dict[str, object]]:
    try:
        rows = conn.execute(
            """
            SELECT id, motivo, status_anterior, reaberto_por, reaberto_em
            FROM fechamento_reaberturas
            WHERE mes=? AND ano=?
            ORDER BY reaberto_em DESC, id DESC
            LIMIT 20
            """,
            (mes, ano),
        ).fetchall()
        return [_row_dict(row) for row in rows]
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "fechamento_guiado", "etapa": "lista_financeiros"})
        return []


def periodo_esta_fechado(mes: object, ano: object) -> bool:
    """True quando o fechamento guiado do periodo esta finalizado."""
    try:
        mes, ano = _validar_periodo(mes, ano)
    except ValueError:
        return False
    with _GET_CONN() as conn:
        row = conn.execute(
            "SELECT status FROM fechamento_mensal_guiado WHERE mes=? AND ano=?",
            (mes, ano),
        ).fetchone()
    return bool(row and str(row["status"] or "") == "fechado")


def assert_periodo_editavel(
    mes: object | None = None,
    ano: object | None = None,
    data: object | None = None,
) -> None:
    """Bloqueia alteracoes de ponto/vales em mes com fechamento guiado fechado."""
    if data and (mes is None or ano is None):
        try:
            parts = str(data)[:10].split("-")
            ano = int(parts[0])
            mes = int(parts[1])
        except Exception as exc:
            raise ValueError("Data invalida para validar fechamento.") from exc
    if mes is None or ano is None:
        return
    mes_validado, ano_validado = _validar_periodo(mes, ano)
    if periodo_esta_fechado(mes_validado, ano_validado):
        raise ValueError(
            f"Periodo {mes_validado:02d}/{ano_validado} esta fechado. "
            "Reabra o fechamento guiado com motivo para permitir alteracoes."
        )


def _detectar_etapas(
    conn: sqlite3.Connection, mes: int, ano: int
) -> dict[str, EtapaDetectada]:
    ponto_incompleto = _count_ponto_incompleto(conn, mes, ano)
    justificativas = _count_justificativas_pendentes(conn, mes, ano)
    contingencias = _count_contingencias_abertas(conn, mes, ano)
    assinaturas = _assinaturas_pendentes(conn, mes, ano)
    vales_total, vales_valor = _vales_resumo(conn, mes, ano)
    backup_ok, backup_detail = _backup_recente(conn)
    contestacoes = _count_contestacoes_abertas(conn, mes, ano)

    detected: dict[str, EtapaDetectada] = {
        "ponto_incompleto": {
            "status_detectado": "pendente" if ponto_incompleto else "ok",
            "total": ponto_incompleto,
            "detalhe": (
                f"{ponto_incompleto} registro(s) com entrada/saida incompleta."
                if ponto_incompleto
                else "Nenhum registro incompleto encontrado."
            ),
        },
        "justificativas_pendentes": {
            "status_detectado": "pendente" if justificativas else "ok",
            "total": justificativas,
            "detalhe": (
                f"{justificativas} justificativa(s) pendente(s)."
                if justificativas
                else "Sem justificativas pendentes no periodo."
            ),
        },
        "contingencias_abertas": {
            "status_detectado": "pendente" if contingencias else "ok",
            "total": contingencias,
            "detalhe": (
                f"{contingencias} contingencia(s) aberta(s) ou em revisao."
                if contingencias
                else "Sem contingencias abertas no periodo."
            ),
        },
        "assinaturas_espelho": {
            "status_detectado": "aviso" if assinaturas else "ok",
            "total": assinaturas,
            "detalhe": (
                f"{assinaturas} assinatura(s) de espelho pendente(s)."
                if assinaturas
                else "Assinaturas obrigatorias localizadas ou nao exigidas."
            ),
        },
        "vales_conferidos": {
            "status_detectado": "aviso" if vales_total else "ok",
            "total": vales_total,
            "detalhe": (
                f"{vales_total} vale(s) no periodo, total R$ {vales_valor:.2f}."
                if vales_total
                else "Sem vales/descontos no periodo."
            ),
        },
        "pacote_mensal": {
            "status_detectado": "aviso",
            "total": 1,
            "detalhe": "Baixe o pacote mensal ZIP antes de concluir o fechamento.",
        },
        "backup_recente": {
            "status_detectado": "ok" if backup_ok else "aviso",
            "total": 0 if backup_ok else 1,
            "detalhe": backup_detail,
        },
        "contestacoes_espelho": {
            "status_detectado": "pendente" if contestacoes else "ok",
            "total": contestacoes,
            "detalhe": (
                f"{contestacoes} contestacao(oes) de espelho em aberto."
                if contestacoes
                else "Nenhuma contestacao em aberto no periodo."
            ),
        },
    }
    return detected


def obter_fechamento_guiado(mes: object, ano: object) -> SnapshotFechamento:
    mes, ano = _validar_periodo(mes, ano)
    with _GET_CONN() as conn:
        fechamento = _get_or_create_fechamento(conn, mes, ano)
        manual = _manual_etapas(conn, mes, ano)
        detected = _detectar_etapas(conn, mes, ano)
        cockpit = _cockpit_itens(conn, mes, ano)
        historico_reaberturas = _historico_reaberturas(conn, mes, ano)
        conn.commit()

    etapas: list[dict[str, object]] = []
    bloqueios: list[dict[str, object]] = []
    for definition in ETAPAS_FECHAMENTO:
        key = definition["key"]
        manual_item = manual.get(key, {})
        detected_item = detected.get(key) or {
            "status_detectado": "ok",
            "total": 0,
            "detalhe": "",
        }
        manual_status = manual_item.get("status") or "pendente"
        resolvida_manual = manual_status in {"conferido", "dispensado"}
        efetivo = "conferido" if resolvida_manual else detected_item["status_detectado"]
        etapa: dict[str, object] = {
            **definition,
            **detected_item,
            "status_manual": manual_status,
            "status": efetivo,
            "comentario": manual_item.get("comentario") or "",
            "atualizado_por": manual_item.get("atualizado_por") or "",
            "atualizado_em": manual_item.get("atualizado_em") or "",
        }
        if (
            definition["critica"]
            and detected_item["status_detectado"] != "ok"
            and not resolvida_manual
        ):
            bloqueios.append(etapa)
        etapas.append(etapa)

    return {
        "periodo": {"mes": mes, "ano": ano, "label": f"{mes:02d}/{ano}"},
        "fechamento": fechamento,
        "etapas": etapas,
        "bloqueios": bloqueios,
        "pode_finalizar": not bloqueios
        and str(fechamento.get("status") or "") != "fechado",
        "mes_bloqueado_edicao": str(fechamento.get("status") or "") == "fechado",
        "cockpit": cockpit,
        "historico_reaberturas": historico_reaberturas,
    }


def atualizar_etapa_fechamento(
    mes: object,
    ano: object,
    etapa_key: str,
    status: object,
    comentario: object = "",
    usuario: str = "system",
) -> SnapshotFechamento:
    mes, ano = _validar_periodo(mes, ano)
    if etapa_key not in {item["key"] for item in ETAPAS_FECHAMENTO}:
        raise ValueError("Etapa de fechamento invalida.")
    status = str(status or "").strip()
    if status not in STATUS_ETAPA:
        raise ValueError("Status de etapa invalido.")
    if periodo_esta_fechado(mes, ano):
        raise ValueError("Periodo fechado. Reabra o fechamento para alterar etapas.")
    now = _now_iso()
    with _GET_CONN() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _get_or_create_fechamento(conn, mes, ano)
        conn.execute(
            """
            INSERT INTO fechamento_mensal_etapas (
                mes, ano, etapa_key, status, comentario, atualizado_por, atualizado_em
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(mes, ano, etapa_key) DO UPDATE SET
                status=excluded.status,
                comentario=excluded.comentario,
                atualizado_por=excluded.atualizado_por,
                atualizado_em=excluded.atualizado_em
            """,
            (mes, ano, etapa_key, status, str(comentario or "")[:1200], usuario, now),
        )
        conn.execute(
            """
            UPDATE fechamento_mensal_guiado
            SET status=CASE WHEN status='fechado' THEN status ELSE 'em_conferencia' END,
                atualizado_em=?
            WHERE mes=? AND ano=?
            """,
            (now, mes, ano),
        )
        _LOG_ACAO(
            usuario,
            "FECHAMENTO_GUIADO_ETAPA",
            "fechamento_mensal_etapas",
            detalhes={
                "mes": mes,
                "ano": ano,
                "etapa_key": etapa_key,
                "status": status,
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
    return obter_fechamento_guiado(mes, ano)


def finalizar_fechamento_guiado(
    mes: object,
    ano: object,
    usuario: str = "system",
    observacao: object = "",
) -> SnapshotFechamento:
    snapshot = obter_fechamento_guiado(mes, ano)
    if snapshot["bloqueios"]:
        raise ValueError("Existem etapas criticas pendentes antes do fechamento.")
    if str(snapshot["fechamento"].get("status") or "") == "fechado":
        raise ValueError("Este periodo ja esta fechado.")
    mes = snapshot["periodo"]["mes"]
    ano = snapshot["periodo"]["ano"]
    now = _now_iso()
    funcs: list[sqlite3.Row]
    with _GET_CONN() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _get_or_create_fechamento(conn, mes, ano)
        conn.execute(
            """
            UPDATE fechamento_mensal_guiado
            SET status='fechado',
                observacao=?,
                fechado_por=?,
                fechado_em=?,
                atualizado_em=?
            WHERE mes=? AND ano=?
            """,
            (str(observacao or "")[:1200], usuario or "system", now, now, mes, ano),
        )
        # Funcionarios com ciencia digital ativa: notificar espelho disponivel
        try:
            funcs = conn.execute("""
                SELECT id FROM funcionarios
                WHERE ativo=1 AND COALESCE(assinatura_digital_ativa, 0)=1
                """).fetchall()
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "fechamento_guiado", "etapa": "selecao_funcs"})
            funcs = []
        _LOG_ACAO(
            usuario,
            "FECHAMENTO_GUIADO_FINALIZADO",
            "fechamento_mensal_guiado",
            detalhes={"mes": mes, "ano": ano},
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()

    try:
        import servicos.push_notification_service as push_notification_service

        notify_espelho_disponivel = cast(
            Callable[[int, int, int], object],
            push_notification_service.notify_espelho_disponivel,
        )

        for row in funcs:
            with contextlib.suppress(Exception):
                notify_espelho_disponivel(_to_int(row["id"]), mes, ano)
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "fechamento_guiado", "etapa": "notificacao"})
        pass
    return obter_fechamento_guiado(mes, ano)


def reabrir_fechamento_guiado(
    mes: object,
    ano: object,
    usuario: str = "system",
    observacao: object = "",
) -> SnapshotFechamento:
    mes, ano = _validar_periodo(mes, ano)
    motivo = str(observacao or "").strip()
    if len(motivo) < 8:
        raise ValueError(
            "Informe o motivo da reabertura (minimo 8 caracteres). "
            "A reabertura fica registrada na trilha de auditoria."
        )
    now = _now_iso()
    with _GET_CONN() as conn:
        conn.execute("BEGIN IMMEDIATE")
        fechamento = _get_or_create_fechamento(conn, mes, ano)
        status_anterior = str(fechamento.get("status") or "aberto")
        if status_anterior != "fechado":
            raise ValueError("Somente periodos finalizados podem ser reabertos.")
        conn.execute(
            """
            UPDATE fechamento_mensal_guiado
            SET status='reaberto',
                observacao=?,
                reaberto_por=?,
                reaberto_em=?,
                atualizado_em=?
            WHERE mes=? AND ano=?
            """,
            (motivo[:1200], usuario or "system", now, now, mes, ano),
        )
        conn.execute(
            """
            INSERT INTO fechamento_reaberturas (
                mes, ano, motivo, status_anterior, reaberto_por, reaberto_em
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (mes, ano, motivo[:1200], status_anterior, usuario or "system", now),
        )
        _LOG_ACAO(
            usuario,
            "FECHAMENTO_GUIADO_REABERTO",
            "fechamento_mensal_guiado",
            detalhes={"mes": mes, "ano": ano, "motivo": motivo[:1200]},
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
    return obter_fechamento_guiado(mes, ano)
