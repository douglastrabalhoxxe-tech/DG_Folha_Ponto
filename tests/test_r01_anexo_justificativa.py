"""R-01 — vinculo servidor -> anexo -> justificativa -> funcionario.

Testes sinteticos: recusa de acesso cruzado em criacao, edicao e download,
preservando o proprio documento do funcionario.
"""

import io
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app(tmp_path, monkeypatch):
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    monkeypatch.setenv(
        "FOLHA_PONTO_DOCUMENTACAO_DIR", str(tmp_path / "documentacao")
    )
    set_db_path_for_testing(db)
    init_db()
    f1 = add_funcionario("Funcionario Um", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo", tipo_pagamento="mensal")
    f2 = add_funcionario("Funcionario Dois", "22233344455", "", "", "Analista", 50, "2026-01-01", "Ativo", tipo_pagamento="mensal")
    # O admin de primeiro boot exige troca de senha; nos testes sinteticos isso
    # nao faz parte do objeto do teste.
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True}), f1, f2


def _login(c):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    token = m.group(1) if m else ""
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": token})
    return token


def _csrf(c):
    """Token CSRF valido para a sessao atual (rotas do painel)."""
    for path in ("/funcionarios", "/configuracoes", "/login"):
        body = c.get(path).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m:
            return m.group(1)
    return ""


def _criar_com_anexo(c, csrf, fid):
    return c.post(
        "/api/v1/analytics/justifications",
        data={
            "csrf_token": csrf,
            "funcionario_id": str(fid),
            "data": "2026-01-05",
            "descricao": "Atestado sintetico",
            "tipo": "atestado",
            "anexo": (io.BytesIO(b"CONTEUDO SINTETICO PROPRIO"), "atestado.txt"),
        },
        content_type="multipart/form-data",
    )


def test_criacao_com_upload_registra_vinculo(tmp_path, monkeypatch):
    app, f1, f2 = _app(tmp_path, monkeypatch)
    c = app.test_client()
    _login(c)
    csrf = _csrf(c)
    r = _criar_com_anexo(c, csrf, f1)
    assert r.status_code in (200, 201), r.get_data(as_text=True)[:300]

    from nucleo.database import get_conn

    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, funcionario_id, anexo_path FROM justificativas_ponto LIMIT 1"
        ).fetchone()
        vinculo = conn.execute(
            "SELECT justificativa_id, funcionario_id, caminho FROM justificativa_anexos"
        ).fetchone()
    assert row is not None and row["anexo_path"]
    assert vinculo is not None
    assert int(vinculo["justificativa_id"]) == int(row["id"])
    assert int(vinculo["funcionario_id"]) == int(row["funcionario_id"])
    assert str(vinculo["caminho"]) == str(row["anexo_path"])


