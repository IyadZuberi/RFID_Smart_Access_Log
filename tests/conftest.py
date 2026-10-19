import sys
import time
import types

import fakes

# hardware.py imports `machine`, which only exists on the Pico
machine = types.ModuleType("machine")
machine.Pin = fakes.FakePin
machine.PWM = fakes.FakePWM
sys.modules.setdefault("machine", machine)

# MicroPython's time module has sleep_ms and sleep_us; the driver's waits are not needed on a PC
time.sleep_ms = lambda ms: None
time.sleep_us = lambda us: None
