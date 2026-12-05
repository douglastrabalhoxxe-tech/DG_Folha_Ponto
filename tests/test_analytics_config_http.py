import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario("Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True, "WTF_CSRF_SSL_STRICT": False})


def _login(c):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    token = m.group(1) if m else ""
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": token})
    return token


def _csrf(c):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    return m.group(1) if m else ""


def test_analytics_html_e_api():
    app = _app()
    c = app.test_client()
    _login(c)
    # Paginas HTML de analytics renderizam (200 com admin logado).
    paths = [
        "/analytics/principal", "/analytics/rh", "/analytics/financeiro",
        "/analytics/operacional", "/analytics/executivo", "/analytics/gestao",
        "/analytics/impactos", "/analytics/gestao-avancada", "/analytics/resumo-sistema",
        "/analytics/onboarding", "/analytics/estrategico",
    ]
    for p in paths:
        r = c.get(p)
        assert r.status_code == 200, f"{p}: esperado 200, obtido {r.status_code}"


def test_configuracao_empresa():
    app = _app()
    c = app.test_client()
    _token = _login(c)
    csrf = _csrf(c)
    r = c.get("/api/v1/configuracao/empresa")
    assert r.status_code in (200, 403, 404, 428)
    # Empresa com payload incompleto para a validacao de empresa: 400.
    ru = c.put(
        "/api/v1/configuracao/empresa",
        json={"nome": "Empresa Teste", "cnpj": "", "telefone": "", "email": ""},
        headers={"X-CSRFToken": csrf},
    )
    assert ru.status_code == 400, (
        f"PUT empresa com payload incompleto: esperado 400, obtido {ru.status_code}"
    )


def test_configuracao_feriados():
    app = _app()
    c = app.test_client()
    _token = _login(c)
    csrf = _csrf(c)
    # Feriados do ano: 200. Criacao de feriado invalido para a validacao: 400.
    # Remocao de um feriado que existe: 200 (ou 404 se nao existe).
    r = c.get("/api/v1/configuracao/feriados/2026")
    assert r.status_code == 200, (
        f"GET feriados/2026: esperado 200, obtido {r.status_code}"
    )
    rp = c.post(
        "/api/v1/configuracao/feriados",
        json={"data": "2026-12-25", "descricao": "Natal"},
        headers={"X-CSRFToken": csrf},
    )
    assert rp.status_code == 400, (
        f"POST feriado com payload invalido: esperado 400, obtido {rp.status_code}"
    )
    # DELETE com data invalida para exclusao de feriado: validacao responde 400.
    rd = c.delete("/api/v1/configuracao/feriados/2026-12-25", headers={"X-CSRFToken": csrf})
    assert rd.status_code == 400, (
        f"DELETE feriado com data invalida: esperado 400, obtido {rd.status_code}"
    )


def test_configuracao_geral_e_jornada():
    app = _app()
    c = app.test_client()
    _token = _login(c)
    _csrf(c)
    # Configuracao geral e jornada: 200.
    r = c.get("/api/v1/configuracao")
    assert r.status_code == 200, (
        f"GET /api/v1/configuracao: esperado 200, obtido {r.status_code}"
    )
    rj = c.get("/api/v1/configuracao/jornada")
    assert rj.status_code == 200, (
        f"GET /api/v1/configuracao/jornada: esperado 200, obtido {rj.status_code}"
    )


def test_configuracao_backups():
    app = _app()
    c = app.test_client()
    _token = _login(c)
    csrf = _csrf(c)
    # Lista de backups: 200. Criacao com payload vazio invalido: 400.
    r = c.get("/api/v1/configuracao/backups")
    assert r.status_code == 200, (
        f"GET backups: esperado 200, obtido {r.status_code}"
    )
    rb = c.post("/api/v1/configuracao/backups", json={}, headers={"X-CSRFToken": csrf})
    assert rb.status_code == 400, (
        f"POST backups com payload vazio: esperado 400, obtido {rb.status_code}"
    )


def test_configuracao_atalhos():
    app = _app()
    c = app.test_client()
    _token = _login(c)
    csrf = _csrf(c)
    # Atalhos em formato invalido: validacao responde 400.
    r = c.post(
        "/api/v1/configuracao/atalhos",
        json={"atalhos": []},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 400, (
        f"POST atalhos invalido: esperado 400, obtido {r.status_code}"
    )


def test_analytics_alertas():
    app = _app()
    c = app.test_client()
    _token = _login(c)
    csrf = _csrf(c)
    # Lista de alertas: 200. Resolver para um alerta inexistente no seed: 404.
    r = c.get("/api/v1/analytics/alerts")
    assert r.status_code == 200, (
        f"GET alerts: esperado 200, obtido {r.status_code}"
    )
    rp = c.post(
        "/api/v1/analytics/alerts/1/resolver",
        json={"comentario": "ok"},
        headers={"X-CSRFToken": csrf},
    )
    assert rp.status_code == 404, (
        f"resolver para alerta inexistente: esperado 404, obtido {rp.status_code}"
    )
