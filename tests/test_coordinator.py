"""Home Assistant entity behaviour with a local TCP bridge and recorded frames."""

import asyncio
import unittest
from unittest.mock import MagicMock

from custom_components.actron_rs485.climate import ActronRs485Climate
from custom_components.actron_rs485.coordinator import ActronController, ActronRs485Coordinator
from custom_components.actron_rs485.switch import ActronRs485ZoneSwitch

STATE = bytes.fromhex("a0 23 2b 27 2b 2a 27 27 27 27 27 23 00 a9 27 0a 00 c4 4f 33 15 50 be")
CYCLE = bytes.fromhex(
    "e0 00 8c b6 a0 b0 81 80 80 27 2b 2a 27 27 27 27 27 3f 3f 06 23 0e 14 00 00 00 08 00 00 01 ff f9"
)


class CoordinatorTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        connections = asyncio.Queue()
        server = await asyncio.start_server(lambda r, w: connections.put_nowait((r, w)), "127.0.0.1", 0)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        self.controller = ActronController(*server.sockets[0].getsockname(), write_delay_after_cycle=0)
        hass = MagicMock(loop=asyncio.get_running_loop(), is_stopping=False)
        entry = MagicMock(entry_id="test", title="AC", pref_disable_polling=False)
        self.coordinator = co = ActronRs485Coordinator(hass, entry, self.controller, "AC")
        self.climate = ActronRs485Climate(co, entry)
        self.zone2 = ActronRs485ZoneSwitch(co, entry, 2)
        self.zone3 = ActronRs485ZoneSwitch(co, entry, 3)
        self.changed = asyncio.Event()
        self.addCleanup(co.async_add_listener(self.changed.set))
        self.addAsyncCleanup(co.async_shutdown)
        async with asyncio.timeout(2):
            refresh = asyncio.create_task(co.async_refresh())
            self.reader, self.writer = await connections.get()
            self.addCleanup(self.writer.close)
            self.writer.write(STATE)
            await refresh
        self.assertTrue(self.zone2.is_on)
        self.assertFalse(self.zone3.is_on)

    async def report(self, mask, setpoint=19.5):
        frame = bytearray(STATE)
        frame[11] = mask
        frame[14] = int(setpoint * 2)
        self.changed.clear()
        self.writer.write(frame)
        await self.changed.wait()

    async def test_zone_presentation_during_refresh(self):
        async with asyncio.timeout(2):
            self.changed.clear()
            first = asyncio.create_task(self.zone3.async_turn_on())
            await self.changed.wait()
            self.assertTrue(self.zone3.is_on)
            self.assertTrue(self.zone3.assumed_state)
            self.assertFalse(self.zone2.assumed_state)
            self.changed.clear()
            second = asyncio.create_task(self.zone2.async_turn_off())
            await self.changed.wait()
            self.assertFalse(self.zone2.is_on)
            self.assertFalse(self.climate.assumed_state)
            refresh = asyncio.create_task(self.coordinator.async_refresh())
            await self.report(0x23, 21)
            await refresh
            self.assertEqual(self.climate.target_temperature, 21)
            self.assertEqual(self.coordinator.data.zone_mask, 0x25)
            self.assertEqual(self.controller.zone_mask, 0x23)
            self.writer.write(CYCLE)
            await asyncio.gather(first, second)
            self.assertEqual(await self.reader.readexactly(2), bytes.fromhex("3d 25"))
            await self.report(0x27)
            self.assertFalse(self.zone3.assumed_state)
            self.assertTrue(self.zone2.assumed_state)
            self.assertFalse(self.zone2.is_on)
            await self.report(0x27)
            self.assertTrue(self.zone2.is_on)
            self.assertFalse(self.zone2.assumed_state)

    async def test_temperature_taps_and_disconnect(self):
        async with asyncio.timeout(2):
            taps = []
            for target in (20, 20.5, 21):
                self.changed.clear()
                taps.append(asyncio.create_task(self.climate.async_set_temperature(temperature=target)))
                await self.changed.wait()
                self.assertEqual(self.climate.target_temperature, target)
                self.assertTrue(self.climate.assumed_state)
            self.writer.write(CYCLE)
            await asyncio.gather(*taps)
            self.assertEqual(await self.reader.readexactly(2), bytes.fromhex("3a 2a"))
            await self.report(0x27, 21)
            self.assertFalse(self.climate.assumed_state)
            self.assertTrue(self.zone3.is_on)
            self.changed.clear()
            pending = asyncio.create_task(self.zone3.async_turn_off())
            await self.changed.wait()
            self.writer.close()
            with self.assertRaises(ConnectionError):
                await pending
            self.assertFalse(self.zone3.assumed_state)
            self.assertTrue(self.zone3.is_on)
