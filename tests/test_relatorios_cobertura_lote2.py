"""Cobertura das ramificações faltantes em rotas/relatorios_rotas.py — lote 2.

Foco: fluxos de aceite de espelho (challenge/assinatura), permissões
(access_denied), erros de armazenamento/auditoria de foto e pacotes RH.
Nenhum dado operacional é usado; tudo é sintético em diretórios temp.
"""

import os
import re
import sys
import tempfile
from datetime import datetime
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _novo_app(env=None):
    if env:
        for key, value in env.items():
            os.environ[key] = value
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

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
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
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


def _padrao_web(app, permissions=()):
    """Usuário comum (não superadmin, role padrao) com permissões explícitas."""
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("rel.padrao", "SenhaForte1", "padrao")
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='rel.padrao'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        for perm in permissions:
            grant_permission("rel.padrao", perm)
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert m, "csrf token nao encontrado na pagina de login"
    c.post("/login", data={"username": "rel.padrao", "password": "SenhaForte1", "csrf_token": m.group(1)})
    token = None
    for url in ("/conta/seguranca", "/relatorios", "/trabalho"):
        page = c.get(url).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', page)
        if m:
            token = m.group(1)
            break
    assert token, "csrf token nao encontrado em nenhuma pagina autenticada"
    headers = {"X-CSRFToken": token}
    return c, headers


def _admin_client_same_app(app):
    """Cliente admin do MESMO app/base (o admin padrao ja existe)."""
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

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
    assert headers, "csrf token do admin nao encontrado na pagina /relatorios"
    return c, headers


def _admin_mes_corrente():
    hoje = datetime.now()
    return hoje.month, hoje.year

_MES, _ANO = _admin_mes_corrente()


def _aceite_liberado(monkeypatch):
    monkeypatch.setattr("rotas.relatorios_rotas.fechamento_aceite_liberado", lambda *a, **k: True)


def _challenge(c):
    r = c.get(f"/api/relatorio/assinatura/1/{_MES}/{_ANO}/challenge")
    return r


# ---------------- rota /relatorios com acesso de portal (linhas 281-283) ----------------

def test_relatorios_page_self_access_view(monkeypatch):
    """Chamada direta à view com sessão de funcionário (self-access), linha 281-283."""
    app = _novo_app()
    fid = _funcionario(app)
    from flask import session

    from modelos.sessoes_model import create_session
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("rel.portalview", "SenhaForte1", "padrao", fid)
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='rel.portalview'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        sid = create_session(
            "rel.portalview", funcionario_id=fid, ip="127.0.0.1",
            user_agent="teste-self-access", channel="web",
        )

    with app.test_request_context("/relatorios"):
        session.clear()
        session.update(
            {
                "logged_in": True,
                "username": "rel.portalview",
                "role": "padrao",
                "permissions": [],
                "funcionario_id": fid,
                "last_activity": datetime.now().isoformat(),
                "sid": sid,
            }
        )
        view = app.view_functions["relatorios"]
        result = view()
        # a view retorna o HTML renderizado (str); o importante é que execute
        # o ramo de self-access (linhas 281-283) sem erro
        assert isinstance(result, str) and len(result) > 100


# ---------------- fechamento guiado com periodo invalido (linhas 302-303) ----------------

def test_fechamento_guiado_periodo_invalido_400():
    app, fid, c, _ = _admin_web()
    r = c.get("/relatorios/fechamento?mes=13&ano=2026")
    assert r.status_code == 400


# ---------------- _ip_publico_observado sem proxy confiavel (linha 135) ----------------

def test_ip_publico_fallback_sem_proxy(monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_TRUSTED_PROXY_IPS", "")
    app = _novo_app()
    fid = _funcionario(app)
    monkeypatch.setattr("rotas.relatorios_rotas.fechamento_aceite_liberado", lambda *a, **k: True)
    c = _portal_web(app, fid)
    ch = _challenge(c).get_json()["challenge"]
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{_MES}/{_ANO}",
        json={
            "termo_aceito": True,
            "termo_versao": "v1",
            "foto_data_url": "data:image/png;base64,AAAA",
            "autenticacao_aparelho": {"type": "session_challenge", "challenge": ch},
            "dispositivo": {"modelo": "synth"},
        },
    )
    # assinatura falha por foto sintetica, mas _ip_publico_observado ja executou
    assert r.status_code in (400, 503)


