from __future__ import annotations

import calendar
import json
import sqlite3
from collections import Counter
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager, suppress
from datetime import date, datetime, time, timedelta
from typing import TypedDict, cast

import nucleo.access_scope as access_scope
import nucleo.field_crypto as field_crypto
import servicos.tablet_piloto_db as tablet_piloto_db
from nucleo.database import get_conn


class TimelineEvent(TypedDict):
    id: str
    quando: str
    data: str
    categoria: str
    titulo: str
    detalhe: str
    origem: str
    severidade: str
    usuario: str
    referencia: str


class PeriodInfo(TypedDict):
    modo: str
    inicio: str
    fim: str
    label: str


JsonObject = dict[str, object]
can_access_employee = cast(
    Callable[[sqlite3.Connection, int], bool],
    access_scope.can_access_employee,
)
decrypt_decimal = cast(
    Callable[[object], object], field_crypto.decrypt_decimal
)
decrypt_funcionario = cast(
    Callable[[sqlite3.Row | None], JsonObject | None],
    field_crypto.decrypt_funcionario,
)
decrypt_json = cast(Callable[..., object], field_crypto.decrypt_json)
decrypt_text = cast(Callable[[object], str], field_crypto.decrypt_text)
get_tablet_conn = cast(
    Callable[[], AbstractContextManager[sqlite3.Connection]],
    tablet_piloto_db.get_tablet_conn,
)

MESES_PT = [
    "",
    "Janeiro",
    "Fevereiro",
    "Marco",
    "Abril",
    "Maio",
    "Junho",
    "Julho",
    "Agosto",
    "Setembro",
    "Outubro",
    "Novembro",
    "Dezembro",
]


