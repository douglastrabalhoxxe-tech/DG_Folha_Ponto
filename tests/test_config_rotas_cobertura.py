"""Cobertura de rotas/config_rotas.py — helpers puros e endpoints (sem escrever
no config.ini operacional: CONFIG_PATH monkeypatchado ou open interceptado)."""

import os
import re
import sys
import tempfile

from tests._partes import trocar_nas_partes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


class _CsrfClient:
    def __init__(self, client, token):
        self._client = client
        self._h = {"X-CSRFToken": token}

    def __getattr__(self, name):
        return getattr(self._client, name)

    def _inject(self, kw):
        headers = dict(self._h)
        headers.update(kw.get("headers") or {})
        kw["headers"] = headers
        return kw

    def post(self, path, **kw):
        return self._client.post(path, **self._inject(kw))

    def put(self, path, **kw):
        return self._client.put(path, **self._inject(kw))

    def patch(self, path, **kw):
        return self._client.patch(path, **self._inject(kw))

    def delete(self, path, **kw):
        return self._client.delete(path, **self._inject(kw))

    def open(self, path, method="GET", **kw):
        if str(method).upper() in {"POST", "PUT", "PATCH", "DELETE"}:
            return self._client.open(path, method=method, **self._inject(kw))
        return self._client.open(path, method=method, **kw)


def _csrf_fresco(c, paginas):
    for candidate in paginas:
        body = c.get(candidate).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m:
            return m.group(1)
    return ""


def _login_web(c, username, password=os.environ["FOLHA_PONTO_SENHA_TESTE"]):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": username, "password": password, "csrf_token": m.group(1)})


def _app():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True, "WTF_CSRF_SSL_STRICT": False})


