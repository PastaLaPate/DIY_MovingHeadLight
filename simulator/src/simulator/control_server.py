"""UDP control server for the simulator.

Only parses packets and enqueues them; it never touches the renderer or the
scene. This mirrors the firmware's UDP listener (no ACK is sent).
"""

from __future__ import annotations

import json
import os
import queue
import socket
import threading
import urllib.request

from simulator.protocol import Limits, Packet, parse_packet

UDP_PORT = 6455  # matches firmware/include/SETTINGS.h
DEFAULT_CONFIG_URL = os.environ.get("MOVINGHEAD_CONFIG_URL", "")


def fetch_limits(url: str, timeout: float = 2.0) -> Limits:
    """Read canonical value domains from a device's ``/config`` endpoint."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            config = json.load(response)
        limits = Limits.from_config(config)
        print(f"Loaded value limits from {url}: {limits}")
    except (OSError, ValueError, TypeError) as exc:
        # URLError is an OSError; JSON decode and malformed config raise
        # ValueError/TypeError. Anything else should still be a hard failure.
        print(f"Could not load limits from {url} ({exc}); using defaults")
        limits = Limits()
    return limits


class ControlServer:
    """UDP control server. Only enqueues commands; never touches GL."""

    def __init__(
        self,
        udp_port: int = UDP_PORT,
        host: str = "0.0.0.0",
        config_url: str | None = None,
    ):
        self.host = host
        self.udp_port = udp_port
        self.config_url = config_url if config_url is not None else DEFAULT_CONFIG_URL
        self.limits = Limits()
        self.queue: queue.Queue[Packet] = queue.Queue()
        self.received_any = False

    def start(self) -> None:
        if self.config_url:
            self.limits = fetch_limits(self.config_url)
        threading.Thread(target=self._run_udp, daemon=True).start()

    def _run_udp(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((self.host, self.udp_port))
        except OSError as exc:
            print(f"UDP bind failed on {self.host}:{self.udp_port}: {exc}")
            return
        print(f"UDP server listening on udp://{self.host}:{self.udp_port}")

        while True:
            try:
                data, _addr = sock.recvfrom(4096)
            except OSError as exc:
                print(f"UDP receive failed: {exc}")
                continue

            text = data.decode("utf-8", errors="ignore").strip()
            packet = parse_packet(text, self.limits)
            if packet is None:
                continue  # malformed packets are silently dropped, like the firmware

            self.queue.put(packet)
            self.received_any = True
