"""Cobertura das rotas de ponto, notificacoes, configuracao/backup e monitoramento."""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _ambiente():
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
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

    # /api/ponto e /api/ponto/* sao legadas aposentadas (404); /ponto (HTML) 200.
    for p in ("/api/ponto", "/api/ponto/1/2026/1"):
        r = c.get(p)
        assert r.status_code == 404, f"{p}: esperado 404 (aposentada), obtido {r.status_code}"
    r = c.get("/ponto")
    assert r.status_code == 200, f"/ponto (HTML): esperado 200, obtido {r.status_code}"

    # /api/ponto/marcacao-historico tambem e' legada aposentada (404).
    r = c.get("/api/ponto/marcacao-historico?funcionario_id=1&data=2026-01-05")
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )

    # POSTs em APIs legadas /api/ponto e /api/ponto/import/preview: aposentadas.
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
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )

    r2 = c.post(
        "/api/ponto/import/preview",
        data={"csrf_token": csrf, "conteudo": "nome;data;entrada\nA;05/01/2026;08:00"},
        headers=h,
    )
    assert r2.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r2.status_code}"
    )


def test_notificacoes_dashboard():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # /api/notificacoes, /api/dashboard e /api/notificacoes/dispensar sao
    # legadas aposentadas (404 intencional).
    r = c.get("/api/notificacoes")
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )
    r2 = c.get("/api/dashboard")
    assert r2.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r2.status_code}"
    )
    r3 = c.post(
        "/api/notificacoes/dispensar",
        json={"chave": "sintetica"},
        headers=h,
    )
    assert r3.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r3.status_code}"
    )


def test_backup_e_restore_config():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # Criacao de backup: aceita para processamento assincrono (202).
    r = c.post("/api/v1/configuracao/backups", json={}, headers=h)
    assert r.status_code == 202, (
        f"POST backups: esperado 202 (enfileirado), obtido {r.status_code}"
    )

    # Lista de backups: 200.
    rl = c.get("/api/v1/configuracao/backups", headers=h)
    assert rl.status_code == 200, (
        f"GET backups: esperado 200, obtido {rl.status_code}"
    )

    # /api/v1/configuracao/backups/restaurar NAO existe (404); a rota real de
    # restore e' /api/v1/configuracao/backups/<filename>/restore.
    rr = c.post(
        "/api/v1/configuracao/backups/restaurar",
        json={"arquivo": "/tmp/inexistente-sintetico.db"},
        headers=h,
    )
    assert rr.status_code == 404, (
        f"rota de restore inexistente: esperado 404, obtido {rr.status_code}"
    )


def test_empresa_e_config_crud():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # Empresa salva com payload valido: 200. GET da empresa: 200.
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
    assert r.status_code == 200, (
        f"PUT empresa valida: esperado 200, obtido {r.status_code}"
    )

    r2 = c.get("/api/v1/configuracao/empresa", headers=h)
    assert r2.status_code == 200, (
        f"GET empresa: esperado 200, obtido {r2.status_code}"
    )


def test_jobs_config():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # /api/v1/configuracao/jobs responde 200; o job 1 NAO existe no seed (404).
    for p, esperado in (
        ("/api/v1/configuracao/jobs", 200),
        ("/api/v1/configuracao/jobs/1", 404),
    ):
        r = c.get(p, headers=h)
        assert r.status_code == esperado, (
            f"{p}: esperado {esperado}, obtido {r.status_code}"
        )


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
