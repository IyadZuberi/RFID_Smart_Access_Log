"""Small differences between MicroPython (on the Pico) and CPython (used for the tests)."""
import time

try:
    import uasyncio as asyncio
except ImportError:                     # running on a PC
    import asyncio

try:
    import ujson as json
except ImportError:
    import json

try:
    ticks_ms = time.ticks_ms
    ticks_diff = time.ticks_diff
except AttributeError:                  # CPython has no ticks
    def ticks_ms():
        return int(time.monotonic() * 1000)

    def ticks_diff(new, old):
        return new - old


async def sleep_ms(ms):
    """Wait without blocking the other tasks."""
    if hasattr(asyncio, "sleep_ms"):
        await asyncio.sleep_ms(ms)
    else:
        await asyncio.sleep(ms / 1000)


def timestamp():
    """Local time as YYYY-MM-DD HH:MM:SS."""
    t = time.localtime()
    return "{:04d}-{:02d}-{:02d} {:02d}:{:02d}:{:02d}".format(t[0], t[1], t[2], t[3], t[4], t[5])
