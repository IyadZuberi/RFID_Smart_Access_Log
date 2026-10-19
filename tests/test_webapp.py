import json

import pytest

from access import Controller, Registry
from fakes import FakeHardware
from webapp import App


JSON_HEADERS = {"content-type": "application/json"}


def make(token=None, index_path="firmware/www/index.html"):
    registry = Registry()
    registry.set("A1:B2:C3:D4", "Ada", "whitelist")
    controller = Controller(registry)
    hardware = FakeHardware()
    app = App(controller, hardware, token=token, index_path=index_path, clock=lambda: "2026-01-01 10:00:00",
              uptime=lambda: "00:01:02", network=lambda: "192.168.0.50")
    spawned = []
    app.spawn = spawned.append                     # the real one needs a running event loop
    return app, controller, hardware, spawned


def call(app, method, path, body=None, headers=None):
    raw = json.dumps(body) if body is not None else ""
    headers = dict(headers or {})
    if method == "POST":
        headers.setdefault("content-type", "application/json")
    status, ctype, payload = app.handle(method, path, headers, raw)
    return status, ctype, (json.loads(payload) if ctype == "application/json" else payload)


def test_dashboard_is_the_static_file():
    app, *_ = make()
    assert app.handle("GET", "/", {}, b"") == (200, "text/html", ("file", "firmware/www/index.html"))
    assert app.handle("GET", "/index.html?x=1", {}, b"")[0] == 200


def test_state_reports_everything_the_dashboard_shows():
    app, controller, hardware, _ = make()
    controller.tap("A1:B2:C3:D4", 0, "2026-01-01 09:59:00")
    hardware.set_led("green", True)
    status, _, s = call(app, "GET", "/api/state")
    assert status == 200 and s["ok"] is True
    assert (s["ip"], s["uptime"], s["time"]) == ("192.168.0.50", "00:01:02", "2026-01-01 10:00:00")
    assert (s["last_card"], s["last_action"], s["log_count"], s["cards_count"]) == ("A1:B2:C3:D4", "granted", 1, 1)
    assert (s["led_green"], s["led_red"]) == (True, False)
    assert s["cards"] == [{"uid": "A1:B2:C3:D4", "name": "Ada", "status": "whitelist"}]
    assert s["log"][0]["action"] == "granted" and s["time_synced"] is True


def test_led_control():
    app, _, hardware, _ = make()
    assert call(app, "POST", "/api/led", {"colour": "green", "action": "on"})[0] == 200
    assert hardware.led_state() == (True, False)
    call(app, "POST", "/api/led", {"colour": "red", "action": "on"})
    call(app, "POST", "/api/led", {"colour": "all", "action": "off"})
    assert hardware.led_state() == (False, False)


@pytest.mark.parametrize("body", [{"colour": "blue", "action": "on"}, {"colour": "red", "action": "blink"}])
def test_bad_led_requests_are_refused(body):
    app, _, hardware, _ = make()
    assert call(app, "POST", "/api/led", body)[0] == 400
    assert hardware.led_state() == (False, False)


def test_buzzer_is_started_without_waiting_for_it():
    app, _, hardware, spawned = make()
    assert call(app, "POST", "/api/buzz", {"mode": "denied"})[0] == 200
    assert len(spawned) == 1
    spawned[0].close()                              # the tone is a coroutine; nothing has played yet
    assert call(app, "POST", "/api/buzz", {"mode": "siren"})[0] == 400


def test_register_change_and_remove_a_card():
    app, controller, *_ = make()
    status, _, body = call(app, "POST", "/api/card", {"uid": "0a:1b:2c:3d", "name": "Key", "status": "blacklist"})
    assert status == 200 and body["uid"] == "0A:1B:2C:3D"
    assert controller.registry.get("0A:1B:2C:3D") == {"name": "Key", "status": "blacklist"}
    assert call(app, "POST", "/api/card", {"uid": "0A:1B:2C:3D", "status": "whitelist"})[0] == 200
    assert controller.registry.get("0A:1B:2C:3D")["status"] == "whitelist"
    assert call(app, "POST", "/api/card/remove", {"uid": "0A:1B:2C:3D"})[0] == 200
    assert call(app, "POST", "/api/card/remove", {"uid": "0A:1B:2C:3D"})[0] == 404


@pytest.mark.parametrize("body", [{"uid": "zzz", "name": "x"}, {"name": "x"}, {"uid": "A1:B2:C3:D4", "status": "root"}])
def test_bad_card_requests_are_refused(body):
    app, controller, *_ = make()
    status, _, reply = call(app, "POST", "/api/card", body)
    assert status == 400 and reply["ok"] is False and reply["error"]
    assert len(controller.registry) == 1


