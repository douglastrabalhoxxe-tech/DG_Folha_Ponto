"""Quanto cada funcionario deve receber no mes, antes de o mes acabar.

Os dias passados entram como estao no ponto e os que faltam entram pela jornada
cadastrada de cada um. A conta em dinheiro e a mesma do fechamento, por isso a
estimativa vira o valor do fechamento quando o mes termina.
"""

from __future__ import annotations

import calendar
import sqlite3
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date
from typing import Any, Protocol, TypedDict, cast

import nucleo.database as database
import nucleo.field_crypto as field_crypto
from modelos.feriados_model import get_feriados, is_feriado
from modelos.financeiro_model import get_ajustes_lote
from servicos.analytics_common import formatar_periodo
from servicos.folha_valores_service import valores_horista, valores_mensalista
from servicos.kpi_service import KPIService
from servicos.ponto_service import calcular_mensalista_dia
from servicos.turnos_funcionario_service import Turno, turnos_por_dia

SqlParam = str | int | float | bytes | None
Filtros = dict[str, str | int]
Funcionario = dict[str, object]
Dia = dict[str, Any]
BATIDAS = ("entrada1", "saida1", "entrada2", "saida2", "entrada3", "saida3")


class ProjecaoFuncionario(TypedDict):
    funcionario_id: object
    nome: object
    tipo_pagamento: str
    periodo_projetado: str
    periodo_projetado_label: str
    dias_previstos: int
    feriados_cadastrados: bool
    horas_trabalhadas: float
    horas_previstas: float
    horas_projetadas: float
    extras_projetadas: float
    faltas_projetadas: float
    vales_projetados: float
    ajustes_projetados: float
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


def obter_projecao_pagamento(
    cache: CacheProtocol,
    mes: int,
    ano: int,
    filters: Mapping[str, object] | None = None,
    hoje: date | None = None,
) -> dict[str, object]:
    hoje = hoje or date.today()
    filtros = _KPI_SERVICE.normalizar_filtros(filters)
    cache_key = f"projection_pagamento:{mes}:{ano}:{hoje}:{_cache_suffix(filtros)}"
    guardado = cache.get(cache_key)
    if isinstance(guardado, dict):
        return cast(dict[str, object], guardado)

    funcionarios = listar_funcionarios_para_projecao(mes, ano, filtros)
    ids = list(funcionarios)
    dias = [date(ano, mes, dia) for dia in range(1, calendar.monthrange(ano, mes)[1] + 1)]
    registros = _registros(ids, dias)
    turnos = turnos_por_dia(ids, dias)
    vales = _vales(ids, mes, ano)
    ajustes = _ajustes(ids, mes, ano)
    projecoes = [
        _projetar(
            func, dias, hoje, registros.get(fid, {}), turnos.get(fid, {}),
            vales.get(fid, 0.0), ajustes.get(fid, 0.0),
        )
        for fid, func in funcionarios.items()
    ]
    projecoes.sort(key=lambda item: item["valor_liquido_projetado"], reverse=True)

    resultado: dict[str, object] = {
        "periodo_projetado": f"{ano}-{mes:02d}",
        "periodo_projetado_label": formatar_periodo(mes, ano),
        "filters": filtros,
        "funcionarios_considerados": len(projecoes),
        "feriados_cadastrados": bool(get_feriados(ano)),
        "total_horas_previstas": round(sum(item["horas_previstas"] for item in projecoes), 2),
        "total_bruto_projetado": round(sum(item["valor_bruto_projetado"] for item in projecoes), 2),
        "total_vales_projetado": round(sum(item["vales_projetados"] for item in projecoes), 2),
        "total_liquido_projetado": round(sum(item["valor_liquido_projetado"] for item in projecoes), 2),
        "top_funcionarios": projecoes[:5],
        "funcionarios": projecoes,
    }
    cache.set(cache_key, resultado, ttl=300)
    return resultado


