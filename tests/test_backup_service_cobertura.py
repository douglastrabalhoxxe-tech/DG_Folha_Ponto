"""Cobertura direta de servicos/backup_service.py — helpers e branches de erro.

Nada operacional é tocado; diretórios e bancos são sintéticos em /tmp.
"""

import os
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _temp_db(path=None, tables=("usuarios", "funcionarios", "registros_ponto", "auditoria_log")):
    p = path or os.path.join(tempfile.mkdtemp(), "t.db")
    conn = sqlite3.connect(p)
    try:
        for t in tables:
            if t == "usuarios":
                conn.execute("CREATE TABLE usuarios(id INTEGER PRIMARY KEY, username TEXT)")
            elif t == "funcionarios":
                conn.execute("CREATE TABLE funcionarios(id INTEGER PRIMARY KEY, nome TEXT)")
            elif t == "registros_ponto":
                conn.execute("CREATE TABLE registros_ponto(id INTEGER PRIMARY KEY, data TEXT)")
            elif t == "auditoria_log":
                conn.execute("CREATE TABLE auditoria_log(id INTEGER PRIMARY KEY)")
        conn.commit()
    finally:
        conn.close()
    return p


# ============================================================================
# A) Helpers puros
# ============================================================================

def test_manifest_validation_ok_casos():
    from servicos.backup_service import _manifest_validation_ok

    assert _manifest_validation_ok(None) is False
    assert _manifest_validation_ok({}) is False
    assert _manifest_validation_ok({"validation": []}) is False
    assert _manifest_validation_ok({"validation": {}}) is False
    assert _manifest_validation_ok({"validation": {"ok": True}}) is True
    assert _manifest_validation_ok({"validation": {"ok": 0}}) is False


def test_current_backup_dir_sem_config(monkeypatch):
    import servicos.backup_service as svc

    monkeypatch.setattr(svc, "get_current_backup_dir", lambda: None)
    try:
        svc._current_backup_dir()
        raise AssertionError("deveria falhar")
    except RuntimeError:
        pass


def test_current_db_path_sem_config(monkeypatch):
    import servicos.backup_service as svc

    monkeypatch.setattr(svc, "get_current_backup_dir", lambda: tempfile.mkdtemp())
    monkeypatch.setattr(svc, "get_current_db_path", lambda: None)
    try:
        svc._current_db_path()
        raise AssertionError("deveria falhar")
    except RuntimeError:
        pass


def test_is_encrypted_backup():
    from servicos.backup_service import _is_encrypted_backup

    assert _is_encrypted_backup("/tmp/x.db.enc") is True
    assert _is_encrypted_backup("/tmp/x.DB.ENC") is True
    assert _is_encrypted_backup("/tmp/x.db") is False


def test_normalize_destination_plain():
    from servicos.backup_service import _normalize_destination

    assert _normalize_destination("/tmp/a.db", False) == "/tmp/a.db"
    assert _normalize_destination("/tmp/a.db", True) == "/tmp/a.db.enc"
    assert _normalize_destination("/tmp/a.db.enc", True) == "/tmp/a.db.enc"
    assert _normalize_destination("/tmp/a.txt", True) == "/tmp/a.txt.db.enc"


def test_fernet_sem_chave(monkeypatch):
    import servicos.backup_service as svc

    monkeypatch.delenv("FOLHA_PONTO_BACKUP_KEY", raising=False)
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    assert svc._backup_secret() == ""
    assert svc._fernet() is None


def test_fernet_chave_nao_fernet_nao_deriva(monkeypatch):
    """DB-06/S-09: sem fallback sha256 — chave nao-Fernet nao vira chave fraca.

    _fernet() so retorna Fernet para chave valida; frases sao tratadas pelo
    KDF scrypt+salt de backup_crypto (encrypt_backup/decrypt_backup).
    """
    import servicos.backup_service as svc

    monkeypatch.setenv("FOLHA_PONTO_BACKUP_KEY", "chave-sintetica-nao-base64!!")
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    assert svc._backup_secret() == "chave-sintetica-nao-base64!!"
    assert svc._fernet() is None


