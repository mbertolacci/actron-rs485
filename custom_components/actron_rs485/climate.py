from __future__ import annotations

from typing import Any

from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACAction, HVACMode
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from ._library import ensure_local_library_path
from .coordinator import ActronRs485Coordinator
from .entity import ActronRs485Entity

ensure_local_library_path()

from actron_rs485_tcp import CompressorMode, FanMode, OperatingMode, SystemState  # noqa: E402
from actron_rs485_tcp.commands import with_continuous_fan  # noqa: E402

ATTR_TEMPERATURE = "temperature"

FAN_AUTO = "auto"
FAN_LOW = "low"
FAN_MEDIUM = "medium"
FAN_HIGH = "high"
FAN_LOW_CONTINUOUS = "low_continuous"
FAN_MEDIUM_CONTINUOUS = "medium_continuous"
FAN_HIGH_CONTINUOUS = "high_continuous"
FAN_AUTO_CONTINUOUS = "auto_continuous"

ACTRON_TO_HVAC_MODE = {
    OperatingMode.HEAT: HVACMode.HEAT,
    OperatingMode.COOL: HVACMode.COOL,
    OperatingMode.AUTO: HVACMode.AUTO,
    OperatingMode.FAN_ONLY: HVACMode.FAN_ONLY,
}

HVAC_TO_ACTRON_MODE = {
    HVACMode.HEAT: OperatingMode.HEAT,
    HVACMode.COOL: OperatingMode.COOL,
    HVACMode.AUTO: OperatingMode.AUTO,
    HVACMode.FAN_ONLY: OperatingMode.FAN_ONLY,
}

ACTRON_TO_FAN_MODE = {
    FanMode.LOW: FAN_LOW,
    FanMode.MEDIUM: FAN_MEDIUM,
    FanMode.HIGH: FAN_HIGH,
    FanMode.ESP: FAN_AUTO,
    FanMode.LOW_CONTINUOUS: FAN_LOW_CONTINUOUS,
    FanMode.MEDIUM_CONTINUOUS: FAN_MEDIUM_CONTINUOUS,
    FanMode.HIGH_CONTINUOUS: FAN_HIGH_CONTINUOUS,
    FanMode.ESP_CONTINUOUS: FAN_AUTO_CONTINUOUS,
}

FAN_MODE_TO_ACTRON = {
    FAN_LOW: FanMode.LOW,
    FAN_MEDIUM: FanMode.MEDIUM,
    FAN_HIGH: FanMode.HIGH,
    FAN_AUTO: FanMode.ESP,
    FAN_LOW_CONTINUOUS: FanMode.LOW_CONTINUOUS,
    FAN_MEDIUM_CONTINUOUS: FanMode.MEDIUM_CONTINUOUS,
    FAN_HIGH_CONTINUOUS: FanMode.HIGH_CONTINUOUS,
    FAN_AUTO_CONTINUOUS: FanMode.ESP_CONTINUOUS,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Actron RS485 climate entities."""

    coordinator: ActronRs485Coordinator = entry.runtime_data
    async_add_entities([ActronRs485Climate(coordinator, entry)])


class ActronRs485Climate(ActronRs485Entity, ClimateEntity):
    """Climate entity for the main Actron unit."""

    _attr_name = None
    _attr_translation_key = "main"
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = 16.0
    _attr_max_temp = 30.0
    _attr_target_temperature_step = 0.5
    _attr_hvac_modes = [
        HVACMode.OFF,
        HVACMode.HEAT,
        HVACMode.COOL,
        HVACMode.AUTO,
        HVACMode.FAN_ONLY,
    ]
    _attr_fan_modes = [
        FAN_LOW,
        FAN_MEDIUM,
        FAN_HIGH,
        FAN_AUTO,
        FAN_LOW_CONTINUOUS,
        FAN_MEDIUM_CONTINUOUS,
        FAN_HIGH_CONTINUOUS,
        FAN_AUTO_CONTINUOUS,
    ]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, coordinator: ActronRs485Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_climate"

    @property
    def _state(self) -> SystemState | None:
        return self.coordinator.data

    @property
    def current_temperature(self) -> float | None:
        return None if self._state is None else self._state.temperature

    @property
    def target_temperature(self) -> float | None:
        return None if self._state is None else self._state.setpoint

    @property
    def hvac_mode(self) -> HVACMode | None:
        state = self._state
        if state is None:
            return None
        if not state.on:
            return HVACMode.OFF
        return ACTRON_TO_HVAC_MODE.get(state.operating_mode, HVACMode.OFF)

    @property
    def hvac_action(self) -> HVACAction | None:
        state = self._state
        if state is None:
            return None
        if not state.on:
            return HVACAction.OFF
        if state.compressor_mode == CompressorMode.HEATING:
            return HVACAction.HEATING
        if state.compressor_mode == CompressorMode.COOLING:
            return HVACAction.COOLING
        if state.operating_mode == OperatingMode.FAN_ONLY and state.fan_active:
            return HVACAction.FAN
        return HVACAction.IDLE

    @property
    def fan_mode(self) -> str | None:
        state = self._state
        if state is None:
            return None
        fan_mode = state.fan_mode
        if state.continuous_fan:
            try:
                fan_mode = with_continuous_fan(fan_mode, True)
            except KeyError:
                pass
        return ACTRON_TO_FAN_MODE.get(fan_mode)

    @property
    def assumed_state(self) -> bool:
        return self.coordinator.climate_assumed

    async def async_turn_on(self) -> None:
        await self.coordinator.async_set_power(True)

    async def async_turn_off(self) -> None:
        await self.coordinator.async_set_power(False)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self.coordinator.async_set_power(False)
            return
        await self.coordinator.async_set_operating_mode(HVAC_TO_ACTRON_MODE[hvac_mode])

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is not None:
            await self.coordinator.async_set_temperature(float(temperature))

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        await self.coordinator.async_set_fan_mode(FAN_MODE_TO_ACTRON[fan_mode])