# ---------------- aceite: challenge + assinatura (linhas 214, 347-370, 552) ----------------

def test_aceite_challenge_liberado_200(monkeypatch):
    app = _novo_app()
    fid = _funcionario(app)
    monkeypatch.setattr("rotas.relatorios_rotas.fechamento_aceite_liberado", lambda *a, **k: True)
    c = _portal_web(app, fid)
    r = _challenge(c)
    assert r.status_code == 200
    assert r.get_json()["ok"] is True


def test_aceite_autenticacao_tipo_invalido_400(monkeypatch):
    app = _novo_app()
    fid = _funcionario(app)
    monkeypatch.setattr("rotas.relatorios_rotas.fechamento_aceite_liberado", lambda *a, **k: True)
    c = _portal_web(app, fid)
    ch = _challenge(c).get_json()["challenge"]
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{_MES}/{_ANO}",
        json={
            "termo_aceito": True,
            "termo_versao": "v1",
            "foto_data_url": "data:image/png;base64,AAAA",
            "autenticacao_aparelho": {"type": "webauthn", "challenge": ch},
            "dispositivo": {"modelo": "synth"},
        },
    )
    assert r.status_code == 400
    assert "sess" in r.get_json()["error"].lower() or "desafio" in r.get_json()["error"].lower()


def test_aceite_dispositivo_nao_dict_raw(monkeypatch):
    app = _novo_app()
    fid = _funcionario(app)
    monkeypatch.setattr("rotas.relatorios_rotas.fechamento_aceite_liberado", lambda *a, **k: True)
    c = _portal_web(app, fid)
    ch = _challenge(c).get_json()["challenge"]
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{_MES}/{_ANO}",
        json={
            "termo_aceito": True,
            "termo_versao": "v1",
            "foto_data_url": "data:image/png;base64,AAAA",
            "autenticacao_aparelho": {"type": "session_challenge", "challenge": ch},
            "dispositivo": "meu-aparelho-sintetico",
        },
    )
    # dispositivo nao-dict vira {"raw": ...} na linha 552; assinar falha por foto, resposta de erro
    assert r.status_code in (400, 503)


def test_aceite_dispositivo_json_invalido(monkeypatch):
    app = _novo_app()
    fid = _funcionario(app)
    monkeypatch.setattr("rotas.relatorios_rotas.fechamento_aceite_liberado", lambda *a, **k: True)
    c = _portal_web(app, fid)
    ch = _challenge(c).get_json()["challenge"]
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{_MES}/{_ANO}",
        json={
            "termo_aceito": True,
            "termo_versao": "v1",
            "foto_data_url": "data:image/png;base64,AAAA",
            "autenticacao_aparelho": {"type": "session_challenge", "challenge": ch},
            "dispositivo": {"modelo": "synth", "ip_publico": "__ip_invalido__", "gps": "23.5,-46.6"},
        },
    )
    assert r.status_code in (400, 503)


def test_aceite_dispositivo_gps_string(monkeypatch):
    app = _novo_app()
    fid = _funcionario(app)
    monkeypatch.setattr("rotas.relatorios_rotas.fechamento_aceite_liberado", lambda *a, **k: True)
    c = _portal_web(app, fid)
    ch = _challenge(c).get_json()["challenge"]
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{_MES}/{_ANO}",
        json={
            "termo_aceito": True,
            "termo_versao": "v1",
            "foto_data_url": "data:image/png;base64,AAAA",
            "autenticacao_aparelho": {"type": "session_challenge", "challenge": ch},
            "dispositivo": {"modelo": "synth", "gps": "23.5,-46.6"},
        },
    )
    assert r.status_code in (400, 503)

# ---------------- erros de PermissionError em rotas de fechar/liberar ----------------

def test_marcar_pago_permission_error_403(monkeypatch):
    app2, fid, c, headers = _admin_web()

    def _marcar(*a, **kw):
        raise PermissionError("sem permissao")

    monkeypatch.setattr("rotas.relatorios_rotas.marcar_fechamento_pago", _marcar)
    r = c.post(
        f"/api/relatorio/fechamento/{fid}/{_MES}/{_ANO}/pago",
        json={},
        headers=headers,
    )
    assert r.status_code == 403


