"""Cobertura de erros e leituras de rotas/tablet_rotas.py."""

import os
import sys
import tempfile
import uuid
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    fid = add_funcionario(
        "Tablet Coverage", "11144477735", "", "", "Operador", 10, "2026-01-01", "Ativo"
    )
    upsert_registro(fid, date.today().isoformat(), "08:00:00", "17:00:00", "", "", "", "", "Trabalho")
    add_usuario("sem.tablet", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    add_usuario("portal.tab", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    add_usuario("portal.noperm", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='sem.tablet'")
        sign_user(conn, int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]))
        sign_user(conn, int(conn.execute("SELECT id FROM usuarios WHERE username='sem.tablet'").fetchone()[0]))
        sign_user(conn, int(conn.execute("SELECT id FROM usuarios WHERE username='portal.tab'").fetchone()[0]))
        sign_user(conn, int(conn.execute("SELECT id FROM usuarios WHERE username='portal.noperm'").fetchone()[0]))
        conn.commit()
    from modelos.usuarios_model import grant_permission

    grant_permission("admin", "tablet.manage")
    grant_permission("portal.tab", "portal.ponto.register")
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}), fid


def _login(c, username="admin", password=os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"]):
    page = c.get("/login").get_data(as_text=True)
    import re

    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert match
    return c.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": match.group(1)},
    )


def _preparar_quiosque(app, *, gps_modo="fixo"):
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        criar_dispositivo,
        listar_dispositivos,
        parear_dispositivo,
    )

    with app.app_context():
        autorizar_funcionario(1)
        dispositivo_criado = criar_dispositivo(
            {
                "nome": "Kiosque Coverage",
                "identificador_unico": "dev-cov",
                "gps_modo": gps_modo,
                "modo_kiosk": True,
            }
        )
        codigo_pareamento = dispositivo_criado["codigo_pareamento"]
        cred = parear_dispositivo(
            {"identificador_unico": "dev-cov", "codigo": codigo_pareamento},
            ip_origem="10.0.0.30",
        )
        did = listar_dispositivos()[0]["id"]
    return cred.get("credencial_dispositivo") or "", did


def test_admin_simple_read_endpoints(monkeypatch):
    app, _fid = _app()
    chave, did = _preparar_quiosque(app)
    c = app.test_client()
    assert _login(c).status_code in (200, 302)

    caminhos = [
        "/tablet/piloto",
        "/api/tablet-piloto/dispositivos",
        "/api/tablet-piloto/funcionarios",
        "/api/tablet-piloto/biometrias",
        "/api/tablet-piloto/batidas",
        "/api/tablet-piloto/batidas-hoje",
        "/api/tablet-piloto/diagnosticos",
        "/api/tablet-piloto/divergencias-mapeamento",
        "/api/tablet-piloto/resumo",
        "/api/tablet-piloto/sync-log",
        "/api/tablet-piloto/apk-historico",
        "/api/tablet-piloto/apk-release",
        "/api/tablet-piloto/comparacao?mes=1&ano=2026",
        "/api/tablet-piloto/mescla-simulacao?mes=1&ano=2026",
    ]
    for path in caminhos:
        r = c.get(path)
        assert r.status_code == 200, (path, r.get_data(as_text=True)[:500])

    # Exemplos controlados de erros de validacao dos endpoints administrativos.
    assert c.post("/api/tablet-piloto/dispositivos", json={}).status_code == 400
    assert c.post("/api/tablet-piloto/dispositivos/99999/comandos/sincronizacao", json={}).status_code in (400, 404, 409, 503)
    assert c.post(
        "/api/tablet-piloto/dispositivos/99999/gps",
        json={"gps_modo": ""},
    ).status_code in (400, 404)
    assert c.post(
        "/api/tablet-piloto/dispositivos/99999/terminal",
        json={"modo_kiosk": "sim"},
    ).status_code == 400
    assert c.post(
        "/api/tablet-piloto/dispositivos/99999/codigo",
        json={"codigo": "1234"},
    ).status_code in (400, 404)
    assert c.patch("/api/tablet-piloto/dispositivos/99999", json={"nome": "Novo"}).status_code in (400, 404)
    assert c.delete("/api/tablet-piloto/dispositivos/99999").status_code in (400, 404)
    assert c.post("/api/tablet-piloto/dispositivos/99999/revogar").status_code in (400, 404)
    assert c.post(
        "/api/tablet-piloto/funcionarios/99999/revogar",
        json={},
    ).status_code in (400, 404)


