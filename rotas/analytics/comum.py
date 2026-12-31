"""Permissão, filtros, período e formato de resposta usados pelas rotas do analytics."""

from datetime import datetime
from functools import wraps
from typing import Any

from flask import jsonify, render_template, request

from nucleo.access_scope import can_access_employee, employee_scope_clause, resolve_employee_scope
from nucleo.api_response import api_v1_ok
from nucleo.auth import access_denied, can_access_analytics, login_required
from nucleo.database import get_conn
from nucleo.field_crypto import decrypt_text


# Middleware: Verificar acesso a analytics (qualquer usuario com acesso admin)
def analytics_required(f: Any):
    @wraps(f)
    @login_required
    def decorated_function(*args: Any, **kwargs: Any):
        if not can_access_analytics():
            return access_denied(
                "O usuário não tem permissão para isso",
                detail="Contate o setor de RH/Admin para obter acesso.",
                error_code="Acesso negado. Apenas administradores podem acessar analytics.",
            )
        try:
            return f(*args, **kwargs)
        except PermissionError as exc:
            return access_denied(
                "O usuário não tem acesso a esse escopo.",
                detail=str(exc),
                error_code="Escopo de dados não autorizado.",
            )

    return decorated_function


def _parse_filters() -> dict[str, Any]:
    filters: dict[str, Any] = {}
    funcionario_id = request.args.get("funcionario_id", type=int)
    departamento = request.args.get("departamento", type=str) or request.args.get(
        "setor", type=str
    )
    turno = request.args.get("turno", type=str)

    with get_conn() as conn:
        scope = resolve_employee_scope(conn)
        if funcionario_id:
            if not can_access_employee(conn, funcionario_id):
                raise PermissionError("Funcionário fora do seu escopo de acesso.")
            filters["funcionario_id"] = funcionario_id
        elif departamento:
            requested_department = departamento.strip()
            if (
                not scope.global_access
                and requested_department not in scope.sectors
            ):
                raise PermissionError("Setor fora do seu escopo de acesso.")
            filters["departamento"] = requested_department
        elif not scope.global_access:
            if len(scope.sectors) == 1 and not scope.employee_ids:
                filters["departamento"] = scope.sectors[0]
            elif len(scope.employee_ids) == 1 and not scope.sectors:
                filters["funcionario_id"] = scope.employee_ids[0]
            else:
                raise PermissionError(
                    "Selecione um setor ou funcionário autorizado para consultar o Analytics."
                )
    if turno:
        filters["turno"] = turno.strip()

    return filters


def _build_response(resource: Any, data: Any, mes: Any=None, ano: Any=None, filters: Any=None):
    return api_v1_ok(
        data,
        meta={
            "resource": resource,
            "mes": mes,
            "ano": ano,
            "filters": filters or {},
            "generated_at": datetime.now().isoformat(),
        },
    )


def _analytics_json(resource: Any, data: Any, mes: Any=None, ano: Any=None, filters: Any=None):
    if request.path.startswith("/api/v1/"):
        return _build_response(resource, data, mes, ano, filters)
    return jsonify(data)


def _versioned_file(response: Any):
    if request.path.startswith("/api/v1/"):
        response.headers["X-API-Version"] = "1"
    return response


def _period_context() -> tuple[int, int, dict[str, Any]]:
    mes = int(request.args.get("mes", datetime.now().month, type=int) or datetime.now().month)
    ano = int(request.args.get("ano", datetime.now().year, type=int) or datetime.now().year)
    return mes, ano, _parse_filters()


def _render_analytics(template: Any, dados: Any, mes: Any, ano: Any, filters: Any, **extra_context: Any):
    area_por_template: dict[str, str] = {
        "analytics/dashboard_principal.html": "operacional",
        "analytics/dashboard_operacional.html": "operacional",
        "analytics/dashboard_rh.html": "pessoas",
        "analytics/dashboard_financeiro.html": "financeiro",
        "analytics/dashboard_executivo.html": "executivo",
        "analytics/gestao.html": "gestao",
        "analytics/impactos.html": "gestao",
        "analytics/gestao_avancada.html": "gestao",
        "analytics/onboarding.html": "gestao",
        "analytics/resumo_sistema.html": "resumo",
        "analytics/estrategico.html": "resumo",
    }
    context: dict[str, Any] = {
        "dados": dados,
        "active": "analytics",
        "mes_selecionado": mes,
        "ano_selecionado": ano,
        "filtros": filters,
        "filtros_disponiveis": _load_filter_options(),
        "analytics_area_ativa": area_por_template.get(template, "operacional"),
    }
    context.update(extra_context)
    return render_template(template, **context)


def _load_filter_options() -> dict[str, Any]:
    with get_conn() as conn:
        scope_clause, scope_params = employee_scope_clause(
            conn,
            "id",
            force_all=True,
        )
        departamentos = [
            row[0]
            for row in conn.execute(
                """
                SELECT DISTINCT departamento
                FROM funcionarios
                WHERE ativo = 1 AND departamento IS NOT NULL AND departamento != ''
                """
                + scope_clause
                + """
                ORDER BY departamento
                """,
                scope_params,
            ).fetchall()
        ]
        funcionarios: list[dict[str, Any]] = [
            {
                "id": row["id"],
                "nome": decrypt_text(row["nome"]),
                "tipo_pagamento": row["tipo_pagamento"] or "hora",
                "is_clt": (
                    (row["tipo_pagamento"] or "hora") == "mensal"
                    and not (row["cnpj_terceirizado_hash"] or "").strip()
                ),
            }
            for row in conn.execute(
                """
                SELECT id, nome, tipo_pagamento, cnpj_terceirizado_hash
                FROM funcionarios
                WHERE ativo = 1
                """
                + scope_clause
                + """
                ORDER BY nome
                """,
                scope_params,
            ).fetchall()
        ]
        funcionarios.sort(key=lambda item: str(item["nome"]).lower())
        turnos = [row[0] for row in conn.execute("""
                SELECT DISTINCT turno
                FROM fato_ponto_dia
                WHERE turno IS NOT NULL AND turno != ''
                ORDER BY turno
                """).fetchall()]
    return {
        "departamentos": departamentos,
        "funcionarios": funcionarios,
        "turnos": turnos,
    }
