"""Cobertura de rotas/funcionarios_rotas.py — helpers puros, APIs do portal e negações."""

import os
import re
import sys
import tempfile
from datetime import date as _date

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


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
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    fid = add_funcionario(
        "Ana Func", "11144477735", "", "", "Analista", 50,
        "2026-01-01", "Ativo", tipo_pagamento="hora", assinatura_digital_ativa=1,
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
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
    token = _csrf_fresco(c, ("/dashboard", "/funcionarios"))
    return app, fid, _CsrfClient(c, token)


def _padrao_web():
    app, fid = _app_com_funcionario()
    from modelos.usuarios_model import add_usuario, grant_permission

    with app.app_context():
        add_usuario("func.user", "SenhaForte1", "padrao")
        grant_permission("func.user", "ponto.view")
    c = app.test_client()
    _login_web(c, "func.user")
    token = _csrf_fresco(c, ("/conta/seguranca",))
    return app, fid, _CsrfClient(c, token)


def _portal_web(app, fid):
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("func.portal", "SenhaForte1", "padrao", fid)
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='func.portal'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        grant_permission("func.portal", "portal.ponto.register")
    c = app.test_client()
    page = c.get("/app/funcionario/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/app/funcionario/login",
        data={"username": "func.portal", "password": "SenhaForte1", "csrf_token": m.group(1)},
    )
    token = _csrf_fresco(c, ("/app/funcionario",))
    return _CsrfClient(c, token)


# ============================================================================
# A) Helpers puros
# ============================================================================
def test_to_int_to_float_casos():
    from rotas.funcionarios_rotas import _to_float, _to_int

    assert _to_int("42") == 42
    assert _to_int(None) == 0
    assert _to_int("", 7) == 7
    assert _to_float("3.5") == 3.5
    assert _to_float(None) == 0.0
    try:
        _to_int(object())
        raise AssertionError("deveria levantar TypeError")
    except TypeError:
        pass
    try:
        _to_float(object())
        raise AssertionError("deveria levantar TypeError")
    except TypeError:
        pass


def test_record_record_list_decorated():
    import sqlite3 as _sqlite3

    from rotas.funcionarios_rotas import _decorated_days, _record, _record_list

    assert _record(None) == {}
    assert _record({"a": 1}) == {"a": 1}
    assert _record("lixo") == {}

    conn = _sqlite3.connect(":memory:")
    conn.row_factory = _sqlite3.Row
    row = conn.execute("SELECT 1 AS a, 2 AS b").fetchone()
    assert _record(row) == {"a": 1, "b": 2}

    assert _record_list(None) == []
    assert _record_list("lixo") == []
    assert _record_list([{"x": 1}, "lixo"]) == [{"x": 1}, {}]
    assert _decorated_days(None) == []
    assert _decorated_days("lixo") == []


# ============================================================================
# B) APIs do portal — período inválido, admin, contexto
# ============================================================================
def test_portal_home_periodo_invalido_400():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    assert c.get("/api/portal/home?mes=99&ano=2026").status_code == 400
    assert c.get("/api/portal/home?mes=13").status_code == 400
    assert c.get("/api/portal/home?ano=1999").status_code == 400


def test_portal_home_mes_espelho_admin_403():
    app, fid, c = _admin_web()
    assert c.get("/api/portal/home").status_code == 403
    assert c.get("/api/portal/mes").status_code == 403
    assert c.get("/api/portal/espelho").status_code == 403
    assert c.get("/api/portal/banco-horas").status_code == 403
    assert c.get("/api/portal/perfil").status_code == 403
    assert c.get("/api/portal/onboarding").status_code == 403


def test_portal_home_contexto_none_404(monkeypatch):
    import rotas.funcionarios_rotas as modulo

    app, fid = _app_com_funcionario()
    monkeypatch.setattr(modulo, "_build_funcionario_app_context", lambda *a, **kw: None)
    c = _portal_web(app, fid)
    assert c.get("/api/portal/home").status_code == 404
    assert c.get("/api/portal/mes").status_code == 404


def test_portal_home_mes_espelho_portal_200():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    today = __import__("datetime").date.today()
    assert c.get(f"/api/portal/home?mes={today.month}&ano={today.year}").status_code == 200
    assert c.get(f"/api/portal/mes?mes={today.month}&ano={today.year}").status_code == 200
    assert c.get(f"/api/portal/espelho?mes={today.month}&ano={today.year}").status_code == 200
    assert c.get(f"/api/portal/banco-horas?mes={today.month}&ano={today.year}").status_code == 200
    assert c.get("/api/portal/perfil").status_code == 200
    assert c.get("/api/portal/onboarding").status_code == 200


def test_portal_espelho_valor_oculto_com_permissao():
    app, fid = _app_com_funcionario()
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("func.portal", "SenhaForte1", "padrao", fid)
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='func.portal'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        grant_permission("func.portal", "portal.month_value.hide")
        grant_permission("func.portal", "portal.ponto.register")

    c = app.test_client()
    page = c.get("/app/funcionario/login").get_data(as_text=True)
    import re as _re

    m = _re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/app/funcionario/login",
        data={"username": "func.portal", "password": "SenhaForte1", "csrf_token": m.group(1)},
    )
    today = __import__("datetime").date.today()
    r = c.get(f"/api/portal/espelho?mes={today.month}&ano={today.year}")
    assert r.status_code == 200
    payload = r.get_json() or {}
    resumo = payload.get("resumo") or {}
    # O espelho esconde o valor final para quem tem a permissão de ocultar
    assert "valor_final" not in resumo
    assert "valor_final_num" not in resumo


