"""Cobertura de rotas/config_rotas.py — helpers puros e endpoints (sem escrever
no config.ini operacional: CONFIG_PATH monkeypatchado ou open interceptado)."""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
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


def _login_web(c, username, password="SenhaForte1"):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": username, "password": password, "csrf_token": m.group(1)})


def _app():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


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
    _login_web(c, "admin", "TempTest-2026-A9!")
    token = _csrf_fresco(c, ("/configuracoes",))
    return app, _CsrfClient(c, token)


def _padrao_web():
    from modelos.usuarios_model import add_usuario, grant_permission

    app = _app()
    with app.app_context():
        add_usuario("cfg.user", "SenhaForte1", "padrao")
        grant_permission("cfg.user", "ponto.view")
    c = app.test_client()
    _login_web(c, "cfg.user")
    token = _csrf_fresco(c, ("/conta/seguranca",))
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
    monkeypatch.setattr(modulo, "CONFIG_PATH", ini)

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
    monkeypatch.setattr(modulo, "CONFIG_PATH", ini)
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
    monkeypatch.setattr(modulo, "list_backups", lambda: [{"filename": "backup_ok.db"}, {"filename": "backup_enc.db.enc"}])
    monkeypatch.setattr(modulo, "get_current_backup_dir", lambda: str(tmp_path))

    assert modulo._resolve_backup_restore_path("backup_ok.db") is not None
    assert modulo._resolve_backup_restore_path("backup_enc.db.enc") is not None
    assert modulo._resolve_backup_restore_path("../backup_ok.db") is None
    assert modulo._resolve_backup_restore_path("/tmp/backup_ok.db") is None
    assert modulo._resolve_backup_restore_path("desconhecido.db") is None
    assert modulo._resolve_backup_restore_path("backup.txt") is None
    assert modulo._resolve_backup_restore_path("") is None


def test_run_windows_script_nao_windows():
    from rotas.config_rotas import _run_windows_script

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

    monkeypatch.setattr(modulo, "_write_config_values", lambda updates: None)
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


def test_atalhos_install_startup_nao_windows_400():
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
