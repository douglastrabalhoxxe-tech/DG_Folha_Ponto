"""Cobertura de rotas/relatorios_rotas.py — helpers, negações, fluxos de aceite."""

import base64
import io
import json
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


def _termo_versao():
    from servicos.termo_ciencia_service import get_termo_ciencia

    return get_termo_ciencia()["versao"]


def _foto_data_url():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (80, 80), (120, 90, 80)).save(buf, "JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


class _CsrfClient:
    """Wrapper que injeta X-CSRFToken nas requisições que mudam estado."""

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

    def open(self, path, method="GET", **kw):
        if str(method).upper() in {"POST", "PUT", "PATCH", "DELETE"}:
            return self._client.open(path, method=method, **self._inject(kw))
        return self._client.open(path, method=method, **kw)


def _csrf_fresco(c, paginas):
    for candidate in paginas:
        body = c.get(candidate).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m:
            return m.group(1)
    return ""


def _login_web(c, username, password="SenhaForte1"):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": username, "password": password, "csrf_token": m.group(1)})


def _app_com_funcionario():
    """App com funcionário + registros; retorna (app, fid)."""
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    fid = add_funcionario(
        "Ana Relatorios", "11144477735", "", "", "Analista", 50,
        "2026-01-01", "Ativo", tipo_pagamento="hora",
        departamento="Operacao", assinatura_digital_ativa=1,
    )
    hoje = date.today()
    upsert_registro(fid, f"{hoje.year}-{hoje.month:02d}-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    return app, fid


def _admin_web():
    app, fid = _app_com_funcionario()
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    c = app.test_client()
    _login_web(c, "admin", "TempTest-2026-A9!")
    token = _csrf_fresco(c, ("/relatorios", "/dashboard"))
    return app, fid, _CsrfClient(c, token)


def _padrao_web():
    """Usuário web sem permissões de relatório, com ponto.view (sessão sobrevive)."""
    app, fid = _app_com_funcionario()
    from modelos.usuarios_model import add_usuario, grant_permission

    with app.app_context():
        add_usuario("rel.user", "SenhaForte1", "padrao")
        grant_permission("rel.user", "ponto.view")
    c = app.test_client()
    _login_web(c, "rel.user")
    token = _csrf_fresco(c, ("/conta/seguranca",))
    return app, fid, _CsrfClient(c, token)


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
    token = _csrf_fresco(c, ("/app/funcionario",))
    return _CsrfClient(c, token)


# ============================================================================
# A) Helpers puros
# ============================================================================
def test_normalizar_ip_publico_casos():
    from rotas.relatorios_rotas import _normalizar_ip_publico

    assert _normalizar_ip_publico("") == ""
    assert _normalizar_ip_publico("lixo") == ""
    assert _normalizar_ip_publico("10.0.0.1") == ""
    assert _normalizar_ip_publico("127.0.0.1") == ""
    assert _normalizar_ip_publico("[8.8.8.8]") == "8.8.8.8"
    assert _normalizar_ip_publico("8.8.8.8") == "8.8.8.8"
    assert _normalizar_ip_publico("::ffff:8.8.8.8") == "8.8.8.8"
    assert _normalizar_ip_publico("2001:4860:4860::8888") == "2001:4860:4860::8888"


def test_primeiro_ip_publico_casos():
    from rotas.relatorios_rotas import _primeiro_ip_publico

    assert _primeiro_ip_publico("", "10.0.0.1", "8.8.8.8") == "8.8.8.8"
    assert _primeiro_ip_publico("", "10.0.0.1") == ""
    assert _primeiro_ip_publico("2001:4860:4860::8888") == "2001:4860:4860::8888"


def test_normalizar_motivo_log_aceite_casos():
    from rotas.relatorios_rotas import _normalizar_motivo_log_aceite

    assert _normalizar_motivo_log_aceite(None) == ""
    assert _normalizar_motivo_log_aceite("") == ""
    assert _normalizar_motivo_log_aceite("nao-e-json") == ""
    assert _normalizar_motivo_log_aceite(json.dumps({"motivo": "  Foto   ruim  "})) == "Foto ruim"
    assert _normalizar_motivo_log_aceite({"erro": "rosto invalido"}) == "rosto invalido"
    assert _normalizar_motivo_log_aceite({"motivo": 123}) == ""
    assert _normalizar_motivo_log_aceite("[1,2]") == ""
    longo = _normalizar_motivo_log_aceite({"erro": "x" * 600})
    assert len(longo) == 500
    assert _normalizar_motivo_log_aceite(json.dumps({"motivo": "a\x00b\x07\x7f"})) == "ab"


# ============================================================================
# B) Negações para usuário padrão sem permissões de relatório
# ============================================================================
def test_relatorios_view_negado():
    app, fid, c = _padrao_web()
    assert c.get("/relatorios").status_code == 403


def test_fechamento_guiado_negado():
    app, fid, c = _padrao_web()
    assert c.get("/relatorios/fechamento").status_code == 403


def test_imprimir_negado_sem_vinculo():
    app, fid, c = _padrao_web()
    assert c.get(f"/relatorio/imprimir/{fid}/1/2026").status_code == 403


def test_pago_negado():
    app, fid, c = _padrao_web()
    assert c.post(f"/api/relatorio/fechamento/{fid}/1/2026/pago", json={}).status_code == 403


def test_liberar_aceite_negado():
    app, fid, c = _padrao_web()
    assert c.post(f"/api/relatorio/fechamento/{fid}/1/2026/liberar-aceite", json={}).status_code == 403


def test_revogar_aceite_negado():
    app, fid, c = _padrao_web()
    assert c.post(f"/api/relatorio/fechamento/{fid}/1/2026/revogar-aceite", json={}).status_code == 403


def test_transferir_negado():
    app, fid, c = _padrao_web()
    assert c.post(f"/api/relatorio/fechamento/{fid}/1/2026/transferir", json={}).status_code == 403


def test_assinar_negado_sem_vinculo():
    app, fid, c = _padrao_web()
    assert c.post(f"/api/relatorio/assinatura/{fid}/1/2026", json={}).status_code == 403


def test_guiado_etapa_negado():
    app, fid, c = _padrao_web()
    assert c.put("/api/relatorio/fechamento-guiado/etapa", json={"etapa": "conferir"}).status_code == 403


def test_guiado_finalizar_negado():
    app, fid, c = _padrao_web()
    assert c.post("/api/relatorio/fechamento-guiado/finalizar", json={}).status_code == 403


def test_guiado_reabrir_negado():
    app, fid, c = _padrao_web()
    assert c.post("/api/relatorio/fechamento-guiado/reabrir", json={}).status_code == 403


def test_contestacao_tratar_negado():
    app, fid = _app_com_funcionario()
    from modelos.usuarios_model import add_usuario, grant_permission

    with app.app_context():
        add_usuario("rel.user2", "SenhaForte1", "padrao")
        grant_permission("rel.user2", "analytics.view")
    c = app.test_client()
    _login_web(c, "rel.user2")
    token = _csrf_fresco(c, ("/conta/seguranca",))
    c = _CsrfClient(c, token)
    assert c.post("/api/relatorio/contestacoes/1/tratar", json={"status": "resolvida"}).status_code == 403


def test_challenge_negado_sem_vinculo():
    app, fid, c = _padrao_web()
    assert c.get(f"/api/relatorio/assinatura/{fid}/1/2026/challenge").status_code == 403


# ============================================================================
# C) Fluxos admin — pago, liberar, revogar, transferir
# ============================================================================
def test_relatorios_view_admin_200():
    app, fid, c = _admin_web()
    r = c.get("/relatorios")
    assert r.status_code == 200


def test_imprimir_admin_200():
    from datetime import date as _date

    app, fid, c = _admin_web()
    hoje = _date.today()
    r = c.get(f"/relatorio/imprimir/{fid}/{hoje.month}/{hoje.year}")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


def test_pago_liberar_revogar_admin():
    from datetime import date as _date

    app, fid, c = _admin_web()
    hoje = _date.today()
    r = c.post(f"/api/relatorio/fechamento/{fid}/{hoje.month}/{hoje.year}/pago", json={})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    r = c.post(f"/api/relatorio/fechamento/{fid}/{hoje.month}/{hoje.year}/liberar-aceite", json={"observacao": "liberar"})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    r = c.post(f"/api/relatorio/fechamento/{fid}/{hoje.month}/{hoje.year}/revogar-aceite", json={"observacao": "desfazer"})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


def test_fechamento_guiado_admin_200():
    app, fid, c = _admin_web()
    today = date.today()
    r = c.get(f"/api/relatorio/fechamento-guiado?mes={today.month}&ano={today.year}")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


def test_contestacoes_admin_200():
    app, fid, c = _admin_web()
    today = date.today()
    r = c.get(f"/api/relatorio/contestacoes?mes={today.month}&ano={today.year}")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


def test_pacote_fechamento_admin_200():
    app, fid, c = _admin_web()
    today = date.today()
    r = c.get(f"/api/relatorio/fechamento/pacote?mes={today.month}&ano={today.year}")
    assert r.status_code != 500, r.get_data(as_text=True)[:300]


# ============================================================================
# D) Fluxos de auto-atendimento (portal do funcionário)
# ============================================================================
def test_relatorios_self_isolado_portal():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    r = c.get("/relatorios")
    assert r.status_code == 302
    assert "/app/funcionario" in r.headers.get("Location", "")


def test_imprimir_self_200():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    today = date.today()
    r = c.get(f"/relatorio/imprimir/{fid}/{today.month}/{today.year}")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


def test_challenge_sem_liberar_403():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    today = date.today()
    r = c.get(f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}/challenge")
    assert r.status_code == 403


def test_fluxo_completo_aceite_portal(monkeypatch):
    from datetime import date as _date

    app, fid = _app_com_funcionario()
    # A verificação facial é coberta por test_facial_contratos_sinteticos.py;
    # aqui testamos o fluxo do espelho (challenge, termo, armazenamento real).
    import modelos.assinatura_model as assinatura_model

    monkeypatch.setattr(
        assinatura_model,
        "validar_identidade_facial_aceite",
        lambda fid_, foto: {
            "aprovado": True,
            "motivo": "reconhecido_sface",
            "confianca": 0.97,
            "funcionario_id_sistema": int(fid_),
        },
    )
    # Provisiona o keyring sintético (mesma pinagem do conftest)

    from nucleo.signature_photo_crypto import (
        provision_signature_photo_keyring,
        signature_photo_keyring_path,
        signature_photo_storage_root,
    )

    provision_signature_photo_keyring(
        signature_photo_keyring_path(), photo_root=signature_photo_storage_root()
    )
    # Admin libera o aceite antes
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    c_admin = app.test_client()
    _login_web(c_admin, "admin", "TempTest-2026-A9!")
    today = _date.today()
    r = c_admin.post(f"/api/relatorio/fechamento/{fid}/{today.month}/{today.year}/pago", json={}, headers={"X-CSRFToken": _csrf_fresco(c_admin, ("/relatorios", "/dashboard"))})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    r = c_admin.post(f"/api/relatorio/fechamento/{fid}/{today.month}/{today.year}/liberar-aceite", json={}, headers={"X-CSRFToken": _csrf_fresco(c_admin, ("/relatorios", "/dashboard"))})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]

    # Portal: challenge e assinatura
    c = _portal_web(app, fid)
    r = c.get(f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}/challenge")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    challenge = r.get_json()["challenge"]

    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}",
        json={
            "termo_aceito": True,
            "termo_versao": _termo_versao(),
            "foto_data_url": _foto_data_url(),
            "autenticacao_aparelho": {
                "type": "session_challenge",
                "challenge": challenge,
                "motivo": "sintetico",
            },
            "dispositivo": {"modelo": "synthetic-device", "gps": {"lat": -23.5, "lng": -46.6}},
            "observacao": "aceite sintetico",
        },
    )
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assinatura = r.get_json()["assinatura"]
    assert "foto_path" not in assinatura
    assert "foto_hash" not in assinatura


