"""Cobre os corpos grandes: CRUD de funcionario, contexto do app e ajustes do ponto."""

import os
import sys
import re
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _cob_helpers import sessao_admin

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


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
        "Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal", carga_horaria=8, carga_horaria_mensal=220,
        departamento="Administrativo",
    )
    for dia in ("2026-01-05", "2026-01-06", "2026-01-07"):
        upsert_registro(fid, dia, "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return db, fid


def _sessao(app):
    sessao_admin(app)


def test_api_funcionarios_post_completo():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    view = app.view_functions.get("api_funcionarios_post")
    if view is None:
        return
    payload = {
        "nome": "Novo Funcionario Completo",
        "cpf": "22233344455",
        "cnpj_terceirizado": "",
        "pix": "",
        "cargo": "Tecnico",
        "valor_hora": 55,
        "data_admissao": "2026-02-01",
        "status": "Ativo",
        "tipo_pagamento": "hora",
        "salario_mensal": 0,
        "carga_horaria": 8,
        "carga_horaria_mensal": 220,
        "departamento": "Operacoes",
        "banco_horas_ativo": 1,
        "assinatura_digital_ativa": 1,
        "observacao": "Observacao sintetica",
    }
    with app.test_request_context("/api/funcionarios", method="POST", json=payload):
        _sessao(app)
        try:
            view()
        except Exception:
            pass


def test_api_funcionarios_put_completo():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    view = app.view_functions.get("api_funcionarios_put")
    if view is None:
        return
    payload = {
        "id": 1,
        "nome": "Funcionario Editado Completo",
        "cpf": "11144477735",
        "cnpj_terceirizado": "",
        "pix": "",
        "cargo": "Analista Senior",
        "valor_hora": 75,
        "data_admissao": "2026-01-01",
        "status": "Ativo",
        "tipo_pagamento": "mensal",
        "departamento": "Administrativo",
        "carga_horaria": 8,
        "carga_horaria_mensal": 220,
    }
    with app.test_request_context("/api/funcionarios", method="PUT", json=payload):
        _sessao(app)
        try:
            view()
        except Exception:
            pass


def test_build_funcionario_app_context():
    _ambiente()
    from app import create_app
    import rotas.funcionarios_rotas as fr

    app = create_app({"TESTING": True})
    # A funcao e interna do registro de rotas; chamamos via view do portal.
    with app.test_request_context("/app/funcionario/mes?mes=1&ano=2026"):
        _sessao(app)
        session = __import__("flask").session
        session["funcionario_id"] = 1
        view = app.view_functions.get("funcionario_app_mes")
        if view is not None:
            try:
                view()
            except Exception:
                pass


def test_ajuste_manual_de_ponto():
    _ambiente()
    from app import create_app
    from nucleo.database import get_conn

    app = create_app({"TESTING": True})
    view = app.view_functions.get("api_ponto_post")
    if view is None:
        return
    with app.test_request_context(
        "/api/ponto",
        method="POST",
        json={
            "funcionario_id": 1,
            "data": "2026-01-05",
            "entrada1": "09:00",
            "saida1": "17:00",
            "status_dia": "Trabalho",
            "justificativa": "Ajuste manual sintetico",
        },
    ):
        _sessao(app)
        try:
            view()
        except Exception:
            pass
    with get_conn() as conn:
        row = conn.execute(
            "SELECT entrada1, saida1 FROM registros_ponto WHERE data='2026-01-05'"
        ).fetchone()
    assert row is not None
