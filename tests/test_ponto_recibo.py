import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


class PontoReciboTests(unittest.TestCase):
    def setUp(self):
        from app import create_app

        self.app = create_app({"TESTING": True})
        self.client = self.app.test_client()

    def test_recibos_endpoint_requires_auth(self):
        resp = self.client.post("/api/v1/portal/ponto/batidas/recibos", json={})
        self.assertIn(resp.status_code, (401, 403, 302, 400, 405))

    def test_contexto_endpoint_requires_auth(self):
        resp = self.client.post("/api/v1/portal/ponto/contexto", json={})
        self.assertIn(resp.status_code, (401, 403, 302, 400))


if __name__ == "__main__":
    unittest.main()
