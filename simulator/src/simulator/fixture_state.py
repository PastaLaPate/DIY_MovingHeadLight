"""Simulated fixture state: servo targets and the firmware's LED effects."""

from __future__ import annotations

import math
import time

from simulator.protocol import Limits, Packet, clamp

SMOOTH_SPEED = 360.0  # deg/s; the visual stand-in for the servo's slew rate
FLICKER_HALF_PERIOD_MS = 25  # firmware toggles every 25 ms


def _now_ms() -> float:
    return time.monotonic() * 1000.0


def approach(cur: float, tgt: float, max_delta: float) -> float:
    diff = tgt - cur
    if abs(diff) <= max_delta:
        return tgt
    return cur + math.copysign(max_delta, diff)


class FixtureState:
    def __init__(self, limits: Limits | None = None):
        self.limits = limits or Limits()
        self.base_current = self.base_target = 90.0
        self.head_current = self.head_target = 90.0
        self.led_color = (0.0, 0.0, 0.0)

        self.flicker_active = False
        self.flicker_end = 0.0
        self.flicker_color = (0.0, 0.0, 0.0)

        self.fade_active = False
        self.fade_start_color = (0.0, 0.0, 0.0)
        self.fade_end_color = (0.0, 0.0, 0.0)
        self.fade_start = 0.0
        self.fade_duration = 0

    def _normalize(self, rgb: tuple[int, int, int]) -> tuple[float, float, float]:
        maximum = max(1, self.limits.led_max_value)
        return (
            clamp(rgb[0] / maximum, 0.0, 1.0),
            clamp(rgb[1] / maximum, 0.0, 1.0),
            clamp(rgb[2] / maximum, 0.0, 1.0),
        )

    def apply(self, packet: Packet) -> None:
        for servo in packet.servos:
            if servo.name == "base":
                self.base_target = servo.angle
            elif servo.name == "top":
                self.head_target = servo.angle

        led = packet.led
        if led is None:
            return

        target = self._normalize((led.red, led.green, led.blue))
        now = _now_ms()

        if led.action == "flicker":
            self.flicker_active = True
            self.flicker_end = now + led.duration_ms
            self.flicker_color = target
            self.fade_active = False
        elif led.action == "fade":
            # The firmware's fade source defaults to black, not the current
            # color; fr/fg/fb provide an explicit starting point.
            self.fade_start_color = self._normalize(led.from_color)
            self.fade_end_color = target
            self.fade_start = now
            self.fade_duration = led.duration_ms
            self.fade_active = True
            self.flicker_active = False
        else:
            self.led_color = target
            self.flicker_active = False
            self.fade_active = False

    def update(self, dt: float) -> tuple[float, float, tuple[float, float, float]]:
        """Advance the fixture; return (base, head, (r, g, b)) in 0..1 color."""
        step = SMOOTH_SPEED * dt
        self.base_current = approach(self.base_current, self.base_target, step)
        self.head_current = approach(self.head_current, self.head_target, step)

        now = _now_ms()
        color = self.led_color

        if self.flicker_active:
            if now < self.flicker_end:
                on = int(now // FLICKER_HALF_PERIOD_MS) % 2 == 0
                color = self.flicker_color if on else (0.0, 0.0, 0.0)
            else:
                # A finished flicker leaves the LED dark (as in the firmware).
                color = (0.0, 0.0, 0.0)
                self.led_color = color
                self.flicker_active = False
        elif self.fade_active:
            elapsed = now - self.fade_start
            if elapsed >= self.fade_duration:
                color = self.fade_end_color
                self.led_color = color
                self.fade_active = False
            else:
                progress = elapsed / self.fade_duration if self.fade_duration > 0 else 1.0
                eased = progress**4  # EASE_IN_QUART, as used for command fades
                start, end = self.fade_start_color, self.fade_end_color
                color = (
                    start[0] + (end[0] - start[0]) * eased,
                    start[1] + (end[1] - start[1]) * eased,
                    start[2] + (end[2] - start[2]) * eased,
                )

        return self.base_current, self.head_current, color
