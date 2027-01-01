import sqlite3
from collections.abc import Callable, Mapping
from datetime import date
from typing import Protocol, cast

from modelos import feriados_model, funcionarios_model
from nucleo import access_scope, field_crypto, jornada_legal
from nucleo.database import get_conn
from nucleo.jornada import INICIO_BANCO_SEM_PAGAR
from nucleo.utils import row_to_dict
from servicos import ponto_service

SqlParameter = str | int | float | None
DayData = Mapping[str, object]


class FuncionarioLoader(Protocol):
    def __call__(
        self,
        fid: int,
        force_all: bool = False,
        *,
        system_access: bool = False,
    ) -> sqlite3.Row | Mapping[str, object] | None: ...


class PontoDaysBuilder(Protocol):
    def __call__(
        self, funcionario_id: int, mes: int, ano: int, force_all: bool = False
    ) -> list[DayData]: ...


class ScopeClauseBuilder(Protocol):
    def __call__(
        self,
        conn: sqlite3.Connection,
        column: str = "id",
        *,
        force_all: bool = False,
    ) -> tuple[str, list[SqlParameter]]: ...


_is_feriado = cast(Callable[[str], bool], feriados_model.is_feriado)
_get_funcionario = cast(FuncionarioLoader, funcionarios_model.get_funcionario)
_employee_scope_clause = cast(
    ScopeClauseBuilder, access_scope.employee_scope_clause
)
_decrypt_text = cast(
    Callable[[object], str], field_crypto.decrypt_text
)
_build_ponto_days = cast(PontoDaysBuilder, ponto_service.build_ponto_days)


def _fmt_minutos(total_min: int | float) -> str:
    sinal = "-" if total_min < 0 else ""
    total_min = abs(int(round(total_min or 0)))
    return f"{sinal}{total_min // 60:02d}:{total_min % 60:02d}"


def _dias_uteis_mes(mes: int, ano: int) -> int:
    import calendar

    total = 0
    for dia in range(1, calendar.monthrange(ano, mes)[1] + 1):
        dt = date(ano, mes, dia)
        if dt.weekday() < 5 and not _is_feriado(dt.isoformat()):
            total += 1
    return total


def _fim_do_periodo(mes: int, ano: int) -> date:
    """Ultimo dia do periodo: referencia da regra vigente, sem tocar o passado."""
    import calendar

    return date(int(ano), int(mes), calendar.monthrange(int(ano), int(mes))[1])


def regras_legais_vigentes(data_referencia=None) -> dict[str, object]:
    """Foto somente leitura da regra legal aplicavel na data informada."""
    return {
        "limite_semanal_horas": jornada_legal.limite_semanal_horas(data_referencia),
        "divisor_salario_hora": jornada_legal.divisor_salario_hora(data_referencia),
        "exige_dois_reposos": jornada_legal.exige_dois_reposos(data_referencia),
        "periodo_saldo_banco_horas": jornada_legal.periodo_saldo_banco_horas(
            data_referencia
        ),
        "inicio_vigencia_42h": jornada_legal.VIGENCIA_42H.isoformat(),
        "inicio_vigencia_40h": jornada_legal.VIGENCIA_40H.isoformat(),
    }


