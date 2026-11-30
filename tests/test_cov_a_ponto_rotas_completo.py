"""Cobertura profunda de rotas/ponto_rotas.py (rotas legadas habilitadas)."""

import io
from datetime import datetime
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _seed():
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    fid = add_funcionario(
        "Ana Ponto", "11144477735", "", "", "Analista", 50, "2024-01-01", "Ativo"
    )
    fid2 = add_funcionario(
        "Bruno Mensal", "52998224725", "", "", "Tecnico", 40, "2024-01-01", "Ativo",
        tipo_pagamento="mensal", salario_mensal=3000, carga_horaria_mensal=220,
    )
    add_usuario("ponto.empregado", "SenhaForte1", "padrao", fid)
    upsert_registro(fid, "2026-01-05", "08:00:00", "17:00:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0")
        for row in conn.execute("SELECT id FROM usuarios").fetchall():
            sign_user(conn, int(row["id"]))
        conn.commit()
    return fid, fid2


def _app():
    from app import create_app

    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _csrf(c, path="/login"):
    page = c.get(path).get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    return m.group(1) if m else ""


def _login_admin(c):
    token = _csrf(c)
    r = c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": token},
    )
    assert r.status_code in (200, 302)
    return _csrf(c, "/funcionarios")


def _login_employee(c):
    token = _csrf(c, "/app/funcionario/login")
    r = c.post(
        "/app/funcionario/login",
        data={
            "username": "ponto.empregado",
            "password": "SenhaForte1",
            "csrf_token": token,
        },
    )
    assert r.status_code in (200, 302)
    return _csrf(c, "/app/funcionario")


def _version(fid, dia):
    from nucleo.database import get_conn

    with get_conn() as conn:
        row = conn.execute(
            "SELECT integridade_hash FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (fid, dia),
        ).fetchone()
    return str(row["integridade_hash"] or "")


