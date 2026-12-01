"""Invariante do superadmin (P-06 / S-05).

O nome ``admin`` é reservado e o usuário ``admin`` não pode ser excluído nem ter
a política de acesso alterada. O comportamento é intencional e já existia; estes
testes travam a regressão no nível das operações reais do modelo (não só do
helper de validação).
"""

from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

SENHA = "TempTest-2026-A9!"


def _app(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "superadmin.db"))
    init_db()
    return create_app({"TESTING": True})


def _id_de(app, username: str) -> int:
    from nucleo.database import get_conn

    with app.app_context(), get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM usuarios WHERE username=?", (username,)
        ).fetchone()
    assert row is not None, f"usuário {username!r} não existe"
    return int(row["id"])


def _admin_id(app) -> int:
    return _id_de(app, "admin")


def _contagem_admin(app) -> int:
    from nucleo.database import get_conn

    with app.app_context(), get_conn() as conn:
        return int(
            conn.execute(
                "SELECT COUNT(*) FROM usuarios WHERE LOWER(TRIM(username))='admin'"
            ).fetchone()[0]
        )


def test_admin_nao_pode_ser_criado_de_novo(tmp_path):
    from modelos import usuarios_model as um

    app = _app(tmp_path)
    with app.app_context():
        for tentativa in ("admin", "  admin  ", "ADMIN"):
            with pytest.raises(ValueError, match="nome reservado"):
                um.add_usuario(tentativa, SENHA, "admin")

    assert _contagem_admin(app) == 1


def test_nome_reservado_nao_pode_ser_atribuido_a_outro_usuario(tmp_path):
    from modelos import usuarios_model as um
    from nucleo.database import get_conn

    app = _app(tmp_path)
    with app.app_context():
        uid = um.add_usuario("operador.teste", SENHA, "padrao")
        for tentativa in ("admin", " Admin ", "aDmIn"):
            with pytest.raises(ValueError, match="nome reservado"):
                um.update_usuario(uid, tentativa, role="padrao", actor="teste")

    with app.app_context(), get_conn() as conn:
        row = conn.execute(
            "SELECT username FROM usuarios WHERE id=?", (uid,)
        ).fetchone()
    assert row["username"] == "operador.teste"
    assert _contagem_admin(app) == 1


def test_admin_nao_aparece_na_listagem_mas_existe_na_base(tmp_path):
    from modelos import usuarios_model as um

    app = _app(tmp_path)
    with app.app_context():
        um.add_usuario("listado.teste", SENHA, "padrao")
        nomes = [row["username"] for row in um.get_usuarios()]

    assert "admin" not in nomes
    assert "listado.teste" in nomes
    assert _contagem_admin(app) == 1


def test_admin_nao_pode_ser_excluido(tmp_path):
    from modelos import usuarios_model as um

    app = _app(tmp_path)
    admin_id = _admin_id(app)
    with app.app_context():
        with pytest.raises(ValueError, match="nao encontrado"):
            um.delete_usuario_audited(admin_id, actor="teste")
        # A variante sem auditoria delega para a mesma função.
        with pytest.raises(ValueError, match="nao encontrado"):
            um.delete_usuario(admin_id)

    assert _contagem_admin(app) == 1


def test_admin_nao_pode_ter_politica_de_acesso_alterada(tmp_path):
    from modelos import usuarios_model as um
    from nucleo.database import get_conn

    app = _app(tmp_path)
    admin_id = _admin_id(app)
    with app.app_context():
        antes = um.get_user_permissions("admin")
        with pytest.raises(ValueError, match="admin nao pode ser alterado"):
            um.replace_access_policy(
                admin_id, ["logs.view", "usuarios.manage"], actor="teste"
            )
        depois = um.get_user_permissions("admin")

    assert depois == antes
    with app.app_context(), get_conn() as conn:
        perfis = [
            row["profile_key"]
            for row in conn.execute(
                "SELECT profile_key FROM usuarios WHERE id=?", (admin_id,)
            )
        ]
    assert perfis == [""]


def test_reenvio_do_proprio_admin_com_mesmo_nome_e_permitido(tmp_path):
    """O guard bloqueia criar/atribuir ``admin``, não editar o próprio admin."""
    from modelos import usuarios_model as um
    from nucleo.database import get_conn

    app = _app(tmp_path)
    admin_id = _admin_id(app)
    with app.app_context():
        um.update_usuario(admin_id, "admin", role="admin", actor="teste")

    with app.app_context(), get_conn() as conn:
        row = conn.execute(
            "SELECT username, role FROM usuarios WHERE id=?", (admin_id,)
        ).fetchone()
    assert (row["username"], row["role"]) == ("admin", "admin")
