"""
KPI Service - Cálculo de Indicadores de Desempenho
Calcula métricas: assiduidade, atrasos, horas extras, absenteísmo
"""

from collections.abc import Mapping
from datetime import date, datetime, timedelta

from nucleo.database import get_db
from nucleo.field_crypto import decrypt_text
from nucleo.jornada import aplica_horario_fixo, eh_mensalista

type FilterScalar = int | str
type NormalizedFilters = dict[str, FilterScalar]
type FiltersInput = Mapping[str, object] | None
type AsOfDate = date | datetime | None
type KPIResult = dict[str, object]


class KPIService:
    """Serviço de cálculo de KPIs analíticos"""

    @staticmethod
    def normalizar_filtros(filters: FiltersInput = None) -> NormalizedFilters:
        normalized: NormalizedFilters = {}
        if not filters:
            return normalized

        raw_funcionario_id = filters.get('funcionario_id')
        if raw_funcionario_id not in (None, '', 0, '0'):
            normalized['funcionario_id'] = int(str(raw_funcionario_id))

        if filters.get('departamento'):
            normalized['departamento'] = str(filters['departamento']).strip()

        if filters.get('turno'):
            normalized['turno'] = str(filters['turno']).strip()

        return normalized

    @staticmethod
    def _build_fato_filter_sql(
        mes: int,
        ano: int,
        filters: FiltersInput = None,
        alias: str = 'fp',
        apenas_mensal: bool = False,
        apenas_horario_fixo: bool = False,
        apenas_periodo_concluido: bool = False,
        as_of_date: AsOfDate = None,
    ) -> tuple[str, str, list[int | str]]:
        filtros = KPIService.normalizar_filtros(filters)
        joins = [f"JOIN funcionarios f_filter ON {alias}.funcionario_id = f_filter.id"]
        clauses = [f"{alias}.mes = ?", f"{alias}.ano = ?"]
        params: list[int | str] = [mes, ano]

        clauses.append("f_filter.ativo = 1")
        if apenas_mensal or apenas_horario_fixo:
            clauses.append("f_filter.tipo_pagamento = 'mensal'")
            clauses.append(
                f"(date(f_filter.data_admissao) IS NULL "
                f"OR date({alias}.data_registro) >= date(f_filter.data_admissao))"
            )
        if apenas_horario_fixo:
            clauses.append("COALESCE(f_filter.cnpj_terceirizado_hash, '') = ''")
        if apenas_periodo_concluido:
            data_limite = KPIService.data_limite_referencia(mes, ano, as_of_date)
            if data_limite:
                clauses.append(f"date({alias}.data_registro) <= ?")
                params.append(data_limite.isoformat())
            else:
                clauses.append("1 = 0")

        if filtros.get('funcionario_id'):
            clauses.append(f"{alias}.funcionario_id = ?")
            params.append(filtros['funcionario_id'])

        if filtros.get('turno'):
            clauses.append(f"{alias}.turno = ?")
            params.append(filtros['turno'])

        if filtros.get('departamento'):
            clauses.append("f_filter.departamento = ?")
            params.append(filtros['departamento'])

        return " ".join(joins), " AND ".join(clauses), params

    @staticmethod
    def _build_funcionario_filter_sql(
        filters: FiltersInput = None,
        alias: str = 'f',
        apenas_mensal: bool = False,
        apenas_horario_fixo: bool = False,
    ) -> tuple[str, list[int | str]]:
        filtros = KPIService.normalizar_filtros(filters)
        clauses = [f"{alias}.ativo = 1"]
        params: list[int | str] = []

        if apenas_mensal or apenas_horario_fixo:
            clauses.append(f"{alias}.tipo_pagamento = 'mensal'")
        if apenas_horario_fixo:
            clauses.append(f"COALESCE({alias}.cnpj_terceirizado_hash, '') = ''")

        if filtros.get('funcionario_id'):
            clauses.append(f"{alias}.id = ?")
            params.append(filtros['funcionario_id'])

        if filtros.get('departamento'):
            clauses.append(f"{alias}.departamento = ?")
            params.append(filtros['departamento'])

        return " AND ".join(clauses), params

    @staticmethod
    def _funcionario_aplica_calculo_mensal(funcionario_id: int) -> bool:
        row = get_db().execute(
            """
            SELECT tipo_pagamento, cnpj_terceirizado_hash
            FROM funcionarios
            WHERE id=? AND ativo=1
            """,
            (funcionario_id,),
        ).fetchone()
        if not row:
            return False
        return eh_mensalista(row)

    @staticmethod
    def _funcionario_aplica_horario_fixo(funcionario_id: int) -> bool:
        row = get_db().execute(
            """
            SELECT tipo_pagamento, cnpj_terceirizado_hash
            FROM funcionarios
            WHERE id=? AND ativo=1
            """,
            (funcionario_id,),
        ).fetchone()
        return aplica_horario_fixo(row)

    @staticmethod
    def calcular_dias_uteis(mes: int, ano: int) -> int:
        """Calcula dias úteis do mês completo, descontando feriados cadastrados."""
        import calendar

        dias_mes = calendar.monthrange(ano, mes)[1]
        return KPIService._calcular_dias_uteis_intervalo(
            date(ano, mes, 1),
            date(ano, mes, dias_mes),
        )

    @staticmethod
    def _hoje() -> date:
        return date.today()

    @staticmethod
    def _feriados_entre(inicio: date, fim: date) -> set[str]:
        try:
            return {
                str(row[0])[:10]
                for row in get_db().execute(
                    "SELECT data FROM feriados WHERE date(data) BETWEEN ? AND ?",
                    (inicio.isoformat(), fim.isoformat()),
                ).fetchall()
            }
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "kpi", "etapa": "feriados_periodo"})
            return set()

    @staticmethod
    def _feriados_mes(mes: int, ano: int) -> set[str]:
        """Retorna feriados do mês como set de strings YYYY-MM-DD para lookup O(1)."""
        try:
            return {
                str(row[0])[:10]
                for row in get_db().execute(
                    "SELECT data FROM feriados WHERE CAST(strftime('%m', data) AS INTEGER) = ? AND CAST(strftime('%Y', data) AS INTEGER) = ?",
                    (mes, ano),
                ).fetchall()
            }
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "kpi", "etapa": "feriados_mes"})
            return set()

    @staticmethod
    def _calcular_dias_uteis_intervalo_com_feriados(inicio: date, fim: date, feriados: set[str]) -> int:
        """Versão otimizada que recebe feriados pré-carregados."""
        if not inicio or not fim or fim < inicio:
            return 0
        total = 0
        atual = inicio
        while atual <= fim:
            if atual.weekday() < 5 and atual.isoformat() not in feriados:
                total += 1
            atual += timedelta(days=1)
        return total

    @staticmethod
    def _calcular_dias_uteis_referencia_com_feriados(
        mes: int,
        ano: int,
        feriados: set[str],
        as_of_date: AsOfDate = None,
        data_admissao: object = None,
    ) -> int:
        """Versão otimizada que recebe feriados pré-carregados."""
        import calendar

        referencia = as_of_date or KPIService._hoje()
        if isinstance(referencia, datetime):
            referencia = referencia.date()
        inicio = date(ano, mes, 1)
        fim_mes = date(ano, mes, calendar.monthrange(ano, mes)[1])
        if inicio > referencia:
            return 0
        fim = min(fim_mes, referencia - timedelta(days=1)) if (ano, mes) == (referencia.year, referencia.month) else fim_mes

        if data_admissao:
            try:
                admissao = datetime.strptime(str(data_admissao)[:10], "%Y-%m-%d").date()
                inicio = max(inicio, admissao)
            except (TypeError, ValueError):
                pass
        return KPIService._calcular_dias_uteis_intervalo_com_feriados(inicio, fim, feriados)

    @staticmethod
    def _calcular_dias_uteis_intervalo(inicio: date, fim: date) -> int:
        if not inicio or not fim or fim < inicio:
            return 0
        feriados = KPIService._feriados_entre(inicio, fim)
        total = 0
        atual = inicio
        while atual <= fim:
            if atual.weekday() < 5 and atual.isoformat() not in feriados:
                total += 1
            atual += timedelta(days=1)
        return total

    @staticmethod
    def calcular_dias_uteis_referencia(
        mes: int,
        ano: int,
        as_of_date: AsOfDate = None,
        data_admissao: object = None,
    ) -> int:
        """Dias já concluídos: até ontem no mês aberto; zero no futuro."""
        import calendar

        referencia = as_of_date or KPIService._hoje()
        if isinstance(referencia, datetime):
            referencia = referencia.date()
        inicio = date(ano, mes, 1)
        fim_mes = date(ano, mes, calendar.monthrange(ano, mes)[1])
        if inicio > referencia:
            return 0
        fim = min(fim_mes, referencia - timedelta(days=1)) if (ano, mes) == (referencia.year, referencia.month) else fim_mes

        if data_admissao:
            try:
                admissao = datetime.strptime(str(data_admissao)[:10], "%Y-%m-%d").date()
                inicio = max(inicio, admissao)
            except (TypeError, ValueError):
                pass
        
        # Carregar feriados do mês uma única vez
        feriados = KPIService._feriados_mes(mes, ano)
        return KPIService._calcular_dias_uteis_intervalo_com_feriados(inicio, fim, feriados)

    @staticmethod
    def data_limite_referencia(
        mes: int, ano: int, as_of_date: AsOfDate = None
    ) -> date | None:
        import calendar

        referencia = as_of_date or KPIService._hoje()
        if isinstance(referencia, datetime):
            referencia = referencia.date()
        inicio = date(ano, mes, 1)
        if inicio > referencia:
            return None
        fim_mes = date(ano, mes, calendar.monthrange(ano, mes)[1])
        if (ano, mes) == (referencia.year, referencia.month):
            limite = referencia - timedelta(days=1)
            return limite if limite >= inicio else None
        return fim_mes

    @staticmethod
    def calcular_presencas_esperadas(
        mes: int,
        ano: int,
        filters: FiltersInput = None,
        as_of_date: AsOfDate = None,
    ) -> int:
        """Soma dias úteis esperados por CLT, respeitando admissão e filtros."""
        filtros = KPIService.normalizar_filtros(filters)
        db = get_db()
        
        # Carregar feriados do mês uma única vez
        feriados = KPIService._feriados_mes(mes, ano)
        
        if filtros.get('turno'):
            joins, where_sql, params = KPIService._build_fato_filter_sql(
                mes,
                ano,
                filtros,
                apenas_mensal=True,
                apenas_periodo_concluido=True,
                as_of_date=as_of_date,
            )
            rows = db.execute(
                f"""
                SELECT DISTINCT f_filter.id, f_filter.data_admissao
                FROM fato_ponto_dia fp
                {joins}
                WHERE {where_sql}
                """,
                params,
            ).fetchall()
        else:
            where_sql, params = KPIService._build_funcionario_filter_sql(
                filtros,
                alias='f',
                apenas_mensal=True,
            )
            rows = db.execute(
                f"SELECT f.id, f.data_admissao FROM funcionarios f WHERE {where_sql}",
                params,
            ).fetchall()
        
        total = 0
        for row in rows:
            total += KPIService._calcular_dias_uteis_referencia_com_feriados(
                mes,
                ano,
                feriados,
                as_of_date=as_of_date,
                data_admissao=row['data_admissao'],
            )
        return total

    @staticmethod
    def calcular_dias_uteis_funcionario(
        funcionario_id: int, mes: int, ano: int, as_of_date: AsOfDate = None
    ) -> int:
        row = get_db().execute(
            "SELECT data_admissao FROM funcionarios WHERE id=?",
            (funcionario_id,),
        ).fetchone()
        return KPIService.calcular_dias_uteis_referencia(
            mes,
            ano,
            as_of_date=as_of_date,
            data_admissao=row["data_admissao"] if row else None,
        )

    @staticmethod
    def calcular_assiduidade(
        funcionario_id: int, mes: int, ano: int, as_of_date: AsOfDate = None
    ) -> KPIResult:
        """
        Calcula taxa de assiduidade de um funcionário
        Taxa = (Dias presentes / Dias úteis) × 100
        """
        db = get_db()
        cursor = db.cursor()

        dias_uteis = KPIService.calcular_dias_uteis_funcionario(
            funcionario_id,
            mes,
            ano,
            as_of_date,
        )
        if not KPIService._funcionario_aplica_calculo_mensal(funcionario_id):
            return {
                'funcionario_id': funcionario_id,
                'mes': mes,
                'ano': ano,
                'dias_uteis': dias_uteis,
                'dias_presentes': 0,
                'dias_ausentes': 0,
                'taxa_assiduidade': 0.0,
                'aplicavel': False,
                'motivo_nao_aplicavel': 'PJ/Horista não possui jornada fixa.',
            }

        # Dias presentes - usando LEFT JOIN ao invés de NOT EXISTS para performance
        data_limite = KPIService.data_limite_referencia(mes, ano, as_of_date)
        if not data_limite:
            dias_presentes = 0
        else:
            cursor.execute('''
                SELECT COUNT(*) as dias_presentes
                FROM fato_ponto_dia fp
                JOIN funcionarios f ON f.id = fp.funcionario_id
                LEFT JOIN feriados fer ON date(fer.data) = date(fp.data_registro)
                WHERE fp.funcionario_id = ? AND fp.mes = ? AND fp.ano = ?
                  AND fp.presente = 1 AND date(fp.data_registro) <= ?
                  AND (date(f.data_admissao) IS NULL
                       OR date(fp.data_registro) >= date(f.data_admissao))
                  AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                  AND fer.data IS NULL
            ''', (funcionario_id, mes, ano, data_limite.isoformat()))
            resultado = cursor.fetchone()
            dias_presentes = resultado[0] if resultado else 0

        taxa = (dias_presentes / dias_uteis * 100) if dias_uteis > 0 else 0

        return {
            'funcionario_id': funcionario_id,
            'mes': mes,
            'ano': ano,
            'dias_uteis': dias_uteis,
            'dias_presentes': dias_presentes,
            'dias_ausentes': dias_uteis - dias_presentes,
            'taxa_assiduidade': round(taxa, 2),
            'aplicavel': True
        }

    @staticmethod
    def calcular_absenteismo(
        funcionario_id: int, mes: int, ano: int, as_of_date: AsOfDate = None
    ) -> KPIResult:
        """Calcula absenteísmo apenas quando há jornada CLT aplicável."""
        dias_uteis = KPIService.calcular_dias_uteis_funcionario(
            funcionario_id,
            mes,
            ano,
            as_of_date,
        )
        if not KPIService._funcionario_aplica_calculo_mensal(funcionario_id):
            return {
                'funcionario_id': funcionario_id,
                'mes': mes,
                'ano': ano,
                'faltas': 0,
                'taxa_absenteismo': 0.0,
                'aplicavel': False,
                'motivo_nao_aplicavel': 'PJ/Horista não possui jornada fixa.',
            }

        data_limite = KPIService.data_limite_referencia(mes, ano, as_of_date)
        if not data_limite:
            faltas = 0
        else:
            resultado = get_db().execute(
                """
                SELECT COUNT(*) AS faltas
                FROM fato_ponto_dia fp
                JOIN funcionarios f ON f.id = fp.funcionario_id
                LEFT JOIN feriados fer ON date(fer.data) = date(fp.data_registro)
                WHERE fp.funcionario_id=? AND fp.mes=? AND fp.ano=?
                  AND fp.presente=0 AND fp.tipo_dia='normal'
                  AND date(fp.data_registro) <= ?
                  AND (date(f.data_admissao) IS NULL
                       OR date(fp.data_registro) >= date(f.data_admissao))
                  AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                  AND fer.data IS NULL
                """,
                (funcionario_id, mes, ano, data_limite.isoformat()),
            ).fetchone()
            faltas = resultado[0] if resultado else 0
        taxa = (faltas / dias_uteis * 100) if dias_uteis > 0 else 0
        return {
            'funcionario_id': funcionario_id,
            'mes': mes,
            'ano': ano,
            'faltas': faltas,
            'taxa_absenteismo': round(taxa, 2),
            'aplicavel': True,
        }

    @staticmethod
    def calcular_pontualidade(
        funcionario_id: int, mes: int, ano: int, as_of_date: AsOfDate = None
    ) -> KPIResult:
        """
        Calcula taxa de pontualidade
        Taxa = (Dias no horário / Dias presentes) × 100
        """
        db = get_db()
        cursor = db.cursor()

        if not KPIService._funcionario_aplica_horario_fixo(funcionario_id):
            return {
                'funcionario_id': funcionario_id,
                'mes': mes,
                'ano': ano,
                'dias_no_horario': 0,
                'dias_atrasados': 0,
                'total_minutos_atraso': 0,
                'atraso_medio_minutos': 0.0,
                'taxa_pontualidade': 0.0,
                'aplicavel': False,
                'motivo_nao_aplicavel': 'PJ/Horista não possui jornada fixa.',
            }

        data_limite = KPIService.data_limite_referencia(mes, ano, as_of_date)
        if not data_limite:
            return {
                'funcionario_id': funcionario_id,
                'mes': mes,
                'ano': ano,
                'dias_no_horario': 0,
                'dias_atrasados': 0,
                'total_minutos_atraso': 0,
                'atraso_medio_minutos': 0.0,
                'taxa_pontualidade': 0.0,
                'aplicavel': True,
            }

        # Total de dias presentes - usando LEFT JOIN ao invés de NOT EXISTS
        cursor.execute('''
            SELECT COUNT(*) as dias_presentes
            FROM fato_ponto_dia fp
            JOIN funcionarios f ON f.id = fp.funcionario_id
            LEFT JOIN feriados fer ON date(fer.data) = date(fp.data_registro)
            WHERE fp.funcionario_id = ? AND fp.mes = ? AND fp.ano = ? AND fp.presente = 1
              AND date(fp.data_registro) <= ?
              AND (date(f.data_admissao) IS NULL
                   OR date(fp.data_registro) >= date(f.data_admissao))
              AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
              AND fer.data IS NULL
        ''', (funcionario_id, mes, ano, data_limite.isoformat()))

        dias_presentes = cursor.fetchone()[0] or 0

        # Dias SEM atraso - usando LEFT JOIN
        cursor.execute('''
            SELECT COUNT(*) as dias_no_horario
            FROM fato_ponto_dia fp
            JOIN funcionarios f ON f.id = fp.funcionario_id
            LEFT JOIN feriados fer ON date(fer.data) = date(fp.data_registro)
            WHERE fp.funcionario_id = ? AND fp.mes = ? AND fp.ano = ?
              AND fp.presente = 1 AND fp.atraso_minutos = 0
              AND date(fp.data_registro) <= ?
              AND (date(f.data_admissao) IS NULL
                   OR date(fp.data_registro) >= date(f.data_admissao))
              AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
              AND fer.data IS NULL
        ''', (funcionario_id, mes, ano, data_limite.isoformat()))

        dias_no_horario = cursor.fetchone()[0] or 0

        # Total de minutos atrasados - usando LEFT JOIN
        cursor.execute('''
            SELECT SUM(atraso_minutos) as total_minutos
            FROM fato_ponto_dia fp
            JOIN funcionarios f ON f.id = fp.funcionario_id
            LEFT JOIN feriados fer ON date(fer.data) = date(fp.data_registro)
            WHERE fp.funcionario_id = ? AND fp.mes = ? AND fp.ano = ? AND fp.presente = 1
              AND date(fp.data_registro) <= ?
              AND (date(f.data_admissao) IS NULL
                   OR date(fp.data_registro) >= date(f.data_admissao))
              AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
              AND fer.data IS NULL
        ''', (funcionario_id, mes, ano, data_limite.isoformat()))

        resultado = cursor.fetchone()
        total_minutos_atraso = resultado[0] if resultado[0] else 0

        taxa = (dias_no_horario / dias_presentes * 100) if dias_presentes > 0 else 0

        return {
            'funcionario_id': funcionario_id,
            'mes': mes,
            'ano': ano,
            'dias_no_horario': dias_no_horario,
            'dias_atrasados': dias_presentes - dias_no_horario,
            'total_minutos_atraso': total_minutos_atraso,
            'atraso_medio_minutos': round(total_minutos_atraso / max(1, dias_presentes - dias_no_horario), 1),
            'taxa_pontualidade': round(taxa, 2)
        }

    @staticmethod
    def calcular_horas_extras(
        funcionario_id: int, mes: int, ano: int, as_of_date: AsOfDate = None
    ) -> KPIResult:
        """Calcula horas extras CLT somente em dias já concluídos e pós-admissão."""
        db = get_db()
        cursor = db.cursor()

        if not KPIService._funcionario_aplica_calculo_mensal(funcionario_id):
            return {
                'funcionario_id': funcionario_id,
                'mes': mes,
                'ano': ano,
                'total_horas_extras': 0.0,
                'dias_com_horas_extras': 0,
                'media_horas_extras': 0.0,
                'aplicavel': False,
                'motivo_nao_aplicavel': 'PJ/Horista é remunerado pelas horas realizadas.',
            }

        data_limite = KPIService.data_limite_referencia(mes, ano, as_of_date)
        if not data_limite:
            return {
                'funcionario_id': funcionario_id,
                'mes': mes,
                'ano': ano,
                'total_horas_extras': 0.0,
                'dias_com_horas_extras': 0,
                'media_horas_extras': 0.0,
                'aplicavel': True,
            }

        cursor.execute('''
            SELECT SUM(horas_extras) as total_horas
            FROM fato_ponto_dia fp
            JOIN funcionarios f ON f.id = fp.funcionario_id
            WHERE fp.funcionario_id = ? AND fp.mes = ? AND fp.ano = ?
              AND date(fp.data_registro) <= ?
              AND (date(f.data_admissao) IS NULL
                   OR date(fp.data_registro) >= date(f.data_admissao))
        ''', (funcionario_id, mes, ano, data_limite.isoformat()))

        resultado = cursor.fetchone()
        total_horas = resultado[0] if resultado[0] else 0

        # Quantidade de dias com horas extras
        cursor.execute('''
            SELECT COUNT(*) as dias_com_he
            FROM fato_ponto_dia fp
            JOIN funcionarios f ON f.id = fp.funcionario_id
            WHERE fp.funcionario_id = ? AND fp.mes = ? AND fp.ano = ?
              AND fp.horas_extras > 0 AND date(fp.data_registro) <= ?
              AND (date(f.data_admissao) IS NULL
                   OR date(fp.data_registro) >= date(f.data_admissao))
        ''', (funcionario_id, mes, ano, data_limite.isoformat()))

        dias_com_he = cursor.fetchone()[0] or 0

        return {
            'funcionario_id': funcionario_id,
            'mes': mes,
            'ano': ano,
            'total_horas_extras': round(total_horas, 2),
            'dias_com_horas_extras': dias_com_he,
            'media_horas_extras': round(total_horas / max(1, dias_com_he), 2),
            'aplicavel': True,
        }

    @staticmethod
    def calcular_kpis_geral(
        mes: int,
        ano: int,
        filters: FiltersInput = None,
        as_of_date: AsOfDate = None,
    ) -> KPIResult:
        """Calcula KPIs gerais da empresa"""
        db = get_db()
        cursor = db.cursor()
        filtros = KPIService.normalizar_filtros(filters)

        dias_uteis = KPIService.calcular_dias_uteis_referencia(
            mes,
            ano,
            as_of_date=as_of_date,
        )

        # Total de funcionários ativos
        if filtros.get('turno'):
            join_sql, where_sql, params = KPIService._build_fato_filter_sql(mes, ano, filtros)
            cursor.execute(
                f'''
                SELECT COUNT(DISTINCT fp.funcionario_id)
                FROM fato_ponto_dia fp
                {join_sql}
                WHERE {where_sql}
                ''',
                params,
            )
            total_funcionarios = cursor.fetchone()[0] or 0
            join_jornada_sql, where_jornada_sql, params_jornada = KPIService._build_fato_filter_sql(
                mes,
                ano,
                filtros,
                apenas_mensal=True,
                apenas_periodo_concluido=True,
                as_of_date=as_of_date,
            )
            total_funcionarios_jornada = cursor.execute(
                f"""
                SELECT COUNT(DISTINCT fp.funcionario_id)
                FROM fato_ponto_dia fp
                {join_jornada_sql}
                WHERE {where_jornada_sql}
                """,
                params_jornada,
            ).fetchone()[0] or 0
        else:
            where_func, params_func = KPIService._build_funcionario_filter_sql(filtros)
            cursor.execute(f'SELECT COUNT(*) FROM funcionarios f WHERE {where_func}', params_func)
            total_funcionarios = cursor.fetchone()[0] or 0
            where_jornada_func, params_jornada_func = KPIService._build_funcionario_filter_sql(
                filtros,
                apenas_mensal=True,
            )
            total_funcionarios_jornada = cursor.execute(
                f'SELECT COUNT(*) FROM funcionarios f WHERE {where_jornada_func}',
                params_jornada_func,
            ).fetchone()[0] or 0

        join_sql, where_sql, params = KPIService._build_fato_filter_sql(mes, ano, filtros)
        join_jornada_sql, where_jornada_sql, params_jornada = KPIService._build_fato_filter_sql(
            mes,
            ano,
            filtros,
            apenas_mensal=True,
            apenas_periodo_concluido=True,
            as_of_date=as_of_date,
        )
        join_horario_sql, where_horario_sql, params_horario = KPIService._build_fato_filter_sql(
            mes,
            ano,
            filtros,
            apenas_horario_fixo=True,
            apenas_periodo_concluido=True,
            as_of_date=as_of_date,
        )

        # Dias presentes totais
        cursor.execute(f'''
            SELECT COUNT(*) as total_presentes
            FROM fato_ponto_dia
            {join_sql}
            WHERE {where_sql} AND fp.presente = 1
        '''.replace('FROM fato_ponto_dia', 'FROM fato_ponto_dia fp'), params)
        total_presentes = cursor.fetchone()[0] or 0

        total_presentes_jornada = cursor.execute(
            f'''
            SELECT COUNT(*)
            FROM fato_ponto_dia fp
            {join_jornada_sql}
            LEFT JOIN feriados fer ON date(fer.data) = date(fp.data_registro)
            WHERE {where_jornada_sql} AND fp.presente = 1
              AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
              AND fer.data IS NULL
            ''',
            params_jornada,
        ).fetchone()[0] or 0

        # Dias faltados - usando LEFT JOIN
        cursor.execute(f'''
            SELECT COUNT(*) as total_faltas
            FROM fato_ponto_dia fp
            {join_jornada_sql}
            LEFT JOIN feriados fer ON date(fer.data) = date(fp.data_registro)
            WHERE {where_jornada_sql} AND fp.presente = 0 AND fp.tipo_dia = 'normal'
              AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
              AND fer.data IS NULL
        ''', params_jornada)
        total_faltas = cursor.fetchone()[0] or 0

        # Total de atrasos - usando LEFT JOIN
        cursor.execute(f'''
            SELECT COUNT(*) as total_atrasos
            FROM fato_ponto_dia fp
            {join_horario_sql}
            LEFT JOIN feriados fer ON date(fer.data) = date(fp.data_registro)
            WHERE {where_horario_sql} AND fp.atraso_minutos > 0
              AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
              AND fer.data IS NULL
        ''', params_horario)
        total_atrasos = cursor.fetchone()[0] or 0

        # Total de horas extras
        cursor.execute(f'''
            SELECT SUM(horas_extras) as total_he
            FROM fato_ponto_dia fp
            {join_jornada_sql}
            WHERE {where_jornada_sql}
        ''', params_jornada)
        total_he = cursor.fetchone()[0] or 0

        # Taxa geral de assiduidade
        presencas_esperadas = KPIService.calcular_presencas_esperadas(
            mes,
            ano,
            filtros,
            as_of_date=as_of_date,
        )
        taxa_assiduidade = (total_presentes_jornada / presencas_esperadas * 100) if presencas_esperadas > 0 else 0

        # Taxa de absenteísmo
        taxa_absenteismo = (total_faltas / presencas_esperadas * 100) if presencas_esperadas > 0 else 0

        return {
            'mes': mes,
            'ano': ano,
            'dias_uteis': dias_uteis,
            'total_funcionarios': total_funcionarios,
            'total_funcionarios_jornada': total_funcionarios_jornada,
            'total_funcionarios_mensais': total_funcionarios_jornada,
            'total_presentes': total_presentes,
            'total_presentes_jornada': total_presentes_jornada,
            'total_presentes_mensais': total_presentes_jornada,
            'total_faltas': total_faltas,
            'total_atrasos': total_atrasos,
            'total_horas_extras': round(total_he, 2),
            'taxa_assiduidade_geral': round(taxa_assiduidade, 2),
            'taxa_absenteismo_geral': round(taxa_absenteismo, 2),
            'presencas_esperadas': presencas_esperadas,
            'jornada_aplicavel': presencas_esperadas > 0,
            'filters': filtros,
        }

    @staticmethod
    def calcular_kpis_departamento(
        departamento: str,
        mes: int,
        ano: int,
        filters: FiltersInput = None,
        as_of_date: AsOfDate = None,
    ) -> KPIResult:
        """Calcula KPIs de um departamento"""
        db = get_db()
        cursor = db.cursor()
        filtros = KPIService.normalizar_filtros(filters)

        if filtros.get('departamento') and filtros['departamento'] != departamento:
            return {}

        filtros['departamento'] = departamento

        # Funcionários no departamento
        where_func, params_func = KPIService._build_funcionario_filter_sql(filtros)
        cursor.execute(f'''
            SELECT COUNT(*) FROM funcionarios f
            WHERE {where_func}
        ''', params_func)
        total_func = cursor.fetchone()[0] or 0

        if total_func == 0:
            return {}

        where_func_jornada, params_func_jornada = KPIService._build_funcionario_filter_sql(
            filtros,
            apenas_mensal=True,
        )
        total_func_jornada = cursor.execute(
            f'SELECT COUNT(*) FROM funcionarios f WHERE {where_func_jornada}',
            params_func_jornada,
        ).fetchone()[0] or 0

        join_sql, where_sql, params = KPIService._build_fato_filter_sql(mes, ano, filtros)
        join_jornada_sql, where_jornada_sql, params_jornada = KPIService._build_fato_filter_sql(
            mes,
            ano,
            filtros,
            apenas_mensal=True,
            apenas_periodo_concluido=True,
            as_of_date=as_of_date,
        )
        join_horario_sql, where_horario_sql, params_horario = KPIService._build_fato_filter_sql(
            mes,
            ano,
            filtros,
            apenas_horario_fixo=True,
            apenas_periodo_concluido=True,
            as_of_date=as_of_date,
        )

        # Presentes
        cursor.execute(f'''
            SELECT COUNT(DISTINCT f.id) as presentes
            FROM fato_ponto_dia fp
            JOIN funcionarios f ON fp.funcionario_id = f.id
            {join_sql}
            WHERE {where_sql} AND fp.presente = 1
        ''', params)
        presentes = cursor.fetchone()[0] or 0

        presentes_jornada = cursor.execute(
            f'''
            SELECT COUNT(*)
            FROM fato_ponto_dia fp
            {join_jornada_sql}
            LEFT JOIN feriados fer ON date(fer.data) = date(fp.data_registro)
            WHERE {where_jornada_sql} AND fp.presente = 1
              AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
              AND fer.data IS NULL
            ''',
            params_jornada,
        ).fetchone()[0] or 0

        # Faltas - usando LEFT JOIN
        cursor.execute(f'''
            SELECT COUNT(*) as faltas
            FROM fato_ponto_dia fp
            JOIN funcionarios f ON fp.funcionario_id = f.id
            {join_jornada_sql}
            LEFT JOIN feriados fer ON date(fer.data) = date(fp.data_registro)
            WHERE {where_jornada_sql} AND fp.presente = 0 AND fp.tipo_dia = 'normal'
              AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
              AND fer.data IS NULL
        ''', params_jornada)
        faltas = cursor.fetchone()[0] or 0

        # Atrasos - usando LEFT JOIN
        cursor.execute(f'''
            SELECT COUNT(*) as atrasos
            FROM fato_ponto_dia fp
            JOIN funcionarios f ON fp.funcionario_id = f.id
            {join_horario_sql}
            LEFT JOIN feriados fer ON date(fer.data) = date(fp.data_registro)
            WHERE {where_horario_sql} AND fp.atraso_minutos > 0
              AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
              AND fer.data IS NULL
        ''', params_horario)
        atrasos = cursor.fetchone()[0] or 0

        # Horas extras
        cursor.execute(f'''
            SELECT SUM(horas_extras) as he
            FROM fato_ponto_dia fp
            JOIN funcionarios f ON fp.funcionario_id = f.id
            {join_jornada_sql}
            WHERE {where_jornada_sql}
        ''', params_jornada)
        horas_extras = cursor.fetchone()[0] or 0

        presencas_esperadas = KPIService.calcular_presencas_esperadas(
            mes,
            ano,
            filtros,
            as_of_date=as_of_date,
        )
        taxa_assiduidade = (presentes_jornada / presencas_esperadas * 100) if presencas_esperadas > 0 else 0
        taxa_absenteismo = (faltas / presencas_esperadas * 100) if presencas_esperadas > 0 else 0

        return {
            'departamento': departamento,
            'mes': mes,
            'ano': ano,
            'total_funcionarios': total_func,
            'total_funcionarios_jornada': total_func_jornada,
            'total_funcionarios_mensais': total_func_jornada,
            'presentes': presentes,
            'presentes_jornada': presentes_jornada,
            'presentes_mensais': presentes_jornada,
            'faltas': faltas,
            'atrasos': atrasos,
            'horas_extras': round(horas_extras, 2),
            'taxa_assiduidade': round(taxa_assiduidade, 2),
            'taxa_absenteismo': round(taxa_absenteismo, 2),
            'jornada_aplicavel': presencas_esperadas > 0,
            'filters': filtros,
        }

    @staticmethod
    def listar_top_atrasos(
        mes: int,
        ano: int,
        limite: int = 10,
        filters: FiltersInput = None,
        as_of_date: AsOfDate = None,
    ) -> list[KPIResult]:
        """Lista funcionários com mais atrasos"""
        db = get_db()
        cursor = db.cursor()
        join_sql, where_sql, params = KPIService._build_fato_filter_sql(
            mes,
            ano,
            filters,
            apenas_horario_fixo=True,
            apenas_periodo_concluido=True,
            as_of_date=as_of_date,
        )

        cursor.execute(f'''
            SELECT f.id, f.nome, COUNT(*) as total_atrasos, SUM(fp.atraso_minutos) as total_minutos
            FROM fato_ponto_dia fp
            JOIN funcionarios f ON fp.funcionario_id = f.id
            {join_sql}
            LEFT JOIN feriados fer ON date(fer.data) = date(fp.data_registro)
            WHERE {where_sql} AND fp.atraso_minutos > 0
              AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
              AND fer.data IS NULL
            GROUP BY f.id, f.nome
            ORDER BY total_atrasos DESC
            LIMIT ?
        ''', [*params, limite])

        resultados = cursor.fetchall()
        return [
            {
                'funcionario_id': r[0],
                'nome': decrypt_text(r[1]),
                'total_atrasos': r[2],
                'total_minutos': r[3],
                'atraso_medio': round(r[3] / max(1, r[2]), 1)
            }
            for r in resultados
        ]

    @staticmethod
    def listar_faltas_frequentes(
        mes: int,
        ano: int,
        limite: int = 10,
        filters: FiltersInput = None,
        as_of_date: AsOfDate = None,
    ) -> list[KPIResult]:
        """Lista funcionários com mais faltas"""
        db = get_db()
        cursor = db.cursor()
        join_sql, where_sql, params = KPIService._build_fato_filter_sql(
            mes,
            ano,
            filters,
            apenas_mensal=True,
            apenas_periodo_concluido=True,
            as_of_date=as_of_date,
        )

        cursor.execute(f'''
            SELECT f.id, f.nome, COUNT(*) as total_faltas
            FROM fato_ponto_dia fp
            JOIN funcionarios f ON fp.funcionario_id = f.id
            {join_sql}
            LEFT JOIN feriados fer ON date(fer.data) = date(fp.data_registro)
            WHERE {where_sql} AND fp.presente = 0 AND fp.tipo_dia = 'normal'
              AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
              AND fer.data IS NULL
            GROUP BY f.id, f.nome
            ORDER BY total_faltas DESC
            LIMIT ?
        ''', [*params, limite])

        resultados = cursor.fetchall()
        return [
            {
                'funcionario_id': r[0],
                'nome': decrypt_text(r[1]),
                'total_faltas': r[2]
            }
            for r in resultados
        ]

    @staticmethod
    def calcular_distribuicao_turnos(
        mes: int, ano: int, filters: FiltersInput = None
    ) -> list[KPIResult]:
        """Calcula distribuição de funcionários por turno"""
        db = get_db()
        cursor = db.cursor()
        join_sql, where_sql, params = KPIService._build_fato_filter_sql(mes, ano, filters)

        cursor.execute(f'''
            SELECT turno, COUNT(DISTINCT funcionario_id) as total
            FROM fato_ponto_dia
            {join_sql}
            WHERE {where_sql} AND presente = 1
            GROUP BY turno
        '''.replace('FROM fato_ponto_dia', 'FROM fato_ponto_dia fp'), params)

        resultados = cursor.fetchall()
        total = sum(r[1] for r in resultados)

        return [
            {
                'turno': r[0] or 'Não informado',
                'total': r[1],
                'percentual': round(r[1] / max(1, total) * 100, 2)
            }
            for r in resultados
        ]

    @staticmethod
    def calcular_presenca_diaria(
        mes: int, ano: int, filters: FiltersInput = None
    ) -> list[KPIResult]:
        """Calcula presença diária para o mês"""
        db = get_db()
        cursor = db.cursor()
        join_sql, where_sql, params = KPIService._build_fato_filter_sql(mes, ano, filters)

        cursor.execute(f'''
            SELECT 
                DATE(fp.data_registro) as data,
                COUNT(DISTINCT fp.funcionario_id) as presentes
            FROM fato_ponto_dia fp
            {join_sql}
            WHERE {where_sql} AND fp.presente = 1
            GROUP BY DATE(fp.data_registro)
            ORDER BY data
        ''', params)

        resultados = cursor.fetchall()

        return [
            {
                'data': r[0],
                'presentes': r[1]
            }
            for r in resultados
        ]