def test_backup_frase_fraca_recusada_fail_closed(monkeypatch, tmp_path):
    """Frase < 16 caracteres nao produz backup: levanta e nao publica nada."""
    import servicos.backup_service as svc

    monkeypatch.setenv("FOLHA_PONTO_BACKUP_KEY", "curta")
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    monkeypatch.setattr(svc, "get_current_backup_dir", lambda: str(tmp_path))
    db = _temp_db(str(tmp_path / "origem.db"))
    monkeypatch.setattr(svc, "get_current_db_path", lambda: db)
    try:
        svc.backup_db(str(tmp_path / "b.db.enc"))
        raise AssertionError()
    except ValueError as exc:
        assert "fraca" in str(exc)
    assert not (tmp_path / "b.db.enc").exists()
    assert not (tmp_path / "b.db.enc.manifest.json").exists()


def test_backup_frase_longa_usa_kdf_scrypt_com_salt(monkeypatch, tmp_path):
    """Frase >= 16 caracteres criptografa com cabecalho FPB2 (salt por arquivo)."""
    import servicos.backup_service as svc
    from servicos.backup_crypto import MAGIC

    frase = "frase-sintetica-longa-para-teste-kdf"
    monkeypatch.setenv("FOLHA_PONTO_BACKUP_KEY", frase)
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    monkeypatch.setattr(svc, "get_current_backup_dir", lambda: str(tmp_path))
    db = _temp_db(str(tmp_path / "origem.db"))
    monkeypatch.setattr(svc, "get_current_db_path", lambda: db)

    destino = svc.backup_db(str(tmp_path / "b.db"))
    assert destino.endswith(".db.enc")
    with open(destino, "rb") as fh:
        blob = fh.read()
    assert blob.startswith(MAGIC)
    # restore consegue reidratar com a mesma frase (leitura FPB2)
    restore_source, temp_plain = svc._prepare_restore_source(destino)
    try:
        assert os.path.getsize(restore_source) > 0
    finally:
        if temp_plain and os.path.exists(temp_plain):
            os.remove(temp_plain)


def test_fernet_chave_valida(monkeypatch):
    import base64
    import os as _os

    import servicos.backup_service as svc

    key = base64.urlsafe_b64encode(_os.urandom(32))
    monkeypatch.setenv("FOLHA_PONTO_BACKUP_KEY", key.decode())
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    assert svc._backup_secret() == key.decode()
    assert svc._fernet() is not None


