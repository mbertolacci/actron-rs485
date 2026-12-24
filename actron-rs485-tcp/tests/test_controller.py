"""Drive the real controller with recorded frames and an in-memory TCP peer."""

import asyncio
import unittest
from dataclasses import replace
from unittest.mock import AsyncMock

from actron_rs485_tcp import ActronController, FanMode, FrameDecoder, OperatingMode, decode_frame
from test_protocol import CAPTURE_PREFIX

FRAMES = FrameDecoder().feed(CAPTURE_PREFIX)
REPORT = decode_frame(FRAMES[0])
CYCLE = decode_frame(FRAMES[-1])


class ControllerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.controller = c = ActronController("offline", write_delay_after_cycle=0)
        self.frames = asyncio.Queue()

        async def read():
            while (frame := await self.frames.get()) is not None:
                yield frame

        c.client.decoded_frames = read
        c.client.connect = AsyncMock()
        c.client.write = AsyncMock()
        self.addAsyncCleanup(c.stop)
        await c.start()
        self.report()

    def report(self, **changes):
        self.controller._remember(replace(REPORT, payload=replace(REPORT.payload, **changes)))

    async def queue(self, *commands):
        tasks = [asyncio.create_task(cmd) for cmd in commands]
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        return tasks

    async def send(self, *tasks):
        self.controller._remember(CYCLE)
        async with asyncio.timeout(1):
            await asyncio.gather(*tasks)

    @property
    def writes(self):
        return [call.args[0].hex(" ") for call in self.controller.client.write.await_args_list]

    async def test_zone_merge_and_wall_changes(self):
        c = self.controller
        tasks = await self.queue(c.set_zone_on(3, True), c.set_zone_on(2, False))
        self.assertEqual(c.zone_mask, 0x23)
        self.assertEqual(c.desired_state.zone_mask, 0x25)
        self.assertEqual(self.writes, [])
        # Even matching reports before transmission cannot confirm a request.
        self.report(zones_on=c.desired_state.zones_on)
        self.report()
        self.report(zones_on=(True, True, False, True, False, True, False, False))
        self.assertTrue(c.zone_pending(3))
        self.assertEqual(c.desired_state.zone_mask, 0x2D)
        await self.send(*tasks)
        self.assertEqual(self.writes, ["3d 2d"])
        self.report(zones_on=(True, True, True, True, False, True, False, False))
        self.assertFalse(c.zone_pending(3))
        self.assertTrue(c.zone_pending(2))
        self.assertEqual(c.desired_state.zone_mask, 0x2D)
        self.report(zones_on=c.desired_state.zones_on)
        self.assertFalse(c.zone_pending(2))

    async def test_newer_request_during_drain(self):
        c = self.controller
        drain = asyncio.Event()
        started = asyncio.Event()

        async def write(data):
            started.set()
            await drain.wait()

        c.client.write.side_effect = write
        first, = await self.queue(c.set_zone_on(3, True))
        c._remember(CYCLE)
        await asyncio.wait_for(started.wait(), timeout=1)
        confirmation = c.desired_state.zones_on
        second, = await self.queue(c.set_zone_on(3, False))
        self.report(zones_on=confirmation)
        drain.set()
        await first
        self.assertTrue(c.zone_pending(3))
        self.assertEqual(c.desired_state.zone_mask, 0x23)
        await self.send(second)
        self.assertEqual(self.writes, ["3d 27", "3d 23"])
        self.report()
        self.assertFalse(c.zone_pending(3))

    async def test_stale_report_between_writes(self):
        c = self.controller
        await self.send(*await self.queue(c.set_zone_on(3, True)))
        self.report()
        await self.send(*await self.queue(c.set_zone_on(2, False)))
        self.assertEqual(self.writes, ["3d 27", "3d 25"])
        self.report()
        self.assertFalse(c.zone_pending(3))
        self.assertTrue(c.zone_pending(2))
        self.assertEqual(c.desired_state.zone_mask, 0x21)

    async def test_latest_temperature_and_expiry_only_on_full_reports(self):
        c = self.controller
        tasks = await self.queue(*(c.set_temperature(t) for t in (20, 20.5, 21)))
        await self.send(*tasks)
        self.assertEqual(self.writes, ["3a 2a"])
        self.report(source="state2")
        self.report(temperature=20.3)
        self.assertEqual(c.desired_state.setpoint, 21)
        self.assertEqual(c.desired_state.temperature, 20.3)
        self.report()
        self.assertFalse(c.climate_pending)
        self.assertEqual(c.desired_state.setpoint, 19.5)

    async def test_mode_and_fan_in_separate_slots(self):
        c = self.controller
        mode = await self.queue(c.set_cool(), c.set_power(False))
        fan = await self.queue(c.set_fan_speed("low"), c.set_continuous_fan(True), c.set_fan_speed("high"))
        self.assertEqual(c.desired_state.operating_mode, OperatingMode.OFF_COOL)
        self.assertEqual(c.desired_state.fan_mode, FanMode.HIGH)
        self.assertTrue(c.desired_state.continuous_fan)
        await self.send(*mode)
        self.assertEqual(self.writes, ["3c 02"])
        self.report(operating_mode=OperatingMode.OFF_COOL)
        self.assertTrue(c.climate_pending)
        await self.send(*fan)
        self.assertEqual(self.writes, ["3c 02", "3b 07"])
        self.report(fan_mode=FanMode.HIGH, continuous_fan=True)
        self.assertFalse(c.climate_pending)

    async def test_failed_write_drops_all_groups_and_recovers(self):
        c = self.controller
        # Force recovery to yield during close, as it does on real TCP.
        async def close():
            await asyncio.sleep(0)

        c.client.close = close
        c.client.write.side_effect = OSError("lost bridge")
        tasks = await self.queue(c.set_zone_on(3, True), c.set_temperature(21))
        c._remember(CYCLE)
        async with asyncio.timeout(1):
            errors = await asyncio.gather(*tasks, return_exceptions=True)
        self.assertTrue(all(isinstance(e, OSError) for e in errors), errors)
        self.assertEqual(str(errors[0]), "lost bridge")
        self.assertFalse(c.climate_pending)
        self.assertFalse(c.zone_pending(3))
        self.assertEqual(c.client.connect.await_count, 2)
        c.client.write.side_effect = None
        self.report()
        await self.send(*await self.queue(c.set_zone_on(2, False)))
        self.assertEqual(self.writes, ["3d 27", "3d 21"])

    async def test_no_replay_after_reconnecting_silent_bridge(self):
        c = self.controller
        await self.send(*await self.queue(c.set_zone_on(3, True)))
        queued, = await self.queue(c.set_temperature(21))
        await c.reconnect()
        with self.assertRaises(ConnectionError):
            await queued
        self.assertIsNone(c.latest_state)
        self.report()
        self.assertFalse(c.zone_pending(3))
        self.assertFalse(c.climate_pending)
        await self.send(*await self.queue(c.set_zone_on(2, False)))
        self.assertEqual(self.writes, ["3d 27", "3d 21"])

    async def test_invalid_input_does_not_replace_pending_change(self):
        c = self.controller
        tasks = await self.queue(c.set_temperature(20))
        with self.assertRaises(ValueError):
            await c.set_temperature(20.1)
        with self.assertRaises(ValueError):
            await c.set_zone_on(9, True)
        self.assertEqual(c.desired_state.setpoint, 20)
        await self.send(*tasks)
        self.assertEqual(self.writes, ["3a 28"])

    async def test_command_waiting_for_first_report_cannot_cross_reconnect(self):
        c = self.controller
        await c.reconnect()
        task, = await self.queue(c.set_zone_on(3, True))
        await c.reconnect()
        self.report()
        with self.assertRaises(ConnectionError):
            await asyncio.wait_for(task, timeout=1)
        self.assertFalse(c.zone_pending(3))
        self.assertEqual(self.writes, [])

    async def test_fan_only_failure_leaves_zone_request_intact(self):
        c = self.controller
        fan, zone = await self.queue(c.set_continuous_fan(True), c.set_zone_on(3, True))
        self.report(fan_mode=FanMode.UNKNOWN)
        with self.assertRaises(ValueError):
            await self.send(fan)
        self.assertFalse(c.climate_pending)
        await self.send(zone)
        self.assertEqual(self.writes, ["3d 27"])

    async def test_disconnect_cancels_waiting_writes(self):
        c = self.controller
        tasks = await self.queue(c.set_zone_on(3, True), c.set_zone_on(4, True), c.set_heat())
        self.frames.put_nowait(None)
        async with asyncio.timeout(1):
            errors = await asyncio.gather(*tasks, return_exceptions=True)
        self.assertTrue(all(isinstance(e, ConnectionError) for e in errors), errors)
        self.assertIsNone(c.desired_state)
        await c.start()
        self.report()
        self.assertEqual(c.desired_state.zone_mask, 0x23)
        self.assertEqual(self.writes, [])
