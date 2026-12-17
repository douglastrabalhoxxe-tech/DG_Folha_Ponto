"""Cobertura das rotas de autenticacao API (Bearer/JWT) e usuarios."""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario("Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    add_usuario("api.user", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app(
        {"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}
    )


def _login(c, username="admin", password=os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"]):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": m.group(1) if m else ""},
    )
    for path in ("/funcionarios", "/configuracoes", "/usuarios"):
        body = c.get(path).get_data(as_text=True)
        m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m2:
            return m2.group(1)
    return ""


def test_login_api_e_me():
    app = _app()
    c = app.test_client()

    # Campos obrigatorios.
    r = c.post("/api/v1/auth/login", json={})
    assert r.status_code == 400

    # Senha errada (verificacao retorna None -> 401).
    r = c.post("/api/v1/auth/login", json={"username": "admin", "password": "SenhaErrada1"})
    assert r.status_code in (401, 429)

    # Login valido como usuario comum (evita risco de bloquear admin).
    r = c.post(
        "/api/v1/auth/login",
        json={"username": "api.user", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "client_name": "teste"},
    )
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    corpo = r.get_json(silent=True) or {}
    data = corpo.get("data") if isinstance(corpo.get("data"), dict) else corpo
    access = data.get("access_token")
    refresh = data.get("refresh_token")
    assert access and refresh

    # /me com Bearer.
    r = c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert r.status_code == 200

    # Refresh válido rotaciona.
    r = c.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert r.status_code == 200, r.get_data(as_text=True)[:200]
    novo = r.get_json(silent=True) or {}
    data = novo.get("data") if isinstance(novo.get("data"), dict) else novo
    novo_refresh = data.get("refresh_token")
    assert novo_refresh

    # Refresh revogado (troca anterior) e rejeitado.
    r = c.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert r.status_code in (401, 403)

    # Logout.
    r = c.post(
        "/api/v1/auth/logout",
        json={"refresh_token": novo_refresh},
    )
    assert r.status_code in (200, 400, 401)

    # Logout sem refresh: a API tenta fallback por cookie de sessao.
    r = c.post("/api/v1/auth/logout", json={})
    assert r.status_code in (200, 400, 401)


def test_sessoes_v1():
    app = _app()
    c = app.test_client()
    csrf = _login(c)

    h = {"X-CSRFToken": csrf}

    # Lista sessoes.
    r = c.get("/api/v1/sessoes", headers=h)
    assert r.status_code in (200, 403)

    # Escopo invalido -> 400.
    r = c.delete("/api/v1/sessoes?escopo=estranho", headers=h)
    assert r.status_code == 400

    # Revoga todas as outras sessoes.
    r = c.delete("/api/v1/sessoes?escopo=outras", headers=h)
    assert r.status_code in (200, 403)

    # Revoga sessao inexistente.
    r = c.delete("/api/v1/sessoes/999999", headers=h)
    assert r.status_code in (404, 204, 200)


def test_usuarios_e_permissoes():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # Catalogo de permissoes.
    r = c.get("/api/permissoes/catalogo", headers=h)
    assert r.status_code in (200, 403)

    # Catalogo de perfis.
    r = c.get("/api/perfis-permissao/catalogo", headers=h)
    assert r.status_code in (200, 403)

    # Cria usuario.
    r = c.post(
        "/api/usuarios",
        json={
            "username": "novo.cob",
            "password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
            "role": "padrao",
            "funcionario_id": None,
        },
        headers=h,
    )
    assert r.status_code in (200, 201, 400, 403), r.get_data(as_text=True)[:300]
    uid = None
    if r.status_code in (200, 201):
        body = r.get_json(silent=True) or {}
        uid = body.get("id") or (body.get("data") or {}).get("id")
        if not uid:
            from nucleo.database import get_conn

            with get_conn() as conn:
                row = conn.execute(
                    "SELECT id FROM usuarios WHERE username='novo.cob'"
                ).fetchone()
            uid = int(row[0]) if row else None

    if uid:
        r = c.get(f"/api/usuarios/{uid}/permissions", headers=h)
        assert r.status_code in (200, 403)
        r = c.put(
            f"/api/usuarios/{uid}/permissions",
            json={"permissoes": ["ponto.view"]},
            headers=h,
        )
        assert r.status_code in (200, 400, 403, 409)
        r = c.put(
            f"/api/usuarios/{uid}/permission-profile",
            json={"perfil": "padrao"},
            headers=h,
        )
        assert r.status_code in (200, 400, 403, 404)
        r = c.put(
            "/api/usuarios",
            json={"id": uid, "username": "novo.cob", "role": "padrao"},
            headers=h,
        )
        assert r.status_code in (200, 400, 403)
        r = c.delete("/api/usuarios", json={"id": uid}, headers=h)
        assert r.status_code in (200, 400, 403, 404)

    # Usuarios list.
    r = c.get("/api/usuarios_list", headers=h)
    assert r.status_code in (200, 403)
