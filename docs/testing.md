# Testing

## What was checked, and how
| What | How |
|---|---|
| Behaviour on the real board | Functional and performance tests, below |
| Access logic, web app, HTTP server, driver, hardware sequences | 104 automated tests on a PC (`pytest`), with a simulated RC522 on a fake SPI bus, run on every push |
| MicroPython compatibility | Every firmware file compiled with `mpy-cross`, the real MicroPython compiler |
| The dashboard in a browser | Loaded in headless Chrome against `tools/dev_server.py`: it renders from the API, a card name containing HTML is shown as text, the token prompt appears when the API answers 401, and there is no sideways scroll at 360 px wide |

The board measurements below were recorded on the first build of the firmware, which had the same pins, wiring and behaviour. After flashing new firmware, run the functional checklist again.

## Functional tests on the board
| Test | Procedure | Observed | Result |
|---|---|---|---|
| Allowed card | Tap a registered, allowed card | Green LED on, 1000 then 1600 Hz beeps, GRANTED logged with time | pass |
| Blocked card | Block a card from the dashboard, tap it | Red LED flashes three times, 600-400-300 Hz alarm, DENIED logged | pass |
| Unknown card | Tap an unregistered card | One red flash, 800 Hz beep, DENIED logged | pass |
| Remote green LED | Press Green on | Pin goes high within 100 ms, LED lights | pass |
| Remote red LED | Press Red on | Pin goes high, LED lights | pass |
| Remote buzzer | Press Denied tone | Falling alarm plays | pass |
| Register card | Enter UID and name, Add allowed | Card appears in the list, next tap is GRANTED | pass |
| Block card | Press Block on an allowed card | Status changes, next tap is denied | pass |
| Remove card | Press Remove | Card leaves the list, next tap is unknown | pass |
| Clear log | Press Clear log and confirm | Log empty, counter back to zero | pass |
| Live update | Tap a card and watch | New entry appears within 5 seconds | pass |
| No refresh while typing | Click into the UID field and wait | Page does not reload while typing | pass |

## Performance on the board
| Measure | Result |
|---|---|
| Reader poll interval | 150 ms |
| Card tap to LED | under 200 ms |
| Dashboard button to output (round trip) | under 100 ms |
| Dashboard load over the hotspot | about 0.5 to 1.0 s |
| Ping, 30 packets | min 6 ms, average 134 ms, max 240 ms, no loss |
| Concurrent clients | two devices at once |
| Uptime test | 30 minutes without a crash or Wi-Fi drop |
| Power-up to ready | under 5 s including Wi-Fi and NTP |

The spread in the ping times is the single-core design at work: a reply can wait while the reader poll or a web request is being served.

## Problems met while building it
| Symptom | Diagnosis | Fix |
|---|---|---|
| Version register 0x18 and every card read failed | A write-verify of TxControlReg read back 0x03 instead of 0x40: the MOSI line was not reaching the chip because a breadboard column was dead. The 0x18 version also showed a clone chip | Moved the module to another column and used SPI at 500 kHz |
| `SyntaxError` on boot, in the dashboard function | The page was one huge string literal and MicroPython's compiler has a limit on literal size | The page is a separate file streamed from flash, not a string in the code |
| Dashboard reloaded while a UID was being typed | A timer reloaded the whole page whatever the user was doing | The page updates only its tables from JSON and never reloads |
| Registered cards lost at power-off | The card list lived only in RAM | The list is saved to `cards.json` on every change |

## Security against the OWASP IoT Top 10 (2018)
| ID | Risk | Status |
|---|---|---|
| I1 | Weak or hardcoded passwords | API token required (the firmware will not start without one); Wi-Fi details and token live in `settings.py`, kept out of the repository |
| I2 | Insecure network services | Body and header limits, input validation, stalled clients dropped, JSON-only POSTs, cross-site POSTs refused. No rate limiting |
| I3 | Insecure ecosystem interfaces | Token required on every `/api/` call |
| I7 | Insecure data transfer | Plain HTTP, so the token travels in clear on the local network. HTTPS would be the next step |
| I9 | Insecure default settings | No usable default: the template token is rejected at start-up |
| I10 | Lack of physical hardening | Open breadboard; needs an enclosure |

I4 (secure updates), I5 (outdated components), I6 (privacy) and I8 (device management) were judged low risk for a single lab device.