def test_android_apk_endpoints(monkeypatch):
    app, _fid = _app()
    monkeypatch.setattr("rotas.tablet_rotas.carregar_android_assetlinks", lambda: {"packages": []})
    c = app.test_client()
    r = c.get("/.well-known/assetlinks.json")
    assert r.status_code == 200
    assert c.get("/apk").status_code == 200

    _login(c)
    assert c.get("/tablet/apk/android/download?apk=invalido").status_code == 400
    monkeypatch.setattr(
        "rotas.tablet_rotas.android_apk_info",
        lambda _kind: {"available": False, "path": "", "filename": "", "sha256": "abc", "version": "1.0.0", "version_code": 1, "size_bytes": 1},
    )
    assert c.get("/tablet/apk/android/download?apk=portal").status_code == 404
    assert c.get("/apk").status_code == 404
    assert c.post(
        "/api/tablet-piloto/apk-atualizacao",
        json={"identificador_unico": "x", "chave": "y"},
    ).status_code == 403
    assert c.post(
        "/api/tablet-piloto/apk-atualizacao/download",
        json={"identificador_unico": "x", "chave": "y"},
    ).status_code == 403


def test_apk_and_assetlinks_errors(monkeypatch):
    app, _fid = _app()

    def _raise_os(*args, **kwargs):
        raise OSError("indisponivel")

    monkeypatch.setattr("rotas.tablet_rotas.carregar_android_assetlinks", _raise_os)
    assert app.test_client().get("/.well-known/assetlinks.json").status_code == 503


def _login_portal(c):
    page = c.get("/login").get_data(as_text=True)
    import re

    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert match
    r = c.post(
        "/login",
        data={
            "username": "portal.tab",
            "password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
            "csrf_token": match.group(1),
        },
    )
    assert r.status_code in (302, 303)
    with c.session_transaction() as portal_session:
        assert portal_session.get("logged_in") is True
        assert portal_session.get("username") == "portal.tab"
        assert portal_session.get("sid")


def _portal_headers(c):
    page = c.get("/app/funcionario").get_data(as_text=True)
    import re

    match = re.search(r'name="csrf-token" content="([^"]+)"', page)
    assert match
    return {"X-CSRFToken": match.group(1)}


