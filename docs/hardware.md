# Hardware notes

## Parts
| Part | Notes |
|---|---|
| Raspberry Pi Pico WH | RP2040, dual-core Cortex-M0+ at 133 MHz, 264 kB RAM, CYW43439 Wi-Fi, headers soldered |
| RC522 module | 13.56 MHz, ISO/IEC 14443A (MIFARE Classic and NTAG cards and fobs), SPI, **3.3 V only** |
| Green and red LEDs, 5 mm | forward voltage about 2.0 V |
| 2 x 220 Ω resistors | one in series with each LED |
| Passive buzzer | needs a PWM signal to make a sound; an active buzzer would have its own oscillator |
| Breadboard, jumper wires | |

## Connections
![The assembled circuit](images/board_build.jpg)

| From | To |
|---|---|
| RC522 SDA (chip select) | GP5 |
| RC522 SCK | GP6 |
| RC522 MOSI | GP7 |
| RC522 MISO | GP4 |
| RC522 RST | GP0 |
| RC522 3.3 V | 3V3 OUT (pin 36) |
| RC522 GND | GND |
| GP18 | 220 Ω, green LED, GND |
| GP15 | 220 Ω, red LED, GND |
| GP17 | buzzer +, buzzer − to GND |

The RC522 uses SPI0, whose pins are fixed in MicroPython. The 3.3 V supply is a hard limit: the module is damaged by 5 V.

## Choices
- **LED resistors.** The smallest safe value for 10 mA is (3.3 − 2.0) / 0.010 = 130 Ω. 220 Ω gives (3.3 − 2.0) / 220 = 5.9 mA: bright enough and well under the 16 mA a Pico pin can drive, so no driver transistor is needed.
- **PWM for the buzzer.** The tone is made by the PWM hardware, so the CPU is free. Toggling a pin in a loop to make a tone froze the console during development.
- **SPI at 500 kHz.** Many RC522 modules are clones whose version register reads 0x18 (genuine NXP chips read 0x91 or 0x92), and clones are best run at 500 kHz rather than the usual 1 MHz. The build used 500 kHz and read its cards reliably.
- **A phone hotspot or home router, not campus Wi-Fi.** Client isolation on a campus network stops one device reaching another, so the phone could not reach the Pico's web server. The Pico is only reachable from devices on the same local network.

## Adding a real lock
Nothing here switches a door. To drive an electric strike, add a relay module (or a transistor with a flyback diode) on a spare GPIO, powered from its own supply, and switch it in `Hardware.signal()` where the green LED goes on.
