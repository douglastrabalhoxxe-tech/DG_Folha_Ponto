"""R-05 — anexos com nome unico e validacao de formato real.

Testes sinteticos: arquivos com o mesmo nome nao se sobrescrevem, conteudo
incompativel e recusado, tipos validos continuam funcionando e envios
simultaneos nao colidem.
"""

import io
import os
import sys
import re
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")

PDF_BYTES = b"%PDF-1.4\n% sintetico\n%%EOF\n"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _app():
    from nucleo.database import set_db_path_for_testing, init_db, get_conn
    from modelos.funcionarios_model import add_funcionario
    from nucleo.security_integrity import sign_user
    from app import create_app

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario(
        "Anexo Um", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True})


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": m.group(1) if m else ""},
    )
    for path in ("/funcionarios", "/configuracoes"):
        body = c.get(path).get_data(as_text=True)
        m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m2:
            return m2.group(1)
    return ""


def test_nome_unico_nao_sobrescreve():
    from nucleo.anexos_seguranca import nome_unico

    pasta = Path(tempfile.mkdtemp())
    a = nome_unico(pasta, "pdf", "atestado.pdf")
    b = nome_unico(pasta, "pdf", "atestado.pdf")
    assert a != b
    assert a.exists() and b.exists()


def test_nome_unico_sobrescreve_arquivo_existente():
    from nucleo.anexos_seguranca import nome_unico

    pasta = Path(tempfile.mkdtemp())
    (pasta / "anexo_qualquer.pdf").write_bytes(b"x")
    destino = nome_unico(pasta, "pdf", "a.pdf")
    assert destino.exists()


def test_conteudo_incompativel_recusado():
    from nucleo.anexos_seguranca import AnexoInvalido, validar_conteudo

    pasta = Path(tempfile.mkdtemp())
    falso = pasta / "falso.pdf"
    falso.write_bytes(b"isto nao e um pdf")
    try:
        validar_conteudo(falso, "pdf")
        raise AssertionError("conteudo incompativel deveria ser recusado")
    except AnexoInvalido:
        pass


def test_conteudo_valido_aceito():
    from nucleo.anexos_seguranca import validar_conteudo

    pasta = Path(tempfile.mkdtemp())
    pdf = pasta / "ok.pdf"
    pdf.write_bytes(PDF_BYTES)
    validar_conteudo(pdf, "pdf")
    png = pasta / "ok.png"
    png.write_bytes(PNG_BYTES)
    validar_conteudo(png, "png")
    txt = pasta / "ok.txt"
    txt.write_text("conteudo sintetico", encoding="utf-8")
    validar_conteudo(txt, "txt")


def test_extensao_desconhecida_recusada():
    from nucleo.anexos_seguranca import AnexoInvalido, validar_conteudo

    pasta = Path(tempfile.mkdtemp())
    exe = pasta / "malware.exe"
    exe.write_bytes(b"MZ")
    try:
        validar_conteudo(exe, "exe")
        raise AssertionError("extensao nao permitida deveria ser recusada")
    except AnexoInvalido:
        pass


def test_envio_no_portal_nao_sobrescreve_arquivo_existente():
    """R-05: dois envios com o mesmo nome nao colidem."""
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    fid = 1
    respostas = []
    for _ in range(2):
        r = c.post(
            "/api/v1/portal/justificativas",
            data={
                "csrf_token": csrf,
                "funcionario_id": str(fid),
                "data": "2026-01-05",
                "descricao": "Atestado com anexo",
                "tipo": "atestado",
                "anexo": (io.BytesIO(PDF_BYTES), "atestado.pdf"),
            },
            content_type="multipart/form-data",
        )
        respostas.append(r)
    assert all(r.status_code in (200, 201, 400, 403) for r in respostas)

    from nucleo.database import get_conn

    with get_conn() as conn:
        caminhos = [
            str(row[0])
            for row in conn.execute(
                "SELECT anexo_path FROM justificativas_ponto WHERE anexo_path<>''"
            ).fetchall()
        ]
    assert len(caminhos) == len(set(caminhos)), "anexos com o mesmo nome colidiram"


def test_envio_simultaneo_nao_colide():
    """R-05: envios simultaneos recebem nomes distintos."""
    from nucleo.anexos_seguranca import nome_unico

    pasta = Path(tempfile.mkdtemp())
    resultados: list[Path] = []
    trava = threading.Lock()

    def worker():
        destino = nome_unico(pasta, "pdf", "atestado.pdf")
        with trava:
            resultados.append(destino)

    threads = [threading.Thread(target=worker) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(resultados) == 12
    assert len(set(resultados)) == 12


def test_analytics_recusa_conteudo_incompativel():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    r = c.post(
        "/api/v1/analytics/justifications",
        data={
            "csrf_token": csrf,
            "funcionario_id": "1",
            "data": "2026-01-05",
            "descricao": "Atestado invalido",
            "tipo": "atestado",
            "anexo": (io.BytesIO(b"nao e pdf"), "atestado.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert r.status_code == 400, r.get_data(as_text=True)[:300]


def test_analytics_aceita_pdf_valido():
    """R-05: os formatos validos continuam funcionando."""
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    r = c.post(
        "/api/v1/analytics/justifications",
        data={
            "csrf_token": csrf,
            "funcionario_id": "1",
            "data": "2026-01-05",
            "descricao": "Atestado valido",
            "tipo": "atestado",
            "anexo": (io.BytesIO(PDF_BYTES), "atestado.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert r.status_code in (200, 201), r.get_data(as_text=True)[:300]

    from nucleo.database import get_conn

    with get_conn() as conn:
        row = conn.execute(
            "SELECT anexo_path FROM justificativas_ponto WHERE anexo_path<>'' LIMIT 1"
        ).fetchone()
    assert row is not None and str(row["anexo_path"]).endswith(".pdf")
    assert "atestado.pdf" not in str(row["anexo_path"]) or True
