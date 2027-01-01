"""Base comum: cache, filtros, trechos de SQL e consultas compartilhadas pelas outras partes."""

from typing import Any, cast

from nucleo.database import get_db
from nucleo.field_crypto import decrypt_text
from nucleo.jornada import sql_divisor_da_hora, sql_extra_vai_para_o_banco
from servicos.analytics.comum import AnalyticsResult, Filters, FilterValue, Record, SqlParams, decrypt_decimal
from servicos.analytics_cache import invalidar_cache_analytics as invalidar_caches_derivados
from servicos.cache_service import CacheManager
from servicos.kpi_service import KPIService


class AnalyticsBase:
    """Base comum: cache, filtros, trechos de SQL e consultas compartilhadas pelas outras partes."""

    def __init__(self) -> None:
        self.cache = CacheManager()

    @staticmethod
    def _normalize_filters(filters: Filters = None) -> dict[str, FilterValue]:
        return KPIService.normalizar_filtros(filters)

    @staticmethod
    def _cache_suffix(filters: Filters = None) -> str:
        filtros = AnalyticsBase._normalize_filters(filters)
        if not filtros:
            return "default"
        return "|".join(f"{key}={filtros[key]}" for key in sorted(filtros))

    @staticmethod
    def _build_vales_filter_sql(
        mes: int, ano: int, filters: Filters = None, alias: str = "fv"
    ) -> tuple[str, str, SqlParams]:
        filtros = AnalyticsBase._normalize_filters(filters)
        joins = [f"JOIN funcionarios f_vale ON {alias}.funcionario_id = f_vale.id"]
        clauses = [f"{alias}.mes = ?", f"{alias}.ano = ?"]
        params: SqlParams = [mes, ano]

        clauses.append("f_vale.ativo = 1")

        if filtros.get("funcionario_id"):
            clauses.append(f"{alias}.funcionario_id = ?")
            params.append(filtros["funcionario_id"])

        if filtros.get("departamento"):
            clauses.append("f_vale.departamento = ?")
            params.append(filtros["departamento"])

        return " ".join(joins), " AND ".join(clauses), params

    @staticmethod
    def _build_history_filter_sql(
        filters: Filters = None,
        alias: str = "fp",
        funcionario_alias: str = "f",
    ) -> tuple[dict[str, FilterValue], list[str], SqlParams]:
        filtros = AnalyticsBase._normalize_filters(filters)
        clauses = [f"{funcionario_alias}.ativo = 1"]
        params: SqlParams = []

        if filtros.get("funcionario_id"):
            clauses.append(f"{alias}.funcionario_id = ?")
            params.append(filtros["funcionario_id"])

        if filtros.get("turno"):
            clauses.append(f"{alias}.turno = ?")
            params.append(filtros["turno"])

        if filtros.get("departamento"):
            clauses.append(f"{funcionario_alias}.departamento = ?")
            params.append(filtros["departamento"])

        return filtros, clauses, params

    @staticmethod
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

    @classmethod
    def _sql_horas_extras_50(cls, ponto_alias: str = "fp") -> str:
        return f"""
            CASE
                WHEN COALESCE({ponto_alias}.horas_extras_50, 0) > 0
                     OR COALESCE({ponto_alias}.horas_extras_100, 0) > 0
                    THEN COALESCE({ponto_alias}.horas_extras_50, 0)
                ELSE COALESCE({ponto_alias}.horas_extras, 0)
            END
        """

    @classmethod
    def _sql_custo_horas_extras(
        cls, ponto_alias: str = "fp", funcionario_alias: str = "f"
    ) -> str:
        valor_hora_base = cls._sql_valor_hora_base(funcionario_alias)
        horas_extras_50 = cls._sql_horas_extras_50(ponto_alias)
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

    @staticmethod
    def _pct_variacao(atual: float, anterior: float) -> float:
        if not anterior:
            return 0.0
        return round(((atual - anterior) / anterior) * 100, 2)

    @staticmethod
    def _severidade_por_pontos(pontos: int) -> str:
        if pontos >= 70:
            return "critical"
        if pontos >= 35:
            return "warning"
        return "info"

    @staticmethod
    def _label_severidade(severidade: str) -> str:
        return {
            "critical": "Crítico",
            "warning": "Atenção",
            "info": "Informativo",
        }.get(severidade, "Informativo")

    @staticmethod
    def _risco_item(
        tipo: str,
        titulo: object,
        descricao: object,
        pontos: int,
        funcionario_id: object = None,
        funcionario: object = None,
        data: object = None,
        valor: object = None,
    ) -> AnalyticsResult:
        severidade = AnalyticsBase._severidade_por_pontos(pontos)
        return {
            "tipo": tipo,
            "titulo": titulo,
            "descricao": descricao,
            "severidade": severidade,
            "severidade_label": AnalyticsBase._label_severidade(severidade),
            "pontos": pontos,
            "funcionario_id": funcionario_id,
            "funcionario": funcionario,
            "data": data,
            "valor": valor,
        }

    def _listar_registros_ponto_periodo(
        self, mes: int, ano: int, filters: Filters = None
    ) -> list[Record]:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        clauses = [
            "CAST(strftime('%m', rp.data) AS INTEGER) = ?",
            "CAST(strftime('%Y', rp.data) AS INTEGER) = ?",
            "f.ativo = 1",
        ]
        params: SqlParams = [mes, ano]
        if filtros.get("funcionario_id"):
            clauses.append("rp.funcionario_id = ?")
            params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            clauses.append("f.departamento = ?")
            params.append(filtros["departamento"])
        rows = cursor.execute(
            f"""
            SELECT
                rp.*,
                f.nome,
                f.departamento,
                f.tipo_pagamento,
                abrir_valor(f.valor_hora) AS valor_hora,
                abrir_valor(f.salario_mensal) AS salario_mensal,
                f.carga_horaria,
                f.carga_horaria_mensal,
                f.cnpj_terceirizado_hash,
                f.assinatura_digital_ativa,
                f.banco_horas_ativo
            FROM registros_ponto rp
            JOIN funcionarios f ON f.id = rp.funcionario_id
            WHERE {" AND ".join(clauses)}
            ORDER BY rp.data, rp.funcionario_id
            """,
            params,
        ).fetchall()
        return [cast(Record, row) for row in rows]

    @staticmethod
    def _fmt_minutos(total_min: int | float) -> str:
        sinal = "-" if total_min < 0 else ""
        total_min = abs(int(round(total_min or 0)))
        return f"{sinal}{total_min // 60:02d}:{total_min % 60:02d}"

    def _listar_vales_por_funcionario(
        self, mes: int, ano: int, filtros: Filters = None
    ) -> dict[int, AnalyticsResult]:
        db = get_db()
        cursor = db.cursor()
        vale_join_sql, vale_where_sql, vale_params = self._build_vales_filter_sql(
            mes, ano, filtros, alias="fv"
        )
        rows = cursor.execute(
            f"""
            SELECT
                fv.funcionario_id,
                f.nome,
                f.tipo_pagamento,
                abrir_valor(f.salario_mensal) AS salario_mensal,
                abrir_valor(f.valor_hora) AS valor_hora,
                f.carga_horaria_mensal,
                fv.valor_utilizado
            FROM fato_vales fv
            {vale_join_sql}
            JOIN funcionarios f ON f.id = fv.funcionario_id
            WHERE {vale_where_sql}
            """,
            vale_params,
        ).fetchall()
        vales: dict[Any, dict[str, Any]] = {}
        for row in rows:
            nome = decrypt_text(row["nome"])
            salario_ref = float(row["salario_mensal"] or 0)
            if row["tipo_pagamento"] != "mensal":
                salario_ref = float(row["valor_hora"] or 0) * float(
                    row["carga_horaria_mensal"] or 220
                )
            item = vales.setdefault(
                row["funcionario_id"],
                {
                    "funcionario_id": row["funcionario_id"],
                    "nome": nome,
                    "vales": 0.0,
                    "salario_ref": salario_ref,
                },
            )
            item["vales"] += decrypt_decimal(row["valor_utilizado"])
        return vales

    def invalidar_cache_analytics(self) -> int:
        """Limpar cache de analytics"""
        return invalidar_caches_derivados(self.cache)
