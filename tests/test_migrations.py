import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from nucleo import database as db


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="folha_ponto_test_")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        db.set_db_path_for_testing(self.db_path)
        from app import create_app

        self.app = create_app({"TESTING": True})
        self.ctx = self.app.app_context()
        self.ctx.push()

    def tearDown(self):
        self.ctx.pop()

    def test_init_db_creates_core_tables(self):
        db.init_db()
        conn = db.get_conn()
        try:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        finally:
            conn.close()
        table_names = {r[0] if not isinstance(r, dict) else r["name"] for r in rows}
        # Tabelas essenciais esperadas
        for expected in ("empresa", "funcionarios", "registros_ponto"):
            self.assertIn(expected, table_names)

    def test_init_db_idempotent(self):
        db.init_db()
        # segunda chamada nao deve falhar
        db.init_db()


if __name__ == "__main__":
    unittest.main()
