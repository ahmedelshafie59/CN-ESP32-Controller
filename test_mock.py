"""Local API/asset smoke tests; these do not verify real ESP32 hardware."""
import json
import threading
import unittest
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from mock_server import Handler, ThreadingHTTPServer, STATE, LOCK


class MockTests(unittest.TestCase):
    def setUp(self):
        with LOCK:
            STATE.update(led="off", touches=0)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.deny = False
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def call(self, path, body=None, method=None):
        req = Request(self.base + path, data=body, method=method,
                      headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=3) as res:
                return res.status, res.read().decode()
        except HTTPError as exc:
            with exc:
                return exc.code, exc.read().decode()

    def test_assets(self):
        for path, snippet in [("/", "ESP32 Controller"), ("/?utm_source=chatgpt.com", "ESP32 Controller"), ("/style.css", "@media"),
                              ("/script.js", "/api/status"), ("/demo", "Simulate one touch")]:
            status, body = self.call(path)
            self.assertEqual(status, 200)
            self.assertIn(snippet, body)

    def test_LED_and_touch(self):
        self.assertEqual(json.loads(self.call("/api/status")[1]), {"led": "off", "touches": 0})
        for state in ("on", "off"):
            code, body = self.call("/api/led", json.dumps({"state": state}).encode())
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(body), {"led": state})
            self.assertEqual(json.loads(self.call("/api/status")[1])["led"], state)
        for i in range(1, 4):
            self.assertEqual(self.call("/demo/touch", b"")[0], 200)
            self.assertEqual(json.loads(self.call("/api/status")[1])["touches"], i)

    def test_clients_and_errors(self):
        code, body = self.call("/api/clients")
        self.assertEqual(code, 200)
        for client in json.loads(body):
            self.assertEqual(set(client), {"ip", "mac", "allowed"})
            self.assertIsInstance(client["allowed"], bool)
        for bad in (b"hello", b"[]", b'{"state":"maybe"}'):
            self.assertEqual(self.call("/api/led", bad)[0], 400)
        self.assertEqual(self.call("/unknown")[0], 404)
        self.assertEqual(self.call("/api/status", method="PUT")[0], 404)
        self.assertEqual(self.call("/api/status", method="HEAD")[0], 404)

    def test_denial(self):
        self.server.deny = True
        code, page = self.call("/")
        self.assertEqual(code, 403)
        self.assertIn("02:00:00:00:00:05", page)
        self.assertNotIn("{{MAC_ADDRESS}}", page)
        self.assertEqual(self.call("/api/status")[0], 403)
        self.assertEqual(self.call("/api/led", b'{"state":"on"}')[0], 403)


if __name__ == "__main__":
    unittest.main()
