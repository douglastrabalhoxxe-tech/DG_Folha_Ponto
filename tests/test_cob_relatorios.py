"""Cobertura das rotas de relatorio: aceites, assinaturas e pacotes."""

import os
import re
import sys
import tempfile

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
        "Ana Rel", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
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


def test_rotas_relatorio_fechamento():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # APIs legadas /api/relatorio/* estao aposentadas do mapa publico (404).
    for p in (
        "/api/relatorio/fechamento/pacote-rh",
        "/api/relatorio/fechamento/pacote",
        "/api/relatorio/fechamento-guiado",
        "/api/relatorio/ciencia/falhas",
        "/api/relatorio/fechamento/export-contabil",
        "/api/relatorio/contestacoes",
    ):
        r = c.get(p)
        assert r.status_code == 404, f"{p}: esperado 404 (aposentada), obtido {r.status_code}"

    r = c.put(
        "/api/relatorio/fechamento-guiado/etapa",
        json={"etapa_key": "sintetica", "status": "concluida"},
        headers=h,
    )
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )
    r = c.post("/api/relatorio/fechamento-guiado/finalizar", json={}, headers=h)
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )
    r = c.post("/api/relatorio/fechamento-guiado/reabrir", json={}, headers=h)
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )


def test_rotas_aceites_eletronicos():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    _login(c)

    # APIs legadas /api/relatorio/* estao aposentadas (404 intencional).
    r = c.get("/api/relatorio/aceites-eletronicos")
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )

    for p in (
        "/api/relatorio/assinatura",
        "/api/relatorio/aceite",
        "/api/relatorio/contestacao",
    ):
        r = c.get(p)
        assert r.status_code == 404, f"{p}: esperado 404 (aposentada), obtido {r.status_code}"


def test_assinar_e_liberar_aceite():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    payloads = [
        ("/api/relatorio/assinar", {"fid": 1, "mes": 1, "ano": 2026}),
        ("/api/relatorio/liberar-aceite", {"fid": 1, "mes": 1, "ano": 2026}),
        ("/api/relatorio/revogar-aceite", {"fid": 1, "mes": 1, "ano": 2026}),
        (
            "/api/relatorio/contestacoes/1/tratar",
            {"cid": 1, "decisao": "aceita", "parecer": "sintetico"},
        ),
    ]
    # POST/PUT em APIs legadas /api/relatorio/*: aposentadas (404 intencional).
    for path, payload in payloads:
        for metodo in ("POST", "PUT"):
            r = c.open(path, method=metodo, json=payload, headers=h)
            assert r.status_code == 404, f"{metodo} {path}: esperado 404 (aposentada), obtido {r.status_code}"


def test_assinatura_foto_e_jornada():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # /api/jornada e /api/relatorio/assinatura-foto sao legadas aposentadas (404).
    r = c.get("/api/jornada/1/1/2026")
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )

    r2 = c.post(
        "/api/relatorio/assinatura-foto",
        json={"fid": 1, "mes": 1, "ano": 2026},
        headers=h,
    )
    assert r2.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r2.status_code}"
    )


def test_rotas_relatorio_todas_sem_500():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    falhas = []
    vistas = set()
    for rule in app.url_map.iter_rules():
        path = str(rule.rule)
        if "relatorio" not in path and "jornada" not in path:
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
                "fid": 1,
                "mes": 1,
                "ano": 2026,
                "cid": 1,
                "decisao": "aceita",
                "parecer": "sintetico",
                "etapa_key": "sintetica",
                "motivo": "sintetico",
                "assinatura_hash": "a" * 64,
                "foto_hash": "b" * 64,
                "autenticacao_metodo": "biometria",
            }
            try:
                if metodo == "GET":
                    r = c.get(concreto, headers=h, follow_redirects=False)
                elif metodo == "POST":
                    r = c.post(concreto, json=data, headers=h, follow_redirects=False)
                elif metodo == "PUT":
                    r = c.put(concreto, json=data, headers=h, follow_redirects=False)
                elif metodo == "DELETE":
                    r = c.delete(concreto, json=data, headers=h, follow_redirects=False)
                else:
                    continue
                if r.status_code == 500:
                    falhas.append(f"{metodo} {concreto}")
            except Exception as exc:  # pragma: no cover
                falhas.append(f"{metodo} {concreto}: {type(exc).__name__}")
    assert not falhas, f"Relatorios com 500: {falhas}"