def test_liberar_aceite_permission_error_403(monkeypatch):
    app2, fid, c, headers = _admin_web()

    def _liberar(*a, **kw):
        raise PermissionError("sem permissao")

    monkeypatch.setattr("rotas.relatorios_rotas.liberar_fechamento_aceite", _liberar)
    r = c.post(
        f"/api/relatorio/fechamento/{fid}/{_MES}/{_ANO}/liberar-aceite",
        json={},
        headers=headers,
    )
    assert r.status_code == 403


def test_revogar_aceite_ja_assinado_409(monkeypatch):
    app2, fid, c, headers = _admin_web()
    monkeypatch.setattr(
        "rotas.relatorios_rotas.get_assinatura",
        lambda *a, **k: {"assinado": 1, "funcionario_id": fid, "mes": _MES, "ano": _ANO},
    )
    r = c.post(
        f"/api/relatorio/fechamento/{fid}/{_MES}/{_ANO}/revogar-aceite",
        json={},
        headers=headers,
    )
    assert r.status_code == 409


def test_revogar_aceite_permission_error_403(monkeypatch):
    app2, fid, c, headers = _admin_web()

    def _revogar(*a, **kw):
        raise PermissionError("sem permissao")

    monkeypatch.setattr("rotas.relatorios_rotas.revogar_fechamento_aceite", _revogar)
    r = c.post(
        f"/api/relatorio/fechamento/{fid}/{_MES}/{_ANO}/revogar-aceite",
        json={},
        headers=headers,
    )
    assert r.status_code == 403


def test_revogar_aceite_espelho_nao_liberado_409(monkeypatch):
    app2, fid, c, headers = _admin_web()
    monkeypatch.setattr("rotas.relatorios_rotas.revogar_fechamento_aceite", lambda *a, **k: None)
    r = c.post(
        f"/api/relatorio/fechamento/{fid}/{_MES}/{_ANO}/revogar-aceite",
        json={},
        headers=headers,
    )
    assert r.status_code == 409


def test_transferir_permission_error_403(monkeypatch):
    app2, fid, c, headers = _admin_web()

    def _transferir(*a, **kw):
        raise PermissionError("sem permissao")

    monkeypatch.setattr("rotas.relatorios_rotas.transferir_saldo_proximo_mes", _transferir)
    r = c.post(
        f"/api/relatorio/fechamento/{fid}/{_MES}/{_ANO}/transferir",
        json={},
        headers=headers,
    )
    assert r.status_code == 403


# ---------------- assinatura: falha de auditoria/armazenamento (linhas 631-632) ----------------

def test_assinar_signature_photo_error_auditoria_falha_503(monkeypatch):
    app = _novo_app()
    fid = _funcionario(app)
    monkeypatch.setattr("rotas.relatorios_rotas.fechamento_aceite_liberado", lambda *a, **k: True)
    c = _portal_web(app, fid)
    ch = _challenge(c).get_json()["challenge"]

    from nucleo.signature_photo_crypto import SignaturePhotoError

    def _assinar(*a, **kw):
        raise SignaturePhotoError("armazenamento indisponivel")

    monkeypatch.setattr("rotas.relatorios_rotas.assinar_espelho", _assinar)

    def _registrar(*a, **kw):
        raise RuntimeError("auditoria fora do ar")

    monkeypatch.setattr("modelos.assinatura_model.registrar_log_aceite_espelho", _registrar)
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{_MES}/{_ANO}",
        json={
            "termo_aceito": True,
            "termo_versao": "v1",
            "foto_data_url": "data:image/png;base64,AAAA",
            "autenticacao_aparelho": {"type": "session_challenge", "challenge": ch},
            "dispositivo": {"modelo": "synth"},
        },
    )
    assert r.status_code == 503

# ---------------- aceites eletronicos: usuario sem permissao de foto (759, 765-774) ----------------

