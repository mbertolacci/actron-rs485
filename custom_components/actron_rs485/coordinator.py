from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from ._library import ensure_local_library_path

ensure_local_library_path()

from actron_rs485_tcp import ActronController, FanMode, OperatingMode, SystemState  # noqa: E402

_LOGGER = logging.getLogger(__name__)


class ActronRs485Coordinator(DataUpdateCoordinator[SystemState]):
    """Publish pending controls over real bus reports and watch for silence."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, controller: ActronController, name: str) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=name,
            config_entry=entry,
            update_interval=timedelta(seconds=5),
        )
        self.controller = controller
        self.controller.on_state_change = self._state_changed
        self._last_report: SystemState | None = None

    @callback
    def _state_changed(self) -> None:
        report = self.controller.state
        desired = self.controller.desired_state
        if report is None or desired is None:
            return
        if report is not self._last_report:
            # Only actual A0 traffic resets the silence watchdog.
            self._last_report = report
            self.async_set_updated_data(desired)
        else:
            self.data = desired
            self.async_update_listeners()

    async def _async_update_data(self) -> SystemState:
        try:
            report = await self.controller.refresh_full_state(timeout=10)
        except Exception as exc:
            raise UpdateFailed(f"Unable to update Actron RS485 state: {exc}") from exc
        return self.controller.desired_state or report

    @property
    def climate_assumed(self) -> bool:
        return self.controller.climate_pending

    def is_zone_assumed(self, zone: int) -> bool:
        return self.controller.zone_pending(zone)

    async def async_shutdown(self) -> None:
        self.controller.on_state_change = None
        await super().async_shutdown()
        await self.controller.stop()

    async def async_set_power(self, on: bool) -> None:
        await self.controller.set_power(on)

    async def async_set_operating_mode(self, mode: OperatingMode | str) -> None:
        await self.controller.set_operating_mode(mode)

    async def async_set_temperature(self, temperature: float) -> None:
        await self.controller.set_master_setpoint(temperature)

    async def async_set_fan_mode(self, fan_mode: FanMode | str) -> None:
        await self.controller.set_fan_mode(fan_mode, preserve_continuous=False)

    async def async_set_zone_on(self, zone: int, on: bool) -> None:
        await self.controller.set_zone_on(zone, on)
