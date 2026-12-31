from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime
from typing import Protocol, TypedDict, cast

import nucleo.database as database
import nucleo.field_crypto as field_crypto
from nucleo.jornada import INICIO_BANCO_SEM_PAGAR, divisor_da_hora
from servicos.analytics_common import (
    formatar_periodo,
    media_ponderada,
    mes_em_aberto,
    normalizar_data_base,
    periodo_seguinte,
)
from servicos.banco_horas_service import get_politica_banco_horas
from servicos.kpi_service import KPIService
from servicos.ponto_service import valor_adicional_noturno

SqlParam = str | int | float | bytes | None
Filtros = dict[str, str | int]
Funcionario = dict[str, object]


class HistoricoPagamento(TypedDict):
    ano: int
    mes: int
    periodo: str
    periodo_label: str
    horas: float
    extras_50: float
    extras_100: float
    faltas: float
    vales: float


class ProjecaoFuncionario(TypedDict):
    funcionario_id: object
    nome: object
    tipo_pagamento: str
    periodo_projetado: str
    periodo_projetado_label: str
    mes_projetado: int
    ano_projetado: int
    meses_utilizados: int
    historico_utilizado: list[dict[str, object]]
    horas_projetadas: float
    extras_50_projetadas: float
    extras_100_projetadas: float
    faltas_projetadas: float
    vales_projetados: float
    valor_bruto_projetado: float
    valor_liquido_projetado: float


class CacheProtocol(Protocol):
    def get(self, key: str) -> object | None: ...

    def set(self, key: str, value: object, ttl: int = 3600) -> object: ...


class KPIServiceProtocol(Protocol):
    @staticmethod
    def normalizar_filtros(
        filters: Mapping[str, object] | None = None,
    ) -> Filtros: ...


_GET_DB = cast(Callable[[], sqlite3.Connection], database.get_db)
_DECRYPT_DECIMAL = cast(
    Callable[[object], float],
    field_crypto.decrypt_decimal,
)
_DECRYPT_FUNCIONARIO = cast(
    Callable[[sqlite3.Row], Funcionario | None],
    field_crypto.decrypt_funcionario,
)
_KPI_SERVICE = cast(type[KPIServiceProtocol], KPIService)
_BUILD_FUNCIONARIO_FILTER_SQL = cast(
    Callable[[Filtros, str], tuple[str, list[SqlParam]]],
    KPIService._build_funcionario_filter_sql,
)


def _to_float(value: object, default: float = 0.0) -> float:
    if value in (None, ""):
        return default
    if isinstance(value, (str, bytes, bytearray, int, float)):
        return float(value)
    raise TypeError(f"Valor numerico invalido: {type(value).__name__}")


def calcular_valor_bruto_mensalista(
    funcionario: Mapping[str, object],
    extras_50: float,
    extras_100: float,
    faltas: float,
    adicional_noturno_min: float = 0,
    referencia: date | None = None,
) -> float:
    """Estimativa pelo valor da hora do dia de referencia (padrao: hoje)."""
    dia = referencia or date.today()
    salario_base = _to_float(funcionario.get("salario_mensal"))
    divisor = divisor_da_hora(funcionario, dia)
    valor_hora = salario_base / divisor if divisor > 0 else 0
    if funcionario.get("banco_horas_ativo") and dia >= INICIO_BANCO_SEM_PAGAR:
        extras_50 = faltas = 0  # ficam no banco, fora da folha
        if get_politica_banco_horas()["domingo_no_banco"]:
            extras_100 = 0
    return (
        salario_base
        + (extras_50 * valor_hora * 1.5)
        + (extras_100 * valor_hora * 2.0)
        - (faltas * valor_hora)
        + valor_adicional_noturno(adicional_noturno_min, valor_hora)
    )