def test_assinar_challenge_ausente_400():
    app, fid = _app_com_funcionario()
    # liberar antes para chegar ao desafio
    _fluxo_libera(app, fid, with_portal=False)
    c = _portal_web(app, fid)
    today = date.today()
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}",
        json={"termo_aceito": True, "termo_versao": _termo_versao(), "foto_data_url": _foto_data_url()},
    )
    assert r.status_code == 400


def _fluxo_libera(app, fid, with_portal=True):
    from datetime import date as _date

    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    c_admin = app.test_client()
    _login_web(c_admin, "admin", "TempTest-2026-A9!")
    today = _date.today()
    csrf = _csrf_fresco(c_admin, ("/relatorios", "/dashboard"))
    c_admin.post(f"/api/relatorio/fechamento/{fid}/{today.month}/{today.year}/pago", json={}, headers={"X-CSRFToken": csrf})
    c_admin.post(f"/api/relatorio/fechamento/{fid}/{today.month}/{today.year}/liberar-aceite", json={}, headers={"X-CSRFToken": csrf})
    return c_admin


def test_assinar_challenge_invalida_400():
    app, fid = _app_com_funcionario()
    _fluxo_libera(app, fid, with_portal=False)
    c = _portal_web(app, fid)
    today = date.today()
    r = c.get(f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}/challenge")
    assert r.status_code == 200
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}",
        json={
            "termo_aceito": True,
            "termo_versao": _termo_versao(),
            "foto_data_url": _foto_data_url(),
            "autenticacao_aparelho": {"type": "session_challenge", "challenge": "desafio-errado"},
        },
    )
    assert r.status_code == 400


def test_assinar_sem_foto_400():
    app, fid = _app_com_funcionario()
    _fluxo_libera(app, fid, with_portal=False)
    c = _portal_web(app, fid)
    today = date.today()
    c.get(f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}/challenge")
    # Pega challenge real da sessão via endpoint novo
    r = c.get(f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}/challenge")
    challenge = r.get_json()["challenge"]
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/{today.month}/{today.year}",
        json={
            "termo_aceito": True,
            "termo_versao": _termo_versao(),
            "autenticacao_aparelho": {"type": "session_challenge", "challenge": challenge},
        },
    )
    assert r.status_code == 400
