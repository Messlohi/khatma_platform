import builtins
import importlib.util
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(os.environ, {
            "KHATMA_DB": str(Path(self.temp.name) / "test.db"),
            "BOT_TOKEN": "123456:UNUSED_TEST_TOKEN",
            "PYTHONANYWHERE_DOMAIN": "example.invalid",
            "HTTPS_PROXY": "http://unreachable.invalid:3128",
        })
        env.start()
        self.addCleanup(env.stop)
        real_import = builtins.__import__

        def without_telegram(name, *args, **kwargs):
            if name == "telegram" or name.startswith("telegram."):
                raise ModuleNotFoundError("Telegram is no longer a dependency")
            return real_import(name, *args, **kwargs)

        imports = patch("builtins.__import__", side_effect=without_telegram)
        imports.start()
        self.addCleanup(imports.stop)
        network = patch.object(
            socket.socket, "connect",
            side_effect=AssertionError("External networking is forbidden in startup tests"),
        )
        network.start()
        self.addCleanup(network.stop)
        spec = importlib.util.spec_from_file_location(
            "startup_app", Path(__file__).with_name("app.py")
        )
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.client = self.module.app.test_client()

    def test_wsgi_web_routes_work_without_telegram_or_network(self):
        for path in ("/", "/sw.js", "/api/check_update"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        self.assertEqual(self.client.get("/missing-khatma").status_code, 404)
        self.assertEqual(self.client.get("/favicon.ico").status_code, 404)

    def test_web_khatma_creation_login_and_booking_still_work(self):
        response = self.client.post("/api/khatma/create", json={
            "name": "Startup test", "admin_name": "Test admin", "admin_pin": "1234",
        })
        self.assertEqual(response.status_code, 200)
        khatma_id = response.get_json()["khatma_id"]
        self.assertEqual(self.client.get("/" + khatma_id).status_code, 200)
        response = self.client.post("/api/login", json={
            "name": "Reader", "pin": "5678", "khatma_id": khatma_id,
        })
        self.assertEqual(response.status_code, 200)
        response = self.client.post("/api/join", json={
            "name": "Reader", "pin": "5678", "khatma_id": khatma_id, "hizb": 1,
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["success"])

    def test_retired_webhook_does_not_acknowledge_updates(self):
        response = self.client.post("/" + os.environ["BOT_TOKEN"], json={"update_id": 1})
        self.assertEqual(response.status_code, 405)


if __name__ == "__main__":
    unittest.main()