def test_aceites_eletronicos_sem_permissao_foto_oculta_url(monkeypatch):
    app = _novo_app()
    fid = _funcionario(app)
    c, _ = _padrao_web(app, ("relatorios.view",))
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import get_conn

    with get_conn() as conn:
        replace_user_scopes(conn, "rel.padrao", [{"tipo": "global", "valor": "*"}])

    # libera o aceite pelo RH (admin) para que a listagem traga o funcionario
    admin_c, admin_headers = _admin_client_same_app(app)
    r = admin_c.post(
        f"/api/relatorio/fechamento/{fid}/{_MES}/{_ANO}/liberar-aceite",
        json={},
        headers=admin_headers,
    )
    assert r.status_code == 200, r.get_json(silent=True)

    # semeia um log de aceite para percorrer o loop de enriquecimento de logs
    from modelos.assinatura_model import registrar_log_aceite_espelho

    with app.app_context():
        registrar_log_aceite_espelho(
            funcionario_id=fid,
            mes=_MES,
            ano=_ANO,
            evento="ACEITE_FALHA",
            status="erro",
            assinado_por="rel.padrao",
            detalhes={"erro": "foto facial invalida"},
        )
    r = c.get(f"/api/relatorio/aceites-eletronicos?mes={_MES}&ano={_ANO}")
    assert r.status_code == 200
    payload = r.get_json()
    itens = payload.get("itens") or []
    assert itens, "esperava ao menos um item de aceite liberado"
    assert all(item.get("url_foto") == "" for item in itens)
    logs = payload.get("logs") or []
    assert logs, "esperava logs enriquecidos"
    assert all("foto_path" not in item for item in logs)


# ---------------- foto da assinatura: sucesso, ausencia e auditoria (799, 802, 807-816) ----------------

def _fake_photo():
    photo = MagicMock()
    photo.data = b"\x89PNG\r\n\x1a\nfake"
    photo.mimetype = "image/png"
    return photo


def test_foto_assinatura_success_200(monkeypatch):
    app2, fid, c, headers = _admin_web()
    monkeypatch.setattr(
        "rotas.relatorios_rotas.get_assinatura_foto_record",
        lambda *a, **k: {"id": 7, "funcionario_id": fid, "mes": _MES, "ano": _ANO},
    )
    monkeypatch.setattr("rotas.relatorios_rotas.ler_foto_assinatura", lambda *a, **k: _fake_photo())
    monkeypatch.setattr("modelos.auditoria_model.log_acao", lambda *a, **k: 1)
    r = c.get(f"/api/relatorio/assinatura/{fid}/{_MES}/{_ANO}/foto")
    assert r.status_code == 200
    assert r.data.startswith(b"\x89PNG")
    assert "no-store" in (r.headers.get("Cache-Control") or "")


def test_foto_assinatura_indisponivel_404(monkeypatch):
    app2, fid, c, headers = _admin_web()
    monkeypatch.setattr(
        "rotas.relatorios_rotas.get_assinatura_foto_record",
        lambda *a, **k: {"id": 7, "funcionario_id": fid, "mes": _MES, "ano": _ANO},
    )
    monkeypatch.setattr("rotas.relatorios_rotas.ler_foto_assinatura", lambda *a, **k: None)
    r = c.get(f"/api/relatorio/assinatura/{fid}/{_MES}/{_ANO}/foto")
    assert r.status_code == 404


def test_foto_assinatura_auditoria_recusa_503(monkeypatch):
    app2, fid, c, headers = _admin_web()
    monkeypatch.setattr(
        "rotas.relatorios_rotas.get_assinatura_foto_record",
        lambda *a, **k: {"id": 7, "funcionario_id": fid, "mes": _MES, "ano": _ANO},
    )
    monkeypatch.setattr("rotas.relatorios_rotas.ler_foto_assinatura", lambda *a, **k: _fake_photo())
    # bool(log_acao(...)) == False -> RuntimeError interno -> 503
    monkeypatch.setattr("modelos.auditoria_model.log_acao", lambda *a, **k: None)
    r = c.get(f"/api/relatorio/assinatura/{fid}/{_MES}/{_ANO}/foto")
    assert r.status_code == 503


def test_foto_assinatura_erro_integridade_auditoria_falha_503(monkeypatch):
    app2, fid, c, headers = _admin_web()
    from nucleo.signature_photo_crypto import SignaturePhotoError
    monkeypatch.setattr(
        "rotas.relatorios_rotas.get_assinatura_foto_record",
        lambda *a, **k: {"id": 7, "funcionario_id": fid, "mes": _MES, "ano": _ANO},
    )

    def _read(*a, **k):
        raise SignaturePhotoError("bad")

    monkeypatch.setattr("rotas.relatorios_rotas.ler_foto_assinatura", _read)

    def _log(*a, **k):
        raise RuntimeError("auditoria fora do ar")

    monkeypatch.setattr("modelos.auditoria_model.log_acao", _log)
    r = c.get(f"/api/relatorio/assinatura/{fid}/{_MES}/{_ANO}/foto")
    assert r.status_code == 503


