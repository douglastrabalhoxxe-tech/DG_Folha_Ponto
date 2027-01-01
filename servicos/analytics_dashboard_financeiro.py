from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Protocol, cast

from nucleo import field_crypto
from nucleo.database import get_db
from nucleo.jornada import sql_divisor_da_hora, sql_extra_vai_para_o_banco
from servicos.analytics_adicional_noturno import adicional_noturno_por_funcionario
from servicos.kpi_service import KPIService

FilterValue = int | str
Filters = Mapping[str, object]
NormalizedFilters = dict[str, FilterValue]
SqlParameter = str | int | float | None
Dashboard = dict[str, object]


class DashboardCache(Protocol):
    def get(self, key: str) -> Dashboard | None: ...

    def set(self, key: str, value: Dashboard, *, ttl: int) -> None: ...


class ProjectionLoader(Protocol):
    def __call__(
        self,
        *,
        referencia_mes: int,
        referencia_ano: int,
        filters: NormalizedFilters,
    ) -> dict[str, object]: ...


class FatoFilterBuilder(Protocol):
    def __call__(
        self,
        mes: int,
        ano: int,
        filters: Filters | None = None,
        alias: str = "fp",
        apenas_mensal: bool = False,
        apenas_horario_fixo: bool = False,
        apenas_periodo_concluido: bool = False,
        as_of_date: object | None = None,
    ) -> tuple[str, str, list[SqlParameter]]: ...


_normalizar_filtros = cast(
    Callable[[Filters | None], NormalizedFilters],
    KPIService.normalizar_filtros,
)
_build_fato_filter_sql = cast(
    FatoFilterBuilder,
    KPIService._build_fato_filter_sql,
)
_decrypt_decimal = cast(
    Callable[[object], float], field_crypto.decrypt_decimal
)
_decrypt_text = cast(Callable[[object], str], field_crypto.decrypt_text)


