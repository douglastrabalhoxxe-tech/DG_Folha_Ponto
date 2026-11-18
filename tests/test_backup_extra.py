import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def test_backup_restore_roundtrip():
    from nucleo.database import init_db, set_db_path_for_testing
    from servicos.backup_service import backup_db, restore_db, validate_backup

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    b = backup_db()
    assert validate_backup(b)["ok"] is True
    prev, val = restore_db(b, actor="test")
    assert val["ok"] is True
    assert os.path.exists(prev)
