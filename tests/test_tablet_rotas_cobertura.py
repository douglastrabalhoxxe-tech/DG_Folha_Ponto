"""Cobertura de rotas/tablet_rotas.py — negações, portal, erros e sucessos."""

import os
import re
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _nova_app(tmp_dir=None):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tmp_dir or tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _funcionario(app):
    from modelos.funcionarios_model import add_funcionario

    with app.app_context():
        return add_funcionario(
            "Ana Tablet", "11144477735", "", "", "Analista", 50,
            "2026-01-01", "Ativo", tipo_pagamento="hora", assinatura_digital_ativa=1,
        )


def _usuario_padrao_com_ponto(app):
    """Usuário web sem tablet.manage, com ponto.view para a sessão sobreviver ao login."""
    from modelos.usuarios_model import add_usuario, grant_permission

    with app.app_context():
        add_usuario("tab.user", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        grant_permission("tab.user", "ponto.view")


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


def _login_web(c, username, password=os.environ["FOLHA_PONTO_SENHA_TESTE"]):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": username, "password": password, "csrf_token": m.group(1)})


def _admin_web():
    """App + cliente autenticado como admin."""
    app = _nova_app()
    fid = _funcionario(app)
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    c = app.test_client()
    _login_web(c, "admin", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"])
    token = _csrf_fresco(c, ("/dashboard", "/funcionarios", "/configuracoes"))
    return app, fid, _CsrfClient(c, token)


def _nao_admin_web():
    app = _nova_app()
    fid = _funcionario(app)
    _usuario_padrao_com_ponto(app)
    c = app.test_client()
    _login_web(c, "tab.user")
    token = _csrf_fresco(c, ("/conta/seguranca", "/meu-ponto", "/funcionarios", "/login"))
    return app, fid, _CsrfClient(c, token)


def _portal_web(app, fid, com_permissao=True):
    """App com funcionário + usuário portal autenticado via o login web vigente."""
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("tab.portal", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='tab.portal'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        if com_permissao:
            grant_permission("tab.portal", "portal.ponto.register")
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert m, "formulário web de login deve fornecer token CSRF"
    response = c.post(
        "/login",
        data={"username": "tab.portal", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": m.group(1)},
    )
    assert response.status_code in (302, 303), response.get_data(as_text=True)
    with c.session_transaction() as portal_session:
        assert portal_session.get("logged_in") is True
        assert portal_session.get("username") == "tab.portal"
        assert portal_session.get("funcionario_id") == fid
        assert portal_session.get("sid")
    token = _csrf_fresco(c, ("/app/funcionario",))
    return _CsrfClient(c, token)


# --------------------------------------------------------------------------
# 1) Negações de rotas administrativas para usuário sem tablet.manage (403)
# --------------------------------------------------------------------------
ADMIN_URLS = [
    ("GET", "/tablet/piloto"),
    ("GET", "/api/tablet-piloto/dispositivos"),
    ("POST", "/api/tablet-piloto/dispositivos"),
    ("POST", "/api/tablet-piloto/dispositivos/1/comandos/sincronizacao"),
    ("POST", "/api/tablet-piloto/dispositivos/1/revogar"),
    ("POST", "/api/tablet-piloto/dispositivos/1/gps"),
    ("POST", "/api/tablet-piloto/dispositivos/1/terminal"),
    ("POST", "/api/tablet-piloto/dispositivos/1/codigo"),
    ("PATCH", "/api/tablet-piloto/dispositivos/1"),
    ("DELETE", "/api/tablet-piloto/dispositivos/1"),
    ("GET", "/api/tablet-piloto/funcionarios"),
    ("POST", "/api/tablet-piloto/funcionarios"),
    ("POST", "/api/tablet-piloto/funcionarios/1/revogar"),
    ("GET", "/tablet/apk/android/download"),
    ("GET", "/api/tablet-piloto/biometrias"),
    ("POST", "/api/tablet-piloto/biometrias"),
    ("DELETE", "/api/tablet-piloto/biometrias/1"),
    ("GET", "/api/tablet-piloto/diagnosticos"),
    ("GET", "/api/tablet-piloto/divergencias-mapeamento"),
    ("POST", "/api/tablet-piloto/divergencias-mapeamento/1/resolver"),
    ("POST", "/api/tablet-piloto/batidas/1/revisao"),
    ("DELETE", "/api/tablet-piloto/batidas/1"),
    ("GET", "/api/tablet-piloto/resumo"),
    ("GET", "/api/tablet-piloto/sync-log"),
    ("GET", "/api/tablet-piloto/apk-historico"),
    ("GET", "/api/tablet-piloto/apk-release"),
    ("POST", "/api/tablet-piloto/apk-release/simulacao"),
    ("POST", "/api/tablet-piloto/apk-release/aceite"),
    ("GET", "/api/tablet-piloto/comparacao"),
    ("GET", "/api/tablet-piloto/mescla-simulacao"),
    ("POST", "/api/tablet-piloto/mescla-aplicar"),
    ("GET", "/api/tablet-piloto/eventos"),
    ("GET", "/api/tablet-piloto/batidas-hoje"),
    ("GET", "/api/tablet-piloto/batidas"),
    ("GET", "/api/tablet-piloto/funcionarios-terminal"),
    ("POST", "/api/tablet-piloto/biometrias/cadastro-quiosque"),
]


@pytest.mark.parametrize("method,path", ADMIN_URLS)
def test_rotas_admin_negam_acesso_nao_admin(method, path):
    app, fid, c = _nao_admin_web()
    kwargs = {}
    if method in {"POST", "PATCH", "DELETE"}:
        kwargs["json"] = {}
    r = c.open(path, method=method, **kwargs)
    assert r.status_code == 403, f"{method} {path} -> {r.status_code}"


# --------------------------------------------------------------------------
# 2) Portal do funcionário em /tablet/ponto e fluxo de batida portal
# --------------------------------------------------------------------------
def test_tablet_ponto_origem_portal_sem_portal_redireciona_login():
    app, fid, c = _admin_web()
    r = c.get("/tablet/ponto?origem=portal")
    assert r.status_code == 302
    assert "/login" in r.headers.get("Location", "")


def test_tablet_ponto_portal_com_permissao():
    app = _nova_app()
    fid = _funcionario(app)
    c = _portal_web(app, fid, com_permissao=True)
    r = c.get("/tablet/ponto")
    assert r.status_code == 200
    assert r.headers.get("X-Tablet-Ponto-Mode") == "portal"
    assert "no-store" in r.headers.get("Cache-Control", "")


def test_tablet_ponto_portal_sem_permissao_negado():
    app = _nova_app()
    fid = _funcionario(app)
    c = _portal_web(app, fid, com_permissao=False)
    r = c.get("/tablet/ponto")
    assert r.status_code == 403


def test_portal_sessao_invalida_acesso_negado(monkeypatch):
    import rotas.tablet_rotas as modulo

    app = _nova_app()
    fid = _funcionario(app)
    c = _portal_web(app, fid, com_permissao=True)

    def _explode():
        raise modulo.PortalSessionInvalidError("sessao expirada")

    monkeypatch.setattr(modulo, "get_validated_portal_funcionario_id", _explode)
    r = c.get("/tablet/ponto")
    assert r.status_code == 403
    # Mesmo token inválido nos endpoints de batida/recibo/lote: 401 (API)
    for path in ("/api/tablet-piloto/batidas", "/api/tablet-piloto/batidas/recibos", "/api/tablet-piloto/batidas/lote"):
        r = c.post(path, json={})
        assert r.status_code == 401, path


def test_portal_batida_dto_mascara_campos(monkeypatch):
    import rotas.tablet_rotas as modulo

    app = _nova_app()
    fid = _funcionario(app)
    c = _portal_web(app, fid, com_permissao=True)

    # Batida retornada não-dict: DTO deixa passar intacto
    monkeypatch.setattr(modulo, "registrar_batida", lambda *a, **kw: "batida-nao-dict")
    r = c.post("/api/tablet-piloto/batidas", json={"foto_data_url": "data:image/jpeg;base64,AAAA"})
    assert r.status_code == 200
    assert r.get_json()["batida"] == "batida-nao-dict"

    # Batida dict: DTO expõe apenas campos projetados
    completa = {
        "uuid_batida": "uuid-1",
        "funcionario_id_sistema": fid,
        "data_hora_local": "2026-11-12T08:00:00",
        "data_hora_servidor": "2026-11-12T08:00:01",
        "status_revisao": "pendente",
        "origem": "portal",
        "horario_suspeito": 0,
        "status_aplicacao": "pendente",
        "registro_ponto_id": 42,
        "campo_ponto": "entrada1",
        "foto_interna": "NAO-DEVE-VAZAR",
        "segredo": "NAO-DEVE-VAZAR",
    }
    monkeypatch.setattr(modulo, "registrar_batida", lambda *a, **kw: completa)
    r = c.post("/api/tablet-piloto/batidas", json={})
    assert r.status_code == 200
    batida = r.get_json()["batida"]
    assert "foto_interna" not in batida and "segredo" not in batida
    assert batida["uuid_batida"] == "uuid-1" and batida["registro_ponto_id"] == 42


def test_portal_lote_dto_item_nao_dict_e_batida(monkeypatch):
    import rotas.tablet_rotas as modulo

    app = _nova_app()
    fid = _funcionario(app)
    c = _portal_web(app, fid, com_permissao=True)

    resultado = {
        "resultados": [
            "item-cru-nao-dict",
            {"batida": {"uuid_batida": "uuid-2", "campo_secreto": "NAO", "registro_ponto_id": 7}, "status": 200},
        ],
        "total": 2,
    }
    monkeypatch.setattr(modulo, "registrar_lote_batidas", lambda *a, **kw: resultado)
    r = c.post("/api/tablet-piloto/batidas/lote", json={"batidas": []})
    assert r.status_code == 200
    out = r.get_json()
    assert out["resultados"][0] == "item-cru-nao-dict"
    assert "campo_secreto" not in out["resultados"][1]["batida"]
    assert out["resultados"][1]["batida"]["registro_ponto_id"] == 7


def test_portal_recibo_dto(monkeypatch):
    import rotas.tablet_rotas as modulo

    app = _nova_app()
    fid = _funcionario(app)
    c = _portal_web(app, fid, com_permissao=True)

    recibo = {
        "uuid_batida": "uuid-3",
        "funcionario_id_sistema": fid,
        "data_hora_local": "2026-11-12T09:00:00",
        "data_hora_servidor": "2026-11-12T09:00:01",
        "status_revisao": "aprovado",
        "origem": "portal",
        "horario_suspeito": 0,
        "status_aplicacao": "aplicado",
        "registro_ponto_id": 9,
        "campo_ponto": "saida1",
        "detalhes_privados": "NAO",
    }
    monkeypatch.setattr(modulo, "obter_recibo_batida", lambda *a, **kw: recibo)
    r = c.post("/api/tablet-piloto/batidas/recibos", json={"uuid_batida": "uuid-3"})
    assert r.status_code == 200
    batida = r.get_json()["batida"]
    assert "detalhes_privados" not in batida
    assert batida["uuid_batida"] == "uuid-3"


def test_recibo_batida_nao_encontrada(monkeypatch):
    import rotas.tablet_rotas as modulo

    app = _nova_app()
    fid = _funcionario(app)
    c = _portal_web(app, fid, com_permissao=True)
    monkeypatch.setattr(modulo, "obter_recibo_batida", lambda *a, **kw: None)
    r = c.post("/api/tablet-piloto/batidas/recibos", json={})
    assert r.status_code == 404


# --------------------------------------------------------------------------
# 3) Batida — ramos de erro (Monkeypatch exceptions reais do serviço)
# --------------------------------------------------------------------------
def _portal_client(app):
    fid = _funcionario(app)
    return _portal_web(app, fid, com_permissao=True), fid


def test_batida_recente_retorna_409(monkeypatch):
    import rotas.tablet_rotas as modulo
    from servicos import tablet_piloto_service as svc

    app = _nova_app()
    c, _ = _portal_client(app)

    def _recente(*a, **kw):
        raise svc.BatidaRecenteError("aguarde")

    monkeypatch.setattr(modulo, "registrar_batida", _recente)
    r = c.post("/api/tablet-piloto/batidas", json={})
    assert r.status_code == 409
    assert r.get_json()["code"] == "batida_recente"


def test_saida_a_confirmar_retorna_409_com_a_pergunta(monkeypatch):
    import rotas.tablet_rotas as modulo
    from servicos import tablet_piloto_service as svc

    app = _nova_app()
    c, _ = _portal_client(app)

    def _perguntar(*a, **kw):
        raise svc.ConfirmarSaidaError("Deseja registrar a saída?")

    monkeypatch.setattr(modulo, "registrar_batida", _perguntar)
    r = c.post("/api/tablet-piloto/batidas", json={})
    assert r.status_code == 409
    assert r.get_json() == {"error": "Deseja registrar a saída?", "code": "confirmar_saida"}


def test_batida_fila_bloqueada_retorna_409(monkeypatch):
    import rotas.tablet_rotas as modulo
    from servicos import tablet_piloto_service as svc

    app = _nova_app()
    c, _ = _portal_client(app)

    def _bloqueada(*a, **kw):
        raise svc.BatidaFilaBloqueadaError("fila bloqueada")

    monkeypatch.setattr(modulo, "registrar_batida", _bloqueada)
    r = c.post("/api/tablet-piloto/batidas", json={})
    assert r.status_code == 409
    assert r.get_json()["intervencao_requerida"] is True


def test_batida_idempotencia_retorna_409(monkeypatch):
    import rotas.tablet_rotas as modulo
    from servicos import tablet_piloto_service as svc

    app = _nova_app()
    c, _ = _portal_client(app)

    def _conflito(*a, **kw):
        raise svc.BatidaIdempotenciaConflitoError("conteudo divergente")

    monkeypatch.setattr(modulo, "registrar_batida", _conflito)
    r = c.post("/api/tablet-piloto/batidas", json={})
    assert r.status_code == 409


def test_batida_ponto_principal_indisponivel_retorna_503(monkeypatch):
    import rotas.tablet_rotas as modulo
    from servicos import tablet_piloto_service as svc

    app = _nova_app()
    c, _ = _portal_client(app)

    def _indisponivel(*a, **kw):
        raise svc.AplicacaoPontoPrincipalError("sistema fora")

    monkeypatch.setattr(modulo, "registrar_batida", _indisponivel)
    r = c.post("/api/tablet-piloto/batidas", json={})
    assert r.status_code == 503
    assert r.get_json()["code"] == "ponto_principal_indisponivel"


def test_batida_excecao_generica_propaga(monkeypatch):
    import rotas.tablet_rotas as modulo

    app = _nova_app()
    c, _ = _portal_client(app)

    def _kaboom(*a, **kw):
        raise RuntimeError("kaboom-generico")

    monkeypatch.setattr(modulo, "registrar_batida", _kaboom)
    r = c.post("/api/tablet-piloto/batidas", json={})
    assert r.status_code == 500


def test_batida_unique_race_portal_dto(monkeypatch):
    import rotas.tablet_rotas as modulo

    app = _nova_app()
    c, fid = _portal_client(app)

    respostas = iter([
        Exception("UNIQUE constraint failed: tablet_batidas.uuid_batida"),
        {"uuid_batida": "uuid-race", "funcionario_id_sistema": fid, "registro_ponto_id": 5,
         "campo_ponto": "entrada1", "segredo": "NAO"},
    ])

    def _fake(*a, **kw):
        item = next(respostas)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(modulo, "registrar_batida", _fake)
    r = c.post("/api/tablet-piloto/batidas", json={})
    assert r.status_code == 200
    assert "segredo" not in r.get_json()["batida"]


def test_batida_unique_race_conflito(monkeypatch):
    import rotas.tablet_rotas as modulo
    from servicos import tablet_piloto_service as svc

    app = _nova_app()
    c, fid = _portal_client(app)

    respostas = iter([
        Exception("UNIQUE constraint failed"),
        svc.BatidaIdempotenciaConflitoError("divergente"),
    ])

    def _fake(*a, **kw):
        item = next(respostas)
        raise item

    monkeypatch.setattr(modulo, "registrar_batida", _fake)
    r = c.post("/api/tablet-piloto/batidas", json={})
    assert r.status_code == 409


def test_batida_unique_race_ponto_principal(monkeypatch):
    import rotas.tablet_rotas as modulo
    from servicos import tablet_piloto_service as svc

    app = _nova_app()
    c, fid = _portal_client(app)

    respostas = iter([
        Exception("UNIQUE constraint failed"),
        svc.AplicacaoPontoPrincipalError("fora"),
    ])

    def _fake(*a, **kw):
        item = next(respostas)
        raise item

    monkeypatch.setattr(modulo, "registrar_batida", _fake)
    r = c.post("/api/tablet-piloto/batidas", json={})
    assert r.status_code == 503


def test_batida_unique_race_falha_final(monkeypatch):
    import rotas.tablet_rotas as modulo

    app = _nova_app()
    c, fid = _portal_client(app)

    respostas = iter([
        Exception("UNIQUE constraint failed"),
        None,
    ])

    def _fake(*a, **kw):
        item = next(respostas)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(modulo, "registrar_batida", _fake)
    r = c.post("/api/tablet-piloto/batidas", json={})
    assert r.status_code == 409
    assert r.get_json()["code"] == "uuid_conflitante"


# --------------------------------------------------------------------------
# 4) Lote de batidas — 413/Retry-After/503/400/403
# --------------------------------------------------------------------------
def test_lote_conteudo_acima_do_limite_retorna_413():
    app, fid, c = _admin_web()
    app.config["TABLET_BATCH_MAX_CONTENT_LENGTH"] = 1
    r = c.post("/api/tablet-piloto/batidas/lote", json={"batidas": ["varios-bytes"]})
    assert r.status_code == 413


def test_lote_503_com_retry_after(monkeypatch):
    import rotas.tablet_rotas as modulo

    app = _nova_app()
    c, fid = _portal_client(app)
    monkeypatch.setattr(
        modulo, "registrar_lote_batidas",
        lambda *a, **kw: {"resultados": [{"status": 503}]},
    )
    r = c.post("/api/tablet-piloto/batidas/lote", json={"batidas": []})
    assert r.status_code == 200
    assert r.headers.get("Retry-After") == "3"


def test_lote_indisponivel_retorna_503_com_retry(monkeypatch):
    import rotas.tablet_rotas as modulo
    from servicos import tablet_piloto_service as svc

    app = _nova_app()
    c, fid = _portal_client(app)

    def _ocupado(*a, **kw):
        raise svc.SincronizacaoTemporariamenteIndisponivelError("ocupada")

    monkeypatch.setattr(modulo, "registrar_lote_batidas", _ocupado)
    r = c.post("/api/tablet-piloto/batidas/lote", json={"batidas": []})
    assert r.status_code == 503
    assert r.headers.get("Retry-After") == "3"


def test_lote_value_error_retorna_400(monkeypatch):
    import rotas.tablet_rotas as modulo

    app = _nova_app()
    c, fid = _portal_client(app)

    def _ruim(*a, **kw):
        raise ValueError("payload invalido")

    monkeypatch.setattr(modulo, "registrar_lote_batidas", _ruim)
    r = c.post("/api/tablet-piloto/batidas/lote", json={})
    assert r.status_code == 400


def test_lote_permission_error_retorna_403(monkeypatch):
    import rotas.tablet_rotas as modulo

    app = _nova_app()
    c, fid = _portal_client(app)

    def _negado(*a, **kw):
        raise PermissionError("quiosque nao autorizado")

    monkeypatch.setattr(modulo, "registrar_lote_batidas", _negado)
    r = c.post("/api/tablet-piloto/batidas/lote", json={})
    assert r.status_code == 403


# --------------------------------------------------------------------------
# 5) Offline — provisionamento e entrega de modelo
# --------------------------------------------------------------------------
def test_offline_provisionar_sucesso(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(
        modulo, "provisionar_kiosk_offline",
        lambda *a, **kw: {"modelo": "sface", "versao": "1.0"},
    )
    r = c.post("/api/tablet-piloto/offline/provisionar", json={})
    assert r.status_code == 200
    assert r.headers.get("X-Model-SHA256") is None
    assert r.get_json()["provisionamento"]["modelo"] == "sface"


def test_offline_modelo_sucesso(monkeypatch, tmp_path):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    modelo = tmp_path / "sface.onnx"
    modelo.write_bytes(b"modelo-sintetico")

    monkeypatch.setattr(
        modulo, "obter_modelo_kiosk_offline",
        lambda *a, **kw: (str(modelo), {"sha256": "abc123", "filename": "sface.onnx"}),
    )
    r = c.post("/api/tablet-piloto/offline/modelos/sface", json={})
    assert r.status_code == 200
    assert r.headers.get("X-Model-SHA256") == "abc123"


# --------------------------------------------------------------------------
# 6) APK — download por dispositivo
# --------------------------------------------------------------------------
def test_apk_download_dispositivo_sucesso(monkeypatch, tmp_path):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    apk = tmp_path / "ponto.apk"
    apk.write_bytes(b"apk-sintetico")

    monkeypatch.setattr(
        modulo, "android_apk_info",
        lambda *a, **kw: {
            "available": True, "path": str(apk), "filename": "ponto.apk",
            "version_code": 100, "version": "1.0.0", "sha256": "deadbeef",
        },
    )
    monkeypatch.setattr(modulo, "validar_dispositivo_pareado", lambda *a, **kw: True)
    r = c.post("/api/tablet-piloto/apk-atualizacao/download", json={})
    assert r.status_code == 200
    assert r.headers.get("X-APK-SHA256") == "deadbeef"
    assert r.headers.get("X-APK-Version") == "1.0.0"


def test_apk_download_admin_negado():
    app, fid, c = _nao_admin_web()
    r = c.get("/tablet/apk/android/download")
    assert r.status_code == 403


# --------------------------------------------------------------------------
# 7) Fotos — biometria e funcionário
# --------------------------------------------------------------------------
def test_biometria_foto_sucesso_com_dispositivo(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "validar_dispositivo_pareado", lambda *a, **kw: True)
    monkeypatch.setattr(
        modulo, "ler_foto_biometria",
        lambda fid: {"data": b"\xff\xd8\xfffake", "mimetype": "image/jpeg", "download_name": "f.jpg"},
    )
    r = c.get("/api/tablet-piloto/biometrias/1/foto", headers={"X-Device-Id": "d", "X-Device-Credential": "c"})
    assert r.status_code == 200


def test_funcionario_foto_sem_permissao_negado(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _nao_admin_web()
    monkeypatch.setattr(modulo, "funcionario_autorizado_piloto", lambda fid: True)
    r = c.get("/api/tablet-piloto/funcionarios/1/foto")
    assert r.status_code == 403


def test_funcionarios_terminal_sucesso(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _nao_admin_web()
    monkeypatch.setattr(modulo, "validar_dispositivo_quiosque_fixo", lambda *a, **kw: True)
    monkeypatch.setattr(modulo, "listar_funcionarios_terminal", lambda: [{"id": 1}])
    r = c.get("/api/tablet-piloto/funcionarios-terminal", headers={"X-Device-Id": "d", "X-Device-Credential": "c"})
    assert r.status_code == 200
    assert "no-store" in r.headers.get("Cache-Control", "")


# --------------------------------------------------------------------------
# 8) Sucessos e 404/400 de rotas administrativas via monkeypatch
# --------------------------------------------------------------------------
def test_excluir_biometria_ok_e_404(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "excluir_biometria", lambda fid: True)
    assert c.delete("/api/tablet-piloto/biometrias/1").status_code == 200
    monkeypatch.setattr(modulo, "excluir_biometria", lambda fid: False)
    assert c.delete("/api/tablet-piloto/biometrias/1").status_code == 404


def test_excluir_dispositivo_ok_e_404_valueerror(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "excluir_dispositivo", lambda fid: True)
    assert c.delete("/api/tablet-piloto/dispositivos/1").status_code == 200
    monkeypatch.setattr(modulo, "excluir_dispositivo", lambda fid: False)
    assert c.delete("/api/tablet-piloto/dispositivos/1").status_code == 404

    def _ruim(fid):
        raise ValueError("tem batidas")

    monkeypatch.setattr(modulo, "excluir_dispositivo", _ruim)
    assert c.delete("/api/tablet-piloto/dispositivos/1").status_code == 400


def test_revogar_dispositivo_ok_e_404(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "revogar_dispositivo", lambda fid: True)
    assert c.post("/api/tablet-piloto/dispositivos/1/revogar").status_code == 200
    monkeypatch.setattr(modulo, "revogar_dispositivo", lambda fid: False)
    assert c.post("/api/tablet-piloto/dispositivos/1/revogar").status_code == 404


def test_gps_dispositivo_ok_404_400(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "configurar_gps_dispositivo", lambda *a, **kw: {"id": 1})
    assert c.post("/api/tablet-piloto/dispositivos/1/gps", json={"gps_modo": "sempre"}).status_code == 200
    monkeypatch.setattr(modulo, "configurar_gps_dispositivo", lambda *a, **kw: None)
    assert c.post("/api/tablet-piloto/dispositivos/1/gps", json={"gps_modo": "sempre"}).status_code == 404

    def _ruim(*a, **kw):
        raise ValueError("modo invalido")

    monkeypatch.setattr(modulo, "configurar_gps_dispositivo", _ruim)
    assert c.post("/api/tablet-piloto/dispositivos/1/gps", json={"gps_modo": "x"}).status_code == 400


def test_modo_terminal_validacoes_ok_404(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    assert c.post("/api/tablet-piloto/dispositivos/1/terminal", json={"modo_kiosk": "sim"}).status_code == 400
    monkeypatch.setattr(modulo, "configurar_modo_terminal", lambda *a: {"id": 1, "modo_kiosk": True})
    assert c.post("/api/tablet-piloto/dispositivos/1/terminal", json={"modo_kiosk": True}).status_code == 200
    monkeypatch.setattr(modulo, "configurar_modo_terminal", lambda *a: None)
    assert c.post("/api/tablet-piloto/dispositivos/1/terminal", json={"modo_kiosk": True}).status_code == 404


def test_regenerar_codigo_ok_404_400(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "regenerar_codigo_pareamento", lambda *a, **kw: {"codigo": "123456"})
    assert c.post("/api/tablet-piloto/dispositivos/1/codigo", json={}).status_code == 200
    monkeypatch.setattr(modulo, "regenerar_codigo_pareamento", lambda *a, **kw: None)
    assert c.post("/api/tablet-piloto/dispositivos/1/codigo", json={}).status_code == 404

    def _ruim(*a, **kw):
        raise ValueError("invalido")

    monkeypatch.setattr(modulo, "regenerar_codigo_pareamento", _ruim)
    assert c.post("/api/tablet-piloto/dispositivos/1/codigo", json={}).status_code == 400


def test_atualizar_dispositivo_ok_404_400(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "atualizar_dispositivo", lambda *a, **kw: {"id": 1})
    assert c.patch("/api/tablet-piloto/dispositivos/1", json={"nome": "x"}).status_code == 200
    monkeypatch.setattr(modulo, "atualizar_dispositivo", lambda *a, **kw: None)
    assert c.patch("/api/tablet-piloto/dispositivos/1", json={"nome": "x"}).status_code == 404

    def _ruim(*a, **kw):
        raise ValueError("nome ruim")

    monkeypatch.setattr(modulo, "atualizar_dispositivo", _ruim)
    assert c.patch("/api/tablet-piloto/dispositivos/1", json={"nome": "x"}).status_code == 400


def test_funcionarios_revogar_ok_e_404(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(
        modulo,
        "registrar_diagnosticos_dispositivo",
        lambda *a, **kw: {"dispositivos": 1},
    )
    r = c.post("/api/tablet-piloto/diagnosticos", json={})
    assert r.status_code == 200

    from servicos import facial_cleanup_service

    monkeypatch.setattr(facial_cleanup_service, "request_facial_cleanup", lambda *a, **kw: {"resultado": {"id": 1}})
    assert c.post("/api/tablet-piloto/funcionarios/1/revogar", json={}).status_code == 200
    monkeypatch.setattr(facial_cleanup_service, "request_facial_cleanup", lambda *a, **kw: {"resultado": None})
    assert c.post("/api/tablet-piloto/funcionarios/1/revogar", json={}).status_code == 404


def test_biometrias_admin_ok_e_400(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "cadastrar_biometria_facial", lambda *a, **kw: {"id": 1})
    assert c.post("/api/tablet-piloto/biometrias", json={"funcionario_id": fid, "foto_data_url": "data:image/jpeg;base64,AAAA"}).status_code == 200

    def _ruim(*a, **kw):
        raise ValueError("foto invalida")

    monkeypatch.setattr(modulo, "cadastrar_biometria_facial", _ruim)
    assert c.post("/api/tablet-piloto/biometrias", json={"funcionario_id": fid}).status_code == 400


def test_biometria_quiosque_ok_e_400(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _nao_admin_web()
    monkeypatch.setattr(modulo, "validar_dispositivo_quiosque_fixo", lambda *a, **kw: True)
    monkeypatch.setattr(modulo, "cadastrar_biometria_facial", lambda *a, **kw: {"id": 1})
    r = c.post("/api/tablet-piloto/biometrias/cadastro-quiosque", json={"foto_data_url": "x"})
    assert r.status_code == 200
    assert "no-store" in r.headers.get("Cache-Control", "")

    def _ruim(*a, **kw):
        raise ValueError("foto invalida")

    monkeypatch.setattr(modulo, "cadastrar_biometria_facial", _ruim)
    r = c.post("/api/tablet-piloto/biometrias/cadastro-quiosque", json={})
    assert r.status_code == 400


def test_divergencia_resolver_ok_404_400(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "resolver_divergencia_mapeamento", lambda *a, **kw: {"id": 1})
    assert c.post("/api/tablet-piloto/divergencias-mapeamento/1/resolver", json={"campo": "entrada1"}).status_code == 200
    monkeypatch.setattr(modulo, "resolver_divergencia_mapeamento", lambda *a, **kw: None)
    assert c.post("/api/tablet-piloto/divergencias-mapeamento/1/resolver", json={"campo": "entrada1"}).status_code == 404

    def _ruim(*a, **kw):
        raise ValueError("campo invalido")

    monkeypatch.setattr(modulo, "resolver_divergencia_mapeamento", _ruim)
    assert c.post("/api/tablet-piloto/divergencias-mapeamento/1/resolver", json={"campo": "x"}).status_code == 400


def test_revisar_batida_ok_404_400_503(monkeypatch):
    import rotas.tablet_rotas as modulo
    from servicos import tablet_piloto_service as svc

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "atualizar_revisao_batida", lambda *a, **kw: {"id": 1})
    assert c.post("/api/tablet-piloto/batidas/1/revisao", json={"status": "aprovada"}).status_code == 200
    monkeypatch.setattr(modulo, "atualizar_revisao_batida", lambda *a, **kw: None)
    assert c.post("/api/tablet-piloto/batidas/1/revisao", json={}).status_code == 404

    def _ruim(*a, **kw):
        raise ValueError("status invalido")

    monkeypatch.setattr(modulo, "atualizar_revisao_batida", _ruim)
    assert c.post("/api/tablet-piloto/batidas/1/revisao", json={}).status_code == 400

    def _fora(*a, **kw):
        raise svc.AplicacaoPontoPrincipalError("fora")

    monkeypatch.setattr(modulo, "atualizar_revisao_batida", _fora)
    assert c.post("/api/tablet-piloto/batidas/1/revisao", json={}).status_code == 503


def test_excluir_batida_ok_e_404(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "excluir_batida", lambda *a, **kw: {"id": 1})
    assert c.delete("/api/tablet-piloto/batidas/1").status_code == 200
    monkeypatch.setattr(modulo, "excluir_batida", lambda *a, **kw: None)
    assert c.delete("/api/tablet-piloto/batidas/1").status_code == 404


def test_comparacao_ok_e_400(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "comparar_com_ponto_oficial", lambda *a, **kw: {"ok": True})
    assert c.get("/api/tablet-piloto/comparacao?mes=1&ano=2026").status_code == 200

    def _ruim(*a, **kw):
        raise ValueError("mes invalido")

    monkeypatch.setattr(modulo, "comparar_com_ponto_oficial", _ruim)
    assert c.get("/api/tablet-piloto/comparacao?mes=x").status_code == 400


def test_mescla_simulacao_ok_e_400(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "simular_mescla_piloto", lambda *a, **kw: {"ok": True})
    assert c.get("/api/tablet-piloto/mescla-simulacao?mes=1&ano=2026").status_code == 200

    def _ruim(*a, **kw):
        raise ValueError("mes invalido")

    monkeypatch.setattr(modulo, "simular_mescla_piloto", _ruim)
    assert c.get("/api/tablet-piloto/mescla-simulacao?mes=x").status_code == 400


def test_mescla_aplicar_ok_e_403(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "aplicar_mescla_controlada_piloto", lambda *a, **kw: None)
    assert c.post("/api/tablet-piloto/mescla-aplicar", json={}).status_code == 200

    def _negado(*a, **kw):
        raise PermissionError("nao autorizado")

    monkeypatch.setattr(modulo, "aplicar_mescla_controlada_piloto", _negado)
    assert c.post("/api/tablet-piloto/mescla-aplicar", json={}).status_code == 403


def test_sync_ok_400_403(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "registrar_sync", lambda *a, **kw: {"id": 1})
    assert c.post("/api/tablet-piloto/sync", json={}).status_code == 200

    def _ruim(*a, **kw):
        raise ValueError("payload invalido")

    monkeypatch.setattr(modulo, "registrar_sync", _ruim)
    assert c.post("/api/tablet-piloto/sync", json={}).status_code == 400

    def _negado(*a, **kw):
        raise PermissionError("nao autorizado")

    monkeypatch.setattr(modulo, "registrar_sync", _negado)
    assert c.post("/api/tablet-piloto/sync", json={}).status_code == 403


def test_resumo_e_sync_log_ok(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "resumo_piloto", lambda: {"batidas": 0})
    assert c.get("/api/tablet-piloto/resumo").status_code == 200
    monkeypatch.setattr(modulo, "listar_sync_logs", lambda limit: [])
    assert c.get("/api/tablet-piloto/sync-log").status_code == 200


def test_apk_historico_e_release_ok(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "listar_apk_historico", lambda **kw: [])
    assert c.get("/api/tablet-piloto/apk-historico").status_code == 200
    monkeypatch.setattr(modulo, "obter_controle_release_apk", lambda: {"versao": "1.0.0"})
    assert c.get("/api/tablet-piloto/apk-release").status_code == 200


def test_apk_release_simulacao_e_aceite_ok(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "registrar_simulacao_release_apk", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(modulo, "obter_controle_release_apk", lambda: {"versao": "1.0.0"})
    assert c.post("/api/tablet-piloto/apk-release/simulacao", json={}).status_code == 200
    monkeypatch.setattr(modulo, "registrar_aceite_release_apk", lambda *a, **kw: {"ok": True})
    assert c.post("/api/tablet-piloto/apk-release/aceite", json={}).status_code == 200

    def _ruim(*a, **kw):
        raise ValueError("payload invalido")

    monkeypatch.setattr(modulo, "registrar_simulacao_release_apk", _ruim)
    assert c.post("/api/tablet-piloto/apk-release/simulacao", json={}).status_code == 400
    monkeypatch.setattr(modulo, "registrar_aceite_release_apk", _ruim)
    assert c.post("/api/tablet-piloto/apk-release/aceite", json={}).status_code == 400


def test_comando_resultado_nao_encontrado(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "registrar_resultado_comando_sincronizacao", lambda *a, **kw: None)
    assert c.post("/api/tablet-piloto/comandos/sincronizacao/token-x/resultado", json={}).status_code == 404
    assert c.post("/api/tablet-piloto/comandos/sincronizacao/1/resultado-id", json={}).status_code == 404


def test_batidas_hoje_ok(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    monkeypatch.setattr(modulo, "listar_quem_bateu_hoje", lambda **kw: {"pessoas": []})
    assert c.get("/api/tablet-piloto/batidas-hoje").status_code == 200


def test_eventos_sse_stream_com_evento(monkeypatch):
    import rotas.tablet_rotas as modulo

    app, fid, c = _admin_web()
    app.config["TABLET_SSE_DURATION_SECONDS"] = 5
    app.config["TABLET_SSE_POLL_SECONDS"] = 0.5
    app.config["TABLET_SSE_HEARTBEAT_SECONDS"] = 5

    monkeypatch.setattr(modulo, "obter_cursor_eventos_batidas", lambda: 0)
    monkeypatch.setattr(
        modulo, "listar_eventos_batidas_desde",
        lambda cursor, limit=50: [{"id": 42, "uuid_batida": "u-sse"}],
    )
    r = c.get("/api/tablet-piloto/eventos")
    body = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "event: batida" in body
    assert '"id":42' in body
