"""PC integration tests of actual src modules using simulated ESP32 hardware.

Uses real local TCP connections; does not test the physical board or radio.
Run separately: python test_integration.py
"""
import json
import os
from pathlib import Path
import select
import shutil
import socket
import sys
import tempfile
import threading
import time
import types
import unittest
from urllib.request import urlopen, Request
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))


class Pin:
    OUT = 1

    def __init__(self, _pin, mode=None, value=0):
        self.state = value

    def value(self, *args):
        if args:
            self.state = args[0]
        return self.state


class TouchPad:
    def __init__(self, _pin):
        self.reading = 100

    def read(self):
        return self.reading


sys.modules["machine"] = types.SimpleNamespace(Pin=Pin, TouchPad=TouchPad)
sys.modules["network"] = types.SimpleNamespace()
time.sleep_ms = lambda ms: None
time.ticks_ms = lambda: int(time.monotonic() * 1000)
time.ticks_add = lambda a, b: a + b
time.ticks_diff = lambda a, b: a - b

import server
import hardware
import http_api

# CPython returns file descriptors; MicroPython returns registered objects.
# Use select.select instead of OS poll so this also works on Windows.
class PollAdapter:
    def __init__(self):
        self.events = {}

    def register(self, sock, event):
        self.events[sock] = event

    def modify(self, sock, event):
        self.events[sock] = event

    def unregister(self, sock):
        self.events.pop(sock)

    def poll(self, ms):
        readable = [sock for sock, mask in self.events.items() if mask & 1]
        writable = [sock for sock, mask in self.events.items() if mask & 4]
        r, w, e = select.select(readable, writable, list(self.events), ms / 1000)
        ready = {}
        for sockets, flag in ((r, 1), (w, 4), (e, 8)):
            for conn in sockets:
                ready[conn] = ready.get(conn, 0) | flag
        return list(ready.items())


select.poll = PollAdapter
select.POLLIN, select.POLLOUT, select.POLLERR, select.POLLHUP = 1, 4, 8, 16

MAC = "02:00:00:00:00:02"
RAW_MAC = bytes.fromhex("020000000002")


