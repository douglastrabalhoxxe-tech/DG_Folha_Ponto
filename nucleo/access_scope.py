"""Autorização de linha para funcionários e setores.

Permissões respondem *o que* o usuário pode fazer. Este módulo responde *sobre
quem* ele pode agir. O perfil gestor_setor é restritivo por padrão: sem setor
configurado ele não recebe acesso global acidentalmente.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from typing import SupportsInt, TypedDict, cast

from nucleo.database import (
    get_current_func_id,
    get_current_role,
    get_current_user,
    validate_sql_identifier,
)

VALID_SCOPE_TYPES: frozenset[str] = frozenset({"global", "setor", "funcionario"})


class StoredUserScope(TypedDict):
    escopo_tipo: str
    escopo_valor: str
    criado_por: str
    criado_em: str


class UserScopeInput(TypedDict):
    tipo: str
    valor: str


@dataclass(frozen=True)
class EmployeeScope:
    global_access: bool
    sectors: tuple[str, ...] = ()
    employee_ids: tuple[int, ...] = ()
    profile_key: str = ""

    @property
    def empty(self) -> bool:
        return not self.global_access and not self.sectors and not self.employee_ids


def _row_value(row: sqlite3.Row, key: str) -> object:
    return cast(object, row[key])


def _as_int(value: object) -> int:
    return int(cast(str | bytes | bytearray | SupportsInt, value))


def _normalize_scope(scope_type: object, value: object) -> tuple[str, str]:
    kind = str(scope_type or "").strip().lower()
    raw = str(value or "").strip()
    if kind not in VALID_SCOPE_TYPES:
        raise ValueError("Tipo de escopo invalido.")
    if kind == "global":
        return kind, "*"
    if not raw:
        raise ValueError("Valor do escopo obrigatorio.")
    if kind == "funcionario":
        try:
            number = int(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("Funcionario do escopo invalido.") from exc
        if number <= 0:
            raise ValueError("Funcionario do escopo invalido.")
        raw = str(number)
    return kind, raw


def get_user_scopes(
    conn: sqlite3.Connection, username: str
) -> list[StoredUserScope]:
    rows = conn.execute(
        """
        SELECT escopo_tipo, escopo_valor, criado_por, criado_em
        FROM usuario_escopos
        WHERE username=?
        ORDER BY escopo_tipo, escopo_valor
        """,
        (str(username or ""),),
    ).fetchall()
    return [
        {
            "escopo_tipo": str(_row_value(row, "escopo_tipo")),
            "escopo_valor": str(_row_value(row, "escopo_valor")),
            "criado_por": str(_row_value(row, "criado_por")),
            "criado_em": str(_row_value(row, "criado_em")),
        }
        for row in rows
    ]


def replace_user_scopes(
    conn: sqlite3.Connection,
    username: str,
    scopes: Iterable[object] | None,
    *,
    actor: object = "system",
) -> list[UserScopeInput]:
    user = conn.execute(
        "SELECT username FROM usuarios WHERE username=?",
        (str(username or ""),),
    ).fetchone()
    if not user:
        raise ValueError("Usuario nao encontrado.")

    normalized: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in scopes or []:
        if not isinstance(item, dict):
            raise ValueError("Cada escopo deve ser um objeto.")
        item_map = cast(dict[object, object], item)
        pair = _normalize_scope(item_map.get("tipo"), item_map.get("valor"))
        if pair not in seen:
            normalized.append(pair)
            seen.add(pair)

    if any(kind == "global" for kind, _ in normalized):
        normalized = [("global", "*")]

    for kind, value in normalized:
        if kind == "funcionario":
            exists = conn.execute(
                "SELECT 1 FROM funcionarios WHERE id=?",
                (int(value),),
            ).fetchone()
            if not exists:
                raise ValueError(f"Funcionario {value} nao encontrado.")
        if kind == "setor":
            exists = conn.execute(
                "SELECT 1 FROM funcionarios WHERE departamento=? LIMIT 1",
                (value,),
            ).fetchone()
            if not exists:
                raise ValueError(f"Setor {value} nao encontrado.")

    conn.execute("DELETE FROM usuario_escopos WHERE username=?", (username,))
    conn.executemany(
        """
        INSERT INTO usuario_escopos (
            username, escopo_tipo, escopo_valor, criado_por
        ) VALUES (?, ?, ?, ?)
        """,
        [(username, kind, value, actor or "system") for kind, value in normalized],
    )
    return [{"tipo": kind, "valor": value} for kind, value in normalized]


def resolve_employee_scope(
    conn: sqlite3.Connection,
    username: object | None = None,
    role: object | None = None,
    funcionario_id: object | None = None,
) -> EmployeeScope:
    current_user = cast(object, get_current_user())
    current_role = cast(object, get_current_role())
    current_func_id = cast(object, get_current_func_id())
    username = str(
        username if username is not None else current_user or ""
    ).strip()
    role = str(role if role is not None else current_role or "").strip().lower()
    funcionario_id = (
        funcionario_id if funcionario_id is not None else current_func_id
    )

    if role == "admin":
        return EmployeeScope(global_access=True, profile_key="administrador")
    if not username:
        return EmployeeScope(global_access=False)

    user = conn.execute(
        "SELECT profile_key, funcionario_id FROM usuarios WHERE username=?",
        (username,),
    ).fetchone()
    if not user:
        return EmployeeScope(global_access=False)

    linked_id = funcionario_id or _row_value(user, "funcionario_id")
    if linked_id:
        return EmployeeScope(
            global_access=False,
            employee_ids=(_as_int(linked_id),),
            profile_key=str(_row_value(user, "profile_key") or "portal_funcionario"),
        )

    rows = get_user_scopes(conn, username)
    profile_key = str(_row_value(user, "profile_key") or "")
    if any(row["escopo_tipo"] == "global" for row in rows):
        return EmployeeScope(global_access=True, profile_key=profile_key)

    sectors = tuple(
        sorted(
            {str(row["escopo_valor"]) for row in rows if row["escopo_tipo"] == "setor"}
        )
    )
    employee_ids = tuple(
        sorted(
            {
                int(row["escopo_valor"])
                for row in rows
                if row["escopo_tipo"] == "funcionario"
            }
        )
    )
    if sectors or employee_ids:
        return EmployeeScope(False, sectors, employee_ids, profile_key)

    # O perfil promete isolamento por setor e, portanto, falha fechado.
    if profile_key == "gestor_setor":
        return EmployeeScope(False, profile_key=profile_key)

    # A migracao 005 materializa como "global" os acessos historicos que
    # precisam ser preservados. Ausencia de escopo passa a falhar fechado.
    return EmployeeScope(global_access=False, profile_key=profile_key)


def _validated_scope_column(column: str) -> str:
    """Valida a coluna do escopo, aceitando no máximo um prefixo de tabela."""
    parts = str(column or "").split(".")
    if not 1 <= len(parts) <= 2:
        raise ValueError("Coluna de escopo invalida.")
    return ".".join(
        validate_sql_identifier(part, kind="column") for part in parts
    )


def employee_scope_clause(
    conn: sqlite3.Connection, column: str = "id", *, force_all: bool = False
) -> tuple[str, list[object]]:
    role = str(cast(object, get_current_role()) or "").lower()
    if role == "admin":
        return "", []
    if not force_all:
        fid = cast(object, get_current_func_id())
        if not fid:
            return " AND 1=0", []
        safe_column = _validated_scope_column(column)
        return f" AND {safe_column}=?", [_as_int(fid)]

    scope = resolve_employee_scope(conn)
    if scope.global_access:
        return "", []
    safe_column = _validated_scope_column(column)
    predicates: list[str] = []
    params: list[object] = []
    if scope.employee_ids:
        placeholders = ",".join("?" for _ in scope.employee_ids)
        predicates.append(f"{safe_column} IN ({placeholders})")
        params.extend(scope.employee_ids)
    if scope.sectors:
        placeholders = ",".join("?" for _ in scope.sectors)
        predicates.append(f"departamento IN ({placeholders})")
        params.extend(scope.sectors)
    if not predicates:
        return " AND 1=0", []
    return " AND (" + " OR ".join(predicates) + ")", params


def can_access_employee(conn: sqlite3.Connection, funcionario_id: int) -> bool:
    scope = resolve_employee_scope(conn)
    if scope.global_access:
        return True
    fid = int(funcionario_id)
    if fid in scope.employee_ids:
        return True
    if scope.sectors:
        row = conn.execute(
            "SELECT departamento FROM funcionarios WHERE id=?",
            (fid,),
        ).fetchone()
        return bool(
            row
            and str(_row_value(row, "departamento") or "") in scope.sectors
        )
    return False


def can_manage_department(conn: sqlite3.Connection, department: str) -> bool:
    """Valida o setor destino em cadastros novos ou transferencias."""
    scope = resolve_employee_scope(conn)
    if scope.global_access:
        return True
    return str(department or "").strip() in scope.sectors
