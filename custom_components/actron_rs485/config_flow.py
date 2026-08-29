from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.data_entry_flow import FlowResult

from ._library import ensure_local_library_path
from .const import DEFAULT_NAME, DEFAULT_PORT, DOMAIN

ensure_local_library_path()

from actron_rs485_tcp import ActronController  # noqa: E402


class ActronRs485ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Config flow for Actron RS485."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input[CONF_PORT]
            name = user_input[CONF_NAME].strip() or DEFAULT_NAME

            if self._entry_exists(host, port):
                return self.async_abort(reason="already_configured")
            else:
                try:
                    await _validate_connection(host, port)
                except TimeoutError:
                    errors["base"] = "cannot_connect"
                except OSError:
                    errors["base"] = "cannot_connect"
                except Exception:
                    errors["base"] = "unknown"
                else:
                    return self.async_create_entry(
                        title=name,
                        data={
                            CONF_NAME: name,
                            CONF_HOST: host,
                            CONF_PORT: port,
                        },
                    )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NAME, default=DEFAULT_NAME): str,
                    vol.Required(CONF_HOST): str,
                    vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
                }
            ),
            errors=errors,
        )

    def _entry_exists(self, host: str, port: int) -> bool:
        return any(
            entry.data.get(CONF_HOST) == host and entry.data.get(CONF_PORT) == port
            for entry in self._async_current_entries()
        )


async def _validate_connection(host: str, port: int) -> None:
    controller = ActronController(host, port)
    try:
        async with controller:
            await controller.wait_for_state(timeout=8)
    finally:
        await controller.stop()
