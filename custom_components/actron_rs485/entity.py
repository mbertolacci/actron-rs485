from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ActronRs485Coordinator


class ActronRs485Entity(CoordinatorEntity[ActronRs485Coordinator]):
    """Base entity for Actron RS485."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ActronRs485Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer="ActronAir",
            model="RS485 TCP bridge",
            name=entry.title,
        )

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data is not None
