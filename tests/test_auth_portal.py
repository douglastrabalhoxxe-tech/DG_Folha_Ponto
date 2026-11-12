import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


class AuthPortalTests(unittest.TestCase):
    def setUp(self):
        from app import create_app

        self.app = create_app({"TESTING": True})
        self.client = self.app.test_client()

    def test_login_page_available(self):
        resp = self.client.get("/login")
        self.assertIn(resp.status_code, (200, 302))

    def test_portal_home_requires_auth(self):
        resp = self.client.get("/api/v1/portal/home")
        self.assertIn(resp.status_code, (401, 403, 302))

    def test_portal_mes_requires_auth(self):
        resp = self.client.get("/api/v1/portal/mes")
        self.assertIn(resp.status_code, (401, 403, 302))


if __name__ == "__main__":
    unittest.main()
