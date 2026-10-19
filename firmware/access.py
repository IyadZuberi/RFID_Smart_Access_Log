"""Who may come in: the card registry, the access decision, the tap log and the debounce.

No hardware is used here, so this file runs on the Pico and on a PC (where it is tested).
"""
import os

from compat import json, ticks_diff

WHITELIST = "whitelist"
BLACKLIST = "blacklist"
UNKNOWN = "unknown"
GRANTED = "granted"
DENIED = "denied"

MAX_LOG = 50        # tap events kept in memory
MAX_CARDS = 50      # registered cards (a Pico has 264 kB of RAM)
MAX_NAME = 24
DEBOUNCE_MS = 2000  # the same card within this time counts as one tap

_HEX = "0123456789ABCDEF"


def normalise_uid(text):
    """'0a:1b:2c:3d' -> '0A:1B:2C:3D'. Returns None unless it is four hex bytes."""
    if not isinstance(text, str):
        return None
    uid = text.strip().upper()
    parts = uid.split(":")
    if len(parts) != 4:
        return None
    for part in parts:
        if len(part) != 2 or part[0] not in _HEX or part[1] not in _HEX:
            return None
    return uid


def clean_name(text):
    """A name safe to show and store: printable characters only, at most MAX_NAME long."""
    if not isinstance(text, str):
        return None
    name = "".join(c for c in text if " " <= c <= "~").strip()[:MAX_NAME].strip()
    return name or None


class Registry:
    """The cards the system knows, each marked whitelist (allowed) or blacklist (blocked)."""

    def __init__(self, path=None):
        self.path = path
        self.cards = {}

    def get(self, uid):
        return self.cards.get(uid)

    def __len__(self):
        return len(self.cards)

    def items(self):
        return sorted(self.cards.items())

    def set(self, uid, name, status):
        """Adds a card or changes one. Raises ValueError with a message for bad input."""
        uid = normalise_uid(uid)
        if uid is None:
            raise ValueError("UID must be four hex bytes, for example A1:B2:C3:D4")
        if status not in (WHITELIST, BLACKLIST):
            raise ValueError("status must be whitelist or blacklist")
        existing = self.cards.get(uid)
        name = clean_name(name) if name is not None else None
        if existing is None:
            if len(self.cards) >= MAX_CARDS:
                raise ValueError("the registry is full")
            self.cards[uid] = {"name": name or uid, "status": status}
        else:
            existing["status"] = status
            if name:
                existing["name"] = name
        self.save()
        return uid

    def remove(self, uid):
        uid = normalise_uid(uid)
        found = uid in self.cards
        if found:
            del self.cards[uid]
            self.save()
        return found

    # -- persistence: the registry survives a power cycle --------------------------------

    def save(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            f.write(json.dumps(self.cards))
        replace = getattr(os, "replace", None)
        if replace:                     # CPython: atomic
            replace(tmp, self.path)
        else:                           # MicroPython
            try:
                os.remove(self.path)
            except OSError:
                pass
            os.rename(tmp, self.path)

    def load(self, defaults=None):
        """Reads the saved registry. Falls back to `defaults` if there is no usable file."""
        try:
            with open(self.path) as f:
                data = json.loads(f.read())
            cards = {}
            for uid, info in data.items():
                uid = normalise_uid(uid)
                name = clean_name(info.get("name"))
                if uid and name and info.get("status") in (WHITELIST, BLACKLIST):
                    cards[uid] = {"name": name, "status": info["status"]}
            self.cards = cards
        except (OSError, ValueError, AttributeError, TypeError, KeyError):
            self.cards = dict(defaults or {})


def decide(registry, uid):
    """(name, status, action) for a tapped card."""
    card = registry.get(uid)
    if card is None:
        return "Unknown Card", UNKNOWN, DENIED
    if card["status"] == WHITELIST:
        return card["name"], WHITELIST, GRANTED
    return card["name"], BLACKLIST, DENIED


class Controller:
    """Decides every tap, keeps the log and remembers the last card."""

    def __init__(self, registry, debounce_ms=DEBOUNCE_MS):
        self.registry = registry
        self.debounce_ms = debounce_ms
        self.log = []                   # newest first
        self.last_card = None
        self.last_action = "idle"
        self._last_uid = None
        self._last_time = 0

    def tap(self, uid, now_ms, when):
        """Handles a card read. Returns the log entry, or None if it was a repeat of the last tap."""
        if uid == self._last_uid and ticks_diff(now_ms, self._last_time) < self.debounce_ms:
            return None
        self._last_uid = uid
        self._last_time = now_ms
        name, status, action = decide(self.registry, uid)
        entry = {"uid": uid, "name": name, "status": status, "action": action, "time": when}
        self.log.insert(0, entry)
        del self.log[MAX_LOG:]
        self.last_card = uid
        self.last_action = action
        return entry

    def clear_log(self):
        self.log = []
        self.last_card = None
        self.last_action = "idle"
