import asyncio

import compat
import hardware as hw_module


def make(monkeypatch):
    async def instant(ms):
        pass
    monkeypatch.setattr(hw_module, "sleep_ms", instant)       # do not really wait during the tests
    return hw_module.Hardware()


def trace_leds(hw):
    """Wraps set_led so every change is recorded."""
    seen = []
    original = hw.set_led

    def record(colour, on):
        seen.append((colour, on))
        original(colour, on)
    hw.set_led = record
    return seen


def test_whitelist_signal_lights_green_and_plays_the_rising_pair(monkeypatch):
    hw = make(monkeypatch)
    seen = trace_leds(hw)
    asyncio.run(hw.signal("whitelist"))
    assert seen == [("red", False), ("green", True), ("green", False)]
    tones = [f for f, d in hw.buzzer.history if d]
    assert tones == [1000, 1600]
    assert hw.buzzer.duty == 0 and hw.led_state() == (False, False)


def test_unknown_card_flashes_red_once_with_a_single_beep(monkeypatch):
    hw = make(monkeypatch)
    seen = trace_leds(hw)
    asyncio.run(hw.signal("unknown"))
    assert seen == [("green", False), ("red", True), ("red", False)]
    assert [f for f, d in hw.buzzer.history if d] == [800]


def test_blacklisted_card_flashes_red_three_times_then_sounds_the_alarm(monkeypatch):
    hw = make(monkeypatch)
    seen = trace_leds(hw)
    asyncio.run(hw.signal("blacklist"))
    assert seen.count(("red", True)) == 3 and seen.count(("red", False)) == 3
    assert [f for f, d in hw.buzzer.history if d] == [600, 400, 300]
    assert hw.buzzer.duty == 0


def test_a_second_signal_is_ignored_while_one_is_running(monkeypatch):
    hw = make(monkeypatch)

    async def go():
        hw.busy = True
        await hw.signal("whitelist")
    asyncio.run(go())
    assert hw.buzzer.history == [(0, 0)]                      # only the silence set at start-up
    assert hw.led_state() == (False, False)


def test_busy_is_released_even_if_the_signal_fails(monkeypatch):
    hw = make(monkeypatch)

    async def broken(ms):
        raise RuntimeError("boom")
    monkeypatch.setattr(hw_module, "sleep_ms", broken)
    try:
        asyncio.run(hw.signal("whitelist"))
    except RuntimeError:
        pass
    assert hw.busy is False


def test_manual_leds_and_tones(monkeypatch):
    hw = make(monkeypatch)
    hw.set_led("all", True)
    assert hw.led_state() == (True, True)
    hw.set_led("red", False)
    assert hw.led_state() == (True, False)
    asyncio.run(hw.play("beep"))
    assert [f for f, d in hw.buzzer.history if d] == [1200]
    asyncio.run(hw.play("something else"))                    # unknown names fall back to the beep
    assert [f for f, d in hw.buzzer.history if d] == [1200, 1200]


def test_compat_sleep_does_not_block_other_tasks():
    order = []

    async def a():
        await compat.sleep_ms(30)
        order.append("slow")

    async def b():
        order.append("fast")

    async def go():
        await asyncio.gather(a(), b())
    asyncio.run(go())
    assert order == ["fast", "slow"]


def test_two_taps_at_once_do_not_play_over_each_other(monkeypatch):
    hw = make(monkeypatch)

    async def yielding(ms):
        await asyncio.sleep(0)                                  # lets the other task run, like a real wait
    monkeypatch.setattr(hw_module, "sleep_ms", yielding)

    async def go():
        await asyncio.gather(hw.signal("whitelist"), hw.signal("blacklist"))
    asyncio.run(go())
    assert [f for f, d in hw.buzzer.history if d] == [1000, 1600]       # only the first signal played
