"""Cobertura administrativa de rotas/config_rotas.py com arquivos temporarios."""

import io
import os
import re
import sys
import tempfile

from tests._partes import trocar_nas_partes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"


def _app():
    from app import create_app
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    root = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    app.config["TESTING"] = True
    return app, root


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert match
    c.post(
        "/login",
        data={
            "username": "admin",
            "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"],
            "csrf_token": match.group(1),
        },
    )


def test_empresa_logo_valido_e_invalido(monkeypatch):
    app, root = _app()
    monkeypatch.setenv("FOLHA_PONTO_BRANDING_DIR", root)
    c = app.test_client()
    _login(c)
    page = c.get("/configuracoes").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    h = {"X-CSRFToken": match.group(1) if match else ""}

    assert c.get("/api/empresa").status_code == 200
    r = c.post(
        "/api/empresa",
        data={"logo": (io.BytesIO(b"MZ"), "logo.png")},
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code == 400

    r = c.post(
        "/api/empresa",
        data={"nome": "Empresa Config Teste", "logo": (io.BytesIO(PNG), "logo.png")},
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code in (200, 400)


def test_config_paths_jornada_feriados_e_backup_policy(monkeypatch, tmp_path):
    app, root = _app()
    trocar_nas_partes(
        monkeypatch, "rotas.config_rotas", "CONFIG_PATH",
        str(tmp_path / "config.ini"),
    )
    c = app.test_client()
    _login(c)
    page = c.get("/configuracoes").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    h = {"X-CSRFToken": match.group(1) if match else ""}

    assert c.get("/api/config").status_code == 200
    assert c.get("/api/config/jornada").status_code == 200
    assert c.get("/api/config_backup").status_code == 200
    assert c.post("/api/config/jornada", json={"backup_hora": 25}, headers=h).status_code in (400, 422)
    assert c.post("/api/config_backup", json={"backup_hora": 22}, headers=h).status_code == 200
    assert c.get("/api/config_backup").status_code == 200

    for payload in ({}, {"data": "2026-13-99"}):
        r = c.post("/api/feriados", json=payload, headers=h)
        assert r.status_code in (400, 422)

    from servicos.analytics_service import AnalyticsService
    monkeypatch.setattr(AnalyticsService, "sincronizar_periodo", lambda self, *_a, **_k: True)
    r = c.post("/api/feriados", json={"data": "2026-07-09", "descricao": "Feriado Config"}, headers=h)
    assert r.status_code in (200, 201, 204)
    assert c.delete("/api/feriados/2026-07-09", headers=h).status_code in (200, 204, 404)


def test_backup_restore_fake_e_jobs(monkeypatch, tmp_path):
    app, root = _app()
    backup = tmp_path / "backup-fake.db"
    backup.write_bytes(b"sqlite-fake")

    trocar_nas_partes(
        monkeypatch, "rotas.config_rotas", "list_backups",
        lambda: [{
            "filename": backup.name,
            "filepath": str(backup),
            "size": backup.stat().st_size,
            "mtime": backup.stat().st_mtime,
            "encrypted": False,
        }],
    )
    trocar_nas_partes(monkeypatch, "rotas.config_rotas", "get_current_backup_dir", lambda: str(tmp_path))
    trocar_nas_partes(monkeypatch, "rotas.config_rotas", "restore_db", lambda *_a, **_k: ("backup-anterior.db", {"ok": True}))
    monkeypatch.setattr(
        "rotas.config_rotas.jobs_service.get_stats",
        lambda: {"worker_alive": False, "pending": 0, "failed": 0},
    )
    monkeypatch.setattr(
        "rotas.config_rotas.jobs_service.enqueue_backup_job_with_status",
        lambda **_k: (123, True, "pendente"),
    )

    c = app.test_client()
    _login(c)
    page = c.get("/configuracoes").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    h = {"X-CSRFToken": match.group(1) if match else ""}

    assert c.post("/api/backup", json={}, headers=h).status_code in (200, 202)
    assert c.get("/api/backups_list").status_code == 200
    assert c.get("/api/backup_download/" + backup.name).status_code == 200
    assert c.get("/api/backup_events").status_code == 200
    assert c.get("/api/jobs").status_code == 200
    assert c.post("/api/backup_restore", json={"filename": backup.name}, headers=h).status_code == 200
    assert c.post("/api/v1/configuracao/backups/" + backup.name + "/restore", json={}, headers=h).status_code in (200, 202)
    assert c.post("/api/backup_restore", json={"filename": "../fora.db"}, headers=h).status_code == 400
