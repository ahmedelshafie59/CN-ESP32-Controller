# ESP32 Controller

CSEN B403 Introduction to Communication Networks, Winter 2026. Team 12.

An ESP32 creates its own WPA2 Wi-Fi network and serves a mobile dashboard at `http://192.168.4.1/`. Registered phones can switch the board's LED on and off and see how many times the touch pin was touched. No internet connection or app install is needed.

## Current status

| Part | State |
|---|---|
| LED and touch counter (`src/hardware.py`) | Integrated; simulated tests passed; physical test pending |
| HTTP API (`src/http_api.py`) | Integrated; tested over local TCP with simulated hardware |
| Dashboard and 403 page (`www/`) | Frontend unchanged; real API serves all assets |
| Wi-Fi and TCP server (`src/server.py`) | Integrated; local TCP tests passed; ESP32 Wi-Fi test pending |
| Serving `style.css`, `script.js` and `403.html` | Implemented and tested locally |
| MAC allow-list | Implemented; add real MACs in private board config |
| Performance measurements | Not yet taken |

## Repository layout

| Path | Contents |
|---|---|
| `src/server.py` | Access point, TCP server, MAC lookup |
| `src/http_api.py` | Request parsing, API routes, status codes, logging |
| `src/hardware.py` | LED and touch sensing |
| `www/` | `index.html`, `style.css`, `script.js`, `403.html` |
| `mock_server.py` | Fake ESP32 for developing the dashboard on a laptop |
| `test_mock.py` | Automated tests of the mock server |
| `test_integration.py` | Actual server/API tests with real local TCP and simulated ESP32 hardware |
| `src/local_config.example.py` | Example configuration (copy to private `local_config.py`) |
| `.gitignore` | Ignores private configuration and Python cache files |
| `PERFORMANCE.md` | Tables for the measurements |

## Team

| Member | Responsibility |
|---|---|
| Member 1 | Network, TCP server, access control |
| Member 2 | LED, touch sensor, HTTP API |
| Member 3 | Dashboard, 403 page, performance |

## Setup

### Hardware

- ESP32 development board (built-in LED on GPIO 2)
- USB data cable
- One jumper wire in GPIO 4; the free end is the touch pad

### Board

1. Flash MicroPython 1.29.0 or newer (use the ESP32 build with station IP lookup) using Thonny.
2. Check the version: `import os; os.uname()`.
3. Make a private copy of `src/local_config.example.py` named `local_config.py`.
   Choose a strong shared Wi-Fi password and add your phones' and laptop's actual Wi-Fi MACs.
   Keep the private file out of Git; an empty allow-list denies all users.
4. Copy `server.py`, `hardware.py`, `http_api.py`, your private `local_config.py`,
   and the four files from `www/` into the **top level** of the board.
   Do not copy the PC test/mock files. Leave the touch wire untouched during calibration.
5. For the demo, start from the Thonny MicroPython shell:

   ```python
   import server
   ap = server.start_ap()
   server.serve(ap)
   ```

6. For automatic startup, optionally create a board-only `main.py` containing
   `import server; server.main()`. Use the shell method above when you need to
   register the TA without rebooting.

### Register the TA during the demo

Let the TA join the Wi-Fi and open the dashboard to see their MAC in the 403 page.
Stop the TCP loop with Ctrl+C in Thonny (do not reset the board), then run:

```python
server.register_mac("aa:bb:cc:dd:ee:ff")  # Replace with the TA's actual MAC.
server.serve(ap)
```

Reload the TA's browser. The in-memory allow-list changes without a board reboot;
to keep this MAC permanently, also update the private config file before the next
reset. If a client shows an unknown MAC, check the board firmware and `ap.status("stations")`;
do not bypass access checks.

### Phones

1. Turn off the random MAC address for this network: set Private Wi-Fi Address to Off or Fixed (iPhone), or choose Use device MAC (Android).
2. Join `CN-Team12` (or your configured SSID).
3. Open `http://192.168.4.1/`.

### Dashboard without a board

