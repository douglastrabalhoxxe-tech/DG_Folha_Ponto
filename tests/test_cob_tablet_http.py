"""Exercita as rotas do Kiosque (tablet) via HTTP com dispositivo pareado."""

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
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario(
        "Kiosque", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo"
    )
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return db


def _csrf(c, caminhos=("/funcionarios", "/configuracoes", "/login")):
    for path in caminhos:
        body = c.get(path).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m:
            return m.group(1)
    return ""


def _login_admin(c):
    token = _csrf(c, ("/login",))
    c.post(
        "/login",
        data={
            "username": "admin",
            "password": "TempTest-2026-A9!",
            "csrf_token": token,
        },
    )
    return _csrf(c)


def test_rotas_tablet_sem_500():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}

    falhas = []
    vistas = set()
    for rule in app.url_map.iter_rules():
        path = str(rule.rule)
        if "tablet" not in path and "apk" not in path:
            continue
        if path.startswith("/static/") or path.startswith("/__test__"):
            continue
        for metodo in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            if (path, metodo) in vistas:
                continue
            vistas.add((path, metodo))
            concreto = re.sub(r"<int:ano>", "2026", path)
            concreto = re.sub(r"<int:mes>", "1", concreto)
            concreto = re.sub(r"<(?:[^:<>]+:)?([^<>]+)>", "1", concreto)
            data = {
                "csrf_token": csrf,
                "identificador_unico": "dev-http",
                "chave": "1234",
                "codigo": "1234",
                "funcionario_id": 1,
                "uuid_batida": str(uuid.uuid4()),
                "data_hora_local": datetime.now().isoformat(timespec="seconds"),
                "campo": "entrada1",
                "horario": "08:00",
                "validacao_status": "pendente",
                "nome": "Tablet HTTP",
                "gps_modo": "sempre",
                "eventos": [],
                "batidas": [],
                "apk_tipo": "ponto",
                "apk_version": "1.0.0",
                "modelo": "yunet",
                "status": "concluido",
                "total_enviado": 0,
                "total_aceito": 0,
                "total_rejeitado": 0,
            }
            try:
                if metodo == "GET":
                    r = c.get(concreto, headers=h, follow_redirects=False)
                elif metodo == "POST":
                    r = c.post(concreto, data=data, headers=h, follow_redirects=False)
                elif metodo == "PUT":
                    r = c.put(concreto, data=data, headers=h, follow_redirects=False)
                elif metodo == "DELETE":
                    r = c.delete(concreto, data=data, headers=h, follow_redirects=False)
                else:
                    continue
                if r.status_code == 500:
                    falhas.append(f"{metodo} {concreto}")
            except Exception as exc:  # pragma: no cover
                falhas.append(f"{metodo} {concreto}: {type(exc).__name__}")
    assert not falhas, f"Rotas tablet com 500: {falhas}"


def test_pareamento_http():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}

    # Rotas legadas /api/tablet-piloto/* estao aposentadas do mapa publico;
    # a funcionalidade migra para /api/v1/dispositivos/*.
    rc = c.post(
        "/api/tablet-piloto/dispositivos",
        data={
            "csrf_token": csrf,
            "nome": "Tablet Pareado",
            "identificador_unico": "dev-pareado",
            "gps_modo": "sempre",
            "chave": "4321",
        },
        headers=h,
    )
    assert rc.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {rc.status_code}"
    )

    rp = c.post(
        "/api/tablet-piloto/parear",
        data={
            "csrf_token": csrf,
            "identificador_unico": "dev-pareado",
            "codigo": "4321",
        },
        headers=h,
    )
    assert rp.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {rp.status_code}"
    )


def test_biometrias_tablet_http():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}

    # APIs legadas /api/tablet-piloto/* estao aposentadas (404 intencional).
    r = c.get("/api/tablet-piloto/biometrias", headers=h)
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )
    r2 = c.post(
        "/api/tablet-piloto/biometrias/cadastro-quiosque",
        data={"csrf_token": csrf, "funcionario_id": 1},
        headers=h,
    )
    assert r2.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r2.status_code}"
    )
    r3 = c.delete("/api/tablet-piloto/biometrias/1", headers=h)
    assert r3.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r3.status_code}"
    )


def test_offline_provisionar_http():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}

    # APIs legadas /api/tablet-piloto/offline/* estao aposentadas (404).
    r = c.post(
        "/api/tablet-piloto/offline/provisionar",
        data={"csrf_token": csrf, "funcionario_id": 1, "dispositivo_id": 1},
        headers=h,
    )
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )
    r2 = c.post(
        "/api/tablet-piloto/offline/modelos/yunet",
        data={"csrf_token": csrf},
        headers=h,
    )
    assert r2.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r2.status_code}"
    )
