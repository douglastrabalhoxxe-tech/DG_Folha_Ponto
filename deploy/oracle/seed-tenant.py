#!/usr/bin/env python3
"""Semeia os dados da empresa na instancia recem-provisionada.

Executado pelo provision-tenant.sh antes de iniciar o servico. Le o arquivo de
ambiente sem avalia-lo como shell, inicializa o banco e grava a empresa, o logo
e a senha inicial do admin.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


def _load_env_file(path_text: str) -> None:
    path = Path(path_text)
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name:
            os.environ[name] = value.strip()


def main() -> None:
    seed_path = os.getenv("FOLHA_PONTO_TENANT_SEED", "").strip()
    if not seed_path:
        raise SystemExit("FOLHA_PONTO_TENANT_SEED nao informado.")

    env_file = os.getenv("FOLHA_PONTO_TENANT_ENV_FILE", "").strip()
    if env_file:
        _load_env_file(env_file)

    data = json.loads(Path(seed_path).read_text(encoding="utf-8"))
    admin_password = str(data.get("admin_password") or "")
    if admin_password:
        os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"] = admin_password

    from nucleo.database import get_conn, init_db

    init_db()

    if admin_password:
        from werkzeug.security import generate_password_hash

        from nucleo.security_integrity import sign_user

        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            admin_row = conn.execute(
                "SELECT id FROM usuarios WHERE username = 'admin'"
            ).fetchone()
            if admin_row:
                admin_id = int(admin_row["id"])
                conn.execute(
                    """
                    UPDATE usuarios
                    SET password = ?, must_change_password = 1,
                        failed_login_count = 0, failed_login_first_at = '',
                        locked_until = '', password_changed_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (generate_password_hash(admin_password), admin_id),
                )
                conn.execute(
                    """
                    UPDATE sessoes_ativas
                    SET revoked_at = CURRENT_TIMESTAMP,
                        revoke_reason = 'tenant_reprovisioned'
                    WHERE username = 'admin' AND revoked_at IS NULL
                    """
                )
                sign_user(conn, admin_id)
            conn.commit()

    from modelos.empresa_model import save_empresa

    logo_path = str(data.get("logo_path") or "").strip()
    if not logo_path:
        with get_conn() as conn:
            current = conn.execute(
                "SELECT logo_path FROM empresa WHERE id = 1"
            ).fetchone()
            if current:
                logo_path = str(current["logo_path"] or "")

    save_empresa(
        nome=data.get("empresa_nome") or data.get("tenant") or "Minha Empresa",
        cnpj=data.get("empresa_cnpj") or "",
        endereco=data.get("empresa_endereco") or "",
        cidade=data.get("empresa_cidade") or "",
        estado=data.get("empresa_estado") or "",
        cep=data.get("empresa_cep") or "",
        telefone=data.get("empresa_telefone") or "",
        email=data.get("empresa_email") or "",
        logo_path=logo_path,
        dominio=data.get("domain") or "",
    )


if __name__ == "__main__":
    main()
