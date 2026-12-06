import unittest

from simulator.protocol import Limits, Packet, parse_packet


def parse(text: str, limits: Limits | None = None) -> Packet:
    packet = parse_packet(text, limits)
    assert packet is not None
    return packet


def led(packet: Packet):
    assert packet.led is not None
    return packet.led


class ParsePacketTests(unittest.TestCase):
    def test_full_packet(self):
        packet = parse("1;bS=45;tS=90;r=255;g=128;b=0")
        self.assertEqual(packet.packet_id, 1)
        self.assertEqual(
            [(servo.name, servo.angle) for servo in packet.servos],
            [("base", 45.0), ("top", 90.0)],
        )
        channel = led(packet)
        self.assertEqual((channel.red, channel.green, channel.blue), (255, 128, 0))
        self.assertEqual(channel.action, "set")

    def test_values_are_clamped_to_limits(self):
        limits = Limits(servo_min_angle=-30, servo_max_angle=120, led_max_value=100)
        packet = parse("2;bS=999;tS=-999;r=999;g=-5;b=50", limits)
        self.assertEqual([servo.angle for servo in packet.servos], [120.0, -30.0])
        channel = led(packet)
        self.assertEqual((channel.red, channel.green, channel.blue), (100, 0, 50))

    def test_last_effect_key_wins(self):
        fade = led(parse("3;r=1;g=2;b=3;fa=1000;fl=500"))
        flicker = led(parse("4;r=1;g=2;b=3;fl=500;fa=1000"))
        self.assertEqual(fade.action, "flicker")
        self.assertEqual(fade.duration_ms, 500)
        self.assertEqual(flicker.action, "fade")
        self.assertEqual(flicker.duration_ms, 1000)

    def test_fade_source_defaults_to_black(self):
        self.assertEqual(led(parse("5;r=10;g=20;b=30;fa=250")).from_color, (0, 0, 0))

    def test_negative_durations_become_zero(self):
        self.assertEqual(led(parse("6;r=1;g=2;b=3;fl=-50")).duration_ms, 0)

    def test_non_numeric_values_become_zero(self):
        packet = parse("7;bS=nope;r=abc;g=12xyz;b=4")
        self.assertEqual(packet.servos[0].angle, 0.0)
        channel = led(packet)
        self.assertEqual((channel.red, channel.green, channel.blue), (0, 12, 4))

    def test_malformed_packets_are_rejected(self):
        for text in ("", "\r\n", "-1;bS=10", "abc;bS=10", "12a;bS=10", "²;bS=10"):
            with self.subTest(text=text):
                self.assertIsNone(parse_packet(text))

    def test_stray_tokens_and_crlf(self):
        packet = parse("8;bS=10;garbage;r=1;g=2;b=3\r\n")
        self.assertEqual(packet.packet_id, 8)
        channel = led(packet)
        self.assertEqual((channel.red, channel.green, channel.blue), (1, 2, 3))

    def test_servo_and_led_are_independent(self):
        servos = parse("9;tS=60")
        led_only = parse("10;r=5;g=6;b=7")
        self.assertEqual(len(servos.servos), 1)
        self.assertIsNone(servos.led)
        self.assertEqual(led_only.servos, ())
        self.assertIsNotNone(led_only.led)


if __name__ == "__main__":
    unittest.main()