# ---------------- permissao negada para rotas sensiveis (822, 844, 923, 958, 970, 994, 1017, 1037) ----------------

def test_rotas_sensiveis_sem_permissao_403():
    app = _novo_app()
    fid = _funcionario(app)
    # usuario autenticado sem permissoes administrativas relevantes
    c, csrf = _padrao_web(app, ("analytics.view",))
    mes, ano = _MES, _ANO

    casos = [
        ("get", f"/api/relatorio/fechamento/pacote?mes={mes}&ano={ano}"),
        ("get", f"/api/relatorio/fechamento-guiado?mes={mes}&ano={ano}"),
        ("get", f"/api/relatorio/fechamento/pacote-rh?mes={mes}&ano={ano}"),
        ("get", "/api/relatorio/ciencia/falhas"),
        ("get", f"/api/relatorio/fechamento/export-contabil?mes={mes}&ano={ano}"),
        ("get", "/api/relatorio/contestacoes"),
        ("post", "/api/relatorio/contestacoes/1/tratar"),
        ("get", f"/api/jornada/{fid}/{mes}/{ano}"),
    ]
    for metodo, url in casos:
        fn = getattr(c, metodo)
        kwargs = {"json": {}, "headers": csrf} if metodo == "post" else {}
        r = fn(url, **kwargs)
        assert r.status_code == 403, (metodo, url, r.status_code)


# ---------------- pacote-rh: falha 500 e sucesso ----------------

def test_pacote_rh_falha_500(monkeypatch):
    app2, fid, c, _ = _admin_web()

    def _gerar(*a, **k):
        raise TypeError("falha sintetica")

    monkeypatch.setattr("servicos.pacote_rh_service.gerar_pacote_rh_mes", _gerar)
    r = c.get(f"/api/relatorio/fechamento/pacote-rh?mes={_MES}&ano={_ANO}")
    assert r.status_code == 500


def test_pacote_rh_data_nao_bytes_500(monkeypatch):
    app2, fid, c, _ = _admin_web()
    monkeypatch.setattr(
        "servicos.pacote_rh_service.gerar_pacote_rh_mes",
        lambda *a, **k: {"data": "nao-bytes", "content_type": "application/zip", "filename": "p.zip"},
    )
    r = c.get(f"/api/relatorio/fechamento/pacote-rh?mes={_MES}&ano={_ANO}")
    assert r.status_code == 500


def test_pacote_rh_metadados_invalidos_500(monkeypatch):
    app2, fid, c, _ = _admin_web()
    monkeypatch.setattr(
        "servicos.pacote_rh_service.gerar_pacote_rh_mes",
        lambda *a, **k: {"data": b"zip", "content_type": 123, "filename": "p.zip"},
    )
    r = c.get(f"/api/relatorio/fechamento/pacote-rh?mes={_MES}&ano={_ANO}")
    assert r.status_code == 500


# ---------------- fechamento guiado: caminhos ok (873, 907) ----------------

def test_fechamento_etapa_ok_200(monkeypatch):
    app2, fid, c, headers = _admin_web()
    monkeypatch.setattr(
        "rotas.relatorios_rotas.atualizar_etapa_fechamento",
        lambda *a, **k: {"etapa": "x", "status": "ok"},
    )
    r = c.put(
        "/api/relatorio/fechamento-guiado/etapa",
        json={"mes": _MES, "ano": _ANO, "etapa_key": "coletar", "status": "ok"},
        headers=headers,
    )
    assert r.status_code == 200


def test_fechamento_finalizar_ok_200(monkeypatch):
    app2, fid, c, headers = _admin_web()
    monkeypatch.setattr(
        "rotas.relatorios_rotas.finalizar_fechamento_guiado",
        lambda *a, **k: {"finalizado": True},
    )
    r = c.post(
        "/api/relatorio/fechamento-guiado/finalizar",
        json={"mes": _MES, "ano": _ANO},
        headers=headers,
    )
    assert r.status_code == 200


