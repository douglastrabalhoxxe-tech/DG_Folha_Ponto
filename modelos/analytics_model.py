"""
Modelo de Analytics - Tabelas de Fatos para BI
Armazena dados pré-agregados para dashboards rápidos
"""

import sqlite3
from collections.abc import Iterable
from datetime import date, datetime
from typing import Any

from nucleo.database import get_db
from nucleo.field_crypto import decrypt_decimal, encrypt_decimal
from nucleo.jornada import aplica_horario_fixo, eh_mensalista


class AnalyticsModel:
    """Gerenciador de tabelas analíticas e pré-cálculos"""

    @staticmethod
    def _ensure_column(
        cursor: sqlite3.Cursor,
        table_name: str,
        column_name: str,
        column_definition: str,
    ) -> None:
        existing_columns = {
            row[1]
            for row in cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
        }
        if column_name not in existing_columns:
            cursor.execute(
                f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_definition}"
            )

    @staticmethod
    def _status_to_ativo(status: Any):
        normalized = str(status or "").strip().lower()
        return 0 if normalized in {"inativo", "inactive", "desligado"} else 1

    @staticmethod
    def _clean_time(value: Any):
        raw = str(value or "").strip()
        if not raw or raw.upper() == "FALTA":
            return None
        return raw

    @staticmethod
    def _first_time(row: Any):
        for field in ("entrada1", "entrada2", "entrada3"):
            value = AnalyticsModel._clean_time(row[field])
            if value:
                return value
        return None

    @staticmethod
    def _last_time(row: Any):
        for field in ("saida3", "saida2", "saida1"):
            value = AnalyticsModel._clean_time(row[field])
            if value:
                return value
        return None

    @staticmethod
    def _infer_turno(hora_entrada: Any):
        if not hora_entrada:
            return "nao_informado"
        hour = int(hora_entrada.split(":", 1)[0])
        if hour < 12:
            return "matutino"
        if hour < 18:
            return "vespertino"
        return "noturno"

    @staticmethod
    def _infer_tipo_dia(status_dia: Any, data_registro: Any, feriados: Any):
        normalized = str(status_dia or "").strip().lower()
        if data_registro in feriados:
            return "feriado"
        if normalized in {"folga"}:
            return "folga"
        if normalized in {"atestado", "licenca", "licença", "abono"}:
            return "abono"
        if normalized in {"ferias", "férias"}:
            return "folga"
        return "normal"

    @staticmethod
    def _infer_presence(row: Any, hora_entrada: Any, hora_saida: Any):
        status_dia = str(row["status_dia"] or "").strip().lower()
        if status_dia in {"falta"}:
            return 0

        total_horas = float(row["total_horas"] or 0)
        if hora_entrada or hora_saida or total_horas > 0:
            return 1
        return 0

    @staticmethod
    def _infer_atraso_minutos(
        hora_entrada: Any,
        hora_entrada_esperada: Any="08:00",
        tolerancia_min: Any=0,
    ):
        if not hora_entrada:
            return 0

        entrada = datetime.strptime(hora_entrada[:5], "%H:%M")
        try:
            hora_limite = datetime.strptime(
                str(hora_entrada_esperada or "08:00")[:5],
                "%H:%M",
            )
        except (TypeError, ValueError):
            hora_limite = datetime.strptime("08:00", "%H:%M")
        if entrada <= hora_limite:
            return 0
        atraso = int((entrada - hora_limite).total_seconds() / 60)
        return atraso if atraso > max(0, int(tolerancia_min or 0)) else 0

    @staticmethod
    def _aplica_calculo_mensal(row: Any):
        """Mensalistas, inclusive PJ mensal, mantêm faltas e horas extras."""
        return eh_mensalista(row)

    @staticmethod
    def _aplica_horario_fixo(row: Any):
        """Atraso por hora de chegada não se aplica a PJ mensal com CNPJ."""
        return aplica_horario_fixo(row)

    @staticmethod
    def _build_fato_ponto_row(row: Any, feriados: Any):
        data_registro = row["data"]
        data_obj = datetime.strptime(data_registro, "%Y-%m-%d")
        hora_entrada = AnalyticsModel._first_time(row)
        hora_saida = AnalyticsModel._last_time(row)
        tipo_dia = AnalyticsModel._infer_tipo_dia(
            row["status_dia"], data_registro, feriados
        )
        presente = AnalyticsModel._infer_presence(row, hora_entrada, hora_saida)
        duracao_horas = float(row["total_horas"] or 0)
        aplica_mensal = AnalyticsModel._aplica_calculo_mensal(row)
        aplica_horario_fixo = AnalyticsModel._aplica_horario_fixo(row)
        atraso_minutos = (
            AnalyticsModel._infer_atraso_minutos(
                hora_entrada,
                row["hora_entrada_escala"],
                row["tolerancia_atraso_min"],
            )
            if presente and aplica_horario_fixo
            else 0
        )

        carga_horaria = float(row["carga_diaria_escala"] or row["carga_horaria"] or 8.0)
        saida_antecipada = 0
        if (
            aplica_mensal
            and presente
            and tipo_dia == "normal"
            and duracao_horas < carga_horaria
        ):
            saida_antecipada = int(round((carga_horaria - duracao_horas) * 60))

        horas_extras_50 = (
            round(float(row["horas_extras"] or 0), 2) if aplica_mensal else 0.0
        )
        horas_extras_100 = (
            round(float(row["horas_extras_100"] or 0), 2) if aplica_mensal else 0.0
        )
        horas_extras = round(horas_extras_50 + horas_extras_100, 2)

        if not aplica_mensal:
            tipo_dia = "sem_escala"
            status = "registrado" if presente else "sem_registro"
        elif not presente and tipo_dia == "normal":
            status = "falta"
        elif atraso_minutos > 0:
            status = "atraso"
        elif saida_antecipada > 0:
            status = "saida_antecipada"
        else:
            status = "normal"

        return (
            row["funcionario_id"],
            data_registro,
            presente,
            hora_entrada,
            hora_saida,
            round(duracao_horas, 2),
            tipo_dia,
            atraso_minutos,
            saida_antecipada,
            horas_extras,
            horas_extras_50,
            horas_extras_100,
            AnalyticsModel._infer_turno(hora_entrada),
            status,
            data_obj.month,
            data_obj.year,
            data_obj.isocalendar()[1],
            data_obj.strftime("%A"),
        )

    @staticmethod
    def criar_tabelas(
        db: sqlite3.Connection | None = None, *, commit: bool = True
    ) -> None:
        """Cria o schema analítico durante uma migração/boot controlado."""
        db = db or get_db()
        cursor = db.cursor()

        # Tabela 1: Fato de Ponto Diário (agregado por dia/funcionário)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS fato_ponto_dia (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                data_registro DATE NOT NULL,
                presente INTEGER DEFAULT 1,  -- 1 sim, 0 não
                hora_entrada TEXT,
                hora_saida TEXT,
                duracao_horas REAL DEFAULT 0,
                tipo_dia TEXT DEFAULT 'normal',  -- normal, feriado, folga, abono
                atraso_minutos INTEGER DEFAULT 0,
                saida_antecipada INTEGER DEFAULT 0,
                horas_extras REAL DEFAULT 0,
                horas_extras_50 REAL DEFAULT 0,
                horas_extras_100 REAL DEFAULT 0,
                turno TEXT DEFAULT 'matutino',  -- matutino, vespertino, noturno
                status TEXT DEFAULT 'normal',  -- normal, falta, atraso, saida_antecipada
                mes INTEGER,
                ano INTEGER,
                semana INTEGER,
                dia_semana TEXT,
                data_criacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id),
                UNIQUE(funcionario_id, data_registro)
            )
        """)
        AnalyticsModel._ensure_column(
            cursor, "fato_ponto_dia", "horas_extras_50", "REAL DEFAULT 0"
        )
        AnalyticsModel._ensure_column(
            cursor, "fato_ponto_dia", "horas_extras_100", "REAL DEFAULT 0"
        )

        # Tabela 2: Resumo Mensal por Funcionário
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS resumo_mensal_funcionario (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                dias_uteis INTEGER DEFAULT 0,
                dias_presentes INTEGER DEFAULT 0,
                dias_faltas INTEGER DEFAULT 0,
                total_atrasos INTEGER DEFAULT 0,
                total_minutos_atraso INTEGER DEFAULT 0,
                horas_trabalhadas REAL DEFAULT 0,
                horas_contratadas REAL DEFAULT 0,
                horas_extras REAL DEFAULT 0,
                taxa_assiduidade REAL DEFAULT 0,  -- %
                taxa_pontualidade REAL DEFAULT 0,  -- %
                saidas_antecipadas INTEGER DEFAULT 0,
                data_calculo TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id),
                UNIQUE(funcionario_id, mes, ano)
            )
        """)

        # Tabela 3: Resumo Mensal por Departamento
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS resumo_mensal_departamento (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                departamento TEXT NOT NULL,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                total_funcionarios INTEGER DEFAULT 0,
                funcionarios_presentes INTEGER DEFAULT 0,
                funcionarios_faltaram INTEGER DEFAULT 0,
                media_assiduidade REAL DEFAULT 0,  -- %
                media_pontualidade REAL DEFAULT 0,  -- %
                total_atrasos INTEGER DEFAULT 0,
                total_minutos_atraso INTEGER DEFAULT 0,
                total_horas_extras REAL DEFAULT 0,
                media_horas_trabalhadas REAL DEFAULT 0,
                eficiencia_media REAL DEFAULT 0,  -- %
                data_calculo TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(departamento, mes, ano)
            )
        """)

        # Tabela 4: Fato de Horas Extras
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS fato_horas_extras (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                data_extra DATE NOT NULL,
                horas REAL NOT NULL,
                motivo TEXT,
                departamento TEXT,
                mes INTEGER,
                ano INTEGER,
                custo_estimado REAL DEFAULT 0,
                data_criacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id)
            )
        """)

        # Tabela 5: Fato de Vales
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS fato_vales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                valor_concedido TEXT DEFAULT '0',
                valor_utilizado TEXT DEFAULT '0',
                saldo_restante TEXT DEFAULT '0',
                data_concessao DATE,
                data_utilizacao DATE,
                status TEXT DEFAULT 'disponivel',  -- disponivel, utilizado, expirado
                data_criacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id)
            )
        """)

        # Tabela 6: KPIs Diários (Cache de cálculos)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS kpi_cache_diario (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                data_referencia DATE NOT NULL,
                kpi_nome TEXT NOT NULL,
                kpi_valor REAL,
                kpi_json TEXT,  -- JSON com dados completos
                data_calculo TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(data_referencia, kpi_nome)
            )
        """)

        # Tabela 7: Alertas Gerados
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS alertas_analytics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo_alerta TEXT NOT NULL,  -- absenteismo_alto, atrasos_frequentes, etc
                funcionario_id INTEGER,
                departamento TEXT,
                severidade TEXT DEFAULT 'warning',  -- info, warning, critical
                titulo TEXT NOT NULL,
                descricao TEXT,
                dados_alerta TEXT,  -- JSON com contexto
                mes INTEGER,
                ano INTEGER,
                chave_alerta TEXT,
                resolvido INTEGER DEFAULT 0,
                data_criacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                data_resolucao TIMESTAMP,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id)
            )
        """)
        AnalyticsModel._ensure_column(cursor, "alertas_analytics", "mes", "INTEGER")
        AnalyticsModel._ensure_column(cursor, "alertas_analytics", "ano", "INTEGER")
        AnalyticsModel._ensure_column(
            cursor, "alertas_analytics", "chave_alerta", "TEXT"
        )

        # Índices para performance
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_fato_ponto_dia_func ON fato_ponto_dia(funcionario_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_fato_ponto_dia_data ON fato_ponto_dia(data_registro)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_fato_ponto_dia_mes_ano ON fato_ponto_dia(mes, ano)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_fato_ponto_func_periodo "
            "ON fato_ponto_dia(funcionario_id, ano, mes)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_resumo_mensal_func ON resumo_mensal_funcionario(funcionario_id, mes, ano)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_resumo_mensal_dept ON resumo_mensal_departamento(departamento, mes, ano)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_fato_extras ON fato_horas_extras(funcionario_id, mes, ano)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_fato_vales ON fato_vales(funcionario_id, mes, ano)"
        )
        cursor.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_alertas_analytics_chave
            ON alertas_analytics(chave_alerta)
            WHERE chave_alerta IS NOT NULL
            """)

        if commit:
            db.commit()

    @staticmethod
    def _period_bounds(mes: Any, ano: Any):
        mes = int(mes)
        ano = int(ano)
        if mes < 1 or mes > 12 or ano < 2000 or ano > 9999:
            raise ValueError("Periodo de analytics invalido.")
        inicio = date(ano, mes, 1)
        fim = date(ano + 1, 1, 1) if mes == 12 else date(ano, mes + 1, 1)
        return mes, ano, inicio.isoformat(), fim.isoformat()

    @staticmethod
    def _carregar_feriados(cursor: Any, inicio: Any=None, fim: Any=None):
        if inicio and fim:
            rows = cursor.execute(
                "SELECT data FROM feriados WHERE data >= ? AND data < ?",
                (inicio, fim),
            ).fetchall()
        else:
            rows = cursor.execute("SELECT data FROM feriados").fetchall()
        return {row[0] for row in rows}

    @staticmethod
    def _carregar_registros_operacionais(
        cursor: Any,
        *,
        funcionario_id: Any=None,
        inicio: Any=None,
        fim: Any=None,
    ):
        clauses: list[str] = []
        params: list[object] = []
        if funcionario_id is not None:
            clauses.append("rp.funcionario_id = ?")
            params.append(int(funcionario_id))
        if inicio and fim:
            clauses.extend(("rp.data >= ?", "rp.data < ?"))
            params.extend((inicio, fim))
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return cursor.execute(
            f"""
            SELECT
                rp.funcionario_id,
                rp.data,
                rp.entrada1,
                rp.saida1,
                rp.entrada2,
                rp.saida2,
                rp.entrada3,
                rp.saida3,
                rp.total_horas,
                rp.status_dia,
                rp.horas_extras,
                rp.horas_extras_100,
                rp.horas_falta,
                COALESCE(f.carga_horaria, 8.0) AS carga_horaria,
                f.tipo_pagamento,
                f.cnpj_terceirizado_hash,
                esc.hora_entrada AS hora_entrada_escala,
                esc.carga_diaria_horas AS carga_diaria_escala,
                COALESCE((
                    SELECT tolerancia_atraso_min
                    FROM analytics_regras_trabalhistas
                    WHERE id=1
                ), 0) AS tolerancia_atraso_min
            FROM registros_ponto rp
            JOIN funcionarios f ON f.id = rp.funcionario_id
            LEFT JOIN escalas_funcionarios esc ON esc.id = (
                SELECT e.id
                FROM escalas_funcionarios e
                WHERE e.funcionario_id = f.id
                  AND e.ativo = 1
                  AND instr(
                      ',' || replace(COALESCE(e.dias_semana, ''), ' ', '') || ',',
                      ',' || (((CAST(strftime('%w', rp.data) AS INTEGER) + 6) % 7)) || ','
                  ) > 0
                ORDER BY e.atualizado_em DESC, e.id DESC
                LIMIT 1
            )
            {where_sql}
            ORDER BY rp.data, rp.funcionario_id
            """,
            params,
        ).fetchall()

    @staticmethod
    def _carregar_vales_operacionais(
        cursor: Any,
        *,
        funcionario_id: Any=None,
        mes: Any=None,
        ano: Any=None,
    ):
        clauses: list[str] = []
        params: list[object] = []
        if funcionario_id is not None:
            clauses.append("funcionario_id = ?")
            params.append(int(funcionario_id))
        if mes is not None and ano is not None:
            clauses.extend(
                (
                    "COALESCE(NULLIF(mes_desconto, 0), CAST(strftime('%m', data) AS INTEGER)) = ?",
                    "COALESCE(NULLIF(ano_desconto, 0), CAST(strftime('%Y', data) AS INTEGER)) = ?",
                )
            )
            params.extend((int(mes), int(ano)))
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return cursor.execute(
            f"""
            SELECT funcionario_id, data, valor, mes_desconto, ano_desconto
            FROM vales
            {where_sql}
            ORDER BY data, funcionario_id
            """,
            params,
        ).fetchall()

    @staticmethod
    def _build_fato_vale_rows(vales: Any) -> list[tuple[Any, ...]]:
        rows: list[tuple[Any, ...]] = []
        for row in vales:
            data_concessao = row["data"]
            data_obj = datetime.strptime(data_concessao, "%Y-%m-%d")
            mes = int(row["mes_desconto"] or data_obj.month)
            ano = int(row["ano_desconto"] or data_obj.year)
            valor = round(decrypt_decimal(row["valor"]), 2)
            rows.append(
                (
                    row["funcionario_id"],
                    mes,
                    ano,
                    encrypt_decimal(valor),
                    encrypt_decimal(valor),
                    encrypt_decimal(0.0),
                    data_concessao,
                    data_concessao,
                    "utilizado",
                )
            )
        return rows

    @staticmethod
    def _insert_fato_ponto_rows(cursor: Any, rows: Any):
        if not rows:
            return
        cursor.executemany(
            """
            INSERT INTO fato_ponto_dia (
                funcionario_id, data_registro, presente, hora_entrada,
                hora_saida, duracao_horas, tipo_dia, atraso_minutos,
                saida_antecipada, horas_extras, horas_extras_50,
                horas_extras_100, turno, status, mes, ano, semana, dia_semana
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )

    @staticmethod
    def _insert_fato_vale_rows(cursor: Any, rows: Any):
        if not rows:
            return
        cursor.executemany(
            """
            INSERT INTO fato_vales (
                funcionario_id, mes, ano, valor_concedido, valor_utilizado,
                saldo_restante, data_concessao, data_utilizacao, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )

    @staticmethod
    def sincronizar_funcionario_periodo(
        funcionario_id: Any, mes: Any, ano: Any
    ) -> dict[str, Any]:
        """Atualiza somente os fatos derivados de um funcionario no periodo."""
        funcionario_id = int(funcionario_id)
        mes, ano, inicio, fim = AnalyticsModel._period_bounds(mes, ano)
        db = get_db()
        cursor = db.cursor()
        try:
            feriados = AnalyticsModel._carregar_feriados(cursor, inicio, fim)
            registros = AnalyticsModel._carregar_registros_operacionais(
                cursor,
                funcionario_id=funcionario_id,
                inicio=inicio,
                fim=fim,
            )
            vales = AnalyticsModel._carregar_vales_operacionais(
                cursor,
                funcionario_id=funcionario_id,
                mes=mes,
                ano=ano,
            )
            ponto_rows = [
                AnalyticsModel._build_fato_ponto_row(row, feriados) for row in registros
            ]
            vale_rows = AnalyticsModel._build_fato_vale_rows(vales)

            cursor.execute(
                "DELETE FROM fato_ponto_dia WHERE funcionario_id=? AND mes=? AND ano=?",
                (funcionario_id, mes, ano),
            )
            cursor.execute(
                "DELETE FROM fato_vales WHERE funcionario_id=? AND mes=? AND ano=?",
                (funcionario_id, mes, ano),
            )
            cursor.execute(
                "DELETE FROM resumo_mensal_funcionario WHERE funcionario_id=? AND mes=? AND ano=?",
                (funcionario_id, mes, ano),
            )
            cursor.execute(
                "DELETE FROM resumo_mensal_departamento WHERE mes=? AND ano=?",
                (mes, ano),
            )
            cursor.execute(
                "DELETE FROM kpi_cache_diario WHERE data_referencia >= ? AND data_referencia < ?",
                (inicio, fim),
            )
            AnalyticsModel._insert_fato_ponto_rows(cursor, ponto_rows)
            AnalyticsModel._insert_fato_vale_rows(cursor, vale_rows)
            db.commit()
        except Exception:
            db.rollback()
            raise
        return {
            "funcionario_id": funcionario_id,
            "mes": mes,
            "ano": ano,
            "fatos_ponto": len(ponto_rows),
            "fatos_vales": len(vale_rows),
            "modo": "incremental",
        }

    @staticmethod
    def sincronizar_funcionario(funcionario_id: Any) -> dict[str, Any]:
        """Atualiza todos os periodos pertencentes a um unico funcionario."""
        funcionario_id = int(funcionario_id)
        db = get_db()
        periodos = {
            (int(row[0]), int(row[1]))
            for row in db.execute(
                """
                SELECT CAST(strftime('%m', data) AS INTEGER),
                       CAST(strftime('%Y', data) AS INTEGER)
                FROM registros_ponto WHERE funcionario_id=?
                UNION
                SELECT COALESCE(NULLIF(mes_desconto, 0), CAST(strftime('%m', data) AS INTEGER)),
                       COALESCE(NULLIF(ano_desconto, 0), CAST(strftime('%Y', data) AS INTEGER))
                FROM vales WHERE funcionario_id=?
                UNION
                SELECT mes, ano FROM fato_ponto_dia WHERE funcionario_id=?
                UNION
                SELECT mes, ano FROM fato_vales WHERE funcionario_id=?
                """,
                (funcionario_id, funcionario_id, funcionario_id, funcionario_id),
            ).fetchall()
            if row[0] and row[1]
        }
        resultados: list[dict[str, Any]] = [
            AnalyticsModel.sincronizar_funcionario_periodo(funcionario_id, mes, ano)
            for mes, ano in sorted(periodos, key=lambda item: (item[1], item[0]))
        ]
        return {
            "funcionario_id": funcionario_id,
            "periodos": len(resultados),
            "fatos_ponto": sum(item["fatos_ponto"] for item in resultados),
            "fatos_vales": sum(item["fatos_vales"] for item in resultados),
            "modo": "incremental",
        }

    @staticmethod
    def sincronizar_periodo(mes: Any, ano: Any) -> dict[str, Any]:
        """Atualiza os funcionarios que possuem operacao ou fatos no periodo."""
        mes, ano, inicio, fim = AnalyticsModel._period_bounds(mes, ano)
        db = get_db()
        funcionarios = {
            int(row[0])
            for row in db.execute(
                """
                SELECT funcionario_id
                FROM registros_ponto
                WHERE data >= ? AND data < ?
                UNION
                SELECT funcionario_id
                FROM vales
                WHERE COALESCE(NULLIF(mes_desconto, 0), CAST(strftime('%m', data) AS INTEGER)) = ?
                  AND COALESCE(NULLIF(ano_desconto, 0), CAST(strftime('%Y', data) AS INTEGER)) = ?
                UNION
                SELECT funcionario_id FROM fato_ponto_dia WHERE mes=? AND ano=?
                UNION
                SELECT funcionario_id FROM fato_vales WHERE mes=? AND ano=?
                """,
                (inicio, fim, mes, ano, mes, ano, mes, ano),
            ).fetchall()
            if row[0]
        }
        resultados: list[dict[str, Any]] = [
            AnalyticsModel.sincronizar_funcionario_periodo(fid, mes, ano)
            for fid in sorted(funcionarios)
        ]
        return {
            "mes": mes,
            "ano": ano,
            "funcionarios": len(resultados),
            "fatos_ponto": sum(item["fatos_ponto"] for item in resultados),
            "fatos_vales": sum(item["fatos_vales"] for item in resultados),
            "modo": "incremental",
        }

    @staticmethod
    def sincronizar_operacao_para_analytics():
        """
        Reconstruir tabelas analíticas a partir dos dados operacionais.

        O sistema usa SQLite e um volume baixo de dados, então uma
        reconstrução total mantém a consistência sem custo operacional alto.
        """
        db = get_db()
        cursor = db.cursor()

        cursor.execute("""
            UPDATE funcionarios
            SET ativo = CASE
                WHEN lower(trim(COALESCE(status, 'Ativo'))) IN ('inativo', 'inactive', 'desligado')
                    THEN 0
                ELSE 1
            END
            """)

        feriados = AnalyticsModel._carregar_feriados(cursor)

        registros = cursor.execute("""
            SELECT
                rp.funcionario_id,
                rp.data,
                rp.entrada1,
                rp.saida1,
                rp.entrada2,
                rp.saida2,
                rp.entrada3,
                rp.saida3,
                rp.total_horas,
                rp.status_dia,
                rp.horas_extras,
                rp.horas_extras_100,
                rp.horas_falta,
                COALESCE(f.carga_horaria, 8.0) AS carga_horaria,
                f.tipo_pagamento,
                f.cnpj_terceirizado_hash,
                esc.hora_entrada AS hora_entrada_escala,
                esc.carga_diaria_horas AS carga_diaria_escala,
                COALESCE((
                    SELECT tolerancia_atraso_min
                    FROM analytics_regras_trabalhistas
                    WHERE id=1
                ), 0) AS tolerancia_atraso_min
            FROM registros_ponto rp
            JOIN funcionarios f ON f.id = rp.funcionario_id
            LEFT JOIN escalas_funcionarios esc ON esc.id = (
                SELECT e.id
                FROM escalas_funcionarios e
                WHERE e.funcionario_id = f.id
                  AND e.ativo = 1
                  AND instr(
                      ',' || replace(COALESCE(e.dias_semana, ''), ' ', '') || ',',
                      ',' || (((CAST(strftime('%w', rp.data) AS INTEGER) + 6) % 7)) || ','
                  ) > 0
                ORDER BY e.atualizado_em DESC, e.id DESC
                LIMIT 1
            )
            ORDER BY rp.data, rp.funcionario_id
            """).fetchall()

        vales = AnalyticsModel._carregar_vales_operacionais(cursor)

        cursor.execute("DELETE FROM fato_ponto_dia")
        cursor.execute("DELETE FROM fato_vales")
        cursor.execute("DELETE FROM resumo_mensal_funcionario")
        cursor.execute("DELETE FROM resumo_mensal_departamento")
        cursor.execute("DELETE FROM kpi_cache_diario")

        ponto_rows = [
            AnalyticsModel._build_fato_ponto_row(row, feriados) for row in registros
        ]
        AnalyticsModel._insert_fato_ponto_rows(cursor, ponto_rows)

        vale_rows = AnalyticsModel._build_fato_vale_rows(vales)

        AnalyticsModel._insert_fato_vale_rows(cursor, vale_rows)

        db.commit()
        return {
            "funcionarios_ativos_sincronizados": cursor.execute(
                "SELECT COUNT(*) FROM funcionarios WHERE ativo = 1"
            ).fetchone()[0],
            "fatos_ponto": len(ponto_rows),
            "fatos_vales": len(vale_rows),
        }

    @staticmethod
    def registrar_ponto_fato(
        funcionario_id: Any, data_registro: Any, hora_entrada: Any, hora_saida: Any, turno: Any="matutino"
    ):
        """Registrar um ponto na tabela de fatos"""
        db = get_db()
        cursor = db.cursor()

        funcionario = cursor.execute(
            """
            SELECT
                f.tipo_pagamento,
                f.cnpj_terceirizado_hash,
                COALESCE(NULLIF(esc.hora_entrada, ''), '08:00') AS hora_entrada_escala,
                COALESCE(esc.carga_diaria_horas, f.carga_horaria, 8) AS carga_diaria_escala,
                COALESCE(esc.intervalo_min, 60) AS intervalo_escala_min,
                COALESCE((
                    SELECT tolerancia_atraso_min
                    FROM analytics_regras_trabalhistas
                    WHERE id=1
                ), 0) AS tolerancia_atraso_min
            FROM funcionarios f
            LEFT JOIN escalas_funcionarios esc ON esc.id = (
                SELECT e.id
                FROM escalas_funcionarios e
                WHERE e.funcionario_id = f.id
                  AND e.ativo = 1
                  AND instr(
                      ',' || replace(COALESCE(e.dias_semana, ''), ' ', '') || ',',
                      ',' || (((CAST(strftime('%w', ?) AS INTEGER) + 6) % 7)) || ','
                  ) > 0
                ORDER BY e.atualizado_em DESC, e.id DESC
                LIMIT 1
            )
            WHERE f.id = ?
            """,
            (data_registro, funcionario_id),
        ).fetchone()
        aplica_mensal = bool(
            funcionario and AnalyticsModel._aplica_calculo_mensal(funcionario)
        )
        aplica_horario_fixo = bool(
            funcionario and AnalyticsModel._aplica_horario_fixo(funcionario)
        )

        # Cálculos básicos
        dt_entrada = datetime.strptime(hora_entrada, "%H:%M")
        dt_saida = datetime.strptime(hora_saida, "%H:%M")

        duracao = (dt_saida - dt_entrada).total_seconds() / 3600
        carga_diaria = (
            float(funcionario["carga_diaria_escala"] or 8) if funcionario else 8.0
        )
        intervalo_horas = (
            float(funcionario["intervalo_escala_min"] or 0) / 60 if funcionario else 1.0
        )
        hora_esperada = carga_diaria + intervalo_horas

        atraso_minutos = 0
        if aplica_horario_fixo:
            atraso_minutos = AnalyticsModel._infer_atraso_minutos(
                hora_entrada,
                funcionario["hora_entrada_escala"],
                funcionario["tolerancia_atraso_min"],
            )

        # Horas extras
        horas_extras = max(0, duracao - hora_esperada) if aplica_mensal else 0
        horas_extras_50 = round(horas_extras, 2)

        # Status
        status = (
            "atraso"
            if atraso_minutos > 0
            else ("normal" if aplica_mensal else "registrado")
        )
        tipo_dia = "normal" if aplica_mensal else "sem_escala"

        # Data
        data_obj = datetime.strptime(data_registro, "%Y-%m-%d")

        cursor.execute(
            """
            INSERT OR REPLACE INTO fato_ponto_dia
            (funcionario_id, data_registro, presente, hora_entrada, hora_saida,
             duracao_horas, tipo_dia, atraso_minutos, horas_extras, horas_extras_50,
             horas_extras_100, turno, status, 
             mes, ano, semana, dia_semana)
            VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (
                funcionario_id,
                data_registro,
                hora_entrada,
                hora_saida,
                round(duracao, 2),
                tipo_dia,
                atraso_minutos,
                round(horas_extras, 2),
                horas_extras_50,
                0.0,
                turno,
                status,
                data_obj.month,
                data_obj.year,
                data_obj.isocalendar()[1],
                data_obj.strftime("%A"),
            ),
        )

        db.commit()

    @staticmethod
    def registrar_falta(funcionario_id: Any, data_registro: Any):
        """Registrar uma falta na tabela de fatos"""
        db = get_db()
        cursor = db.cursor()

        from datetime import datetime

        data_obj = datetime.strptime(data_registro, "%Y-%m-%d")

        funcionario = cursor.execute(
            """
            SELECT tipo_pagamento, cnpj_terceirizado_hash
            FROM funcionarios
            WHERE id = ?
            """,
            (funcionario_id,),
        ).fetchone()
        aplica_mensal = bool(
            funcionario and AnalyticsModel._aplica_calculo_mensal(funcionario)
        )
        tipo_dia = "normal" if aplica_mensal else "sem_escala"
        status = "falta" if aplica_mensal else "sem_registro"

        cursor.execute(
            """
            INSERT OR REPLACE INTO fato_ponto_dia
            (funcionario_id, data_registro, presente, tipo_dia, status, 
             mes, ano, semana, dia_semana)
            VALUES (?, ?, 0, ?, ?, ?, ?, ?, ?)
        """,
            (
                funcionario_id,
                data_registro,
                tipo_dia,
                status,
                data_obj.month,
                data_obj.year,
                data_obj.isocalendar()[1],
                data_obj.strftime("%A"),
            ),
        )

        db.commit()

    @staticmethod
    def obter_resumo_funcionario(funcionario_id: Any, mes: Any, ano: Any):
        """Obter resumo mensal de um funcionário"""
        db = get_db()
        cursor = db.cursor()

        cursor.execute(
            """
            SELECT * FROM resumo_mensal_funcionario
            WHERE funcionario_id = ? AND mes = ? AND ano = ?
        """,
            (funcionario_id, mes, ano),
        )

        return cursor.fetchone()

    @staticmethod
    def obter_resumo_departamento(departamento: Any, mes: Any, ano: Any):
        """Obter resumo mensal de um departamento"""
        db = get_db()
        cursor = db.cursor()

        cursor.execute(
            """
            SELECT * FROM resumo_mensal_departamento
            WHERE departamento = ? AND mes = ? AND ano = ?
        """,
            (departamento, mes, ano),
        )

        return cursor.fetchone()

    @staticmethod
    def obter_pontos_mes(funcionario_id: Any, mes: Any, ano: Any):
        """Obter todos os pontos do mês"""
        db = get_db()
        cursor = db.cursor()

        cursor.execute(
            """
            SELECT * FROM fato_ponto_dia
            WHERE funcionario_id = ? AND mes = ? AND ano = ?
            ORDER BY data_registro
        """,
            (funcionario_id, mes, ano),
        )

        return cursor.fetchall()

    @staticmethod
    def obter_alertas_nao_resolvidos():
        """Obter alertas não resolvidos"""
        db = get_db()
        cursor = db.cursor()

        cursor.execute("""
            SELECT * FROM alertas_analytics
            WHERE resolvido = 0
            ORDER BY severidade DESC, data_criacao DESC
        """)

        return cursor.fetchall()

    @staticmethod
    def criar_alerta(
        tipo_alerta: Any,
        titulo: Any,
        descricao: Any,
        severidade: Any="warning",
        funcionario_id: Any=None,
        departamento: Any=None,
        dados_json: Any=None,
        mes: Any=None,
        ano: Any=None,
        chave_alerta: Any=None,
    ):
        """Criar ou atualizar um alerta identificado, sem duplicar o ciclo."""
        db = get_db()
        cursor = db.cursor()

        if chave_alerta:
            existente = cursor.execute(
                "SELECT id FROM alertas_analytics WHERE chave_alerta = ?",
                (chave_alerta,),
            ).fetchone()
            if existente:
                cursor.execute(
                    """
                    UPDATE alertas_analytics
                    SET tipo_alerta=?, funcionario_id=?, departamento=?, severidade=?,
                        titulo=?, descricao=?, dados_alerta=?, mes=?, ano=?,
                        resolvido=0, data_resolucao=NULL, data_criacao=CURRENT_TIMESTAMP
                    WHERE id=?
                    """,
                    (
                        tipo_alerta,
                        funcionario_id,
                        departamento,
                        severidade,
                        titulo,
                        descricao,
                        dados_json,
                        mes,
                        ano,
                        existente[0],
                    ),
                )
                db.commit()
                return existente[0]

        cursor.execute(
            """
            INSERT INTO alertas_analytics
            (tipo_alerta, funcionario_id, departamento, severidade, titulo,
             descricao, dados_alerta, mes, ano, chave_alerta)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (
                tipo_alerta,
                funcionario_id,
                departamento,
                severidade,
                titulo,
                descricao,
                dados_json,
                mes,
                ano,
                chave_alerta,
            ),
        )

        db.commit()
        return cursor.lastrowid

    @staticmethod
    def reconciliar_alertas_automaticos(
        mes: int,
        ano: int,
        tipos: Iterable[str],
        chaves_ativas: Iterable[str],
    ) -> int:
        """Resolve alertas automáticos antigos ou que deixaram de se aplicar."""
        tipos = tuple(sorted(set(tipos or ())))
        if not tipos:
            return 0
        db = get_db()
        cursor = db.cursor()
        placeholders = ",".join("?" for _ in tipos)

        # Registros legados não têm período/chave e eram recriados a cada leitura.
        cursor.execute(
            f"""
            UPDATE alertas_analytics
            SET resolvido=1, data_resolucao=CURRENT_TIMESTAMP
            WHERE resolvido=0
              AND tipo_alerta IN ({placeholders})
              AND (mes IS NULL OR ano IS NULL OR chave_alerta IS NULL)
            """,
            tipos,
        )
        alterados = cursor.rowcount

        params = [*tipos, mes, ano]
        where_chaves = ""
        if chaves_ativas:
            chaves = tuple(sorted(set(chaves_ativas)))
            where_chaves = f"AND chave_alerta NOT IN ({','.join('?' for _ in chaves)})"
            params.extend(chaves)
        cursor.execute(
            f"""
            UPDATE alertas_analytics
            SET resolvido=1, data_resolucao=CURRENT_TIMESTAMP
            WHERE resolvido=0
              AND tipo_alerta IN ({placeholders})
              AND mes=? AND ano=?
              {where_chaves}
            """,
            params,
        )
        alterados += cursor.rowcount
        db.commit()
        return alterados

    @staticmethod
    def marcar_alerta_resolvido(alerta_id: Any):
        """Marcar alerta como resolvido"""
        db = get_db()
        cursor = db.cursor()

        cursor.execute(
            """
            UPDATE alertas_analytics
            SET resolvido = 1, data_resolucao = CURRENT_TIMESTAMP
            WHERE id = ?
        """,
            (alerta_id,),
        )

        db.commit()
