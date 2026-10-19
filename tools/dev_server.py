"""Runs the dashboard and API on a PC with simulated hardware, to work on the web interface
without a Pico.

    python tools/dev_server.py --demo            # http://localhost:8080 with a few cards and taps
    python tools/dev_server.py --token secret     # the API then needs an X-Token header

Simulate a card tap with:  curl -X POST localhost:8080/dev/tap -d '{"uid": "A1:B2:C3:D4"}'
"""
import argparse
import asyncio
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "firmware"))

import webapp                                         # noqa: E402
from access import Controller, Registry               # noqa: E402
from compat import ticks_ms, timestamp                # noqa: E402


class SimHardware:
    """Prints what the real board would do."""

    def __init__(self):
        self.green = self.red = False

    def set_led(self, colour, on):
        if colour in ("green", "all"):
            self.green = on
        if colour in ("red", "all"):
            self.red = on
        print("[led]", colour, "on" if on else "off")

    def led_state(self):
        return self.green, self.red

    async def play(self, name):
        print("[buzzer]", name)

    async def signal(self, status):
        self.green = status == "whitelist"
        self.red = status != "whitelist"
        print("[signal]", status)
        await asyncio.sleep(0.8)
        self.green = self.red = False


class DevApp(webapp.App):
    """The real app plus one extra route that pretends a card was tapped."""

    def handle(self, method, path, headers, body):
        if method == "POST" and path == "/dev/tap":
            uid = webapp.json.loads(body or "{}").get("uid", "")
            entry = self.controller.tap(uid, ticks_ms(), timestamp())
            if entry:
                self.spawn(self.hardware.signal(entry["status"]))
            return 200, "application/json", webapp.json.dumps({"ok": True, "tapped": entry})
        return webapp.App.handle(self, method, path, headers, body)


def demo(controller):
    controller.registry.set("0A:1B:2C:3D", "Key card", "whitelist")
    controller.registry.set("4E:5F:60:71", "Spare fob", "blacklist")
    controller.registry.set("A1:B2:C3:D4", "Front desk", "whitelist")
    now = int(time.time())
    for i, (uid, ago) in enumerate([("A1:B2:C3:D4", 600), ("4E:5F:60:71", 420), ("0A:1B:2C:3D", 300),
                                    ("99:88:77:66", 120), ("A1:B2:C3:D4", 30)]):
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now - ago))
        controller.tap(uid, i * 10_000, stamp)


async def main(args):
    registry = Registry(None if args.demo else os.path.join(ROOT, "cards.dev.json"))
    if not args.demo:
        registry.load()
    controller = Controller(registry)
    if args.demo:
        demo(controller)
    started = time.time()

    def uptime():
        s = int(time.time() - started) + 4 * 3600 + 17 * 60 if args.demo else int(time.time() - started)
        return "{:02d}:{:02d}:{:02d}".format(s // 3600, s % 3600 // 60, s % 60)

    app = DevApp(controller, SimHardware(), token=args.token,
                 index_path=os.path.join(ROOT, "firmware", "www", "index.html"),
                 clock=timestamp, uptime=uptime, network=lambda: "192.168.0.50")
    server = await asyncio.start_server(lambda r, w: webapp.serve(app, r, w), "127.0.0.1", args.port)
    print("http://localhost:{}/".format(args.port))
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--token", default=None)
    parser.add_argument("--demo", action="store_true", help="start with example cards and taps (nothing is saved)")
    try:
        asyncio.run(main(parser.parse_args()))
    except KeyboardInterrupt:
        pass
