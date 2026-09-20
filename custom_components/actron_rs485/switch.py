from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import ActronRs485Coordinator
from .entity import ActronRs485Entity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Actron RS485 zone switches."""

    coordinator: ActronRs485Coordinator = entry.runtime_data
    async_add_entities([ActronRs485ZoneSwitch(coordinator, entry, zone) for zone in range(1, 9)])


class ActronRs485ZoneSwitch(ActronRs485Entity, SwitchEntity):
    """Switch entity for an Actron zone."""

    def __init__(self, coordinator: ActronRs485Coordinator, entry: ConfigEntry, zone: int) -> None:
        super().__init__(coordinator, entry)
        self.zone = zone
        self._attr_unique_id = f"{entry.entry_id}_zone_{zone}"
        self._attr_name = f"Zone {zone}"

    @property
    def is_on(self) -> bool | None:
        state = self.coordinator.data
        if state is None:
            return None
        return state.zones_on[self.zone - 1]

    @property
    def assumed_state(self) -> bool:
        return self.coordinator.is_zone_assumed(self.zone)

    async def async_turn_on(self, **kwargs: object) -> None:
        await self.coordinator.async_set_zone_on(self.zone, True)

    async def async_turn_off(self, **kwargs: object) -> None:
        await self.coordinator.async_set_zone_on(self.zone, False)
