from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from .client import ActronTcpClient
from .commands import (
    base_fan_mode,
    set_continuous_fan_command,
    set_fan_mode_command,
    set_master_setpoint_command,
    set_operating_mode_command,
    set_power_command,
    set_zone_mask_command,
    set_zone_on_command,
    set_zone_setpoint_custom_command,
    set_zone_setpoint_spoof_command,
    with_continuous_fan,
)
from .models import DecodedFrame, FanMode, MasterToZone, OperatingMode, SystemState, UltimaState, ZoneToMaster


class ActronController:
    """Stateful high-level API for a TCP-exposed Actron RS485 bus."""

    def __init__(
        self,
        host: str,
        port: int = 4196,
        *,
        write_delay_after_cycle: float = 0.55,
    ) -> None:
        self.client = ActronTcpClient(host, port)
        self.write_delay_after_cycle = write_delay_after_cycle
        self.state: SystemState | None = None
        self.state2: SystemState | None = None
        self.ultima_state: UltimaState | None = None
        self.master_to_zone: dict[int, MasterToZone] = {}
        self.zone_to_master: dict[int, ZoneToMaster] = {}

        self._reader_task: asyncio.Task[None] | None = None
        self._update_event = asyncio.Event()
        self._state_event = asyncio.Event()
        self._cycle_event = asyncio.Event()
        self._write_lock = asyncio.Lock()
        self._connection_lock = asyncio.Lock()

    @property
    def latest_state(self) -> SystemState | None:
        return self.state or self.state2

    @property
    def zone_mask(self) -> int | None:
        state = self.latest_state
        return None if state is None else state.zone_mask

    async def start(self) -> None:
        async with self._connection_lock:
            await self._start_unlocked()

    async def _start_unlocked(self) -> None:
        if self._reader_task is not None and not self._reader_task.done():
            return
        if self._reader_task is not None:
            await self._consume_reader_result()
            self._reader_task = None
            await self.client.close()
        self._reader_task = None
        await self.client.connect()
        self._reader_task = asyncio.create_task(self._read_loop())

    async def stop(self) -> None:
        async with self._connection_lock:
            await self._stop_unlocked()

    async def _stop_unlocked(self) -> None:
        if self._reader_task is not None:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass
            except OSError:
                pass
            self._reader_task = None
        await self.client.close()

    async def reconnect(self) -> None:
        async with self._connection_lock:
            await self._stop_unlocked()
            await self._start_unlocked()

    async def frames(self) -> AsyncIterator[DecodedFrame]:
        async for frame in self.client.decoded_frames():
            self._remember(frame)
            yield frame

    async def wait_for_state(self, timeout: float = 8.0) -> SystemState:
        await self.start()
        if self.latest_state is not None:
            return self.latest_state
        await asyncio.wait_for(self._state_event.wait(), timeout=timeout)
        state = self.latest_state
        if state is None:
            raise TimeoutError("no Actron state frame received")
        return state

    async def refresh(self, timeout: float = 8.0) -> SystemState:
        await self.start()
        self._state_event.clear()
        await asyncio.wait_for(self._state_event.wait(), timeout=timeout)
        state = self.latest_state
        if state is None:
            raise TimeoutError("no Actron state frame received")
        return state

    async def refresh_full_state(self, timeout: float = 8.0) -> SystemState:
        """Wait for the next full system state frame from the bus."""

        await self.start()
        previous_state = self.state
        try:
            return await self._wait_for_full_state_after(previous_state, timeout)
        except (OSError, TimeoutError):
            await self.reconnect()
            return await self._wait_for_full_state_after(self.state, timeout)

    async def _wait_for_full_state_after(self, previous_state: SystemState | None, timeout: float) -> SystemState:
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            self._state_event.clear()
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise TimeoutError("no full Actron state frame received")
            await asyncio.wait_for(self._state_event.wait(), timeout=remaining)
            if self.state is not None and self.state is not previous_state:
                return self.state

    async def write_command(self, data: bytes, *, after_cycle: bool = True) -> None:
        await self.start()
        async with self._write_lock:
            try:
                if after_cycle:
                    self._cycle_event.clear()
                    await asyncio.wait_for(self._cycle_event.wait(), timeout=10)
                    await asyncio.sleep(self.write_delay_after_cycle)
                await self.client.write(data)
            except (OSError, TimeoutError):
                await self.reconnect()
                raise

    async def set_power(self, on: bool) -> None:
        state = await self.wait_for_state()
        command = set_power_command(state.operating_mode, on)
        if command is not None:
            await self.write_command(command)

    async def set_operating_mode(self, mode: OperatingMode | str | int) -> None:
        await self.write_command(set_operating_mode_command(mode))

    async def set_mode(self, mode: OperatingMode | str | int) -> None:
        await self.set_operating_mode(mode)

    async def set_heat(self) -> None:
        await self.set_operating_mode(OperatingMode.HEAT)

    async def set_cool(self) -> None:
        await self.set_operating_mode(OperatingMode.COOL)

    async def set_auto(self) -> None:
        await self.set_operating_mode(OperatingMode.AUTO)

    async def set_fan_only(self) -> None:
        await self.set_operating_mode(OperatingMode.FAN_ONLY)

    async def set_master_setpoint(self, temperature: float) -> None:
        await self.write_command(set_master_setpoint_command(temperature))

    async def set_temperature(self, temperature: float) -> None:
        await self.set_master_setpoint(temperature)

    async def set_fan_mode(self, fan_mode: FanMode | str, *, preserve_continuous: bool = True) -> None:
        if preserve_continuous:
            state = await self.wait_for_state()
            fan_mode = with_continuous_fan(base_fan_mode(fan_mode), state.continuous_fan)
        await self.write_command(set_fan_mode_command(fan_mode))

    async def set_fan_speed(self, fan_mode: FanMode | str, *, preserve_continuous: bool = True) -> None:
        await self.set_fan_mode(fan_mode, preserve_continuous=preserve_continuous)

    async def set_continuous_fan(self, on: bool) -> None:
        state = await self.wait_for_state()
        await self.write_command(set_continuous_fan_command(state.fan_mode, on))

    async def set_zone_mask(self, mask: int) -> None:
        await self.write_command(set_zone_mask_command(mask))

    async def set_zone_on(self, zone: int, on: bool) -> None:
        state = await self.wait_for_state()
        await self.write_command(set_zone_on_command(state.zone_mask, zone, on))

    async def set_zone_setpoint_custom(self, zone: int, temperature: float, *, adjust_master: bool = False) -> None:
        await self.write_command(set_zone_setpoint_custom_command(zone, temperature, adjust_master))

    async def set_zone_setpoint_spoof(self, zone: int, temperature: float) -> None:
        await self.start()
        message = self.master_to_zone.get(zone)
        if message is None:
            await self._wait_for_master_to_zone(zone)
            message = self.master_to_zone[zone]
        await self.write_command(set_zone_setpoint_spoof_command(message, temperature))

    async def _wait_for_master_to_zone(self, zone: int, timeout: float = 8.0) -> None:
        deadline = asyncio.get_running_loop().time() + timeout
        while zone not in self.master_to_zone:
            self._update_event.clear()
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise TimeoutError(f"no master-to-zone frame observed for zone {zone}")
            await asyncio.wait_for(self._update_event.wait(), timeout=remaining)

    async def _read_loop(self) -> None:
        async for frame in self.client.decoded_frames():
            self._remember(frame)

    async def _consume_reader_result(self) -> None:
        if self._reader_task is None:
            return
        try:
            await self._reader_task
        except asyncio.CancelledError:
            pass
        except OSError:
            pass

    def _remember(self, decoded: DecodedFrame) -> None:
        payload = decoded.payload
        if isinstance(payload, SystemState):
            if payload.source == "state":
                self.state = payload
            else:
                self.state2 = payload
            self._state_event.set()
            self._update_event.set()
        elif isinstance(payload, UltimaState):
            self.ultima_state = payload
            self._cycle_event.set()
            self._update_event.set()
        elif isinstance(payload, MasterToZone):
            self.master_to_zone[payload.zone] = payload
            self._update_event.set()
        elif isinstance(payload, ZoneToMaster):
            self.zone_to_master[payload.zone] = payload
            self._update_event.set()

    async def __aenter__(self) -> ActronController:
        await self.start()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.stop()
