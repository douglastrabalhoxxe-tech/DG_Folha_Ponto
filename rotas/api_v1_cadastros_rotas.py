# pyright: reportUnusedFunction=false
"""Contratos v1 de usuarios, permissoes, funcionarios e fotos."""

from __future__ import annotations

import logging
import math
import sqlite3
from datetime import datetime
from typing import Any, TypedDict, cast

from flask import Response, request, session

from modelos.funcionarios_model import (
    add_funcionario,
    delete_funcionario,
    excluir_foto_funcionario,
    get_funcionario,
    get_funcionarios,
    ler_foto_funcionario,
    salvar_foto_funcionario,
    update_funcionario,
)
from modelos.usuarios_model import (
    add_usuario,
    delete_usuario_audited,
    get_permission_catalog,
    get_permission_profile,
    get_permission_profiles,
    get_user_permissions,
    get_usuario_by_id,
    get_usuarios,
    replace_access_policy,
    update_usuario,
)
from nucleo.access_scope import (
    can_access_employee,
    can_manage_department,
    get_user_scopes,
    resolve_employee_scope,
)
from nucleo.api_response import api_v1_error, api_v1_ok
from nucleo.auth import (
    access_denied,
    can_change_privileged_role,
    can_delegate_permissions,
    deny_privilege_change,
    has_permission,
    is_admin,
    is_reserved_admin_username,
    is_super_admin,
    login_required,
)
from nucleo.database import get_conn
from nucleo.security_integrity import PasswordPolicyError, SecurityIntegrityError
from nucleo.utils import row_to_dict, rows_to_list, validar_cnpj, validar_cpf
from servicos.jobs_service import jobs_service

logger = logging.getLogger(__name__)


class UserPayload(TypedDict):
    username: str
    password: str
    role: str
    funcionario_id: int | None


class PermissionProfile(TypedDict):
    key: str
    label: str
    description: str
    permissions: list[str]


EMPLOYEE_FIELDS = {
    "nome",
    "cpf",
    "cnpj_terceirizado",
    "pix",
    "cargo",
    "valor_hora",
    "data_admissao",
    "status",
    "tipo_pagamento",
    "salario_mensal",
    "carga_horaria",
    "carga_horaria_mensal",
    "departamento",
    "setor",
    "relogio_id",
    "assinatura_digital_ativa",
    "banco_horas_ativo",
}


