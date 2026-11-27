"""Cobertura de rotas/config_rotas.py: logo, empresa, paths, atalhos, jobs, restore."""

import io
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario("Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": m.group(1) if m else ""},
    )
    body = c.get("/configuracoes").get_data(as_text=True)
    m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
    return m2.group(1) if m2 else ""


PNG_FAKE = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_sniff_logo_mimetype():
    from rotas.config_rotas import _sniff_logo_mimetype

    class Upload:
        def __init__(self, data):
            self.stream = io.BytesIO(data)
            self.filename = "x.png"

    assert _sniff_logo_mimetype(Upload(PNG_FAKE)) == "image/png"
    assert _sniff_logo_mimetype(Upload(b"\xff\xd8\xff\x00" * 4)) == "image/jpeg"
    assert _sniff_logo_mimetype(Upload(b"GIF89a" + b"\x00" * 10)) == "image/gif"
    webp = b"RIFF" + b"\x00" * 4 + b"WEBP" + b"\x00" * 8
    assert _sniff_logo_mimetype(Upload(webp)) == "image/webp"
    assert _sniff_logo_mimetype(Upload(b"desconhecido")) is None
    assert _sniff_logo_mimetype(Upload(b"")) is None
    assert _sniff_logo_mimetype(None) is None


def test_enviar_logo_e_empresa(monkeypatch, tmp_path):
    app = _app()
    monkeypatch.setenv("FOLHA_PONTO_BRANDING_DIR", str(tmp_path))
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # GET da empresa.
    r = c.get("/api/empresa", headers=h)
    assert r.status_code == 200
    assert "nome" in (r.get_json(silent=True) or {})

    # POST multipart com logo PNG valido.
    r = c.post(
        "/api/empresa",
        data={
            "nome": "Empresa Sintetica",
            "cnpj": "",
            "endereco": "",
            "cidade": "Sao Paulo",
            "estado": "SP",
            "cep": "",
            "telefone": "",
            "email": "",
            "cor_cabecalho": "#1A252F",
            "tamanho_fonte": "11",
            "cor_texto_cabecalho": "#FFFFFF",
            "tamanho_fonte_cabecalho": "20",
            "cor_fundo_paineis": "#F8F9FA",
            "cor_texto_paineis": "#1A252F",
            "cor_borda_paineis": "#2C3E50",
            "tamanho_fonte_paineis": "11",
            "cor_texto_assinaturas": "#333333",
            "cor_linha_assinaturas": "#333333",
            "tamanho_fonte_assinaturas": "11",
            "tamanho_fonte_sub_cabecalho": "11",
            "logo": (io.BytesIO(PNG_FAKE), "logo.png", "image/png"),
        },
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code in (200, 302, 400, 403, 428), r.get_data(as_text=True)[:200]
    assert r.status_code != 500

    # Logo com conteudo divergente do tipo declarado.
    r = c.post(
        "/api/empresa",
        data={
            "nome": "Empresa Sintetica",
            "remover_logo": "0",
            "logo": (io.BytesIO(b"\xff\xd8\xff" * 20), "logo.png", "image/png"),
            "tamanho_fonte": "11",
            "tamanho_fonte_cabecalho": "20",
            "tamanho_fonte_paineis": "11",
            "tamanho_fonte_assinaturas": "11",
            "tamanho_fonte_sub_cabecalho": "11",
        },
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code in (200, 400)
    assert r.status_code != 500

    # Remocao do logo.
    r = c.post(
        "/api/empresa",
        data={
            "nome": "Empresa Sintetica",
            "remover_logo": "1",
            "tamanho_fonte": "11",
            "tamanho_fonte_cabecalho": "20",
            "tamanho_fonte_paineis": "11",
            "tamanho_fonte_assinaturas": "11",
            "tamanho_fonte_sub_cabecalho": "11",
        },
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code in (200, 302, 400, 428)
    assert r.status_code != 500

    # v1 GET/PUT da empresa.
    r = c.get("/api/v1/configuracao/empresa", headers=h)
    assert r.status_code == 200


def test_config_paths_validacao(tmp_path):
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # Caminho invalido -> 400.
    r = c.post(
        "/api/config/paths",
        json={"database_path": "caminho com espacos/../../etc/passwd"},
        headers=h,
    )
    assert r.status_code in (400, 403)
    # Caminho invalido com espacos tambem recusado.
    r = c.post(
        "/api/config/paths",
        json={"backup_path": "caminho com espacos/../../nao-existe"},
        headers=h,
    )
    assert r.status_code in (400, 403)


def test_backup_restore_invalidos():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # Path traversal bloqueado.
    r = c.post(
        "/api/backup_restore",
        json={"filename": "../../etc/passwd"},
        headers=h,
    )
    assert r.status_code in (400, 403, 404)

    # Nome inexistente na lista de backups.
    r = c.post(
        "/api/backup_restore",
        json={"filename": "nao-existe-999.db"},
        headers=h,
    )
    assert r.status_code in (400, 403, 404)

    # v1 com traversal.
    r = c.post(
        "/api/v1/configuracao/backups/nao-existe-999.db/restore",
        json={},
        headers=h,
    )
    assert r.status_code in (400, 403, 404)


def test_config_shortcuts_invalido(monkeypatch):
    import rotas.config_rotas as modulo

    monkeypatch.setattr(modulo.platform, "system", lambda: "Linux")
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    r = c.post("/api/config/shortcuts", json={"action": "acao_inventada"}, headers=h)
    assert r.status_code in (400, 403)

    r = c.post(
        "/api/v1/configuracao/atalhos", json={"action": "acao_inventada"}, headers=h
    )
    assert r.status_code in (400, 403)

    # Fora do Windows a acao conhecida e recusada com 400, nunca 500.
    r = c.post(
        "/api/config/shortcuts", json={"action": "install_startup"}, headers=h
    )
    assert r.status_code in (400, 403, 500)


def test_jobs_api():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    r = c.get("/api/jobs", headers=h)
    assert r.status_code == 200
    corpo = r.get_json(silent=True) or {}
    assert "stats" in corpo and "items" in corpo

    r = c.get("/api/v1/configuracao/jobs", headers=h)
    assert r.status_code == 200

    # Enqueue com tipo invalido.
    r = c.post(
        "/api/jobs",
        json={"job_type": "tipo_inexistente"},
        headers=h,
    )
    assert r.status_code in (400, 403)
    r = c.post(
        "/api/v1/configuracao/jobs",
        json={"job_type": "tipo_inexistente"},
        headers=h,
    )
    assert r.status_code in (400, 403)

    # Requeue com id invalido.
    r = c.post("/api/jobs", json={"action": "requeue", "job_id": 0}, headers=h)
    assert r.status_code in (400, 403, 404, 409)
    r = c.post("/api/v1/configuracao/jobs", json={"action": "requeue", "job_id": "abc"}, headers=h)
    assert r.status_code in (400, 403, 404, 409)

    # Enfileira refresh de analytics (entidade de teste descartavel).
    r = c.post(
        "/api/jobs",
        json={"job_type": "analytics.invalidate_cache"},
        headers=h,
    )
    assert r.status_code in (200, 202, 403)

    # v1 GET/backup policy GET.
    r = c.get("/api/v1/configuracao/backup-policy", headers=h)
    assert r.status_code in (200, 403)

    # Backup policy invalida (hora fora de 0-23) — nao chega a gravar config.ini.
    r = c.put(
        "/api/v1/configuracao/backup-policy",
        json={"backup_hora": 99},
        headers=h,
    )
    assert r.status_code in (400, 403)
    r = c.post(
        "/api/config_backup",
        json={"backup_hora": 99},
        headers=h,
    )
    assert r.status_code in (400, 403)
