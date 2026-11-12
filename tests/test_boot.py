import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app import create_app


class BootTests(unittest.TestCase):
    def test_app_boots_with_testing_override(self):
        app = create_app({"TESTING": True})
        self.assertIsNotNone(app)
        self.assertTrue(app.config.get("TESTING"))

    def test_health_routes_public(self):
        app = create_app({"TESTING": True})
        client = app.test_client()
        for path in ("/health", "/live", "/ready"):
            resp = client.get(path)
            self.assertEqual(resp.status_code, 200, msg=path)

    def test_root_route_responds(self):
        app = create_app({"TESTING": True})
        client = app.test_client()
        resp = client.get("/")
        self.assertIn(resp.status_code, (200, 302, 401))


if __name__ == "__main__":
    unittest.main()
