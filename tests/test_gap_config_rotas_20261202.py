"""Fechamento de lacunas de ``rotas/config_rotas.py`` (2026-12-02) - foco em funções internas."""

from __future__ import annotations

import os
import sys
import tempfile
from unittest.mock import MagicMock

import pytest

from tests._partes import trocar_nas_partes

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _app():
    from app import create_app
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})


def _login(c):
    resp = c.post("/login", data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"]})
    assert resp.status_code in (200, 302), f"login do admin falhou: {resp.status_code}"


# ---------------------------------------------------------------------------
# Linha 64: _tray_startup_task_enabled - Windows only
# ---------------------------------------------------------------------------


def test_tray_startup_task_enabled_nao_windows(monkeypatch):
    from rotas.config_rotas import _tray_startup_task_enabled

    monkeypatch.setattr("platform.system", lambda: "Linux")
    assert _tray_startup_task_enabled() is False


def test_tray_startup_task_enabled_schtasks_falha(monkeypatch):
    from rotas.config_rotas import _tray_startup_task_enabled

    monkeypatch.setattr("platform.system", lambda: "Windows")
    monkeypatch.setattr("subprocess.run", lambda *a, **k: MagicMock(returncode=1, stdout=""))
    assert _tray_startup_task_enabled() is False


def test_tray_startup_task_enabled_desabilitado(monkeypatch):
    from rotas.config_rotas import _tray_startup_task_enabled

    monkeypatch.setattr("platform.system", lambda: "Windows")
    monkeypatch.setattr("subprocess.run", lambda *a, **k: MagicMock(returncode=0, stdout="<Enabled>false</Enabled>"))
    assert _tray_startup_task_enabled() is False


# ---------------------------------------------------------------------------
# Linhas 642, 646-649: api_v1_feriados_importar - validação ano
# ---------------------------------------------------------------------------


def test_feriados_importar_validacao_ano():
    """Testa a validação de ano via view function registrada."""
    c = _app().test_client()
    _login(c)

    # Ano < 2000
    resp = c.post("/api/v1/configuracao/feriados-importar", json={"ano": 1999})
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "ano_invalido"

    # Ano > 2100
    resp = c.post("/api/v1/configuracao/feriados-importar", json={"ano": 2101})
    assert resp.status_code == 400

    # Ano não numérico
    resp = c.post("/api/v1/configuracao/feriados-importar", json={"ano": "abc"})
    assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Linhas 659-660, 665-666, 671-672, 675-676, 681-682: erros HTTP/JSON
# ---------------------------------------------------------------------------


def test_feriados_importar_erros_http_json(monkeypatch):
    """Testa caminhos de erro via mock do urlopen."""
    c = _app().test_client()
    _login(c)

    # Erro de conexão HTTP
    def _boom(*a, **k):
        raise ConnectionError("sem rede")

    monkeypatch.setattr("urllib.request.urlopen", _boom)
    resp = c.post("/api/v1/configuracao/feriados-importar", json={"ano": 2026})
    assert resp.status_code == 502
    assert resp.get_json()["error"]["code"] == "falha_importacao"

    # JSON valido, porém resposta nao-lista: rota responde resposta_invalida.
    class _FakeRespNaoLista:
        def read(self): return b'{"feriados": []}'
        def decode(self, *a): return '{"feriados": []}'
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: _FakeRespNaoLista())
    resp = c.post("/api/v1/configuracao/feriados-importar", json={"ano": 2026})
    assert resp.status_code == 502
    assert resp.get_json()["error"]["code"] == "resposta_invalida"

    # Item não é dict
    class _FakeResp2:
        def read(self): return b'["nao-e-dict"]'
        def decode(self, *a): return '["nao-e-dict"]'
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: _FakeResp2())
    resp = c.post("/api/v1/configuracao/feriados-importar", json={"ano": 2026})
    assert resp.status_code == 200
    assert resp.get_json()["data"]["importados"] == 0

    # Item sem date/name
    class _FakeResp3:
        def read(self): return b'[{"date": "2026-01-01"}]'
        def decode(self, *a): return '[{"date": "2026-01-01"}]'
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: _FakeResp3())
    resp = c.post("/api/v1/configuracao/feriados-importar", json={"ano": 2026})
    assert resp.status_code == 200
    assert resp.get_json()["data"]["importados"] == 0


def test_feriados_importar_grava_sem_usar_a_internet(monkeypatch):
    """Importacao com sucesso: antes so era coberta quando o site real respondia."""
    from nucleo.database import get_conn

    c = _app().test_client()
    _login(c)

    class _FakeResp:
        def read(self): return b'[{"date": "2026-01-01", "name": "Confraternizacao Universal"}]'
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: _FakeResp())
    resp = c.post("/api/v1/configuracao/feriados-importar", json={"ano": 2026})
    assert resp.status_code == 200
    assert resp.get_json()["data"] == {"ano": 2026, "importados": 1, "total": 1}
    with get_conn() as conn:
        linha = conn.execute("SELECT descricao FROM feriados WHERE data='2026-01-01'").fetchone()
    assert linha[0] == "Confraternizacao Universal"


def test_feriados_importar_add_feriado_erro(monkeypatch):
    """Testa erro ao adicionar feriado (dup)."""
    import rotas.config_rotas as cr

    c = _app().test_client()
    _login(c)

    class _FakeResp:
        def read(self): return b'[{"date": "2026-01-01", "name": "Teste"}]'
        def decode(self, *a): return '[{"date": "2026-01-01", "name": "Teste"}]'
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: _FakeResp())
    trocar_nas_partes(monkeypatch, cr, "add_feriado", lambda *a, **k: (_ for _ in ()).throw(ValueError("dup")))
    resp = c.post("/api/v1/configuracao/feriados-importar", json={"ano": 2026})
    assert resp.status_code == 200
    assert resp.get_json()["data"]["importados"] == 0


# ---------------------------------------------------------------------------
# Linhas 641, 648-649: _resolve_uploaded_backup / _store_restore_file - path traversal
# ---------------------------------------------------------------------------


def test_resolve_uploaded_backup_path_traversal():
    from rotas.config_rotas import _resolve_uploaded_backup

    assert _resolve_uploaded_backup("../etc/passwd") is None
    assert _resolve_uploaded_backup("..\\windows\\system32") is None
    assert _resolve_uploaded_backup("arquivo/../outro") is None


def test_store_restore_file_traversal(monkeypatch):
    from rotas.config_rotas import _store_restore_file

    with tempfile.TemporaryDirectory() as d:
        trocar_nas_partes(monkeypatch, "rotas.config_rotas", "_restore_upload_dir", lambda: d)
        with pytest.raises(ValueError):
            _store_restore_file("../etc/passwd", (".tar.gz", ".aesgcm"))
        with pytest.raises(ValueError):
            _store_restore_file("arquivo/../outro", (".tar.gz", ".aesgcm"))


# ---------------------------------------------------------------------------
# Linhas 1194-1196: download backup header X-API-Version (função interna)
# ---------------------------------------------------------------------------


def test_full_backup_dir_e_list_backups():
    from rotas.config_rotas import _full_backup_dir
    from servicos.backup_service import list_backups

    dir_path = _full_backup_dir()
    assert dir_path is not None
    backups = list_backups()
    assert isinstance(backups, list)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
