"""Cobertura das lacunas v16/v17 de rotas/auth_rotas.py.

Cenários sintéticos: lockout de login por falhas, integridade de usuário
tamperada via SQL (sem passar por nenhum endpoint de edição), sessão de
portaria via session_transaction, falha injetada no repositório de sessões
(modelo de sessão/integração sintética) e catálogo de permissões. Nenhuma
conta operacional é usada; o banco é temporário e de cada teste.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")

ADMIN_USER, ADMIN_PASS = "admin", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"]


def _app():
    from app import create_app
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "auth-cob.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _csrf(c):
    """Token CSRF da sessão corrente (vazio apenas se nenhuma página o exibe).

    Logado, /login redireciona; /funcionarios e /conta/seguranca exibem o form.
    """
    for path in ("/login", "/funcionarios", "/conta/seguranca"):
        body = c.get(path).get_data(as_text=True)
        m = re.search(r'csrf_token" value="([^"]+)"', body)
        if m:
            return m.group(1)
    return ""


def _login(c):
    csrf = _csrf(c)
    return c.post(
        "/login",
        data={"username": ADMIN_USER, "password": ADMIN_PASS, "csrf_token": csrf},
    )


def _criar_padrao_permissions_manage(username="gestor.perm", password=os.environ["FOLHA_PONTO_SENHA_TESTE"]):
    from modelos.usuarios_model import add_usuario, grant_permission

    uid = add_usuario(username, password, "padrao")
    grant_permission(username, "permissions.manage")
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with get_conn() as conn:
        sign_user(conn, int(uid) if isinstance(uid, int) else uid)
        conn.commit()
    return uid


def _sessao_padrao_permissions_manage(c, username="gestor.perm", password=os.environ["FOLHA_PONTO_SENHA_TESTE"]):
    uid = _criar_padrao_permissions_manage(username, password)
    csrf = _csrf(c)
    c.post("/login", data={"username": username, "password": password, "csrf_token": csrf})
    with c.session_transaction() as sess:
        assert sess.get("logged_in"), "sessão do gestor de permissões não iniciou"
    return uid


def _id_de(username):
    from modelos.usuarios_model import get_usuario_by_id  # noqa
    from nucleo.database import get_conn

    with get_conn() as conn:
        row = conn.execute("SELECT id FROM usuarios WHERE username=?", (username,)).fetchone()
    return int(row[0])


# ---------------------------------------------------------------------------
# init_auth_routes: produção exige rate limit persistente
# ---------------------------------------------------------------------------

def test_producao_exige_rate_limit_persistente(monkeypatch):
    import flask

    from rotas.auth_rotas import init_auth_routes

    monkeypatch.setenv("FLASK_ENV", "production")
    monkeypatch.setenv("FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT", "")
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("RATELIMIT_STORAGE_URI", raising=False)
    with __import__("pytest").raises(RuntimeError, match="rate limit"):
        init_auth_routes(flask.Flask("ratelimit-cob"))


# ---------------------------------------------------------------------------
# Login web: falhas, integridade e sessão persistente
# ---------------------------------------------------------------------------

def test_login_senha_incorreta_retorna_erro():
    app = _app()
    c = app.test_client()
    csrf = _csrf(c)
    r = c.post("/login", data={"username": ADMIN_USER, "password": "SenhaErrada1", "csrf_token": csrf})
    assert r.status_code == 200
    assert "senha" in r.get_data(as_text=True).lower()


def test_login_bloqueado_apos_falhas_repetidas():
    app = _app()
    c = app.test_client()
    csrf = _csrf(c)
    body = {"username": ADMIN_USER, "password": "SenhaErrada1", "csrf_token": csrf}
    for _ in range(5):
        c.post("/login", data=body)
    # Após o limite de falhas a senha correta também é recusada.
    r = c.post("/login", data={"username": ADMIN_USER, "password": ADMIN_PASS, "csrf_token": csrf})
    assert r.status_code == 200
    with c.session_transaction() as sess:
        assert not sess.get("logged_in")


def test_login_conta_bloqueada_por_integridade():
    app = _app()
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET password='invalid-hash' WHERE username='admin'")
        conn.commit()
    c = app.test_client()
    csrf = _csrf(c)
    r = c.post("/login", data={"username": ADMIN_USER, "password": ADMIN_PASS, "csrf_token": csrf})
    assert r.status_code == 200
    assert "integridade" in r.get_data(as_text=True).lower()
    with c.session_transaction() as sess:
        assert not sess.get("logged_in")


def test_login_grava_last_activity_em_utc():
    """Regressao: o login grava last_activity em UTC (sufixo Z), nao hora local ingenua.

    O codigo antigo usava datetime.now().isoformat() (sem fuso); parse_stored_datetime
    trata timestamp sem fuso como Sao Paulo, deslocando a 1a checagem de inatividade
    num servidor fora desse fuso. Agora deve usar utc_now_iso().
    """
    from nucleo.time_utils import parse_stored_datetime, utc_now

    app = _app()
    c = app.test_client()
    _login(c)
    with c.session_transaction() as sess:
        assert sess.get("logged_in")
        raw = sess.get("last_activity")
    assert isinstance(raw, str) and raw.endswith("Z"), raw
    gravado = parse_stored_datetime(raw)
    assert abs((utc_now() - gravado).total_seconds()) < 120


def test_logout_com_falha_no_repositorio_sessoes_redireciona():
    from unittest import mock

    app = _app()
    c = app.test_client()
    _login(c)
    with mock.patch("modelos.sessoes_model.revoke_session", side_effect=RuntimeError("falha sintetica")):
        r = c.post("/logout", data={"csrf_token": _csrf(c)})
    assert r.status_code in (302, 303)
    with c.session_transaction() as sess:
        assert not sess.get("logged_in")


# ---------------------------------------------------------------------------
# API login: bloqueio, integridade, erro de sessão e refresh
# ---------------------------------------------------------------------------

def test_api_login_bloqueado_apos_falhas():
    app = _app()
    c = app.test_client()
    for _ in range(5):
        c.post("/api/v1/auth/login",
               json={"username": ADMIN_USER, "password": "SenhaErrada1"})
    r = c.post("/api/v1/auth/login",
               json={"username": ADMIN_USER, "password": ADMIN_PASS})
    assert r.status_code == 401


def test_api_login_integridade_invalida_403():
    app = _app()
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET password='invalid-hash' WHERE username='admin'")
        conn.commit()
    c = app.test_client()
    r = c.post("/api/v1/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASS})
    assert r.status_code == 403


def test_api_login_falha_ao_criar_sessao_500():
    from unittest import mock

    app = _app()
    c = app.test_client()
    with mock.patch("modelos.sessoes_model.create_session",
                    side_effect=RuntimeError("falha sintetica do repositorio")):
        r = c.post("/api/v1/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASS})
    assert r.status_code == 500


def test_api_refresh_falha_banco_500():
    from unittest import mock

    app = _app()
    c = app.test_client()
    with mock.patch("modelos.sessoes_model.rotate_refresh_token",
                    side_effect=RuntimeError("falha sintetica de banco")):
        r = c.post("/api/v1/auth/refresh", json={"refresh_token": "token-qualquer"})
    assert r.status_code == 500


def test_api_logout_com_bearer_revoga_sessao():
    app = _app()
    c = app.test_client()
    r = c.post("/api/v1/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASS})
    access = (r.get_json(silent=True) or {}).get("data", {}).get("access_token")
    assert access
    r = c.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {access}"}, json={})
    assert r.status_code == 200
    corpo = r.get_json(silent=True) or {}
    assert corpo.get("data", corpo).get("revoked") is True


def test_api_logout_refresh_invalido_mantem_cookie():
    from unittest import mock

    app = _app()
    c = app.test_client()
    _login(c)
    with mock.patch("nucleo.database.get_conn", side_effect=RuntimeError("falha sintetica")):
        r = c.post("/api/v1/auth/logout", json={"refresh_token": "refresh-desconhecido"})
    assert r.status_code == 200


# ---------------------------------------------------------------------------
# Sessões v1: exclusão de todas as sessões encerra a sessão atual
# ---------------------------------------------------------------------------

def test_excluir_todas_sessoes_encerra_sessao_atual():
    app = _app()
    c = app.test_client()
    _login(c)
    r = c.delete("/api/v1/sessoes?escopo=todas", headers={"X-CSRFToken": _csrf(c)})
    assert r.status_code == 200
    data = (r.get_json(silent=True) or {}).get("data", {})
    assert data.get("escopo") == "todas"
    assert data.get("logout") is True
    assert data.get("revogadas", 0) >= 1
    with c.session_transaction() as sess:
        assert not sess.get("logged_in")


def test_excluir_outras_sessoes_preserva_atual():
    app = _app()
    c = app.test_client()
    _login(c)
    r = c.delete("/api/v1/sessoes?escopo=outras", headers={"X-CSRFToken": _csrf(c)})
    assert r.status_code == 200
    with c.session_transaction() as sess:
        assert sess.get("logged_in")


# ---------------------------------------------------------------------------
# Páginas: portal redireciona; sem permissão → acesso negado
# ---------------------------------------------------------------------------

def test_usuarios_sem_permissao_nega_acesso():
    app = _app()
    c = app.test_client()
    from modelos.usuarios_model import add_usuario

    add_usuario("gestor.semperm", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    from modelos.usuarios_model import grant_permission
    grant_permission("gestor.semperm", "ponto.view")
    csrf = _csrf(c)
    c.post("/login", data={"username": "gestor.semperm", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": csrf})
    r = c.get("/usuarios")
    assert r.status_code in (401, 403)


def test_conta_seguranca_renderiza():
    app = _app()
    c = app.test_client()
    _login(c)
    assert c.get("/conta/seguranca").status_code == 200


def test_usuarios_list_sem_permissao_nega_acesso():
    app = _app()
    c = app.test_client()
    from modelos.usuarios_model import add_usuario

    add_usuario("gestor.lista", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    from modelos.usuarios_model import grant_permission
    grant_permission("gestor.lista", "ponto.view")
    csrf = _csrf(c)
    c.post("/login", data={"username": "gestor.lista", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": csrf})
    assert c.get("/api/usuarios_list").status_code in (401, 403)


# ---------------------------------------------------------------------------
# Conta v1: troca de senha
# ---------------------------------------------------------------------------

def test_conta_senha_sucesso_altera_e_encerra_outras_sessoes():
    app = _app()
    c = app.test_client()
    _login(c)
    r = c.put("/api/v1/conta/senha",
              json={"senha_atual": ADMIN_PASS, "nova_senha": os.environ["FOLHA_PONTO_SENHA_NOVA_TESTE"]},
              headers={"X-CSRFToken": _csrf(c)})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    data = (r.get_json(silent=True) or {}).get("data", {})
    assert data.get("changed") is True
    with c.session_transaction() as sess:
        assert sess.get("must_change_password") is False


def test_conta_senha_atual_incorreta_400():
    app = _app()
    c = app.test_client()
    _login(c)
    r = c.put("/api/v1/conta/senha",
              json={"senha_atual": "SenhaErrada1", "nova_senha": os.environ["FOLHA_PONTO_SENHA_NOVA_TESTE"]},
              headers={"X-CSRFToken": _csrf(c)})
    assert r.status_code == 400


def test_conta_senha_fraca_400():
    app = _app()
    c = app.test_client()
    _login(c)
    r = c.put("/api/v1/conta/senha",
              json={"senha_atual": ADMIN_PASS, "nova_senha": "123"},
              headers={"X-CSRFToken": _csrf(c)})
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# Usuários: criação, atualização, remoção e proteção de privilégios
# ---------------------------------------------------------------------------

def test_usuarios_post_sem_permissao_nega_acesso():
    app = _app()
    c = app.test_client()
    from modelos.usuarios_model import add_usuario

    add_usuario("gestor.criar", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    csrf = _csrf(c)
    c.post("/login", data={"username": "gestor.criar", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": csrf})
    assert c.post("/api/usuarios", headers={"X-CSRFToken": _csrf(c)}, json={"username": "x.y", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"]}).status_code in (401, 403)


def test_usuarios_post_elevacao_admin_negada():
    app = _app()
    c = app.test_client()
    _sessao_padrao_permissions_manage(c)
    r = c.post("/api/usuarios", headers={"X-CSRFToken": _csrf(c)},
               json={"username": "eleito.admin", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "admin"})
    assert r.status_code == 403


def test_usuarios_post_duplicado_400():
    app = _app()
    c = app.test_client()
    _login(c)
    r1 = c.post("/api/usuarios", headers={"X-CSRFToken": _csrf(c)}, json={"username": "dup.user", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"]})
    assert r1.status_code == 200
    r2 = c.post("/api/usuarios", headers={"X-CSRFToken": _csrf(c)}, json={"username": "dup.user", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"]})
    assert r2.status_code == 400


def test_usuarios_put_inexistente_404():
    app = _app()
    c = app.test_client()
    _login(c)
    assert c.put("/api/usuarios", headers={"X-CSRFToken": _csrf(c)}, json={"id": 99999, "username": "x", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"]}).status_code == 404


def test_usuarios_put_elevacao_admin_negada():
    app = _app()
    c = app.test_client()
    _sessao_padrao_permissions_manage(c)
    from modelos.usuarios_model import add_usuario

    add_usuario("alvo.padrao", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    uid = _id_de("alvo.padrao")
    r = c.put("/api/usuarios", headers={"X-CSRFToken": _csrf(c)},
              json={"id": uid, "username": "alvo.padrao", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "admin"})
    assert r.status_code == 403


def test_usuarios_put_senha_fraca_400():
    app = _app()
    c = app.test_client()
    _login(c)
    from modelos.usuarios_model import add_usuario

    add_usuario("alvo.fraco", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    uid = _id_de("alvo.fraco")
    r = c.put("/api/usuarios", headers={"X-CSRFToken": _csrf(c)},
              json={"id": uid, "username": "alvo.fraco", "password": "123", "role": "padrao"})
    assert r.status_code == 400


def test_usuarios_put_integridade_invalida_409():
    app = _app()
    c = app.test_client()
    _login(c)
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn

    add_usuario("alvo.integ", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    uid = _id_de("alvo.integ")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET password='invalid-hash' WHERE id=?", (uid,))
        conn.commit()
    r = c.put("/api/usuarios", headers={"X-CSRFToken": _csrf(c)},
              json={"id": uid, "username": "alvo.integ", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"})
    assert r.status_code == 409


def test_usuarios_put_username_duplicado_400():
    app = _app()
    c = app.test_client()
    _login(c)
    from modelos.usuarios_model import add_usuario

    add_usuario("alvo.dup1", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    add_usuario("alvo.dup2", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    uid = _id_de("alvo.dup2")
    r = c.put("/api/usuarios", headers={"X-CSRFToken": _csrf(c)},
              json={"id": uid, "username": "alvo.dup1", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"})
    assert r.status_code == 400


def test_usuarios_delete_sem_permissao_nega_acesso():
    app = _app()
    c = app.test_client()
    from modelos.usuarios_model import add_usuario

    add_usuario("gestor.del", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    csrf = _csrf(c)
    c.post("/login", data={"username": "gestor.del", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": csrf})
    assert c.delete("/api/usuarios", headers={"X-CSRFToken": _csrf(c)}, json={"id": 1}).status_code in (401, 403)


def test_usuarios_delete_admin_protegido():
    app = _app()
    c = app.test_client()
    _sessao_padrao_permissions_manage(c)
    r = c.delete("/api/usuarios", headers={"X-CSRFToken": _csrf(c)}, json={"id": _id_de("admin")})
    assert r.status_code == 403


def test_permissoes_catalogo_sem_permissao_nega_acesso():
    app = _app()
    c = app.test_client()
    from modelos.usuarios_model import add_usuario

    add_usuario("gestor.cat1", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    from modelos.usuarios_model import grant_permission
    grant_permission("gestor.cat1", "ponto.view")
    csrf = _csrf(c)
    c.post("/login", data={"username": "gestor.cat1", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": csrf})
    assert c.get("/api/permissoes/catalogo").status_code in (401, 403)
    assert c.get("/api/perfis-permissao/catalogo").status_code in (401, 403)


# ---------------------------------------------------------------------------
# Permissões por usuário: leitura, escrita, recusa e perfil
# ---------------------------------------------------------------------------

def test_usuario_permissions_404():
    app = _app()
    c = app.test_client()
    _login(c)
    assert c.get("/api/usuarios/99999/permissions").status_code == 404


def test_usuario_permissions_invalidas_400():
    app = _app()
    c = app.test_client()
    _login(c)
    from modelos.usuarios_model import add_usuario

    add_usuario("alvo.perms", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    uid = _id_de("alvo.perms")
    r = c.put(f"/api/usuarios/{uid}/permissions", headers={"X-CSRFToken": _csrf(c)}, json={"permissions": ["permissao.inexistente"]})
    assert r.status_code == 400


def test_usuario_permissions_alvo_admin_negada():
    app = _app()
    c = app.test_client()
    _sessao_padrao_permissions_manage(c)
    from modelos.usuarios_model import add_usuario

    add_usuario("ops.admin", os.environ["FOLHA_PONTO_SENHA_TESTE"], "admin")
    target = _id_de("ops.admin")
    assert target
    r = c.put(f"/api/usuarios/{target}/permissions", headers={"X-CSRFToken": _csrf(c)}, json={"permissions": []})
    assert r.status_code == 403


def test_usuario_permissions_nao_delegaveis_negada():
    app = _app()
    c = app.test_client()
    _sessao_padrao_permissions_manage(c)
    from modelos.usuarios_model import add_usuario

    add_usuario("alvo.delegate", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    uid = _id_de("alvo.delegate")
    r = c.put(f"/api/usuarios/{uid}/permissions", headers={"X-CSRFToken": _csrf(c)},
              json={"permissions": ["permissions.manage"]})
    assert r.status_code == 403


def test_usuario_permissions_integridade_invalida_409():
    app = _app()
    c = app.test_client()
    _login(c)
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn

    add_usuario("alvo.perminteg", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    uid = _id_de("alvo.perminteg")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET password='invalid-hash' WHERE id=?", (uid,))
        conn.commit()
    r = c.put(f"/api/usuarios/{uid}/permissions", headers={"X-CSRFToken": _csrf(c)}, json={"permissions": ["ponto.view"]})
    assert r.status_code == 409


def test_usuario_permissions_self_updated_in_session():
    app = _app()
    c = app.test_client()
    from modelos.usuarios_model import add_usuario

    add_usuario("ops.admin", os.environ["FOLHA_PONTO_SENHA_TESTE"], "admin")
    from modelos.usuarios_model import grant_permission

    grant_permission("ops.admin", "permissions.manage")
    csrf = _csrf(c)
    c.post("/login", data={"username": "ops.admin", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": csrf})
    uid = _id_de("ops.admin")
    r = c.put(f"/api/usuarios/{uid}/permissions", headers={"X-CSRFToken": _csrf(c)},
              json={"permissions": ["ponto.view", "logs.view"]})
    assert r.status_code == 200
    with c.session_transaction() as sess:
        assert sess.get("permissions") == ["logs.view", "ponto.view"]


def test_usuario_profile_sem_permissao_nega_acesso():
    app = _app()
    c = app.test_client()
    from modelos.usuarios_model import add_usuario

    add_usuario("gestor.prof", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    from modelos.usuarios_model import grant_permission
    grant_permission("gestor.prof", "ponto.view")
    csrf = _csrf(c)
    c.post("/login", data={"username": "gestor.prof", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": csrf})
    assert c.put("/api/usuarios/1/permission-profile", headers={"X-CSRFToken": _csrf(c)},
                 json={"profile_key": "operador"}).status_code in (401, 403)


def test_usuario_profile_404():
    app = _app()
    c = app.test_client()
    _login(c)
    assert c.put("/api/usuarios/99999/permission-profile", headers={"X-CSRFToken": _csrf(c)},
                 json={"profile_key": "operador"}).status_code == 404


def test_usuario_profile_perfil_invalido_400():
    app = _app()
    c = app.test_client()
    _login(c)
    from modelos.usuarios_model import add_usuario

    add_usuario("alvo.profinv", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    uid = _id_de("alvo.profinv")
    r = c.put(f"/api/usuarios/{uid}/permission-profile", headers={"X-CSRFToken": _csrf(c)},
              json={"profile_key": "perfil-inexistente"})
    assert r.status_code == 400


def test_usuario_profile_alvo_admin_negada():
    app = _app()
    c = app.test_client()
    _sessao_padrao_permissions_manage(c)
    from modelos.usuarios_model import add_usuario

    add_usuario("ops.admin", os.environ["FOLHA_PONTO_SENHA_TESTE"], "admin")
    target = _id_de("ops.admin")
    assert target
    r = c.put(f"/api/usuarios/{target}/permission-profile", headers={"X-CSRFToken": _csrf(c)},
              json={"profile_key": "auditoria"})
    assert r.status_code == 403


def test_usuario_profile_nao_delegable_negada():
    app = _app()
    c = app.test_client()
    _sessao_padrao_permissions_manage(c)
    from modelos.usuarios_model import add_usuario

    add_usuario("alvo.profdeleg", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    uid = _id_de("alvo.profdeleg")
    r = c.put(f"/api/usuarios/{uid}/permission-profile", headers={"X-CSRFToken": _csrf(c)},
              json={"profile_key": "administrador_geral"})
    assert r.status_code == 403


def test_usuario_profile_integridade_invalida_409():
    app = _app()
    c = app.test_client()
    _login(c)
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn

    add_usuario("alvo.profint", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    uid = _id_de("alvo.profint")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET password='invalid-hash' WHERE id=?", (uid,))
        conn.commit()
    r = c.put(f"/api/usuarios/{uid}/permission-profile", headers={"X-CSRFToken": _csrf(c)},
              json={"profile_key": "auditoria"})
    assert r.status_code == 409


def test_usuario_profile_self_updated_in_session():
    app = _app()
    c = app.test_client()
    from modelos.usuarios_model import add_usuario

    add_usuario("ops.admin", os.environ["FOLHA_PONTO_SENHA_TESTE"], "admin")
    from modelos.usuarios_model import grant_permission

    grant_permission("ops.admin", "permissions.manage")
    csrf = _csrf(c)
    c.post("/login", data={"username": "ops.admin", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": csrf})
    uid = _id_de("ops.admin")
    r = c.put(f"/api/usuarios/{uid}/permission-profile", headers={"X-CSRFToken": _csrf(c)},
              json={"profile_key": "auditoria"})
    assert r.status_code == 200
    with c.session_transaction() as sess:
        assert sess.get("permissions") == ["logs.export", "logs.stats", "logs.view", "system.metrics"]

# ---------------------------------------------------------------------------
# Sessões: cookie + Bearer + exclusão via v1
# ---------------------------------------------------------------------------

def test_api_logout_cookie_com_csrf_valido_revoga_sid():
    app = _app()
    c = app.test_client()
    _login(c)
    csrf = _csrf(c)
    r = c.post("/api/v1/auth/logout", json={"csrf_token": csrf})
    assert r.status_code == 200
    data = (r.get_json(silent=True) or {}).get("data", {})
    assert data.get("revoked") is True
    # A sessão por cookie foi revogada.
    r = c.get("/conta/sessoes")
    assert r.status_code in (302, 303)


def test_api_logout_cookie_com_csrf_invalido_preserva_sid():
    app = _app()
    c = app.test_client()
    _login(c)
    _csrf(c)
    with c.session_transaction() as sess:
        sid = sess.get("sid")
    r = c.post("/api/v1/auth/logout", json={"csrf_token": "token-claramente-invalido"})
    assert r.status_code == 200
    data = (r.get_json(silent=True) or {}).get("data", {})
    assert data.get("revoked") is False
    # SID permanece ativo no banco: logout só revoga cookie com CSRF válido.
    from modelos.sessoes_model import list_active_sessions

    ativas = list_active_sessions(ADMIN_USER, current_token=sid)
    assert any(item.get("atual") for item in ativas)


def test_api_sessoes_list():
    app = _app()
    c = app.test_client()
    _login(c)
    r = c.get("/api/sessoes")
    assert r.status_code == 200
    corpo = r.get_json(silent=True) or {}
    assert isinstance(corpo.get("sessoes"), list)
    assert len(corpo["sessoes"]) >= 1
    assert any(item.get("atual") for item in corpo["sessoes"])


def test_api_sessoes_revogar_ok_e_404():
    app = _app()
    c = app.test_client()
    _login(c)
    r = c.post("/api/v1/auth/login",
               json={"username": ADMIN_USER, "password": ADMIN_PASS, "client_name": "cob-revoke"})
    data = (r.get_json(silent=True) or {}).get("data", {})
    sid = data.get("session_id")
    assert sid, f"session_id ausente: {data}"
    r = c.post(f"/api/sessoes/{sid}/revogar", headers={"X-CSRFToken": _csrf(c)})
    assert r.status_code == 200
    assert r.get_json(silent=True).get("ok") is True
    r = c.post(f"/api/sessoes/{sid}/revogar", headers={"X-CSRFToken": _csrf(c)})
    assert r.status_code == 404


def test_api_sessoes_revogar_outras():
    app = _app()
    c = app.test_client()
    _login(c)
    r = c.post("/api/v1/auth/login",
               json={"username": ADMIN_USER, "password": ADMIN_PASS, "client_name": "cob-outras"})
    assert r.status_code == 200
    r = c.post("/api/sessoes/revogar-outras", headers={"X-CSRFToken": _csrf(c)})
    assert r.status_code == 200
    assert r.get_json(silent=True).get("revogadas", 0) >= 1


def test_api_sessoes_revogar_todas():
    app = _app()
    c = app.test_client()
    _login(c)
    c.post("/api/v1/auth/login",
           json={"username": ADMIN_USER, "password": ADMIN_PASS, "client_name": "cob-todas"})
    r = c.post("/api/sessoes/revogar-todas", headers={"X-CSRFToken": _csrf(c)})
    assert r.status_code == 200
    assert r.get_json(silent=True).get("logout") is True
    r = c.get("/conta/sessoes")
    assert r.status_code in (302, 303)


# ---------------------------------------------------------------------------
# Portal real: redirecionamento das páginas administrativas
# ---------------------------------------------------------------------------

def _app_portal():
    import tempfile

    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "portal-cob.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario("Portal Funcionario", "11144477735", "", "", "Analista", 50,
                          "2026-01-01", "Ativo", tipo_pagamento="mensal")
    add_usuario("portal.func", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        aid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, aid)
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='portal.func'")
        pid = int(conn.execute("SELECT id FROM usuarios WHERE username='portal.func'").fetchone()[0])
        sign_user(conn, pid)
        conn.commit()
    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    return app, fid


def _login_portal(c):
    r = c.get("/login")
    m = re.search(r'csrf_token" value="([^"]+)"', r.get_data(as_text=True))
    csrf = m.group(1) if m else ""
    r = c.post("/login",
               data={"username": "portal.func", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": csrf})
    return r


def test_usuarios_como_portal_employee_redireciona_login_real():
    app, fid = _app_portal()
    c = app.test_client()
    _login_portal(c)
    r = c.get("/usuarios")
    assert r.status_code in (302, 303)


def test_conta_sessoes_como_portal_employee_redireciona_login_real():
    app, fid = _app_portal()
    c = app.test_client()
    _login_portal(c)
    r = c.get("/conta/sessoes")
    assert r.status_code in (302, 303)


# ---------------------------------------------------------------------------
# Guards de permissões: 403 reais (usuário com ponto.view mas sem manage)
# ---------------------------------------------------------------------------

def _criar_padrao_ponto_view(username):
    from modelos.usuarios_model import add_usuario, grant_permission

    add_usuario(username, os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    grant_permission(username, "ponto.view")


def _login_como(c, username, password=os.environ["FOLHA_PONTO_SENHA_TESTE"]):
    csrf = _csrf(c)
    r = c.post("/login",
               data={"username": username, "password": password, "csrf_token": csrf})
    return r


def test_usuarios_post_sem_manage_403():
    app = _app()
    c = app.test_client()
    _criar_padrao_ponto_view("gestor.post403")
    _login_como(c, "gestor.post403")
    r = c.post("/api/usuarios", headers={"X-CSRFToken": _csrf(c)},
               json={"username": "x.y", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"]})
    assert r.status_code == 403


def test_usuarios_post_senha_fraca_400():
    app = _app()
    c = app.test_client()
    _login(c)
    r = c.post("/api/usuarios", headers={"X-CSRFToken": _csrf(c)},
               json={"username": "weak.user", "password": "123"})
    assert r.status_code == 400


def test_usuarios_put_sem_manage_403():
    app = _app()
    c = app.test_client()
    _criar_padrao_ponto_view("gestor.put403")
    _login_como(c, "gestor.put403")
    r = c.put("/api/usuarios", headers={"X-CSRFToken": _csrf(c)},
              json={"id": _id_de("admin"), "username": "admin", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"]})
    assert r.status_code == 403


def test_usuarios_delete_sem_manage_403():
    app = _app()
    c = app.test_client()
    _criar_padrao_ponto_view("gestor.del403")
    _login_como(c, "gestor.del403")
    r = c.delete("/api/usuarios", headers={"X-CSRFToken": _csrf(c)},
                 json={"id": _id_de("admin")})
    assert r.status_code == 403


def test_usuarios_delete_inexistente_404():
    app = _app()
    c = app.test_client()
    _login(c)
    r = c.delete("/api/usuarios", headers={"X-CSRFToken": _csrf(c)},
                 json={"id": 99999})
    assert r.status_code == 404


def test_usuario_permissions_sem_manage_403():
    app = _app()
    c = app.test_client()
    _criar_padrao_ponto_view("gestor.perm403")
    _login_como(c, "gestor.perm403")
    uid = _id_de("admin")
    r = c.put(f"/api/usuarios/{uid}/permissions", headers={"X-CSRFToken": _csrf(c)},
              json={"permissions": []})
    assert r.status_code == 403


def test_usuario_permissions_alvo_reservado_admin_400():
    app = _app()
    c = app.test_client()
    _login(c)
    uid = _id_de("admin")
    r = c.put(f"/api/usuarios/{uid}/permissions", headers={"X-CSRFToken": _csrf(c)},
              json={"permissions": []})
    assert r.status_code == 400


def test_usuario_permission_profile_alvo_reservado_admin_400():
    app = _app()
    c = app.test_client()
    _login(c)
    uid = _id_de("admin")
    r = c.put(f"/api/usuarios/{uid}/permission-profile", headers={"X-CSRFToken": _csrf(c)},
              json={"profile_key": "auditoria"})
    assert r.status_code == 400


def test_usuarios_post_sem_permissao_com_ponto_view_403():
    app = _app()
    c = app.test_client()
    _criar_padrao_ponto_view("gestor.post403b")
    _login_como(c, "gestor.post403b")
    r = c.post("/api/usuarios", headers={"X-CSRFToken": _csrf(c)},
               json={"username": "x.y", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"]})
    assert r.status_code == 403