def test_portal_batida_recibo_and_lote_dto(monkeypatch):
    app, fid = _app()
    chave, _did = _preparar_quiosque(app)
    c = app.test_client()
    _login_portal(c)
    portal_h = _portal_headers(c)
    hoje = datetime.now().isoformat(timespec="seconds")
    base = {
        "identificador_unico": "dev-cov",
        "chave": chave,
        "uuid_batida": str(uuid.uuid4()),
        "data_hora_local": hoje,
        "funcionario_id_sistema": fid,
        "campo": "entrada1",
        "horario": "08:00",
        "validacao_status": "pendente",
        "obra_local": "Obra Coverage",
    }
    r = c.post("/api/tablet-piloto/batidas", json=base, headers=portal_h)
    assert r.status_code == 200, r.get_data(as_text=True)
    batida = (r.get_json(silent=True) or {}).get("batida") or {}
    assert batida.get("uuid_batida") == base["uuid_batida"]
    assert "campo_ponto" in batida

    lote = {
        **base,
        "data_hora_local": (datetime.now() - timedelta(minutes=3)).isoformat(timespec="seconds"),
        "uuid_batida": str(uuid.uuid4()),
        "campo": "saida1",
        "horario": "12:00",
    }
    r = c.post(
        "/api/tablet-piloto/batidas/lote",
        json={
            "identificador_unico": "dev-cov",
            "chave": chave,
            "batidas": [lote],
        },
        headers=portal_h,
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    resultados = (r.get_json(silent=True) or {}).get("resultados") or []
    assert resultados
    assert isinstance(resultados[0].get("batida"), dict)

    r = c.post(
        "/api/tablet-piloto/batidas/recibos",
        json={
            "identificador_unico": "dev-cov",
            "chave": chave,
            "uuid_batida": base["uuid_batida"],
        },
        headers=portal_h,
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    assert (r.get_json(silent=True) or {}).get("batida", {}).get("uuid_batida") == base["uuid_batida"]


def test_error_branches_direcionados(monkeypatch):
    app, fid = _app()
    sid_admin = None
    from tests._cob_helpers import sessao_admin, sid_real

    with app.test_request_context("/x", method="GET"):
        sessao_admin(app)
        sid_admin = True
    assert sid_admin

    def status_direct(value):
        if isinstance(value, tuple):
            return value[1]
        return getattr(value, "status_code", 200)

    def _raise(exc):
        def _inner(*_args, **_kwargs):
            raise exc
        return _inner

    def _admin_context():
        from flask import session
        session.clear()
        session.update(
            {
                "logged_in": True,
                "username": "admin",
                "role": "admin",
                "permissions": [],
                "last_activity": datetime.now().isoformat(),
                "sid": sid_real("admin"),
            }
        )

    def _portal_context(username, with_permission=True):
        from flask import session
        session.clear()
        session.update(
            {
                "logged_in": True,
                "username": username,
                "role": "padrao",
                "permissions": ["portal.ponto.register"] if with_permission else [],
                "funcionario_id": fid,
                "last_activity": datetime.now().isoformat(),
                "sid": sid_real(username),
            }
        )

    vf = app.view_functions

    with app.test_request_context("/x", method="POST", json={}):
        _admin_context()
        monkeypatch.setattr("rotas.tablet_rotas.criar_dispositivo", _raise(ValueError("erro")))
        assert status_direct(vf["api_tablet_dispositivos"]()) == 400

    with app.test_request_context("/x", method="POST", json={}):
        _admin_context()
        monkeypatch.setattr("rotas.tablet_rotas.solicitar_sincronizacao_dispositivo", _raise(__import__("servicos.tablet_piloto_service", fromlist=["ComandoSincronizacaoConflitoError"]).ComandoSincronizacaoConflitoError("conflito")))
        assert status_direct(vf["api_tablet_solicitar_sincronizacao"](999)) == 409

    for view_name, exc, expected in (
        ("api_tablet_resultado_comando_sincronizacao", PermissionError("perm"), 403),
        ("api_tablet_resultado_comando_sincronizacao", __import__("servicos.tablet_piloto_service", fromlist=["ComandoSincronizacaoConflitoError"]).ComandoSincronizacaoConflitoError("conflito"), 409),
        ("api_tablet_resultado_comando_sincronizacao", ValueError("payload"), 400),
        ("api_tablet_resultado_comando_sincronizacao_id", PermissionError("perm"), 403),
        ("api_tablet_resultado_comando_sincronizacao_id", __import__("servicos.tablet_piloto_service", fromlist=["ComandoSincronizacaoConflitoError"]).ComandoSincronizacaoConflitoError("conflito"), 409),
        ("api_tablet_resultado_comando_sincronizacao_id", ValueError("payload"), 400),
    ):
        with app.test_request_context("/x", method="POST", json={}):
            _admin_context()
            monkeypatch.setattr("rotas.tablet_rotas.registrar_resultado_comando_sincronizacao", _raise(exc))
            view = vf[view_name]
            arg = "tok" if view_name.endswith("sincronizacao") else 1
            assert status_direct(view(arg)) == expected

    with app.test_request_context("/x", method="POST", json={}):
        _admin_context()
        monkeypatch.setattr("rotas.tablet_rotas.revogar_dispositivo", lambda _id: False)
        assert status_direct(vf["api_tablet_revogar_dispositivo"](999)) == 404

    with app.test_request_context("/x", method="POST", json={"gps_modo": ""}):
        _admin_context()
        monkeypatch.setattr("rotas.tablet_rotas.configurar_gps_dispositivo", _raise(ValueError("gps")))
        assert status_direct(vf["api_tablet_configurar_gps"](999)) == 400

    with app.test_request_context("/x", method="POST", json={"modo_kiosk": True}):
        _admin_context()
        monkeypatch.setattr("rotas.tablet_rotas.configurar_modo_terminal", lambda *_args: None)
        assert status_direct(vf["api_tablet_configurar_modo_terminal"](999)) == 404

    with app.test_request_context("/x", method="POST", json={"codigo": "x"}):
        _admin_context()
        monkeypatch.setattr("rotas.tablet_rotas.regenerar_codigo_pareamento", _raise(ValueError("codigo")))
        assert status_direct(vf["api_tablet_regenerar_codigo"](999)) == 400

    with app.test_request_context("/x", method="PATCH", json={"nome": "x"}):
        _admin_context()
        monkeypatch.setattr("rotas.tablet_rotas.atualizar_dispositivo", lambda *_args, **_kwargs: None)
        assert status_direct(vf["api_tablet_atualizar_dispositivo"](999)) == 404

    with app.test_request_context("/x", method="DELETE"):
        _admin_context()
        monkeypatch.setattr("rotas.tablet_rotas.excluir_dispositivo", lambda *_args, **_kwargs: None)
        assert status_direct(vf["api_tablet_excluir_dispositivo"](999)) == 404

    with app.test_request_context("/x", method="POST", json={}):
        _admin_context()
        monkeypatch.setattr("rotas.tablet_rotas.autorizar_funcionario", _raise(ValueError("id")))
        assert status_direct(vf["api_tablet_funcionarios"]()) == 400

    with app.test_request_context("/x", method="POST", json={"funcionario_id": fid}):
        _admin_context()

        monkeypatch.setattr(
            "rotas.tablet_rotas.request_facial_cleanup",
            lambda *_args, **_kwargs: {"resultado": None},
            raising=False,
        )
        # O import deste servico ocorre dentro da funcao; protege o caminho real.
        import servicos.facial_cleanup_service as facial_cleanup_service

        monkeypatch.setattr(facial_cleanup_service, "request_facial_cleanup", lambda *_args, **_kwargs: {"resultado": None})
        assert status_direct(vf["api_tablet_revogar_funcionario"](fid)) == 404

    with app.test_request_context("/x", method="POST", json={}):
        monkeypatch.setattr("rotas.tablet_rotas.parear_dispositivo", _raise(PermissionError("codigo")))
        assert status_direct(vf["api_tablet_parear"]()) == 403
        monkeypatch.setattr("rotas.tablet_rotas.parear_dispositivo", _raise(ValueError("payload")))
        assert status_direct(vf["api_tablet_parear"]()) == 400

    with app.test_request_context("/x", method="POST", json={}):
        monkeypatch.setattr("rotas.tablet_rotas.provisionar_kiosk_offline", _raise(PermissionError("offline")))
        assert status_direct(vf["api_tablet_offline_provisionar"]()) == 403
        monkeypatch.setattr("rotas.tablet_rotas.provisionar_kiosk_offline", _raise(ValueError("offline")))
        assert status_direct(vf["api_tablet_offline_provisionar"]()) == 400
        monkeypatch.setattr("rotas.tablet_rotas.provisionar_kiosk_offline", _raise(RuntimeError("offline")))
        assert status_direct(vf["api_tablet_offline_provisionar"]()) == 503

    with app.test_request_context("/x", method="POST", json={}):
        monkeypatch.setattr("rotas.tablet_rotas.obter_modelo_kiosk_offline", _raise(PermissionError("modelo")))
        assert status_direct(vf["api_tablet_offline_modelo"]("x")) == 403
        monkeypatch.setattr("rotas.tablet_rotas.obter_modelo_kiosk_offline", _raise(ValueError("modelo")))
        assert status_direct(vf["api_tablet_offline_modelo"]("x")) == 400
        monkeypatch.setattr("rotas.tablet_rotas.obter_modelo_kiosk_offline", _raise(RuntimeError("modelo")))
        assert status_direct(vf["api_tablet_offline_modelo"]("x")) == 503

    for view_name, func_name, expected in (
        ("api_tablet_batidas_lote", "registrar_lote_batidas", ValueError("lote")),
        ("api_tablet_diagnosticos", "registrar_diagnosticos_dispositivo", PermissionError("diag")),
        ("api_tablet_diagnosticos", "registrar_diagnosticos_dispositivo", ValueError("diag")),
        ("api_tablet_resolver_divergencia_mapeamento", "resolver_divergencia_mapeamento", ValueError("resolver")),
        ("api_tablet_revisar_batida", "atualizar_revisao_batida", ValueError("revisao")),
    ):
        with app.test_request_context("/x", method="POST", json={}):
            _admin_context()
            monkeypatch.setattr(f"rotas.tablet_rotas.{func_name}", _raise(expected))
            arg = 1 if view_name not in {"api_tablet_batidas_lote", "api_tablet_diagnosticos"} else None
            r = vf[view_name](arg) if arg is not None else vf[view_name]()
            assert status_direct(r) in (400, 403)

    with app.test_request_context("/x", method="POST", json={}):
        _admin_context()
        monkeypatch.setattr(
            "rotas.tablet_rotas.atualizar_revisao_batida",
            _raise(__import__("servicos.tablet_piloto_service", fromlist=["AplicacaoPontoPrincipalError"]).AplicacaoPontoPrincipalError("ponto")),
        )
        assert status_direct(vf["api_tablet_revisar_batida"](1)) == 503


def test_unique_exception_idempotente_and_portal_sessions(monkeypatch):
    app, fid = _app()
    vf = app.view_functions

    def _status(value):
        if isinstance(value, tuple):
            return value[1]
        return getattr(value, "status_code", 200)

    def _portal(username, valid=True):
        from flask import session

        from modelos.sessoes_model import create_session

        sid = (
            create_session(
                username,
                funcionario_id=fid,
                ip="127.0.0.1",
                user_agent="teste-portal-tablet",
                channel="web",
            )
            if valid
            else "sid-invalido"
        )
        session.clear()
        session.update(
            {
                "logged_in": True,
                "username": username,
                "role": "padrao",
                "permissions": ["portal.ponto.register"] if username == "portal.tab" else [],
                "funcionario_id": fid,
                "last_activity": datetime.now().isoformat(),
                "sid": sid,
            }
        )

    with app.test_request_context("/", method="POST", json={}):
        _portal("portal.tab", valid=False)
        assert _status(vf["api_tablet_batidas"]()) == 401

    with app.test_request_context("/", method="POST", json={}):
        _portal("portal.noperm", valid=True)
        assert _status(vf["api_tablet_batidas"]()) == 403

    with app.test_request_context("/", method="POST", json={}):
        from flask import session

        from tests._cob_helpers import sid_real

        session.clear()
        session.update({
            "logged_in": True,
            "username": "sem.tablet",
            "role": "padrao",
            "permissions": [],
            "sid": sid_real("sem.tablet"),
            "last_activity": datetime.now().isoformat()
        })
        assert _status(vf["api_tablet_resumo"]()) == 403

    chamadas = []

    def _race_resolver(payload, **_kwargs):
        chamadas.append(payload)
        if len(chamadas) == 1:
            raise Exception("UNIQUE constraint failed: uuid_batida")
        return {"uuid_batida": "u-UNIQUE", "status_revisao": "pendente"}

    with app.test_request_context("/", method="POST", json={"uuid_batida": "u"}):
        from flask import session

        session.clear()
        session.update({"logged_in": False})
        monkeypatch.setattr("rotas.tablet_rotas.registrar_batida", _race_resolver)
        r = vf["api_tablet_batidas"]()
        assert r.status_code == 200
        assert r.get_json(silent=True)["batida"]["uuid_batida"] == "u-UNIQUE"


def test_demo_mode_and_device_apk_edges(monkeypatch):
    app, _fid = _app()
    chave, _did = _preparar_quiosque(app)

    monkeypatch.setenv("FOLHA_PONTO_DEMO_MODE", "1")
    c = app.test_client()
    r = c.get("/tablet/ponto")
    assert r.status_code == 200
    assert "demonstrativo" in r.get_data(as_text=True).lower()

    headers = {"X-Device-Id": "dev-cov", "X-Device-Credential": chave}
    assert c.get("/api/tablet-piloto/biometrias/1/foto", headers=headers).status_code == 404
    assert c.get("/api/tablet-piloto/funcionarios/1/foto", headers=headers).status_code == 404

    monkeypatch.setattr(
        "rotas.tablet_rotas.android_apk_info",
        lambda _kind: {"available": False, "path": "", "filename": "", "sha256": "abc", "version": "1.0.0", "version_code": 1, "size_bytes": 1},
    )
    r = c.post(
        "/api/tablet-piloto/apk-atualizacao",
        json={
            "identificador_unico": "dev-cov",
            "chave": chave,
            "app_version_code": "invalido",
        },
    )
    assert r.status_code == 200
    assert c.post(
        "/api/tablet-piloto/apk-atualizacao/download",
        json={"identificador_unico": "dev-cov", "chave": chave},
    ).status_code == 404
