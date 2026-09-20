from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from ._library import ensure_local_library_path

ensure_local_library_path()

from actron_rs485_tcp import ActronController, FanMode, OperatingMode, SystemState  # noqa: E402
from actron_rs485_tcp.commands import base_fan_mode, coerce_fan_mode, coerce_operating_mode  # noqa: E402

_LOGGER = logging.getLogger(__name__)

OFF_TO_ON_MODE = {
    OperatingMode.OFF: OperatingMode.FAN_ONLY,
    OperatingMode.OFF_AUTO: OperatingMode.AUTO,
    OperatingMode.OFF_COOL: OperatingMode.COOL,
    OperatingMode.OFF_HEAT: OperatingMode.HEAT,
}
ON_TO_OFF_MODE = {
    OperatingMode.FAN_ONLY: OperatingMode.OFF,
    OperatingMode.AUTO: OperatingMode.OFF_AUTO,
    OperatingMode.COOL: OperatingMode.OFF_COOL,
    OperatingMode.HEAT: OperatingMode.OFF_HEAT,
}


class ActronRs485Coordinator(DataUpdateCoordinator[SystemState]):
    """Coordinate Actron RS485 state and commands."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, controller: ActronController, name: str) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=name,
            config_entry=entry,
            update_interval=timedelta(seconds=5),
        )
        self.controller = controller
        self._climate_assumed = False
        self._assumed_zones: set[int] = set()
        self._assumption_generation = 0

    async def _async_update_data(self) -> SystemState:
        try:
            return await self.controller.refresh_full_state(timeout=10)
        except Exception as exc:
            raise UpdateFailed(f"Unable to update Actron RS485 state: {exc}") from exc

    @property
    def climate_assumed(self) -> bool:
        return self._climate_assumed

    def is_zone_assumed(self, zone: int) -> bool:
        return zone in self._assumed_zones

    async def async_shutdown(self) -> None:
        await self.controller.stop()

    async def async_set_power(self, on: bool) -> None:
        state = await self._current_state()
        predicted = self._predict_power(state, on)
        await self.controller.set_power(on)
        if predicted is not None:
            self._assume_state(predicted, climate=True)

    async def async_set_operating_mode(self, mode: OperatingMode | str) -> None:
        mode = coerce_operating_mode(mode)
        state = await self._current_state()
        await self.controller.set_operating_mode(mode)
        self._assume_state(replace(state, operating_mode=mode), climate=True)

    async def async_set_temperature(self, temperature: float) -> None:
        state = await self._current_state()
        await self.controller.set_master_setpoint(temperature)
        self._assume_state(replace(state, setpoint=temperature), climate=True)

    async def async_set_fan_mode(self, fan_mode: FanMode | str) -> None:
        fan_mode = coerce_fan_mode(fan_mode)
        state = await self._current_state()
        await self.controller.set_fan_mode(fan_mode, preserve_continuous=False)
        self._assume_state(
            replace(
                state,
                fan_mode=base_fan_mode(fan_mode),
                continuous_fan=fan_mode.is_continuous,
            ),
            climate=True,
        )

    async def async_set_zone_on(self, zone: int, on: bool) -> None:
        state = await self._current_state()
        zones_on = list(state.zones_on)
        zones_on[zone - 1] = on
        await self.controller.set_zone_on(zone, on)
        self._assume_state(replace(state, zones_on=tuple(zones_on)), zones={zone})

    async def _current_state(self) -> SystemState:
        if self.data is not None:
            return self.data
        return await self.controller.wait_for_state()

    def _predict_power(self, state: SystemState, on: bool) -> SystemState | None:
        if not isinstance(state.operating_mode, OperatingMode):
            return None
        mode = OFF_TO_ON_MODE.get(state.operating_mode) if on else ON_TO_OFF_MODE.get(state.operating_mode)
        if mode is None:
            return None
        return replace(state, operating_mode=mode)

    def _assume_state(
        self,
        state: SystemState,
        *,
        climate: bool = False,
        zones: set[int] | None = None,
    ) -> None:
        self._assumption_generation += 1
        generation = self._assumption_generation
        self._climate_assumed = self._climate_assumed or climate
        if zones:
            self._assumed_zones.update(zones)
        self.controller.state = state
        self.async_set_updated_data(state)
        self.hass.async_create_task(self._async_confirm_assumed_state(generation))

    async def _async_confirm_assumed_state(self, generation: int) -> None:
        await self.async_request_refresh()
        if generation == self._assumption_generation and self.last_update_success:
            self._clear_assumed_state()

    def _clear_assumed_state(self) -> None:
        if not self._climate_assumed and not self._assumed_zones:
            return
        self._climate_assumed = False
        self._assumed_zones.clear()
        self.async_update_listeners()
