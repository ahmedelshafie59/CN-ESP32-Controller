"""Member 1: ESP32 access point, TCP server, and MAC access control."""
import network
import socket
import select
import time
import http_api
import hardware

# Team number is 12 according to the README.
SSID = "CN-Team12"
PASSWORD = "ChangeMe-Team12!"  # Replace locally before the demo.
ALLOWED_MACS = []  # Empty means deny access until real devices are registered.

# Optional board-only configuration. Do not commit real passwords or MACs.
try:
    import local_config
except ImportError:
    pass
else:
    SSID = local_config.SSID
    PASSWORD = local_config.PASSWORD
    ALLOWED_MACS = [mac.strip().lower() for mac in local_config.ALLOWED_MACS]

PORT = 80
MAX_CLIENTS = 8
MAX_REQUEST = http_api.MAX_REQUEST
TIMEOUT_MS = 2000


def register_mac(mac):
    """Call from the board REPL after stopping the server with Ctrl+C."""
    mac = mac.strip().lower()
    parts = mac.split(":")
    if (len(parts) != 6 or any(len(part) != 2 or
            any(c not in "0123456789abcdef" for c in part) for part in parts)):
        raise ValueError("Use a colon-separated Wi-Fi MAC address")
    if mac not in ALLOWED_MACS:
        ALLOWED_MACS.append(mac)
    print("Registered:", mac)


def start_ap():
    # Recent ESP32 MicroPython uses WLAN.IF_AP and WLAN.SEC_WPA2.
    if hasattr(network.WLAN, "IF_AP"):
        ap = network.WLAN(network.WLAN.IF_AP)
        ap.active(True)
        ap.config(ssid=SSID, security=network.WLAN.SEC_WPA2,
                  key=PASSWORD, max_clients=MAX_CLIENTS)
    else:
        ap = network.WLAN(network.AP_IF)
        ap.active(True)
        ap.config(essid=SSID, authmode=network.AUTH_WPA2_PSK,
                  password=PASSWORD, max_clients=MAX_CLIENTS)

    ap.ifconfig(("192.168.4.1", "255.255.255.0",
                 "192.168.4.1", "192.168.4.1"))
    print("Wi-Fi:", SSID, "IP:", ap.ifconfig()[0])
    return ap


def get_clients(ap):
    """Build the list expected by GET /api/clients."""
    clients = []
    try:
        stations = ap.status("stations")
    except (OSError, ValueError) as error:
        print("Station lookup failed:", error)
        return clients

    for station in stations:
        # Some firmware returns only a MAC, not the associated IP.
        if isinstance(station, (bytes, bytearray)):
            raw_mac, ip = station, None
        elif isinstance(station, (tuple, list)) and station:
            raw_mac = station[0]
            ip = station[1] if len(station) > 1 else None
        else:
            continue
        if not isinstance(raw_mac, (bytes, bytearray)) or len(raw_mac) != 6:
            continue
        mac = ":".join("%02x" % b for b in raw_mac)
        if not isinstance(ip, str) or ip == "0.0.0.0":
            ip = "Unknown"
        clients.append({"mac": mac, "ip": ip,
                        "allowed": mac in ALLOWED_MACS})
    return clients


def identify_client(ip, clients):
    # Refuse the request if the IP has no unique MAC mapping.
    matches = [client for client in clients if client["ip"] == ip]
    if len(matches) != 1:
        return None, False
    return matches[0]["mac"], matches[0]["allowed"]


def make_reply(ap, ip, request):
    clients = get_clients(ap)
    mac, allowed = identify_client(ip, clients)
    return http_api.handle(request, ip, mac, allowed, clients)


def close_client(poller, clients, conn):
    try:
        poller.unregister(conn)
    except (OSError, KeyError):
        pass
    clients.pop(conn, None)
    try:
        conn.close()
    except OSError:
        pass


def queue_reply(poller, conn, state, response):
    state["response"] = response
    state["sent"] = 0
    state["buffer"] = b""
    state["deadline"] = time.ticks_add(time.ticks_ms(), TIMEOUT_MS)
    poller.modify(conn, select.POLLOUT)


def service(ap, listener, poller, clients, event_socket, event):
    """Handle a ready socket without blocking other clients."""
    if event_socket == listener:
        conn, addr = listener.accept()
        if len(clients) >= MAX_CLIENTS:
            conn.close()
            return
        conn.setblocking(False)
        clients[conn] = {"ip": addr[0], "buffer": b"", "response": None,
                         "sent": 0, "deadline": time.ticks_add(
                             time.ticks_ms(), TIMEOUT_MS)}
        poller.register(conn, select.POLLIN)
        return

    conn = event_socket
    state = clients.get(conn)
    if state is None:
        return
    if state["response"] is None and event & select.POLLIN:
        chunk = conn.recv(1024)
        if not chunk:           # Client disconnected before completing request.
            close_client(poller, clients, conn)
            return
        state["buffer"] += chunk
        try:
            if len(state["buffer"]) > MAX_REQUEST:
                raise ValueError("Request too large")
            request = http_api.parse_request(state["buffer"])
        except (ValueError, UnicodeError):
            queue_reply(poller, conn, state, make_reply(ap, state["ip"], None))
            return
        if request is not None:
            queue_reply(poller, conn, state, make_reply(ap, state["ip"], request))
    elif state["response"] is not None and event & select.POLLOUT:
        # send() may send fewer bytes than requested.
        response = state["response"]
        count = conn.send(response[state["sent"]:state["sent"] + 1024])
        if count <= 0:
            close_client(poller, clients, conn)
            return
        state["sent"] += count
        if state["sent"] >= len(response):
            close_client(poller, clients, conn)
    elif event & (select.POLLERR | select.POLLHUP | getattr(select, 'POLLNVAL', 0)):
        close_client(poller, clients, conn)


def serve(ap, listener=None, stop=None):
    # Optional pre-bound listener and stop callback are used only by PC tests.
    if listener is None:
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("0.0.0.0", PORT))
        listener.listen(MAX_CLIENTS)
    listener.setblocking(False)
    poller = select.poll()
    poller.register(listener, select.POLLIN)
    clients = {}
    print("HTTP server listening on port", PORT)
    try:
        while stop is None or not stop():
            hardware.poll()
            # One silent client does not block requests from the others.
            for obj, event in poller.poll(50):
                try:
                    service(ap, listener, poller, clients, obj, event)
                except Exception as error:
                    print("Client error:", error)
                    if obj in clients:
                        close_client(poller, clients, obj)
            now = time.ticks_ms()
            for conn in list(clients):
                if time.ticks_diff(now, clients[conn]["deadline"]) >= 0:
                    close_client(poller, clients, conn)
    finally:
        for conn in list(clients):
            close_client(poller, clients, conn)
        listener.close()


def main():
    serve(start_ap())


if __name__ == "__main__":
    main()
