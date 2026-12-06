"""Ramo de autorizacao negada de ``rotas/config_rotas.py`` (2026-12-06).

O portao de cobertura exige 100% de linhas e branches. A rota
``POST /api/v1/configuracao/feriados-importar`` tinha o ramo
``if not _can_manage_config(): return access_denied()`` sem teste real:
todos os cenarios existentes autenticavam como admin. Aqui um usuario
sintetico de painel, sem ``config.manage``, exercita a negacao de verdade
(sessao persistida e permissao consultada no banco).
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _app_com_usuario_sem_config(tmp_path):
    from app import create_app
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    set_db_path_for_testing(str(tmp_path / "sem_config.db"))
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        admin_id = conn.execute(
            "SELECT id FROM usuarios WHERE username='admin'"
        ).fetchone()[0]
        sign_user(conn, int(admin_id))
        conn.commit()

    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        # Usuario de painel SEM funcionario vinculado (nao e portal employee,
        # portanto o guard de isolamento do portal nao intercepta) e SEM a
        # permissao config.manage: a negacao tem de vir da propria view.
        # Recebe apenas uma permissao benigna para o login manter a sessao
        # (redirect_after_login limpa sessao de usuario sem nenhuma permissao).
        add_usuario("sem.config", "SenhaForte1", "padrao", None)
        from modelos.usuarios_model import replace_permissions

        replace_permissions("sem.config", ["ponto.view"])
        with get_conn() as conn:
            uid = conn.execute(
                "SELECT id FROM usuarios WHERE username='sem.config'"
            ).fetchone()[0]
            conn.execute(
                "UPDATE usuarios SET must_change_password=0 WHERE id=?", (uid,)
            )
            sign_user(conn, int(uid))
            conn.commit()
    return app


def test_feriados_importar_usuario_sem_permissao_403(tmp_path):
    app = _app_com_usuario_sem_config(tmp_path)
    cliente = app.test_client()

    login = cliente.post(
        "/login", data={"username": "sem.config", "password": "SenhaForte1"}
    )
    assert login.status_code in (200, 302), login.status_code

    resposta = cliente.post(
        "/api/v1/configuracao/feriados-importar", json={"ano": 2026}
    )
    assert resposta.status_code == 403
    corpo = resposta.get_json()
    assert isinstance(corpo, dict)
    assert corpo.get("ok") is False
    assert (corpo.get("error") or {}).get("code")
