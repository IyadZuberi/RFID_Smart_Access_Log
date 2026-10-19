"""The outputs of the lock: a green LED, a red LED and a passive buzzer.

Everything that takes time (tones, flashes) waits with `await`, so the card reader and the web
server keep running while the lock signals.
"""
from machine import PWM, Pin

from compat import sleep_ms

GREEN_PIN = 18
RED_PIN = 15
BUZZER_PIN = 17

# Each tone is a list of (frequency in Hz, duration in ms, pause after in ms, duty cycle out of 65535)
TONES = {
    "granted": [(1000, 120, 60, 32767), (1600, 120, 60, 32767)],     # rising pair
    "denied": [(600, 180, 0, 40000), (400, 180, 0, 40000), (300, 180, 0, 40000)],   # falling alarm
    "unknown": [(800, 200, 0, 32767)],
    "beep": [(1200, 150, 0, 32767)],
}


class Hardware:
    def __init__(self):
        self.green = Pin(GREEN_PIN, Pin.OUT)
        self.red = Pin(RED_PIN, Pin.OUT)
        self.buzzer = PWM(Pin(BUZZER_PIN))
        self.buzzer.duty_u16(0)
        self.heartbeat = Pin("LED", Pin.OUT)       # the Pico W's on-board LED
        self.busy = False                          # a signal sequence is running

    # -- LEDs ------------------------------------------------------------------------------

    def set_led(self, colour, on):
        """colour is 'green', 'red' or 'all'."""
        if colour in ("green", "all"):
            self.green.value(1 if on else 0)
        if colour in ("red", "all"):
            self.red.value(1 if on else 0)

    def led_state(self):
        return bool(self.green.value()), bool(self.red.value())

    # -- Buzzer ----------------------------------------------------------------------------

    async def play(self, name):
        for freq, duration, pause, duty in TONES.get(name, TONES["beep"]):
            self.buzzer.freq(freq)
            self.buzzer.duty_u16(duty)
            await sleep_ms(duration)
            self.buzzer.duty_u16(0)
            if pause:
                await sleep_ms(pause)

    # -- What the door shows for each kind of tap ----------------------------------------

    async def signal(self, status):
        """status is 'whitelist' (granted), 'blacklist' or 'unknown'."""
        if self.busy:
            return
        self.busy = True
        try:
            if status == "whitelist":
                self.set_led("red", False)
                self.set_led("green", True)
                await self.play("granted")
                await sleep_ms(800)
                self.set_led("green", False)
            elif status == "unknown":
                self.set_led("green", False)
                self.set_led("red", True)
                await self.play("unknown")
                await sleep_ms(600)
                self.set_led("red", False)
            else:                                   # blacklist: three red flashes then the alarm
                self.set_led("green", False)
                for _ in range(3):
                    self.set_led("red", True)
                    await sleep_ms(120)
                    self.set_led("red", False)
                    await sleep_ms(120)
                await self.play("denied")
        finally:
            self.busy = False

    def beat(self):
        self.heartbeat.toggle()
