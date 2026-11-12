import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app import create_app


class PublicRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.client = self.app.test_client()

    def test_health_route(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)

    def test_live_route(self):
        response = self.client.get("/live")
        self.assertEqual(response.status_code, 200)

    def test_ready_route(self):
        response = self.client.get("/ready")
        self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()