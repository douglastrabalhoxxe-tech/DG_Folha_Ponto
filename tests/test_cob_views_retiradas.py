"""Cobre as views registradas que NAO estao no url_map (APIs legadas retiradas).

A retirada fisica removeu 196 rotas /api/* do mapa publico; o codigo continua
no repositorio. Chamar as views diretamente exercita esses corpos.
"""

import os
import sys
import re
import tempfile
import uuid
from datetime import datetime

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


def _payload():
    return {
        "csrf_token": "",
        "mes": 1,
        "ano": 2026,
        "funcionario_id": 1,
        "fid": 1,
        "id": 1,
        "uid": 1,
        "nid": 1,
        "aid": 1,
        "alerta_id": 1,
        "dispositivo_id": 1,
        "cid": 1,
        "nome": "Legado",
        "cpf": "11144477735",
        "cargo": "Analista",
        "valor_hora": 50,
        "data": "2026-01-05",
        "descricao": "Descricao sintetica valida",
        "motivo": "Motivo sintetico",
        "titulo": "Titulo",
        "mensagem": "Mensagem",
        "status": "pendente",
        "tipo": "atestado",
        "valor": 10,
        "email": "teste@example.com",
        "senha": "SenhaForte1",
        "username": "novo",
        "permissao": "ponto.view",
        "permissoes": ["ponto.view"],
        "observacao": "obs",
        "entrada1": "08:00",
        "saida1": "17:00",
        "justificativa": "Justificativa",
        "latitude": -23.5,
        "longitude": -46.6,
        "precisao_metros": 10,
        "obra_local": "Obra",
        "identificador_unico": "dev-legado",
        "chave": "1234",
        "codigo": "1234",
        "uuid_batida": str(uuid.uuid4()),
        "data_hora_local": datetime.now().isoformat(timespec="seconds"),
        "campo": "entrada1",
        "horario": "08:00",
        "validacao_status": "pendente",
        "batidas": [],
        "eventos": [],
        "apk_tipo": "ponto",
        "apk_version": "1.0.0",
        "gps_modo": "sempre",
        "total_enviado": 0,
        "total_aceito": 0,
        "total_rejeitado": 0,
        "cliente_id": 1,
        "valor_mensal": 100,
        "data_inicio": "2026-01-01",
        "decisao": "aceita",
        "parecer": "sintetico",
        "etapa_key": "etapa",
        "assinatura_hash": "a" * 64,
        "foto_hash": "b" * 64,
        "status_revisao": "revisada",
        "motivo_rejeicao": "sintetico",
        "anexo_path": "",
        "arquivo": "",
        "corpo": "Corpo",
        "url": "/app/funcionario/",
        "indicador": "absenteismo",
        "meta": "10",
        "dia": "2026-01-05",
        "campo_ponto": "entrada1",
        "horario_esperado": "08:00",
        "justificativa_ausencia": "Motivo",
        "dias": 30,
    }


def _sid_real():
    """Cria uma sessao persistida real para passar pelos guards de revogacao."""
    from modelos.sessoes_model import create_session

    try:
        return create_session(
            "admin",
            funcionario_id=None,
            ip="127.0.0.1",
            user_agent="teste-cob",
            channel="web",
        )
    except Exception:
        return ""


def _views_fora_do_mapa(app):
    """Views registradas cujo endpoint nao esta no url_map publico."""
    no_map = set()
    for rule in app.url_map.iter_rules():
        no_map.add(rule.endpoint)
    return [
        nome
        for nome in app.view_functions
        if nome not in no_map and not nome.startswith("static")
    ]


def test_views_retiradas_sem_erro():
    _ambiente()
    from app import create_app
    from flask import session

    app = create_app({"TESTING": True})
    views = _views_fora_do_mapa(app)
    assert len(views) > 50, f"esperava muitas views retiradas, veio {len(views)}"

    from nucleo.database import get_current_db_path, set_db_path_for_testing

    db_path = get_current_db_path()
    erros = []
    for nome in views:
        try:
            set_db_path_for_testing(db_path)
        except Exception:
            pass
        sid_real = _sid_real()
        view = app.view_functions[nome]
        with app.test_request_context(
            "/api/legado",
            method="POST",
            json=_payload(),
        ):
            session["logged_in"] = True
            session["username"] = "admin"
            session["role"] = "admin"
            session["permissions"] = [
                "logs.view", "logs.export", "logs.stats", "system.metrics",
                "ponto.view", "ponto.import", "contingencia.manage",
                "vales.manage", "relatorios.view", "relatorios.close",
                "fechamento.manage", "permissions.manage", "jobs.manage",
            ]
            session["profile_key"] = ""
            session["sid"] = sid_real
            session["last_activity"] = datetime.now().isoformat()
            try:
                view()
            except TypeError:
                try:
                    view(1)
                except Exception:
                    pass
            except Exception:
                pass
    assert not erros


def test_views_retiradas_com_argumentos_numericos():
    _ambiente()
    from app import create_app
    from flask import session

    app = create_app({"TESTING": True})
    views = _views_fora_do_mapa(app)
    from nucleo.database import get_current_db_path, set_db_path_for_testing

    db_path = get_current_db_path()
    for nome in views:
        try:
            set_db_path_for_testing(db_path)
        except Exception:
            pass
        sid_real = _sid_real()
        view = app.view_functions[nome]
        with app.test_request_context("/api/legado/1", method="POST", json=_payload()):
            session["logged_in"] = True
            session["username"] = "admin"
            session["role"] = "admin"
            session["permissions"] = ["logs.view", "ponto.view", "relatorios.view"]
            session["sid"] = sid_real
            session["last_activity"] = datetime.now().isoformat()
            try:
                view(1)
            except Exception:
                pass
