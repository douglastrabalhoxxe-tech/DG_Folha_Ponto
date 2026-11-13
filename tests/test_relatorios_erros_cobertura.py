"""Cobertura das ramificações de erro em rotas/relatorios_rotas.py."""

import os
import re
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _novo_app():
    from nucleo.database import set_db_path_for_testing, init_db
    from app import create_app

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _funcionario(app, nome="Ana Erros"):
    from modelos.funcionarios_model import add_funcionario

    with app.app_context():
        return add_funcionario(
            nome, "11144477735", "", "", "Analista", 50,
            "2026-01-01", "Ativo", tipo_pagamento="hora", assinatura_digital_ativa=1,
        )


def _admin_web():
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    app = _novo_app()
    fid = _funcionario(app)
    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": m.group(1)})
    page = c.get("/relatorios").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    headers = {"X-CSRFToken": m.group(1)} if m else {}
    return app, fid, c, headers


def _portal_web(app, fid):
    from nucleo.database import get_conn
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("rel.portal", "SenhaForte1", "padrao", fid)
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='rel.portal'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        grant_permission("rel.portal", "portal.ponto.register")
    c = app.test_client()
    page = c.get("/app/funcionario/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/app/funcionario/login",
        data={"username": "rel.portal", "password": "SenhaForte1", "csrf_token": m.group(1)},
    )
    page = c.get("/app/funcionario").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    token = m.group(1) if m else ""

    class _CsrfClient:
        def __init__(self, client, token):
            self._client = client
            self._h = {"X-CSRFToken": token}

        def __getattr__(self, name):
            return getattr(self._client, name)

        def _inject(self, kw):
            headers = dict(self._h)
            headers.update(kw.get("headers") or {})
            kw["headers"] = headers
            return kw

        def post(self, path, **kw):
            return self._client.post(path, **self._inject(kw))

        def put(self, path, **kw):
            return self._client.put(path, **self._inject(kw))

        def patch(self, path, **kw):
            return self._client.patch(path, **self._inject(kw))

        def delete(self, path, **kw):
            return self._client.delete(path, **self._inject(kw))

    return _CsrfClient(c, token)


def _padrao_analytics_web():
    from nucleo.database import get_conn
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.security_integrity import sign_user

    app = _novo_app()
    fid = _funcionario(app)
    with app.app_context():
        add_usuario("rel.user", "SenhaForte1", "padrao")
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='rel.user'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        grant_permission("rel.user", "analytics.view")
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": "rel.user", "password": "SenhaForte1", "csrf_token": m.group(1)})
    page = c.get("/conta/seguranca").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    headers = {"X-CSRFToken": m.group(1)} if m else {}
    return app, fid, c, headers


def _sign_payload(foto="data:image/png;base64,AAAA", challenge="x"):
    return {
        "termo_aceito": True,
        "termo_versao": "v1",
        "foto_data_url": foto,
        "autenticacao_aparelho": {"type": "session_challenge", "challenge": challenge},
    }


# ------------------------------------------------------------
# api_relatorio_assinar — 404/erros
# ------------------------------------------------------------
def test_assinar_funcionario_inexistente(monkeypatch):
    import modelos.assinatura_model as assinatura_model
    import rotas.relatorios_rotas as modulo

    app = _novo_app()
    fid = _funcionario(app)
    c = _portal_web(app, fid)
    monkeypatch.setattr(modulo, "get_funcionario", lambda *a, **kw: None)
    today = date.today()
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}",
        json=_sign_payload(),
    )
    assert r.status_code == 404


def test_assinar_sem_liberar_403():
    app = _novo_app()
    fid = _funcionario(app)
    c = _portal_web(app, fid)
    today = date.today()
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}",
        json=_sign_payload(),
    )
    assert r.status_code == 403


def test_challenge_funcionario_inexistente(monkeypatch):
    import rotas.relatorios_rotas as modulo

    app = _novo_app()
    fid = _funcionario(app)
    c = _portal_web(app, fid)
    monkeypatch.setattr(modulo, "get_funcionario", lambda *a, **kw: None)
    today = date.today()
    r = c.get(f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}/challenge")
    assert r.status_code == 404


def test_assinar_signature_photo_error_503(monkeypatch):
    import rotas.relatorios_rotas as modulo
    from nucleo.signature_photo_crypto import SignaturePhotoError

    app = _novo_app()
    fid = _funcionario(app)
    c = _portal_web(app, fid)
    today = date.today()

    monkeypatch.setattr(modulo, "fechamento_aceite_liberado", lambda *a, **k: True)
    def _assinar(*a, **kw):
        raise SignaturePhotoError("storage off")

    monkeypatch.setattr(modulo, "assinar_espelho", _assinar)
    r = c.get(f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}/challenge")
    desafio = r.get_json()["challenge"]
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}",
        json=_sign_payload(challenge=desafio),
    )
    assert r.status_code == 503


