import json

import pytest

import access
from access import Controller, Registry, clean_name, decide, normalise_uid


@pytest.mark.parametrize("text,expected", [
    ("0a:1b:2c:3d", "0A:1B:2C:3D"), ("  A1:B2:C3:D4 ", "A1:B2:C3:D4"),
    ("A1:B2:C3", None), ("A1:B2:C3:D4:E5", None), ("A1B2C3D4", None),
    ("G1:B2:C3:D4", None), ("A:B2:C3:D4", None), ("", None), (None, None), (1234, None),
])
def test_normalise_uid(text, expected):
    assert normalise_uid(text) == expected


def test_clean_name_strips_control_characters_and_limits_length():
    assert clean_name("  Front door \x07\n") == "Front door"
    assert clean_name("x" * 100) == "x" * access.MAX_NAME
    assert clean_name("   ") is None and clean_name("\x00\x01") is None and clean_name(None) is None


def test_registry_adds_updates_and_removes():
    r = Registry()
    assert r.set("a1:b2:c3:d4", "Ada", "whitelist") == "A1:B2:C3:D4"
    r.set("A1:B2:C3:D4", None, "blacklist")                      # status changes, the name stays
    assert r.get("A1:B2:C3:D4") == {"name": "Ada", "status": "blacklist"}
    r.set("A1:B2:C3:D4", "Ada L", "whitelist")
    assert r.get("A1:B2:C3:D4")["name"] == "Ada L"
    assert r.remove("a1:b2:c3:d4") is True and r.remove("A1:B2:C3:D4") is False
    assert len(r) == 0


def test_a_card_without_a_name_is_shown_by_its_uid():
    r = Registry()
    r.set("A1:B2:C3:D4", None, "whitelist")
    assert r.get("A1:B2:C3:D4")["name"] == "A1:B2:C3:D4"


@pytest.mark.parametrize("uid,status", [("nope", "whitelist"), ("A1:B2:C3:D4", "admin"), (None, "whitelist")])
def test_registry_rejects_bad_input(uid, status):
    with pytest.raises(ValueError):
        Registry().set(uid, "x", status)


def test_registry_has_a_size_limit():
    r = Registry()
    for i in range(access.MAX_CARDS):
        r.set("00:00:00:{:02X}".format(i), "c", "whitelist")
    with pytest.raises(ValueError):
        r.set("FF:FF:FF:FF", "one too many", "whitelist")
    r.set("00:00:00:01", "renamed", "blacklist")                  # existing cards can still change


def test_registry_survives_a_power_cycle(tmp_path):
    path = str(tmp_path / "cards.json")
    first = Registry(path)
    first.set("A1:B2:C3:D4", "Ada", "whitelist")
    first.set("01:02:03:04", "Bob", "blacklist")
    first.remove("01:02:03:04")
    first.set("0A:0B:0C:0D", "Cy", "blacklist")
    second = Registry(path)
    second.load()
    assert second.cards == first.cards and len(second) == 2
    assert not (tmp_path / "cards.json.tmp").exists()


def test_a_missing_or_damaged_file_gives_the_defaults(tmp_path):
    path = tmp_path / "cards.json"
    r = Registry(str(path))
    r.load()
    assert r.cards == {}
    path.write_text("{not json")
    r.load(defaults={"A1:B2:C3:D4": {"name": "d", "status": "whitelist"}})
    assert list(r.cards) == ["A1:B2:C3:D4"]
    path.write_text("[1, 2]")
    r.load()
    assert r.cards == {}


def test_invalid_entries_in_the_file_are_dropped(tmp_path):
    path = tmp_path / "cards.json"
    path.write_text(json.dumps({
        "A1:B2:C3:D4": {"name": "ok", "status": "whitelist"},
        "bad uid": {"name": "x", "status": "whitelist"},
        "01:02:03:04": {"name": "x", "status": "root"},
        "05:06:07:08": {"status": "whitelist"},
    }))
    r = Registry(str(path))
    r.load()
    assert list(r.cards) == ["A1:B2:C3:D4"]


def test_decisions():
    r = Registry()
    r.set("A1:B2:C3:D4", "Ada", "whitelist")
    r.set("01:02:03:04", "Eve", "blacklist")
    assert decide(r, "A1:B2:C3:D4") == ("Ada", "whitelist", "granted")
    assert decide(r, "01:02:03:04") == ("Eve", "blacklist", "denied")
    assert decide(r, "FF:FF:FF:FF") == ("Unknown Card", "unknown", "denied")


def test_the_same_card_twice_in_two_seconds_is_one_tap():
    c = Controller(Registry())
    assert c.tap("A1:B2:C3:D4", 1000, "t1") is not None
    assert c.tap("A1:B2:C3:D4", 2999, "t2") is None
    assert c.tap("A1:B2:C3:D4", 3000, "t3") is not None          # exactly 2 s later counts
    assert len(c.log) == 2


def test_a_different_card_is_never_debounced():
    c = Controller(Registry())
    c.tap("A1:B2:C3:D4", 1000, "t1")
    assert c.tap("01:02:03:04", 1100, "t2") is not None


def test_the_log_keeps_the_newest_fifty_first():
    c = Controller(Registry())
    for i in range(60):
        c.tap("00:00:00:{:02X}".format(i), i * 10_000, "t{}".format(i))
    assert len(c.log) == access.MAX_LOG
    assert c.log[0]["time"] == "t59" and c.log[-1]["time"] == "t10"
    assert c.last_card == "00:00:00:3B"


def test_log_entries_and_clear():
    r = Registry()
    r.set("A1:B2:C3:D4", "Ada", "whitelist")
    c = Controller(r)
    entry = c.tap("A1:B2:C3:D4", 0, "2026-01-01 10:00:00")
    assert entry == {"uid": "A1:B2:C3:D4", "name": "Ada", "status": "whitelist",
                     "action": "granted", "time": "2026-01-01 10:00:00"}
    assert (c.last_card, c.last_action) == ("A1:B2:C3:D4", "granted")
    c.clear_log()
    assert (c.log, c.last_card, c.last_action) == ([], None, "idle")
