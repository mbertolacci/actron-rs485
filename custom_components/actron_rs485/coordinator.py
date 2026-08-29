from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from ._library import ensure_local_library_path

ensure_local_library_path()

from actron_rs485_tcp import ActronController, FanMode, OperatingMode, SystemState  # noqa: E402

_LOGGER = logging.getLogger(__name__)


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

    async def _async_update_data(self) -> SystemState:
        try:
            return await self.controller.refresh(timeout=10)
        except Exception as exc:
            raise UpdateFailed(f"Unable to update Actron RS485 state: {exc}") from exc

    async def async_shutdown(self) -> None:
        await self.controller.stop()

    async def async_set_power(self, on: bool) -> None:
        await self.controller.set_power(on)
        await self.async_request_refresh()

    async def async_set_operating_mode(self, mode: OperatingMode | str) -> None:
        await self.controller.set_operating_mode(mode)
        await self.async_request_refresh()

    async def async_set_temperature(self, temperature: float) -> None:
        await self.controller.set_master_setpoint(temperature)
        await self.async_request_refresh()

    async def async_set_fan_mode(self, fan_mode: FanMode | str) -> None:
        await self.controller.set_fan_mode(fan_mode, preserve_continuous=False)
        await self.async_request_refresh()

    async def async_set_zone_on(self, zone: int, on: bool) -> None:
        await self.controller.set_zone_on(zone, on)
        await self.async_request_refresh()
