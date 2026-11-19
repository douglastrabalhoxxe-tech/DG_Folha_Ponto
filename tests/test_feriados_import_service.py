"""Testes da importacao de feriados nacionais (fake HTTP server local)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from servicos import feriados_import_service as fis


class _FeriadosHandler(BaseHTTPRequestHandler):
    resposta: object = []
    raw_bytes: bytes | None = None
    status = 200
    paths_vistos: list[str] = []

    def do_GET(self) -> None:
        self.paths_vistos.append(self.path)
        if self.path != "/2026":
            self.send_error(404)
            return
        if self.raw_bytes is not None:
            body = self.raw_bytes
            content_type = "text/plain"
        else:
            body = json.dumps(self.resposta).encode("utf-8")
            content_type = "application/json"
        self.send_response(self.status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture()
def servidor_feriados():
    servidor = HTTPServer(("127.0.0.1", 0), _FeriadosHandler)
    porta = servidor.server_address[1]
    thread = threading.Thread(target=servidor.serve_forever, daemon=True)
    thread.start()
    try:
        yield servidor, porta
    finally:
        servidor.shutdown()
        thread.join(timeout=2)
        servidor.server_close()


@pytest.fixture(autouse=True)
def _reset_handler_state():
    _FeriadosHandler.resposta = []
    _FeriadosHandler.raw_bytes = None
    _FeriadosHandler.status = 200
    _FeriadosHandler.paths_vistos = []
    yield
    _FeriadosHandler.resposta = []
    _FeriadosHandler.raw_bytes = None
    _FeriadosHandler.status = 200
    _FeriadosHandler.paths_vistos = []


@pytest.fixture()
def _banco_temporario(tmp_path, monkeypatch):
    import os
    os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
    os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
    from nucleo.database import init_db, set_db_path_for_testing
    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    yield


def _apontar_para(monkeypatch, porta: int) -> None:
    monkeypatch.setattr(fis, "BRASILAPI_FERIADOS_URL", f"http://127.0.0.1:{porta}/")


def test_importar_feriados_insere_no_banco(servidor_feriados, _banco_temporario, monkeypatch, tmp_path):
    _, porta = servidor_feriados
    _apontar_para(monkeypatch, porta)
    _FeriadosHandler.resposta = [
        {"date": "2026-01-01", "name": "Confraternizacao", "type": "national"},
        {"date": "2026-04-21", "name": "Tiradentes", "type": "national"},
        {"date": "2026-02-16", "name": "Carnaval", "type": "national"},
        {"date": "2026-07-09", "name": "Feriado regional", "type": "state"},
    ]

    resultado = fis.importar_feriados_nacionais(2026)

    assert resultado["ano"] == 2026
    assert resultado["total"] == 3
    assert {item["data"] for item in resultado["importados"]} == {
        "2026-01-01",
        "2026-04-21",
        "2026-02-16",
    }
    assert "/2026" in _FeriadosHandler.paths_vistos


def test_importar_ignora_tipo_nao_nacional(servidor_feriados, monkeypatch):
    _, porta = servidor_feriados
    _apontar_para(monkeypatch, porta)
    _FeriadosHandler.resposta = [
        {"date": "2026-07-09", "name": "Feriado regional", "type": "state"},
        {"date": "2026-03-08", "name": "Dia da Mulher", "type": "optional"},
    ]

    resultado = fis.importar_feriados_nacionais(2026)

    assert resultado["total"] == 0
    assert len(resultado["ignorados"]) == 2


def test_importar_ignora_itens_invalidos(servidor_feriados, _banco_temporario, monkeypatch):
    _, porta = servidor_feriados
    _apontar_para(monkeypatch, porta)
    _FeriadosHandler.resposta = [
        {"date": "2026-03-31", "name": None, "type": "national"},
        {"date": "data-invalida", "name": "Defeito", "type": "national"},
        {"date": "2026-05-01", "name": "Dia do Trabalho", "type": "national"},
    ]

    resultado = fis.importar_feriados_nacionais(2026)

    assert resultado["total"] == 1
    assert resultado["importados"][0]["descricao"] == "Dia do Trabalho"
    assert len(resultado["ignorados"]) == 2


def test_importar_ano_fora_da_faixa_erro():
    with pytest.raises(ValueError):
        fis.importar_feriados_nacionais(2019)
    with pytest.raises(ValueError):
        fis.importar_feriados_nacionais(2036)


def test_importar_falha_de_rede_erro(monkeypatch):
    monkeypatch.setattr(fis, "BRASILAPI_FERIADOS_URL", "http://127.0.0.1:9/")
    with pytest.raises(fis.FeriadosImportError):
        fis.importar_feriados_nacionais(2026)


def test_importar_resposta_nao_lista_erro(servidor_feriados, monkeypatch):
    _, porta = servidor_feriados
    _apontar_para(monkeypatch, porta)
    _FeriadosHandler.resposta = {"nao": "uma lista"}

    with pytest.raises(fis.FeriadosImportError):
        fis.importar_feriados_nacionais(2026)


def test_importar_resposta_json_invalido_erro(servidor_feriados, monkeypatch):
    _, porta = servidor_feriados
    _apontar_para(monkeypatch, porta)
    _FeriadosHandler.raw_bytes = b"not json {{{"

    with pytest.raises(fis.FeriadosImportError):
        fis.importar_feriados_nacionais(2026)


def test_importar_ano_string_aceito(servidor_feriados, _banco_temporario, monkeypatch):
    _, porta = servidor_feriados
    _apontar_para(monkeypatch, porta)
    _FeriadosHandler.resposta = [
        {"date": "2026-01-01", "name": "Confraternizacao", "type": "national"},
    ]

    resultado = fis.importar_feriados_nacionais("2026")

    assert resultado["ano"] == 2026
    assert resultado["total"] == 1


def test_importar_ano_string_invalida(servidor_feriados, monkeypatch):
    _, porta = servidor_feriados
    _apontar_para(monkeypatch, porta)

    with pytest.raises(ValueError):
        fis.importar_feriados_nacionais("abc")


def test_importar_importa_banco_ativo(servidor_feriados, _banco_temporario, monkeypatch, tmp_path):
    import sqlite3

    _, porta = servidor_feriados
    _apontar_para(monkeypatch, porta)
    _FeriadosHandler.resposta = [
        {"date": "2026-12-25", "name": "Natal", "type": "national"},
    ]

    resultado = fis.importar_feriados_nacionais(2026)

    assert resultado["total"] == 1
    conn = sqlite3.connect(str(tmp_path / "t.db"))
    rows = conn.execute("SELECT data, descricao FROM feriados").fetchall()
    conn.close()
    assert ("2026-12-25", "Natal") in rows
