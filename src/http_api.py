import json
import hardware

STATUS = {200: "200 OK", 400: "400 Bad Request",
          403: "403 Forbidden", 404: "404 Not Found"}

def parse_request(buf):
    end = buf.find(b"\r\n\r\n")
    if end < 0:
        return None
    lines = buf[:end].decode().split("\r\n")
    method, path = lines[0].split()[:2]
    length = 0
    for line in lines[1:]:
        if line.lower().startswith("content-length:"):
            length = int(line.split(":")[1])
    body = buf[end + 4:]
    if len(body) < length:
        return None
    return method, path, body[:length]

def route(method, path, body, clients):
    if method == "GET" and path == "/":
        with open("index.html", "rb") as f:
            return 200, f.read(), "text/html"
    if method == "GET" and path == "/api/status":
        data = {"led": "on" if hardware.led.value() else "off",
                "touches": hardware.touches}
    elif method == "GET" and path == "/api/clients":
        data = clients
    elif method == "POST" and path == "/api/led":
        try:
            state = json.loads(body)["state"]
        except (ValueError, KeyError, TypeError):
            state = None
        if state not in ("on", "off"):
            return 400, b'{"error": "bad request"}', "application/json"
        hardware.led.value(state == "on")
        data = {"led": state}
    else:
        return 404, b'{"error": "not found"}', "application/json"
    return 200, json.dumps(data).encode(), "application/json"

def handle(request, ip, mac, allowed, clients):
    method, path, body = request
    if mac and allowed:
        code, out, ctype = route(method, path, body, clients)
    else:
        page = "<h1>403 Forbidden</h1><p>Your MAC: {}</p>".format(mac or "unknown")
        code, out, ctype = 403, page.encode(), "text/html"
    print("ALLOW" if code != 403 else "DENY", ip, mac, path, code)
    head = ("HTTP/1.1 {}\r\nContent-Type: {}\r\nContent-Length: {}\r\n"
            "Connection: close\r\n\r\n").format(STATUS[code], ctype, len(out))
    return head.encode() + out