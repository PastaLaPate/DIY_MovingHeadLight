"""Configuration advertised by the simulator's HTTP API.

The shape matches ``GET /config`` on the firmware so controllers cannot tell
whether they are talking to a device or to the simulator.
"""

from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass, field

from simulator.protocol import Limits


@dataclass
class Pins:
    top_servo: int = 12
    base_servo: int = 14
    led_r: int = 25
    led_g: int = 26
    led_b: int = 27

    @classmethod
    def from_config(cls, config: dict | None) -> Pins:
        pins = (config or {}).get("pins") or {}
        return cls(
            top_servo=int(pins.get("top_servo", cls.top_servo)),
            base_servo=int(pins.get("base_servo", cls.base_servo)),
            led_r=int(pins.get("led_r", cls.led_r)),
            led_g=int(pins.get("led_g", cls.led_g)),
            led_b=int(pins.get("led_b", cls.led_b)),
        )

    def as_dict(self) -> dict[str, int]:
        return {
            "top_servo": self.top_servo,
            "base_servo": self.base_servo,
            "led_r": self.led_r,
            "led_g": self.led_g,
            "led_b": self.led_b,
        }


@dataclass
class DeviceConfig:
    http_port: int
    udp_port: int
    limits: Limits = field(default_factory=Limits)
    pins: Pins = field(default_factory=Pins)

    def as_dict(self) -> dict:
        return {
            "ports": {"http": self.http_port, "udp": self.udp_port},
            "limits": {
                "servo": {
                    "min_angle": self.limits.servo_min_angle,
                    "max_angle": self.limits.servo_max_angle,
                    "min_pulse_us": self.limits.servo_min_pulse_us,
                    "max_pulse_us": self.limits.servo_max_pulse_us,
                },
                "led": {"max_value": self.limits.led_max_value},
            },
            "pins": self.pins.as_dict(),
        }


def fetch_device_config(url: str, timeout: float = 2.0) -> dict | None:
    """Fetch a real device's ``/config``, or return None on failure."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            config = json.load(response)
        print(f"Loaded device config from {url}")
    except (OSError, ValueError, TypeError) as exc:
        # URLError is an OSError; JSON decode and malformed config raise
        # ValueError/TypeError. Anything else should still be a hard failure.
        print(f"Could not load device config from {url} ({exc}); using defaults")
        return None
    if not isinstance(config, dict):
        print(f"Device config from {url} was not a JSON object; using defaults")
        return None
    return config
