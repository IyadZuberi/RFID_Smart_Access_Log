<h1 align="center">RFID Smart Access Log and Remote Lock</h1>

<p align="center">
  <b>An IoT access-control device on a Raspberry Pi Pico W: card reader, allow/block list, timestamped log and a phone dashboard, all running on the microcontroller.</b>
</p>

<p align="center">
  <a href="https://github.com/IyadZuberi/RFID_Smart_Access_Log/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/IyadZuberi/RFID_Smart_Access_Log/actions/workflows/tests.yml/badge.svg"></a>
  <img alt="MicroPython" src="https://img.shields.io/badge/MicroPython-Pico%20W-2B2728?logo=micropython&logoColor=white">
  <img alt="RC522" src="https://img.shields.io/badge/reader-RC522%20RFID-orange">
  <img alt="No cloud" src="https://img.shields.io/badge/cloud-none-success">
  <img alt="Licence MIT" src="https://img.shields.io/badge/licence-MIT-green">
</p>

<p align="center">
  <img src="docs/images/board_granted.jpg" width="700" alt="Allowed card: green LED lit">
</p>

---

## Table of contents
- [Overview](#overview)
- [Photos](#photos)
- [What it does](#what-it-does)
- [Architecture](#how-it-fits-together)
- [Hardware](#hardware)
- [Getting started](#getting-started)
- [Tests](#tests)
- [Security](#security)
- [Tech stack](#tech-stack)
- [Limits](#limits)
- [Roadmap](#roadmap)
- [Team](#team)
- [Licence](#licence)

---

## Overview

An IoT access-control device on a **Raspberry Pi Pico W** (MicroPython). An RC522 reader checks each card against an editable allow/block list, a green LED, a red LED and a buzzer show the result, every tap goes into a timestamped log, and a web dashboard served by the Pico lets you watch the log and control the lock from a phone on the same Wi-Fi network.

An individual Internet of Things project. The whole system runs on the microcontroller, with no cloud service and no web framework: SPI driver, HTTP server, JSON API and dashboard are all on the device.

## Photos

| Allowed card: green LED, rising tone | Blocked card: red LED, alarm tone |
|---|---|
| ![Allowed card](docs/images/board_granted.jpg) | ![Blocked card](docs/images/board_denied.jpg) |

## What it does
- **Reads cards** (13.56 MHz, ISO 14443A) over SPI and decides: *allowed*, *blocked* or *unknown*.
- **Signals** the decision: green LED and a rising two-tone beep for allowed; three red flashes and a falling alarm for blocked; one red flash and a single beep for an unknown card.
- **Logs** the last 50 taps with a time from NTP, a name and the result. The same card tapped twice within 2 seconds counts once.
- **Dashboard** on port 80 for any phone or laptop on the network: live log, card list, and remote controls for the LEDs and buzzer, adding, blocking, allowing and removing cards, and clearing the log.
- **Remembers** the card list across power cuts, in a file on the Pico's flash.
- **Protects** the API: it will not start without an access token, refuses requests from other web pages, and checks everything it receives.

| Laptop | Phone |
|---|---|
| ![The dashboard](docs/images/dashboard.png) | <img src="docs/images/dashboard_phone.png" width="260" alt="The dashboard on a phone"> |

*The real page and API with example cards (`tools/dev_server.py`); on a narrow screen the controls stack and the tables scroll sideways.*

## How it fits together
```mermaid
flowchart LR
    card[RFID card] -- 13.56 MHz --> rc522[RC522 reader]
    rc522 -- SPI0 500 kHz --> pico
    subgraph pico[Raspberry Pi Pico W]
        direction TB
        rfid[rfid task<br/>polls every 150 ms] --> ctl[Controller<br/>registry, decision, log]
        web[web server<br/>port 80] --> ctl
        web --> hw
        ctl --> hw[Hardware<br/>LEDs and buzzer]
    end
    hw --> out[green LED, red LED, buzzer]
    pico -- Wi-Fi --> phone[Phone or laptop<br/>dashboard]
    phone -- "GET /, GET /api/state<br/>POST /api/..." --> web
```

Three cooperative `uasyncio` tasks run on one core with no threads: the reader poll, the HTTP server and a heartbeat. Tones and LED sequences use `await`, so a beep never stops the reader or the web server. The web app is plain functions (request in, response out), which is what makes it testable without a Pico.

| File (`firmware/`) | Job |
|---|---|
| `main.py` | Wires everything together: Wi-Fi, NTP, reader, tasks |
| `access.py` | Card registry (saved to flash), access decision, tap log, debounce |
| `webapp.py` | HTTP parsing and limits, API routes, token check, static file streaming |
| `hardware.py` | LEDs, PWM buzzer, the signal sequences |
| `mfrc522.py` | RC522 driver written from the NXP datasheet |
| `compat.py` | The few differences between MicroPython and a PC |
| `www/index.html` | The dashboard: one static file, drawn in the browser from the JSON API |
| `settings.example.py` | Template for the Wi-Fi details and token (`settings.py` is never committed) |

## Hardware
Raspberry Pi Pico WH, RC522 module (3.3 V only), two 5 mm LEDs with 220 Ω resistors, a passive buzzer, a breadboard and jumper wires.

![Wiring](docs/images/wiring.png)

| Part | Pico pin |
|---|---|
| RC522 SDA (chip select) | GP5 |
| RC522 SCK / MOSI / MISO | GP6 / GP7 / GP4 (SPI0) |
| RC522 RST | GP0 |
| RC522 3.3 V / GND | 3V3 OUT / GND (never 5 V) |
| Green LED (through 220 Ω) | GP18 |
| Red LED (through 220 Ω) | GP15 |
| Passive buzzer | GP17 (PWM) |

With 220 Ω and a 2.0 V LED the current is (3.3 − 2.0) / 220 = 5.9 mA, inside the 16 mA a Pico pin can drive, so no transistor is needed. More in [docs/hardware.md](docs/hardware.md).

## Getting started

### Set it up
1. Put MicroPython for the Pico W on the board (the `.uf2` from micropython.org).
2. Copy `firmware/settings.example.py` to `firmware/settings.py` and enter your Wi-Fi name and password. Set `API_TOKEN` to a long random string (at least 12 characters); the firmware refuses to start without one.
3. Copy the firmware to the Pico with [mpremote](https://docs.micropython.org/en/latest/reference/mpremote.html) (or Thonny):

```
mpremote fs mkdir :www
mpremote cp firmware/access.py firmware/compat.py firmware/hardware.py firmware/mfrc522.py firmware/webapp.py firmware/settings.py firmware/main.py :
mpremote cp firmware/www/index.html :www/index.html
mpremote reset
```

4. The serial console prints the Pico's address. Open `http://<that address>/` on a phone on the same network and enter the token.
5. To register cards, hold each one to the reader and read its UID from the log (an unknown card is logged with its UID), then add it from the dashboard. `tools/uid_reader.py` does the same from the console and also checks the wiring by printing the chip's version register.

The Pico has to be on a network where devices can reach each other. Campus Wi-Fi often isolates clients; a phone hotspot or a home router works.

### Without the hardware
```
python tools/dev_server.py --demo        # the dashboard on http://localhost:8080 with example data
```
This runs the real web app and the real page with simulated LEDs and buzzer. `curl -X POST localhost:8080/dev/tap -d '{"uid": "A1:B2:C3:D4"}'` pretends a card was tapped.

## Tests
```
pip install -r requirements-dev.txt
pytest
```

104 tests run on a PC:
- the **access logic**: UID and name validation, registry limits, saving and reloading (including damaged files), decisions, debounce, the 50-entry log;
- the **driver**, against a simulated MFRC522 on a fake SPI bus: register framing, antenna set-up, reading a UID, no card, bad checksum, error flags;
- the **web app**: every route, validation, the token on every API call, wrong methods and bad JSON;
- the **HTTP server** over real sockets: the dashboard streamed whole, oversized bodies, too many headers, garbage requests, a client that goes quiet;
- the **hardware sequences**: which LEDs and tones each outcome produces, and that two taps at once do not talk over each other;
- every firmware file compiled with the real **MicroPython compiler** (`mpy-cross`), because CPython accepts code MicroPython rejects.

Measurements from the board are in [docs/testing.md](docs/testing.md).

## Security
The lock can be opened from the network, so the API fails closed:
- **Token required.** `main.py` stops at start-up unless `API_TOKEN` in `settings.py` is a real string (at least 12 characters, not the template's). Every `/api/` call must send it in an `X-Token` header, compared in constant time.
- **No cross-site control.** POSTs must be `application/json`, which a web page on another site cannot send without a pre-flight request that the device never answers, and a POST whose `Origin` is not the device itself is refused. A malicious page open on the same phone cannot operate the lock.
- **Safe input.** Card names are only ever shown as text, never as HTML. The server limits request size and header count and drops clients that stall.

Traffic is plain HTTP, so the token can be read by anyone who can sniff the Wi-Fi network; use it on a network you trust. The analysis against the OWASP IoT Top 10 and what is still open is in [docs/testing.md](docs/testing.md).

## Limits
There is no relay: the green LED stands for "door open", and a real lock would need a relay or transistor on a spare pin. Times are UTC and need internet access for NTP (a banner on the dashboard says when the clock is not set). Card UIDs are 4 bytes; UIDs can be copied, so this is a prototype, not a security product.

## Tech stack

| Layer | Choice |
|---|---|
| Board | Raspberry Pi Pico W (RP2040) |
| Firmware | MicroPython, `uasyncio` (three cooperative tasks, no threads) |
| Reader | RC522 over SPI, driver written from the NXP datasheet |
| Web | Hand-written HTTP server, JSON API and one static dashboard page |
| Time | NTP |
| Tests and CI | pytest, `mpy-cross`, GitHub Actions |

## Roadmap

- [x] Card reading, allow/block/unknown decisions, LED and buzzer signals
- [x] Timestamped log and persistent card list
- [x] Phone dashboard with token-protected API
- [x] 104 tests, including compiling every file with the real MicroPython compiler
- [ ] Relay or transistor output so it can drive a real lock
- [ ] HTTPS or another way to protect the token on the network
- [ ] Stronger card authentication than copyable UIDs

## Team

Built by [@IyadZuberi](https://github.com/IyadZuberi).

## Licence
MIT. See [LICENSE](LICENSE).
