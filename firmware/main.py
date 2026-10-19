"""RFID smart access log and remote lock for the Raspberry Pi Pico W.

Reads cards with an RC522 on SPI0, decides who may enter, signals with LEDs and a buzzer, keeps
a log, and serves a dashboard and JSON API on port 80 so the lock can be watched and controlled
from a phone on the same Wi-Fi network.

Copy the files in this folder to the Pico, and put the Wi-Fi details in settings.py
(see settings.example.py).
"""
import network
import ntptime
import time
from machine import SPI, Pin

from access import Controller, Registry
from compat import asyncio, sleep_ms, ticks_diff, ticks_ms, timestamp
from hardware import Hardware
from mfrc522 import MFRC522
from webapp import App, serve, token_is_strong

try:
    from settings import API_TOKEN, PASSWORD, SSID
except ImportError:
    raise SystemExit("Copy settings.example.py to settings.py and fill in your Wi-Fi details")

# The API can open and unlock things, so it never runs without a real token
if not token_is_strong(API_TOKEN):
    raise SystemExit("Set API_TOKEN in settings.py to a random string of at least 12 characters")

CARDS_FILE = "cards.json"
POLL_MS = 150               # how often the reader looks for a card
HEARTBEAT_MS = 2000         # the on-board LED blinks to show the program is alive
WIFI_RETRY_S = 15

started = ticks_ms()
net = {"ip": "0.0.0.0", "time_synced": False}


def uptime():
    secs = ticks_diff(ticks_ms(), started) // 1000
    return "{:02d}:{:02d}:{:02d}".format(secs // 3600, secs % 3600 // 60, secs % 60)


def connect_wifi(timeout_s=15):
    """Joins the Wi-Fi network and sets the clock. Returns True when connected."""
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        wlan.connect(SSID, PASSWORD)
        for _ in range(timeout_s * 2):
            if wlan.isconnected():
                break
            hw.beat()
            time.sleep_ms(500)
    if not wlan.isconnected():
        net["ip"] = "0.0.0.0"
        return False
    net["ip"] = wlan.ifconfig()[0]
    if not net["time_synced"]:
        try:
            ntptime.settime()               # UTC
            net["time_synced"] = True
        except OSError:
            print("[NTP] could not set the time; timestamps start at 2000-01-01")
    print("[WiFi] connected, IP", net["ip"])
    return True


async def rfid_task(reader, controller):
    print("[RFID] reader ready: tap a card")
    while True:
        try:
            status, _ = reader.request(reader.REQIDL)
            if status == reader.OK:
                status, uid = reader.anticoll()
                if status == reader.OK:
                    entry = controller.tap(reader.uid_to_string(uid), ticks_ms(), timestamp())
                    if entry:
                        print("[RFID]", entry["time"], entry["uid"], entry["name"], "->", entry["action"].upper())
                        asyncio.create_task(hw.signal(entry["status"]))
        except Exception as e:
            print("[RFID] error:", e)
        await sleep_ms(POLL_MS)


async def heartbeat_task():
    while True:
        hw.beat()
        await sleep_ms(HEARTBEAT_MS)


async def wifi_task():
    """Reconnects if the network drops."""
    while True:
        await sleep_ms(WIFI_RETRY_S * 1000)
        if not network.WLAN(network.STA_IF).isconnected():
            print("[WiFi] lost, reconnecting")
            connect_wifi(timeout_s=10)


async def main():
    spi = SPI(0, baudrate=500_000, polarity=0, phase=0, sck=Pin(6), mosi=Pin(7), miso=Pin(4))
    reader = MFRC522(spi, Pin(5, Pin.OUT), Pin(0, Pin.OUT))
    print("[RFID] chip version", hex(reader.version()))

    registry = Registry(CARDS_FILE)
    registry.load()
    controller = Controller(registry)
    app = App(controller, hw, token=API_TOKEN, clock=timestamp, uptime=uptime,
              network=lambda: net["ip"], time_synced=lambda: net["time_synced"])

    connect_wifi()
    await asyncio.start_server(lambda r, w: serve(app, r, w), "0.0.0.0", 80)
    print("[Server] http://" + net["ip"] + "/")
    await asyncio.gather(rfid_task(reader, controller), heartbeat_task(), wifi_task())


hw = Hardware()
asyncio.run(main())
