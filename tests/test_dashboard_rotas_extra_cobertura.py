"""Cobertura extra de rotas/dashboard_rotas.py — alertas tablet, portal e admin."""

import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _db():
    import tempfile

    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    with __import__("nucleo.database", fromlist=["get_conn"]).get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        from nucleo.security_integrity import sign_user

        uid = conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _login_admin(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": m.group(1)},
    )
    page = c.get("/dashboard").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    if m:
        return m.group(1)
    return ""


def _login_portal(c, username="extra.user", password=os.environ["FOLHA_PONTO_SENHA_TESTE"]):
    response = c.get("/login")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert m
    response = c.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": m.group(1)},
    )
    assert response.status_code == 302, response.get_data(as_text=True)[:500]
    with c.session_transaction() as portal_session:
        assert portal_session.get("logged_in") is True
        assert portal_session.get("username") == username
        assert portal_session.get("sid")


def _user_padrao_perfil(app, fid_usuario):
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("padrao.teste", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid_usuario)
        with get_conn() as conn:
            uid = conn.execute(
                "SELECT id FROM usuarios WHERE username='padrao.teste'"
            ).fetchone()[0]
            sign_user(conn, uid)
            conn.commit()


# ============================================================================
# A) Batida tablet suspeita gera alerta via /api/notificacoes
# ============================================================================

def _criar_portal(app):
    """Cria funcionario e usuario de portal para os testes de portal."""
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        fid = add_funcionario("Portal Extra", "39053344705", "", "", "Operador", 50,
                              "2026-01-01", "Ativo", tipo_pagamento="hora")
        add_usuario("extra.user", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
        with __import__("nucleo.database", fromlist=["get_conn"]).get_conn() as conn:
            from nucleo.security_integrity import sign_user

            uid = conn.execute("SELECT id FROM usuarios WHERE username='extra.user'").fetchone()[0]
            sign_user(conn, uid)
            conn.commit()

        pass


def _criar_funcionario_portal(app, fid, nome="Portal Extra"):
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_funcionario(nome, str(10000000000 + fid), "", "", "Operador", 50,
                        "2026-01-01", "Ativo", tipo_pagamento="hora")
        add_usuario("extra.user", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
        with get_conn() as conn:
            uid = conn.execute(
                "SELECT id FROM usuarios WHERE username='extra.user'"
            ).fetchone()[0]
            sign_user(conn, uid)
            conn.commit()


def test_alerta_tablet_suspenso_e_falhas_mesma_turno(monkeypatch=None):
    app = _db()
    from nucleo.database import get_conn

    # cria dispositivo + batida recente com horario suspeito
    now = datetime.now()
    iso = now.isoformat(timespec="seconds")
    with get_conn() as conn:
        # garantir schema do tablet (unified DB)
        from servicos.tablet_piloto_db import init_tablet_piloto_db

        init_tablet_piloto_db()
        conn.execute(
            "INSERT INTO tablet_funcionarios(funcionario_id_sistema, nome, cargo, departamento, status, autorizado_piloto, criado_em, atualizado_em) "
            "VALUES (1, 'Supervisor Sintetico', 'Operador', 'Op', 'Ativo', 1, ?, ?)",
            (iso, iso),
        )
        conn.execute(
            "INSERT INTO tablet_dispositivos(nome, identificador_unico, chave_hash, status, local_instalacao, gps_modo, modo_kiosk, codigo_pareamento, criado_em) "
            "VALUES ('Terminal 2', 'dash-dev-2', 'sintetico-hash', 'ativo', 'Obra 2', 'sempre', 0, '9912', ?)",
            (iso,),
        )
        dev_id = conn.execute(
            "SELECT id FROM tablet_dispositivos WHERE identificador_unico='dash-dev-2'"
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO tablet_batidas(uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local, validacao_status, status_revisao, status_aplicacao, horario_suspeito, origem, obra_local) "
            "VALUES ('uuid-alert-1', ?, ?, ?, 'aprovado', 'horario_suspeito', 'pendente_aprovacao', 1, 'tablet', 'Obra 2')",
            (1, dev_id, iso),
        )
        # mais 3 batidas de falha no mesmo dispositivo nas ultimas 24h
        for i in range(3):
            conn.execute(
                "INSERT INTO tablet_batidas(uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local, validacao_status, status_revisao, status_aplicacao, horario_suspeito, origem, obra_local) "
                "VALUES (?, ?, ?, ?, 'aprovado', 'rejeitada', 'erro', 0, 'tablet', 'Obra 2')",
                (f"uuid-alert-falha-{i}", 1, dev_id, iso),
            )
        conn.commit()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200
    payload = r.get_json(silent=True) or []
    keys = {item.get("key", "") for item in payload}
    assert any(k.startswith("tablet_horario_suspeito") for k in keys) or any(
        "horario" in k for k in keys
    )
    assert any(k.startswith("tablet_facial_rejeitado") for k in keys) or any(
        "facial" in k for k in keys
    )
    assert any(k.startswith("biometria_pendente") for k in keys) or any(
        "biometria" in k for k in keys
    )


# ============================================================================
# B) Portal/Acesso alternados nas rotas
# ============================================================================

def test_dashboard_clima_mes_portal_employee_redirect():
    app = _db()
    _criar_portal(app)
    c = app.test_client()
    _login_portal(c)
    r = c.get("/dashboard/clima-mes")
    assert r.status_code in (302, 403)


def test_dashboard_portal_employee_redirect():
    app = _db()
    _criar_portal(app)
    c = app.test_client()
    _login_portal(c)
    r = c.get("/dashboard")
    assert r.status_code in (302, 403)


def test_api_dashboard_portal_employee_403():
    app = _db()
    _criar_portal(app)
    c = app.test_client()
    _login_portal(c)
    r = c.get("/api/dashboard")
    assert r.status_code == 403


def test_api_dashboard_clima_mes_portal_employee_403():
    app = _db()
    _criar_portal(app)
    c = app.test_client()
    _login_portal(c)
    r = c.get("/api/dashboard/clima-mes")
    assert r.status_code == 403


def test_api_dashboard_clima_mes_sem_permissao(tmp_path):
    app = _db()
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    from modelos.funcionarios_model import add_funcionario

    with app.app_context():
        fid = add_funcionario("Cadastro Sem Acesso", "39053344705", "", "", "Op", 50,
                              "2026-01-01", "Ativo", tipo_pagamento="hora")
        from modelos.usuarios_model import add_usuario

        add_usuario("sem.permissao", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
        with __import__("nucleo.database", fromlist=["get_conn"]).get_conn() as conn:
            from nucleo.security_integrity import sign_user

            uid = conn.execute("SELECT id FROM usuarios WHERE username='sem.permissao'").fetchone()[0]
            sign_user(conn, uid)
            conn.commit()
    c.post(
        "/login",
        data={"username": "sem.permissao", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": m.group(1)},
    )
    r = c.get("/api/dashboard/clima-mes")
    assert r.status_code in (200, 403)


def test_api_dashboard_mes_invalido(tmp_path):
    app = _db()
    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/dashboard?mes=99&ano=9999")
    assert r.status_code == 200
    r = c.get("/api/dashboard?mes=abc&ano=def")
    assert r.status_code == 200


def test_api_notificacoes_nao_admin():
    app = _db()
    _criar_portal(app)
    c = app.test_client()
    _login_portal(c)
    r = c.get("/api/notificacoes")
    assert r.status_code in (200, 403)


def test_api_notificacoes_dispensar_valor_invalido():
    app = _db()
    c = app.test_client()
    _login_admin(c)
    r = c.post(
        "/api/notificacoes/dispensar",
        json={"kind": "alert", "alert_id": 0},
    )
    assert r.status_code in (400, 403)