def _admin_web():
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    app = _app()
    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    c = app.test_client()
    _login_web(c, "admin", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"])
    token = _csrf_fresco(c, ("/configuracoes",))
    return app, _CsrfClient(c, token)


def _padrao_web():
    from modelos.usuarios_model import add_usuario, grant_permission

    app = _app()
    with app.app_context():
        add_usuario("cfg.user", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        grant_permission("cfg.user", "ponto.view")
    c = app.test_client()
    _login_web(c, "cfg.user")
    # Get CSRF token from login page (which we just accessed during login)
    token = _csrf_fresco(c, ("/login", "/ponto", "/conta/seguranca"))
    return app, _CsrfClient(c, token)


# ============================================================================
# A) Helpers puros
# ============================================================================
def test_tray_startup_task_enabled_linux():
    from rotas.config_rotas import _tray_startup_task_enabled

    assert _tray_startup_task_enabled() is False


def test_allowed_logo_casos():
    from rotas.config_rotas import _allowed_logo

    assert _allowed_logo("logo.png") is True
    assert _allowed_logo("logo.JPG") is True
    assert _allowed_logo("logo.exe") is False
    assert _allowed_logo("sem-ext") is False
    assert _allowed_logo(".png") is True  # extensão válida, sem nome — comportamento atual


def test_startup_e_taskbar_dirs_sem_env(monkeypatch):
    from rotas.config_rotas import _desktop_dir, _startup_dir, _taskbar_dir

    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.delenv("USERPROFILE", raising=False)
    assert _startup_dir() is None
    assert _taskbar_dir() is None
    assert _desktop_dir() is None


def test_startup_taskbar_desktop_dirs_com_env(monkeypatch, tmp_path):
    from rotas.config_rotas import _desktop_dir, _startup_dir, _taskbar_dir

    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert "Startup" in str(_startup_dir())
    assert "TaskBar" in str(_taskbar_dir())
    assert str(_desktop_dir()).endswith("Desktop")


def test_config_value_e_write_roundtrip_tmp(monkeypatch, tmp_path):
    import rotas.config_rotas as modulo

    ini = tmp_path / "config.ini"
    ini.write_text("[server]\nbackup_hora = 12\n", encoding="utf-8")
    trocar_nas_partes(monkeypatch, modulo, "CONFIG_PATH", ini)

    assert modulo._config_value("server", "backup_hora", "0") == "12"
    assert modulo._config_value("missing", "x", "padrao") == "padrao"
    modulo._write_config_values({"server": {"backup_hora": "7"}, "db": {"path": "/tmp/x.db"}})
    texto = ini.read_text(encoding="utf-8")
    assert "backup_hora = 7" in texto
    assert "path = /tmp/x.db" in texto


def test_runtime_paths_payload_retorna_dict(monkeypatch, tmp_path):
    import rotas.config_rotas as modulo

    ini = tmp_path / "config.ini"
    ini.write_text("[database]\npath = /tmp/x.db\n[backup]\npath = /tmp/backups\n", encoding="utf-8")
    trocar_nas_partes(monkeypatch, modulo, "CONFIG_PATH", ini)
    payload = modulo._runtime_paths_payload()
    assert isinstance(payload, dict)
    assert "config_path" in payload


def test_sniff_logo_mimetype_png_jpeg():
    from io import BytesIO

    from PIL import Image

    from rotas.config_rotas import _sniff_logo_mimetype

    class _Upload:
        def __init__(self, data, name):
            from io import BytesIO as _BytesIO

            self.stream = _BytesIO(data)
            self.filename = name

        def read(self):
            return self.stream.read()

    buf = BytesIO()
    Image.new("RGB", (8, 8), (10, 20, 30)).save(buf, "PNG")
    assert _sniff_logo_mimetype(_Upload(buf.getvalue(), "l.png")) == "image/png"
    buf = BytesIO()
    Image.new("RGB", (8, 8), (10, 20, 30)).save(buf, "JPEG")
    assert _sniff_logo_mimetype(_Upload(buf.getvalue(), "l.jpg")) == "image/jpeg"


def test_resolve_backup_restore_path_casos(monkeypatch, tmp_path):
    import rotas.config_rotas as modulo

    (tmp_path / "backup_ok.db").write_bytes(b"sqlite")
    (tmp_path / "backup_enc.db.enc").write_bytes(b"enc")
    trocar_nas_partes(monkeypatch, modulo, "list_backups", lambda: [{"filename": "backup_ok.db"}, {"filename": "backup_enc.db.enc"}])
    trocar_nas_partes(monkeypatch, modulo, "get_current_backup_dir", lambda: str(tmp_path))

    assert modulo._resolve_backup_restore_path("backup_ok.db") is not None
    assert modulo._resolve_backup_restore_path("backup_enc.db.enc") is not None
    assert modulo._resolve_backup_restore_path("../backup_ok.db") is None
    assert modulo._resolve_backup_restore_path("/tmp/backup_ok.db") is None
    assert modulo._resolve_backup_restore_path("desconhecido.db") is None
    assert modulo._resolve_backup_restore_path("backup.txt") is None
    assert modulo._resolve_backup_restore_path("") is None


def test_run_windows_script_nao_windows(monkeypatch):
    import rotas.config_rotas as modulo
    from rotas.config_rotas import _run_windows_script

    monkeypatch.setattr(modulo.platform, "system", lambda: "Linux")
    data, status = _run_windows_script(["schtasks.exe"])
    assert status == 400
    assert data["ok"] is False


# ============================================================================
# B) Endpoints administrativos — admin 200, padrão 403
# ============================================================================
def test_configuracoes_admin_200_e_padrao_403():
    app, c = _admin_web()
    assert c.get("/configuracoes").status_code == 200

    _, c2 = _padrao_web()
    assert c2.get("/configuracoes").status_code == 403


def test_api_config_get_admin_200():
    app, c = _admin_web()
    assert c.get("/api/v1/configuracao").status_code == 200


def test_api_empresa_get_e_put_admin():
    app, c = _admin_web()
    assert c.get("/api/v1/configuracao/empresa").status_code == 200
    r = c.put("/api/v1/configuracao/empresa", json={"nome": "Empresa Sintética"})
    assert r.status_code == 200


def test_api_config_paths_valida_e_invalida(monkeypatch):
    import rotas.config_rotas as modulo

    app, c = _admin_web()
    import tempfile

    trocar_nas_partes(monkeypatch, modulo, "_write_config_values", lambda updates: None)
    destino = os.path.join(tempfile.gettempdir(), "backups-sinteticos-cobertura")
    r = c.patch(
        "/api/v1/configuracao/caminhos",
        json={"backup_path": destino},
    )
    assert r.status_code == 200, r.get_data(as_text=True)[:300]

    r = c.patch("/api/v1/configuracao/caminhos", json={"database_path": "/etc/passwd"})
    assert r.status_code in (400, 403)


def test_api_config_jornada_get_e_put_admin():
    app, c = _admin_web()
    assert c.get("/api/v1/configuracao/jornada").status_code == 200
    r = c.put(
        "/api/v1/configuracao/jornada",
        json={"entrada1": "08:00", "saida1": "17:00", "entrada2": "", "saida2": ""},
    )
    assert r.status_code in (200, 400), r.get_data(as_text=True)[:300]


def test_atalhos_install_startup_nao_windows_400(monkeypatch):
    import rotas.config_rotas as modulo

    monkeypatch.setattr(modulo.platform, "system", lambda: "Linux")
    app, c = _admin_web()
    r = c.post("/api/v1/configuracao/atalhos", json={"action": "install_startup"})
    assert r.status_code == 400


def test_atalhos_acao_invalida_400():
    app, c = _admin_web()
    r = c.post("/api/v1/configuracao/atalhos", json={"action": "explode"})
    assert r.status_code == 400


def test_backup_policy_put_hora_invalida_400():
    app, c = _admin_web()
    r = c.put("/api/v1/configuracao/backup-policy", json={"backup_hora": 99})
    assert r.status_code == 400


def test_backup_policy_put_hora_valida(monkeypatch, tmp_path):
    app, c = _admin_web()
    ini_tmp = tmp_path / "config.ini"
    ini_tmp.write_text("[server]\nbackup_hora = 12\n", encoding="utf-8")
    real_open = open

    def fake_open(file, mode="r", *args, **kwargs):
        if str(file).endswith("config.ini") and "w" in mode:
            return real_open(ini_tmp, mode, *args, **kwargs)
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr("builtins.open", fake_open)
    r = c.put("/api/v1/configuracao/backup-policy", json={"backup_hora": 5})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert "backup_hora = 5" in ini_tmp.read_text(encoding="utf-8")


def test_backups_list_admin_200():
    app, c = _admin_web()
    r = c.get("/api/v1/configuracao/backups")
    assert r.status_code == 200


# ============================================================================
# C) Negações para usuário padrao sem config.manage
# ============================================================================
def test_empresa_put_padrao_403():
    _, c = _padrao_web()
    assert c.put("/api/v1/configuracao/empresa", json={"nome": "x"}).status_code == 403


def test_caminhos_padrao_403():
    _, c = _padrao_web()
    assert c.patch("/api/v1/configuracao/caminhos", json={"backup_path": "/tmp/x"}).status_code == 403


def test_atalhos_padrao_403():
    _, c = _padrao_web()
    assert c.post("/api/v1/configuracao/atalhos", json={"action": "remove_startup"}).status_code == 403


def test_backup_policy_padrao_403():
    _, c = _padrao_web()
    assert c.put("/api/v1/configuracao/backup-policy", json={"backup_hora": 5}).status_code == 403


def test_backup_post_padrao_403():
    _, c = _padrao_web()
    assert c.post("/api/v1/configuracao/backups", json={}).status_code == 403


def test_jornada_put_padrao_403():
    _, c = _padrao_web()
    assert c.put("/api/v1/configuracao/jornada", json={"entrada1": "08:00"}).status_code == 403


# ============================================================================
# D) Ramificações de erro e caminhos externos — lote 2
# ============================================================================

def test_tray_startup_task_enabled_windows(monkeypatch):
    import rotas.config_rotas as modulo

    class _R:
        def __init__(self, code, out):
            self.returncode = code
            self.stdout = out

    monkeypatch.setattr(modulo.platform, "system", lambda: "Windows")
    monkeypatch.setattr(
        modulo.subprocess,
        "run",
        lambda *a, **k: _R(0, "<Enabled>true</Enabled>"),
    )
    assert modulo._tray_startup_task_enabled() is True
    monkeypatch.setattr(
        modulo.subprocess,
        "run",
        lambda *a, **k: _R(0, "<Enabled>false</Enabled>"),
    )
    assert modulo._tray_startup_task_enabled() is False
    monkeypatch.setattr(
        modulo.subprocess,
        "run",
        lambda *a, **k: _R(1, "error"),
    )
    assert modulo._tray_startup_task_enabled() is False


def test_run_windows_script_windows_ok(monkeypatch):
    import rotas.config_rotas as modulo

    class _R:
        def __init__(self, code, out, err):
            self.returncode = code
            self.stdout = out
            self.stderr = err

    monkeypatch.setattr(modulo.platform, "system", lambda: "Windows")
    monkeypatch.setattr(
        modulo.subprocess,
        "run",
        lambda *a, **k: _R(0, "x" * 5000, "e" * 5000),
    )
    data, status = modulo._run_windows_script(["cmd"])
    assert status == 200
    assert data["returncode"] == 0
    assert len(data["stdout"]) == 4000

    monkeypatch.setattr(
        modulo.subprocess,
        "run",
        lambda *a, **k: _R(3, "out", "err"),
    )
    data, status = modulo._run_windows_script(["cmd"])
    assert status == 500
    assert data["ok"] is False


def test_sniff_logo_mimetype_sem_stream():
    from rotas.config_rotas import _sniff_logo_mimetype

    class _Upload:
        stream = None

    assert _sniff_logo_mimetype(_Upload()) is None


def test_sniff_logo_mimetype_stream_erro(monkeypatch):
    from rotas.config_rotas import _sniff_logo_mimetype

    class _Stream:
        def read(self, n):
            raise OSError("disco falhou")

        def seek(self, n):
            pass

    class _Upload:
        stream = _Stream()

    assert _sniff_logo_mimetype(_Upload()) is None


def test_sniff_logo_mimetype_oversized(monkeypatch):
    from rotas.config_rotas import _sniff_logo_mimetype

    class _Stream:
        def read(self, n):
            return b"\x00" * n

        def seek(self, n):
            pass

    class _Upload:
        stream = _Stream()

    assert _sniff_logo_mimetype(_Upload()) is None


def _png_bytes():
    return b"\x89PNG\r\n\x1a\n" + b"\xde\xad\xbe\xef" * 32


def test_empresa_logo_ext_invalida_400(monkeypatch):
    import io

    app, c = _admin_web()
    data = {"logo": (io.BytesIO(b"MZ" ), "logo.exe", "application/octet-stream")}
    r = c.post("/api/empresa", data=data, content_type="multipart/form-data")
    assert r.status_code == 400


def test_empresa_logo_ext_invalida_v1_400(monkeypatch):
    import io

    app, c = _admin_web()
    data = {"logo": (io.BytesIO(b"MZ" ), "logo.exe", "application/octet-stream")}
    r = c.put("/api/v1/configuracao/empresa", data=data, content_type="multipart/form-data")
    assert r.status_code == 400


def test_empresa_logo_mimetype_mismatch_v1_400():
    import io

    app, c = _admin_web()
    data = {"logo": (io.BytesIO(b"MZ not a png at all"), "logo.png", "image/png")}
    r = c.put("/api/v1/configuracao/empresa", data=data, content_type="multipart/form-data")
    assert r.status_code == 400


def test_empresa_logo_valido_para_branding_dir(monkeypatch, tmp_path):
    import io

    monkeypatch.setenv("FOLHA_PONTO_BRANDING_DIR", str(tmp_path))
    app, c = _admin_web()
    data = {"logo": (io.BytesIO(_png_bytes()), "logo.png", "image/png")}
    r = c.post("/api/empresa", data=data, content_type="multipart/form-data")
    assert r.status_code == 200
    arquivos = list(tmp_path.iterdir())
    assert arquivos, "logo nao foi gravado no branding dir"


def test_empresa_logo_valido_static_dir(monkeypatch, tmp_path):
    import io

    app, c = _admin_web()
    monkeypatch.setenv("FOLHA_PONTO_BRANDING_DIR", "")
    monkeypatch.setattr(app, "root_path", str(tmp_path))
    data = {"logo": (io.BytesIO(_png_bytes()), "logo.png", "image/png")}
    r = c.post("/api/empresa", data=data, content_type="multipart/form-data")
    assert r.status_code == 200
    assert list((tmp_path / "static" / "logo").iterdir())


def test_backups_list_erro_500(monkeypatch):
    import rotas.config_rotas as modulo

    app, c = _admin_web()

    def _falha(*a, **kw):
        raise RuntimeError("listagem quebrada")

    trocar_nas_partes(monkeypatch, modulo, "list_backups", _falha)
    r = c.get("/api/backups_list")
    assert r.status_code == 500
    r = c.get("/api/v1/configuracao/backups")
    assert r.status_code == 500


def test_backup_post_sucesso_e_falha(monkeypatch):
    import rotas.config_rotas as modulo

    app, c = _admin_web()

    class _Jobs:
        def enqueue_backup_job_with_status(self, **kw):
            return (42, True, "queued")

    monkeypatch.setattr(modulo.jobs_service, "enqueue_backup_job_with_status", _Jobs().enqueue_backup_job_with_status)
    r = c.post("/api/backup", json={})
    assert r.status_code == 200
    assert r.get_json()["created"] is True

    r = c.post("/api/v1/configuracao/backups", json={})
    assert r.status_code == 202

    monkeypatch.setattr(
        modulo.jobs_service,
        "enqueue_backup_job_with_status",
        lambda **kw: (42, False, "queued"),
    )
    r = c.post("/api/backup", json={})
    assert r.status_code == 200
    assert r.get_json()["created"] is False

    def _falha(**kw):
        raise RuntimeError("fila quebrada")

    monkeypatch.setattr(modulo.jobs_service, "enqueue_backup_job_with_status", _falha)
    r = c.post("/api/backup", json={})
    assert r.status_code == 500
    r = c.post("/api/v1/configuracao/backups", json={})
    assert r.status_code == 500


def test_backup_restore_pause_flow_sucesso(monkeypatch, tmp_path):
    import rotas.config_rotas as modulo

    app, c = _admin_web()
    backup = tmp_path / "backup_sintetico.db"
    backup.write_bytes(b"sqlite")

    calls = []

    class _Jobs:
        def get_stats(self):
            return {"worker_alive": True}

        def stop_worker(self, wait=True, timeout=30):
            calls.append(("stop_worker", wait, timeout))

        def start_worker(self):
            calls.append(("start_worker",))

    class _Telemetry:
        def is_alive(self):
            return True

        def stop(self, timeout=10):
            calls.append(("telemetry_stop", timeout))

        def start(self):
            calls.append(("telemetry_start",))

    trocar_nas_partes(monkeypatch, modulo, "list_backups", lambda: [{"filename": "backup_sintetico.db", "size": 6, "mtime": 0, "filepath": str(backup)}])
    trocar_nas_partes(monkeypatch, modulo, "get_current_backup_dir", lambda: str(tmp_path))
    trocar_nas_partes(monkeypatch, modulo, "restore_db", lambda *a, **kw: ("anterior.db", {"ok": True}))
    trocar_nas_partes(monkeypatch, modulo, "jobs_service", _Jobs())
    trocar_nas_partes(monkeypatch, modulo, "telemetry_service", _Telemetry())

    r = c.post("/api/backup_restore", json={"filename": "backup_sintetico.db"})
    assert r.status_code == 200
    assert calls[:2] == [("stop_worker", True, 30), ("telemetry_stop", 10)]
    assert ("start_worker",) in calls
    assert ("telemetry_start",) in calls

    r = c.post("/api/v1/configuracao/backups/backup_sintetico.db/restore", json={})
    assert r.status_code == 200


def test_backup_restore_404_v1(monkeypatch, tmp_path):
    import rotas.config_rotas as modulo

    app, c = _admin_web()
    trocar_nas_partes(monkeypatch, modulo, "list_backups", lambda: [{"filename": "backup_sintetico.db", "size": 6, "mtime": 0, "filepath": str(tmp_path / "backup_sintetico.db")}])
    trocar_nas_partes(monkeypatch, modulo, "get_current_backup_dir", lambda: str(tmp_path))
    r = c.post("/api/backup_restore", json={"filename": "backup_sintetico.db"})
    assert r.status_code == 404
    r = c.post(
        "/api/v1/configuracao/backups/backup_sintetico.db/restore", json={}
    )
    assert r.status_code == 404


def test_backup_restore_exception_500(monkeypatch, tmp_path):
    import rotas.config_rotas as modulo

    app, c = _admin_web()
    backup = tmp_path / "backup_sintetico.db"
    backup.write_bytes(b"sqlite")
    trocar_nas_partes(monkeypatch, modulo, "list_backups", lambda: [{"filename": "backup_sintetico.db", "size": 6, "mtime": 0, "filepath": str(backup)}])
    trocar_nas_partes(monkeypatch, modulo, "get_current_backup_dir", lambda: str(tmp_path))

    def _falha(*a, **kw):
        raise RuntimeError("restore quebrado")

    trocar_nas_partes(monkeypatch, modulo, "restore_db", _falha)
    r = c.post("/api/backup_restore", json={"filename": "backup_sintetico.db"})
    assert r.status_code == 500
    r = c.post("/api/v1/configuracao/backups/backup_sintetico.db/restore", json={})
    assert r.status_code == 500


def test_backup_download_v1_404_e_200(monkeypatch, tmp_path):
    import rotas.config_rotas as modulo

    app, c = _admin_web()
    backup = tmp_path / "backup_sintetico.db"
    backup.write_bytes(b"sqlite-bytes")
    trocar_nas_partes(monkeypatch, modulo, "list_backups", lambda: [{"filename": "backup_sintetico.db", "size": 11, "mtime": 0, "filepath": str(backup)}])
    trocar_nas_partes(monkeypatch, modulo, "get_current_backup_dir", lambda: str(tmp_path))

    r = c.get("/api/backup_download/backup_sintetico.db")
    assert r.status_code == 200

    r = c.get("/api/v1/configuracao/backups/backup_sintetico.db/download")
    assert r.status_code == 200
    assert r.headers.get("X-API-Version") == "1"

    r = c.get("/api/v1/configuracao/backups/../etc/passwd/download")
    assert r.status_code in (404, 400)


def test_backup_policy_excecao_500(monkeypatch):
    import rotas.config_rotas as modulo

    app, c = _admin_web()

    class _CP:
        def read(self, *a, **k):
            raise RuntimeError("config.ini ilegivel")

    monkeypatch.setattr(modulo._cp, "ConfigParser", _CP)
    r = c.post("/api/config_backup", json={"backup_hora": 5})
    assert r.status_code == 500
    r = c.put("/api/v1/configuracao/backup-policy", json={"backup_hora": 5})
    assert r.status_code == 500


def test_backup_policy_get_excecao_500(monkeypatch):
    import rotas.config_rotas as modulo

    app, c = _admin_web()

    class _CP:
        def read(self, *a, **k):
            raise RuntimeError("config.ini ilegivel")

    monkeypatch.setattr(modulo._cp, "ConfigParser", _CP)
    r = c.get("/api/config_backup")
    assert r.status_code == 500
    r = c.get("/api/v1/configuracao/backup-policy")
    assert r.status_code == 500


def test_config_paths_database_memory_mkdir(monkeypatch):
    import tempfile

    import rotas.config_rotas as modulo

    app, c = _admin_web()
    trocar_nas_partes(monkeypatch, modulo, "_write_config_values", lambda updates: None)
    alvo = os.path.join(tempfile.gettempdir(), "subdir-cobertura-banco", "novo.db")
    if os.path.exists(alvo):
        os.remove(alvo)
    r = c.patch("/api/v1/configuracao/caminhos", json={"database_path": alvo})
    assert r.status_code == 200
    assert os.path.isdir(os.path.dirname(alvo))


def test_jornada_put_v1_ok_200(monkeypatch, tmp_path):
    import servicos.ponto_import_service as pis

    ini_tmp = tmp_path / "config.ini"
    ini_tmp.write_text("[jornada]\n", encoding="utf-8")
    monkeypatch.setattr(pis, "CONFIG_PATH", str(ini_tmp))
    app, c = _admin_web()
    r = c.put(
        "/api/v1/configuracao/jornada",
        json={"entrada1": "08:00", "saida1": "12:00", "entrada2": "13:00", "saida2": "18:00"},
    )
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


def test_atalhos_acoes_windows(monkeypatch):
    import rotas.config_rotas as modulo

    app, c = _admin_web()

    def _run(args):
        return ({"ok": True, "returncode": 0, "stdout": "", "stderr": "", "paths": {}}, 200)

    trocar_nas_partes(monkeypatch, modulo, "_run_windows_script", _run)

    for action in ("install_startup", "remove_startup", "install_shortcuts"):
        r = c.post("/api/config/shortcuts", json={"action": action})
        assert r.status_code == 200
        r = c.post("/api/v1/configuracao/atalhos", json={"action": action})
        assert r.status_code == 200

    r = c.post("/api/config/shortcuts", json={"action": "desinstalar_tudo"})
    assert r.status_code == 400
    r = c.post("/api/v1/configuracao/atalhos", json={"action": "desinstalar_tudo"})
    assert r.status_code == 400


def test_atalhos_falha_v1_500(monkeypatch):
    import rotas.config_rotas as modulo

    app, c = _admin_web()

    def _run(args):
        return ({"ok": False, "error": "falhou"}, 500)

    trocar_nas_partes(monkeypatch, modulo, "_run_windows_script", _run)
    r = c.post("/api/v1/configuracao/atalhos", json={"action": "install_startup"})
    assert r.status_code == 500


def test_feriados_post_analytics_falha_enfileira(monkeypatch):
    import servicos.analytics_service as analytics_module
    import servicos.jobs_service as jobs_module

    app, c = _admin_web()

    def _sincronizar(self, mes, ano):
        raise RuntimeError("analytics fora do ar")

    monkeypatch.setattr(analytics_module.AnalyticsService, "sincronizar_periodo", _sincronizar)

    enqueued = []

    def _enfileirar(**kw):
        enqueued.append(kw)
        return 999

    monkeypatch.setattr(jobs_module.jobs_service, "enqueue_analytics_refresh", _enfileirar)
    r = c.post("/api/feriados", json={"data": "2026-12-25", "descricao": "Natal"})
    assert r.status_code == 200
    assert enqueued


def test_feriados_post_analytics_e_enqueue_falham(monkeypatch):
    import servicos.analytics_service as analytics_module
    import servicos.jobs_service as jobs_module

    app, c = _admin_web()

    def _sincronizar(self, mes, ano):
        raise RuntimeError("analytics fora do ar")

    monkeypatch.setattr(analytics_module.AnalyticsService, "sincronizar_periodo", _sincronizar)

    def _enfileirar(**kw):
        raise RuntimeError("fila fora do ar")

    monkeypatch.setattr(jobs_module.jobs_service, "enqueue_analytics_refresh", _enfileirar)
    r = c.post("/api/feriados", json={"data": "2026-12-26", "descricao": "Teste"})
    assert r.status_code == 200


def test_v1_feriados_post_201_e_delete(monkeypatch):
    import servicos.analytics_service as analytics_module

    app, c = _admin_web()

    monkeypatch.setattr(
        analytics_module.AnalyticsService,
        "sincronizar_periodo",
        lambda self, mes, ano: None,
    )
    r = c.post(
        "/api/v1/configuracao/feriados",
        json={"data": "2026-11-15", "descricao": "Feriado Teste"},
    )
    assert r.status_code == 201
    assert r.headers.get("Location", "").endswith("/api/v1/configuracao/feriados/2026-11-15")

    r = c.delete("/api/v1/configuracao/feriados/2026-11-15")
    assert r.status_code == 200


def test_v1_feriados_post_sem_campos_400():
    app, c = _admin_web()
    r = c.post("/api/v1/configuracao/feriados", json={"descricao": "Só descrição"})
    assert r.status_code == 400


def test_v1_feriados_permissao_negada_403():
    _, c = _padrao_web()
    assert c.get("/api/v1/configuracao/feriados/2026").status_code == 403
    assert c.delete("/api/v1/configuracao/feriados/2026-11-15").status_code == 403


def test_jobs_requeue_ok_e_invalido(monkeypatch):
    import rotas.config_rotas as modulo

    app, c = _admin_web()
    monkeypatch.setattr(modulo.jobs_service, "requeue_failed", lambda jid, actor=None: 77)
    r = c.post("/api/jobs", json={"action": "requeue", "job_id": 1})
    assert r.status_code == 200
    assert r.get_json()["job_id"] == 77
    r = c.post("/api/v1/configuracao/jobs", json={"action": "requeue", "job_id": 1})
    assert r.status_code == 202

    def _falha(jid, actor=None):
        raise ValueError("job inexistente")

    monkeypatch.setattr(modulo.jobs_service, "requeue_failed", _falha)
    r = c.post("/api/jobs", json={"action": "requeue", "job_id": 999})
    assert r.status_code == 400
    r = c.post("/api/v1/configuracao/jobs", json={"action": "requeue", "job_id": 999})
    assert r.status_code == 400


def test_jobs_backup_generate_sucesso_e_duplicado(monkeypatch):
    import rotas.config_rotas as modulo

    app, c = _admin_web()

    class _Jobs:
        def enqueue_backup_job_with_status(self, **kw):
            return (5, True, "queued")

    monkeypatch.setattr(modulo.jobs_service, "enqueue_backup_job_with_status", _Jobs().enqueue_backup_job_with_status)
    r = c.post("/api/jobs", json={"job_type": "backup.generate"})
    assert r.status_code == 200
    r = c.post("/api/v1/configuracao/jobs", json={"job_type": "backup.generate"})
    assert r.status_code == 202

    class _JobsDup:
        def enqueue_backup_job_with_status(self, **kw):
            return (5, False, "queued")

    monkeypatch.setattr(modulo.jobs_service, "enqueue_backup_job_with_status", _JobsDup().enqueue_backup_job_with_status)
    r = c.post("/api/jobs", json={"job_type": "backup.generate"})
    assert "pendente" in r.get_json()["message"]


def test_jobs_analytics_invalidate_cache_202(monkeypatch):
    import rotas.config_rotas as modulo

    app, c = _admin_web()
    monkeypatch.setattr(
        modulo.jobs_service,
        "enqueue_analytics_refresh",
        lambda **kw: 88,
    )
    r = c.post("/api/jobs", json={"job_type": "analytics.invalidate_cache"})
    assert r.status_code == 200
    r = c.post("/api/v1/configuracao/jobs", json={"job_type": "analytics.invalidate_cache"})
    assert r.status_code == 202


def test_jobs_tipo_invalido_400():
    app, c = _admin_web()
    r = c.post("/api/jobs", json={"job_type": "tipo.inexistente"})
    assert r.status_code == 400
    r = c.post("/api/v1/configuracao/jobs", json={"job_type": "tipo.inexistente"})
    assert r.status_code == 400


def test_jobs_e_backup_events_padrao_403():
    _, c = _padrao_web()
    assert c.get("/api/jobs").status_code == 403
    assert c.post("/api/jobs", json={}).status_code == 403
    assert c.get("/api/backup_events").status_code == 403
    assert c.get("/api/backup_download/foo.db").status_code == 403


def test_feriados_post_e_v1_post_padrao_403():
    _, c = _padrao_web()
    assert c.post("/api/feriados", json={"data": "2026-12-25", "descricao": "Natal"}).status_code == 403
    assert c.post(
        "/api/v1/configuracao/feriados",
        json={"data": "2026-12-25", "descricao": "Natal"},
    ).status_code == 403


def test_backup_list_e_config_padrao_403():
    _, c = _padrao_web()
    assert c.get("/api/backups_list").status_code == 403
    assert c.get("/api/config").status_code == 403
    assert c.get("/api/config_backup").status_code == 403
    assert c.post("/api/backup_restore", json={"filename": "x.db"}).status_code == 403
    assert c.post("/api/v1/configuracao/backups/x.db/restore", json={}).status_code == 403


def test_jornada_post_nao_v1_200(monkeypatch, tmp_path):
    import servicos.ponto_import_service as pis

    ini_tmp = tmp_path / "config.ini"
    ini_tmp.write_text("[jornada]\n", encoding="utf-8")
    monkeypatch.setattr(pis, "CONFIG_PATH", str(ini_tmp))
    app, c = _admin_web()
    r = c.post(
        "/api/config/jornada",
        json={"entrada1": "08:00", "saida1": "12:00", "entrada2": "13:00", "saida2": "18:00"},
    )
    assert r.status_code == 200
    assert "jornada" in r.get_json()


def test_backup_policy_sem_secao_server(monkeypatch, tmp_path):
    app, c = _admin_web()
    ini_tmp = tmp_path / "config.ini"
    ini_tmp.write_text("[jornada]\n", encoding="utf-8")
    real_open = open

    def fake_open(file, mode="r", *args, **kwargs):
        if str(file).endswith("config.ini") and "w" in mode:
            return real_open(ini_tmp, mode, *args, **kwargs)
        if str(file).endswith("config.ini"):
            return real_open(ini_tmp, mode, *args, **kwargs)
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr("builtins.open", fake_open)
    r = c.post("/api/config_backup", json={"backup_hora": 7})
    assert r.status_code == 200
    assert "backup_hora = 7" in ini_tmp.read_text(encoding="utf-8")


def test_restore_path_extensao_nao_db_invalido(monkeypatch, tmp_path):
    import rotas.config_rotas as modulo

    app, c = _admin_web()
    trocar_nas_partes(
        monkeypatch, modulo,
        "list_backups",
        lambda: [{"filename": "backup.txt", "size": 1, "mtime": 0, "filepath": str(tmp_path / "backup.txt")}],
    )
    trocar_nas_partes(monkeypatch, modulo, "get_current_backup_dir", lambda: str(tmp_path))
    r = c.post("/api/backup_restore", json={"filename": "backup.txt"})
    assert r.status_code == 400