def resumo_jornada_funcionario(
    funcionario_id: int,
    mes: int,
    ano: int,
    force_all: bool = False,
    data_referencia: date | None = None,
) -> dict[str, object]:
    func = row_to_dict(_get_funcionario(funcionario_id, force_all=force_all))
    if not func:
        return {}

    banco_horas_ativo = int(func.get("banco_horas_ativo") or 0) == 1
    days = _build_ponto_days(funcionario_id, mes, ano, force_all=force_all)
    trabalhado_min = sum(int(str(d.get("total_min") or 0)) for d in days)
    extras_50_min = sum(int(str(d.get("extras_50_min") or 0)) for d in days)
    extras_100_min = sum(int(str(d.get("extras_100_min") or 0)) for d in days)
    faltas_min = sum(int(str(d.get("faltas_min") or 0)) for d in days)

    tipo = func.get("tipo_pagamento") or "hora"
    if tipo == "mensal":
        esperado_min = int(
            float(str(func.get("carga_horaria_mensal") or 220.0)) * 60
        )
        from servicos.banco_horas_service import destino_das_horas

        extras_100_banco = (
            extras_100_min if destino_das_horas(func, mes, ano).domingo_no_banco else 0
        )
        saldo_min = extras_50_min + extras_100_banco - faltas_min
    else:
        dias_uteis = _dias_uteis_mes(mes, ano)
        esperado_min = (
            int(float(str(func.get("carga_horaria") or 8.0)) * 60) * dias_uteis
        )
        saldo_min = trabalhado_min - esperado_min

    return {
        "funcionario_id": int(funcionario_id),
        "mes": int(mes),
        "ano": int(ano),
        "banco_horas_ativo": banco_horas_ativo,
        "tipo_pagamento": tipo,
        "dias_uteis": _dias_uteis_mes(mes, ano),
        "esperado_min": esperado_min,
        "trabalhado_min": trabalhado_min,
        "extras_50_min": extras_50_min,
        "extras_100_min": extras_100_min,
        "faltas_min": faltas_min,
        "saldo_min": saldo_min if banco_horas_ativo else 0,
        "esperado_fmt": _fmt_minutos(esperado_min),
        "trabalhado_fmt": _fmt_minutos(trabalhado_min),
        "saldo_fmt": _fmt_minutos(saldo_min) if banco_horas_ativo else "desativado",
        "situacao": (
            "desativado"
            if not banco_horas_ativo
            else (
                "positivo"
                if saldo_min > 0
                else ("negativo" if saldo_min < 0 else "zerado")
            )
        ),
        # Metadados legais: informam a regra vigente no periodo sem alterar
        # esperado/saldo ja apurados (nenhum lancamento passado e recalculado).
        **regras_legais_vigentes(data_referencia or _fim_do_periodo(mes, ano)),
    }


def listar_saldos_jornada_lote(
    mes: int,
    ano: int,
    *,
    limite_abs_min: int = 0,
    data_referencia: date | None = None,
) -> list[dict[str, object]]:
    """Calcula o alerta mensal em uma consulta, sem N+1 por funcionário."""
    dias_uteis = _dias_uteis_mes(int(mes), int(ano))
    legais = regras_legais_vigentes(data_referencia or _fim_do_periodo(mes, ano))
    from servicos.banco_horas_service import get_politica_banco_horas

    domingo_no_banco = (
        date(int(ano), int(mes), 1) < INICIO_BANCO_SEM_PAGAR
        or get_politica_banco_horas()["domingo_no_banco"]
    )
    with get_conn() as conn:
        scope_clause, scope_params = _employee_scope_clause(
            conn,
            "f.id",
            force_all=True,
        )
        rows = conn.execute(
            """
            SELECT
                f.id,
                f.nome,
                COALESCE(f.tipo_pagamento, 'hora') AS tipo_pagamento,
                COALESCE(f.carga_horaria, 8) AS carga_horaria,
                COALESCE(SUM(fp.duracao_horas), 0) AS trabalhado_horas,
                COALESCE(SUM(fp.horas_extras_50), 0) AS extras_50_horas,
                COALESCE(SUM(fp.horas_extras_100), 0) AS extras_100_horas,
                COALESCE(SUM(fp.saida_antecipada), 0) AS faltas_min
            FROM funcionarios f
            LEFT JOIN fato_ponto_dia fp
                ON fp.funcionario_id=f.id AND fp.mes=? AND fp.ano=?
            WHERE f.ativo=1 AND COALESCE(f.banco_horas_ativo, 0)=1
            """
            + scope_clause
            + """
            GROUP BY f.id, f.nome, f.tipo_pagamento, f.carga_horaria
            ORDER BY f.id
            """,
            [int(mes), int(ano), *scope_params],
        ).fetchall()

    results: list[dict[str, object]] = []
    for row in rows:
        if row["tipo_pagamento"] == "mensal":
            saldo_min = int(
                round(
                    (
                        float(row["extras_50_horas"] or 0)
                        + (float(row["extras_100_horas"] or 0) if domingo_no_banco else 0)
                    )
                    * 60
                )
            ) - int(row["faltas_min"] or 0)
        else:
            worked = int(round(float(row["trabalhado_horas"] or 0) * 60))
            expected = int(round(float(row["carga_horaria"] or 8) * 60)) * dias_uteis
            saldo_min = worked - expected
        if abs(saldo_min) < int(limite_abs_min or 0):
            continue
        results.append(
            {
                "funcionario_id": int(row["id"]),
                "nome": _decrypt_text(row["nome"]),
                "saldo_min": saldo_min,
                "saldo_fmt": _fmt_minutos(saldo_min),
                **legais,
            }
        )
    return results
