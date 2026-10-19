"""The web interface: a small HTTP server and a JSON API.

`App.handle()` takes a request and returns a response without touching a socket, so it is tested
on a PC. `serve()` is the thin part that reads from and writes to the network.

    GET  /                  the dashboard page (a static file, streamed from flash)
    GET  /api/state         everything the dashboard shows, as JSON
    POST /api/led           {"colour": "green"|"red"|"all", "action": "on"|"off"}
    POST /api/buzz          {"mode": "granted"|"denied"|"beep"}
    POST /api/card          {"uid": "A1:B2:C3:D4", "name": "...", "status": "whitelist"|"blacklist"}
    POST /api/card/remove   {"uid": "A1:B2:C3:D4"}
    POST /api/log/clear     {}

If an API token is configured, every /api/ request must carry it in an X-Token header.
POST requests must be JSON (Content-Type: application/json) and must not come from another
web page (an Origin header, if present, must match the Host header). A web page cannot send
such a request to the device cross-site without a pre-flight check, which the device never
answers, so a page open on the same phone cannot operate the lock.
"""
import os

from access import MAX_LOG
from compat import asyncio, json

MAX_BODY = 1024
MAX_HEADERS = 30
READ_TIMEOUT_S = 5
CHUNK = 512

STATUS_TEXT = {
    200: "OK", 400: "Bad Request", 401: "Unauthorized", 404: "Not Found",
    403: "Forbidden", 405: "Method Not Allowed", 413: "Payload Too Large", 415: "Unsupported Media Type",
    500: "Internal Server Error",
}

JSON = "application/json"


class RequestError(Exception):
    def __init__(self, status, message):
        Exception.__init__(self, message)
        self.status = status
        self.message = message


def _same(a, b):
    """String comparison that takes the same time wherever the strings differ."""
    if len(a) != len(b):
        return False
    diff = 0
    for x, y in zip(a, b):
        diff |= ord(x) ^ ord(y)
    return diff == 0


PLACEHOLDER_TOKEN = "change-this-to-a-long-random-string"


def token_is_strong(token):
    """True for a token the firmware will accept: a string of at least 12 characters, not the template's."""
    return isinstance(token, str) and len(token) >= 12 and token != PLACEHOLDER_TOKEN


def _from_same_site(headers):
    """False if the request comes from a web page on another site (its Origin differs from Host)."""
    origin = headers.get("origin")
    if not origin:
        return True                         # not a browser page: curl, the dashboard's own fetch on old browsers
    host = headers.get("host", "")
    return origin.split("://", 1)[-1].lower() == host.lower()


def _reply(status, **fields):
    return status, JSON, json.dumps(fields)


