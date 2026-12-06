import unittest
from unittest.mock import patch

from simulator.fixture_state import FixtureState
from simulator.protocol import LedCommand, Limits, Packet, ServoCommand


def led_packet(**kwargs):
    return Packet(
        1,
        (),
        LedCommand(
            red=kwargs.get("red", 0),
            green=kwargs.get("green", 0),
            blue=kwargs.get("blue", 0),
            action=kwargs.get("action", "set"),
            duration_ms=kwargs.get("duration_ms", 0),
            from_color=kwargs.get("from_color", (0, 0, 0)),
        ),
    )


class FixtureStateTests(unittest.TestCase):
    def test_servo_targets_are_independent(self):
        state = FixtureState()
        state.apply(Packet(1, (ServoCommand("base", 45),)))
        self.assertEqual(state.base_target, 45.0)
        self.assertEqual(state.head_target, 90.0)

    def test_color_is_normalized_by_limits(self):
        state = FixtureState(Limits(led_max_value=100))
        state.apply(led_packet(red=50, green=100, blue=200))
        self.assertEqual(state.led_color, (0.5, 1.0, 1.0))

    def test_plain_color_cancels_running_effects(self):
        state = FixtureState()
        with patch("simulator.fixture_state._now_ms", return_value=1000.0):
            state.apply(led_packet(red=255, action="fade", duration_ms=5000))
            state.apply(led_packet(green=255))
        self.assertFalse(state.fade_active)
        self.assertFalse(state.flicker_active)
        self.assertEqual(state.led_color, (0.0, 1.0, 0.0))

    def test_flicker_half_period_and_end_state(self):
        state = FixtureState()
        with patch("simulator.fixture_state._now_ms", return_value=1000.0):
            state.apply(led_packet(red=255, action="flicker", duration_ms=100))
        with patch("simulator.fixture_state._now_ms", return_value=1010.0):
            _base, _head, color = state.update(0.01)
        self.assertEqual(color, (1.0, 0.0, 0.0))
        with patch("simulator.fixture_state._now_ms", return_value=1035.0):
            _base, _head, color = state.update(0.01)
        self.assertEqual(color, (0.0, 0.0, 0.0))
        with patch("simulator.fixture_state._now_ms", return_value=1110.0):
            _base, _head, color = state.update(0.01)
        self.assertEqual(color, (0.0, 0.0, 0.0))
        self.assertFalse(state.flicker_active)

    def test_fade_uses_explicit_source_and_quart_easing(self):
        state = FixtureState()
        with patch("simulator.fixture_state._now_ms", return_value=0.0):
            state.apply(
                led_packet(
                    red=255,
                    action="fade",
                    duration_ms=1000,
                    from_color=(0, 0, 255),
                )
            )
        with patch("simulator.fixture_state._now_ms", return_value=500.0):
            _base, _head, color = state.update(0.5)
        # p = 0.5, eased = p^4 = 0.0625
        self.assertAlmostEqual(color[0], 0.0625)
        self.assertAlmostEqual(color[1], 0.0)
        self.assertAlmostEqual(color[2], 0.9375)
        self.assertTrue(state.fade_active)

    def test_fade_completes_on_target(self):
        state = FixtureState()
        with patch("simulator.fixture_state._now_ms", return_value=0.0):
            state.apply(led_packet(red=255, action="fade", duration_ms=100))
        with patch("simulator.fixture_state._now_ms", return_value=200.0):
            _base, _head, color = state.update(0.2)
        self.assertEqual(color, (1.0, 0.0, 0.0))
        self.assertFalse(state.fade_active)
        self.assertEqual(state.led_color, (1.0, 0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
