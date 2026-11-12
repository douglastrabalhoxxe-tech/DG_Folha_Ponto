"""Cobertura das rotas de ponto, notificacoes, configuracao/backup e monitoramento."""

import os
import sys
import re
import tempfile
import io

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _ambiente():
    from nucleo.database import set_db_path_for_testing, init_db, get_conn
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return db, fid


def _csrf(c):
    for path in ("/funcionarios", "/configuracoes", "/login"):
        body = c.get(path).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m:
            return m.group(1)
    return ""


def _login(c):
    token = _csrf(c)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": token},
    )
    return _csrf(c)


def test_rotas_ponto():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    for p in ("/api/ponto", "/ponto", "/api/ponto/1/2026/1"):
        r = c.get(p)
        assert r.status_code != 500, p

    r = c.get("/api/ponto/marcacao-historico?funcionario_id=1&data=2026-01-05")
    assert r.status_code != 500

    r = c.post(
        "/api/ponto",
        json={
            "funcionario_id": 1,
            "data": "2026-01-06",
            "entrada1": "08:00",
            "saida1": "17:00",
            "status_dia": "Trabalho",
        },
        headers=h,
    )
    assert r.status_code != 500

    r2 = c.post(
        "/api/ponto/import/preview",
        data={"csrf_token": csrf, "conteudo": "nome;data;entrada\nA;05/01/2026;08:00"},
        headers=h,
    )
    assert r2.status_code != 500


def test_notificacoes_dashboard():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    r = c.get("/api/notificacoes")
    assert r.status_code != 500
    r2 = c.get("/api/dashboard")
    assert r2.status_code != 500
    r3 = c.post(
        "/api/notificacoes/dispensar",
        json={"chave": "sintetica"},
        headers=h,
    )
    assert r3.status_code != 500


def test_backup_e_restore_config():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    r = c.post("/api/v1/configuracao/backups", json={}, headers=h)
    assert r.status_code != 500

    rl = c.get("/api/v1/configuracao/backups", headers=h)
    assert rl.status_code != 500

    # caminho de restore invalido
    rr = c.post(
        "/api/v1/configuracao/backups/restaurar",
        json={"arquivo": "/tmp/inexistente-sintetico.db"},
        headers=h,
    )
    assert rr.status_code != 500


def test_empresa_e_config_crud():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    r = c.put(
        "/api/v1/configuracao/empresa",
        json={
            "nome": "Empresa Sintetica",
            "cidade": "Sao Paulo",
            "estado": "SP",
            "cor_cabecalho": "#123456",
            "tamanho_fonte": 11,
        },
        headers=h,
    )
    assert r.status_code != 500

    r2 = c.get("/api/v1/configuracao/empresa", headers=h)
    assert r2.status_code != 500


def test_jobs_config():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    for p in ("/api/v1/configuracao/jobs", "/api/v1/configuracao/jobs/1"):
        r = c.get(p, headers=h)
        assert r.status_code != 500, p


def test_monitoring_servico():
    _ambiente()
    from servicos.monitoring_service import (
        build_operational_readiness_snapshot,
        build_technical_audit_summary,
        runtime_monitor,
    )

    with _app_context():
        assert build_operational_readiness_snapshot() is not None
        assert build_technical_audit_summary() is not None
        assert runtime_monitor.get_external_dependencies_status() is not None


def _app_context():
    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app.app_context()
