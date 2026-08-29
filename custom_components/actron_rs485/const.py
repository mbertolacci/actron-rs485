from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "actron_rs485"
DEFAULT_NAME = "Actron AC"
DEFAULT_PORT = 4196

PLATFORMS = [Platform.CLIMATE, Platform.SWITCH]
