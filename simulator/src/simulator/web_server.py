"""HTTP API and WebSocket endpoint, mirroring firmware/src/ServerUtils.cpp.

The routes, JSON shapes and replies are deliberately identical to the device's
so a controller cannot tell whether it is talking to the real hardware or to
the simulator.
"""

from __future__ import annotations

import asyncio
import base64
import hmac
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web

from simulator.device_config import DeviceConfig
from simulator.protocol import Limits, Packet, parse_packet

OTA_USER = os.environ.get("OTA_USER", "admin")
OTA_PASS = os.environ.get("OTA_PASS", "admin")

# web/pio_web.py builds the UI into web/dist; serve that if present.
WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"

OTA_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>Firmware Update</title></head>
<body>
<h1>Firmware Update</h1>
<form method="post" enctype="multipart/form-data" action="/update">
  <input type="file" name="firmware">
  <button type="submit">Update</button>
</form>
</body></html>
"""

FALLBACK_INDEX = """<!doctype html>
<html><head><meta charset="utf-8"><title>Moving Head Light</title></head>
<body>
<h1>Moving Head Light</h1>
<p>Control endpoint is available at <code>/ws</code>.</p>
<p><a href="/config">/config</a></p>
</body></html>
"""


def _authorized(request: web.Request) -> bool:
    header = request.headers.get("Authorization", "")
    if not header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:], validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return False
    user, sep, password = decoded.partition(":")
    if not sep:
        return False
    return hmac.compare_digest(user, OTA_USER) and hmac.compare_digest(password, OTA_PASS)


def build_app(
    config: DeviceConfig,
    dispatch: Callable[[Packet], None],
    limits: Limits | None = None,
) -> web.Application:
    """Build the aiohttp application (also used by the tests)."""
    limits = limits or config.limits

    async def index(_request: web.Request) -> web.StreamResponse:
        candidate = WEB_DIST / "index.html"
        if candidate.is_file():
            return web.FileResponse(candidate, headers={"Cache-Control": "no-cache"})
        return web.Response(text=FALLBACK_INDEX, content_type="text/html")

    async def assets(request: web.Request) -> web.StreamResponse:
        root = (WEB_DIST / "assets").resolve()
        candidate = (root / request.match_info["tail"]).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(
            candidate,
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    async def get_config(_request: web.Request) -> web.Response:
        return web.json_response(config.as_dict())

    async def reset_counter(_request: web.Request) -> web.Response:
        # Older Lightshow builds probe this endpoint; newer ones use /config.
        return web.Response(text="OK (no-op)", content_type="text/plain")

    async def update_page(request: web.Request) -> web.StreamResponse:
        if not _authorized(request):
            raise web.HTTPUnauthorized(headers={"WWW-Authenticate": 'Basic realm="OTA"'})
        return web.Response(text=OTA_PAGE, content_type="text/html")

    async def update_upload(request: web.Request) -> web.Response:
        if not _authorized(request):
            raise web.HTTPUnauthorized(headers={"WWW-Authenticate": 'Basic realm="OTA"'})
        await request.read()  # consume the body; there is no flash to write
        return web.Response(text="OK, rebooting", content_type="text/plain")

    async def websocket(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_json({"message": "Connected successfully", "clientId": str(id(ws))})

        async for msg in ws:
            if msg.type in (WSMsgType.TEXT, WSMsgType.BINARY):
                payload: Any = msg.data
                if isinstance(payload, (bytes, bytearray, memoryview)):
                    text = bytes(payload).decode("utf-8", errors="ignore")
                else:
                    text = str(payload)
                packet = parse_packet(text, limits)
                if packet is None:
                    await ws.send_str("format error.")
                else:
                    dispatch(packet)
                    await ws.send_str("applied.")
            elif msg.type == WSMsgType.ERROR:
                break
        return ws

    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/config", get_config)
    app.router.add_post("/resetIndexCounter", reset_counter)
    app.router.add_get("/update", update_page)
    app.router.add_post("/update", update_upload)
    app.router.add_get("/ws", websocket)
    if (WEB_DIST / "assets").is_dir():
        app.router.add_get("/assets/{tail:.*}", assets)
    return app


class SimulatorWebServer:
    """Run the aiohttp site on a background event loop."""

    def __init__(
        self,
        config: DeviceConfig,
        dispatch: Callable[[Packet], None],
        host: str = "0.0.0.0",
        port: int = 80,
    ):
        self.config = config
        self._dispatch = dispatch
        self.host = host
        self.port = port
        self.bound_port = port

    def start(self) -> int | None:
        """Start serving; return the bound port (may fall back from 80)."""
        loop = asyncio.new_event_loop()
        ready = threading.Event()
        result: dict[str, int] = {}

        def run() -> None:
            asyncio.set_event_loop(loop)
            loop.run_until_complete(self._serve(ready, result))
            loop.run_forever()

        threading.Thread(target=run, daemon=True).start()
        if not ready.wait(timeout=5.0):
            print("[HTTP] server did not become ready in time")
            return None
        return result.get("port")

    async def _serve(self, ready: threading.Event, result: dict[str, int]) -> None:
        runner = web.AppRunner(build_app(self.config, self._dispatch))
        await runner.setup()
        port = self.port
        while True:
            try:
                site = web.TCPSite(runner, self.host, port)
                await site.start()
                break
            except OSError as exc:
                if port == 80:
                    print(f"[HTTP] port 80 unavailable ({exc}); falling back to 8080")
                    port = 8080
                    continue
                print(f"[HTTP] bind failed on {self.host}:{port}: {exc}")
                ready.set()
                return
        self.bound_port = port
        result["port"] = port
        print(f"[HTTP] server listening on http://{self.host}:{port}/")
        ready.set()
