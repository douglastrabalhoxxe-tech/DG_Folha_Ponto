"""Cobertura de erros e anexos em rotas/analytics_rotas.py."""

import io
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    root = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    clt = add_funcionario(
        "Ana Anexo", "11144477735", "", "", "Analista", 50, "2026-01-01",
        "Ativo", tipo_pagamento="mensal", departamento="Operacao",
    )
    pj = add_funcionario(
        "Bruno Anexo", "52998224725", "12345678000195", "", "Consultor", 5,
        "2026-01-01", "Ativo", tipo_pagamento="mensal", departamento="Projetos",
    )
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    app = create_app({"TESTING": True})
    app.config["DOCUMENTACAO_DIR"] = root
    return app, clt, pj


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert m
    c.post(
        "/login",
        data={
            "username": "admin",
            "password": "TempTest-2026-A9!",
            "csrf_token": m.group(1),
        },
    )


def _csrf(c):
    page = c.get("/analytics/principal").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    return m.group(1) if m else ""


def test_anexos_e_erros_de_justificativa():
    app, clt, pj = _app()
    c = app.test_client()
    _login(c)
    csrf = _csrf(c)
    h = {"X-CSRFToken": csrf}

    # Funcionario PJ continua recusado para o fluxo CLT.
    r = c.post(
        "/api/v1/analytics/justifications",
        data={
            "funcionario_id": str(pj),
            "data": "2026-01-10",
            "descricao": "Justificativa PJ",
            "anexo": (io.BytesIO(PNG), "atestado.png"),
        },
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code == 400

    # Envia caminho arbitrario no JSON: deve ser removido pelo servidor.
    r = c.post(
        "/api/v1/analytics/justifications",
        json={
            "funcionario_id": clt,
            "data": "2026-01-11",
            "tipo": "atestado",
            "descricao": "Atestado sintetico",
            "anexo_path": "/etc/passwd",
        },
        headers=h,
    )
    assert r.status_code == 201

    # Anexo invalido em criacao multipart.
    r = c.post(
        "/api/v1/analytics/justifications",
        data={
            "funcionario_id": str(clt),
            "data": "2026-01-12",
            "descricao": "Atestado invalido",
            "anexo": (io.BytesIO(b"mz"), "malware.exe"),
        },
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code == 400

    # Anexo valido em CLT.
    r = c.post(
        "/api/v1/analytics/justifications",
        data={
            "funcionario_id": str(clt),
            "data": "2026-01-13",
            "descricao": "Atestado sintetico com anexo",
            "anexo": (io.BytesIO(PNG), "atestado.png"),
        },
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code == 201

    from nucleo.database import get_conn

    with get_conn() as conn:
        justificativa_id = conn.execute(
            "SELECT id FROM justificativas_ponto WHERE anexo_path <> '' ORDER BY id DESC LIMIT 1"
        ).fetchone()[0]
        anexo_path = conn.execute(
            "SELECT anexo_path FROM justificativas_ponto WHERE id=?",
            (justificativa_id,),
        ).fetchone()[0]

    # Download do anexo real pertencente ao funcionario CLT.
    r = c.get(f"/api/v1/analytics/justifications/{justificativa_id}/attachment")
    assert r.status_code == 200, r.get_data(as_text=True)

    # Justificativa inexistente e anexo externo/desconhecido.
    assert c.get("/api/v1/analytics/justifications/999999/attachment").status_code == 404
    with get_conn() as conn:
        conn.execute(
            "UPDATE justificativas_ponto SET anexo_path=? WHERE id=?",
            ("/tmp/midia-inexistente.pdf", justificativa_id),
        )
        conn.commit()
    assert c.get(f"/api/v1/analytics/justifications/{justificativa_id}/attachment").status_code == 403
    with get_conn() as conn:
        conn.execute(
            "UPDATE justificativas_ponto SET anexo_path=? WHERE id=?",
            (str(os.path.join(app.config["DOCUMENTACAO_DIR"], "Ana_Anexo", "inexistente.pdf")), justificativa_id),
        )
        conn.commit()
    assert c.get(f"/api/v1/analytics/justifications/{justificativa_id}/attachment").status_code == 404
    with get_conn() as conn:
        conn.execute(
            "UPDATE justificativas_ponto SET anexo_path=? WHERE id=?",
            (anexo_path, justificativa_id),
        )
        conn.commit()

    # Atualizacao via v1: status invalido 400 e justificativa inexistente 404.
    r = c.patch(
        f"/api/v1/analytics/justifications/{justificativa_id}",
        json={"status": "fervido"},
        headers=h,
    )
    assert r.status_code == 400
    r = c.patch(
        "/api/v1/analytics/justifications/999999",
        json={"status": "aprovado"},
        headers=h,
    )
    assert r.status_code == 404

    # Anexo indevido em upload de atualizacao.
    r = c.patch(
        f"/api/v1/analytics/justifications/{justificativa_id}",
        data={"anexo": (io.BytesIO(b"mz"), "malware.exe")},
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code == 400


def test_get_safe_analytics_routes_sem_500():
    app, clt, pj = _app()
    c = app.test_client()
    _login(c)

    paths = set()
    for rule in app.url_map.iter_rules():
        if not rule.endpoint.startswith(("analytics_", "api_analytics", "api_v1_analytics")):
            continue
        if "GET" not in (rule.methods or set()):
            continue
        if "<" in str(rule):
            continue
        if any(part in str(rule) for part in ("/export", "/download", ".pdf", ".xlsx", ".csv")):
            continue
        path = str(rule)
        if "mes" in rule.arguments or "ano" in rule.arguments:
            path += ("?" if "?" not in path else "&") + "mes=1&ano=2026"
        if "mes1" in rule.arguments:
            path += ("?" if "?" not in path else "&") + "mes1=1&ano1=2026&mes2=2&ano2=2026"
        paths.add(path)

    falhas = []
    for path in sorted(paths):
        r = c.get(path)
        if r.status_code >= 500:
            falhas.append((path, r.status_code, r.get_data(as_text=True)[:300]))
    assert not falhas, falhas


def test_json_safe_analytics_mutations_sem_500():
    app, clt, pj = _app()
    c = app.test_client()
    _login(c)
    csrf = _csrf(c)
    h = {"X-CSRFToken": csrf}

    paths = set()
    for rule in app.url_map.iter_rules():
        if not rule.endpoint.startswith(("analytics_", "api_analytics", "api_v1_analytics")):
            continue
        if "<" in str(rule):
            continue
        for method in (rule.methods or set()) & {"POST", "PUT", "PATCH", "DELETE"}:
            paths.add((method, str(rule)))

    falhas = []
    for method, path in sorted(paths):
        r = c.open(path, method=method, json={}, headers=h)
        if r.status_code >= 500:
            falhas.append((method, path, r.status_code, r.get_data(as_text=True)[:300]))
    assert not falhas, falhas
