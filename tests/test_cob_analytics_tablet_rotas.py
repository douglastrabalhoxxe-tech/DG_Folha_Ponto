"""Cobertura das rotas de analytics (itens, decisoes) e do tablet (batidas)."""

import os
import re
import sys
import tempfile
import uuid
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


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
        "Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal",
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


def test_revenue_clients_e_contracts():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    rc = c.post(
        "/api/v1/analytics/revenue/clients",
        json={"nome": "Cliente X", "codigo": "CX1"},
        headers=h,
    )
    assert rc.status_code != 500
    cid = None
    if rc.status_code in (200, 201) and rc.is_json:
        data = rc.get_json() or {}
        cid = data.get("id") or (data.get("data") or {}).get("id")
    if cid:
        ru = c.put(
            f"/api/v1/analytics/revenue/clients/{cid}",
            json={"nome": "Cliente Y", "codigo": "CX1"},
            headers=h,
        )
        assert ru.status_code != 500
        rd = c.delete(f"/api/v1/analytics/revenue/clients/{cid}", headers=h)
        assert rd.status_code != 500

    rct = c.post(
        "/api/v1/analytics/revenue/contracts",
        json={
            "cliente_id": 1,
            "descricao": "Contrato Sintetico",
            "valor_mensal": 1500,
            "data_inicio": "2026-01-01",
        },
        headers=h,
    )
    assert rct.status_code != 500
    ctid = None
    if rct.status_code in (200, 201) and rct.is_json:
        data = rct.get_json() or {}
        ctid = data.get("id") or (data.get("data") or {}).get("id")
    if ctid:
        ru2 = c.put(
            f"/api/v1/analytics/revenue/contracts/{ctid}",
            json={"descricao": "Contrato Editado", "valor_mensal": 1600},
            headers=h,
        )
        assert ru2.status_code != 500
        rd2 = c.delete(f"/api/v1/analytics/revenue/contracts/{ctid}", headers=h)
        assert rd2.status_code != 500


def test_alert_decisions():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    r = c.get("/api/v1/analytics/alerts", headers=h)
    assert r.status_code != 500

    r2 = c.put(
        "/api/v1/analytics/alerts/1/decision",
        json={"decisao": "aceita", "comentario": "sintetico"},
        headers=h,
    )
    assert r2.status_code != 500


def test_dossie_funcionario_export():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    _login(c)
    for p in (
        "/api/analytics/export/dossie-funcionario?funcionario_id=1&mes=1&ano=2026",
        "/api/analytics/dossie-funcionario?funcionario_id=1&mes=1&ano=2026",
    ):
        r = c.get(p)
        assert r.status_code != 500, p


def test_tablet_batidas_e_revisao():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    payload = {
        "csrf_token": csrf,
        "identificador_unico": "dev-cob",
        "chave": "1234",
        "uuid_batida": str(uuid.uuid4()),
        "data_hora_local": datetime.now().isoformat(timespec="seconds"),
        "funcionario_id_sistema": 1,
        "campo": "entrada1",
        "horario": "08:00",
        "validacao_status": "pendente",
        "batidas": [],
        "status_revisao": "revisada",
        "motivo_rejeicao": "sintetico",
    }

    for p in (
        "/api/tablet-piloto/batidas",
        "/api/tablet-piloto/batidas/lote",
        "/api/tablet-piloto/revisar-batida",
        "/api/tablet-piloto/configurar-gps",
        "/api/tablet-piloto/biometrias",
    ):
        r = c.post(p, json=payload, headers=h)
        assert r.status_code != 500, p


def test_analytics_parse_filters_e_escalas():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    r = c.get("/api/v1/analytics/schedules?funcionario_id=1", headers=h)
    assert r.status_code != 500

    r2 = c.post(
        "/api/v1/analytics/schedules",
        json={
            "funcionario_id": 1,
            "nome": "Escala Sintetica",
            "hora_entrada": "08:00",
            "hora_saida": "17:00",
            "dias_semana": "0,1,2,3,4",
        },
        headers=h,
    )
    assert r2.status_code != 500
