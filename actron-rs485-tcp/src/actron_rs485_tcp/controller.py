from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from typing import Self

from .client import ActronTcpClient
from .commands import (
    base_fan_mode,
    coerce_fan_mode,
    coerce_operating_mode,
    power_mode,
    set_continuous_fan_command,
    set_fan_mode_command,
    set_master_setpoint_command,
    set_zone_mask_command,
    set_zone_setpoint_custom_command,
    set_zone_setpoint_spoof_command,
    validate_zone,
)
from .models import DecodedFrame, FanMode, MasterToZone, OperatingMode, SystemState, UltimaState, ZoneToMaster
from .pending import Change, Group, PendingChanges

_LOGGER = logging.getLogger(__name__)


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
        self._pending = PendingChanges()
        self._queued: dict[Group, asyncio.Task[None]] = {}
        self._writes: set[asyncio.Task[None]] = set()
        self.on_state_change: Callable[[], None] | None = None

    @property
    def desired_state(self) -> SystemState | None:
        """Apply outstanding requests to the latest real report."""
        report = self.latest_state
        return self._pending.apply(report) if report else None

    @property
    def climate_pending(self) -> bool:
        return self._pending.climate_pending

    def zone_pending(self, zone: int) -> bool:
        return zone in self._pending.zones

    def _notify(self) -> None:
        if self.on_state_change:
            try:
                self.on_state_change()
            except Exception:
                _LOGGER.exception("Actron state listener failed")

    def _discard_changes(self) -> None:
        self._pending = PendingChanges()
        self._queued.clear()
        for task in self._writes:
            if task is not asyncio.current_task():
                task.cancel()
        self._notify()

    def _reset_connection(self) -> None:
        self._discard_changes()
        self.state = self.state2 = None
        self._state_event.clear()
        self._cycle_event.clear()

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
        self._reset_connection()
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
        reader = self._reader_task
        await asyncio.wait_for(self._state_event.wait(), timeout=timeout)
        if reader is not self._reader_task:
            raise ConnectionError("Actron connection changed while waiting for state")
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
        reader = self._reader_task
        previous_state = self.state
        try:
            return await self._wait_for_full_state_after(previous_state, timeout)
        except (OSError, TimeoutError):
            async with self._connection_lock:
                if self._reader_task is None:
                    raise ConnectionError("Actron controller stopped") from None
                if self._reader_task is reader:
                    await self._stop_unlocked()
                    await self._start_unlocked()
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

    async def _queue(self, group: Group) -> None:
        """Share one transmission between callers until the actual write slot."""
        if (task := self._queued.get(group)) is None:
            task = asyncio.create_task(self._send_group(group))
            self._queued[group] = task
            self._writes.add(task)
            task.add_done_callback(self._write_done)
        self._notify()
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            if task.cancelled():
                raise ConnectionError("Actron connection closed before write") from None
            raise

    def _write_done(self, task: asyncio.Task[None]) -> None:
        self._writes.discard(task)
        if not task.cancelled():
            task.exception()  # The original caller may have been cancelled.

    async def _send_group(self, group: Group) -> None:
        def prepare() -> bytes:
            # Subsequent requests, including ones during drain(), get a new slot.
            del self._queued[group]
            return self._pending.prepare_write(group, self.latest_state)

        try:
            await self._write(prepare, after_cycle=True)
        except ValueError:
            self._notify()
            raise

    async def write_command(self, data: bytes, *, after_cycle: bool = True) -> None:
        await self.start()
        await self._write(lambda: data, after_cycle)

    async def _write(self, prepare: Callable[[], bytes], after_cycle: bool) -> None:
        reader = self._reader_task
        async with self._write_lock:
            try:
                if after_cycle:
                    self._cycle_event.clear()
                    async with asyncio.timeout(10):
                        await self._cycle_event.wait()
                    await asyncio.sleep(self.write_delay_after_cycle)
                if reader is not self._reader_task or (reader and reader.done()):
                    raise ConnectionError("Actron connection changed before write")
                async with asyncio.timeout(10):
                    await self.client.write(prepare())
            except (OSError, TimeoutError):
                if reader is self._reader_task:
                    # This task is now doing recovery. Reader teardown must
                    # cancel the other writes without cancelling the reconnect.
                    current = asyncio.current_task()
                    if current:
                        self._writes.discard(current)
                    self._discard_changes()
                    await self.reconnect()
                raise

    async def set_power(self, on: bool) -> None:
        await self.wait_for_state()
        state = self.desired_state
        assert state
        mode = power_mode(state.operating_mode, on)
        if mode is not None:
            await self.set_operating_mode(mode)

    async def set_operating_mode(self, mode: OperatingMode | str | int) -> None:
        mode = coerce_operating_mode(mode)
        await self.start()
        self._pending.mode = Change(mode)
        await self._queue("mode")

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
        set_master_setpoint_command(temperature)
        await self.start()
        self._pending.temperature = Change(temperature)
        await self._queue("temperature")

    async def set_temperature(self, temperature: float) -> None:
        await self.set_master_setpoint(temperature)

    async def set_fan_mode(self, fan_mode: FanMode | str, *, preserve_continuous: bool = True) -> None:
        fan_mode = coerce_fan_mode(fan_mode)
        set_fan_mode_command(fan_mode)
        if preserve_continuous:
            await self.wait_for_state()
        else:
            await self.start()
            self._pending.continuous = Change(fan_mode.is_continuous)
        self._pending.speed = Change(base_fan_mode(fan_mode))
        await self._queue("fan")

    async def set_fan_speed(self, fan_mode: FanMode | str, *, preserve_continuous: bool = True) -> None:
        await self.set_fan_mode(fan_mode, preserve_continuous=preserve_continuous)

    async def set_continuous_fan(self, on: bool) -> None:
        await self.wait_for_state()
        state = self.desired_state
        assert state
        set_continuous_fan_command(state.fan_mode, on)
        self._pending.continuous = Change(on)
        await self._queue("fan")

    async def set_zone_mask(self, mask: int) -> None:
        set_zone_mask_command(mask)
        await self.start()
        self._pending.zones = {i + 1: Change(bool(mask & (1 << i))) for i in range(8)}
        await self._queue("zones")

    async def set_zone_on(self, zone: int, on: bool) -> None:
        validate_zone(zone)
        await self.wait_for_state()
        self._pending.zones[zone] = Change(on)
        await self._queue("zones")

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
        try:
            async for frame in self.client.decoded_frames():
                self._remember(frame)
        finally:
            self._reset_connection()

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
                self._pending.reconcile(payload)
                self._notify()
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

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.stop()