def obter_dashboard_financeiro(
    cache: DashboardCache,
    mes: int,
    ano: int,
    filters: Filters | None,
    projection_loader: ProjectionLoader,
) -> Dashboard:
    filtros = _normalizar_filtros(filters)
    cache_key = f"dashboard_financeiro:{mes}:{ano}:{_cache_suffix(filtros)}"
    resultado_cache = cache.get(cache_key)
    if resultado_cache:
        return resultado_cache

    db = get_db()
    cursor = db.cursor()
    join_sql, where_sql, params = _build_fato_filter_sql(mes, ano, filtros)
    jornada_join_sql, jornada_where_sql, jornada_params = _build_fato_filter_sql(
        mes,
        ano,
        filtros,
        apenas_mensal=True,
        apenas_periodo_concluido=True,
    )
    vale_join_sql, vale_where_sql, vale_params = _build_vales_filter_sql(mes, ano, filtros)
    custo_he_sql = _sql_custo_horas_extras("fp", "f")
    valor_hora_base_sql = _sql_valor_hora_base("f")

    cursor.execute(f"""
        SELECT SUM(COALESCE(fp.horas_extras, 0)) as total_he
        FROM fato_ponto_dia fp
        JOIN funcionarios f ON fp.funcionario_id = f.id
        {jornada_join_sql}
        WHERE {jornada_where_sql}
    """, jornada_params)
    total_he = cursor.fetchone()[0] or 0

    cursor.execute(f"""
        SELECT f.id, f.nome, SUM(COALESCE(fp.horas_extras, 0)) as he_total
             , SUM({custo_he_sql}) as custo_total
        FROM fato_ponto_dia fp
        JOIN funcionarios f ON fp.funcionario_id = f.id
        {jornada_join_sql}
        WHERE {jornada_where_sql}
        GROUP BY f.id, f.nome
        HAVING SUM(COALESCE(fp.horas_extras, 0)) > 0
        ORDER BY he_total DESC
        LIMIT 10
    """, jornada_params)
    top_he: list[dict[str, object]] = [
        {
            "funcionario_id": row[0],
            "nome": _decrypt_text(row[1]),
            "horas": round(row[2], 2),
            "custo_estimado": round(row[3] or 0, 2),
        }
        for row in cursor.fetchall()
    ]

    cursor.execute(f"""
        SELECT
            f.departamento,
            SUM(COALESCE(fp.horas_extras, 0)) as he_total,
            COUNT(DISTINCT f.id) as func,
            SUM({custo_he_sql}) as custo_total
        FROM fato_ponto_dia fp
        JOIN funcionarios f ON fp.funcionario_id = f.id
        {jornada_join_sql}
        WHERE {jornada_where_sql}
        GROUP BY f.departamento
        HAVING SUM(COALESCE(fp.horas_extras, 0)) > 0
        ORDER BY he_total DESC
    """, jornada_params)
    he_por_departamento: list[dict[str, object]] = [
        {
            "departamento": row[0],
            "horas": round(row[1], 2),
            "funcionarios": row[2],
            "custo_estimado": round(row[3] or 0, 2),
        }
        for row in cursor.fetchall()
    ]

    cursor.execute(f"""
        SELECT valor_concedido, valor_utilizado, saldo_restante
        FROM fato_vales fv
        {vale_join_sql}
        WHERE {vale_where_sql}
    """, vale_params)
    resultado_vales = cursor.fetchall()
    vales: dict[str, float] = {
        "concedido": sum(_decrypt_decimal(row[0]) for row in resultado_vales),
        "utilizado": sum(_decrypt_decimal(row[1]) for row in resultado_vales),
        "saldo": sum(_decrypt_decimal(row[2]) for row in resultado_vales),
    }

    cursor.execute(f"""
        SELECT SUM({custo_he_sql})
        FROM fato_ponto_dia fp
        JOIN funcionarios f ON fp.funcionario_id = f.id
        {jornada_join_sql}
        WHERE {jornada_where_sql}
    """, jornada_params)
    custo_he = cursor.fetchone()[0] or 0

    cursor.execute(f"""
        SELECT COUNT(DISTINCT fp.funcionario_id)
        FROM fato_ponto_dia fp
        {join_sql}
        WHERE {where_sql}
    """, params)
    funcionarios_contexto = cursor.fetchone()[0] or 0

    cursor.execute(f"""
        SELECT COUNT(DISTINCT fp.funcionario_id)
        FROM fato_ponto_dia fp
        JOIN funcionarios f ON fp.funcionario_id = f.id
        {jornada_join_sql}
        WHERE {jornada_where_sql}
          AND COALESCE(fp.horas_extras, 0) > 0
    """, jornada_params)
    funcionarios_com_he = cursor.fetchone()[0] or 0

    cursor.execute(f"""
        SELECT SUM(COALESCE(f.carga_horaria, 8) * ({valor_hora_base_sql}))
        FROM fato_ponto_dia fp
        JOIN funcionarios f ON fp.funcionario_id = f.id
        {jornada_join_sql}
        WHERE {jornada_where_sql}
          AND fp.presente = 0 AND fp.tipo_dia = 'normal'
          AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
          AND NOT EXISTS (
              SELECT 1 FROM feriados fer
              WHERE date(fer.data) = date(fp.data_registro)
          )
    """, jornada_params)
    impacto_absenteismo = cursor.fetchone()[0] or 0

    adicional_noturno = round(
        sum(adicional_noturno_por_funcionario(mes, ano, filtros).values()), 2
    )
    custo_total_periodo = round(custo_he + adicional_noturno + vales["utilizado"], 2)
    custo_total_ampliado = round(custo_total_periodo + impacto_absenteismo, 2)
    indice_utilizacao_vales = round(
        (vales["utilizado"] / vales["concedido"] * 100) if vales["concedido"] else 0,
        2,
    )
    custo_he_por_funcionario = round(
        custo_he / max(1, funcionarios_com_he or funcionarios_contexto),
        2,
    )
    custo_medio_por_funcionario = round(
        custo_total_periodo / max(1, funcionarios_contexto),
        2,
    )
    share_horas_extras = round(
        (custo_he / custo_total_periodo * 100) if custo_total_periodo else 0,
        2,
    )
    projecao_pagamento = projection_loader(
        referencia_mes=mes,
        referencia_ano=ano,
        filters=filtros,
    )

    resultado: Dashboard = {
        "mes": mes,
        "ano": ano,
        "filters": filtros,
        "horas_extras": {
            "total": round(total_he, 2),
            "custo_estimado": round(custo_he, 2),
            "top_funcionarios": top_he,
            "por_departamento": he_por_departamento,
        },
        "adicional_noturno": adicional_noturno,
        "vales": vales,
        "projecao_pagamento": projecao_pagamento,
        "indicadores": {
            "funcionarios_contexto": funcionarios_contexto,
            "funcionarios_com_horas_extras": funcionarios_com_he,
            "custo_total_periodo": custo_total_periodo,
            "custo_total_ampliado": custo_total_ampliado,
            "custo_medio_por_funcionario": custo_medio_por_funcionario,
            "custo_he_por_funcionario": custo_he_por_funcionario,
            "indice_utilizacao_vales": indice_utilizacao_vales,
            "impacto_absenteismo_estimado": round(impacto_absenteismo, 2),
            "share_horas_extras": share_horas_extras,
        },
        "data_atualizacao": datetime.now().isoformat(),
    }

    cache.set(cache_key, resultado, ttl=300)
    return resultado


