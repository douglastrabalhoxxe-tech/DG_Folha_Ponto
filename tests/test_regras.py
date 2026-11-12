import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import nucleo.database as db


class RegrasTests(unittest.TestCase):
    def setUp(self):
        db.get_current_role = lambda: "admin"
        db.get_current_func_id = lambda: None
        from app import create_app

        self.app = create_app()
        self.ctx = self.app.app_context()
        self.ctx.push()

    def tearDown(self):
        self.ctx.pop()

    def test_obter_regras(self):
        from servicos.analytics_regras_service import AnalyticsRegrasService

        r = AnalyticsRegrasService().obter_regras_trabalhistas()
        self.assertIn("limite_semanal_horas", r)


if __name__ == "__main__":
    unittest.main()