class FuncionarioTimelineService:
    """Consolida eventos operacionais sensiveis de um funcionario."""

    def obter_timeline_funcionario(
        self,
        funcionario_id: int | str,
        mes: int | None = None,
        ano: int | None = None,
        limite: int = 120,
        limite_meses: int = 1,
    ) -> JsonObject | None:
        fid = int(funcionario_id)
        limite = max(1, min(int(limite or 120), 300))
        inicio, fim, periodo = self._periodo(mes, ano, limite_meses)

        with get_conn() as conn:
            if not can_access_employee(conn, fid):
                return None
            funcionario = self._get_funcionario(conn, fid)
            if not funcionario:
                return None

            eventos: list[TimelineEvent] = []
            self._adicionar_evento_cadastro_base(eventos, funcionario, inicio, fim)
            self._adicionar_registros_ponto(conn, eventos, fid, inicio, fim)
            self._adicionar_integridade_ponto(conn, eventos, fid, inicio, fim)
            self._adicionar_justificativas(conn, eventos, fid, inicio, fim)
            self._adicionar_vales(conn, eventos, fid, inicio, fim)
            self._adicionar_documentos(conn, eventos, fid, inicio, fim, mes, ano)
            self._adicionar_assinaturas(conn, eventos, fid, inicio, fim, mes, ano)
            self._adicionar_fechamentos(conn, eventos, fid, inicio, fim, mes, ano)
            self._adicionar_auditoria(conn, eventos, fid, inicio, fim)

        self._adicionar_eventos_tablet(eventos, fid, inicio, fim)

        eventos = sorted(
            eventos,
            key=lambda item: (
                self._parse_dt(item.get("quando")),
                str(item.get("id") or ""),
            ),
            reverse=True,
        )[:limite]
        resumo: Counter[str] = Counter(item["categoria"] for item in eventos)

        return {
            "funcionario": {
                "id": funcionario["id"],
                "nome": funcionario.get("nome", ""),
                "cargo": funcionario.get("cargo", ""),
                "departamento": funcionario.get("departamento", ""),
                "status": funcionario.get("status", ""),
            },
            "periodo": periodo,
            "resumo": {
                "total": len(eventos),
                "por_categoria": dict(sorted(resumo.items())),
            },
            "eventos": eventos,
        }

    def _periodo(
        self, mes: int | None, ano: int | None, limite_meses: int
    ) -> tuple[date, date, PeriodInfo]:
        hoje = date.today()
        if mes and ano:
            mes = int(mes)
            ano = int(ano)
            inicio = date(ano, mes, 1)
            fim = self._add_months(inicio, 1)
            return (
                inicio,
                fim,
                {
                    "modo": "mensal",
                    "inicio": inicio.isoformat(),
                    "fim": (fim - self._one_day()).isoformat(),
                    "label": f"{MESES_PT[mes]}/{ano}",
                },
            )

        limite_meses = max(1, min(int(limite_meses or 1), 24))
        inicio = self._add_months(date(hoje.year, hoje.month, 1), -(limite_meses - 1))
        fim = self._add_months(date(hoje.year, hoje.month, 1), 1)
        return (
            inicio,
            fim,
            {
                "modo": "recente",
                "inicio": inicio.isoformat(),
                "fim": (fim - self._one_day()).isoformat(),
                "label": (
                    "Ultimo mes"
                    if limite_meses == 1
                    else f"Ultimos {limite_meses} meses"
                ),
            },
        )

    @staticmethod
    def _one_day() -> timedelta:
        return timedelta(days=1)

    @staticmethod
    def _add_months(value: date, months: int) -> date:
        month_index = value.month - 1 + months
        year = value.year + month_index // 12
        month = month_index % 12 + 1
        day = min(value.day, calendar.monthrange(year, month)[1])
        return date(year, month, day)

    @staticmethod
    def _get_funcionario(conn: sqlite3.Connection, fid: int) -> JsonObject | None:
        row = conn.execute("SELECT * FROM funcionarios WHERE id=?", (fid,)).fetchone()
        return decrypt_funcionario(row)

    @staticmethod
    def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        return bool(row)

    @staticmethod
    def _column_exists(
        conn: sqlite3.Connection, table_name: str, column_name: str
    ) -> bool:
        try:
            rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "timeline", "etapa": "column_exists"})
            return False
        return any(row["name"] == column_name for row in rows)

    @staticmethod
    def _parse_dt(value: object) -> datetime:
        if not value:
            return datetime.min
        text = str(value).replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
            return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed
        except ValueError:
            try:
                return datetime.combine(date.fromisoformat(text[:10]), time.min)
            except ValueError:
                return datetime.min

    @staticmethod
    def _in_period(value: object, inicio: date, fim: date) -> bool:
        parsed = FuncionarioTimelineService._parse_dt(value)
        if parsed == datetime.min:
            return False
        dia = parsed.date()
        return inicio <= dia < fim

    @staticmethod
    def _event(
        event_id: object,
        quando: object,
        categoria: str,
        titulo: object,
        detalhe: object = "",
        origem: object = "",
        severidade: str = "info",
        usuario: object = "",
        referencia: object = "",
    ) -> TimelineEvent:
        parsed = FuncionarioTimelineService._parse_dt(quando)
        data = parsed.date().isoformat() if parsed != datetime.min else ""
        return {
            "id": str(event_id),
            "quando": str(quando or data),
            "data": data,
            "categoria": categoria,
            "titulo": str(titulo),
            "detalhe": str(detalhe or ""),
            "origem": FuncionarioTimelineService._origem_legivel(origem),
            "severidade": severidade,
            "usuario": FuncionarioTimelineService._usuario_legivel(usuario),
            "referencia": str(referencia or ""),
        }

    @staticmethod
    def _formatar_data_br(value: object) -> str:
        if not value:
            return ""
        text = str(value)[:10]
        try:
            parsed = date.fromisoformat(text)
            return parsed.strftime("%d/%m/%Y")
        except ValueError:
            return str(value)

    @staticmethod
    def _formatar_moeda(value: object) -> str:
        try:
            return (
                f"R$ {float(str(value or 0)):,.2f}".replace(",", "X")
                .replace(".", ",")
                .replace("X", ".")
            )
        except (TypeError, ValueError):
            return "R$ 0,00"

    @staticmethod
    def _origem_legivel(origem: object) -> str:
        text = str(origem or "").strip()
        labels = {
            "auditoria_log": "Auditoria do sistema",
            "assinaturas_espelho_ponto": "Assinatura do ponto",
            "documentos_conferencias": "Documentos",
            "fechamentos_mensais": "Fechamento mensal",
            "funcionarios": "Cadastro",
            "justificativas_ponto": "Justificativas",
            "ponto_integridade_log": "Conferência automática",
            "registros_ponto": "Registro de ponto",
            "tablet_auditoria": "Tablet fixo",
            "tablet_batidas": "Tablet fixo",
            "tablet_biometrias": "Cadastro facial",
            "vales": "Vales",
            "system": "Sistema automático",
            "sistema": "Sistema automático",
        }
        return labels.get(text, text.replace("_", " ").strip().title())

    @staticmethod
    def _usuario_legivel(usuario: object) -> str:
        text = str(usuario or "").strip()
        if not text:
            return ""
        if text.lower() in {"system", "sistema"}:
            return "Sistema automático"
        return text

    @staticmethod
    def _acao_legivel(acao: object) -> str:
        text = str(acao or "").strip().lower().replace("_", " ")
        labels = {
            "insert": "criação",
            "inserir": "criação",
            "registrar": "registro",
            "update": "edição",
            "atualizar": "edição",
            "delete": "exclusão",
            "excluir": "exclusão",
            "login": "login",
            "logout": "logout",
        }
        return labels.get(text, text or "alteração")

    @staticmethod
    def _campo_legivel(campo: object) -> str:
        text = str(campo or "").strip()
        key = text.lower().replace("_", "")
        labels = {
            "entrada1": "entrada 1",
            "saida1": "saída 1",
            "entrada2": "entrada 2",
            "saida2": "saída 2",
            "entrada3": "entrada 3",
            "saida3": "saída 3",
            "status": "status",
            "statusdia": "status",
            "observacao": "observação",
            "valorhora": "valor por hora",
            "salariomensal": "salário mensal",
            "departamento": "setor",
        }
        return labels.get(key, text.replace("_", " "))

    @staticmethod
    def _horarios(row: sqlite3.Row) -> list[str]:
        campos = ("entrada1", "saida1", "entrada2", "saida2", "entrada3", "saida3")
        return [str(row[c] or "") for c in campos if str(row[c] or "").strip()]

    def _adicionar_evento_cadastro_base(
        self,
        eventos: list[TimelineEvent],
        funcionario: Mapping[str, object],
        inicio: date,
        fim: date,
    ) -> None:
        admissao = funcionario.get("data_admissao")
        if not admissao or not self._in_period(admissao, inicio, fim):
            return
        eventos.append(
            self._event(
                f"funcionario-base-{funcionario['id']}",
                admissao,
                "cadastro",
                "Funcionário admitido",
                "Data de admissão registrada no cadastro.",
                "funcionarios",
                "info",
            )
        )

    def _adicionar_registros_ponto(
        self,
        conn: sqlite3.Connection,
        eventos: list[TimelineEvent],
        fid: int,
        inicio: date,
        fim: date,
    ) -> None:
        rows = conn.execute(
            """
            SELECT id, data, entrada1, saida1, entrada2, saida2, entrada3, saida3,
                   status_dia, total_horas, horas_extras, horas_falta,
                   horas_extras_100, observacao
            FROM registros_ponto
            WHERE funcionario_id=? AND data>=? AND data<?
            ORDER BY data DESC
            """,
            (fid, inicio.isoformat(), fim.isoformat()),
        ).fetchall()
        for row in rows:
            horarios = self._horarios(row)
            partes: list[str] = []
            if horarios:
                partes.append("Horários: " + ", ".join(horarios))
            if row["status_dia"] and row["status_dia"] != "Trabalho":
                partes.append(f"Status: {row['status_dia']}")
            if row["observacao"]:
                partes.append(f"Obs.: {row['observacao']}")
            severidade = "warning" if row["horas_falta"] else "info"
            eventos.append(
                self._event(
                    f"ponto-{row['id']}",
                    row["data"],
                    "ponto",
                    "Registro de ponto do dia",
                    " | ".join(partes) or "Dia registrado sem observação.",
                    "registros_ponto",
                    severidade,
                    referencia=row["id"],
                )
            )

    def _adicionar_integridade_ponto(
        self,
        conn: sqlite3.Connection,
        eventos: list[TimelineEvent],
        fid: int,
        inicio: date,
        fim: date,
    ) -> None:
        if not self._table_exists(conn, "ponto_integridade_log"):
            return
        rows = conn.execute(
            """
            SELECT id, registro_ponto_id, data, acao, usuario, created_at
            FROM ponto_integridade_log
            WHERE funcionario_id=? AND data>=? AND data<?
            ORDER BY created_at DESC, id DESC
            LIMIT 80
            """,
            (fid, inicio.isoformat(), fim.isoformat()),
        ).fetchall()
        for row in rows:
            acao = str(row["acao"] or "alteracao").replace("_", " ").title()
            eventos.append(
                self._event(
                    f"integridade-ponto-{row['id']}",
                    row["created_at"] or row["data"],
                    "ponto",
                    "Ponto conferido pelo sistema",
                    f"Dia {self._formatar_data_br(row['data'])}. Conferência automática após {self._acao_legivel(acao)}.",
                    "ponto_integridade_log",
                    "info",
                    usuario=row["usuario"],
                    referencia=row["registro_ponto_id"],
                )
            )

    def _adicionar_justificativas(
        self,
        conn: sqlite3.Connection,
        eventos: list[TimelineEvent],
        fid: int,
        inicio: date,
        fim: date,
    ) -> None:
        rows = conn.execute(
            """
            SELECT id, data, tipo, descricao, status, anexo_path, criado_por,
                   criado_em, atualizado_em
            FROM justificativas_ponto
            WHERE funcionario_id=? AND data>=? AND data<?
            ORDER BY data DESC, id DESC
            """,
            (fid, inicio.isoformat(), fim.isoformat()),
        ).fetchall()
        for row in rows:
            status = str(row["status"] or "pendente").lower()
            severidade = (
                "success"
                if status == "aprovado"
                else "danger" if status == "recusado" else "warning"
            )
            detalhe = row["descricao"] or ""
            if row["anexo_path"]:
                detalhe = (detalhe + " | " if detalhe else "") + "Anexo vinculado."
            eventos.append(
                self._event(
                    f"justificativa-{row['id']}",
                    row["atualizado_em"] or row["criado_em"] or row["data"],
                    "justificativa",
                    f"Justificativa {row['tipo']} - {status}",
                    detalhe,
                    "justificativas_ponto",
                    severidade,
                    usuario=row["criado_por"],
                    referencia=row["id"],
                )
            )

    def _adicionar_vales(
        self,
        conn: sqlite3.Connection,
        eventos: list[TimelineEvent],
        fid: int,
        inicio: date,
        fim: date,
    ) -> None:
        rows = conn.execute(
            """
            SELECT id, data, valor, descricao, mes_desconto, ano_desconto
            FROM vales
            WHERE funcionario_id=? AND data>=? AND data<?
            ORDER BY data DESC, id DESC
            """,
            (fid, inicio.isoformat(), fim.isoformat()),
        ).fetchall()
        for row in rows:
            valor = decrypt_decimal(row["valor"])
            descricao = decrypt_text(row["descricao"])
            eventos.append(
                self._event(
                    f"vale-{row['id']}",
                    row["data"],
                    "financeiro",
                    "Vale lançado",
                    f"{self._formatar_moeda(valor)} - {descricao or 'Sem descrição'}",
                    "vales",
                    "warning",
                    referencia=row["id"],
                )
            )

    def _adicionar_documentos(
        self,
        conn: sqlite3.Connection,
        eventos: list[TimelineEvent],
        fid: int,
        inicio: date,
        fim: date,
        mes: int | None,
        ano: int | None,
    ) -> None:
        if not self._table_exists(conn, "documentos_conferencias"):
            return
        if mes and ano:
            rows = conn.execute(
                """
                SELECT id, tipo, mes, ano, escopo, status, detalhe, referencia,
                       criado_por, criado_em, atualizado_em
                FROM documentos_conferencias
                WHERE funcionario_id=? AND (
                    (mes=? AND ano=?) OR (date(criado_em)>=? AND date(criado_em)<?)
                )
                ORDER BY atualizado_em DESC, id DESC
                """,
                (fid, int(mes), int(ano), inicio.isoformat(), fim.isoformat()),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, tipo, mes, ano, escopo, status, detalhe, referencia,
                       criado_por, criado_em, atualizado_em
                FROM documentos_conferencias
                WHERE funcionario_id=? AND date(criado_em)>=? AND date(criado_em)<?
                ORDER BY atualizado_em DESC, id DESC
                """,
                (fid, inicio.isoformat(), fim.isoformat()),
            ).fetchall()
        for row in rows:
            status = str(row["status"] or "conferido").lower()
            eventos.append(
                self._event(
                    f"documento-{row['id']}",
                    row["atualizado_em"] or row["criado_em"],
                    "documento",
                    f"Documento {row['tipo']} - {status}",
                    row["detalhe"] or row["referencia"] or "Conferência documental.",
                    "documentos_conferencias",
                    "success" if status == "conferido" else "warning",
                    usuario=row["criado_por"],
                    referencia=row["id"],
                )
            )

    def _adicionar_assinaturas(
        self,
        conn: sqlite3.Connection,
        eventos: list[TimelineEvent],
        fid: int,
        inicio: date,
        fim: date,
        mes: int | None,
        ano: int | None,
    ) -> None:
        if not self._table_exists(conn, "assinaturas_espelho_ponto"):
            return
        rows = self._rows_periodo_mensal(
            conn,
            "assinaturas_espelho_ponto",
            "assinado_em",
            fid,
            inicio,
            fim,
            mes,
            ano,
            "id, mes, ano, assinado_por, assinado_role, assinado_em, observacao",
        )
        for row in rows:
            eventos.append(
                self._event(
                    f"assinatura-{row['id']}",
                    row["assinado_em"],
                    "aprovacao",
                    f"Espelho de ponto assinado - {row['mes']:02d}/{row['ano']}",
                    row["observacao"] or f"Assinado por {row['assinado_por']}.",
                    "assinaturas_espelho_ponto",
                    "success",
                    usuario=row["assinado_por"],
                    referencia=row["id"],
                )
            )

    def _adicionar_fechamentos(
        self,
        conn: sqlite3.Connection,
        eventos: list[TimelineEvent],
        fid: int,
        inicio: date,
        fim: date,
        mes: int | None,
        ano: int | None,
    ) -> None:
        if not self._table_exists(conn, "fechamentos_mensais"):
            return
        rows = self._rows_periodo_mensal(
            conn,
            "fechamentos_mensais",
            "atualizado_em",
            fid,
            inicio,
            fim,
            mes,
            ano,
            "id, mes, ano, valor_liquido, status, observacao, criado_por, atualizado_em",
        )
        for row in rows:
            status = str(row["status"] or "aberto").lower()
            eventos.append(
                self._event(
                    f"fechamento-{row['id']}",
                    row["atualizado_em"],
                    "aprovacao",
                    f"Fechamento mensal {status} - {row['mes']:02d}/{row['ano']}",
                    row["observacao"]
                    or f"Valor líquido: {self._formatar_moeda(row['valor_liquido'])}",
                    "fechamentos_mensais",
                    (
                        "success"
                        if status in {"fechado", "pago", "concluido"}
                        else "warning"
                    ),
                    usuario=row["criado_por"],
                    referencia=row["id"],
                )
            )

    def _rows_periodo_mensal(
        self,
        conn: sqlite3.Connection,
        table: str,
        date_column: str,
        fid: int,
        inicio: date,
        fim: date,
        mes: int | None,
        ano: int | None,
        columns: str,
    ) -> list[sqlite3.Row]:
        if mes and ano:
            return conn.execute(
                f"""
                SELECT {columns}
                FROM {table}
                WHERE funcionario_id=? AND (
                    (mes=? AND ano=?) OR (date({date_column})>=? AND date({date_column})<?)
                )
                ORDER BY {date_column} DESC, id DESC
                """,
                (fid, int(mes), int(ano), inicio.isoformat(), fim.isoformat()),
            ).fetchall()
        return conn.execute(
            f"""
            SELECT {columns}
            FROM {table}
            WHERE funcionario_id=?
              AND printf('%04d-%02d-01', ano, mes)>=?
              AND printf('%04d-%02d-01', ano, mes)<?
            ORDER BY {date_column} DESC, id DESC
            """,
            (fid, inicio.isoformat(), fim.isoformat()),
        ).fetchall()

    def _adicionar_auditoria(
        self,
        conn: sqlite3.Connection,
        eventos: list[TimelineEvent],
        fid: int,
        inicio: date,
        fim: date,
    ) -> None:
        rows = conn.execute(
            """
            SELECT id, usuario, acao, tabela, registro_id, detalhes, data_hora
            FROM auditoria_log
            WHERE date(data_hora)>=? AND date(data_hora)<?
            ORDER BY data_hora DESC, id DESC
            LIMIT 300
            """,
            (inicio.isoformat(), fim.isoformat()),
        ).fetchall()
        for row in rows:
            detalhes = self._decode_json(row["detalhes"])
            if not self._auditoria_pertence_funcionario(row, detalhes, fid):
                continue
            categoria, titulo, detalhe, severidade = self._formatar_auditoria(
                row, detalhes
            )
            eventos.append(
                self._event(
                    f"auditoria-{row['id']}",
                    row["data_hora"],
                    categoria,
                    titulo,
                    detalhe,
                    "auditoria_log",
                    severidade,
                    usuario=row["usuario"],
                    referencia=row["registro_id"],
                )
            )

    def _decode_json(self, value: object) -> JsonObject:
        try:
            decoded = decrypt_json(value, default={})
            if isinstance(decoded, dict):
                raw = cast(dict[object, object], decoded)
                return {str(key): item for key, item in raw.items()}
            return {}
        except Exception:
            try:
                text = decrypt_text(value)
                if not text:
                    return {}
                loaded: object = json.loads(text)
                if not isinstance(loaded, dict):
                    return {}
                raw = cast(dict[object, object], loaded)
                return {str(key): item for key, item in raw.items()}
            except Exception as exc:
                # L3: log detalhado do erro (mensagem ao usuario preservada).
                from nucleo.error_logger import log_exception
                log_exception(exc, {"origem": "timeline", "etapa": "parse_detalhes"})
                return {}

    @staticmethod
    def _auditoria_pertence_funcionario(
        row: sqlite3.Row, detalhes: Mapping[str, object], fid: int
    ) -> bool:
        if row["tabela"] == "funcionarios" and str(row["registro_id"] or "") == str(
            fid
        ):
            return True
        try:
            if int(str(detalhes.get("funcionario_id") or 0)) == fid:
                return True
        except (TypeError, ValueError):
            pass
        registro_id = str(row["registro_id"] or "")
        return row["tabela"] == "registros_ponto" and registro_id.startswith(f"{fid}_")

    @staticmethod
    def _formatar_auditoria(
        row: sqlite3.Row, detalhes: Mapping[str, object]
    ) -> tuple[str, str, str, str]:
        tabela = row["tabela"] or "registro"
        acao = FuncionarioTimelineService._acao_legivel(row["acao"])
        if tabela == "funcionarios":
            campos_value = detalhes.get("campos_alterados") or detalhes.get("campos")
            if isinstance(campos_value, list):
                campos_lista = cast(list[object], campos_value)
                campos_txt = ", ".join(
                    FuncionarioTimelineService._campo_legivel(campo)
                    for campo in campos_lista
                )
            else:
                campos_txt = str(campos_value or "")
            return (
                "cadastro",
                "Cadastro do funcionário alterado",
                f"Campos alterados: {campos_txt or 'cadastro'}",
                "warning",
            )
        if tabela == "registros_ponto":
            data = detalhes.get("data") or ""
            alteracoes_value = detalhes.get("alteracoes")
            if isinstance(alteracoes_value, list) and alteracoes_value:
                alteracoes = cast(list[object], alteracoes_value)
                campos_itens: list[str] = []
                for item in alteracoes[:4]:
                    if isinstance(item, Mapping):
                        item_map = cast(Mapping[str, object], item)
                        campos_itens.append(
                            FuncionarioTimelineService._campo_legivel(
                                item_map.get("label") or item_map.get("campo")
                            )
                        )
                campos = ", ".join(campos_itens)
                return (
                    "ponto",
                    "Ponto editado manualmente",
                    f"Dia {FuncionarioTimelineService._formatar_data_br(data)}. Campos: {campos}",
                    "warning",
                )
            return (
                "ponto",
                "Ponto editado manualmente",
                f"Dia {FuncionarioTimelineService._formatar_data_br(data)}. Status: {detalhes.get('status') or 'sem status'}",
                "warning",
            )
        if tabela == "vales":
            return (
                "financeiro",
                "Vale alterado",
                f"Movimento financeiro registrado: {acao}.",
                "warning",
            )
        origem = FuncionarioTimelineService._origem_legivel(tabela) or "Sistema"
        return "auditoria", f"{origem} registrado", f"Ação: {acao}.", "info"

    def _adicionar_eventos_tablet(
        self,
        eventos: list[TimelineEvent],
        fid: int,
        inicio: date,
        fim: date,
    ) -> None:
        try:
            with get_tablet_conn() as conn:
                self._adicionar_tablet_biometrias(conn, eventos, fid, inicio, fim)
                self._adicionar_tablet_batidas(conn, eventos, fid, inicio, fim)
                self._adicionar_tablet_auditoria(conn, eventos, fid, inicio, fim)
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "timeline", "etapa": "eventos_tablet"})
            return

    def _adicionar_tablet_biometrias(
        self,
        conn: sqlite3.Connection,
        eventos: list[TimelineEvent],
        fid: int,
        inicio: date,
        fim: date,
    ) -> None:
        if not self._table_exists(conn, "tablet_biometrias"):
            return
        rows = conn.execute(
            """
            SELECT id, status, origem_cadastro, criado_em, atualizado_em,
                   excluido_em, prova_vida_status
            FROM tablet_biometrias
            WHERE funcionario_id_sistema=?
            ORDER BY atualizado_em DESC, id DESC
            """,
            (fid,),
        ).fetchall()
        for row in rows:
            quando = row["excluido_em"] or row["atualizado_em"] or row["criado_em"]
            if not self._in_period(quando, inicio, fim):
                continue
            status = str(row["status"] or "ativo").lower()
            titulo = (
                "Biometria facial removida"
                if row["excluido_em"] or status == "excluido"
                else "Biometria facial atualizada"
            )
            eventos.append(
                self._event(
                    f"tablet-biometria-{row['id']}",
                    quando,
                    "biometria",
                    titulo,
                    f"Cadastro: {self._origem_legivel(row['origem_cadastro'] or 'sistema')}. Prova de vida: {row['prova_vida_status'] or 'não informada'}.",
                    "tablet_biometrias",
                    "danger" if "excl" in status else "success",
                    referencia=row["id"],
                )
            )

    def _adicionar_tablet_batidas(
        self,
        conn: sqlite3.Connection,
        eventos: list[TimelineEvent],
        fid: int,
        inicio: date,
        fim: date,
    ) -> None:
        if not self._table_exists(conn, "tablet_batidas"):
            return
        rows = conn.execute(
            """
            SELECT id, uuid_batida, dispositivo_id, data_hora_local,
                   validacao_status, modo, status_sync, status_revisao,
                   origem, horario_suspeito, motivo_rejeicao, observacao,
                   status_aplicacao, aplicado_principal_em
            FROM tablet_batidas
            WHERE funcionario_id_sistema=? AND date(data_hora_local)>=? AND date(data_hora_local)<?
            ORDER BY data_hora_local DESC, id DESC
            LIMIT 100
            """,
            (fid, inicio.isoformat(), fim.isoformat()),
        ).fetchall()
        for row in rows:
            status = str(
                row["status_revisao"] or row["validacao_status"] or "pendente"
            ).lower()
            severidade = (
                "danger"
                if status in {"rejeitada", "recusada", "rejeitado"}
                else (
                    "warning"
                    if "pendente" in status or row["horario_suspeito"]
                    else "success"
                )
            )
            status_label = status.replace("_", " ")
            detalhe_partes = [
                f"Dispositivo {row['dispositivo_id']}",
                f"Modo: {row['modo'] or 'não informado'}",
                f"Envio: {row['status_sync'] or 'não informado'}",
            ]
            if row["motivo_rejeicao"]:
                detalhe_partes.append(f"Motivo: {row['motivo_rejeicao']}")
            if row["observacao"]:
                detalhe_partes.append(f"Obs.: {row['observacao']}")
            eventos.append(
                self._event(
                    f"tablet-batida-{row['id']}",
                    row["aplicado_principal_em"] or row["data_hora_local"],
                    "aprovacao",
                    f"Batida do tablet {status_label}",
                    ". ".join(detalhe_partes),
                    "tablet_batidas",
                    severidade,
                    referencia=row["uuid_batida"],
                )
            )

    def _adicionar_tablet_auditoria(
        self,
        conn: sqlite3.Connection,
        eventos: list[TimelineEvent],
        fid: int,
        inicio: date,
        fim: date,
    ) -> None:
        if not self._table_exists(conn, "tablet_auditoria"):
            return
        rows = conn.execute(
            """
            SELECT id, entidade, entidade_id, acao, detalhes_json, origem, criado_em
            FROM tablet_auditoria
            WHERE date(criado_em)>=? AND date(criado_em)<?
            ORDER BY criado_em DESC, id DESC
            LIMIT 200
            """,
            (inicio.isoformat(), fim.isoformat()),
        ).fetchall()
        for row in rows:
            detalhes = self._safe_json(row["detalhes_json"])
            entidade = str(row["entidade"] or "")
            entidade_id = str(row["entidade_id"] or "")
            pertence = entidade_id == str(fid) and entidade in {
                "funcionario",
                "biometria",
            }
            with suppress(TypeError, ValueError):
                pertence = (
                    pertence
                    or int(
                        str(
                            detalhes.get("funcionario_id")
                        or detalhes.get("funcionario_id_sistema")
                        or 0
                        )
                    )
                    == fid
                )
            if not pertence:
                continue
            acao_raw = str(row["acao"] or "alteracao").replace("_", " ").strip().lower()
            categoria = (
                "biometria"
                if entidade == "biometria"
                else (
                    "ponto"
                    if entidade == "batida"
                    else "cadastro" if entidade == "funcionario" else "auditoria"
                )
            )
            entidade_label = {
                "batida": "Batida do ponto",
                "biometria": "Biometria facial",
                "funcionario": "Cadastro do funcionário",
            }.get(entidade, "Registro")
            titulo = (
                f"{entidade_label} registrada no tablet"
                if acao_raw in {"registrar", "insert", "inserir"}
                else f"{entidade_label} atualizada no tablet"
            )
            detalhe = "Evento automático recebido do tablet fixo."
            eventos.append(
                self._event(
                    f"tablet-auditoria-{row['id']}",
                    row["criado_em"],
                    categoria,
                    titulo,
                    detalhe,
                    "tablet_auditoria",
                    "warning",
                    usuario=row["origem"],
                    referencia=entidade_id,
                )
            )

    @staticmethod
    def _safe_json(value: object) -> JsonObject:
        if not isinstance(value, (str, bytes, bytearray)):
            return {}
        try:
            loaded: object = json.loads(value or "{}")
        except (TypeError, json.JSONDecodeError):
            return {}
        if not isinstance(loaded, dict):
            return {}
        raw = cast(dict[object, object], loaded)
        return {str(key): item for key, item in raw.items()}
