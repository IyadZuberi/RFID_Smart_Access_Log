"""Driver for the NXP MFRC522 / RC522 RFID reader over SPI, written from the MFRC522 datasheet.

It does the two things an access log needs: notice a card in the field (REQA) and read its
4-byte UID (anticollision). It has been used with a clone chip whose version register reads 0x18;
such chips want SPI at 500 kHz or less.
"""
import time

# Registers (datasheet section 9)
COMMAND_REG = 0x01
COM_IEN_REG = 0x02
COM_IRQ_REG = 0x04
ERROR_REG = 0x06
FIFO_DATA_REG = 0x09
FIFO_LEVEL_REG = 0x0A
CONTROL_REG = 0x0C
BIT_FRAMING_REG = 0x0D
MODE_REG = 0x11
TX_CONTROL_REG = 0x14
TX_ASK_REG = 0x15
T_MODE_REG = 0x2A
T_PRESCALER_REG = 0x2B
T_RELOAD_H_REG = 0x2C
T_RELOAD_L_REG = 0x2D
VERSION_REG = 0x37

# Commands
CMD_IDLE = 0x00
CMD_TRANSCEIVE = 0x0C
CMD_SOFT_RESET = 0x0F

# ComIrqReg bits
IRQ_TIMER = 0x01
IRQ_IDLE = 0x10
IRQ_RX = 0x20

# ErrorReg bits that make a reply unusable: protocol, parity, collision, buffer overflow
ERROR_MASK = 0x1B

# ISO 14443A commands
PICC_REQIDL = 0x26      # REQA: cards that are idle
PICC_REQALL = 0x52      # WUPA: all cards
PICC_ANTICOLL_CL1 = 0x93

POLL_LIMIT = 2000       # x 10 microseconds = 20 ms to wait for a reply


class MFRC522:
    OK = 0
    NOTAGERR = 1
    ERR = 2

    REQIDL = PICC_REQIDL
    REQALL = PICC_REQALL

    def __init__(self, spi, cs, rst):
        self.spi = spi
        self.cs = cs
        self.rst = rst
        self.cs.value(1)
        self.rst.value(0)           # hardware reset
        time.sleep_ms(10)
        self.rst.value(1)
        time.sleep_ms(50)
        self._write(COMMAND_REG, CMD_SOFT_RESET)
        time.sleep_ms(50)
        self._init()

    # -- SPI register access: address byte is (reg << 1), bit 7 set to read ------------------

    def _write(self, reg, value):
        self.cs.value(0)
        self.spi.write(bytes([(reg << 1) & 0x7E, value]))
        self.cs.value(1)

    def _read(self, reg):
        self.cs.value(0)
        self.spi.write(bytes([(reg << 1) | 0x80]))
        value = self.spi.read(1)[0]
        self.cs.value(1)
        return value

    def _set_bits(self, reg, mask):
        self._write(reg, self._read(reg) | mask)

    def _clear_bits(self, reg, mask):
        self._write(reg, self._read(reg) & ~mask & 0xFF)

    def _init(self):
        self._write(T_MODE_REG, 0x8D)        # timer starts automatically after transmission
        self._write(T_PRESCALER_REG, 0x3E)
        self._write(T_RELOAD_L_REG, 30)
        self._write(T_RELOAD_H_REG, 0)
        self._write(TX_ASK_REG, 0x40)        # 100 % ASK modulation
        self._write(MODE_REG, 0x3D)          # CRC preset 0x6363
        self._set_bits(TX_CONTROL_REG, 0x03)  # antenna drivers Tx1 and Tx2 on

    def version(self):
        """Chip version register: 0x91 or 0x92 on genuine NXP parts, 0x18 on many clones."""
        return self._read(VERSION_REG)

    # -- Talking to a card ---------------------------------------------------------------

    def _transceive(self, data):
        """Sends `data` to the card and returns (status, reply bytes, reply length in bits)."""
        irq_enable = 0x77
        self._write(COM_IEN_REG, irq_enable | 0x80)
        self._clear_bits(COM_IRQ_REG, 0x80)          # clear all interrupt flags
        self._set_bits(FIFO_LEVEL_REG, 0x80)         # flush the FIFO
        self._write(COMMAND_REG, CMD_IDLE)
        for byte in data:
            self._write(FIFO_DATA_REG, byte)
        self._write(COMMAND_REG, CMD_TRANSCEIVE)
        self._set_bits(BIT_FRAMING_REG, 0x80)        # StartSend

        irq = 0
        remaining = POLL_LIMIT
        while remaining:
            irq = self._read(COM_IRQ_REG)
            if irq & (IRQ_TIMER | IRQ_RX | IRQ_IDLE):
                break
            remaining -= 1
            time.sleep_us(10)
        self._clear_bits(BIT_FRAMING_REG, 0x80)

        if not remaining:
            return self.ERR, [], 0
        if self._read(ERROR_REG) & ERROR_MASK:
            return self.ERR, [], 0
        if irq & irq_enable & IRQ_TIMER:
            return self.NOTAGERR, [], 0               # nothing answered

        count = self._read(FIFO_LEVEL_REG)
        last_bits = self._read(CONTROL_REG) & 0x07
        bits = (count - 1) * 8 + last_bits if last_bits else count * 8
        reply = [self._read(FIFO_DATA_REG) for _ in range(max(1, min(count, 16)))]
        return self.OK, reply, bits

    def request(self, mode=PICC_REQIDL):
        """Is a card in the field? Returns (status, bits); OK means a card answered."""
        self._write(BIT_FRAMING_REG, 0x07)            # REQA is a 7-bit frame
        status, _, bits = self._transceive([mode])
        if status != self.OK or bits != 0x10:         # the answer (ATQA) is 16 bits
            status = self.ERR if status == self.OK else status
        return status, bits

    def anticoll(self):
        """Reads the UID of the card in the field. Returns (status, [uid0..uid3, bcc])."""
        self._write(BIT_FRAMING_REG, 0x00)
        status, reply, _ = self._transceive([PICC_ANTICOLL_CL1, 0x20])
        if status == self.OK:
            if len(reply) != 5:
                return self.ERR, reply
            check = 0
            for byte in reply[:4]:
                check ^= byte
            if check != reply[4]:                     # the last byte is the XOR of the four
                return self.ERR, reply
        return status, reply

    @staticmethod
    def uid_to_string(uid):
        return ":".join("{:02X}".format(b) for b in uid[:4])