def obter_projecao_pagamento_proximo_mes(
    cache: CacheProtocol,
    referencia_mes: int | None = None,
    referencia_ano: int | None = None,
    filters: Mapping[str, object] | None = None,
    meses_historico: int = 3,
    as_of_date: date | datetime | None = None,
) -> dict[str, object]:
    if not referencia_mes:
        referencia_mes = datetime.now().month
    if not referencia_ano:
        referencia_ano = datetime.now().year

    filtros = _KPI_SERVICE.normalizar_filtros(filters)
    alvo_mes, alvo_ano = periodo_seguinte(referencia_mes, referencia_ano)
    cache_key = (
        f"projection_pagamento:{referencia_mes}:{referencia_ano}:"
        f"{meses_historico}:{_cache_suffix(filtros)}"
    )
    resultado_cache = cache.get(cache_key)
    cache_mapping = (
        cast(dict[object, object], resultado_cache) if isinstance(resultado_cache, dict) else {}
    )
    if cache_mapping and all(isinstance(key, str) for key in cache_mapping):
        # já garantido pelo all() acima
        return cast(dict[str, object], cache_mapping)

    funcionarios = listar_funcionarios_para_projecao(referencia_mes, referencia_ano, filtros)
    historico = carregar_historico_pagamento(list(funcionarios.keys()), alvo_mes, alvo_ano)

    projecoes = [
        montar_projecao_funcionario(
            funcionario,
            historico.get(funcionario_id, []),
            alvo_mes,
            alvo_ano,
            meses_historico=meses_historico,
            as_of_date=as_of_date,
        )
        for funcionario_id, funcionario in funcionarios.items()
    ]
    projecoes.sort(key=lambda item: item["valor_liquido_projetado"], reverse=True)

    total_bruto = round(sum(item["valor_bruto_projetado"] for item in projecoes), 2)
    total_vales = round(sum(item["vales_projetados"] for item in projecoes), 2)
    total_liquido = round(sum(item["valor_liquido_projetado"] for item in projecoes), 2)
    media_bruta = round(total_bruto / len(projecoes), 2) if projecoes else 0.0
    meses_base_media = round(
        sum(item["meses_utilizados"] for item in projecoes) / len(projecoes),
        1,
    ) if projecoes else 0.0

    resultado: dict[str, object] = {
        "referencia_mes": referencia_mes,
        "referencia_ano": referencia_ano,
        "periodo_projetado": f"{alvo_ano}-{alvo_mes:02d}",
        "periodo_projetado_label": formatar_periodo(alvo_mes, alvo_ano),
        "filters": filtros,
        "funcionarios_considerados": len(projecoes),
        "funcionarios_com_base_historica": sum(1 for item in projecoes if item["meses_utilizados"] > 0),
        "meses_historico_considerados": meses_historico,
        "meses_historico_medio": meses_base_media,
        "total_bruto_projetado": total_bruto,
        "total_vales_projetado": total_vales,
        "total_liquido_projetado": total_liquido,
        "ticket_medio_bruto_projetado": media_bruta,
        "top_funcionarios": projecoes[:5],
        "funcionarios": projecoes,
    }

    cache.set(cache_key, resultado, ttl=300)
    return resultado


def listar_funcionarios_para_projecao(
    referencia_mes: int,
    referencia_ano: int,
    filters: Mapping[str, object] | None = None,
) -> dict[int, Funcionario]:
    filtros = _KPI_SERVICE.normalizar_filtros(filters)
    db = _GET_DB()
    cursor = db.cursor()
    where_sql, params = _BUILD_FUNCIONARIO_FILTER_SQL(filtros, "f")
    rows = cursor.execute(
        f"""
        SELECT f.*
        FROM funcionarios f
        WHERE {where_sql}
        ORDER BY f.nome
        """,
        params,
    ).fetchall()
    funcionarios: dict[int, Funcionario] = {}
    for row in rows:
        funcionario = _DECRYPT_FUNCIONARIO(row)
        if funcionario is not None:
            funcionarios[int(row["id"])] = funcionario

    if filtros.get("turno") and funcionarios:
        placeholders = ", ".join("?" for _ in funcionarios)
        turno_rows = cursor.execute(
            f"""
            SELECT DISTINCT funcionario_id
            FROM fato_ponto_dia
            WHERE mes = ? AND ano = ? AND turno = ?
              AND funcionario_id IN ({placeholders})
            """,
            [referencia_mes, referencia_ano, filtros["turno"], *funcionarios.keys()],
        ).fetchall()
        permitidos = {row[0] for row in turno_rows}
        funcionarios = {
            funcionario_id: funcionario
            for funcionario_id, funcionario in funcionarios.items()
            if funcionario_id in permitidos
        }

    return funcionarios


def carregar_historico_pagamento(
    funcionario_ids: Sequence[int],
    alvo_mes: int,
    alvo_ano: int,
) -> dict[int, list[HistoricoPagamento]]:
    if not funcionario_ids:
        return {}

    db = _GET_DB()
    cursor = db.cursor()
    placeholders = ", ".join("?" for _ in funcionario_ids)

    registros_rows = cursor.execute(
        f"""
        SELECT
            rp.funcionario_id,
            CAST(strftime('%Y', rp.data) AS INTEGER) AS ano,
            CAST(strftime('%m', rp.data) AS INTEGER) AS mes,
            ROUND(SUM(COALESCE(rp.total_horas, 0)), 2) AS total_horas,
            ROUND(SUM(COALESCE(rp.horas_extras, 0)), 2) AS extras_50,
            ROUND(SUM(COALESCE(rp.horas_extras_100, 0)), 2) AS extras_100,
            ROUND(SUM(COALESCE(rp.horas_falta, 0)), 2) AS faltas,
            SUM(CASE WHEN rp.funcionario_id IN (
                    SELECT id FROM funcionarios
                    WHERE tipo_pagamento = 'mensal'
                      AND COALESCE(cnpj_terceirizado_hash, '') = ''
                ) THEN COALESCE(rp.adicional_noturno_min, 0) ELSE 0 END) AS noturno_min
        FROM registros_ponto rp
        WHERE (
                CAST(strftime('%Y', rp.data) AS INTEGER) < ?
             OR (
                    CAST(strftime('%Y', rp.data) AS INTEGER) = ?
                AND CAST(strftime('%m', rp.data) AS INTEGER) < ?
             )
        )
          AND rp.funcionario_id IN ({placeholders})
        GROUP BY rp.funcionario_id, ano, mes
        ORDER BY ano, mes
        """,
        [alvo_ano, alvo_ano, alvo_mes, *funcionario_ids],
    ).fetchall()

    vales_rows = cursor.execute(
        f"""
        SELECT
            funcionario_id,
            CAST(COALESCE(NULLIF(mes_desconto, ''), strftime('%m', data)) AS INTEGER) AS mes,
            CAST(COALESCE(NULLIF(ano_desconto, ''), strftime('%Y', data)) AS INTEGER) AS ano,
            valor
        FROM vales
        WHERE (
                CAST(COALESCE(NULLIF(ano_desconto, ''), strftime('%Y', data)) AS INTEGER) < ?
             OR (
                    CAST(COALESCE(NULLIF(ano_desconto, ''), strftime('%Y', data)) AS INTEGER) = ?
                AND CAST(COALESCE(NULLIF(mes_desconto, ''), strftime('%m', data)) AS INTEGER) < ?
             )
        )
          AND funcionario_id IN ({placeholders})
        ORDER BY ano, mes
        """,
        [alvo_ano, alvo_ano, alvo_mes, *funcionario_ids],
    ).fetchall()

    historico: dict[int, dict[tuple[int, int], HistoricoPagamento]] = {}
    for row in registros_rows:
        ano = int(row["ano"])
        mes = int(row["mes"])
        funcionario_id = int(row["funcionario_id"])
        periodo = (ano, mes)
        item = historico.setdefault(funcionario_id, {})
        item[periodo] = {
            "ano": ano,
            "mes": mes,
            "periodo": f"{ano}-{mes:02d}",
            "periodo_label": formatar_periodo(mes, ano),
            "horas": round(_to_float(row["total_horas"]), 2),
            "extras_50": round(_to_float(row["extras_50"]), 2),
            "extras_100": round(_to_float(row["extras_100"]), 2),
            "faltas": round(_to_float(row["faltas"]), 2),
            "noturno_min": _to_float(row["noturno_min"]),
            "vales": 0.0,
        }

    for row in vales_rows:
        ano = int(row["ano"])
        mes = int(row["mes"])
        funcionario_id = int(row["funcionario_id"])
        periodo = (ano, mes)
        item = historico.setdefault(funcionario_id, {})
        payload = item.setdefault(
            periodo,
            {
                "ano": ano,
                "mes": mes,
                "periodo": f"{ano}-{mes:02d}",
                "periodo_label": formatar_periodo(mes, ano),
                "horas": 0.0,
                "extras_50": 0.0,
                "extras_100": 0.0,
                "faltas": 0.0,
                "vales": 0.0,
            },
        )
        payload["vales"] = round(
            payload["vales"] + _DECRYPT_DECIMAL(row["valor"]),
            2,
        )

    return {
        funcionario_id: [
            periodos[periodo]
            for periodo in sorted(periodos)
        ]
        for funcionario_id, periodos in historico.items()
    }


