"""Rendering entry point for the moving head simulator.

GPU offload is configured before importing the OpenGL stack; set any of these
variables yourself (e.g. DRI_PRIME=0) to override the defaults.
"""

import os

os.environ.setdefault("__NV_PRIME_RENDER_OFFLOAD", "1")
os.environ.setdefault("__GLX_VENDOR_LIBRARY_NAME", "nvidia")
os.environ.setdefault("DRI_PRIME", "1")

import argparse
import queue
import time

from compsoft.core.debug import DebugFlags
from compsoft.core.engine import Engine
from compsoft.graphics.materials.material import Material
from compsoft.resources.textures import TextureRegistry
from compsoft.scene.actor import Actor
from compsoft.scene.components.cube import SimpleCubeComponent
from compsoft.scene.components.light import DirectionalLight
from compsoft.scene.gizmos.axes import Axis
from glm import vec3
from OpenGL import GL
from OpenGL.GL import glGetString

from simulator.control_server import UDP_PORT, ControlServer
from simulator.device_config import DeviceConfig, Pins, fetch_device_config
from simulator.fixture_state import FixtureState
from simulator.moving_head_line import MovingHeadLine
from simulator.web_server import SimulatorWebServer


def main() -> None:
    parser = argparse.ArgumentParser(description="DIY moving head light simulator")
    parser.add_argument(
        "--port",
        type=int,
        default=UDP_PORT,
        help=f"UDP port to listen on (default: {UDP_PORT}, the firmware port)",
    )
    parser.add_argument(
        "--config-url",
        default=None,
        help=(
            "Fetch canonical value limits from a device, e.g. "
            "http://movinghead.local/config (or set MOVINGHEAD_CONFIG_URL). "
            "Falls back to built-in defaults."
        ),
    )
    parser.add_argument(
        "--http-port",
        type=int,
        default=80,
        help="HTTP/WebSocket port to listen on (default: 80, the firmware port)",
    )
    parser.add_argument(
        "--heads", type=int, default=3, help="number of fixtures in the line (default: 3)"
    )
    args = parser.parse_args()

    print("Welcome...")
    start_ns = time.time_ns()

    engine = Engine()

    vendor = glGetString(GL.GL_VENDOR)
    renderer = glGetString(GL.GL_RENDERER)
    if isinstance(vendor, bytes) and isinstance(renderer, bytes):
        print(f"Vendor:   {vendor.decode('utf-8')}")
        print(f"Renderer: {renderer.decode('utf-8')}")

    scene = engine.scene
    scene.load()
    scene.debug.add_flag(DebugFlags.DEBUG_FRAME_TIME)
    scene.debug.add_flag(DebugFlags.DEBUG_FRAME_TIME_DETAILLED)
    scene.camera.pos = vec3(0, 7, 0)
    scene.camera.look_at(vec3(5, 10, 5))

    plane_actor = scene.add_actor(Actor())
    plane = plane_actor.add_component(
        SimpleCubeComponent(Material(TextureRegistry.get_solid_color((30, 30, 30))))
    )
    plane_actor.position = vec3(0, -1, 0)
    plane_actor.add_component(DirectionalLight(vec3(0, -1, 0), intensity=1))
    plane.load()
    plane.scale = vec3(100, 1, 100)

    moving_head_line = MovingHeadLine(scene, args.heads, same_seed=True, axis=Axis.Z)
    moving_head_line.set_base_rot_all(90)
    moving_head_line.set_head_rot_all(90)

    device_config = fetch_device_config(args.config_url) if args.config_url else None
    server = ControlServer(udp_port=args.port, config=device_config)
    server.start()

    config = DeviceConfig(
        http_port=args.http_port,
        udp_port=args.port,
        limits=server.limits,
        pins=Pins.from_config(device_config),
    )
    web_server = SimulatorWebServer(config, server.dispatch, port=args.http_port)
    bound_port = web_server.start()
    if bound_port is not None:
        config.http_port = bound_port  # /config must advertise the real port
        print(f"Control API: http://127.0.0.1:{bound_port}/  ws://127.0.0.1:{bound_port}/ws")

    fixture = FixtureState(server.limits)

    def tick(t: float, dt: float) -> None:
        # Drain network commands on the main thread only.
        while True:
            try:
                fixture.apply(server.queue.get_nowait())
            except queue.Empty:
                break

        if server.received_any:
            base, head, (r, g, b) = fixture.update(dt)
            moving_head_line.set_base_rot_all(base)
            moving_head_line.set_head_rot_all(head)
            moving_head_line.set_color_all(vec3(r, g, b))
        else:
            # No remote controller yet: keep the built-in demo animation.
            moving_head_line.update(t)

    engine._add_prerender_listener(tick)

    print(f"Started in {round((time.time_ns() - start_ns) / 1e6)}ms")
    engine.start()
    engine.exit()
