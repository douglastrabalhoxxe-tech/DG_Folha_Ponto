"""Orquestra dados e regras do painel de anomalias, fora do serviço monolítico."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from datetime import date
from typing import Any, Protocol, cast

import nucleo.field_crypto as field_crypto
import servicos.analytics_anomalias as analytics_anomalias
import servicos.tablet_piloto_db as tablet_piloto_db
from nucleo.database import get_db as _get_db
from nucleo.tablet_data_crypto import decrypt_tablet_json
from servicos.kpi_service import KPIService as _KPIService  # pyright: ignore[reportUnknownVariableType]

logger = logging.getLogger(__name__)


type Registro = Mapping[str, Any]
type Anomalia = dict[str, Any]
type Filtros = Mapping[str, Any] | None


class AnalyticsServiceProtocol(Protocol):
    def obter_auditoria_visual(
        self,
        mes: int,
        ano: int,
        filters: Filtros = None,
        *,
        limite: int | None = None,
        apenas_ajustes_manuais: bool = False,
    ) -> list[Registro]: ...

    def listar_decisoes_alertas(self, mes: int, ano: int) -> list[Registro]: ...


class KPIServiceProtocol(Protocol):
    @staticmethod
    def data_limite_referencia(mes: int, ano: int) -> date | None: ...


get_db: Callable[[], sqlite3.Connection] = _get_db
decrypt_text: Callable[[object], str] = cast(
    Callable[[object], str], field_crypto.decrypt_text
)
get_tablet_conn: Callable[[], AbstractContextManager[sqlite3.Connection]] = cast(
    Callable[[], AbstractContextManager[sqlite3.Connection]],
    tablet_piloto_db.get_tablet_conn,
)
detectar_anomalias_avancadas: Callable[
    [list[Anomalia], list[Registro], list[Registro], list[Registro]], list[Anomalia]
] = cast(
    Callable[
        [list[Anomalia], list[Registro], list[Registro], list[Registro]],
        list[Anomalia],
    ],
    analytics_anomalias.detectar_anomalias_avancadas,
)
KPIService: type[KPIServiceProtocol] = cast(type[KPIServiceProtocol], _KPIService)


def _listar_registros_ponto_periodo(
    service: object, mes: int, ano: int, filters: Filtros
) -> list[Registro]:
    listar = cast(
        Callable[[int, int, Filtros], list[Registro]],
        service._listar_registros_ponto_periodo,
    )
    return listar(mes, ano, filters)


def _severidade_por_pontos(service: object, pontos: int) -> str:
    severidade = cast(
        Callable[[int], str], service._severidade_por_pontos
    )
    return severidade(pontos)


def _alerta_key(
    service: object, alerta: Mapping[str, Any], periodo: str
) -> str:
    chave = cast(
        Callable[[Mapping[str, Any], str], str], service._alerta_key
    )
    return chave(alerta, periodo)


def _localizacoes_tablet(
    mes: int, ano: int, ids_funcionarios: set[object]
) -> list[Registro]:
    if not ids_funcionarios:
        return []
    placeholders = ",".join("?" for _ in ids_funcionarios)
    try:
        with get_tablet_conn() as conn:
            protected = any(
                str(row["name"]) == "dados_sensiveis_criptografados"
                for row in conn.execute("PRAGMA table_info(tablet_batidas)").fetchall()
            )
            protected_select = (
                ", b.dados_sensiveis_criptografados AS batida_protegida, "
                "d.dados_sensiveis_criptografados AS dispositivo_protegido"
                if protected
                else ""
            )
            location_filter = (
                "AND (b.dados_sensiveis_criptografados<>'' OR "
                "(b.latitude IS NOT NULL AND b.longitude IS NOT NULL))"
                if protected
                else "AND b.latitude IS NOT NULL AND b.longitude IS NOT NULL"
            )
            params: list[Any] = [
                f"{ano:04d}-{mes:02d}",
                *sorted(ids_funcionarios, key=lambda funcionario_id: str(funcionario_id)),
            ]
            rows = conn.execute(
                    f"""
                SELECT b.funcionario_id_sistema AS funcionario_id,
                       b.uuid_batida, b.id AS batida_id,
                       b.data_hora_local AS data_hora,
                       b.latitude, b.longitude, b.precisao_metros,
                       b.dispositivo_id, b.obra_local,
                       d.nome AS dispositivo_nome,
                       d.gps_latitude_fixa, d.gps_longitude_fixa
                       {protected_select}
                FROM tablet_batidas b
                LEFT JOIN tablet_dispositivos d ON d.id=b.dispositivo_id
                WHERE substr(b.data_hora_local, 1, 7)=?
                  AND b.funcionario_id_sistema IN ({placeholders})
                  {location_filter}
                """,
                    params,
                ).fetchall()
            result: list[Registro] = []
            for raw in rows:
                item = dict(raw)
                batida_token = str(item.pop("batida_protegida", "") or "")
                if batida_token:
                    item.update(
                        decrypt_tablet_json(
                            batida_token,
                            table="tablet_batidas",
                            record=item.get("uuid_batida") or item.get("batida_id"),
                            field="dados_sensiveis",
                        )
                    )
                device_token = str(item.pop("dispositivo_protegido", "") or "")
                if device_token:
                    item.update(
                        decrypt_tablet_json(
                            device_token,
                            table="tablet_dispositivos",
                            record=item.get("dispositivo_id"),
                            field="dados_sensiveis",
                        )
                    )
                if item.get("latitude") is not None and item.get("longitude") is not None:
                    result.append(cast(Registro, item))
            return result
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "analytics_anomalias", "etapa": "metrica"})
        # Analytics não pode derrubar o painel se a base auxiliar estiver indisponível.
        logger.warning(
            "Fonte GPS do Ponto Facial indisponível para Analytics", exc_info=True
        )
        return []


def obter_analise_anomalias(
    service: AnalyticsServiceProtocol,
    mes: int,
    ano: int,
    filters: Filtros = None,
) -> dict[str, Any]:
    rows = _listar_registros_ponto_periodo(service, mes, ano, filters)
    auditoria = service.obter_auditoria_visual(
        mes,
        ano,
        filters,
        limite=None,
        apenas_ajustes_manuais=True,
    )
    anomalias: list[Anomalia] = []
    por_func: dict[Any, dict[str, Any]] = {}
    data_limite: date | None = KPIService.data_limite_referencia(mes, ano)

    def add(row: Registro, tipo: str, detalhe: str, pontos: int) -> None:
        nome = decrypt_text(row["nome"])
        anomalias.append(
            {
                "funcionario_id": row["funcionario_id"],
                "funcionario": nome,
                "departamento": row["departamento"] or "Sem setor",
                "data": row["data"],
                "tipo": tipo,
                "detalhe": detalhe,
                "pontos": pontos,
                "severidade": _severidade_por_pontos(service, pontos),
                "revisao_humana_obrigatoria": True,
            }
        )
        bucket = por_func.setdefault(
            row["funcionario_id"], {"funcionario": nome, "ocorrencias": 0, "pontos": 0}
        )
        bucket["ocorrencias"] += 1
        bucket["pontos"] += pontos

    for row in rows:
        total = float(row["total_horas"] or 0)
        if total >= 14:
            add(row, "Jornada improvável", f"{total:.2f}h registradas no dia.", 75)
        if (
            data_limite
            and str(row["data"]) <= data_limite.isoformat()
            and any(
                (row[e] and not row[s]) or (not row[e] and row[s])
                for e, s in (
                    ("entrada1", "saida1"),
                    ("entrada2", "saida2"),
                    ("entrada3", "saida3"),
                )
            )
        ):
            add(row, "Marcação incompleta", "Entrada/saída sem par correspondente.", 45)

    ids_funcionarios: set[object] = {row["funcionario_id"] for row in rows}
    origens: list[Registro] = []
    if ids_funcionarios:
        placeholders = ",".join("?" for _ in ids_funcionarios)
        params: list[Any] = [
            f"{ano:04d}-{mes:02d}",
            *sorted(ids_funcionarios, key=lambda funcionario_id: str(funcionario_id)),
        ]
        origens = cast(
            list[Registro],
            get_db().execute(
                f"""
            SELECT * FROM ponto_marcacao_origens
            WHERE substr(data, 1, 7)=? AND funcionario_id IN ({placeholders})
            """,
                params,
            ).fetchall(),
        )

    rows_explicaveis: list[Anomalia] = []
    for row in rows:
        item: Anomalia = dict(row)
        item["nome"] = decrypt_text(item.get("nome"))
        rows_explicaveis.append(item)
    localizacoes = _localizacoes_tablet(mes, ano, ids_funcionarios)
    for item in detectar_anomalias_avancadas(
        rows_explicaveis, origens, localizacoes, auditoria
    ):
        item["severidade"] = _severidade_por_pontos(service, item["pontos"])
        anomalias.append(item)
        # rows_explicaveis vem de registros_ponto (funcionario_id NOT NULL) — sempre presente
        fid = item.get("funcionario_id")
        bucket = por_func.setdefault(
            fid,
            {
                "funcionario": item.get("funcionario") or f"ID {fid}",
                "ocorrencias": 0,
                "pontos": 0,
            },
        )
        bucket["ocorrencias"] += 1
        bucket["pontos"] += item["pontos"]

    anomalias.sort(key=lambda item: item["pontos"], reverse=True)
    periodo = f"{ano:04d}-{mes:02d}"
    decisoes = {
        item["alert_key"]: item for item in service.listar_decisoes_alertas(mes, ano)
    }
    for item in anomalias:
        item["key"] = _alerta_key(
            service,
            {
                "tipo": "anomalia",
                "titulo": item.get("tipo") or "Anomalia",
                "funcionario_id": item.get("funcionario_id"),
                "data": item.get("data"),
            },
            periodo,
        )
        item["decisao"] = decisoes.get(item["key"]) or {
            "status": "pendente",
            "comentario": "",
            "responsavel": "",
            "resultado_revisao": "",
            "revisado_por": "",
            "revisado_em": "",
            "tratado_manualmente": 0,
        }
    ranking = sorted(por_func.values(), key=lambda item: item["pontos"], reverse=True)
    return {
        "resumo": {
            "total": len(anomalias),
            "criticas": sum(
                1 for item in anomalias if item["severidade"] == "critical"
            ),
            "revisadas": sum(
                1 for item in anomalias if item["decisao"].get("resultado_revisao")
            ),
            "pendentes_revisao": sum(
                1 for item in anomalias if not item["decisao"].get("resultado_revisao")
            ),
        },
        "anomalias": anomalias[:100],
        "ranking": ranking[:12],
    }
