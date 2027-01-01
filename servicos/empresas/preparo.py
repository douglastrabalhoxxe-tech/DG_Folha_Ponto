"""Preparo do banco, executado dentro do ambiente da própria empresa."""

from __future__ import annotations

import os

from nucleo import paths


def criar(nome: str, senha: str) -> None:
    """Cria o banco, as chaves de fotos e do quiosque e o usuário ``admin``."""
    os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"] = senha
    try:
        from nucleo.database import get_conn, init_db

        init_db()
    finally:
        del os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"]

    from nucleo.identidade_empresa import gravar_identidade
    from nucleo.signature_photo_crypto import provision_signature_photo_keyring
    from nucleo.tablet_data_crypto import provision_tablet_data_keyring

    provision_signature_photo_keyring()
    provision_tablet_data_keyring()
    with get_conn() as conn:
        conn.execute("UPDATE empresa SET nome = ? WHERE id = 1", (nome,))
        gravar_identidade(conn, paths.empresa_isolada())
        conn.commit()


def trocar_senha(senha: str) -> None:
    """Nova senha provisória do ``admin``: libera o bloqueio e encerra as sessões dele."""
    from werkzeug.security import generate_password_hash

    from modelos.auditoria_model import log_acao
    from nucleo.database import get_conn
    from nucleo.identidade_empresa import conferir_identidade
    from nucleo.security_integrity import sign_user

    conferir_identidade()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        linha = conn.execute("SELECT id FROM usuarios WHERE username = 'admin'").fetchone()
        if not linha:
            raise RuntimeError("Usuário admin não encontrado na empresa.")
        conn.execute(
            """
            UPDATE usuarios
            SET password = ?, must_change_password = 1, failed_login_count = 0,
                failed_login_first_at = '', locked_until = '',
                password_changed_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (generate_password_hash(senha), int(linha["id"])),
        )
        conn.execute(
            """
            UPDATE sessoes_ativas
            SET revoked_at = CURRENT_TIMESTAMP, revoke_reason = 'nova_senha_provisoria'
            WHERE username = 'admin' AND revoked_at IS NULL
            """
        )
        sign_user(conn, int(linha["id"]))
        log_acao("painel", "NOVA_SENHA_PROVISORIA", "usuarios", int(linha["id"]), conn=conn)
        conn.commit()


def conferir() -> None:
    """Banco íntegro, da empresa certa e com chaves que abrem os dados dela."""
    from nucleo.database import get_conn
    from nucleo.identidade_empresa import conferir_identidade

    conferir_identidade()
    with get_conn() as conn:
        resultado = conn.execute("PRAGMA integrity_check").fetchone()[0]
    if resultado != "ok":
        raise RuntimeError("O banco restaurado está danificado.")


def executar(pedido: dict[str, str]) -> None:
    if not paths.empresa_isolada():
        raise RuntimeError("O preparo só roda no ambiente de uma empresa.")
    if pedido["acao"] == "criar":
        criar(pedido["nome"], pedido["senha"])
    elif pedido["acao"] == "senha":
        trocar_senha(pedido["senha"])
    else:
        conferir()
