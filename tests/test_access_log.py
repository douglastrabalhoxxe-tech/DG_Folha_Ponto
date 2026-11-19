"""Cobertura do log de acesso opcional (FOLHA_PONTO_ACCESS_LOG).

O log existe para diagnosticar rajadas externas que chegam ao servidor
(p.ex. outro PC via Tailscale abrindo a aplicação em rajada). Registra
method, path, status, duração e remote — sem query string.
"""

import logging
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def test_access_log_registra_request_quando_habilitado(monkeypatch, caplog):
    monkeypatch.setenv("FOLHA_PONTO_ACCESS_LOG", "1")

    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": True})

    with app.test_client() as client, caplog.at_level(logging.INFO, logger="app"):
        response = client.get("/health")

    assert response.status_code == 200
    access_records = [
        record for record in caplog.records if record.message.startswith("access method=")
    ]
    assert access_records, "esperava ao menos um registro de access"
    message = access_records[0].message
    assert "method=GET" in message
    assert "path=/health" in message
    assert "status=200" in message
    assert "remote=" in message


def test_access_log_ausente_quando_desabilitado(monkeypatch, caplog):
    monkeypatch.delenv("FOLHA_PONTO_ACCESS_LOG", raising=False)

    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": True})

    with app.test_client() as client, caplog.at_level(logging.INFO, logger="app"):
        response = client.get("/health")

    assert response.status_code == 200
    assert not [
        record for record in caplog.records if record.message.startswith("access method=")
    ]
