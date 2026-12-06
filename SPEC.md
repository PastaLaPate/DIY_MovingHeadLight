# Firmware Specification

This document describes the behavior of the ESP32 firmware in `firmware/` as
implemented by the current sources. For a short protocol reference, see
[`docs/protocole.md`](docs/protocole.md). Older documentation that describes a
JSON-based WebSocket protocol is obsolete: the current firmware uses a compact
text packet format on both WebSocket and UDP.

## 1. Overview

The firmware drives a DIY moving head light: two servos (base pan and top tilt)
and one RGB LED with three drivers. It exposes:

- an HTTP server and web UI (LittleFS) on port 80,
- a WebSocket endpoint for control and acknowledgements,
- a UDP listener for low-latency control,
- authenticated OTA updates for firmware and filesystem.

State is absolute: every command packet describes the full desired state of the
actuators it mentions. There is no per-packet ACK on UDP, no deduplication, no
reordering and no ID filtering. Controllers are expected to stream the full
state at a fixed frame rate (e.g. 60 fps); lost packets self-heal on the next
one.

## 2. Hardware configuration

Values below come from `firmware/include/SETTINGS.h` and `LedUtils.h`.

| Function | GPIO | Notes |
| --- | --- | --- |
| Top servo (tilt) | 12 | MG90D/SG90 class; 50 Hz; 0–180° travel mapped to 500–2500 µs |
| Base servo (pan) | 14 | MG90D/SG90 class; 50 Hz; 0–180° travel mapped to 500–2500 µs |
| LED red channel | 25 | LEDC channel 3, 2500 Hz, 8-bit |
| LED green channel | 26 | LEDC channel 4, 2500 Hz, 8-bit |
| LED blue channel | 27 | LEDC channel 5, 2500 Hz, 8-bit |

- Canonical value domains are defined once in `SETTINGS.h`: servo angles
  `SERVO_MIN_ANGLE`–`SERVO_MAX_ANGLE` (0–180) mapped to pulse endpoints
  `SERVO_MIN_PULSE_US`–`SERVO_MAX_PULSE_US` (500–2500 µs), and colors
  0–`LED_MAX_VALUE` (255 at 8-bit resolution). Change these together when
  swapping a servo model or changing PWM resolution.
- Commands stay in these units on the wire; clients that prefer 0–1 values can
  normalize using the limits advertised by `/config`.
- The servos use LEDC channels 0–1 (allocated first by `ESP32Servo`); the LED
  channels are deliberately kept at 3–5 to avoid conflicts.
- Resistor values are calculated for a 5 V supply and ~20 mA per channel:
  red ≈ 150 Ω, green ≈ 100 Ω, blue ≈ 100 Ω (`iadj_resistor.txt`).
- `setColor()` applies a minimum duty floor of 15 for red/green and 25 for blue
  to keep the LED just above its cutoff.
- WiFi credentials and OTA credentials are defined in `include/SECRETS.h`
  (create it from `SECRETS.h.example`).
- WiFi modem sleep is disabled after connection (`WiFi.setSleep(false)`) to
  avoid tens of milliseconds of packet jitter.
- mDNS name: `movinghead.local`; an `http` / `tcp` / port 80 service is
  advertised.

## 3. Network services

All ports are defined in `SETTINGS.h`: `HTTP_PORT = 80`, `UDP_PORT = 6455`.

### 3.1 HTTP (`http://<device-ip>:80/`)

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/` | Web UI from LittleFS (`index.html` as default file, `no-cache`) |
| GET | `/assets` | Static assets from LittleFS (`immutable`, 1-year cache) |
| GET | `/config` | JSON with ports and pin assignments (see below) |
| GET | `/ws` | WebSocket upgrade; commands and replies use the packet protocol |
| GET | `/update` | OTA page; requires HTTP Basic auth (`OTA_USER` / `OTA_PASS`) |
| POST | `/update` | OTA upload of firmware, or filesystem when `?type=fs`; requires auth |
| POST | `/resetIndexCounter` | Compatibility no-op, replies `OK (no-op)`; kept for older Lightshow builds |

`GET /config` response shape:

```json
{
  "ports": { "http": 80, "udp": 6455 },
  "limits": {
    "servo": {
      "min_angle": 0,
      "max_angle": 180,
      "min_pulse_us": 500,
      "max_pulse_us": 2500
    },
    "led": { "max_value": 255 }
  },
  "pins": {
    "top_servo": 12,
    "base_servo": 14,
    "led_r": 25,
    "led_g": 26,
    "led_b": 27
  }
}
```

OTA uploads are authenticated on the first body chunk using `OTA_USER` /
`OTA_PASS`. `Update.begin()` targets the firmware partition unless the query
parameter `type=fs` is present, in which case LittleFS is unmounted and the
filesystem partition is written. An authenticated client disconnect aborts the
update. The device reboots after a successful upload.

### 3.2 WebSocket

- Endpoint: `ws://<device-ip>:80/ws`.
- On connect the server sends a JSON greeting:
  `{"message":"Connected successfully","clientId":"<id>"}`.
- Each text frame is parsed as one command packet. The reply is plain text:
  `applied.` when parsing succeeds, `format error.` otherwise.
- Binary frames are parsed as raw bytes using the same format.
- Ping/pong/error events are ignored; disconnected clients are cleaned up in
  the main loop.

### 3.3 UDP

- The device listens on `0.0.0.0:6455`.
- Datagrams are parsed with the same parser as WebSocket frames.
- Valid packets are applied; **no reply is sent**. Invalid packets are silently
  dropped (the first token must still be a decimal integer for the packet to
  be accepted).

