"""Control packet protocol shared with the ESP32 firmware.

Packets are plain text of the form ``<packet-id>;key=value;...``. The ID is
metadata only: the firmware validates its format but never ACKs, deduplicates
or reorders by it. See ``docs/protocole.md`` and
``firmware/src/PacketParser.cpp`` for the authoritative description.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

DEFAULT_SERVO_MIN_ANGLE = 0.0
DEFAULT_SERVO_MAX_ANGLE = 180.0
DEFAULT_SERVO_MIN_PULSE_US = 500
DEFAULT_SERVO_MAX_PULSE_US = 2500
DEFAULT_LED_MAX_VALUE = 255


@dataclass(frozen=True)
class Limits:
    """Canonical value domains, mirroring firmware/include/SETTINGS.h."""

    servo_min_angle: float = DEFAULT_SERVO_MIN_ANGLE
    servo_max_angle: float = DEFAULT_SERVO_MAX_ANGLE
    led_max_value: int = DEFAULT_LED_MAX_VALUE
    servo_min_pulse_us: int = DEFAULT_SERVO_MIN_PULSE_US
    servo_max_pulse_us: int = DEFAULT_SERVO_MAX_PULSE_US

    @classmethod
    def from_config(cls, config: dict | None) -> Limits:
        limits = (config or {}).get("limits") or {}
        servo = limits.get("servo") or {}
        led = limits.get("led") or {}
        return cls(
            servo_min_angle=float(servo.get("min_angle", DEFAULT_SERVO_MIN_ANGLE)),
            servo_max_angle=float(servo.get("max_angle", DEFAULT_SERVO_MAX_ANGLE)),
            led_max_value=int(led.get("max_value", DEFAULT_LED_MAX_VALUE)),
            servo_min_pulse_us=int(servo.get("min_pulse_us", DEFAULT_SERVO_MIN_PULSE_US)),
            servo_max_pulse_us=int(servo.get("max_pulse_us", DEFAULT_SERVO_MAX_PULSE_US)),
        )


@dataclass(frozen=True)
class ServoCommand:
    name: str  # "base" or "top"
    angle: float


@dataclass(frozen=True)
class LedCommand:
    red: int
    green: int
    blue: int
    action: str = "set"  # "set", "flicker" or "fade"
    duration_ms: int = 0
    from_color: tuple[int, int, int] = (0, 0, 0)


@dataclass(frozen=True)
class Packet:
    packet_id: int
    servos: tuple[ServoCommand, ...] = ()
    led: LedCommand | None = None


_LEADING_INT = re.compile(r"[-+]?\d+")
_SERVO_KEYS = {"bS": "base", "tS": "top"}
_COLOR_KEYS = {"r": 0, "g": 1, "b": 2}
_FADE_KEYS = {"fr": 0, "fg": 1, "fb": 2}


def _to_int(text: str) -> int:
    """Mirror Arduino's String.toInt(): leading integer, otherwise 0."""
    match = _LEADING_INT.match(text)
    return int(match.group()) if match else 0


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def parse_packet(text: str, limits: Limits | None = None) -> Packet | None:
    """Parse one text packet; return ``None`` for malformed input.

    Values are saturated to ``limits``, matching the firmware's clamping at
    the parsing boundary. Servos and the LED are independent: a packet may
    contain either or both.
    """
    limits = limits or Limits()
    data = text.rstrip("\r\n")
    if not data:
        return None

    head, _, rest = data.partition(";")
    if not (head.isascii() and head.isdecimal()):
        return None
    packet_id = int(head)

    servos: list[ServoCommand] = []
    color = [0, 0, 0]
    has_color = False
    action = "set"
    duration = 0
    fade_from = [0, 0, 0]

    for token in rest.split(";"):
        key, sep, raw = token.partition("=")
        if not sep:
            continue  # tolerate stray tokens without '='
        value = _to_int(raw)

        if key in _SERVO_KEYS:
            angle = clamp(value, limits.servo_min_angle, limits.servo_max_angle)
            servos.append(ServoCommand(_SERVO_KEYS[key], angle))
        elif key in _COLOR_KEYS:
            color[_COLOR_KEYS[key]] = int(clamp(value, 0, limits.led_max_value))
            has_color = True
        elif key in _FADE_KEYS:
            fade_from[_FADE_KEYS[key]] = int(clamp(value, 0, limits.led_max_value))
        elif key == "fl":
            action, duration = "flicker", max(0, value)
        elif key == "fa":
            action, duration = "fade", max(0, value)
        # Unknown keys are ignored, just like in the firmware.

    led = None
    if has_color:
        led = LedCommand(
            color[0],
            color[1],
            color[2],
            action=action,
            duration_ms=duration,
            from_color=(fade_from[0], fade_from[1], fade_from[2]),
        )
    return Packet(packet_id, tuple(servos), led)
