from machine import Pin, TouchPad, Timer
import time

led = Pin(2, Pin.OUT, value=0)
pad = TouchPad(Pin(4))
touches = 0
touching = False

total = 0
for _ in range(20):          # don't touch the wire during boot
    total += pad.read()
    time.sleep_ms(20)
baseline = total / 20

def poll(timer):
    global touches, touching
    change = abs(pad.read() - baseline) / baseline
    if not touching and change > 0.30:
        touching = True
        touches += 1         # count once per touch
    elif touching and change < 0.15:
        touching = False     # released

Timer(0).init(period=50, mode=Timer.PERIODIC, callback=poll)