"""The network side of the web app, over real loopback sockets."""
import asyncio
import json
import os

import pytest

import webapp
from access import Controller, Registry
from fakes import FakeHardware

INDEX = os.path.join(os.path.dirname(__file__), "..", "firmware", "www", "index.html")


def run_against_server(client, token=None):
    """Starts the app on a free port, runs `client(port)`, and returns what the client returned."""
    async def go():
        registry = Registry()
        registry.set("A1:B2:C3:D4", "Ada", "whitelist")
        hardware = FakeHardware()
        app = webapp.App(Controller(registry), hardware, token=token, index_path=INDEX)
        server = await asyncio.start_server(lambda r, w: webapp.serve(app, r, w), "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        try:
            return await client(port), app, hardware
        finally:
            server.close()
            await server.wait_closed()
    return asyncio.run(go())


async def exchange(port, raw: bytes, read=True):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(raw)
    await writer.drain()
    data = await asyncio.wait_for(reader.read(), 5) if read else b""
    writer.close()
    return data


def split(response: bytes):
    head, _, body = response.partition(b"\r\n\r\n")
    lines = head.decode().split("\r\n")
    headers = dict(line.split(": ", 1) for line in lines[1:])
    return int(lines[0].split()[1]), headers, body


def post(path, body, extra=""):
    data = json.dumps(body).encode()
    return (f"POST {path} HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n{extra}"
            f"Content-Length: {len(data)}\r\n\r\n").encode() + data


def test_the_dashboard_is_streamed_whole():
    async def client(port):
        return await exchange(port, b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
    (response, _, _) = run_against_server(client)
    status, headers, body = split(response)
    expected = open(INDEX, "rb").read()
    assert status == 200 and headers["Content-Type"] == "text/html"
    assert int(headers["Content-Length"]) == len(expected) and body == expected


def test_json_api_over_http():
    async def client(port):
        state = await exchange(port, b"GET /api/state HTTP/1.1\r\n\r\n")
        led = await exchange(port, post("/api/led", {"colour": "green", "action": "on"}))
        return state, led
    ((state, led), _, hardware) = run_against_server(client)
    status, headers, body = split(state)
    assert status == 200 and headers["Content-Type"] == "application/json"
    assert json.loads(body)["cards_count"] == 1
    assert split(led)[0] == 200 and hardware.led_state() == (True, False)


def test_token_is_checked_over_http():
    async def client(port):
        denied = await exchange(port, b"GET /api/state HTTP/1.1\r\n\r\n")
        allowed = await exchange(port, b"GET /api/state HTTP/1.1\r\nX-Token: abc\r\n\r\n")
        return denied, allowed
    ((denied, allowed), _, _) = run_against_server(client, token="abc")
    assert split(denied)[0] == 401 and split(allowed)[0] == 200


def test_a_large_body_is_refused_without_reading_it():
    async def client(port):
        return await exchange(port, b"POST /api/card HTTP/1.1\r\nContent-Length: 999999\r\n\r\n")
    (response, _, _) = run_against_server(client)
    assert split(response)[0] == 413


@pytest.mark.parametrize("raw,status", [
    (b"\r\n", 400),
    (b"GARBAGE\r\n\r\n", 400),
    (b"POST /api/led HTTP/1.1\r\nContent-Length: abc\r\n\r\n", 400),
    (b"GET /nope HTTP/1.1\r\n\r\n", 404),
])
def test_bad_requests_get_an_error_and_the_server_carries_on(raw, status):
    async def client(port):
        first = await exchange(port, raw)
        second = await exchange(port, b"GET /api/state HTTP/1.1\r\n\r\n")      # still alive
        return first, second
    ((first, second), _, _) = run_against_server(client)
    assert split(first)[0] == status and split(second)[0] == 200


def test_too_many_headers_are_refused():
    headers = "".join(f"X-{i}: v\r\n" for i in range(webapp.MAX_HEADERS + 5))
    async def client(port):
        return await exchange(port, f"GET /api/state HTTP/1.1\r\n{headers}\r\n".encode())
    (response, _, _) = run_against_server(client)
    assert split(response)[0] == 400


def test_a_client_that_goes_quiet_does_not_hold_the_server(monkeypatch):
    monkeypatch.setattr(webapp, "READ_TIMEOUT_S", 0.3)

    async def client(port):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"GET /api/state HTTP/1.1\r\nHost: x\r\n")        # never finishes the request
        await writer.drain()
        other = await exchange(port, b"GET /api/state HTTP/1.1\r\n\r\n")    # a second client is served meanwhile
        closed = await asyncio.wait_for(reader.read(), 3)                    # and the stalled one is dropped
        writer.close()
        return other, closed
    ((other, closed), _, _) = run_against_server(client)
    assert split(other)[0] == 200 and closed == b""


def test_a_missing_dashboard_file_is_a_404():
    async def go():
        app = webapp.App(Controller(Registry()), FakeHardware(), index_path="does/not/exist.html")
        server = await asyncio.start_server(lambda r, w: webapp.serve(app, r, w), "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        response = await exchange(port, b"GET / HTTP/1.1\r\n\r\n")
        server.close()
        return response
    assert split(asyncio.run(go()))[0] == 404