class App:
    def __init__(self, controller, hardware, token=None, index_path="www/index.html",
                 clock=None, uptime=None, network=None, time_synced=lambda: True):
        self.controller = controller
        self.hardware = hardware
        self.token = token or None
        self.index_path = index_path
        self.clock = clock                       # () -> 'YYYY-MM-DD HH:MM:SS'
        self.uptime = uptime or (lambda: "00:00:00")
        self.network = network or (lambda: "0.0.0.0")
        self.time_synced = time_synced
        self.spawn = asyncio.create_task         # runs tones without holding up the reply

        self._routes = {
            ("GET", "/api/state"): self._state,
            ("POST", "/api/led"): self._led,
            ("POST", "/api/buzz"): self._buzz,
            ("POST", "/api/card"): self._card,
            ("POST", "/api/card/remove"): self._card_remove,
            ("POST", "/api/log/clear"): self._log_clear,
        }
        self._paths = set(path for _, path in self._routes)

    # -- Dispatch --------------------------------------------------------------------------

    def handle(self, method, path, headers, body):
        """Returns (status, content type, body). The body of the dashboard is ('file', path)."""
        path = path.split("?", 1)[0]
        if method == "GET" and path in ("/", "/index.html"):
            return 200, "text/html", ("file", self.index_path)
        if path.startswith("/api/"):
            if path not in self._paths:
                return _reply(404, ok=False, error="not found")
            if self.token and not _same(headers.get("x-token", ""), self.token):
                return _reply(401, ok=False, error="a valid X-Token header is required")
            handler = self._routes.get((method, path))
            if handler is None:
                return _reply(405, ok=False, error="method not allowed")
            data = {}
            if method == "POST":
                if not _from_same_site(headers):
                    return _reply(403, ok=False, error="cross-site requests are refused")
                if not headers.get("content-type", "").lower().startswith("application/json"):
                    return _reply(415, ok=False, error="send JSON with Content-Type: application/json")
                try:
                    data = json.loads(body) if body else {}
                except ValueError:
                    return _reply(400, ok=False, error="the body is not valid JSON")
                if not isinstance(data, dict):
                    return _reply(400, ok=False, error="the body must be a JSON object")
            return handler(data)
        return 404, "text/plain", "Not found"

    # -- Handlers --------------------------------------------------------------------------

    def _state(self, _data):
        c = self.controller
        green, red = self.hardware.led_state()
        cards = [{"uid": uid, "name": info["name"], "status": info["status"]}
                 for uid, info in c.registry.items()]
        return _reply(200, ok=True, ip=self.network(), uptime=self.uptime(), time=self.clock() if self.clock else "",
                      time_synced=self.time_synced(), last_card=c.last_card, last_action=c.last_action,
                      log_count=len(c.log), cards_count=len(cards), led_green=green, led_red=red,
                      max_log=MAX_LOG, log=c.log, cards=cards)

    def _led(self, data):
        colour = data.get("colour", "all")
        action = data.get("action", "off")
        if colour not in ("green", "red", "all") or action not in ("on", "off"):
            return _reply(400, ok=False, error="colour is green, red or all; action is on or off")
        self.hardware.set_led(colour, action == "on")
        return _reply(200, ok=True)

    def _buzz(self, data):
        mode = data.get("mode", "beep")
        if mode not in ("granted", "denied", "beep"):
            return _reply(400, ok=False, error="mode is granted, denied or beep")
        self.spawn(self.hardware.play(mode))
        return _reply(200, ok=True)

    def _card(self, data):
        try:
            uid = self.controller.registry.set(data.get("uid"), data.get("name"), data.get("status", "whitelist"))
        except ValueError as e:
            return _reply(400, ok=False, error=str(e))
        return _reply(200, ok=True, uid=uid)

    def _card_remove(self, data):
        removed = self.controller.registry.remove(data.get("uid"))
        return _reply(200 if removed else 404, ok=removed)

    def _log_clear(self, _data):
        self.controller.clear_log()
        return _reply(200, ok=True)


# -- Network side ------------------------------------------------------------------------------

async def read_request(reader):
    """Reads one HTTP request. Returns (method, path, headers, body)."""
    line = await reader.readline()
    parts = line.decode().split()
    if len(parts) < 2:
        raise RequestError(400, "bad request line")
    method, path = parts[0], parts[1]
    headers = {}
    while True:
        line = await reader.readline()
        if line in (b"\r\n", b"\n", b""):
            break
        if len(headers) >= MAX_HEADERS:
            raise RequestError(400, "too many headers")
        name, sep, value = line.decode().partition(":")
        if sep:
            headers[name.strip().lower()] = value.strip()
    body = b""
    try:
        length = int(headers.get("content-length", "0"))
    except ValueError:
        raise RequestError(400, "bad Content-Length")
    if length > MAX_BODY:
        raise RequestError(413, "body too large")
    if length:
        body = await reader.readexactly(length)
    return method, path, headers, body


async def send(writer, status, ctype, body):
    """Writes a response. `body` is text, bytes or ('file', path) to stream a file."""
    size = None
    if isinstance(body, tuple):
        try:
            size = os.stat(body[1])[6]
        except OSError:
            status, ctype, body = 404, "text/plain", "Not found"
    if isinstance(body, str):
        body = body.encode()
    if size is None:
        size = len(body)
    writer.write(("HTTP/1.1 {} {}\r\nContent-Type: {}\r\nContent-Length: {}\r\nCache-Control: no-store\r\n"
                  "Connection: close\r\n\r\n").format(status, STATUS_TEXT.get(status, ""), ctype, size).encode())
    if isinstance(body, tuple):
        with open(body[1], "rb") as f:
            while True:
                chunk = f.read(CHUNK)
                if not chunk:
                    break
                writer.write(chunk)
                await writer.drain()
    else:
        writer.write(body)
    await writer.drain()


async def serve(app, reader, writer):
    """Handles one connection. Never lets a bad request stop the server."""
    try:
        try:
            method, path, headers, body = await asyncio.wait_for(read_request(reader), READ_TIMEOUT_S)
            status, ctype, payload = app.handle(method, path, headers, body)
        except RequestError as e:
            status, ctype, payload = _reply(e.status, ok=False, error=e.message)
        await send(writer, status, ctype, payload)
    except Exception as e:                       # includes timeouts and dropped connections
        print("[HTTP] error:", repr(e))
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass
