"""Development only. Never upload this file to the ESP32.
Run: python mock_server.py
Run: python mock_server.py --port 8001 --deny (simulate an unregistered device)
"""
import argparse
import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

WWW = Path(__file__).resolve().parent / "www"
LOCK = Lock()
STATE = {"led": "off", "touches": 0}
DEMO_MAC = "02:00:00:00:00:05"
CLIENTS = [
    {"mac": "02:00:00:00:00:02", "ip": "192.168.4.2", "allowed": True},
    {"mac": "02:00:00:00:00:03", "ip": "192.168.4.3", "allowed": True},
    {"mac": DEMO_MAC, "ip": "192.168.4.5", "allowed": False},
]
ASSETS = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/script.js": ("script.js", "application/javascript"),
}
DEMO = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mock controls</title><style>body{font:16px system-ui;max-width:550px;margin:40px auto;padding:16px}button{padding:12px;margin:5px}</style>
<h1>Mock ESP32 controls</h1><p>Development only — all data and hardware events are simulated.</p>
<button onclick="touch()">Simulate one touch</button>
<p id="result" role="status"></p><p><a href="/" target="_blank">Open dashboard</a> in two tabs to test synchronization.</p>
<script>async function touch(){try{const r=await fetch('/demo/touch',{method:'POST'});if(!r.ok)throw Error(r.status);const d=await r.json();document.getElementById('result').textContent='Simulated touches: '+d.touches;}catch(e){document.getElementById('result').textContent='Request failed: '+e.message;}}</script></html>"""


class Handler(BaseHTTPRequestHandler):
    def send_data(self, status, data, content_type):
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_json(self, status, data):
        self.send_data(status, json.dumps(data), "application/json")

    @property
    def route_path(self):
        return self.path.split("?", 1)[0]

    def denied(self):
        if not self.server.deny:
            return False
        if self.route_path.startswith("/api/"):
            self.send_json(403, {"error": "Forbidden"})
        else:
            page = (WWW / "403.html").read_text(encoding="utf-8")
            self.send_data(403, page.replace("{{MAC_ADDRESS}}", html.escape(DEMO_MAC)), "text/html")
        return True

    def unsupported_method(self):
        if not self.denied():
            self.send_json(404, {"error": "Not found"})

    do_HEAD = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = unsupported_method

    def do_GET(self):
        if self.denied():
            return
        if self.route_path in ASSETS:
            filename, content_type = ASSETS[self.route_path]
            self.send_data(200, (WWW / filename).read_bytes(), content_type)
        elif self.route_path == "/api/status":
            with LOCK:
                data = STATE.copy()
            self.send_json(200, data)
        elif self.route_path == "/api/clients":
            self.send_json(200, CLIENTS)
        elif self.route_path == "/demo":
            self.send_data(200, DEMO, "text/html")
        else:
            self.send_json(404, {"error": "Not found"})

    def do_POST(self):
        if self.denied():
            return
        if self.route_path == "/demo/touch":
            with LOCK:
                STATE["touches"] += 1
                data = STATE.copy()
            self.send_json(200, data)
        elif self.route_path == "/api/led":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024:
                    raise ValueError("Invalid length")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict) or body.get("state") not in ("on", "off"):
                    raise ValueError("Invalid state")
            except (ValueError, UnicodeError):
                self.send_json(400, {"error": "Bad request"})
                return
            with LOCK:
                STATE["led"] = body["state"]
                data = {"led": STATE["led"]}
            self.send_json(200, data)
        else:
            self.send_json(404, {"error": "Not found"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--deny", action="store_true")
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.deny = args.deny
    print(f"Development server: http://127.0.0.1:{args.port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