def test_assinar_value_error_auditoria_falha(monkeypatch):
    import rotas.relatorios_rotas as modulo

    app = _novo_app()
    fid = _funcionario(app)
    c = _portal_web(app, fid)
    today = date.today()

    monkeypatch.setattr(modulo, "fechamento_aceite_liberado", lambda *a, **k: True)
    def _assinar(*a, **kw):
        raise ValueError("assinatura invalida")

    monkeypatch.setattr(modulo, "assinar_espelho", _assinar)

    import modelos.assinatura_model as assinatura_model

    def _log(*a, **kw):
        raise RuntimeError("auditoria fora do ar")

    monkeypatch.setattr(assinatura_model, "registrar_log_aceite_espelho", _log)
    r = c.get(f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}/challenge")
    desafio = r.get_json()["challenge"]
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}",
        json=_sign_payload(challenge=desafio),
    )
    assert r.status_code == 400


# ------------------------------------------------------------
# aceites_eletronicos page + API
# ------------------------------------------------------------
def test_aceites_eletronicos_page_acesso_negado():
    app, fid, c, _ = _padrao_analytics_web()
    r = c.get("/aceites-eletronicos")
    assert r.status_code == 403


def test_aceites_eletronicos_page_admin_200():
    app, fid, c, _ = _admin_web()
    r = c.get("/aceites-eletronicos")
    assert r.status_code == 200


def test_aceites_eletronicos_page_periodo_invalido():
    app, fid, c, _ = _admin_web()
    r = c.get("/aceites-eletronicos?mes=99&ano=2026")
    assert r.status_code == 200


def test_aceites_eletronicos_api_acesso_negado():
    app, fid, c, _ = _padrao_analytics_web()
    r = c.get("/api/relatorio/aceites-eletronicos")
    assert r.status_code == 403


def test_aceites_eletronicos_api_periodo_invalido():
    app, fid, c, _ = _admin_web()
    r = c.get("/api/relatorio/aceites-eletronicos?mes=13&ano=2026")
    assert r.status_code == 400


def test_aceites_eletronicos_api_admin_200():
    app, fid, c, _ = _admin_web()
    r = c.get("/api/relatorio/aceites-eletronicos")
    assert r.status_code == 200


# ------------------------------------------------------------
# foto assinatura
# ------------------------------------------------------------
def test_foto_assinatura_nao_encontrada(monkeypatch):
    app, fid, c, _ = _admin_web()
    monkeypatch.setattr("rotas.relatorios_rotas.get_assinatura_foto_record", lambda fid, mes, ano: None)
    r = c.get(f"/api/relatorio/assinatura/{fid}/1/2026/foto")
    assert r.status_code == 404


def test_foto_assinatura_signature_photo_error_503(monkeypatch):
    from nucleo.signature_photo_crypto import SignaturePhotoError

    app, fid, c, _ = _admin_web()
    monkeypatch.setattr(
        "rotas.relatorios_rotas.get_assinatura_foto_record",
        lambda fid, mes, ano: {"id": 1, "funcionario_id": fid, "mes": mes, "ano": ano},
    )

    def _ler(*a, **kw):
        raise SignaturePhotoError("bad")

    monkeypatch.setattr("rotas.relatorios_rotas.ler_foto_assinatura", _ler)
    r = c.get(f"/api/relatorio/assinatura/{fid}/1/2026/foto")
    assert r.status_code == 503


def test_foto_assinatura_auditoria_recusa_503(monkeypatch):
    app, fid, c, _ = _admin_web()
    monkeypatch.setattr(
        "rotas.relatorios_rotas.get_assinatura_foto_record",
        lambda fid, mes, ano: {"id": 1, "funcionario_id": fid, "mes": mes, "ano": ano},
    )

    class _Photo:
        data = b"fake"
        mimetype = "image/png"

    monkeypatch.setattr("rotas.relatorios_rotas.ler_foto_assinatura", lambda *a, **k: _Photo())
    import modelos.auditoria_model as auditoria_model

    def _log_acao(*args, **kwargs):
        raise RuntimeError("auditoria fora do ar")

    monkeypatch.setattr(auditoria_model, "log_acao", _log_acao)
    r = c.get(f"/api/relatorio/assinatura/{fid}/1/2026/foto")
    assert r.status_code == 503


# ------------------------------------------------------------
# contestacoes
# ------------------------------------------------------------
def test_contestacoes_admin_200():
    app, fid, c, _ = _admin_web()
    r = c.get("/api/relatorio/contestacoes")
    assert r.status_code == 200


def test_contestacoes_tratar_value_error(monkeypatch):
    import rotas.relatorios_rotas as modulo

    app, fid, c, headers = _admin_web()
    monkeypatch.setattr(
        modulo,
        "tratar_contestacao",
        lambda *a, **kw: (_ for _ in ()).throw(ValueError("cid inexistente")),
    )
    r = c.post("/api/relatorio/contestacoes/999/tratar", json={"status": "resolvida"}, headers=headers)
    assert r.status_code == 400