# ---------------- contestacao: notificacao com excecao (1029-1031) ----------------

def test_contestacao_tratar_notifica_falha_ok(monkeypatch):
    app2, fid, c, headers = _admin_web()
    monkeypatch.setattr(
        "rotas.relatorios_rotas.tratar_contestacao",
        lambda cid, **k: {
            "id": cid,
            "funcionario_id": fid,
            "mes": _MES,
            "ano": _ANO,
            "status": "resolvida",
            "parecer_rh": "ok",
        },
    )

    def _notify(*a, **k):
        raise RuntimeError("push fora do ar")

    monkeypatch.setattr("rotas.relatorios_rotas.notify_contestacao_atualizada", _notify)
    r = c.post(
        "/api/relatorio/contestacoes/1/tratar",
        json={"status": "resolvida", "parecer_rh": "ok"},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.get_json()["ok"] is True

# ---------------- reabrir fechamento guiado: caminho ok (907) ----------------

def test_fechamento_reabrir_ok_200(monkeypatch):
    app2, fid, c, headers = _admin_web()
    monkeypatch.setattr(
        "rotas.relatorios_rotas.reabrir_fechamento_guiado",
        lambda *a, **k: {"reaberto": True},
    )
    r = c.post(
        "/api/relatorio/fechamento-guiado/reabrir",
        json={"mes": _MES, "ano": _ANO},
        headers=headers,
    )
    assert r.status_code == 200


# ---------------- contestacao: tratar_contestacao com PermissionError (1017) ----------------

def test_contestacao_tratar_permission_error_403(monkeypatch):
    app2, fid, c, headers = _admin_web()

    def _tratar(*a, **k):
        raise PermissionError("sem permissao")

    monkeypatch.setattr("rotas.relatorios_rotas.tratar_contestacao", _tratar)
    r = c.post(
        "/api/relatorio/contestacoes/1/tratar",
        json={"status": "resolvida", "parecer_rh": "ok"},
        headers=headers,
    )
    assert r.status_code == 403


# ---------------- impressao do relatorio: dispositivo da assinatura (347-370) ----------------

def _assinar_seed(app, fid, mes, ano, dispositivo_info):
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO assinaturas_espelho_ponto (
                funcionario_id, mes, ano, assinatura_hash, assinado_por,
                assinado_role, assinado_em, ip_address, user_agent, observacao,
                autenticacao_metodo, autenticacao_hash, foto_hash, foto_path,
                dispositivo_info, termo_versao, termo_aceito_em
            ) VALUES (?, ?, ?, 'hash', 'admin', 'admin', '2026-11-13T08:00:00',
                      '203.0.113.7', 'pytest', 'aceite sintetico',
                      'session_challenge_mais_foto_biometrica', 'hash2',
                      'hash3', '', ?, 'v1', '2026-11-13T08:00:00')
            ON CONFLICT(funcionario_id, mes, ano) DO UPDATE SET dispositivo_info=excluded.dispositivo_info
            """,
            (fid, mes, ano, dispositivo_info),
        )
        conn.commit()


def test_relatorio_imprimir_dispositivo_invalido_json(monkeypatch):
    app2, fid, c, _ = _admin_web()
    _assinar_seed(app2, fid, _MES, _ANO, "{lixo-json-invalido")
    r = c.get(f"/relatorio/imprimir/{fid}/{_MES}/{_ANO}")
    assert r.status_code == 200


def test_relatorio_imprimir_dispositivo_array_json_nao_dict(monkeypatch):
    app2, fid, c, _ = _admin_web()
    _assinar_seed(app2, fid, _MES, _ANO, "[1, 2, 3]")
    r = c.get(f"/relatorio/imprimir/{fid}/{_MES}/{_ANO}")
    assert r.status_code == 200


def test_relatorio_imprimir_dispositivo_dict_gps_string(monkeypatch):
    app2, fid, c, _ = _admin_web()
    _assinar_seed(
        app2,
        fid,
        _MES,
        _ANO,
        '{"modelo": "synth-phone", "gps": "23.5,-46.6", "ip_publico": "203.0.113.7"}',
    )
    r = c.get(f"/relatorio/imprimir/{fid}/{_MES}/{_ANO}")
    assert r.status_code == 200