# ============================================================================
# C) Páginas /app do portal — 302 sem sessão
# ============================================================================
def test_app_pages_sem_sessao_redirecionam_302():
    app, fid = _app_com_funcionario()
    c = app.test_client()
    for path in (
        "/app/funcionario",
        "/app/funcionario/mes",
        "/app/funcionario/preferencias",
        "/app/funcionario/contestacoes",
        "/app/funcionario/espelho",
        "/app/funcionario/perfil",
        "/meu-ponto",
    ):
        r = c.get(path)
        assert r.status_code == 302, f"{path} -> {r.status_code}"


def test_app_home_funcionario_nao_encontrado_404(monkeypatch):
    import rotas.funcionarios_rotas as modulo

    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    monkeypatch.setattr(modulo, "get_funcionario", lambda *a, **kw: None)
    r = c.get("/app/funcionario")
    assert r.status_code == 404
    r = c.get("/app/funcionario/mes")
    assert r.status_code == 404
    r = c.get("/app/funcionario/perfil")
    assert r.status_code == 404
    r = c.get("/app/funcionario/contestacoes")
    assert r.status_code == 404


# ============================================================================
# D) Avisos do portal — negações
# ============================================================================
def test_avisos_portal_padrao_403():
    app, fid, c = _padrao_web()
    assert c.get("/avisos-portal").status_code == 403
    assert c.get("/api/avisos-portal").status_code == 403


def test_avisos_portal_portal_403():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    assert c.get("/avisos-portal").status_code == 302  # isolado no portal
    assert c.get("/api/avisos-portal").status_code == 403


def test_avisos_portal_admin_200():
    app, fid, c = _admin_web()
    assert c.get("/avisos-portal").status_code == 200
    r = c.get("/api/avisos-portal")
    assert r.status_code == 200


# ============================================================================
# E) Listagem de funcionários — admin 200
# ============================================================================
def test_api_funcionarios_list_admin_200():
    app, fid, c = _admin_web()
    assert c.get("/api/funcionarios").status_code == 200
    assert c.get("/api/funcionarios_list").status_code == 200


# ============================================================================
# B) Helpers puros — lote 2
# ============================================================================

def test_portal_login_limit_sem_limiter():
    from rotas import funcionarios_rotas

    original = funcionarios_rotas.get_limiter
    funcionarios_rotas.get_limiter = lambda: None
    try:
        def _view():
            return "ok"

        assert funcionarios_rotas._portal_login_limit(_view) is _view
    finally:
        funcionarios_rotas.get_limiter = original


def test_portal_apk_preference_status_codigo_invalido():
    from rotas.funcionarios_rotas import _portal_apk_preference_status

    result = _portal_apk_preference_status(None, "1.0.0", "abc")
    assert result["identified"] is False
    assert result["installed_version_code"] == 0


