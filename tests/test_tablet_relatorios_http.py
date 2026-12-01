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
    from modelos.ponto_model import upsert_registro
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario("Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    return create_app({"TESTING": True}), fid


def _login(c):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    csrf = m.group(1) if m else ""
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": csrf})
    return csrf


def test_rotas_tablet_html():
    app, fid = _app()
    c = app.test_client()
    _login(c)
    esperados = {
        "/tablet/ponto": 200,               # pagina do kiosque
        "/tablet/piloto": 302,              # admin do piloto redireciona
        "/apk": 200,                        # download do APK
        "/.well-known/assetlinks.json": 200,  # Asset Links
    }
    for p, esperado in esperados.items():
        r = c.get(p)
        assert r.status_code == esperado, (
            f"{p}: esperado {esperado}, obtido {r.status_code}"
        )


def test_rotas_tablet_api_get():
    app, fid = _app()
    c = app.test_client()
    _login(c)
    # APIs legadas /api/tablet-piloto/* estao aposentadas (404 intencional).
    paths = [
        "/api/tablet-piloto/dispositivos",
        "/api/tablet-piloto/funcionarios",
        "/api/tablet-piloto/funcionarios-terminal",
    ]
    for p in paths:
        r = c.get(p)
        assert r.status_code == 404, f"{p}: esperado 404 (aposentada), obtido {r.status_code}"


def test_rotas_tablet_api_post():
    app, fid = _app()
    c = app.test_client()
    csrf = _login(c)
    payload = {
        "csrf_token": csrf,
        "nome": "Tablet Teste",
        "identificador_unico": "dev-http-001",
        "local_instalacao": "Obra",
        "gps_modo": "sempre",
        "chave": "1234",
        "funcionario_id": fid,
    }
    # POSTs em APIs legadas /api/tablet-piloto/*: aposentadas (404).
    r = c.post("/api/tablet-piloto/dispositivos", json=payload, headers={"X-CSRFToken": csrf})
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )
    rp = c.post(
        "/api/tablet-piloto/funcionarios",
        json={**payload, "funcionario_id": fid},
        headers={"X-CSRFToken": csrf},
    )
    assert rp.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {rp.status_code}"
    )


def test_relatorios_html():
    app, fid = _app()
    c = app.test_client()
    _login(c)
    # Paginas HTML: redirecionam para a troca obrigatoria de senha do 1o boot.
    for p in ("/relatorios", "/relatorios/fechamento", "/aceites-eletronicos"):
        r = c.get(p)
        assert r.status_code == 302, f"{p}: esperado 302 (troca de senha), obtido {r.status_code}"


def test_relatorio_imprimir():
    app, fid = _app()
    c = app.test_client()
    _login(c)
    # Tambem redireciona para a troca obrigatoria de senha do 1o boot (302).
    r = c.get(f"/relatorio/imprimir/{fid}/1/2026")
    assert r.status_code == 302, (
        f"esperado 302 (troca de senha), obtido {r.status_code}"
    )


def test_relatorios_api():
    app, fid = _app()
    c = app.test_client()
    _login(c)
    # APIs legadas /api/relatorio/* estao aposentadas (404 intencional).
    paths = [
        "/api/relatorio/termo-ciencia",
        "/api/relatorio/aceites-eletronicos",
        "/api/relatorio/fechamento/pacote",
        "/api/relatorio/fechamento-guiado",
    ]
    for p in paths:
        r = c.get(p)
        assert r.status_code == 404, f"{p}: esperado 404 (aposentada), obtido {r.status_code}"


def test_apis_relatorio_por_funcionario():
    app, fid = _app()
    c = app.test_client()
    _login(c)
    rotas = sorted(
        {
            str(r.rule)
            for r in app.url_map.iter_rules()
            if "GET" in r.methods and str(r.rule).startswith("/api/relatorio")
        }
    )
    falhas = []
    for rule in rotas:
        path = re.sub(r"<[^>]+>", str(fid), rule)
        try:
            r = c.get(path)
            if r.status_code == 500:
                falhas.append(path)
        except Exception as e:
            falhas.append(f"{path}: {type(e).__name__}")
    assert not falhas, f"Relatorios com 500: {falhas}"
