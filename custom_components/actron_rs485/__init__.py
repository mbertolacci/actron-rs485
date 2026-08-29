from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant

from ._library import ensure_local_library_path
from .const import DEFAULT_NAME, DEFAULT_PORT, PLATFORMS
from .coordinator import ActronRs485Coordinator

ensure_local_library_path()

from actron_rs485_tcp import ActronController  # noqa: E402

ActronRs485ConfigEntry = ConfigEntry[ActronRs485Coordinator]


async def async_setup_entry(hass: HomeAssistant, entry: ActronRs485ConfigEntry) -> bool:
    """Set up Actron RS485 from a config entry."""

    host = entry.data[CONF_HOST]
    port = entry.data.get(CONF_PORT, DEFAULT_PORT)
    name = entry.data.get(CONF_NAME, DEFAULT_NAME)

    controller = ActronController(host, port)
    coordinator = ActronRs485Coordinator(hass, entry, controller, name)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ActronRs485ConfigEntry) -> bool:
    """Unload an Actron RS485 config entry."""

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    await entry.runtime_data.async_shutdown()

    return unload_ok
