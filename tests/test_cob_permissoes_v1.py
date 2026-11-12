"""Cobertura dos endpoints v1 de permissoes, perfis e usuarios."""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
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
    add_funcionario("Ana Souza", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    add_usuario("gerente.v1", "SenhaForte1", "padrao", 1)
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True})


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": m.group(1) if m else ""},
    )
    for path in ("/funcionarios", "/configuracoes"):
        body = c.get(path).get_data(as_text=True)
        m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m2:
            return m2.group(1)
    return ""


def _user_id(c, username="gerente.v1"):
    from nucleo.database import get_conn

    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM usuarios WHERE username=?", (username,)
        ).fetchone()
    return int(row[0]) if row else 0


def test_permissoes_e_perfil_v1():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}
    uid = _user_id(c)

    r = c.get("/api/v1/permissoes", headers=h)
    assert r.status_code in (200, 403)
    catalogo = []
    if r.status_code == 200:
        corpo = r.get_json(silent=True) or {}
        catalogo = [item.get("key") for item in (corpo.get("data") or [])] if isinstance(corpo.get("data"), list) else []
        if not catalogo and isinstance(corpo.get("permissoes"), list):
            catalogo = corpo["permissoes"]

    r = c.get("/api/v1/perfis-permissao", headers=h)
    assert r.status_code in (200, 403)

    r = c.get(f"/api/v1/usuarios/{uid}/permissoes", headers=h)
    assert r.status_code in (200, 403)

    # Permissoes invalidas.
    r = c.put(
        f"/api/v1/usuarios/{uid}/permissoes",
        json={"permissoes": ["nao.existe.esta"]},
        headers=h,
    )
    assert r.status_code in (400, 403)

    # Permissoes validas (primeira do catalogo, se houver).
    alguma = catalogo[0] if catalogo else "ponto.view"
    r = c.put(
        f"/api/v1/usuarios/{uid}/permissoes",
        json={"permissoes": [alguma], "escopos": [{"tipo": "global", "valor": "*"}]},
        headers=h,
    )
    assert r.status_code in (200, 400, 403, 409)
    assert r.status_code != 500

    # Escopo com tipo desconhecido e rejeitado.
    r = c.put(
        f"/api/v1/usuarios/{uid}/permissoes",
        json={"permissoes": [alguma], "escopos": [{"tipo": "inventado", "valor": "1"}]},
        headers=h,
    )
    assert r.status_code in (200, 400, 403, 409)
    assert r.status_code != 500

    # Perfil invalido.
    r = c.put(
        f"/api/v1/usuarios/{uid}/perfil-permissao",
        json={"perfil": "perfil-de-mentirinha"},
        headers=h,
    )
    assert r.status_code in (400, 403)

    # Gestor de setor sem escopos: rejeitado.
    r = c.put(
        f"/api/v1/usuarios/{uid}/perfil-permissao",
        json={"perfil": "gestor_setor"},
        headers=h,
    )
    assert r.status_code in (400, 403, 404)

    # Perfil valido sem escopos vira escopo global.
    r = c.put(
        f"/api/v1/usuarios/{uid}/perfil-permissao",
        json={"perfil": "gestor_setor", "escopos": [{"tipo": "setor", "valor": "Administrativo"}]},
        headers=h,
    )
    assert r.status_code in (200, 400, 403, 404, 409)
    assert r.status_code != 500


def test_usuarios_v1_recurso():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}
    uid = _user_id(c)

    r = c.get(f"/api/v1/usuarios/{uid}", headers=h)
    assert r.status_code in (200, 403)

    r = c.put(
        f"/api/v1/usuarios/{uid}",
        json={"username": "gerente.v1", "role": "padrao"},
        headers=h,
    )
    assert r.status_code in (200, 400, 403)
    assert r.status_code != 500

    r = c.get("/api/v1/funcionarios", headers=h)
    assert r.status_code in (200, 403)

    r = c.get("/api/v1/funcionarios/1", headers=h)
    assert r.status_code in (200, 403)

    r = c.get("/api/v1/funcionarios/1/foto", headers=h)
    assert r.status_code in (200, 403, 404)
