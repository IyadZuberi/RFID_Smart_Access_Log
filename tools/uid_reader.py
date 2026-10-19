"""Prints the UID of every card held to the reader, ready to register in the dashboard.

Runs on the Pico, with mfrc522.py already copied to it:

    mpremote connect auto cp firmware/mfrc522.py :
    mpremote connect auto run tools/uid_reader.py

Also a quick wiring check: it prints the chip's version register first. A genuine NXP chip
reports 0x91 or 0x92, many clones report 0x18, and 0x00 or 0xFF means the SPI wiring is wrong.
"""
import time

from machine import Pin, SPI

from mfrc522 import MFRC522

spi = SPI(0, baudrate=500_000, polarity=0, phase=0, sck=Pin(6), mosi=Pin(7), miso=Pin(4))
reader = MFRC522(spi, Pin(5, Pin.OUT), Pin(0, Pin.OUT))

print("RC522 version register:", hex(reader.version()))
print("Hold a card to the reader (Ctrl+C to stop)")

last = None
while True:
    status, _ = reader.request(reader.REQIDL)
    if status == reader.OK:
        status, raw = reader.anticoll()
        if status == reader.OK:
            uid = reader.uid_to_string(raw)
            if uid != last:
                print("Card:", uid)
                last = uid
    else:
        last = None                 # the card has gone; the same card can be read again
    time.sleep_ms(200)