def test_api_ponto_post_ramos_completos():
    fid, fid2 = _seed()
    app = _app()
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}
    base = {"funcionario_id": fid, "status_dia": "Trabalho"}

    # Hora invalida e status invalido.
    assert c.post("/api/ponto", json={**base, "data": "2026-01-06", "e1": "25:99"}, headers=h).status_code == 400
    assert c.post("/api/ponto", json={**base, "data": "2026-01-06", "status_dia": "Invalido"}, headers=h).status_code == 400
    # falta por turno com valor invalido.
    assert c.post("/api/ponto", json={**base, "data": "2026-01-06", "falta_t1": "talvez"}, headers=h).status_code == 400
    # Justificativa longa e data invalida.
    assert c.post("/api/ponto", json={**base, "data": "2026-01-06", "justificativa_alteracao": "x" * 1001}, headers=h).status_code == 400
    assert c.post("/api/ponto", json={**base, "data": "06/01/2026"}, headers=h).status_code == 400
    # Funcionario inexistente.
    assert c.post("/api/ponto", json={**base, "funcionario_id": 999, "data": "2026-01-06"}, headers=h).status_code == 404

    # Novo lancamento manual com horario exige justificativa.
    novo = {**base, "data": "2026-01-06", "e1": "08:00", "s1": "17:00"}
    assert c.post("/api/ponto", json=novo, headers=h).status_code == 422
    just = {**novo, "justificativa_alteracao": "Lancamento manual autorizado"}
    r = c.post("/api/ponto", json=just, headers=h)
    assert r.status_code == 200 and r.get_json()["alterado"] is True
    observacao_gerada = r.get_json()["observacao"]
    # Autosave identico (com versao) nao altera nada.
    versao_nova = _version(fid, "2026-01-06")
    r = c.post(
        "/api/ponto",
        json={
            **just,
            "observacao": observacao_gerada,
            "versao_esperada": versao_nova,
        },
        headers=h,
    )
    assert r.status_code == 200 and r.get_json()["alterado"] is False
    # Sem batidas em dia util inexistente nao cria registro.
    r = c.post("/api/ponto", json={**base, "data": "2026-01-07", "status_dia": "Feriado"}, headers=h)
    assert r.status_code == 200 and r.get_json()["alterado"] is True
    r = c.post("/api/ponto", json={**base, "data": "2026-01-08"}, headers=h)
    assert r.status_code == 200 and r.get_json()["alterado"] is False

    # Registro existente: versao obrigatoria, versao velha, justificativa e edicao.
    existente = {"funcionario_id": fid, "data": "2026-01-05", "e1": "08:00", "s1": "18:00", "status_dia": "Trabalho"}
    assert c.post("/api/ponto", json=existente, headers=h).status_code == 409
    versao = _version(fid, "2026-01-05")
    assert versao
    assert c.post("/api/ponto", json={**existente, "versao_esperada": "hash-velho"}, headers=h).status_code == 409
    assert c.post("/api/ponto", json={**existente, "versao_esperada": versao}, headers=h).status_code == 422
    r = c.post(
        "/api/ponto",
        json={
            **existente,
            "versao_esperada": versao,
            "justificativa_alteracao": "Correcao de saida autorizada",
            "observacao": "Ajuste RH",
        },
        headers=h,
    )
    assert r.status_code == 200 and r.get_json()["alterado"] is True
    assert "Correção manual" in (r.get_json().get("observacao") or "")

    # Remocao logica de registro com justificativa (ajuste manual -> exclusao).
    versao = _version(fid, "2026-01-05")
    r = c.post(
        "/api/ponto",
        json={
            "funcionario_id": fid,
            "data": "2026-01-05",
            "status_dia": "Trabalho",
            "versao_esperada": versao,
            "justificativa_alteracao": "Exclusao autorizada pelo RH",
        },
        headers=h,
    )
    assert r.status_code == 200 and r.get_json()["removido"] is True

    # Falta por turno (bool verdadeiro) e mensalista passam pelo calculo.
    r = c.post(
        "/api/ponto",
        json={**base, "data": "2026-01-09", "falta_t1": True, "falta_t2": "1", "falta_t3": "false"},
        headers=h,
    )
    assert r.status_code == 200
    r = c.post(
        "/api/ponto",
        json={
            "funcionario_id": fid2,
            "data": "2026-01-12",
            "entrada1": "08:00",
            "saida1": "20:00",
            "status_dia": "Trabalho",
            "justificativa_alteracao": "Jornada extraordinaria autorizada",
        },
        headers=h,
    )
    assert r.status_code == 200


def test_api_ponto_post_negado_para_funcionario():
    """Cobre o ramo de negacao sem passar pelo isolamento do portal (view direta)."""
    fid, _ = _seed()
    app = _app()
    view = app.view_functions["api_ponto_post"]
    with app.test_request_context(
        "/api/ponto",
        method="POST",
        json={"funcionario_id": fid, "data": "2026-01-06", "e1": "08:00"},
    ):
        from _cob_helpers import sid_real
        from flask import session

        session["logged_in"] = True
        session["username"] = "ponto.empregado"
        session["role"] = "padrao"
        session["permissions"] = []
        session["funcionario_id"] = fid
        session["sid"] = sid_real("ponto.empregado")
        session["last_activity"] = datetime.now().isoformat()
        r = view()
        assert r[1] == 403
        assert r[0].get_json()["code"] == "lancamento_manual_funcionario_negado"