def test_a_name_with_markup_is_stored_as_text_and_returned_as_json():
    app, *_ = make()
    call(app, "POST", "/api/card", {"uid": "01:02:03:04", "name": "<img src=x onerror=alert(1)>", "status": "whitelist"})
    cards = call(app, "GET", "/api/state")[2]["cards"]
    assert any(c["name"] == "<img src=x onerror=alert(1)>"[:24] for c in cards)      # kept, never rendered as HTML


def test_clear_log():
    app, controller, *_ = make()
    controller.tap("A1:B2:C3:D4", 0, "t")
    assert call(app, "POST", "/api/log/clear", {})[0] == 200
    assert controller.log == [] and controller.last_action == "idle"


def test_unknown_paths_and_wrong_methods():
    app, *_ = make()
    assert app.handle("GET", "/nothing", {}, b"")[0] == 404
    assert call(app, "GET", "/api/nothing")[0] == 404
    assert call(app, "GET", "/api/led")[0] == 405
    assert call(app, "POST", "/api/state", {})[0] == 405


def test_bad_json_is_a_400():
    app, *_ = make()
    assert app.handle("POST", "/api/led", JSON_HEADERS, "{not json")[0] == 400
    assert app.handle("POST", "/api/led", JSON_HEADERS, "[1, 2]")[0] == 400


def test_an_empty_post_body_is_treated_as_an_empty_object():
    app, *_ = make()
    assert app.handle("POST", "/api/log/clear", JSON_HEADERS, b"")[0] == 200


# -- the access token ---------------------------------------------------------------------------

def test_without_a_token_configured_the_api_is_open():
    app, *_ = make(token=None)
    assert call(app, "GET", "/api/state")[0] == 200


@pytest.mark.parametrize("headers", [{}, {"x-token": ""}, {"x-token": "wrong"}, {"x-token": "s3cret-extra"}, {"x-token": "s3cre"}])
def test_every_api_call_needs_the_token(headers):
    app, controller, hardware, _ = make(token="s3cret")
    for method, path in [("GET", "/api/state"), ("POST", "/api/led"), ("POST", "/api/card"),
                         ("POST", "/api/card/remove"), ("POST", "/api/log/clear"), ("POST", "/api/buzz")]:
        status, _, _ = call(app, method, path, {"colour": "green", "action": "on"}, headers)
        assert status == 401, path
    assert hardware.led_state() == (False, False) and len(controller.registry) == 1


def test_the_right_token_works_and_the_page_itself_stays_public():
    app, *_ = make(token="s3cret")
    assert call(app, "GET", "/api/state", headers={"x-token": "s3cret"})[0] == 200
    assert app.handle("GET", "/", {}, b"")[0] == 200
    assert app.handle("GET", "/api/unknown", {}, b"")[0] == 404     # no such route, so nothing to protect


# -- cross-site requests -------------------------------------------------------------------------

@pytest.mark.parametrize("ctype", ["", "text/plain", "application/x-www-form-urlencoded", "multipart/form-data"])
def test_posts_must_be_json(ctype):
    app, _, hardware, _ = make()
    headers = {"content-type": ctype} if ctype else {}
    status, _, reply = app.handle("POST", "/api/led", headers, '{"colour": "green", "action": "on"}')
    assert status == 415
    assert hardware.led_state() == (False, False)       # a "simple" cross-site form post cannot operate the lock


def test_json_content_type_may_carry_a_charset():
    app, _, hardware, _ = make()
    headers = {"content-type": "Application/JSON; charset=utf-8"}
    assert app.handle("POST", "/api/led", headers, '{"colour": "green", "action": "on"}')[0] == 200


def test_a_post_from_another_site_is_refused():
    app, _, hardware, _ = make()
    headers = {"content-type": "application/json", "host": "192.168.0.50", "origin": "http://evil.example"}
    assert app.handle("POST", "/api/led", headers, '{"colour": "green", "action": "on"}')[0] == 403
    assert hardware.led_state() == (False, False)


def test_a_post_from_the_dashboard_itself_is_allowed():
    app, *_ = make()
    headers = {"content-type": "application/json", "host": "192.168.0.50", "origin": "http://192.168.0.50"}
    assert app.handle("POST", "/api/led", headers, '{"colour": "green", "action": "on"}')[0] == 200


@pytest.mark.parametrize("token,ok", [
    (None, False), ("", False), ("short", False), ("elevenchars", False), ("twelve-chars", True),
    ("change-this-to-a-long-random-string", False), (123456789012, False), ("x" * 40, True),
])
def test_only_a_real_token_lets_the_firmware_start(token, ok):
    from webapp import token_is_strong
    assert token_is_strong(token) is ok