def _projetar(
    func: Funcionario,
    dias: Sequence[date],
    hoje: date,
    registros: Mapping[str, Mapping[str, Any]],
    turnos: Mapping[str, list[Turno]],
    vales: float,
    ajustes: float,
) -> ProjecaoFuncionario:
    do_mes: list[Dia] = []
    trabalhado_min = dias_previstos = 0
    for dia in dias:
        iso = dia.isoformat()
        registro = registros.get(iso)
        real, status = None, "Trabalho"
        if registro:
            status = registro["status_dia"] or "Trabalho"
            calculo = calcular_mensalista_dia(func, iso, *(registro[campo] or "" for campo in BATIDAS), status)
            real = {**calculo, "data": iso, "total_min": calculo["total"]}
            if dia <= hoje:
                trabalhado_min += real["total_min"]
        previsto = _dia_previsto(func, dia, turnos.get(iso)) if dia >= hoje else None
        # O dia de hoje ainda pode estar no meio: ate completar a jornada, vale a prevista.
        if real and (not previsto or status != "Trabalho" or real["total_min"] >= previsto["total_min"]):
            do_mes.append(real)
        elif previsto:
            do_mes.append(previsto)
            dias_previstos += 1

    tipo = str(func.get("tipo_pagamento") or "hora")
    mes, ano = dias[0].month, dias[0].year
    mensal = tipo == "mensal"
    valores = valores_mensalista(func, do_mes, mes, ano) if mensal else valores_horista(func, do_mes)
    bruto = round(valores["valor_bruto"], 2)
    total_min = sum(dia["total_min"] for dia in do_mes)
    extras_min = sum(dia["extras_50_min"] + dia["extras_100_min"] for dia in do_mes) if mensal else 0
    faltas_min = sum(dia["faltas_min"] for dia in do_mes) if mensal else 0
    return {
        "funcionario_id": func["id"],
        "nome": func["nome"],
        "tipo_pagamento": tipo,
        "periodo_projetado": f"{ano}-{mes:02d}",
        "periodo_projetado_label": formatar_periodo(mes, ano),
        "dias_previstos": dias_previstos,
        "feriados_cadastrados": bool(get_feriados(ano)),
        "horas_trabalhadas": round(trabalhado_min / 60, 2),
        "horas_previstas": round((total_min - trabalhado_min) / 60, 2),
        "horas_projetadas": round(total_min / 60, 2),
        "extras_projetadas": round(extras_min / 60, 2),
        "faltas_projetadas": round(faltas_min / 60, 2),
        "vales_projetados": round(vales, 2),
        "ajustes_projetados": round(ajustes, 2),
        "valor_bruto_projetado": bruto,
        "valor_liquido_projetado": round(bruto - vales + ajustes, 2),
    }


def _dia_previsto(func: Funcionario, dia: date, turnos: list[Turno] | None) -> Dia | None:
    """Dia de trabalho pelo cadastro; None em folga, feriado ou antes da admissao.

    Com turnos cadastrados valem os dias e horarios deles, com o adicional noturno.
    Sem turnos, vale a jornada diaria de segunda a sexta. Extra e falta so entram
    depois de registradas no ponto.
    """
    iso = dia.isoformat()
    if is_feriado(iso) or iso < str(func.get("data_admissao") or ""):
        return None
    if turnos is None:
        noturno = 0
        minutos = int(float(str(func.get("carga_horaria") or 8.0)) * 60) if dia.weekday() < 5 else 0
    else:
        horas = [hora for par in turnos for hora in par] or [""] * 4
        calculo = calcular_mensalista_dia(func, iso, *horas, "", "")
        minutos, noturno = calculo["total"], calculo["noturno_min"]
    if not minutos:
        return None
    return {
        "data": iso, "total_min": minutos, "adicional_noturno_min": noturno,
        "extras_50_min": 0, "extras_100_min": 0, "faltas_min": 0,
    }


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
        ORDER BY ordem_nome(f.nome)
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


def _marcadores(ids: Sequence[int]) -> str:
    return ", ".join("?" for _ in ids)


def _registros(ids: Sequence[int], dias: Sequence[date]) -> dict[int, dict[str, sqlite3.Row]]:
    linhas = _GET_DB().execute(
        f"SELECT funcionario_id, data, status_dia, {', '.join(BATIDAS)} FROM registros_ponto "
        f"WHERE data BETWEEN ? AND ? AND funcionario_id IN ({_marcadores(ids)})",
        [dias[0].isoformat(), dias[-1].isoformat(), *ids],
    )
    registros: dict[int, dict[str, sqlite3.Row]] = {}
    for linha in linhas:
        registros.setdefault(linha["funcionario_id"], {})[linha["data"]] = linha
    return registros


def _somar(itens: Iterable[tuple[int, float]]) -> dict[int, float]:
    totais: dict[int, float] = {}
    for fid, valor in itens:
        totais[fid] = totais.get(fid, 0.0) + valor
    return totais


def _vales(ids: Sequence[int], mes: int, ano: int) -> dict[int, float]:
    """Vales descontados no mes: o que ja foi pago adiantado."""
    linhas = _GET_DB().execute(
        "SELECT funcionario_id, valor FROM vales "
        "WHERE CAST(COALESCE(NULLIF(mes_desconto, ''), strftime('%m', data)) AS INTEGER) = ? "
        "AND CAST(COALESCE(NULLIF(ano_desconto, ''), strftime('%Y', data)) AS INTEGER) = ? "
        f"AND funcionario_id IN ({_marcadores(ids)})",
        [mes, ano, *ids],
    )
    return _somar((linha["funcionario_id"], _DECRYPT_DECIMAL(linha["valor"])) for linha in linhas)


def _ajustes(ids: Sequence[int], mes: int, ano: int) -> dict[int, float]:
    return _somar(
        (fid, float(item["valor"] or 0) * (1 if item["tipo"] == "credito" else -1))
        for fid, itens in get_ajustes_lote(ids, mes, ano, conn=_GET_DB()).items()
        for item in itens
    )


def _cache_suffix(filters: Mapping[str, object] | None = None) -> str:
    filtros = _KPI_SERVICE.normalizar_filtros(filters)
    if not filtros:
        return "default"
    return "|".join(f"{key}={filtros[key]}" for key in sorted(filtros))