def montar_projecao_funcionario(
    funcionario: Mapping[str, object],
    historico_disponivel: Sequence[HistoricoPagamento],
    alvo_mes: int,
    alvo_ano: int,
    meses_historico: int = 3,
    as_of_date: date | datetime | None = None,
) -> ProjecaoFuncionario:
    referencia_base = normalizar_data_base(as_of_date)
    historico_valido = list(historico_disponivel or [])

    periodo_em_aberto = (referencia_base.year, referencia_base.month)
    if mes_em_aberto(periodo_em_aberto[1], periodo_em_aberto[0], referencia_base):
        historico_valido = [
            item
            for item in historico_valido
            if (item["ano"], item["mes"]) != periodo_em_aberto
        ]

    base = historico_valido[-meses_historico:]
    horas_proj = round(media_ponderada([item["horas"] for item in base]), 2)
    extras_50_proj = round(media_ponderada([item["extras_50"] for item in base]), 2)
    extras_100_proj = round(media_ponderada([item["extras_100"] for item in base]), 2)
    faltas_proj = round(media_ponderada([item["faltas"] for item in base]), 2)
    vales_proj = round(media_ponderada([item["vales"] for item in base]), 2)
    noturno_proj = media_ponderada([item.get("noturno_min", 0) for item in base])

    tipo_pagamento = str(funcionario.get("tipo_pagamento") or "hora")
    if tipo_pagamento == "mensal":
        valor_bruto_proj = calcular_valor_bruto_mensalista(
            funcionario,
            extras_50_proj,
            extras_100_proj,
            faltas_proj,
            noturno_proj,
            date(alvo_ano, alvo_mes, 28),
        )
    else:
        valor_hora = _to_float(funcionario.get("valor_hora"))
        valor_bruto_proj = horas_proj * valor_hora + valor_adicional_noturno(
            noturno_proj, valor_hora
        )

    if not base and tipo_pagamento == "mensal":
        valor_bruto_proj = _to_float(funcionario.get("salario_mensal"))

    valor_bruto_proj = round(valor_bruto_proj, 2)
    valor_liquido_proj = round(valor_bruto_proj - vales_proj, 2)

    historico_enriquecido: list[dict[str, object]] = []
    for item in base:
        if tipo_pagamento == "mensal":
            valor_bruto = calcular_valor_bruto_mensalista(
                funcionario,
                item["extras_50"],
                item["extras_100"],
                item["faltas"],
                item.get("noturno_min", 0),
                date(int(item["ano"]), int(item["mes"]), 28),
            )
        else:
            valor_hora = _to_float(funcionario.get("valor_hora"))
            valor_bruto = item["horas"] * valor_hora + valor_adicional_noturno(
                item.get("noturno_min", 0), valor_hora
            )

        historico_enriquecido.append(
            {
                **item,
                "valor_bruto": round(valor_bruto, 2),
                "valor_liquido": round(valor_bruto - item["vales"], 2),
            }
        )

    return {
        "funcionario_id": funcionario["id"],
        "nome": funcionario["nome"],
        "tipo_pagamento": tipo_pagamento,
        "periodo_projetado": f"{alvo_ano}-{alvo_mes:02d}",
        "periodo_projetado_label": formatar_periodo(alvo_mes, alvo_ano),
        "mes_projetado": alvo_mes,
        "ano_projetado": alvo_ano,
        "meses_utilizados": len(base),
        "historico_utilizado": historico_enriquecido,
        "horas_projetadas": horas_proj,
        "extras_50_projetadas": extras_50_proj,
        "extras_100_projetadas": extras_100_proj,
        "faltas_projetadas": faltas_proj,
        "vales_projetados": vales_proj,
        "valor_bruto_projetado": valor_bruto_proj,
        "valor_liquido_projetado": valor_liquido_proj,
    }


def _cache_suffix(filters: Mapping[str, object] | None = None) -> str:
    filtros = _KPI_SERVICE.normalizar_filtros(filters)
    if not filtros:
        return "default"
    return "|".join(f"{key}={filtros[key]}" for key in sorted(filtros))