def test_fmt_pct_app_invalido():
    from rotas.funcionarios_rotas import _fmt_pct_app

    assert _fmt_pct_app("abc") == "0%"


def test_short_time_falta():
    from rotas.funcionarios_rotas import _short_time

    assert _short_time("FALTA") == "FALTA"
    assert _short_time("falta") == "FALTA"
    assert _short_time("00:00") == ""
    assert _short_time("08:00:30") == "08:00"
    assert _short_time("") == ""


def _day(**overrides):
    base = {
        "data": "2026-01-05",
        "dia": 5,
        "dia_str": "05",
        "e1": "08:00",
        "s1": "12:00",
        "e2": "13:00",
        "s2": "18:00",
        "e3": "",
        "s3": "",
        "falta_t1": False,
        "falta_t2": False,
        "falta_t3": False,
        "status_dia": "Trabalho",
        "is_weekend": False,
        "total": "08:00",
        "total_min": 480,
    }
    base.update(overrides)
    return base



def test_decorate_app_day_falta_turno():
    from rotas.funcionarios_rotas import _decorate_app_day

    day = _day(e1="", s1="", falta_t1=True, e2="", s2="")
    result = _decorate_app_day(day, _date(2026, 1, 10), "hora")
    assert result["status_key"] == "falta"
    assert result["any_falta_turno"] is True


def test_decorate_app_day_em_andamento():
    from rotas.funcionarios_rotas import _decorate_app_day

    day = _day(e2="13:00", s2="", data=_date.today().isoformat())
    result = _decorate_app_day(day, _date.today(), "hora")
    assert result["status_key"] == "em-andamento"


def test_decorate_app_day_mensalista_sem_horario_fixo_none():
    from rotas.funcionarios_rotas import _decorate_app_day

    # tipo_pagamento inexistente -> horario_fixo_aplicavel None -> compat: False
    day = _day(e2="", s2="")
    result = _decorate_app_day(day, _date(2026, 1, 10), "hora", None)
    assert result["horario_fixo_aplicavel"] is False


def test_decorate_app_day_mensalista():
    from rotas.funcionarios_rotas import _decorate_app_day

    day = _day(e2="", s2="")
    result = _decorate_app_day(day, _date(2026, 1, 10), "mensal", True)
    assert result["horario_fixo_aplicavel"] is True


def test_build_portal_api_payload_sem_context():
    from rotas.funcionarios_rotas import _build_portal_api_payload

    assert _build_portal_api_payload(None, view="home") is None


# ============================================================================
# C) Helpers de contexto de gestor / CLT — lote 2
# ============================================================================

def _gestor_web():
    """Usuário padrao com funcionarios.manage (não-admin)."""
    app, fid = _app_com_funcionario()
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("func.gestor", "SenhaForte1", "padrao")
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='func.gestor'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        grant_permission("func.gestor", "funcionarios.manage")
    c = app.test_client()
    _login_web(c, "func.gestor")
    token = _csrf_fresco(c, ("/conta/seguranca", "/dashboard"))
    return app, fid, _CsrfClient(c, token)


def _portal_clt_web():
    """Funcionario CLT mensalista com usuario do portal vinculado."""
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    with app.app_context():
        fid = add_funcionario(
            "CLT Meu Func", "52998224725", "", "", "Analista", 5000.0,
            "2026-01-01", "Ativo", tipo_pagamento="mensal", salario_mensal=5000.0,
            assinatura_digital_ativa=1,
        )
        add_usuario("func.clt", "SenhaForte1", "padrao", fid)
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='func.clt'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        grant_permission("func.clt", "portal.ponto.register")
    c = app.test_client()
    page = c.get("/app/funcionario/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/app/funcionario/login",
        data={"username": "func.clt", "password": "SenhaForte1", "csrf_token": m.group(1)},
    )
    token = _csrf_fresco(c, ("/app/funcionario",))
    return app, fid, _CsrfClient(c, token)


# ============================================================================
# D) Portal: páginas sem fid / funcionario inexistente — lote 2
# ============================================================================