def test_alterar_so_observacao_mantem_batidas_e_nao_enfileira_analytics(monkeypatch):
    from nucleo.database import get_conn
    from nucleo.ponto_integrity import decrypt_ponto_row, verify_ponto_integrity
    from servicos.jobs_service import jobs_service

    fid, _ = _seed()
    app = _app()
    client = app.test_client()
    headers = {"X-CSRFToken": _login_admin(client)}
    version = _version(fid, "2026-01-05")
    queued = []
    monkeypatch.setattr(jobs_service, "enqueue_analytics_refresh", lambda **kw: queued.append(kw))
    response = client.post(
        "/api/ponto",
        json={
            "funcionario_id": fid, "data": "2026-01-05", "status_dia": "Trabalho",
            "e1": "08:00", "s1": "17:00", "observacao": "Observacao sintetica revisada",
            "versao_esperada": version,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["alterado"] is True
    assert queued == []
    with get_conn() as conn:
        raw = conn.execute("SELECT * FROM registros_ponto WHERE funcionario_id=? AND data='2026-01-05'", (fid,)).fetchone()
        assert verify_ponto_integrity(raw) == {"ok": True, "status": "ok"}
        point = decrypt_ponto_row(raw)
        assert (point["entrada1"], point["saida1"]) == ("08:00:00", "17:00:00")
        assert point["observacao"] == "Observacao sintetica revisada"
        assert point["integridade_hash"] != version
    # Repetição idempotente não altera novamente a versão.
    current = response.get_json()["versao"]
    payload = {"funcionario_id": fid, "data": "2026-01-05", "e1": "08:00", "s1": "17:00",
               "observacao": "Observacao sintetica revisada", "versao_esperada": current}
    repeated = client.post("/api/ponto", json=payload, headers=headers)
    assert repeated.status_code == 200
    assert repeated.get_json() == {"ok": True, "alterado": False, "versao": current}
    assert queued == []


def test_consultas_ponto_get_historico_pdf_e_paginas():
    fid, _ = _seed()
    app = _app()
    c = app.test_client()
    _login_admin(c)

    assert c.get("/api/ponto").status_code == 400
    r = c.get(f"/api/ponto?funcionario_id={fid}&mes=1&ano=2026")
    assert r.status_code == 200 and r.get_json()["func_nome"] == "Ana Ponto"

    assert c.get("/api/ponto/marcacoes/historico").status_code == 400
    assert c.get(f"/api/ponto/marcacoes/historico?funcionario_id={fid}&data=xx&campo=entrada1").status_code == 400
    r = c.get(f"/api/ponto/marcacoes/historico?funcionario_id={fid}&data=2026-01-05&campo=entrada1")
    assert r.status_code == 200 and "historico" in r.get_json()

    assert c.get("/ponto/pdf").status_code == 400
    assert c.get(f"/ponto/pdf?funcionario_id={fid}&mes=13&ano=2026").status_code == 400
    assert c.get("/ponto/pdf?funcionario_id=999&mes=1&ano=2026").status_code == 404
    r = c.get(f"/ponto/pdf?funcionario_id={fid}&mes=1&ano=2026")
    assert r.status_code == 200 and r.data.startswith(b"%PDF")

    assert c.get("/ponto").status_code == 200
    assert c.get("/ponto/import").status_code == 200
    assert c.get("/ponto/pendencias").status_code == 200
    assert c.get("/api/ponto/inconsistencias?mes=1&ano=2026").status_code == 200
    assert c.get("/api/ponto/pendencias?mes=1&ano=2026").status_code == 200

    # Funcionario padrao e isolado para o portal antes de chegar nestas rotas.
    c2 = app.test_client()
    _login_employee(c2)
    assert c2.get("/api/ponto?funcionario_id=1&mes=1&ano=2026")
    assert c2.get("/ponto/import").status_code in (302, 403)
    assert c2.get("/ponto/pendencias").status_code in (302, 403)


def test_importacao_preview_apply():
    _seed()
    app = _app()
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}

    assert c.post("/api/ponto/import-preview", headers=h).status_code == 400
    dados = "nome;data;entrada;saida\nAna Ponto;06/01/2026;08:00;17:00\n"
    r = c.post(
        "/api/ponto/import-preview",
        data={"file": (io.BytesIO(dados.encode()), "ponto.csv")},
        headers=h,
        content_type="multipart/form-data",
    )
    assert r.status_code == 200 and r.get_json()["ok"] is True

    assert c.post("/api/ponto/import-apply", json={"items": []}, headers=h).status_code == 200
    r = c.post(
        "/api/ponto/import-apply",
        json={
            "items": [
                {
                    "funcionario_id": 1,
                    "funcionario_nome": "Ana Ponto",
                    "data": "2026-01-15",
                    "times": ["08:00", "17:00", "08:00"],
                    "relogio_id": "1",
                }
            ]
        },
        headers=h,
    )
    body = r.get_json()
    assert r.status_code == 200 and body["ok"] is True
    assert body["results"]["processed"] == 1


def _sessao_funcionario(app, fid):
    """Cria sessão de funcionário do portal SEM permissão ponto.view (para testar _is_employee_self_access)."""
    from modelos.sessoes_model import create_session
    from modelos.usuarios_model import add_usuario, revoke_permission, get_usuario_by_id
    from flask import session

    # Usa username único por teste para evitar conflito de UNIQUE
    import uuid
    username = f"portal.sem_ponto_view_{uuid.uuid4().hex[:8]}"
    
    # Cria usuário sem permissão ponto.view
    add_usuario(username, "senha123", "padrao", funcionario_id=fid)
    # Garante que não tem ponto.view
    try:
        revoke_permission(username, "ponto.view")
    except Exception:
        pass

    session["logged_in"] = True
    session["username"] = username
    session["role"] = "padrao"
    session["permissions"] = []  # SEM ponto.view
    session["funcionario_id"] = fid
    sid = create_session(
        username,
        funcionario_id=fid,
        ip="127.0.0.1",
        user_agent="teste-cob",
        channel="web",
    )
    session["sid"] = sid
    session["last_activity"] = __import__("datetime").datetime.now().isoformat()


def test_views_diretas_do_funcionario_e_negacoes():
    fid, _ = _seed()
    app = _app()
    views = app.view_functions

    def _status(res):
        if isinstance(res, tuple):
            return res[1]
        return getattr(res, "status_code", 200)

    def chama(nome, path, *, method="GET", json=None, fid_sessao=fid):
        with app.test_request_context(path, method=method, json=json):
            _sessao_funcionario(app, fid_sessao)
            return views[nome]()

    # Sem funcionario na sessao: acesso negado na pagina de ponto.
    with app.test_request_context("/ponto"):
        _sessao_funcionario(app, None)
        assert _status(views["ponto"]()) == 403

    assert isinstance(chama("ponto", "/ponto"), str)
    resp = chama("api_ponto_get", f"/api/ponto?funcionario_id={fid}&mes=1&ano=2026")
    assert _status(resp) == 200
    assert _status(chama("api_ponto_get", "/api/ponto?funcionario_id=999&mes=1&ano=2026")) == 403
    resp = chama(
        "api_ponto_marcacao_historico",
        f"/api/ponto/marcacoes/historico?funcionario_id={fid}&data=2026-01-05&campo=entrada1",
    )
    assert _status(resp) == 200
    assert _status(chama(
        "api_ponto_marcacao_historico",
        "/api/ponto/marcacoes/historico?funcionario_id=999&data=2026-01-05&campo=entrada1",
    )) == 403
    pdf = chama("ponto_pdf", f"/ponto/pdf?funcionario_id={fid}&mes=1&ano=2026")
    assert _status(pdf) == 200
    assert _status(chama("ponto_pdf", "/ponto/pdf?funcionario_id=999&mes=1&ano=2026")) == 403

    assert _status(chama("ponto_import", "/ponto/import")) == 403
    assert _status(chama("ponto_pendencias", "/ponto/pendencias")) == 403
    assert _status(chama(
        "api_ponto_import_preview", "/api/ponto/import-preview", method="POST", json={}
    )) == 403
    assert _status(chama("api_ponto_inconsistencias", "/api/ponto/inconsistencias?mes=1&ano=2026")) == 403
    assert _status(chama("api_ponto_pendencias", "/api/ponto/pendencias?mes=1&ano=2026")) == 403
    assert _status(chama(
        "api_ponto_import_apply", "/api/ponto/import-apply", method="POST", json={"items": []}
    )) == 403

def test_excecoes_internas_e_refresh_falho(monkeypatch):
    from modelos.ponto_model import PontoVersionConflict
    from rotas import ponto_rotas

    upsert_original = ponto_rotas.upsert_registro
    fid, fid2 = _seed()
    app = _app()
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}
    payload = {
        "funcionario_id": fid,
        "data": "2026-02-04",
        "e1": "08:00",
        "s1": "17:00",
        "justificativa_alteracao": "Lancamento manual de teste",
    }

    monkeypatch.setattr(
        ponto_rotas,
        "upsert_registro",
        lambda *a, **k: (_ for _ in ()).throw(PontoVersionConflict("hash-atual")),
    )
    r = c.post("/api/ponto", json=payload, headers=h)
    assert r.status_code == 409 and r.get_json()["versao_atual"] == "hash-atual"

    monkeypatch.setattr(
        ponto_rotas,
        "upsert_registro",
        lambda *a, **k: (_ for _ in ()).throw(ValueError("valor invalido")),
    )
    r = c.post("/api/ponto", json=payload, headers=h)
    assert r.status_code == 409 and "valor invalido" in r.get_json()["error"]

    monkeypatch.setattr(
        ponto_rotas,
        "upsert_registro",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    assert c.post("/api/ponto", json=payload, headers=h).status_code == 500

    # Refresh analitico falha, mas o ponto ja confirmado continua 200.
    monkeypatch.setattr(ponto_rotas, "upsert_registro", upsert_original)
    monkeypatch.setattr(
        ponto_rotas.jobs_service,
        "enqueue_analytics_refresh",
        lambda **k: (_ for _ in ()).throw(RuntimeError("fila indisponivel")),
    )
    r = c.post(
        "/api/ponto",
        json={
            "funcionario_id": fid2,
            "data": "2026-02-05",
            "e1": "08:00",
            "s1": "17:00",
            "justificativa_alteracao": "Lancamento manual de teste",
        },
        headers=h,
    )
    assert r.status_code == 200 and r.get_json()["alterado"] is True

    # Preview com erro de decodificacao e apply com refresh falhando.
    monkeypatch.setattr(
        ponto_rotas, "decode_import_bytes", lambda b: (_ for _ in ()).throw(ValueError("x"))
    )
    r = c.post(
        "/api/ponto/import-preview",
        data={"file": (io.BytesIO(b"x"), "x.csv")},
        headers=h,
        content_type="multipart/form-data",
    )
    assert r.status_code == 500

    r = c.post(
        "/api/ponto/import-apply",
        json={
            "items": [
                {
                    "funcionario_id": fid2,
                    "funcionario_nome": "Bruno Mensal",
                    "data": "2026-02-06",
                    "times": ["08:00", "17:00"],
                    "relogio_id": "2",
                }
            ]
        },
        headers=h,
    )
    assert r.status_code == 200 and r.get_json()["results"]["processed"] == 1


def test_auditoria_horarios_sem_segundos_e_status():
    from modelos.ponto_model import upsert_registro
    from rotas.ponto_rotas import _canonical_ponto_time

    assert _canonical_ponto_time("") == ""
    assert _canonical_ponto_time("falta") == "FALTA"
    fid, _ = _seed()
    upsert_registro(fid, "2026-03-02", "08:00", "17:00", "", "", "", "", "Trabalho")
    app = _app()
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}

    versao = _version(fid, "2026-03-02")
    r = c.post(
        "/api/ponto",
        json={
            "funcionario_id": fid,
            "data": "2026-03-02",
            "e1": "09:00",
            "s1": "17:00",
            "status_dia": "Trabalho",
            "versao_esperada": versao,
            "justificativa_alteracao": "Correcao de entrada autorizada",
        },
        headers=h,
    )
    assert r.status_code == 200 and r.get_json()["alterado"] is True

    # Mudanca apenas de status (campo fora dos horarios) no ajuste manual.
    versao = _version(fid, "2026-03-02")
    r = c.post(
        "/api/ponto",
        json={
            "funcionario_id": fid,
            "data": "2026-03-02",
            "e1": "09:00",
            "s1": "17:00",
            "status_dia": "Feriado",
            "versao_esperada": versao,
            "justificativa_alteracao": "Status corrigido pelo RH",
        },
        headers=h,
    )
    assert r.status_code == 200 and r.get_json()["alterado"] is True
