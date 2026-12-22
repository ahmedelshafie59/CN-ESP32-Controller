# Performance measurements — fill in on the real ESP32
No figures have been invented. The mock server cannot measure Wi-Fi distance or
physical touch delay. Use a registered phone connected to the actual ESP32.

## 1. Status-request round-trip latency
Open the dashboard's Performance test and press Measure latency (10 requests).
At 1 m, record all ten results in ms and their average. Move the same phone to
the far end of the room and repeat. Keep other conditions comparable.
The timer covers fetch plus reading/parsing the JSON body.

| Trial | 1 meter (ms) | Far end of room (ms) |
|---|---|---|
| 1 | | |
| 2 | | |
| 3 | | |
| 4 | | |
| 5 | | |
| 6 | | |
| 7 | | |
| 8 | | |
| 9 | | |
| 10 | | |
| Average | | |

Far-end distance: ___ m. Difference (far average minus near average): ___ ms.
Explain your observations: ___.

## 2. Physical touch delay
Film the jumper wire and phone display together. For each of 10 separate touches,
note the video time when the finger makes contact and when the displayed counter
increases. Subtract the first timestamp from the second. Convert seconds to ms.

| Trial | Touch timestamp (s) | Update timestamp (s) | Delay (ms) |
|---|---|---|---|
| 1 | | | |
| 2 | | | |
| 3 | | | |
| 4 | | | |
| 5 | | | |
| 6 | | | |
| 7 | | | |
| 8 | | | |
| 9 | | | |
| 10 | | | |
| Average | | | |

Polling interval: 750 ms. Average delay: ___ ms. Maximum: ___ ms.
Every trial within 2000 ms? ___.
Compare average delay to 750 ms and explain additional sensor/network/browser delay: ___.

Average = sum of all 10 measured values / 10. Include real numbers and comparisons
in the team's README and PDF; keep the recording as evidence.
