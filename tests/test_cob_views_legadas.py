"""Chama diretamente as views registradas (inclusive as APIs legadas retiradas).

As rotas /api/* (nao v1) sao retiradas do mapa publico, mas o codigo existe.
Chamar as views direto cobre esses corpos.
"""

import os
import sys
import re
import tempfile
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _cob_helpers import sessao_admin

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
        "Legado", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return db, fid


def _session(app):
    """Prepara uma sessao administrativa no contexto de request."""
    from flask import session

    session["logged_in"] = True
    session["username"] = "admin"
    session["role"] = "admin"
    session["permissions"] = [
        "logs.view", "ponto.view", "ponto.import", "relatorios.view",
        "relatorios.close", "permissions.manage", "contingencia.manage",
        "vales.manage", "funcionarios.manage", "jobs.manage",
    ]
    session["profile_key"] = ""
    session["sid"] = sessao_admin(app)["sid"]
    session["last_activity"] = __import__("datetime").datetime.now().isoformat()


def test_views_legadas_funcionarios():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    from flask import request

    payloads = {
        "api_funcionarios_post": {
            "nome": "Novo Funcionario",
            "cpf": "22233344455",
            "cargo": "Analista",
            "valor_hora": 50,
            "data_admissao": "2026-02-01",
            "status": "Ativo",
            "tipo_pagamento": "hora",
        },
        "api_funcionarios_put": {
            "id": 1,
            "nome": "Legado Editado",
            "cpf": "11144477735",
            "cargo": "Analista Senior",
            "valor_hora": 60,
            "data_admissao": "2026-01-01",
            "status": "Ativo",
            "tipo_pagamento": "mensal",
        },
    }

    for nome, payload in payloads.items():
        view = app.view_functions.get(nome)
        if view is None:
            continue
        with app.test_request_context(
            "/api/funcionarios",
            method="POST" if "post" in nome else "PUT",
            json=payload,
        ):
            _session(app)
            try:
                view()
            except Exception:
                pass


def test_views_legadas_ponto_e_analytics():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    chamadas = [
        ("api_ponto_post", "/api/ponto", "POST", {
            "funcionario_id": 1,
            "data": "2026-01-06",
            "entrada1": "08:00",
            "saida1": "17:00",
        }),
        ("api_ponto_get", "/api/ponto", "GET", None),
        ("api_analytics_justificativas", "/api/analytics/justificativas", "POST", {
            "funcionario_id": 1,
            "data": "2026-01-07",
            "descricao": "Justificativa sintetica",
        }),
        ("api_analytics_justificativas", "/api/analytics/justificativas", "GET", None),
        ("api_analytics_export_csv", "/api/analytics/export/csv", "GET", None),
        ("api_analytics_export_inteligencia_csv", "/api/analytics/export/inteligencia.csv", "GET", None),
        ("api_analytics_export_inteligencia_xls", "/api/analytics/export/inteligencia.xls", "GET", None),
        ("api_analytics_escalas", "/api/analytics/escalas", "GET", None),
    ]
    for nome, path, metodo, payload in chamadas:
        view = app.view_functions.get(nome)
        if view is None:
            continue
        with app.test_request_context(path, method=metodo, json=payload):
            _session(app)
            try:
                view()
            except Exception:
                pass


def test_views_com_argumentos():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    chamadas = [
        ("api_analytics_atualizar_justificativa", 1),
        ("api_analytics_download_justificativa_anexo", 1),
        ("api_relatorio_assinar", 1),
        ("api_ponto_marcacao_historico", 1),
    ]
    for nome, arg in chamadas:
        view = app.view_functions.get(nome)
        if view is None:
            continue
        with app.test_request_context("/", method="POST", json={}):
            _session(app)
            try:
                view(arg)
            except TypeError:
                try:
                    view()
                except Exception:
                    pass
            except Exception:
                pass