def test_app_pages_padrao_sem_funcionario_redirecionam():
    app, fid = _app_com_funcionario()
    from modelos.usuarios_model import add_usuario, grant_permission

    with app.app_context():
        add_usuario("func.nofid", "SenhaForte1", "padrao")
        grant_permission("func.nofid", "ponto.view")
    c = app.test_client()
    _login_web(c, "func.nofid")
    for url in (
        "/app/funcionario",
        "/app/funcionario/mes",
        "/app/funcionario/preferencias",
        "/app/funcionario/contestacoes",
        "/app/funcionario/espelho",
        "/app/funcionario/perfil",
        "/app/funcionario/ponto",
        "/meu-ponto",
    ):
        r = c.get(url)
        assert r.status_code == 302, (url, r.status_code)


def test_app_pages_funcionario_inexistente_404(monkeypatch):
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    monkeypatch.setattr("rotas.funcionarios_rotas.get_funcionario", lambda *a, **kw: None)
    for url in (
        "/app/funcionario",
        "/app/funcionario/mes",
        "/app/funcionario/preferencias",
        "/app/funcionario/contestacoes",
        "/app/funcionario/espelho",
        "/app/funcionario/ponto",
        "/meu-ponto",
    ):
        r = c.get(url)
        assert r.status_code == 404, (url, r.status_code)


def test_apk_download_indisponivel_404(monkeypatch):
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    monkeypatch.setattr(
        "servicos.android_apk_service.android_apk_info",
        lambda _: {"available": False},
    )
    r = c.get("/app/funcionario/apk/android/download")
    assert r.status_code == 404


def test_portal_contestacoes_detalhe_de_outro_funcionario():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    from datetime import date

    from modelos.contestacao_model import criar_contestacao
    from modelos.funcionarios_model import add_funcionario

    with app.app_context():
        fid2 = add_funcionario(
            "Outra Pessoa", "52998224725", "", "", "Cargo", 10,
            "2026-01-01", "Ativo", tipo_pagamento="hora",
        )
        hoje = date.today()
        item = criar_contestacao(fid2, hoje.month, hoje.year, "motivo sintetico valido")
    r = c.get(f"/app/funcionario/contestacoes?id={item['id']}")
    assert r.status_code == 200