```
python mock_server.py
```

Open `http://127.0.0.1:8000/`. Visit `/demo` to simulate a touch. Run `python mock_server.py --port 8001 --deny` to see the 403 page, and `python test_mock.py` to run the tests. The mock does not test the ESP32 code.

Run both PC test suites from the repository root:

```
python test_mock.py
python test_integration.py
```

The second suite runs the actual TCP server and HTTP API with simulated GPIO and
station information. It does not prove that Wi-Fi or touch sensing works on the board.

## API

| Request | Reply |
|---|---|
| `GET /api/status` | `200` `{"led": "off", "touches": 0}` |
| `POST /api/led` with `{"state": "on"}` or `{"state": "off"}` | `200` `{"led": "on"}` |
| `GET /api/clients` | `200` list of `{"mac", "ip", "allowed"}` |

| Status | When |
|---|---|
| `400` | The body is not JSON, or the state is unknown |
| `403` | The client is not registered, or its MAC cannot be found |
| `404` | Any other path or method |

```
curl -i http://192.168.4.1/api/status
curl -i -X POST -H "Content-Type: application/json" -d '{"state":"on"}' http://192.168.4.1/api/led
```

## Design decisions

### Wi-Fi and WPA2

The ESP32 is the access point, so the system works without university Wi-Fi or internet. WPA2-PSK requires a password to join and encrypts traffic over the air.

### IP and DHCP

The ESP32's built-in DHCP server gives each phone an address in `192.168.4.x`. The board is `192.168.4.1`.

### TCP server

The server is written on MicroPython's `socket` module and listens on port 80. It uses nonblocking sockets and `select.poll()` to multiplex up to eight connections, with a two-second deadline for receiving a complete request and another two-second deadline for sending its reply. A slow or disconnected client does not block the others. Requests are limited to 8,192 bytes; responses are sent in chunks to handle partial socket writes.

### HTTP and JSON

Each reply carries `Content-Length`, `Cache-Control: no-store` and `Connection: close`, so every request uses its own short connection. `parse_request` waits until the headers and the whole body have arrived. The ESP32 holds the only copy of the LED state and touch count.

### Touch sensing

The baseline is the average of 20 readings at startup. The nonblocking server loop checks the pin approximately every 50 ms without a hardware interrupt. Two consecutive samples above 30% change count one touch, and two below 15% mark release. This reduces noisy transitions and prevents repeated counts during a held touch. Very short taps can be missed; verify the thresholds and timing on the actual board.

### Dashboard

The page is plain HTML, CSS and JavaScript with no external libraries. It asks for the status every 750 ms and the device list every 3 s, skips a status request if the previous one is still running, and gives up on a request after 1.8 s. Phones stay in sync because they all read the same state from the ESP32.

## MAC-based access control

The server finds the client's MAC address from its IP address using the access point's station list, then compares it with the team's allow-list on every request. A client that is not listed, or whose MAC cannot be found, gets `403`. The 403 page shows the MAC so it can be registered.

Limitations:

1. **MAC addresses can be spoofed.** A device can copy the address of an allowed phone.
2. **MAC addresses are visible.** WPA2 does not encrypt them in Wi-Fi frames, so a nearby listener can learn an allowed one.
3. **It identifies a device, not a person.** Anyone holding a registered phone gets in.
4. **Random MAC addresses break it.** A phone with a private address may be locked out.
5. **The list is maintained by hand.** Every new device has to be added.

## Performance

Each metric must be measured at least 10 times on the physical ESP32; mock measurements do not count. Raw values are in [PERFORMANCE.md](PERFORMANCE.md).

### Latency of `GET /api/status`

| Position | Average (ms) |
|---|---|
| 1 m from the ESP32 | not yet measured |
| Far end of the room | not yet measured |

Comparison: to be written after measuring.

### Touch delay

| Average (ms) | Maximum (ms) | Polling interval (ms) |
|---|---|---|
| not yet measured | not yet measured | 750 |

Comparison: to be written after measuring.
