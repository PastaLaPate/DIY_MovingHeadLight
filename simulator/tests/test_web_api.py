import base64
import unittest

from aiohttp.test_utils import TestClient, TestServer
from simulator.device_config import DeviceConfig
from simulator.protocol import Packet
from simulator.web_server import build_app

from simulator import web_server


class WebApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.packets: list[Packet] = []
        self.config = DeviceConfig(http_port=80, udp_port=6455)
        app = build_app(self.config, self.packets.append)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    def _auth_headers(self) -> dict[str, str]:
        credentials = f"{web_server.OTA_USER}:{web_server.OTA_PASS}".encode()
        return {"Authorization": "Basic " + base64.b64encode(credentials).decode()}

    async def test_config_matches_firmware_shape(self):
        response = await self.client.get("/config")
        self.assertEqual(response.status, 200)
        data = await response.json()
        self.assertEqual(data["ports"], {"http": 80, "udp": 6455})
        self.assertEqual(data["pins"]["led_r"], 25)
        self.assertEqual(data["limits"]["led"]["max_value"], 255)
        self.assertEqual(data["limits"]["servo"]["max_angle"], 180)
        self.assertEqual(data["limits"]["servo"]["max_pulse_us"], 2500)

    async def test_reset_counter_is_a_noop(self):
        response = await self.client.post("/resetIndexCounter")
        self.assertEqual(response.status, 200)
        self.assertEqual(await response.text(), "OK (no-op)")

    async def test_index_is_served(self):
        response = await self.client.get("/")
        self.assertEqual(response.status, 200)
        self.assertIn("Moving Head Light", await response.text())

    async def test_update_requires_auth(self):
        response = await self.client.get("/update")
        self.assertEqual(response.status, 401)
        response = await self.client.post("/update", data=b"firmware")
        self.assertEqual(response.status, 401)

    async def test_update_with_auth(self):
        headers = self._auth_headers()
        response = await self.client.get("/update", headers=headers)
        self.assertEqual(response.status, 200)
        response = await self.client.post("/update", headers=headers, data=b"firmware")
        self.assertEqual(response.status, 200)
        self.assertEqual(await response.text(), "OK, rebooting")

    async def test_websocket_greeting_and_commands(self):
        ws = await self.client.ws_connect("/ws")
        greeting = await ws.receive_json()
        self.assertEqual(greeting["message"], "Connected successfully")
        self.assertIn("clientId", greeting)

        await ws.send_str("1;bS=45;r=255;g=0;b=0")
        self.assertEqual(await ws.receive_str(), "applied.")
        self.assertEqual(len(self.packets), 1)
        self.assertEqual(self.packets[0].servos[0].angle, 45)

        await ws.send_str("not a packet")
        self.assertEqual(await ws.receive_str(), "format error.")
        self.assertEqual(len(self.packets), 1)
        await ws.close()


if __name__ == "__main__":
    unittest.main()