## 4. Control packet protocol

### 4.1 Grammar

```
<packet-id>;<key>=<value>[;<key>=<value>...]
```

- `<packet-id>`: decimal digits only (parsed as a 32-bit integer). It is
  syntactic metadata only — the firmware does not ACK, deduplicate, filter or
  reorder by ID. Every accepted packet is applied immediately.
- Trailing CR/LF characters are stripped, so line-oriented senders work.
- Tokens without `=` and unknown keys are ignored.
- Empty packets and non-numeric first tokens are rejected (WebSocket replies
  `format error.`; UDP drops them).

Example packets:

```
1;bS=45;tS=90;r=255;g=0;b=0
2;r=128;g=128;b=128;fl=500
3;r=255;g=0;b=0;fa=1000;fr=0;fg=0;fb=255
```

### 4.2 Keys

| Key | Meaning | Range |
| --- | --- | --- |
| `bS` | Base servo angle (degrees passed to `Servo.write`) | `SERVO_MIN_ANGLE`–`SERVO_MAX_ANGLE` (0–180) |
| `tS` | Top servo angle (degrees passed to `Servo.write`) | `SERVO_MIN_ANGLE`–`SERVO_MAX_ANGLE` (0–180) |
| `r` | LED red value | 0–`LED_MAX_VALUE` (255) |
| `g` | LED green value | 0–`LED_MAX_VALUE` (255) |
| `b` | LED blue value | 0–`LED_MAX_VALUE` (255) |
| `fl` | Flicker duration in ms; selects the flicker effect | ≥ 0 |
| `fa` | Fade duration in ms; selects the fade effect | ≥ 0 |
| `fr` | Fade source red | 0–`LED_MAX_VALUE` (255) |
| `fg` | Fade source green | 0–`LED_MAX_VALUE` (255) |
| `fb` | Fade source blue | 0–`LED_MAX_VALUE` (255) |

Values are parsed with `String.toInt()`; non-numeric values become 0.

### 4.3 Semantics

- Servo keys are independent: a packet containing only `bS` moves the base and
  leaves the top servo untouched. Angles are applied immediately with no
  software easing; the servo itself limits its slew rate.
- The LED is updated **only when all three of `r`, `g`, `b` are present**.
- LED effect selection:
  - `fl` selects flicker; `fa` selects fade. If both are present, the one that
    appears later in the packet wins, because keys are applied in order.
  - `fr`/`fg`/`fb` define the fade start color; if omitted, they default to 0.
  - Without `fl` or `fa`, any running effect is cancelled and the color is set
    immediately.
- Flicker: the target color alternates with black every 25 ms for the given
  duration, then ends on black.
- Fade: interpolates from `fr`/`fg`/`fb` to `r`/`g`/`b` over `fa` ms using an
  ease-in-quart curve, then holds the target color.
- Effect animation runs in the main loop (`updateLED()` in `loop()`), so OTA
  and other blocking work do not run inside async callbacks.

### 4.4 Value domains and clamping

- Servo angles and color values are clamped to the canonical domains in
  `SETTINGS.h` when parsed (`clampServoAngle()`, `clampLedValue()`), and again
  at the hardware boundary in `moveServo()` / `setColor()`. Out-of-range
  values saturate (`bS=9999` → 180, `r=9999` → 255) instead of reaching the
  hardware unchecked. Negative effect durations are treated as 0.
- The wire format keeps these canonical units for backward compatibility with
  existing controllers. Normalizing to 0–1 is a client-side mapping over the
  limits advertised by `/config`, not a protocol change.

## 5. Runtime lifecycle

1. Serial at 115200 baud; banner printed.
2. LED PWM setup: red → green → blue test states, 1 s each (capacitor charge).
3. Servos initialized at 50 Hz with 500–2500 µs endpoints.
4. Red flicker for 500 ms; WiFi connection indicated by blue fades.
5. mDNS registration; LED set to white.
6. WiFi sleep disabled; local IP and RSSI printed.
7. Web server, WebSocket, UDP listener and OTA handlers started.
8. Green flicker for 1000 ms signals "operational".
9. Main loop: `updateLED()` then `loopServer()` (client cleanup, OTA events,
   reboot on successful update).

By default, packet logging is disabled. Defining `MH_DEBUG` in `SETTINGS.h`
logs every packet on the serial port; serial output can block the async task
for milliseconds, so keep it off during shows.

## 6. Build and flashing

- PlatformIO project root: `firmware/` (`platformio.ini`, `esp32dev` environment,
  `espressif32@^8` / Arduino core 3.x).
- Dependencies: ESPAsyncWebServer, ArduinoJson, ESP32Servo.
- `extra_scripts = pre:../web/pio_web.py` builds the web UI into the LittleFS
  image; `src/ota.html` is embedded into the firmware binary for the OTA page.
- Build: `pio run` from `firmware/`; upload over USB with `pio run -t upload`,
  or upload `firmware.bin` and `littlefs.bin` through `http://<ip>/update`
  (`firmware.bin` first, then `littlefs.bin` with `?type=fs`).
- Serial monitor: 115200 baud.

## 7. References

- `docs/protocole.md` — packet reference
- `firmware/include/SETTINGS.h` — pins and ports
- `firmware/include/PacketParser.h`, `firmware/src/PacketParser.cpp` — protocol
  parsing and command application
- `firmware/src/ServerUtils.cpp` — HTTP, WebSocket and OTA handlers
- `firmware/src/UDPManager.cpp` — UDP listener
- `firmware/src/LedUtils.cpp`, `firmware/src/ServoUtils.cpp` — output drivers