def _build_vales_filter_sql(
    mes: int,
    ano: int,
    filters: Filters | None = None,
    alias: str = "fv",
) -> tuple[str, str, list[SqlParameter]]:
    filtros = _normalizar_filtros(filters)
    joins = [f"JOIN funcionarios f_vale ON {alias}.funcionario_id = f_vale.id"]
    clauses = [f"{alias}.mes = ?", f"{alias}.ano = ?"]
    params: list[SqlParameter] = [mes, ano]

    clauses.append("f_vale.ativo = 1")

    if filtros.get("funcionario_id"):
        clauses.append(f"{alias}.funcionario_id = ?")
        params.append(filtros["funcionario_id"])

    if filtros.get("departamento"):
        clauses.append("f_vale.departamento = ?")
        params.append(filtros["departamento"])

    return " ".join(joins), " AND ".join(clauses), params


def _sql_valor_hora_base(funcionario_alias: str = "f") -> str:
    return f"""
        CASE
            WHEN {funcionario_alias}.tipo_pagamento = 'mensal'
                 AND COALESCE({funcionario_alias}.carga_horaria_mensal, 0) > 0
                THEN COALESCE(abrir_valor({funcionario_alias}.salario_mensal), 0)
                     / {sql_divisor_da_hora(funcionario_alias)}
            ELSE COALESCE(abrir_valor({funcionario_alias}.valor_hora), 0)
        END
    """


def _sql_horas_extras_50(ponto_alias: str = "fp") -> str:
    return f"""
        CASE
            WHEN COALESCE({ponto_alias}.horas_extras_50, 0) > 0
                 OR COALESCE({ponto_alias}.horas_extras_100, 0) > 0
                THEN COALESCE({ponto_alias}.horas_extras_50, 0)
            ELSE COALESCE({ponto_alias}.horas_extras, 0)
        END
    """


def _sql_custo_horas_extras(
    ponto_alias: str = "fp", funcionario_alias: str = "f"
) -> str:
    valor_hora_base = _sql_valor_hora_base(funcionario_alias)
    horas_extras_50 = _sql_horas_extras_50(ponto_alias)
    data = f"{ponto_alias}.data_registro"
    no_banco = sql_extra_vai_para_o_banco(funcionario_alias, data)
    domingo_no_banco = sql_extra_vai_para_o_banco(funcionario_alias, data, domingo=True)
    return f"""
        CASE
            WHEN {funcionario_alias}.tipo_pagamento = 'mensal'
                THEN (
                    (CASE WHEN {no_banco} THEN 0 ELSE {horas_extras_50} END) * ({valor_hora_base}) * 1.5
                    + (CASE WHEN {domingo_no_banco} THEN 0 ELSE COALESCE({ponto_alias}.horas_extras_100, 0) END)
                    * ({valor_hora_base}) * 2.0
                )
            ELSE 0
        END
    """


def _cache_suffix(filters: Filters | None = None) -> str:
    filtros = _normalizar_filtros(filters)
    if not filtros:
        return "default"
    return "|".join(f"{key}={filtros[key]}" for key in sorted(filtros))
