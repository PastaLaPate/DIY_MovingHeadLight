# Moving Head Simulator

A 3D preview of the DIY moving head light, rendered with
[CompSoft](https://github.com/PastaLaPate/CompSoft). It listens for the same
text control packets as the ESP32 firmware, so a light-show controller can
drive either the simulator or the real device without changing its output.

## Install

Requires Python 3.13+ and [uv](https://docs.astral.sh/uv/):

```bash
cd simulator
uv sync
```

CompSoft, NumPy, PyGLM and PyOpenGL are pulled in automatically; the underlying
GLFW/OpenGL libraries still need to be available on your system.

## Run

```bash
uv run simulator
# or directly:
uv run python -m simulator
```

The fixture line animates on its own until the first control packet arrives,
then it follows the controller. Useful options:

| Option | Default | Description |
| --- | --- | --- |
| `--port N` | `6455` | UDP port to listen on (matches `firmware/include/SETTINGS.h`) |
| `--config-url URL` | unset | Fetch value limits from a device's `/config` endpoint |
| `--heads N` | `3` | Number of fixtures in the line |

`MOVINGHEAD_CONFIG_URL` is used as the default for `--config-url`. For example:

```bash
MOVINGHEAD_CONFIG_URL=http://movinghead.local/config uv run simulator
```

If the endpoint cannot be reached, the simulator logs a warning and uses the
built-in limits (0–180°, 0–255). These are the canonical values from
`firmware/include/SETTINGS.h` and are advertised by the firmware at `/config`.

GPU selection is set through `__NV_PRIME_RENDER_OFFLOAD`,
`__GLX_VENDOR_LIBRARY_NAME` and `DRI_PRIME` before the GL stack is imported.
Set any of them yourself (e.g. `DRI_PRIME=0`) to override the defaults.

## Control protocol

Send UDP datagrams to `127.0.0.1:6455` (or the port passed to `--port`). The
format is the same as in [`docs/protocole.md`](../docs/protocole.md):

```
<packet-id>;bS=<base-angle>;tS=<top-angle>;r=<0..255>;g=<0..255>;b=<0..255>;...
```

Examples:

```
1;bS=45;tS=90;r=255;g=0;b=0
2;r=128;g=128;b=128;fl=500
3;r=255;g=0;b=0;fa=1000;fr=0;fg=0;fb=255
```

Behavior mirrors the firmware:

- the packet ID is validated but not used for ACK, dedupe or ordering;
- angles and colors are clamped to the canonical limits;
- `fl` flickers on/off every 25 ms and ends dark;
- `fa` fades from `fr`/`fg`/`fb` (default black) with an ease-in-quart curve;
- without `fl`/`fa`, the color is set immediately and cancels any effect;
- malformed packets are silently dropped.

The simulator smooths servo movement at 360°/s for a more natural preview;
the firmware applies angles immediately and relies on the servo's own mechanics.

## Layout

- `src/simulator/protocol.py` — pure packet parser and canonical limits
- `src/simulator/control_server.py` — UDP listener and optional `/config` sync
- `src/simulator/fixture_state.py` — servo smoothing and LED effects
- `src/simulator/moving_head.py`, `moving_head_line.py`, `noise.py` — scene
- `src/simulator/__main__.py` — rendering entry point and CLI

## Tests

The protocol and fixture logic run without a GPU or display:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```
