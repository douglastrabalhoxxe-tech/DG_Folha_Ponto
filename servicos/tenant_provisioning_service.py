from __future__ import annotations

import re
from typing import Any

from nucleo.database import get_conn
from nucleo.time_utils import utc_now_iso

_TENANT_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-zA-Z0-9-]{1,63}\.)+[a-zA-Z]{2,63}$")

_EMPRESA_FIELDS = (
    "empresa_nome",
    "empresa_cnpj",
    "empresa_endereco",
    "empresa_cidade",
    "empresa_estado",
    "empresa_cep",
    "empresa_telefone",
    "empresa_email",
)


def _validate(tenant: str, domain: str, port: int, empresa_nome: str) -> None:
    if not _TENANT_RE.fullmatch(tenant):
        raise ValueError("Tenant invalido. Use letras minusculas, numeros e hifen.")
    if not _DOMAIN_RE.fullmatch(domain):
        raise ValueError("Dominio invalido.")
    if port < 1024 or port > 65535:
        raise ValueError("Porta invalida.")
    if port == 5000:
        raise ValueError("A porta 5000 e reservada ao painel de controle.")
    if not empresa_nome.strip():
        raise ValueError("Informe o nome da empresa.")


def _empresa_values(empresa: dict[str, Any] | None, tenant: str) -> dict[str, str]:
    source = empresa or {}
    values = {field: str(source.get(field) or "").strip() for field in _EMPRESA_FIELDS}
    if not values["empresa_nome"]:
        values["empresa_nome"] = tenant
    return values


def create_request(
    tenant: str,
    domain: str,
    port: int,
    emitir_https: bool = True,
    created_by: str = "",
    empresa: dict[str, Any] | None = None,
    logo_filename: str = "",
    admin_username: str = "admin",
    admin_password_enc: str = "",
    usar_redis: bool = False,
) -> int:
    tenant = tenant.strip().lower()
    domain = domain.strip().lower()
    empresa_values = _empresa_values(empresa, tenant)
    _validate(tenant, domain, port, empresa_values["empresa_nome"])

    now = utc_now_iso()
    with get_conn() as conn:
        domain_owner = conn.execute(
            """
            SELECT tenant FROM tenant_provisioning_requests
            WHERE domain = ? AND tenant <> ?
            LIMIT 1
            """,
            (domain, tenant),
        ).fetchone()
        if domain_owner:
            raise ValueError(
                "Ja existe uma solicitacao para este dominio. "
                "Use outro dominio ou remova a solicitacao antiga."
            )
        existing = conn.execute(
            "SELECT id, status FROM tenant_provisioning_requests WHERE tenant = ?",
            (tenant,),
        ).fetchone()
        if existing and str(existing["status"]) in {"pendente", "processando", "concluido"}:
            raise ValueError("Ja existe uma solicitacao para este tenant.")
        if existing:
            conn.execute(
                """
                UPDATE tenant_provisioning_requests
                SET domain = ?, port = ?, emitir_https = ?, usar_redis = ?,
                    status = 'pendente', message = '', created_by = ?,
                    updated_at = ?, started_at = '', finished_at = '',
                    empresa_nome = ?, empresa_cnpj = ?, empresa_endereco = ?,
                    empresa_cidade = ?, empresa_estado = ?, empresa_cep = ?,
                    empresa_telefone = ?, empresa_email = ?, logo_filename = ?,
                    admin_username = ?, admin_password_enc = ?
                WHERE id = ?
                """,
                (
                    domain,
                    port,
                    1 if emitir_https else 0,
                    1 if usar_redis else 0,
                    created_by,
                    now,
                    empresa_values["empresa_nome"],
                    empresa_values["empresa_cnpj"],
                    empresa_values["empresa_endereco"],
                    empresa_values["empresa_cidade"],
                    empresa_values["empresa_estado"],
                    empresa_values["empresa_cep"],
                    empresa_values["empresa_telefone"],
                    empresa_values["empresa_email"],
                    logo_filename,
                    admin_username or "admin",
                    admin_password_enc,
                    int(existing["id"]),
                ),
            )
            conn.commit()
            return int(existing["id"])

        cursor = conn.execute(
            """
            INSERT INTO tenant_provisioning_requests
                (tenant, domain, port, emitir_https, usar_redis, status,
                 created_by, created_at, updated_at, empresa_nome, empresa_cnpj,
                 empresa_endereco, empresa_cidade, empresa_estado, empresa_cep,
                 empresa_telefone, empresa_email, logo_filename, admin_username,
                 admin_password_enc)
            VALUES (?, ?, ?, ?, ?, 'pendente', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tenant,
                domain,
                port,
                1 if emitir_https else 0,
                1 if usar_redis else 0,
                created_by,
                now,
                now,
                empresa_values["empresa_nome"],
                empresa_values["empresa_cnpj"],
                empresa_values["empresa_endereco"],
                empresa_values["empresa_cidade"],
                empresa_values["empresa_estado"],
                empresa_values["empresa_cep"],
                empresa_values["empresa_telefone"],
                empresa_values["empresa_email"],
                logo_filename,
                admin_username or "admin",
                admin_password_enc,
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)


def used_ports() -> set[int]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT port FROM tenant_provisioning_requests
            WHERE status IN ('pendente', 'processando', 'concluido')
            """
        ).fetchall()
    return {int(row["port"]) for row in rows}


_SELECT_COLUMNS = """
    id, tenant, domain, port, emitir_https, usar_redis, status, message,
    created_by, created_at, updated_at, started_at, finished_at,
    empresa_nome, empresa_cnpj, empresa_endereco, empresa_cidade,
    empresa_estado, empresa_cep, empresa_telefone, empresa_email,
    logo_filename, admin_username
"""


def list_requests(limit: int = 50) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM tenant_provisioning_requests
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_request(request_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM tenant_provisioning_requests
            WHERE id = ?
            """,
            (request_id,),
        ).fetchone()
    return dict(row) if row else None