class FakeAP:
    def __init__(self):
        self.stations = [(RAW_MAC, "127.0.0.1"),
                         (bytes.fromhex("020000000003"), "127.0.0.2")]

    def status(self, name):
        assert name == "stations"
        return self.stations


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.previous_cwd = os.getcwd()
        for asset in (ROOT / "www").iterdir():
            shutil.copy(asset, self.tmp.name)
        os.chdir(self.tmp.name)
        hardware.led.value(0)
        hardware.touches = 0
        hardware.touching = False
        hardware._pending = 0
        hardware.pad.reading = 100
        server.ALLOWED_MACS[:] = [MAC]
        self.ap = FakeAP()
        self.stop = threading.Event()
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(8)
        self.port = listener.getsockname()[1]
        self.thread = threading.Thread(target=server.serve,
                                       args=(self.ap, listener, self.stop.is_set))
        self.thread.start()

    def tearDown(self):
        self.stop.set()
        self.thread.join(3)
        os.chdir(self.previous_cwd)
        self.tmp.cleanup()
        self.assertFalse(self.thread.is_alive())

    def call(self, path, body=None, method=None):
        req = Request("http://127.0.0.1:{}{}".format(self.port, path),
                      data=body, method=method,
                      headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=3) as reply:
                return reply.status, reply.read(), reply.headers
        except HTTPError as reply:
            with reply:
                return reply.code, reply.read(), reply.headers

    def connect(self):
        return socket.create_connection(("127.0.0.1", self.port), timeout=3)

    def test_dashboard_assets_and_cache(self):
        for path, snippet, mime in [
            ("/", b"ESP32 Controller", "text/html"),
            ("/?utm_source=chatgpt.com", b"ESP32 Controller", "text/html"),
            ("/style.css", b"@media", "text/css"),
            ("/script.js", b"/api/status", "application/javascript"),
        ]:
            code, body, headers = self.call(path)
            self.assertEqual(code, 200)
            self.assertIn(snippet, body)
            self.assertTrue(headers["Content-Type"].startswith(mime))
            self.assertEqual(int(headers["Content-Length"]), len(body))
            self.assertEqual(headers["Cache-Control"], "no-store")

    def test_LED_and_errors(self):
        self.assertEqual(json.loads(self.call("/api/status")[1]), {"led": "off", "touches": 0})
        for state in ("on", "off"):
            code, body, _ = self.call("/api/led", json.dumps({"state": state}).encode())
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(body), {"led": state})
            self.assertEqual(json.loads(self.call("/api/status")[1])["led"], state)
        for body in (b"hello", b"[]", b'{"state":"maybe"}', b'\xff'):
            self.assertEqual(self.call("/api/led", body)[0], 400)
        self.assertEqual(self.call("/nothing-here")[0], 404)
        self.assertEqual(self.call("/api/status", b"")[0], 404)

    def test_clients_and_403(self):
        data = json.loads(self.call("/api/clients")[1])
        self.assertEqual(data, [
            {"mac": MAC, "ip": "127.0.0.1", "allowed": True},
            {"mac": "02:00:00:00:00:03", "ip": "127.0.0.2", "allowed": False},
        ])
        server.ALLOWED_MACS.clear()
        code, page, _ = self.call("/")
        self.assertEqual(code, 403)
        self.assertIn(b"Access denied", page)
        self.assertIn(MAC.encode(), page)
        self.assertNotIn(b"{{MAC_ADDRESS}}", page)
        self.assertEqual(self.call("/api/status")[0], 403)
        self.assertEqual(self.call("/api/led", b'{"state":"on"}')[0], 403)
        self.assertEqual(hardware.led.value(), 0)
        server.register_mac(MAC.upper())
        self.assertEqual(self.call("/api/status")[0], 200)
        self.ap.stations = [(RAW_MAC,)]
        self.assertEqual(self.call("/api/status")[0], 403)

    def test_split_and_disconnected_clients(self):
        with self.connect() as slow:
            slow.sendall(b"GET /api/status HTTP/1.1\r\n")
            start = time.monotonic()
            self.assertEqual(self.call("/api/status")[0], 200)
            self.assertLess(time.monotonic() - start, 1.5)
            with self.connect() as other:
                other.sendall(b"POST /api/led HTTP/1.1\r\nContent-Length: 14\r\n\r\n{")
                time.sleep(.05)
                other.sendall(b'"state":"on"}')
                self.assertIn(b"200 OK", other.recv(1024))
        self.assertEqual(self.call("/api/status")[0], 200)

    def test_malformed_headers(self):
        for data in (
            b"\r\n\r\n",
            b"POST /api/led HTTP/1.1\r\nContent-Length: -1\r\n\r\n",
            b"POST /api/led HTTP/1.1\r\nContent-Length: x\r\n\r\n",
            b"POST /api/led HTTP/1.1\r\nContent-Length: 99999\r\n\r\n",
            b"POST /api/led HTTP/1.1\r\nContent-Length: 1\r\nContent-Length: 1\r\n\r\n",
        ):
            with self.connect() as sock:
                sock.sendall(data)
                self.assertIn(b"400 Bad Request", sock.recv(1024))
        self.assertEqual(self.call("/api/status")[0], 200)

    def test_touch_counter(self):
        hardware.pad.reading = 60
        time.sleep(.22)
        self.assertEqual(json.loads(self.call("/api/status")[1])["touches"], 1)
        time.sleep(.15)
        self.assertEqual(hardware.touches, 1)
        hardware.pad.reading = 100
        time.sleep(.22)
        hardware.pad.reading = 60
        time.sleep(.22)
        self.assertEqual(json.loads(self.call("/api/status")[1])["touches"], 2)


if __name__ == "__main__":
    unittest.main()