def test_portal_perfil_com_assinatura_aceita():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    from datetime import datetime

    from nucleo.database import get_conn

    mes, ano = datetime.now().month, datetime.now().year
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO assinaturas_espelho_ponto (
                funcionario_id, mes, ano, assinatura_hash, assinado_por,
                assinado_role, assinado_em, ip_address, user_agent, observacao,
                autenticacao_metodo, autenticacao_hash, foto_hash, foto_path,
                dispositivo_info, termo_versao, termo_aceito_em
            ) VALUES (?, ?, ?, 'hash', 'func.portal', 'padrao', '2026-11-13T08:00:00',
                      '203.0.113.7', 'pytest', 'aceite sintetico',
                      'session_challenge_mais_foto_biometrica', 'hash2',
                      'hash3', '', '{}', 'v1', '2026-11-13T08:00:00')
            ON CONFLICT(funcionario_id, mes, ano) DO UPDATE SET assinado_em=excluded.assinado_em
            """,
            (fid, mes, ano),
        )
        conn.commit()
    r = c.get("/app/funcionario/perfil")
    assert r.status_code == 200


def test_api_portal_perfil_sem_funcionario_404(monkeypatch):
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    monkeypatch.setattr("rotas.funcionarios_rotas.get_funcionario", lambda *a, **kw: None)
    r = c.get("/api/portal/perfil")
    assert r.status_code == 404


# ============================================================================
# E) Portal: justificativas CLT com anexo
# ============================================================================

def _anexo(nome="atestado.png", conteudo=None):
    import io

    return (
        io.BytesIO(conteudo or (b"\x89PNG\r\n\x1a\n" + b"\xde\xad\xbe\xef" * 16)),
        nome,
        "image/png",
    )


def test_portal_justificativa_decrypt_falha_fallback_nome(monkeypatch):
    app, fid, c = _portal_clt_web()
    import nucleo.field_crypto as field_crypto

    # funcionario lido sem caminho de decriptacao; o decrypt falha so no anexo
    monkeypatch.setattr(
        "rotas.funcionarios_rotas.get_funcionario",
        lambda *a, **kw: {
            "id": fid,
            "nome": "Ana CLT",
            "tipo_pagamento": "mensal",
            "cnpj_terceirizado": "",
        },
    )

    def _decrypt(*a, **kw):
        raise RuntimeError("crypto off")

    monkeypatch.setattr(field_crypto, "decrypt_text", _decrypt)

    import servicos.analytics_service as analytics_module

    monkeypatch.setattr(
        analytics_module.AnalyticsService,
        "criar_justificativa",
        lambda self, payload, **kw: {"ok": True, "id": 1},
    )
    data = {"data": "2026-11-10", "descricao": "Motivo sintetico de teste", "tipo": "atestado"}
    r = c.post(
        "/api/portal/justificativas",
        data={**data, "anexo": _anexo()},
        content_type="multipart/form-data",
    )
    assert r.status_code in (200, 201)


def test_portal_justificativa_nome_unico_invalido_400(monkeypatch):
    app, fid, c = _portal_clt_web()
    import nucleo.anexos_seguranca as anexos_module

    class _Falha(anexos_module.AnexoInvalido):
        pass

    def _nome_unico(*a, **kw):
        raise anexos_module.AnexoInvalido("nome invalido")

    monkeypatch.setattr(anexos_module, "nome_unico", _nome_unico)
    data = {"data": "2026-11-10", "descricao": "Motivo sintetico de teste", "tipo": "atestado"}
    r = c.post(
        "/api/portal/justificativas",
        data={**data, "anexo": _anexo()},
        content_type="multipart/form-data",
    )
    assert r.status_code == 400


def test_portal_justificativa_conteudo_invalido_400(monkeypatch):
    app, fid, c = _portal_clt_web()
    import nucleo.anexos_seguranca as anexos_module

    def _validar(*a, **kw):
        raise anexos_module.AnexoInvalido("conteudo invalido")

    monkeypatch.setattr(anexos_module, "validar_conteudo", _validar)
    data = {"data": "2026-11-10", "descricao": "Motivo sintetico de teste", "tipo": "atestado"}
    r = c.post(
        "/api/portal/justificativas",
        data={**data, "anexo": _anexo()},
        content_type="multipart/form-data",
    )
    assert r.status_code == 400


def test_portal_justificativa_resultado_erro_400(monkeypatch):
    app, fid, c = _portal_clt_web()
    import servicos.analytics_service as analytics_module

    monkeypatch.setattr(
        analytics_module.AnalyticsService,
        "criar_justificativa",
        lambda self, payload, **kw: {"erro": "sem vagas"},
    )
    r = c.post(
        "/api/portal/justificativas",
        json={"data": "2026-11-10", "descricao": "Motivo sintetico de teste", "tipo": "atestado"},
    )
    assert r.status_code == 400


# ============================================================================
# F) Avisos do portal: push/emissao e limpeza — lote 2
# ============================================================================

def test_avisos_push_broadcast_falha_individual_ok(monkeypatch):
    app, fid = _app_com_funcionario()
    _, _, c = _admin_web()

    def _notify(*a, **kw):
        raise RuntimeError("push off")

    monkeypatch.setattr("servicos.push_notification_service.notify_funcionario", _notify)
    r = c.post(
        "/api/avisos-portal",
        json={"titulo": "Aviso sintetico", "corpo": "Corpo do aviso sintetico", "destinatario": "todos"},
    )
    assert r.status_code == 200


def test_avisos_push_individual_falha_externa_ok(monkeypatch):
    app, fid = _app_com_funcionario()
    _, _, c = _admin_web()

    def _notify(*a, **kw):
        raise RuntimeError("push off")

    monkeypatch.setattr("servicos.push_notification_service.notify_funcionario", _notify)
    r = c.post(
        "/api/avisos-portal",
        json={
            "titulo": "Aviso sintetico",
            "corpo": "Corpo do aviso sintetico",
            "destinatario": "funcionario",
            "funcionario_id": fid,
        },
    )
    assert r.status_code == 200


def test_avisos_emit_event_falha_ok(monkeypatch):
    app, fid = _app_com_funcionario()
    _, _, c = _admin_web()

    def _emit(*a, **kw):
        raise RuntimeError("eventos off")

    monkeypatch.setattr("servicos.system_events_service.emit_event", _emit)
    r = c.post(
        "/api/avisos-portal",
        json={"titulo": "Aviso sintetico", "corpo": "Corpo do aviso sintetico", "destinatario": "todos"},
    )
    assert r.status_code == 200


def test_avisos_admin_portal_employee_403():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    assert c.get("/api/avisos-portal").status_code == 403


def test_avisos_item_portal_employee_403():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    assert c.put("/api/avisos-portal/1", json={"titulo": "x"}).status_code == 403
    assert c.delete("/api/avisos-portal/1").status_code == 403


def test_avisos_item_padrao_sem_permissao_403():
    _, _, c = _padrao_web()
    assert c.put("/api/avisos-portal/1", json={"titulo": "x"}).status_code == 403


def test_avisos_desativar_limpeza_falha_ok(monkeypatch):
    app, fid = _app_com_funcionario()
    _, _, c = _admin_web()
    from modelos.avisos_rh_model import criar_aviso

    with app.app_context():
        aviso = criar_aviso("Aviso sintetico de TI", "Corpo do aviso sintetico de TI", ativo=True)
    aid = int(aviso["id"])

    def _excluir(*a, **kw):
        raise RuntimeError("falha na limpeza")

    monkeypatch.setattr(
        "servicos.push_notification_service.excluir_notificacoes_por_aviso",
        _excluir,
    )
    r = c.put(f"/api/avisos-portal/{aid}", json={"ativo": False})
    assert r.status_code == 200


# ============================================================================
# G) APIs administrativas de funcionários
# ============================================================================

def test_api_funcionarios_sem_permissao_vazio():
    _, _, c = _padrao_web()
    r = c.get("/api/funcionarios")
    assert r.status_code == 200
    assert r.get_json() == []


def test_api_funcionarios_post_put_delete_padrao_403():
    _, fid, c = _padrao_web()
    assert c.post("/api/funcionarios", json={"nome": "X"}).status_code == 403
    assert c.put("/api/funcionarios", json={"id": fid}).status_code == 403
    assert c.delete("/api/funcionarios", json={"id": fid}).status_code == 403


def test_api_funcionarios_post_login_role_admin_deny():
    app, fid, c = _gestor_web()
    r = c.post(
        "/api/funcionarios",
        json={
            "nome": "Novo Admin",
            "login_username": "novo.admin",
            "login_password": "SenhaForte1",
            "login_role": "admin",
        },
    )
    assert r.status_code == 403


def test_api_funcionarios_put_edit_login_role_admin_deny():
    app, fid, c = _gestor_web()
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        add_usuario("func.target", "SenhaForte1", "padrao")
        from nucleo.database import get_conn

        with get_conn() as conn:
            target_id = int(conn.execute("SELECT id FROM usuarios WHERE username='func.target'").fetchone()[0])
    r = c.put(
        "/api/funcionarios",
        json={
            "id": fid,
            "nome": "Ana Gestora",
            "edit_login_id": target_id,
            "edit_login_username": "func.target",
            "edit_login_role": "admin",
        },
    )
    assert r.status_code == 403


def test_api_funcionarios_put_login_role_admin_deny():
    app, fid, c = _gestor_web()
    r = c.put(
        "/api/funcionarios",
        json={
            "id": fid,
            "nome": "Ana Gestora",
            "login_username": "outro.admin",
            "login_password": "SenhaForte1",
            "login_role": "admin",
        },
    )
    assert r.status_code == 403


def test_api_funcionarios_post_foto_remover_e_foto_info(monkeypatch):
    app, fid, c = _admin_web()

    monkeypatch.setattr(
        "rotas.funcionarios_rotas.salvar_foto_funcionario",
        lambda fid, foto: {"path": "/tmp/sintetico.png", "mimetype": "image/png"},
    )
    monkeypatch.setattr(
        "servicos.tablet_piloto_service.sincronizar_biometria_com_foto_funcionario",
        lambda *a, **kw: None,
    )
    r = c.post("/api/funcionarios", json={"nome": "Foto Func", "cpf": "", "foto_data_url": "data:image/png;base64,AAAA"})
    assert r.status_code == 200
    assert r.get_json()["foto"]["path"] == "/tmp/sintetico.png"

    r = c.post("/api/funcionarios", json={"nome": "Foto Remover", "cpf": "", "foto_remover": 1})
    assert r.status_code == 200


def test_api_funcionarios_put_foto_remover(monkeypatch):
    app, fid, c = _admin_web()
    r = c.put("/api/funcionarios", json={"id": fid, "nome": "Ana Func", "foto_remover": 1})
    assert r.status_code == 200


def test_api_funcionarios_foto_bytes_invalido_500(monkeypatch):
    app, fid, c = _admin_web()
    monkeypatch.setattr(
        "rotas.funcionarios_rotas.ler_foto_funcionario",
        lambda fid: {"data": "texto-nao-bytes", "mimetype": "image/png"},
    )
    r = c.get(f"/api/funcionarios/{fid}/foto")
    assert r.status_code == 500


def test_api_funcionarios_foto_foto_invalida_400(monkeypatch):
    app, fid, c = _admin_web()

    def _salvar(*a, **kw):
        raise ValueError("foto invalida")

    monkeypatch.setattr("rotas.funcionarios_rotas.salvar_foto_funcionario", _salvar)
    r = c.post(f"/api/funcionarios/{fid}/foto", json={"foto_data_url": "data:image/png;base64,AAAA"})
    assert r.status_code == 400


# ============================================================================
# H) Banco de horas — políticas e ajuste
# ============================================================================

def test_banco_horas_politica_validade_invalida_400():
    app, fid, c = _admin_web()
    r = c.put(
        "/api/v1/configuracao/time-bank-policy",
        json={"tipo_acordo": "individual", "validade_meses": 99},
    )
    assert r.status_code == 400


def test_banco_horas_ajuste_permission_error_403(monkeypatch):
    app, fid, c = _admin_web()

    def _add(*a, **kw):
        raise PermissionError("fora do escopo")

    monkeypatch.setattr("servicos.banco_horas_service.add_ajuste", _add)
    r = c.post(
        f"/api/funcionarios/{fid}/banco-horas/ajustes",
        json={"mes": 11, "ano": 2026, "minutos": 60},
    )
    assert r.status_code == 403


def test_banco_horas_ajuste_validacao_400(monkeypatch):
    app, fid, c = _admin_web()

    def _add(*a, **kw):
        raise ValueError("minutos invalidos")

    monkeypatch.setattr("servicos.banco_horas_service.add_ajuste", _add)
    r = c.post(
        f"/api/funcionarios/{fid}/banco-horas/ajustes",
        json={"mes": 11, "ano": 2026, "minutos": 0},
    )
    assert r.status_code == 400


# ============================================================================
# I) Vales ciência do portal — registrar com erro
# ============================================================================

def test_portal_vales_ciencia_registrar_erro_400(monkeypatch):
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)

    def _registrar(*a, **kw):
        raise ValueError("vale invalido")

    monkeypatch.setattr("modelos.ciencia_vales_model.registrar_ciencia_vale", _registrar)
    r = c.post(
        "/api/portal/vales/ciencia",
        json={"vale_id": 1, "aceito": True, "mes": 11, "ano": 2026},
    )
    assert r.status_code == 400


def test_portal_onboarding_registrar_erro_400(monkeypatch):
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)

    def _registrar(*a, **kw):
        raise ValueError("acao invalida")

    monkeypatch.setattr("modelos.portal_onboarding_model.registrar_decisao_onboarding", _registrar)
    r = c.post("/api/portal/onboarding", json={"acao": "concluir"})
    assert r.status_code == 400


# ============================================================================
# J) Portal-employee guards via chamada direta às views — lote 2
# ============================================================================

def test_avisos_views_portal_employee_direto():
    from flask import session

    from modelos.sessoes_model import create_session

    app, fid = _app_com_funcionario()
    _portal_web(app, fid)  # cria o usuario func.portal vinculado a fid

    with app.app_context():
        sid = create_session(
            "func.portal",
            funcionario_id=fid,
            ip="127.0.0.1",
            user_agent="teste-cob",
            channel="web",
        )

    with app.test_request_context("/avisos-portal"):
        session.clear()
        session.update(
            {
                "logged_in": True,
                "username": "func.portal",
                "role": "padrao",
                "permissions": ["portal.ponto.register"],
                "funcionario_id": fid,
                "sid": sid,
            }
        )
        view = app.view_functions["avisos_portal_page"]
        r = view()
        assert getattr(r, "status_code", 302) in (302, 403)

        view = app.view_functions["api_avisos_portal_admin"]
        r = view()
        assert getattr(r, "status_code", None) is None or r.status_code in (302, 403)

        view = app.view_functions["api_avisos_portal_item"]
        r = view(1)
        assert getattr(r, "status_code", None) is None or r.status_code in (302, 403)


def test_api_portal_onboarding_nao_autenticado_401():
    app, fid = _app_com_funcionario()
    from modelos.usuarios_model import add_usuario, grant_permission

    with app.app_context():
        add_usuario("func.nofid2", "SenhaForte1", "padrao")
        grant_permission("func.nofid2", "ponto.view")
    c = app.test_client()
    _login_web(c, "func.nofid2")
    r = c.get("/api/portal/onboarding")
    assert r.status_code == 401


def test_api_portal_espelho_sem_funcionario_404(monkeypatch):
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    monkeypatch.setattr("rotas.funcionarios_rotas._build_funcionario_app_context", lambda *a, **kw: None)
    r = c.get("/api/portal/espelho")
    assert r.status_code == 404


def test_api_funcionarios_criar_analytics_falha_ok(monkeypatch):
    app, fid, c = _admin_web()

    def _enfileirar(**kw):
        raise RuntimeError("fila fora do ar")

    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service.enqueue_analytics_refresh",
        _enfileirar,
    )
    r = c.post("/api/funcionarios", json={"nome": "Sem Fila Func", "cpf": ""})
    assert r.status_code == 200


def test_app_perfil_funcionario_inexistente_404(monkeypatch):
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)

    from modelos.funcionarios_model import get_funcionario as real_get

    func = real_get(fid)
    calls = {"n": 0}

    def _get(*a, **kw):
        calls["n"] += 1
        # a primeira chamada (contexto do app) encontra o funcionario;
        # a segunda (perfil readonly) nao encontra
        return func if calls["n"] == 1 else None

    monkeypatch.setattr("rotas.funcionarios_rotas.get_funcionario", _get)
    r = c.get("/app/funcionario/perfil")
    assert r.status_code == 404


def test_meu_ponto_mes_invalido_redirect():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    r = c.get("/meu-ponto?mes=99&ano=2026")
    assert r.status_code == 302


def test_portal_justificativa_unlink_falha_silenciosa(monkeypatch):
    import pathlib

    app, fid, c = _portal_clt_web()
    import nucleo.anexos_seguranca as anexos_module

    def _validar(*a, **kw):
        raise anexos_module.AnexoInvalido("conteudo invalido")

    monkeypatch.setattr(anexos_module, "validar_conteudo", _validar)
    monkeypatch.setattr(pathlib.Path, "unlink", lambda *a, **kw: (_ for _ in ()).throw(OSError("locked")))
    data = {"data": "2026-11-10", "descricao": "Motivo sintetico de teste", "tipo": "atestado"}
    r = c.post(
        "/api/portal/justificativas",
        data={**data, "anexo": _anexo()},
        content_type="multipart/form-data",
    )
    assert r.status_code == 400


def test_resolve_funcionario_app_fid_sem_fid():
    from flask import session

    app, fid = _app_com_funcionario()
    with app.test_request_context("/"):
        session.clear()
        session.update({"logged_in": True, "username": "x", "role": "padrao", "permissions": [], "sid": "fake"})
        from rotas.funcionarios_rotas import _resolve_funcionario_app_fid

        fid2, denied = _resolve_funcionario_app_fid(None)
        assert fid2 is None and denied is not None
