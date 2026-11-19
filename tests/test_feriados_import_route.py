"""Testes HTTP da rota de importacao de feriados nacionais (fake HTTP local)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from servicos import feriados_import_service as fis
from tests.test_config_rotas_cobertura import (
    _CsrfClient,
    _admin_web,
    _csrf_fresco,
)


class _FeriadosHandler(BaseHTTPRequestHandler):
    resposta = []

    def do_GET(self) -> None:
        if self.path != "/2026":
            self.send_error(404)
            return
        body = json.dumps(self.resposta).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture()
def servidor_feriados(monkeypatch):
    servidor = HTTPServer(("127.0.0.1", 0), _FeriadosHandler)
    porta = servidor.server_address[1]
    thread = threading.Thread(target=servidor.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(fis, "BRASILAPI_FERIADOS_URL", f"http://127.0.0.1:{porta}/")
    _FeriadosHandler.resposta = [
        {"date": "2026-01-01", "name": "Confraternizacao", "type": "national"},
        {"date": "2026-04-21", "name": "Tiradentes", "type": "national"},
    ]
    try:
        yield servidor
    finally:
        servidor.shutdown()
        thread.join(timeout=2)
        servidor.server_close()


def test_importar_feriados_admin_sucesso(servidor_feriados, monkeypatch):
    app, client = _admin_web()

    r = client.post("/api/v1/configuracao/feriados/importar", json={"ano": 2026})

    assert r.status_code == 201
    payload = r.get_json()
    assert payload["data"]["total"] == 2
    assert {item["data"] for item in payload["data"]["importados"]} == {
        "2026-01-01",
        "2026-04-21",
    }


def test_importar_feriados_ano_invalido(servidor_feriados):
    app, client = _admin_web()

    r = client.post("/api/v1/configuracao/feriados/importar", json={"ano": "abc"})

    assert r.status_code == 400


def test_importar_feriados_rede_falha(servidor_feriados, monkeypatch):
    app, client = _admin_web()
    monkeypatch.setattr(fis, "BRASILAPI_FERIADOS_URL", "http://127.0.0.1:9/")

    r = client.post("/api/v1/configuracao/feriados/importar", json={"ano": 2026})

    assert r.status_code == 502


def test_importar_feriados_sem_permissao():
    from modelos.usuarios_model import add_usuario, grant_permission
    from tests.test_config_rotas_cobertura import _login_web

    app = None
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing
    import tempfile

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": True})
    with app.app_context():
        add_usuario("cfg.semperm", "SenhaForte1", "padrao")
        grant_permission("cfg.semperm", "ponto.view")
    c = app.test_client()
    _login_web(c, "cfg.semperm")
    token = _csrf_fresco(c, ("/conta/seguranca",))
    client = _CsrfClient(c, token)

    r = client.post("/api/v1/configuracao/feriados/importar", json={"ano": 2026})

    assert r.status_code in (302, 403)
