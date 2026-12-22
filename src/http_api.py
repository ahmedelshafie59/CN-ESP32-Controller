"""Member 2: HTTP parsing, routes, JSON and response formatting."""
import json
import hardware

MAX_REQUEST = 8192
STATUS = {200: "200 OK", 400: "400 Bad Request",
          403: "403 Forbidden", 404: "404 Not Found",
          500: "500 Internal Server Error"}
ASSETS = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/script.js": ("script.js", "application/javascript"),
}


def parse_request(buf):
    if len(buf) > MAX_REQUEST:
        raise ValueError("Request too large")
    end = buf.find(b"\r\n\r\n")
    if end < 0:
        return None
    lines = buf[:end].decode("utf-8").split("\r\n")
    parts = lines[0].split()
    if (len(parts) != 3 or not parts[1].startswith("/") or
            parts[2] not in ("HTTP/1.0", "HTTP/1.1")):
        raise ValueError("Invalid request line")
    method, path, _ = parts
    length = None
    for line in lines[1:]:
        name, sep, value = line.partition(":")
        if not sep or not name or name.strip() != name:
            raise ValueError("Invalid header")
        name, value = name.lower(), value.strip()
        if name == "transfer-encoding":
            raise ValueError("Transfer-Encoding not supported")
        if name == "content-length":
            if length is not None or not value or not all("0" <= c <= "9" for c in value):
                raise ValueError("Invalid Content-Length")
            length = int(value)
    length = length or 0
    if end + 4 + length > MAX_REQUEST:
        raise ValueError("Request too large")
    body = buf[end + 4:]
    if len(body) < length:
        return None
    return method, path.split("?", 1)[0], body[:length]


def error_body(message):
    return json.dumps({"error": message}).encode()


def response(code, body, content_type, head_only=False):
    header = ("HTTP/1.1 {}\r\nContent-Type: {}; charset=utf-8\r\n"
              "Content-Length: {}\r\nCache-Control: no-store\r\n"
              "Connection: close\r\n\r\n").format(STATUS[code], content_type, len(body))
    return header.encode() + (b"" if head_only else body)


def route(method, path, body, clients):
    if method == "GET" and path in ASSETS:
        filename, content_type = ASSETS[path]
        try:
            with open(filename, "rb") as f:
                return 200, f.read(), content_type
        except OSError:
            return 500, error_body("Missing website file: " + filename), "application/json"

    if method == "GET" and path == "/api/status":
        data = {"led": "on" if hardware.led.value() else "off",
                "touches": hardware.touches}
    elif method == "GET" and path == "/api/clients":
        data = clients
    elif method == "POST" and path == "/api/led":
        try:
            data = json.loads(body.decode("utf-8"))
            state = data["state"] if isinstance(data, dict) else None
        except (ValueError, KeyError, TypeError):
            state = None
        if state not in ("on", "off"):
            return 400, error_body("Bad request"), "application/json"
        hardware.led.value(1 if state == "on" else 0)
        data = {"led": state}
    else:
        return 404, error_body("Not found"), "application/json"
    return 200, json.dumps(data).encode(), "application/json"


def denied_page(mac):
    # The MAC originates from the server's normalized station list, but escape
    # it anyway because it is inserted into HTML.
    mac = mac or "Unknown"
    mac = mac.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    try:
        with open("403.html", "r") as f:
            return f.read().replace("{{MAC_ADDRESS}}", mac).encode()
    except OSError:
        return ("<h1>403 Forbidden</h1><p>Your MAC: {}</p>".format(mac)).encode()


def handle(request, ip, mac, allowed, clients):
    if request is None:
        method, path, body = "", "(malformed)", b""
    else:
        method, path, body = request
    if not mac or not allowed:
        if path.startswith("/api/"):
            code, out, ctype = 403, error_body("Forbidden"), "application/json"
        else:
            code, out, ctype = 403, denied_page(mac), "text/html"
    elif request is None:
        code, out, ctype = 400, error_body("Malformed HTTP request"), "application/json"
    else:
        code, out, ctype = route(method, path, body, clients)
    print("DENY" if code == 403 else "ALLOW", ip, mac, path, code)
    return response(code, out, ctype, head_only=(method == "HEAD"))
