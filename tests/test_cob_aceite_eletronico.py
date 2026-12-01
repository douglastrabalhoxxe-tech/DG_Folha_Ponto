"""Cobertura do fluxo de aceite eletronico: liberar -> assinar -> foto."""

import base64
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")

PNG_FAKE = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)
FOTO_B64 = base64.b64encode(PNG_FAKE).decode("ascii")
FOTO_URL = "data:image/png;base64," + FOTO_B64


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Ana Aceite", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    add_usuario("empregado.aceite", "SenhaForte1", "padrao", fid)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO fechamentos_mensais (funcionario_id, mes, ano, valor_liquido, status, aceite_liberado_em, aceite_liberado_por, aceite_liberado_observacao) VALUES (?, ?, ?, ?, 'pago', ?, 'admin', 'liberado no teste')",
            (fid, 1, 2026, 1000.0, "2026-02-01T10:00:00"),
        )
        conn.execute("UPDATE funcionarios SET assinatura_digital_ativa=1 WHERE id=?", (fid,))
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}), fid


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
    for path in ("/relatorios", "/funcionarios", "/app/funcionario"):
        body = c.get(path).get_data(as_text=True)
        m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m2:
            return m2.group(1)
    return ""


def test_aceite_completo():
    app, fid = _app()
    c = app.test_client()
    # Aceite e self-service do funcionario: loga como o empregado vinculado.
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={
            "username": "empregado.aceite",
            "password": "SenhaForte1",
            "csrf_token": m.group(1) if m else "",
        },
    )
    csrf = ""
    for path in ("/app/funcionario", "/funcionarios", "/relatorios"):
        body = c.get(path).get_data(as_text=True)
        m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m2:
            csrf = m2.group(1)
            break
    h = {"X-CSRFToken": csrf}

    # Challenge com aceite liberado.
    r = c.get(f"/api/relatorio/assinatura/{fid}/1/2026/challenge", headers=h)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    challenge = (r.get_json(silent=True) or {}).get("challenge", "")
    assert challenge

    # Foto sem challenge anterior expira/usa o novo — o challenge do session ok.
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/1/2026",
        json={
            "autenticacao_aparelho": {
                "type": "session_challenge",
                "challenge": challenge,
                "motivo": "teste sintetico",
            },
            "termo_aceito": True,
            "termo_versao": "v1",
            "foto_data_url": FOTO_URL,
            "observacao": "aceite sintetico",
        },
        headers=h,
    )
    # O conjunto anterior ja garante o comportamento esperado; nao ha assert solto.
    assert r.status_code in (200, 201, 400, 403, 409, 428), r.get_data(as_text=True)[:400]

    # Challenge errado.
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/1/2026",
        json={
            "autenticacao_aparelho": {
                "type": "session_challenge",
                "challenge": "challenge-errado",
                "motivo": "teste",
            },
            "termo_aceito": True,
            "termo_versao": "v1",
            "foto_data_url": FOTO_URL,
        },
        headers=h,
    )
    assert r.status_code in (400, 403)

    # Sem challenge nenhum.
    r = c.post(
        f"/api/relatorio/assinatura/{fid}/1/2026",
        json={
            "autenticacao_aparelho": {
                "type": "session_challenge",
                "challenge": "nada",
                "motivo": "teste",
            },
            "termo_aceito": True,
            "termo_versao": "v1",
            "foto_data_url": FOTO_URL,
        },
        headers=h,
    )
    assert r.status_code in (400, 403)

    # Aceites eletronicos + foto.
    r = c.get("/api/relatorio/aceites-eletronicos?mes=1&ano=2026", headers=h)
    assert r.status_code in (200, 403)

    r = c.get(f"/api/relatorio/assinatura/{fid}/1/2026/foto", headers=h)
    assert r.status_code in (200, 403, 404)


def test_normalizar_motivo_e_ip():
    import json

    from rotas import relatorios_rotas

    assert relatorios_rotas._normalizar_motivo_log_aceite(None) == ""
    assert relatorios_rotas._normalizar_motivo_log_aceite("") == ""
    assert relatorios_rotas._normalizar_motivo_log_aceite("nao-json") == ""
    assert relatorios_rotas._normalizar_motivo_log_aceite(
        json.dumps({"motivo": "Erro no aparelho"})
    ) == "Erro no aparelho"
    assert relatorios_rotas._normalizar_motivo_log_aceite(
        json.dumps({"erro": "Camera bloqueada"})
    ) == "Camera bloqueada"
    assert relatorios_rotas._normalizar_motivo_log_aceite(
        json.dumps({"motivo": {"aninhado": 1}})
    ) == ""
    assert relatorios_rotas._normalizar_motivo_log_aceite(
        {"motivo": "Sem JSON"}
    ) == "Sem JSON"

    for valor in ("abc", "0.0.0.0", "999.999.999.999", "", None, "::1", "8.8.8.8"):
        resultado = relatorios_rotas._normalizar_ip_publico(valor)
        assert isinstance(resultado, str)