def init_api_v1_cadastros_routes(app: Any):
    def can_manage_users() -> bool:
        return is_super_admin() or has_permission("permissions.manage")

    def can_manage_employees() -> bool:
        return has_permission("funcionarios.manage")

    def can_delegate_scopes(scopes: Any) -> bool:
        if is_admin():
            return True
        if not isinstance(scopes, list):
            return False
        scope_items = cast(list[object], scopes)
        with get_conn() as conn:
            actor_scope = resolve_employee_scope(conn)
            for raw_item in scope_items:
                if not isinstance(raw_item, dict):
                    return False
                item_map = cast(dict[str, object], raw_item)
                kind = str(item_map.get("tipo") or "").strip().lower()
                value = str(item_map.get("valor") or "").strip()
                if kind == "global":
                    if not actor_scope.global_access:
                        return False
                elif kind == "setor":
                    if not value or not can_manage_department(conn, value):
                        return False
                elif kind == "funcionario":
                    try:
                        employee_id = int(value)
                    except (TypeError, ValueError):
                        return False
                    if not can_access_employee(conn, employee_id):
                        return False
                else:
                    return False
        return True

    def employee_self(fid: Any) -> bool:
        try:
            return int(session.get("funcionario_id") or 0) == int(fid)
        except (TypeError, ValueError):
            return False

    def serialize_user(user: Any) -> dict[str, Any]:
        item = row_to_dict(user) or {}
        permissions_csv = item.pop("permissions_csv", "") or ""
        # row_to_dict preserva apenas colunas do banco; 'permissions' nunca
        # existe aqui e 'username' é NOT NULL no schema
        item["permissions"] = [
            value for value in permissions_csv.split("|") if value
        ]
        item["access_scopes"] = get_user_scopes_for_api(item["username"])
        return item

    def get_user_scopes_for_api(username: Any) -> list[dict[str, Any]]:
        with get_conn() as conn:
            return [
                {"tipo": row["escopo_tipo"], "valor": row["escopo_valor"]}
                for row in get_user_scopes(conn, username)
            ]

    def serialize_employee(employee: Any) -> dict[str, Any]:
        item = row_to_dict(employee) or {}
        if item.get("foto_cadastrada"):
            item["foto_url"] = f"/api/v1/funcionarios/{item['id']}/foto"
        return item

    def require_json_object() -> dict[str, Any]:
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            raise ValueError("Envie um objeto JSON valido.")
        return cast(dict[str, Any], body)

    def validate_user_payload(
        body: Any, *, current: Any = None, partial: Any = False
    ) -> UserPayload:
        allowed = {"username", "password", "role", "funcionario_id"}
        unknown = sorted(set(body) - allowed)
        if unknown:
            raise ValueError(f"Campos desconhecidos: {', '.join(unknown)}.")
        if partial and not body:
            raise ValueError("Informe ao menos um campo para alterar.")
        if current and not partial:
            missing = sorted({"username", "role", "funcionario_id"} - set(body))
            if missing:
                raise ValueError(f"PUT exige: {', '.join(missing)}.")

        merged = dict(current or {})
        merged.update(body)
        username = str(merged.get("username") or "").strip()
        if not username or len(username) > 80:
            raise ValueError("username e obrigatorio e deve ter ate 80 caracteres.")
        if any(char.isspace() for char in username):
            raise ValueError("username nao pode conter espacos.")
        role = str(merged.get("role") or "padrao").strip().lower()
        if role not in {"admin", "padrao"}:
            raise ValueError("role deve ser admin ou padrao.")

        raw_fid = merged.get("funcionario_id")
        fid = None
        if raw_fid not in (None, "", 0, "0"):
            try:
                fid = int(str(raw_fid))
            except (TypeError, ValueError) as exc:
                raise ValueError("funcionario_id deve ser inteiro.") from exc
            if not get_funcionario(fid, force_all=True):
                raise ValueError("Funcionario vinculado nao encontrado.")

        password = str(body.get("password") or "")
        if not current and not password:
            raise ValueError("password e obrigatorio na criacao.")
        return {
            "username": username,
            "password": password,
            "role": role,
            "funcionario_id": fid,
        }

    def validate_employee_payload(body: Any, *, current: Any=None, partial: Any=False):
        unknown = sorted(set(body) - EMPLOYEE_FIELDS)
        if unknown:
            raise ValueError(
                "Login e foto usam recursos separados. Campos desconhecidos: "
                + ", ".join(unknown)
                + "."
            )
        if partial and not body:
            raise ValueError("Informe ao menos um campo para alterar.")
        if current and not partial:
            missing = sorted(EMPLOYEE_FIELDS - {"setor"} - set(body))
            if missing:
                raise ValueError(f"PUT exige todos os campos: {', '.join(missing)}.")

        defaults: dict[str, object] = {
            "nome": "",
            "cpf": "",
            "cnpj_terceirizado": "",
            "pix": "",
            "cargo": "",
            "valor_hora": 0,
            "data_admissao": "",
            "status": "Ativo",
            "tipo_pagamento": "hora",
            "salario_mensal": 0,
            "carga_horaria": 8.75,
            "carga_horaria_mensal": 210,
            "departamento": "Administrativo",
            "relogio_id": None,
            "assinatura_digital_ativa": 0,
            "banco_horas_ativo": 0,
        }
        merged: dict[str, Any] = dict(defaults)
        if current:
            merged.update({key: current.get(key) for key in defaults})
        merged.update(body)
        if body.get("setor") and not body.get("departamento"):
            merged["departamento"] = body["setor"]

        merged["nome"] = str(merged.get("nome") or "").strip()
        if not merged["nome"] or len(merged["nome"]) > 180:
            raise ValueError("nome e obrigatorio e deve ter ate 180 caracteres.")
        merged["cpf"] = str(merged.get("cpf") or "").strip()
        merged["cnpj_terceirizado"] = str(merged.get("cnpj_terceirizado") or "").strip()
        if (
            (not partial or "cpf" in body)
            and merged["cpf"]
            and not validar_cpf(merged["cpf"])
        ):
            raise ValueError("CPF invalido.")
        if (
            (not partial or "cnpj_terceirizado" in body)
            and merged["cnpj_terceirizado"]
            and not validar_cnpj(merged["cnpj_terceirizado"])
        ):
            raise ValueError("CNPJ invalido.")
        merged["status"] = str(merged.get("status") or "Ativo").strip()
        if merged["status"] not in {"Ativo", "Inativo"}:
            raise ValueError("status deve ser Ativo ou Inativo.")
        merged["tipo_pagamento"] = str(merged.get("tipo_pagamento") or "hora").strip()
        if merged["tipo_pagamento"] not in {"hora", "mensal"}:
            raise ValueError("tipo_pagamento deve ser hora ou mensal.")
        admission = str(merged.get("data_admissao") or "").strip()
        if admission:
            try:
                datetime.strptime(admission, "%Y-%m-%d")
            except ValueError as exc:
                raise ValueError("data_admissao deve usar AAAA-MM-DD.") from exc
        merged["data_admissao"] = admission
        for field in (
            "valor_hora",
            "salario_mensal",
            "carga_horaria",
            "carga_horaria_mensal",
        ):
            try:
                merged[field] = float(merged.get(field) or 0)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{field} deve ser numerico.") from exc
            if not math.isfinite(merged[field]):
                raise ValueError(f"{field} deve ser numerico e finito.")
            if merged[field] < 0:
                raise ValueError(f"{field} nao pode ser negativo.")
        merged["departamento"] = str(
            merged.get("departamento") or "Administrativo"
        ).strip()
        return merged

    def save_employee(payload: Any, fid: Any=None):
        with get_conn() as conn:
            if not can_manage_department(conn, payload["departamento"]):
                raise PermissionError("Setor fora do escopo permitido.")
        args = (
            payload["nome"],
            payload["cpf"],
            payload["cnpj_terceirizado"],
            str(payload.get("pix") or ""),
            str(payload.get("cargo") or ""),
            payload["valor_hora"],
            payload["data_admissao"],
            payload["status"],
            payload["tipo_pagamento"],
            payload["salario_mensal"],
            payload["carga_horaria"],
            payload["carga_horaria_mensal"],
            payload["departamento"],
            payload.get("relogio_id"),
            payload.get("assinatura_digital_ativa", 0),
            payload.get("banco_horas_ativo", 0),
        )
        if fid is None:
            novo_fid = add_funcionario(
                *args,
                actor=session.get("username", "system"),
            )
            return int(novo_fid)
        update_funcionario(
            int(fid),
            *args,
            actor=session.get("username", "system"),
        )
        return int(fid)

    def refresh_analytics(funcionario_id: Any):
        try:
            jobs_service.enqueue_analytics_refresh(
                created_by=session.get("username", "system"),
                source="employee_mutation",
            )
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "api_v1_cadastros", "etapa": "refresh_analitico"})
            logger.exception(
                "Funcionario %s salvo, mas refresh analitico nao enfileirado",
                funcionario_id,
            )

    @app.route("/api/v1/usuarios", methods=["GET", "POST"])
    @login_required
    def api_v1_users_collection():
        """Lista ou cria usuarios.
        ---
        tags: [Usuarios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Lista de usuarios}
          201: {description: Usuario criado}
          403: {description: Sem permissao}
        """
        if not can_manage_users():
            return access_denied()
        if request.method == "GET":
            users = [serialize_user(item) for item in rows_to_list(get_usuarios())]
            return api_v1_ok(users, meta={"count": len(users)})
        try:
            payload = validate_user_payload(require_json_object())
            if not can_change_privileged_role(None, payload["role"]):
                return deny_privilege_change(
                    "create_user",
                    requested_role=payload["role"],
                )
            uid = add_usuario(
                **payload,
                actor=session.get("username", "admin"),
                must_change_password=False,
            )
            created = serialize_user(get_usuario_by_id(uid))
            created["permissions"] = []
            response = api_v1_ok(
                created,
                message="Usuario criado.",
                status=201,
            )
            response.headers["Location"] = f"/api/v1/usuarios/{uid}"
            return response
        except PasswordPolicyError as exc:
            return api_v1_error("senha_invalida", str(exc), status=400)
        except PermissionError as exc:
            return api_v1_error("fora_do_escopo", str(exc), status=403)
        except (ValueError, TypeError) as exc:
            return api_v1_error("payload_invalido", str(exc), status=400)
        except sqlite3.IntegrityError:
            return api_v1_error("usuario_duplicado", "Usuario ja existe.", status=409)

    @app.route("/api/v1/usuarios/<int:uid>", methods=["GET", "PUT", "PATCH", "DELETE"])
    @login_required
    def api_v1_user_resource(uid: Any):
        """Consulta, altera ou exclui um usuario.
        ---
        tags: [Usuarios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters: [{name: uid, in: path, type: integer, required: true}]
        responses:
          200: {description: Operacao concluida}
          404: {description: Usuario nao encontrado}
        """
        if not can_manage_users():
            return access_denied()
        current = get_usuario_by_id(uid)
        if not current or is_reserved_admin_username(current.get("username")):
            return api_v1_error(
                "usuario_nao_encontrado", "Usuario nao encontrado.", status=404
            )
        if request.method == "GET":
            item = serialize_user(current)
            item["permissions"] = get_user_permissions(item["username"])
            return api_v1_ok(item)
        if request.method == "DELETE":
            if not can_change_privileged_role(current.get("role"), None):
                return deny_privilege_change(
                    "delete_user",
                    target_user_id=uid,
                    current_role=current.get("role"),
                )
            try:
                delete_usuario_audited(uid, actor=session.get("username", "admin"))
            except ValueError as exc:
                return api_v1_error("usuario_nao_encontrado", str(exc), status=404)
            return api_v1_ok({"id": uid}, message="Usuario excluido.")
        try:
            payload = validate_user_payload(
                require_json_object(),
                current=current,
                partial=request.method == "PATCH",
            )
            if not can_change_privileged_role(
                current.get("role"), payload["role"]
            ):
                return deny_privilege_change(
                    "update_user",
                    target_user_id=uid,
                    current_role=current.get("role"),
                    requested_role=payload["role"],
                )
            update_usuario(
                uid,
                payload["username"],
                payload["password"] or None,
                payload["role"],
                payload["funcionario_id"],
                actor=session.get("username", "admin"),
            )
            updated = serialize_user(get_usuario_by_id(uid))
            updated["permissions"] = get_user_permissions(updated["username"])
            return api_v1_ok(updated, message="Usuario atualizado.")
        except PasswordPolicyError as exc:
            return api_v1_error("senha_invalida", str(exc), status=400)
        except SecurityIntegrityError as exc:
            return api_v1_error("integridade_invalida", str(exc), status=409)
        except PermissionError as exc:
            return api_v1_error("fora_do_escopo", str(exc), status=403)
        except (ValueError, TypeError) as exc:
            return api_v1_error("payload_invalido", str(exc), status=400)
        except sqlite3.IntegrityError:
            return api_v1_error("usuario_duplicado", "Usuario ja existe.", status=409)

    @app.route("/api/v1/permissoes", methods=["GET"])
    @login_required
    def api_v1_permissions_catalog():
        """Catalogo de permissoes dedicadas.
        ---
        tags: [Permissoes v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Catalogo de permissoes}
          403: {description: Sem permissao}
        """
        if not can_manage_users():
            return access_denied()
        items = get_permission_catalog()
        return api_v1_ok(items, meta={"count": len(items)})

    @app.route("/api/v1/perfis-permissao", methods=["GET"])
    @login_required
    def api_v1_permission_profiles():
        """Catalogo de perfis predefinidos de permissao.
        ---
        tags: [Permissoes v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Perfis de permissao}
          403: {description: Sem permissao}
        """
        if not can_manage_users():
            return access_denied()
        items = cast(list[PermissionProfile], get_permission_profiles())
        return api_v1_ok(items, meta={"count": len(items)})

    @app.route("/api/v1/usuarios/<int:uid>/permissoes", methods=["GET", "PUT"])
    @login_required
    def api_v1_user_permissions(uid: Any):
        """Consulta ou substitui permissoes dedicadas de um usuario.
        ---
        tags: [Permissoes v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters: [{name: uid, in: path, type: integer, required: true}]
        responses:
          200: {description: Permissoes consultadas ou atualizadas}
          400: {description: Payload invalido}
          404: {description: Usuario nao encontrado}
        """
        if not can_manage_users():
            return access_denied()
        user = get_usuario_by_id(uid)
        if not user or is_reserved_admin_username(user.get("username")):
            return api_v1_error(
                "usuario_nao_encontrado", "Usuario nao encontrado.", status=404
            )
        if request.method == "GET":
            return api_v1_ok(
                {
                    "usuario": user,
                    "permissoes": get_user_permissions(user["username"]),
                    "catalogo": get_permission_catalog(),
                    "perfil": user.get("profile_key") or "",
                    "escopos": get_user_scopes_for_api(user["username"]),
                }
            )
        try:
            body = require_json_object()
            requested = body.get("permissoes")
            if not isinstance(requested, list):
                raise ValueError("permissoes deve ser uma lista de textos.")
            requested_items = cast(list[Any], requested)
            if not all(isinstance(item, str) for item in requested_items):
                raise ValueError("permissoes deve ser uma lista de textos.")
            requested_permissions = cast(list[str], requested_items)
            catalog: set[str] = {
                str(item["key"]) for item in get_permission_catalog()
            }
            invalid = sorted(set(requested_permissions) - catalog)
            if invalid:
                raise ValueError(f"Permissoes invalidas: {', '.join(invalid)}.")
            if not can_change_privileged_role(user.get("role"), user.get("role")):
                return deny_privilege_change(
                    "replace_permissions",
                    target_user_id=uid,
                    current_role=user.get("role"),
                    requested_permissions=requested_permissions,
                )
            if not can_delegate_permissions(requested_permissions):
                return deny_privilege_change(
                    "replace_permissions",
                    target_user_id=uid,
                    current_role=user.get("role"),
                    requested_permissions=requested_permissions,
                    reason="permission_not_delegable",
                )
            requested_scopes = (
                body.get("escopos")
                if "escopos" in body
                else get_user_scopes_for_api(user["username"])
            )
            if not can_delegate_scopes(requested_scopes):
                return deny_privilege_change(
                    "replace_permissions",
                    target_user_id=uid,
                    current_role=user.get("role"),
                    requested_permissions=requested_permissions,
                    reason="scope_not_delegable",
                )
            result = cast(
                dict[str, object],
                replace_access_policy(
                    uid,
                    requested_permissions,
                    profile_key=body.get("perfil") or user.get("profile_key") or "",
                    scopes=(
                        requested_scopes
                    ),
                    actor=session.get("username", "admin"),
                ),
            )
            return api_v1_ok(result, message="Permissoes e escopos atualizados.")
        except ValueError as exc:
            return api_v1_error("payload_invalido", str(exc), status=400)
        except SecurityIntegrityError as exc:
            return api_v1_error("integridade_invalida", str(exc), status=409)

    @app.route("/api/v1/usuarios/<int:uid>/perfil-permissao", methods=["PUT"])
    @login_required
    def api_v1_user_permission_profile(uid: Any):
        """Aplica um perfil predefinido de permissao.
        ---
        tags: [Permissoes v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters: [{name: uid, in: path, type: integer, required: true}]
        responses:
          200: {description: Perfil aplicado}
          400: {description: Perfil invalido}
          404: {description: Usuario nao encontrado}
        """
        if not can_manage_users():
            return access_denied()
        user = get_usuario_by_id(uid)
        if not user or is_reserved_admin_username(user.get("username")):
            return api_v1_error(
                "usuario_nao_encontrado", "Usuario nao encontrado.", status=404
            )
        try:
            body = require_json_object()
            profile = cast(
                PermissionProfile | None, get_permission_profile(body.get("perfil"))
            )
            if not profile:
                raise ValueError("Perfil de permissao invalido.")
            scopes: list[Any] = cast(list[Any], body.get("escopos") or [])
            if profile["key"] == "gestor_setor" and not scopes:
                raise ValueError(
                    "Informe ao menos um setor para o perfil Gestor de setor."
                )
            if profile["key"] != "gestor_setor" and not scopes:
                scopes = [{"tipo": "global", "valor": "*"}]
            if not can_change_privileged_role(user.get("role"), user.get("role")):
                return deny_privilege_change(
                    "apply_permission_profile",
                    target_user_id=uid,
                    current_role=user.get("role"),
                    requested_permissions=profile["permissions"],
                )
            if not can_delegate_permissions(profile["permissions"]):
                return deny_privilege_change(
                    "apply_permission_profile",
                    target_user_id=uid,
                    current_role=user.get("role"),
                    requested_permissions=profile["permissions"],
                    reason="permission_not_delegable",
                )
            if not can_delegate_scopes(scopes):
                return deny_privilege_change(
                    "apply_permission_profile",
                    target_user_id=uid,
                    current_role=user.get("role"),
                    requested_permissions=profile["permissions"],
                    reason="scope_not_delegable",
                )
            result = cast(
                dict[str, object],
                replace_access_policy(
                    uid,
                    profile["permissions"],
                    profile_key=profile["key"],
                    scopes=scopes,
                    actor=session.get("username", "admin"),
                ),
            )
            return api_v1_ok(
                {"perfil": profile, **result},
                message="Perfil aplicado.",
            )
        except ValueError as exc:
            return api_v1_error("payload_invalido", str(exc), status=400)
        except SecurityIntegrityError as exc:
            return api_v1_error("integridade_invalida", str(exc), status=409)

    @app.route("/api/v1/funcionarios", methods=["GET", "POST"])
    @login_required
    def api_v1_employees_collection():
        """Lista ou cria funcionarios.
        ---
        tags: [Funcionarios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Lista de funcionarios}
          201: {description: Funcionario criado}
        """
        if request.method == "GET":
            if can_manage_employees() or has_permission("permissions.manage"):
                all_items = str(request.args.get("todos") or "").lower() in {
                    "1",
                    "true",
                    "yes",
                }
                active_only = not all_items
                items = rows_to_list(
                    get_funcionarios(apenas_ativos=active_only, force_all=True)
                )
            else:
                fid = session.get("funcionario_id")
                employee = get_funcionario(fid) if fid and not is_admin() else None
                items = [row_to_dict(employee)] if employee else []
            serialized = [serialize_employee(item) for item in items]
            return api_v1_ok(serialized, meta={"count": len(serialized)})
        if not can_manage_employees():
            return access_denied()
        try:
            payload = validate_employee_payload(require_json_object())
            fid = save_employee(payload)
            refresh_analytics(fid)
            response = api_v1_ok(
                serialize_employee(get_funcionario(fid, force_all=True)),
                message="Funcionario criado.",
                status=201,
            )
            response.headers["Location"] = f"/api/v1/funcionarios/{fid}"
            return response
        except PermissionError as exc:
            return api_v1_error("fora_do_escopo", str(exc), status=403)
        except (ValueError, TypeError) as exc:
            return api_v1_error("payload_invalido", str(exc), status=400)

    @app.route(
        "/api/v1/funcionarios/<int:fid>", methods=["GET", "PUT", "PATCH", "DELETE"]
    )
    @login_required
    def api_v1_employee_resource(fid: Any):
        """Consulta, altera ou exclui um funcionario.
        ---
        tags: [Funcionarios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters: [{name: fid, in: path, type: integer, required: true}]
        """
        if not can_manage_employees() and not employee_self(fid):
            return access_denied()
        current = get_funcionario(fid, force_all=can_manage_employees())
        if not current:
            return api_v1_error(
                "funcionario_nao_encontrado", "Funcionario nao encontrado.", status=404
            )
        if request.method == "GET":
            return api_v1_ok(serialize_employee(current))
        if not can_manage_employees():
            return access_denied()
        if request.method == "DELETE":
            delete_funcionario(
                fid,
                actor=session.get("username", "system"),
            )
            refresh_analytics(fid)
            return api_v1_ok({"id": fid}, message="Funcionario excluido.")
        try:
            payload = validate_employee_payload(
                require_json_object(),
                current=row_to_dict(current),
                partial=request.method == "PATCH",
            )
            save_employee(payload, fid)
            refresh_analytics(fid)
            return api_v1_ok(
                serialize_employee(get_funcionario(fid, force_all=True)),
                message="Funcionario atualizado.",
            )
        except PermissionError as exc:
            return api_v1_error("fora_do_escopo", str(exc), status=403)
        except (ValueError, TypeError) as exc:
            return api_v1_error("payload_invalido", str(exc), status=400)

    @app.route("/api/v1/funcionarios/<int:fid>/foto", methods=["GET", "PUT", "DELETE"])
    @login_required
    def api_v1_employee_photo(fid: Any):
        """Consulta, substitui ou remove a foto de um funcionario.
        ---
        tags: [Funcionarios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters: [{name: fid, in: path, type: integer, required: true}]
        """
        if not can_manage_employees() and not employee_self(fid):
            return access_denied()
        if request.method == "GET":
            photo = ler_foto_funcionario(fid)
            if not photo:
                return api_v1_error(
                    "foto_nao_encontrada", "Foto nao encontrada.", status=404
                )
            photo_data = photo
            response = Response(
                cast(bytes, photo_data["data"]),
                mimetype=str(photo_data["mimetype"]),
                headers={
                    "Content-Disposition":
                        f"inline; filename={photo_data['download_name']}"
                },
            )
            response.headers["X-API-Version"] = "1"
            return response
        if not can_manage_employees():
            return access_denied()
        if not get_funcionario(fid, force_all=True):
            return api_v1_error(
                "funcionario_nao_encontrado", "Funcionario nao encontrado.", status=404
            )
        try:
            if request.method == "DELETE":
                excluir_foto_funcionario(fid)
                return api_v1_ok({"funcionario_id": fid}, message="Foto removida.")
            body = require_json_object()
            photo = salvar_foto_funcionario(fid, body.get("foto_data_url"))
            photo["foto_url"] = f"/api/v1/funcionarios/{fid}/foto"
            return api_v1_ok(photo, message="Foto atualizada.")
        except ValueError as exc:
            return api_v1_error("foto_invalida", str(exc), status=400)

    return app
