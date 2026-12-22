"""Member 2: built-in LED and capacitive touch counter."""
from machine import Pin, TouchPad
import time

led = Pin(2, Pin.OUT, value=0)
pad = TouchPad(Pin(4))
touches = 0
touching = False
POLL_MS = 50
STABLE_SAMPLES = 2
_pending = 0

# Leave the wire untouched while the baseline is measured.
total = 0
for _ in range(20):
    total += pad.read()
    time.sleep_ms(20)
baseline = total / 20
if baseline <= 0:
    raise RuntimeError("Touch calibration failed. Check GPIO 4 and restart.")
_last_poll = time.ticks_ms()


def poll():
    """Called regularly by the TCP loop, not a hardware interrupt."""
    global touches, touching, _last_poll, _pending
    now = time.ticks_ms()
    if time.ticks_diff(now, _last_poll) < POLL_MS:
        return
    _last_poll = now
    try:
        change = abs(pad.read() - baseline) / baseline
    except (OSError, ValueError):
        _pending = 0
        return

    # Hysteresis + consecutive samples avoids repeated counts and noisy edges.
    candidate = change > 0.30 if not touching else change < 0.15
    if not candidate:
        _pending = 0
        return
    _pending += 1
    if _pending >= STABLE_SAMPLES:
        touching = not touching
        if touching:
            touches += 1
        _pending = 0