def test_secure_staging_dir_chmod_os_error_silencioso(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    monkeypatch.setattr(svc.os, "chmod", lambda *a, **k: (_ for _ in ()).throw(OSError("perm")))
    staging = svc._secure_staging_dir(str(tmp_path))
    assert Path(staging).is_dir()


def test_cleanup_staging_dir_listdir_erro(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    monkeypatch.setattr(svc.os, "listdir", lambda p: (_ for _ in ()).throw(OSError("locked")))
    svc._cleanup_staging_dir(str(tmp_path))  # nao deve levantar


def test_cleanup_staging_dir_remove_arquivos_antigos(tmp_path):
    import servicos.backup_service as svc

    staging = tmp_path / "staging"
    staging.mkdir()
    antigo = staging / "old_plain.db"
    antigo.write_bytes(b"x")
    novo = staging / "new_plain.db"
    novo.write_bytes(b"x")
    # mtime antigo no primeiro, recente no segundo
    import os as _os

    old_ts = _os.path.getmtime(str(antigo)) - 7200
    _os.utime(str(antigo), (old_ts, old_ts))
    svc._cleanup_staging_dir(str(staging), max_age_seconds=3600)
    assert not antigo.exists()
    assert novo.exists()


# ============================================================================
# B) Validacao e manifesto
# ============================================================================

def test_validate_sqlite_file_db_invalido(tmp_path):
    import servicos.backup_service as svc

    bogus = tmp_path / "bogus.db"
    bogus.write_bytes(b"isto nao eh um sqlite")
    try:
        svc._validate_sqlite_file(str(bogus))
        raise AssertionError()
    except sqlite3.DatabaseError:
        pass


def test_validate_sqlite_file_tabelas_ausentes(tmp_path):
    import servicos.backup_service as svc

    parcial = tmp_path / "parcial.db"
    conn = sqlite3.connect(parcial)
    conn.execute("CREATE TABLE outra_coisa(id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    try:
        svc._validate_sqlite_file(str(parcial))
        raise AssertionError()
    except RuntimeError as exc:
        assert "tabelas ausentes" in str(exc)


def test_validate_sqlite_file_ok(tmp_path):
    import servicos.backup_service as svc

    db = _temp_db(str(tmp_path / "ok.db"))
    result = svc._validate_sqlite_file(db)
    assert result["ok"] is True
    assert result["integrity"] == "ok"


def _manifest_valido(path, svc, validation_ok=True):
    stat = os.stat(path)
    return {
        "schema_version": 1,
        "created_at_utc": datetime.now().isoformat(),
        "filename": os.path.basename(path),
        "size_bytes": stat.st_size,
        "sha256": svc._sha256_file(path),
        "encrypted": False,
        "validation": {"ok": validation_ok},
    }


def test_validate_backup_manifest_sem_manifesto(tmp_path, monkeypatch):
    import servicos.backup_service as svc

    db = _temp_db(str(tmp_path / "m.db"))
    monkeypatch.delenv("FOLHA_PONTO_ALLOW_LEGACY_BACKUP_RESTORE", raising=False)
    try:
        svc.validate_backup_manifest(db)
        raise AssertionError()
    except RuntimeError:
        pass


def test_validate_backup_manifest_legacy_permitido(tmp_path, monkeypatch):
    import servicos.backup_service as svc

    db = _temp_db(str(tmp_path / "m.db"))
    monkeypatch.setenv("FOLHA_PONTO_ALLOW_LEGACY_BACKUP_RESTORE", "1")
    result = svc.validate_backup_manifest(db)
    assert result == {"legacy": True, "ok": True}


def test_validate_backup_manifest_nome_divergente(tmp_path):
    import json as _json

    import servicos.backup_service as svc

    db = _temp_db(str(tmp_path / "m.db"))
    manifest = _manifest_valido(db, svc)
    manifest["filename"] = "outro.db"
    with open(f"{db}.manifest.json", "w", encoding="utf-8") as f:
        _json.dump(manifest, f)
    try:
        svc.validate_backup_manifest(db)
        raise AssertionError()
    except RuntimeError as exc:
        assert "Manifesto não corresponde" in str(exc)


def test_validate_backup_manifest_tamanho_divergente(tmp_path):
    import json as _json

    import servicos.backup_service as svc

    db = _temp_db(str(tmp_path / "m.db"))
    manifest = _manifest_valido(db, svc)
    manifest["size_bytes"] = 999999
    with open(f"{db}.manifest.json", "w", encoding="utf-8") as f:
        _json.dump(manifest, f)
    try:
        svc.validate_backup_manifest(db)
        raise AssertionError()
    except RuntimeError as exc:
        assert "Tamanho do backup diverge" in str(exc)


def test_validate_backup_manifest_sha256_divergente(tmp_path):
    import json as _json

    import servicos.backup_service as svc

    db = _temp_db(str(tmp_path / "m.db"))
    manifest = _manifest_valido(db, svc)
    manifest["sha256"] = "0" * 64
    with open(f"{db}.manifest.json", "w", encoding="utf-8") as f:
        _json.dump(manifest, f)
    try:
        svc.validate_backup_manifest(db)
        raise AssertionError()
    except RuntimeError as exc:
        assert "Checksum do backup diverge" in str(exc)


def test_validate_backup_manifest_validacao_reprovada(tmp_path):
    import json as _json

    import servicos.backup_service as svc

    db = _temp_db(str(tmp_path / "m.db"))
    manifest = _manifest_valido(db, svc, validation_ok=False)
    with open(f"{db}.manifest.json", "w", encoding="utf-8") as f:
        _json.dump(manifest, f)
    try:
        svc.validate_backup_manifest(db)
        raise AssertionError()
    except RuntimeError as exc:
        assert "não comprova restauração" in str(exc)


def test_validate_backup_manifest_ok(tmp_path):
    import json as _json

    import servicos.backup_service as svc

    db = _temp_db(str(tmp_path / "m.db"))
    manifest = _manifest_valido(db, svc)
    with open(f"{db}.manifest.json", "w", encoding="utf-8") as f:
        _json.dump(manifest, f)
    result = svc.validate_backup_manifest(db)
    assert result["filename"] == os.path.basename(db)


def test_backup_db_bloqueado_sem_chave(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    monkeypatch.delenv("FOLHA_PONTO_BACKUP_KEY", raising=False)
    monkeypatch.delenv("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", raising=False)
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    try:
        svc.backup_db(str(tmp_path / "bloqueado.db"))
        raise AssertionError()
    except RuntimeError as exc:
        assert "Backup bloqueado" in str(exc)


def test_backup_db_destino_existente_falha(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    monkeypatch.setenv("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")
    monkeypatch.delenv("FOLHA_PONTO_BACKUP_KEY", raising=False)
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    destino = tmp_path / "existe.db"
    destino.write_bytes(b"x")
    try:
        svc.backup_db(str(destino))
        raise AssertionError()
    except FileExistsError:
        pass


def test_backup_db_fluxo_completo_plaintext(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    monkeypatch.setenv("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")
    monkeypatch.delenv("FOLHA_PONTO_BACKUP_KEY", raising=False)
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    monkeypatch.setattr(svc, "get_current_backup_dir", lambda: str(tmp_path))
    db = _temp_db(str(tmp_path / "origem.db"))
    monkeypatch.setattr(svc, "get_current_db_path", lambda: db)
    destino = svc.backup_db(str(tmp_path / "novo.db"))
    assert os.path.isfile(destino)
    assert os.path.isfile(f"{destino}.manifest.json")


def test_list_backups_manifest_invalido_nao_quebra(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    monkeypatch.setenv("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")
    monkeypatch.setattr(svc, "get_current_backup_dir", lambda: str(tmp_path))
    backup = tmp_path / "backup_folha_20261113_100000_abc.db"
    backup.write_bytes(b"fake")
    manifest = tmp_path / "backup_folha_20261113_100000_abc.db.manifest.json"
    manifest.write_text("{invalido", encoding="utf-8")
    items = svc.list_backups()
    assert any(i["filename"] == backup.name for i in items)
    assert all(i["validated"] is False for i in items)


# ============================================================================
# C) Ramos de erro restantes
# ============================================================================

def test_config_secret_le_config_ini(monkeypatch, tmp_path):
    import configparser as _cp

    import servicos.backup_service as svc

    ini = tmp_path / "config.ini"
    ini.write_text("[server]\nbackup_key = chave-sintetica-123\n", encoding="utf-8")
    _real = _cp.ConfigParser

    class _FakeParser(_real):
        def read(self, *a, **kw):
            self.read_file(ini.open(encoding="utf-8"))
            return [str(ini)]

    monkeypatch.setattr(svc.configparser, "ConfigParser", _FakeParser)
    assert svc._config_secret() == "chave-sintetica-123"


def test_fernet_import_error(monkeypatch):
    import sys

    import servicos.backup_service as svc

    class _FakeModule:
        __spec__ = None

    monkeypatch.setitem(sys.modules, "cryptography.fernet", _FakeModule())
    monkeypatch.setenv("FOLHA_PONTO_BACKUP_KEY", "x")
    try:
        svc._fernet()
        raise AssertionError()
    except RuntimeError as exc:
        assert "cryptography" in str(exc)


def test_staging_dir_com_symlink_e_dir(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    staging = tmp_path / "st"
    staging.mkdir()
    (staging / "link.db").symlink_to(tmp_path / "alvo.db")
    (staging / "dir_evitar").mkdir()
    svc._cleanup_staging_dir(str(staging))


def test_staging_dir_remove_falha_silencioso(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    staging = tmp_path / "st"
    staging.mkdir()
    alvo = staging / "velho.db"
    alvo.write_bytes(b"x")
    old_ts = 1_000_000_000.0
    os.utime(str(alvo), (old_ts, old_ts))

    def _remove(*a, **kw):
        raise OSError("locked")

    monkeypatch.setattr(svc.os, "remove", _remove)
    svc._cleanup_staging_dir(str(staging), max_age_seconds=3600)


def test_clean_old_backups_remove_antigos(tmp_path, monkeypatch):
    import servicos.backup_service as svc

    monkeypatch.setattr(svc, "get_current_backup_dir", lambda: str(tmp_path))
    antigo = tmp_path / "backup_folha_20200101_000000_x.db"
    antigo.write_bytes(b"x")
    import os as _os

    old_ts = _os.path.getmtime(str(antigo)) - 40 * 24 * 3600
    _os.utime(str(antigo), (old_ts, old_ts))
    manifest = tmp_path / "backup_folha_20200101_000000_x.db.manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    svc.clean_old_backups(days=30)
    assert not antigo.exists()
    assert not manifest.exists()


def test_clean_old_backups_falha_os_error(tmp_path, monkeypatch):
    import servicos.backup_service as svc

    monkeypatch.setattr(svc, "get_current_backup_dir", lambda: str(tmp_path))
    antigo = tmp_path / "backup_folha_20200101_000000_y.db"
    antigo.write_bytes(b"x")
    import os as _os

    old_ts = 1_000_000_000.0
    _os.utime(str(antigo), (old_ts, old_ts))

    def _remove(*a, **kw):
        raise OSError("locked")

    monkeypatch.setattr(svc.os, "remove", _remove)
    svc.clean_old_backups(days=30)  # nao deve levantar


def test_backup_db_validate_falha_remove_arquivos(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    monkeypatch.setenv("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")
    monkeypatch.delenv("FOLHA_PONTO_BACKUP_KEY", raising=False)
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    monkeypatch.setattr(svc, "get_current_backup_dir", lambda: str(tmp_path))
    db = _temp_db(str(tmp_path / "origem.db"))
    monkeypatch.setattr(svc, "get_current_db_path", lambda: db)

    def _falha(dbpath):
        raise RuntimeError("reprovado no validacao final")

    monkeypatch.setattr(svc, "validate_backup", _falha)
    try:
        svc.backup_db(str(tmp_path / "destino.db"))
        raise AssertionError()
    except RuntimeError:
        pass
    assert not (tmp_path / "destino.db").exists()
    assert not (tmp_path / "destino.db.manifest.json").exists()


def test_validate_sqlite_file_integrity_falha(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    class _FakeCursor:
        def fetchone(self):
            return ("corrupt",)

        def fetchall(self):
            return []

    class _FakeConn:
        def execute(self, sql, params=()):
            return _FakeCursor()

        def close(self):
            pass

    db = _temp_db(str(tmp_path / "ok.db"))
    monkeypatch.setattr(svc.sqlite3, "connect", lambda *a, **kw: _FakeConn())
    try:
        svc._validate_sqlite_file(db)
        raise AssertionError()
    except RuntimeError as exc:
        assert "integrity_check" in str(exc)


def test_validate_sqlite_file_fk_errors(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    class _FakeCursor:
        def __init__(self, rows):
            self.rows = rows

        def fetchone(self):
            return ("ok",)

        def fetchall(self):
            return self.rows

    class _FakeConn:
        def execute(self, sql, params=()):
            if sql == "PRAGMA integrity_check":
                return _FakeCursor(None)
            if sql == "PRAGMA foreign_key_check":
                return _FakeCursor([("1", "tabela", "paifk", "pai")])
            return _FakeCursor(
                [] if sql.startswith("SELECT name") else None
            )

        def close(self):
            pass

    db = _temp_db(str(tmp_path / "ok.db"))
    monkeypatch.setattr(svc.sqlite3, "connect", lambda *a, **kw: _FakeConn())
    try:
        svc._validate_sqlite_file(db)
        raise AssertionError()
    except RuntimeError as exc:
        assert "foreign_key_check" in str(exc)


def test_prepare_restore_source_sem_chave(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    enc = tmp_path / "backup.db.enc"
    enc.write_bytes(b"ciphertext")
    monkeypatch.delenv("FOLHA_PONTO_BACKUP_KEY", raising=False)
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    try:
        svc.validate_backup(str(enc))
        raise AssertionError()
    except RuntimeError as exc:
        assert "Chave de backup" in str(exc)


def test_backup_db_finally_os_error_silencioso(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    key = "dGVzdC1zeW50LXRlc3Qtc3luYy10ZXN0LXRlc3QtdGVzdA=="  # 32 bytes base64
    monkeypatch.setenv("FOLHA_PONTO_BACKUP_KEY", key)
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    monkeypatch.setattr(svc, "get_current_backup_dir", lambda: str(tmp_path))
    db = _temp_db(str(tmp_path / "origem.db"))
    monkeypatch.setattr(svc, "get_current_db_path", lambda: db)

    def _remove(path, *a, **kw):
        if ".backup_plain_" in str(path):
            raise OSError("locked")

    monkeypatch.setattr(svc.os, "remove", _remove)
    destino = svc.backup_db(str(tmp_path / "final.db.enc"))
    assert os.path.isfile(destino)


def test_write_json_atomic_replace_falha(tmp_path, monkeypatch):
    import servicos.backup_service as svc

    destino = tmp_path / "destino.json"

    def _replace(*a, **kw):
        raise OSError("locked")

    monkeypatch.setattr(svc.os, "replace", _replace)
    try:
        svc._write_json_atomic(str(destino), {"ok": True})
        raise AssertionError()
    except OSError:
        pass


def test_backup_db_validate_falha_remove_sem_sucesso(monkeypatch, tmp_path):
    import servicos.backup_service as svc

    monkeypatch.setenv("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")
    monkeypatch.delenv("FOLHA_PONTO_BACKUP_KEY", raising=False)
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    monkeypatch.setattr(svc, "get_current_backup_dir", lambda: str(tmp_path))
    db = _temp_db(str(tmp_path / "origem.db"))
    monkeypatch.setattr(svc, "get_current_db_path", lambda: db)

    def _remove(path, *a, **kw):
        if "destino.db" in str(path) or ".manifest.json" in str(path):
            raise OSError("locked")

    monkeypatch.setattr(svc.os, "remove", _remove)

    def _falha(dbpath):
        raise RuntimeError("reprovado no validacao final")

    monkeypatch.setattr(svc, "validate_backup", _falha)
    try:
        svc.backup_db(str(tmp_path / "destino.db"))
        raise AssertionError()
    except RuntimeError:
        pass


def test_restore_db_rollback_em_falha_da_migracao(monkeypatch, tmp_path):
    import base64
    import os as _os

    import servicos.backup_service as svc

    key = base64.urlsafe_b64encode(_os.urandom(32)).decode()
    monkeypatch.setenv("FOLHA_PONTO_BACKUP_KEY", key)
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    monkeypatch.setattr(svc, "get_current_backup_dir", lambda: str(tmp_path))
    db = _temp_db(str(tmp_path / "origem.db"))
    monkeypatch.setattr(svc, "get_current_db_path", lambda: db)

    backup = svc.backup_db(str(tmp_path / "backup_para_restaurar.db"))

    calls = {"n": 0}
    original = svc._copy_database

    def _copy(src, dst):
        calls["n"] += 1
        return original(src, dst)

    monkeypatch.setattr(svc, "_copy_database", _copy)

    def _migracao(conn):
        raise RuntimeError("migracao sintetica falhou")

    monkeypatch.setattr("nucleo.migrations.run_migrations", _migracao)
    try:
        svc.restore_db(backup, actor="tester")
        raise AssertionError()
    except RuntimeError as exc:
        assert "migracao sintetica falhou" in str(exc)
    assert calls["n"] == 2  # copia do restore + copia do rollback
    # rollback restaurou o banco pre-restore: deve conter as tabelas de novo
    conn = sqlite3.connect(db)
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    finally:
        conn.close()
    assert {"usuarios", "funcionarios", "registros_ponto", "auditoria_log"} <= tables