def test_json_nao_pode_injetar_caminho_de_anexo(tmp_path, monkeypatch):
    """R-01: caminho arbitrario no JSON nao pode ser aceito."""
    app, f1, f2 = _app(tmp_path, monkeypatch)
    c = app.test_client()
    _login(c)
    csrf = _csrf(c)

    from pathlib import Path

    from nucleo.path_utils import documentacao_root

    base_dir = Path(__file__).resolve().parents[1]
    raiz = documentacao_root(base_dir)
    pasta_vitima = raiz / "funcionario_2"
    pasta_vitima.mkdir(parents=True, exist_ok=True)
    vitima = pasta_vitima / "atestado_sintetico.txt"
    vitima.write_text("DOCUMENTO SINTETICO FUNCIONARIO 2", encoding="utf-8")
    caminho_rel = str(vitima.relative_to(base_dir)) if vitima.is_relative_to(base_dir) else str(vitima)

    r = c.post(
        "/api/v1/analytics/justifications",
        json={
            "funcionario_id": f1,
            "data": "2026-01-06",
            "descricao": "Tentativa de anexar documento alheio",
            "anexo_path": caminho_rel,
        },
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code in (200, 201), r.get_data(as_text=True)[:300]

    from nucleo.database import get_conn

    with get_conn() as conn:
        row = conn.execute(
            "SELECT anexo_path FROM justificativas_ponto ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert not str(row["anexo_path"] or "").strip(), (
        "caminho de anexo injetado pelo cliente nao pode ser persistido"
    )


def test_edicao_nao_pode_injetar_caminho_de_anexo(tmp_path, monkeypatch):
    app, f1, f2 = _app(tmp_path, monkeypatch)
    c = app.test_client()
    _login(c)
    csrf = _csrf(c)
    r = _criar_com_anexo(c, csrf, f1)
    assert r.status_code in (200, 201)

    from nucleo.database import get_conn

    with get_conn() as conn:
        jid = int(conn.execute("SELECT id FROM justificativas_ponto LIMIT 1").fetchone()[0])

    from pathlib import Path

    from nucleo.path_utils import documentacao_root

    base_dir = Path(__file__).resolve().parents[1]
    raiz = documentacao_root(base_dir)
    pasta_vitima = raiz / "funcionario_2"
    pasta_vitima.mkdir(parents=True, exist_ok=True)
    vitima = pasta_vitima / "atestado_sintetico.txt"
    vitima.write_text("DOCUMENTO SINTETICO FUNCIONARIO 2", encoding="utf-8")
    caminho_rel = str(vitima.relative_to(base_dir)) if vitima.is_relative_to(base_dir) else str(vitima)

    ru = c.patch(
        f"/api/v1/analytics/justifications/{jid}",
        json={"anexo_path": caminho_rel},
        headers={"X-CSRFToken": csrf},
    )
    assert ru.status_code in (200, 400, 403), ru.get_data(as_text=True)[:300]

    with get_conn() as conn:
        row = conn.execute(
            "SELECT anexo_path FROM justificativas_ponto WHERE id=?", (jid,)
        ).fetchone()
    assert caminho_rel not in str(row["anexo_path"] or "")


def test_download_do_proprio_anexo_permitido(tmp_path, monkeypatch):
    app, f1, f2 = _app(tmp_path, monkeypatch)
    c = app.test_client()
    _login(c)
    csrf = _csrf(c)
    r = _criar_com_anexo(c, csrf, f1)
    assert r.status_code in (200, 201)

    from nucleo.database import get_conn

    with get_conn() as conn:
        jid = int(conn.execute("SELECT id FROM justificativas_ponto LIMIT 1").fetchone()[0])

    rd = c.get(f"/api/v1/analytics/justifications/{jid}/attachment")
    assert rd.status_code == 200, rd.get_data(as_text=True)[:300]
    assert b"CONTEUDO SINTETICO PROPRIO" in rd.data


def test_download_de_anexo_de_outro_funcionario_bloqueado(tmp_path, monkeypatch):
    """R-01: registro legado apontando para documento de terceiro e recusado."""
    app, f1, f2 = _app(tmp_path, monkeypatch)
    c = app.test_client()
    _login(c)
    _csrf(c)

    from pathlib import Path

    from nucleo.path_utils import documentacao_root

    base_dir = Path(__file__).resolve().parents[1]
    raiz = documentacao_root(base_dir)
    pasta_vitima = raiz / "funcionario_2"
    pasta_vitima.mkdir(parents=True, exist_ok=True)
    vitima = pasta_vitima / "atestado_sintetico.txt"
    vitima.write_text("DOCUMENTO SINTETICO FUNCIONARIO 2", encoding="utf-8")
    caminho_rel = str(vitima.relative_to(base_dir)) if vitima.is_relative_to(base_dir) else str(vitima)

    # Vinculo legado gravado direto no banco (sem registro no servidor).
    from nucleo.database import get_conn

    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO justificativas_ponto (
                funcionario_id, data, tipo, descricao, status, anexo_path,
                criado_por, criado_em, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
            (int(f1), "2026-01-07", "atestado", "Legado", "pendente", caminho_rel, "teste"),
        )
        jid = int(cur.lastrowid)
        conn.commit()

    rd = c.get(f"/api/v1/analytics/justifications/{jid}/attachment")
    assert rd.status_code in (403, 404), (
        f"download cruzado deveria ser bloqueado, obtive {rd.status_code}"
    )
    assert b"DOCUMENTO SINTETICO FUNCIONARIO 2" not in rd.data


def test_vinculo_do_servidor_autoriza_leitura():
    """R-01: com vinculo registrado, a leitura do proprio anexo e permitida."""
    import tempfile as tf
    from pathlib import Path

    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.documentos_vinculo import (
        anexo_pertenece_ao_funcionario,
        registrar_vinculo,
    )

    d = tf.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    raiz = Path(d) / "documentacao"
    (raiz / "pasta").mkdir(parents=True)
    arquivo = raiz / "pasta" / "doc.txt"
    arquivo.write_text("x", encoding="utf-8")
    rel = str(arquivo.relative_to(Path(d)))

    from modelos.funcionarios_model import add_funcionario

    add_funcionario("Sintetico", "33344455566", "", "", "Analista", 10, "2026-01-01", "Ativo")
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO justificativas_ponto (
                funcionario_id, data, tipo, descricao, status, criado_por, criado_em, atualizado_em
            ) VALUES (1, '2026-01-05', 'atestado', 'x', 'pendente', 'teste', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """
        )
        jid = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        registrar_vinculo(conn, jid, 1, rel)
        conn.commit()
        assert anexo_pertenece_ao_funcionario(conn, jid, 1, rel, raiz, "Qualquer") is True
        assert anexo_pertenece_ao_funcionario(conn, jid, 1, rel, raiz, "Outro") is True
        # caminho diferente do vinculado nao e aceito
        assert anexo_pertenece_ao_funcionario(conn, jid, 1, "outro/caminho.txt", raiz, "Qualquer") is False


def test_portal_funcionario_envia_e_le_o_proprio_anexo(tmp_path, monkeypatch):
    """R-01: o envio interno confiavel do Portal continua funcionando."""
    import io as _io
    import re as _re

    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    monkeypatch.setenv(
        "FOLHA_PONTO_DOCUMENTACAO_DIR", str(tmp_path / "documentacao")
    )
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Portal Um", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    add_usuario("portal.um", "SenhaForte1", "padrao", fid)
    with get_conn() as conn:
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='portal.um'"
        )
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        portal_uid = int(
            conn.execute("SELECT id FROM usuarios WHERE username='portal.um'").fetchone()[0]
        )
        sign_user(conn, uid)
        sign_user(conn, portal_uid)
        conn.commit()

    app = create_app({"TESTING": True})
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = _re.search(r'name="csrf_token" value="([^"]+)"', page)
    r = c.post(
        "/login",
        data={"username": "portal.um", "password": "SenhaForte1", "csrf_token": m.group(1) if m else ""},
    )
    assert r.status_code in (200, 302)

    body = c.get("/app/funcionario").get_data(as_text=True)
    m2 = _re.search(r'name="csrf_token" value="([^"]+)"', body)
    csrf = m2.group(1) if m2 else ""
    rp = c.post(
        "/api/v1/portal/justificativas",
        data={
            "csrf_token": csrf,
            "data": "2026-01-05",
            "descricao": "Atestado do portal",
            "tipo": "atestado",
            "anexo": (_io.BytesIO(b"ANEXO DO PORTAL"), "atestado.txt"),
        },
        content_type="multipart/form-data",
    )
    assert rp.status_code == 200, rp.get_data(as_text=True)[:300]

    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, anexo_path FROM justificativas_ponto ORDER BY id DESC LIMIT 1"
        ).fetchone()
        vinculo = conn.execute(
            "SELECT justificativa_id, caminho FROM justificativa_anexos"
        ).fetchone()
    assert row is not None and row["anexo_path"]
    assert vinculo is not None
    assert int(vinculo["justificativa_id"]) == int(row["id"])

    rd = c.get(f"/api/v1/portal/documentos/justificativas/{int(row['id'])}")
    assert rd.status_code == 200, rd.get_data(as_text=True)[:300]
    assert b"ANEXO DO PORTAL" in rd.data
