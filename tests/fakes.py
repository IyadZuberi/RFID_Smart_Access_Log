"""Stand-ins for the Pico's hardware, so the firmware logic can be tested on a PC."""


class FakePin:
    OUT = 1

    def __init__(self, pin, mode=None):
        self.pin = pin
        self.level = 0

    def value(self, v=None):
        if v is None:
            return self.level
        self.level = 1 if v else 0

    def toggle(self):
        self.level ^= 1


class FakePWM:
    def __init__(self, pin):
        self.pin = pin
        self.frequency = 0
        self.duty = 0
        self.history = []          # (frequency, duty) every time the duty cycle is set

    def freq(self, f):
        self.frequency = f

    def duty_u16(self, d):
        self.duty = d
        self.history.append((self.frequency, d))


class FakeChip:
    """Behaves like an MFRC522 on the SPI bus, with or without a card in the field."""

    def __init__(self, uid=None, version=0x18, bad_checksum=False, error=0):
        self.uid = uid                       # list of 4 bytes, or None for no card
        self.bad_checksum = bad_checksum
        self.error = error
        self.regs = [0] * 64
        self.regs[0x37] = version
        self.fifo = []
        self.pending = None
        self.writes = []                     # (address byte, value) as sent over SPI

    def write(self, data):
        data = bytes(data)
        if len(data) == 1:                   # an address byte alone: the next read() returns that register
            self.pending = (data[0] >> 1) & 0x3F
            assert data[0] & 0x80, "a lone address byte must be a read"
            return
        assert not data[0] & 0x81, "write addresses have bit 7 and bit 0 clear"
        self.writes.append((data[0], data[1]))
        self._write_reg((data[0] >> 1) & 0x3F, data[1])

    def read(self, n):
        return bytes([self._read_reg(self.pending)] * n)

    def _write_reg(self, reg, value):
        if reg == 0x09:
            self.fifo.append(value)
        elif reg == 0x0A and value & 0x80:
            self.fifo = []
        elif reg == 0x04:                    # ComIrqReg: bit 7 says whether the other bits are set or cleared
            if value & 0x80:
                self.regs[0x04] |= value & 0x7F
            else:
                self.regs[0x04] &= ~value & 0x7F
        elif reg == 0x01 and value == 0x0C:
            self._transceive()
        else:
            self.regs[reg] = value

    def _read_reg(self, reg):
        if reg == 0x09:
            return self.fifo.pop(0) if self.fifo else 0
        if reg == 0x0A:
            return len(self.fifo)
        return self.regs[reg]

    def _transceive(self):
        sent, self.fifo = self.fifo, []
        self.regs[0x06] = self.error
        self.regs[0x0C] = 0
        if self.uid is None or (sent not in ([0x26], [0x52], [0x93, 0x20])):
            self.regs[0x04] = 0x01           # timer ran out: nothing answered
        elif sent[0] in (0x26, 0x52):
            self.fifo = [0x04, 0x00]         # ATQA
            self.regs[0x04] = 0x20
        else:
            check = self.uid[0] ^ self.uid[1] ^ self.uid[2] ^ self.uid[3]
            self.fifo = list(self.uid) + [check ^ 0xFF if self.bad_checksum else check]
            self.regs[0x04] = 0x20


class FakeHardware:
    """Same interface as hardware.Hardware, recording what it was asked to do."""

    def __init__(self):
        self.green = False
        self.red = False
        self.played = []
        self.signals = []

    def set_led(self, colour, on):
        if colour in ("green", "all"):
            self.green = on
        if colour in ("red", "all"):
            self.red = on

    def led_state(self):
        return self.green, self.red

    async def play(self, name):
        self.played.append(name)

    async def signal(self, status):
        self.signals.append(status)