def test_relatorios_helpers_ips_e_motivos():
    _ambiente()
    import rotas.relatorios_rotas as rr

    assert rr._normalizar_ip_publico("") == ""
    assert rr._normalizar_ip_publico("127.0.0.1") == ""
    assert rr._normalizar_ip_publico("192.168.0.1") == ""
    assert rr._normalizar_ip_publico("8.8.8.8") == "8.8.8.8"
    assert rr._normalizar_ip_publico("[2001:4860:4860::8888]") == "2001:4860:4860::8888"
    assert rr._normalizar_ip_publico("not-an-ip") == ""
    assert rr._primeiro_ip_publico("127.0.0.1", "8.8.8.8") == "8.8.8.8"
    assert rr._primeiro_ip_publico("", "10.0.0.1") == ""

    assert rr._normalizar_motivo_log_aceite("") == ""
    assert rr._normalizar_motivo_log_aceite("not-json") == ""
    assert rr._normalizar_motivo_log_aceite({"motivo": None}) == ""
    assert rr._normalizar_motivo_log_aceite({"motivo": 12345}) == ""
    assert rr._normalizar_motivo_log_aceite({"motivo": "  erro   com\n espaces  "}) == "erro com espaces"
    assert rr._normalizar_motivo_log_aceite({"motivo": "Falha de aceite"}) == "Falha de aceite"


def test_relatorios_portal_periodo_invalido_e_relatorio_self():
    _ambiente()
    from app import create_app
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    db, fid = _ambiente()
    with get_conn() as conn:
        add_usuario("portal.relatorio", "SenhaForte1", "padrao", fid)
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='portal.relatorio'"
        )
        sign_user(
            conn,
            int(conn.execute("SELECT id FROM usuarios WHERE username='portal.relatorio'").fetchone()[0]),
        )
        conn.commit()

    app = create_app({"TESTING": True})
    c = app.test_client()
    tok = _csrf(c)
    c.post(
        "/app/funcionario/login",
        data={
            "username": "portal.relatorio",
            "password": "SenhaForte1",
            "csrf_token": tok,
        },
    )
    page = c.get("/relatorios", follow_redirects=True).get_data(as_text=True)
    assert "Ana Rel" in page
    assert c.get("/api/relatorio/aceites-eletronicos?mes=13&ano=2026").status_code == 403
    assert c.get("/relatorios/fechamento?mes=0&ano=2026").status_code in (302, 403)
    admin = app.test_client()
    _login(admin)
    assert admin.get("/api/relatorio/aceites-eletronicos?mes=13&ano=2026").status_code == 404
    assert admin.get("/relatorios/fechamento?mes=0&ano=2026").status_code == 200


def test_relatorio_challenge_foto_erros_e_jornada():
    _ambiente()
    from app import create_app
    from modelos.usuarios_model import add_usuario

    db, fid = _ambiente()
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with get_conn() as conn:
        add_usuario("portal.relatorio2", "SenhaForte1", "padrao", fid)
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='portal.relatorio2'"
        )
        sign_user(
            conn,
            int(conn.execute("SELECT id FROM usuarios WHERE username='portal.relatorio2'").fetchone()[0]),
        )
        conn.commit()

    app = create_app({"TESTING": True})
    c = app.test_client()
    page = c.get("/app/funcionario/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert m
    c.post(
        "/app/funcionario/login",
        data={
            "username": "portal.relatorio2",
            "password": "SenhaForte1",
            "csrf_token": m.group(1),
        },
    )
    home = c.get("/app/funcionario").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', home)

    # Sem aceite liberado: 403/404, nunca 500.
    r = c.get(f"/api/relatorio/assinatura/{fid}/1/2026/challenge")
    assert r.status_code in (403, 404)
    r = c.get(f"/api/relatorio/assinatura/{fid}/1/2026/foto")
    assert r.status_code in (403, 404)
    r = c.get(f"/api/jornada/{fid}/13/2026")
    assert r.status_code in (400, 403, 404)
