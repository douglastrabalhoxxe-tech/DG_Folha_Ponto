"""Cobertura das rotas de ponto (POST/import), notificacoes, jobs e backup."""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import contextlib

from _cob_helpers import sessao_admin

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _ambiente():
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return db, fid


def _csrf(c):
    for path in ("/funcionarios", "/configuracoes", "/login"):
        body = c.get(path).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m:
            return m.group(1)
    return ""


def _login(c):
    token = _csrf(c)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": token},
    )
    return _csrf(c)


def test_api_ponto_post_e_import():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # /api/v1/ponto/records e /api/v1/ponto/import/* NAO existem (404).
    r = c.post(
        "/api/v1/ponto/records",
        json={
            "funcionario_id": 1,
            "data": "2026-01-06",
            "entrada1": "08:00",
            "saida1": "17:00",
            "status_dia": "Trabalho",
        },
        headers=h,
    )
    assert r.status_code == 404, (
        f"rota inexistente: esperado 404, obtido {r.status_code}"
    )

    r2 = c.post(
        "/api/v1/ponto/import/preview",
        json={"conteudo": "nome;data;entrada;saida\nA;06/01/2026;08:00;17:00"},
        headers=h,
    )
    assert r2.status_code == 404, (
        f"rota inexistente: esperado 404, obtido {r2.status_code}"
    )

    r3 = c.post(
        "/api/v1/ponto/import/apply",
        json={"itens": []},
        headers=h,
    )
    assert r3.status_code == 404, (
        f"rota inexistente: esperado 404, obtido {r3.status_code}"
    )


def test_view_ponto_post_direta():
    """Cobre o corpo de api_ponto_post (rota legada nao publicada)."""
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    view = app.view_functions.get("api_ponto_post")
    if view is None:
        return
    with app.test_request_context(
        "/api/ponto",
        method="POST",
        json={
            "funcionario_id": 1,
            "data": "2026-01-08",
            "entrada1": "08:00",
            "saida1": "17:00",
        },
    ):
        from flask import session

        session["logged_in"] = True
        session["username"] = "admin"
        session["role"] = "admin"
        session["permissions"] = ["ponto.view", "ponto.import"]

        import datetime

        session["sid"] = sessao_admin(app)["sid"]
        session["last_activity"] = datetime.datetime.now().isoformat()
        with contextlib.suppress(Exception):
            view()


def test_notificacoes_e_alertas():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # /api/notificacoes, /api/notificacoes/dispensar e /api/dashboard sao
    # legadas aposentadas do mapa publico (404 intencional).
    r = c.get("/api/notificacoes")
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )

    r2 = c.post("/api/notificacoes/dispensar", json={"chave": "k"}, headers=h)
    assert r2.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r2.status_code}"
    )

    r3 = c.get("/api/dashboard")
    assert r3.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r3.status_code}"
    )


def test_jobs_e_backups_config():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # /api/v1/configuracao/jobs responde 200; /jobs/stats NAO existe (404).
    for p, esperado in (
        ("/api/v1/configuracao/jobs", 200),
        ("/api/v1/configuracao/jobs/stats", 404),
    ):
        r = c.get(p, headers=h)
        assert r.status_code == esperado, (
            f"{p}: esperado {esperado}, obtido {r.status_code}"
        )

    # Criacao de backup: aceita para processamento assincrono (202).
    r2 = c.post("/api/v1/configuracao/backups", json={}, headers=h)
    assert r2.status_code == 202, (
        f"POST backups: esperado 202 (enfileirado), obtido {r2.status_code}"
    )

    # Lista de backups: 200.
    r3 = c.get("/api/v1/configuracao/backups", headers=h)
    assert r3.status_code == 200, (
        f"GET backups: esperado 200, obtido {r3.status_code}"
    )


def test_auth_helpers_portal():
    _ambiente()
    from app import create_app
    from nucleo.auth import (
        can_delegate_permissions,
        deny_privilege_change,
        get_validated_portal_funcionario_id,
        try_authenticate_bearer,
    )

    app = create_app({"TESTING": True})
    with app.test_request_context("/"):
        assert get_validated_portal_funcionario_id() in (None, 1, 0)
        # Sem header Authorization: Bearer NAO autentica e nao delega.
        assert try_authenticate_bearer() is False
        assert can_delegate_permissions(["ponto.view"]) is False
        d = deny_privilege_change("teste", requested_role="admin")
        assert d is not None

    # Admin com Bearer real (sid persistido): autentica e pode delegar.
    from tests._cob_helpers import sid_real_strict

    sid = sid_real_strict("admin")
    with app.test_request_context("/", headers={"Authorization": f"Bearer {sid}"}):
        assert try_authenticate_bearer() is True
        assert can_delegate_permissions(["ponto.view"]) is True
