"""Exercita todas as rotas registradas com todos os metodos (admin e portal).

Objetivo: cobrir os corpos das rotas ainda nao visitados pela suite.
"""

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
    from modelos.usuarios_model import add_usuario
    from modelos.ponto_model import upsert_registro
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Portal Mega", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    add_usuario("portal.mega", "SenhaForte1", "padrao", fid)
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return db, fid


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


def _login_portal(c):
    token = _csrf(c, ("/app/funcionario/login",))
    c.post(
        "/app/funcionario/login",
        data={
            "username": "portal.mega",
            "password": "SenhaForte1",
            "csrf_token": token,
        },
    )
    return _csrf(c, ("/app/funcionario",))


_PAGINA = {
    "mes": 1,
    "ano": 2026,
    "funcionario_id": 1,
    "fid": 1,
    "id": 1,
    "uid": 1,
    "nid": 1,
    "aid": 1,
    "alerta_id": 1,
    "alvo_id": 1,
    "dispositivo_id": 1,
    "funcionario": 1,
    "codigo": "1234",
    "chave": "sintetica",
    "identificador_unico": "dev-mega",
    "browser_id": "browser-mega",
    "uuid_batida": "0f9d6b9c-1b2c-4a3e-8f10-000000000001",
    "data_hora_local": "2026-01-05T08:00:00",
    "nome": "Funcionario Mega",
    "cpf": "11144477735",
    "cargo": "Analista",
    "valor_hora": 50,
    "data": "2026-01-05",
    "descricao": "Descricao sintetica valida",
    "motivo": "Motivo sintetico",
    "titulo": "Titulo sintetico",
    "mensagem": "Mensagem sintetica",
    "status": "pendente",
    "tipo": "atestado",
    "valor": 10,
    "quantidade": 1,
    "email": "teste@example.com",
    "senha": "SenhaForte1",
    "username": "novo.mega",
    "permissao": "ponto.view",
    "perfil": "padrao",
    "permissoes": ["ponto.view"],
    "telefone": "11999999999",
    "endereco": "Rua A",
    "cidade": "Sao Paulo",
    "estado": "SP",
    "cep": "01001000",
    "pix": "",
    "observacao": "observacao sintetica",
    "entrada1": "08:00",
    "saida1": "17:00",
    "turno": "08:00",
    "justificativa": "Justificativa sintetica",
    "latitude": -23.5,
    "longitude": -46.6,
    "precisao_metros": 10,
    "obra_local": "Obra Sintetica",
    "indicador": "absenteismo",
    "meta": "10",
    "chave_painel": "chave",
    "endpoint": "https://fcm.googleapis.com/fcm/send/mega",
    "p256dh": "a",
    "auth": "b",
    "corpo": "Corpo da notificacao",
    "url": "/app/funcionario/",
    "batch_id": "lote-mega",
    "approval_reference": "APR-MEGA",
    "actor": "teste",
    "photo_root": "/tmp/mega-fotos",
    "keyring_path": "/tmp/mega-keyring.json",
    "retention_policy": "politica",
    "retention_until": "indefinido",
}


def _preencher_metodo(path, metodo, data):
    """Completa o payload com o nome do parametro da rota."""
    params = re.findall(r"<(?:[^:<>]+:)?([^<>]+)>", path)
    for p in params:
        data.setdefault(p, _PAGINA.get(p, "1"))
    return data


def test_todas_rotas_admin_sem_500():
    """Admin: todas as rotas, todos os metodos, sem resposta 500."""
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
        if path.startswith("/static/") or path.startswith("/__test__"):
            continue
        if "<" in path and not re.search(r"<(int|str|flt|path|uuid):", path):
            continue
        for metodo in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            if (path, metodo) in vistas:
                continue
            vistas.add((path, metodo))
            concreto = re.sub(r"<int:ano>", "2026", path)
            concreto = re.sub(r"<int:mes>", "1", concreto)
            concreto = re.sub(r"<(?:[^:<>]+:)?([^<>]+)>", "1", concreto)
            data = _preencher_metodo(concreto, metodo, dict(_PAGINA))
            data["csrf_token"] = csrf
            try:
                if metodo == "GET":
                    r = c.get(concreto, headers=h, follow_redirects=False)
                elif metodo == "POST":
                    r = c.post(concreto, data=data, headers=h, follow_redirects=False)
                elif metodo == "PUT":
                    r = c.put(concreto, data=data, headers=h, follow_redirects=False)
                elif metodo == "PATCH":
                    r = c.patch(concreto, data=data, headers=h, follow_redirects=False)
                elif metodo == "DELETE":
                    r = c.delete(concreto, data=data, headers=h, follow_redirects=False)
                else:
                    continue
                if r.status_code == 500:
                    falhas.append(f"{metodo} {concreto}")
            except Exception as exc:  # pragma: no cover - diagnostico
                falhas.append(f"{metodo} {concreto}: {type(exc).__name__}")
    assert not falhas, f"Rotas admin com 500: {falhas}"


def test_todas_rotas_portal_sem_500():
    """Portal do funcionario: todas as rotas do escopo do portal."""
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login_portal(c)
    h = {"X-CSRFToken": csrf}

    falhas = []
    vistas = set()
    for rule in app.url_map.iter_rules():
        path = str(rule.rule)
        if path.startswith("/static/") or path.startswith("/__test__"):
            continue
        if not (
            path.startswith("/app/funcionario")
            or path.startswith("/api/v1/portal")
            or path.startswith("/portal-funcionario")
            or path.startswith("/meu-ponto")
            or path.startswith("/avisos-portal")
        ):
            continue
        for metodo in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            if (path, metodo) in vistas:
                continue
            vistas.add((path, metodo))
            concreto = re.sub(r"<int:ano>", "2026", path)
            concreto = re.sub(r"<int:mes>", "1", concreto)
            concreto = re.sub(r"<(?:[^:<>]+:)?([^<>]+)>", "1", concreto)
            data = _preencher_metodo(concreto, metodo, dict(_PAGINA))
            data["csrf_token"] = csrf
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
            except Exception as exc:  # pragma: no cover - diagnostico
                falhas.append(f"{metodo} {concreto}: {type(exc).__name__}")
    assert not falhas, f"Rotas portal com 500: {falhas}"
