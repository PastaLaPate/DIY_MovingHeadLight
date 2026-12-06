"""UDP control server for the simulator.

Only parses packets and dispatches them; it never touches the renderer or the
scene. This mirrors the firmware's UDP listener (no ACK is sent).
"""

from __future__ import annotations

import os
import queue
import socket
import threading

from simulator.protocol import Limits, Packet, parse_packet

UDP_PORT = 6455  # matches firmware/include/SETTINGS.h
DEFAULT_CONFIG_URL = os.environ.get("MOVINGHEAD_CONFIG_URL", "")


class ControlServer:
    """UDP control server. Only enqueues commands; never touches GL."""

    def __init__(
        self,
        udp_port: int = UDP_PORT,
        host: str = "0.0.0.0",
        config: dict | None = None,
    ):
        self.host = host
        self.udp_port = udp_port
        self.config = config
        self.limits = Limits.from_config(config)
        self.queue: queue.Queue[Packet] = queue.Queue()
        self.received_any = False

    def dispatch(self, packet: Packet) -> None:
        """Hand a parsed packet to the shared command queue."""
        self.queue.put(packet)
        self.received_any = True

    def start(self) -> None:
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

            self.dispatch(packet)
