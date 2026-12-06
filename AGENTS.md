# DIY Moving Head Light - Agent Guide

## Quick Start

```bash
# Firmware (PlatformIO project lives in firmware/)
cd firmware
pio run                  # build
pio run -t upload        # flash over USB
pio run -t monitor       # serial @ 115200

# Simulator (Python 3.13+, uv)
cd simulator
uv sync
uv run simulator         # or: uv run python -m simulator

# Web UI dev server
cd web
pnpm install
pnpm dev
```

Firmware builds automatically run `pre:../web/pio_web.py`, which calls
`pnpm install`/`pnpm build` in `web/` and packages the result into the LittleFS
image. Use `pio run -t buildfs` / `-t uploadfs` for the filesystem alone.

## Repository Layout

| Path | Purpose |
| --- | --- |
| `firmware/` | ESP32 Arduino firmware (PlatformIO): `src/MH.cpp` is the entrypoint |
| `firmware/include/` | `SETTINGS.h` (pins, ports, canonical limits), `SECRETS.h.example`, utility headers |
| `firmware/src/` | PWM/servo drivers, packet parser, web/WebSocket/OTA server, UDP listener |
| `web/` | Vite + Tailwind control UI, served from LittleFS; `pio_web.py` bridges the build |
| `simulator/` | Python 3D preview with the same UDP protocol as the firmware |
| `hardware/` | KiCad LED-driver project, FreeCAD mechanical model, EasyEDA source |
| `docs/` | `protocole.md` (packet reference) and images |
| `SPEC.md` | Full firmware specification derived from the sources |
| `README.md` | User-facing overview, requirements and assembly notes |

## Firmware

### Configuration

- Pin numbers, ports and canonical value limits: `firmware/include/SETTINGS.h`.
- WiFi and OTA credentials: create `firmware/include/SECRETS.h` from
  `SECRETS.h.example` (gitignored).
- Dependencies (`platformio.ini`): `espressif32@^8` / Arduino core 3.x,
  ESPAsyncWebServer, ArduinoJson, ESP32Servo.
- `MH_DEBUG` in `SETTINGS.h` enables serial packet logging; leave it off during
  shows because serial output blocks the async task.

### Network services

| Service | Address | Notes |
| --- | --- | --- |
| HTTP + UI | `http://<ip>:80/` | LittleFS; mDNS name `movinghead.local` |
| WebSocket | `ws://<ip>:80/ws` | JSON greeting on connect, then text command packets |
| UDP | `<ip>:6455` | Same packets as WebSocket; no ACK |
| Config | `GET /config` | JSON with `ports`, `pins` and `limits` |
| OTA | `GET/POST /update` | HTTP Basic auth; `?type=fs` writes LittleFS |
| Compatibility | `POST /resetIndexCounter` | No-op for older Lightshow builds |

`GET /config` is the source of truth for controllers: it advertises ports,
GPIOs, servo angle/pulse limits and `led.max_value`.

### Control protocol

Text packets: `<packet-id>;<key>=<value>[;<key>=<value>...]` (also documented in
`docs/protocole.md` and fully specified in `SPEC.md`).

```text
1;bS=45;tS=90;r=255;g=0;b=0          # absolute servo + LED state
2;r=128;g=128;b=128;fl=500           # flicker for 500 ms
3;r=255;g=0;b=0;fa=1000;fr=0;fg=0;fb=255   # ease-in-quart fade from blue
```

Keys: `bS` base angle, `tS` top angle, `r/g/b` color, `fl` flicker ms,
`fa` fade ms, `fr/fg/fb` fade source color. The packet ID is validated for
format but not used for ACK, dedupe or ordering; controllers stream absolute
state at a fixed frame rate. WebSocket replies `applied.` / `format error.`;
UDP replies nothing.

Angles and colors are clamped to `SERVO_MIN/MAX_ANGLE` and `LED_MAX_VALUE` in
`SETTINGS.h` at parse time and again at the hardware boundary. Servo keys are
independent; the LED updates only when all of `r`, `g`, `b` are present.

### Runtime

`setup()` initializes PWM and servos, blinks/fades LEDs during WiFi connection,
starts mDNS, disables WiFi sleep for latency, then starts the web server,
WebSocket and UDP listeners. `loop()` runs `updateLED()` (effect animation)
and `loopServer()` (client cleanup, OTA events).

## Simulator

- Setup/run: `cd simulator && uv sync && uv run simulator`.
- Listens on UDP **6455** by default (`--port` overrides) and serves the same
  HTTP/WebSocket API as the firmware on port 80 (`--http-port`, falls back to
  8080): `/`, `/config`, `/ws`, `/resetIndexCounter`, `/update`. WebSocket and
  UDP commands share one queue, so clients see a device, not a simulator.
- Fetches configuration from a device with `--config-url http://<ip>/config` or
  `MOVINGHEAD_CONFIG_URL`.
- `--heads N` changes the number of fixtures; the built-in noise animation runs
  until the first control packet arrives.
- Protocol parsing lives in `src/simulator/protocol.py`, the `/config` model in
  `device_config.py`, the HTTP/WebSocket API in `web_server.py`, effects in
  `fixture_state.py`, the UDP listener in `control_server.py`, and the renderer
  entry point in `app.py` (re-exported as `simulator:main`).
- Tests (no GPU/display needed):

  ```bash
  cd simulator
  PYTHONPATH=src uv run python -m unittest discover -s tests -v
  ```

## Web UI

- `pnpm dev` for a dev server; `pnpm build` writes the production assets used
  by the firmware's LittleFS image (handled automatically by `pio_web.py`).
- `src/main.js` sends throttled text packets over `/ws`; `config-panel.js`
  renders whatever `GET /config` returns.

## Hardware Notes

- Servos: MG90D/SG90 on GPIO 12 (top) and 14 (base); 50 Hz, 500–2500 µs pulse,
  0–180° canonical travel (`SERVO_MIN/MAX_PULSE_US` in `SETTINGS.h`).
- RGB LED: GPIO 25 (R), 26 (G), 27 (B); LEDC channels 3–5 at 2500 Hz, 8-bit
  (channels 0–1 are used by the servos). Resistors for 5 V / ~20 mA per channel:
  R ≈ 150 Ω, G ≈ 100 Ω, B ≈ 100 Ω (`iadj_resistor.txt`).
- Power: use a separate supply for the servos; they can brown out the ESP32.
  Capacitors on the 5 V and 3.3 V rails help.
- LED driver design: `hardware/ProPrj_LEDDriver_2026-10-25.epro2` (EasyEDA) and
  the KiCad project in `hardware/KiCadProject/`.

## Common Pitfalls

1. **Old docs**: JSON WebSocket commands and port 81 are obsolete. Current
   protocol is text packets on port 80 (WebSocket) / 6455 (UDP).
2. **Wrong project root**: PlatformIO lives in `firmware/`, not at the repo root.
3. **Secrets**: `firmware/include/SECRETS.h` must be created from the example;
   it is gitignored.
4. **Pins and limits**: check `SETTINGS.h` before trusting any hard-coded
   values; change angle/pulse/color limits together.
5. **Power**: servos draw significant current — separate supply and capacitors.
6. **OTA**: `/update` needs the `OTA_USER`/`OTA_PASS` credentials; firmware and
   filesystem are separate uploads (`?type=fs` for the latter).
7. **Simulator port**: must match the controller's target port (6455 by default).
8. **Debugging**: `MH_DEBUG` serial logging adds milliseconds of latency per
   packet; disable it for light shows.
