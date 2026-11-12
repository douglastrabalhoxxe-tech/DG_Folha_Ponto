import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app import create_app


class SmokeTests(unittest.TestCase):
    def test_app_boots(self):
        app = create_app()
        self.assertIsNotNone(app)

    def test_health_route(self):
        app = create_app()
        client = app.test_client()
        resp = client.get("/")
        self.assertIn(resp.status_code, (200, 302, 401))


if __name__ == "__main__":
    unittest.main()