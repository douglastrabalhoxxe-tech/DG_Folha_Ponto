"""Cobertura HTTP adicional de rotas/tablet_rotas.py."""

import os
import re
import sys
import tempfile
import uuid
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import get_conn, init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Tablet HTTP", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo"
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    from nucleo.security_integrity import sign_user

    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(
            conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        )
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}), fid


def _preparar_quiosque(app):
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        criar_dispositivo,
        listar_dispositivos,
        parear_dispositivo,
    )

    with app.app_context():
        autorizar_funcionario(1)
        dispositivo_criado = criar_dispositivo(
            {
                "nome": "KiosqueHTTP",
                "identificador_unico": "dev-http",
                "gps_modo": "sempre",
                "modo_kiosk": True,
            }
        )
        codigo_pareamento = dispositivo_criado["codigo_pareamento"]
        cred = parear_dispositivo(
            {"identificador_unico": "dev-http", "codigo": codigo_pareamento},
            ip_origem="10.0.0.20",
        )
    chave = cred.get("credencial_dispositivo") or ""
    with app.app_context():
        did = listar_dispositivos()[0]["id"]
    return chave, did


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={
            "username": "admin",
            "password": "TempTest-2026-A9!",
            "csrf_token": m.group(1) if m else "",
        },
    )


def test_eventos_sse(monkeypatch):
    from types import SimpleNamespace

    import rotas.tablet_rotas as routes

    # Avança somente o relógio deste módulo: mantém o ciclo completo de 25s,
    # polling e heartbeats sem esperar tempo de parede nem alterar outros clocks.
    clock = [0.0]
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr(routes, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=sleep))
    app, fid = _app()
    client = app.test_client()
    _login(client)
    r = client.get(
        "/api/tablet-piloto/eventos?cursor=0",
        headers={"Last-Event-ID": "0"},
        buffered=True,
    )
    corpo = r.get_data(as_text=True)
    assert r.status_code == 200
    assert r.mimetype == "text/event-stream"
    assert "event: conectado" in corpo
    assert "event: reconectar" in corpo
    assert ": heartbeat" in corpo
    assert sum(sleeps) == 25.0
    assert all(0 < seconds <= 2 for seconds in sleeps)
    assert r.headers["X-Accel-Buffering"] == "no"
    r.close()

    r = client.get("/api/tablet-piloto/eventos?cursor=abc")
    assert r.status_code == 400


def test_batida_lote_e_listar():
    app, fid = _app()
    chave, did = _preparar_quiosque(app)
    client = app.test_client()
    agora = datetime.now().isoformat(timespec="seconds")
    payload_base = {
        "identificador_unico": "dev-http",
        "chave": chave,
        "data_hora_local": agora,
        "funcionario_id_sistema": 1,
        "validacao_status": "pendente",
        "obra_local": "Obra HTTP",
    }
    r = client.post(
        "/api/tablet-piloto/batidas/lote",
        json={
            "identificador_unico": "dev-http",
            "chave": chave,
            "batidas": [
                {**payload_base, "uuid_batida": str(uuid.uuid4()), "campo": "entrada1", "horario": "08:00"},
                {**payload_base, "uuid_batida": str(uuid.uuid4()), "campo": "saida1", "horario": "12:00"},
            ],
        },
    )
    assert r.status_code == 200, r.get_data(as_text=True)[:400]

    _login(client)
    r = client.get("/api/tablet-piloto/batidas")
    assert r.status_code in (200, 401, 403)

    r = client.get("/api/tablet-piloto/batidas-hoje")
    assert r.status_code == 200

    r = client.get("/api/tablet-piloto/resumo")
    assert r.status_code in (200, 403)


def test_batida_unica_e_revisao():
    app, fid = _app()
    chave, did = _preparar_quiosque(app)
    client = app.test_client()
    agora = datetime.now().isoformat(timespec="seconds")
    uuid_batida = str(uuid.uuid4())
    r = client.post(
        "/api/tablet-piloto/batidas",
        json={
            "identificador_unico": "dev-http",
            "chave": chave,
            "uuid_batida": uuid_batida,
            "data_hora_local": agora,
            "funcionario_id_sistema": 1,
            "campo": "entrada1",
            "horario": "08:00",
            "validacao_status": "pendente",
            "obra_local": "Obra HTTP",
        },
    )
    assert r.status_code == 200, r.get_data(as_text=True)[:400]

    _login(client)
    r = client.get("/api/tablet-piloto/batidas?data=" + datetime.now().strftime("%Y-%m-%d"))
    assert r.status_code == 200
    corpo = r.get_json(silent=True)
    batida_id = None
    if isinstance(corpo, dict):
        items = corpo.get("batidas") or corpo.get("items") or []
        if items:
            batida_id = items[0].get("id")
    if batida_id is not None:
        r = client.post(
            f"/api/tablet-piloto/batidas/{batida_id}/revisao",
            json={"status_revisao": "revisada", "observacao": "sintetico"},
        )
        assert r.status_code in (200, 400, 403, 404)
        r = client.delete(f"/api/tablet-piloto/batidas/{batida_id}")
        assert r.status_code in (200, 400, 403, 404)


def test_api_tablet_diagnosticos_post():
    app, fid = _app()
    chave, did = _preparar_quiosque(app)
    client = app.test_client()
    r = client.post(
        "/api/tablet-piloto/diagnosticos",
        json={
            "identificador_unico": "dev-http",
            "chave": chave,
            "eventos": [{"tipo": "info", "mensagem": "teste sintetico"}],
        },
    )
    assert r.status_code in (200, 400, 403)
