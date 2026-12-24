from __future__ import annotations

from collections.abc import Iterable

from .models import FanMode, MasterToZone, OperatingMode

FAN_COMMAND_VALUES = {
    FanMode.LOW: 1,
    FanMode.MEDIUM: 2,
    FanMode.HIGH: 3,
    FanMode.ESP: 4,
    FanMode.LOW_CONTINUOUS: 5,
    FanMode.MEDIUM_CONTINUOUS: 6,
    FanMode.HIGH_CONTINUOUS: 7,
    FanMode.ESP_CONTINUOUS: 8,
}

ON_MODES = {OperatingMode.FAN_ONLY, OperatingMode.AUTO, OperatingMode.COOL, OperatingMode.HEAT}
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


def set_master_setpoint_command(temperature: float) -> bytes:
    raw = _encode_half_degree(temperature, "master setpoint")
    return bytes((0x3A, raw))


def set_fan_mode_command(fan_mode: FanMode | str) -> bytes:
    fan_mode = coerce_fan_mode(fan_mode)
    try:
        raw = FAN_COMMAND_VALUES[fan_mode]
    except KeyError as exc:
        raise ValueError(f"cannot command fan mode {fan_mode.value}") from exc
    return bytes((0x3B, raw))


def set_operating_mode_command(mode: OperatingMode | str | int) -> bytes:
    mode = coerce_operating_mode(mode)
    return bytes((0x3C, int(mode)))


def power_mode(current_mode: OperatingMode | str | int, on: bool) -> OperatingMode | None:
    current_mode = coerce_operating_mode(current_mode)
    return OFF_TO_ON_MODE.get(current_mode) if on else ON_TO_OFF_MODE.get(current_mode)


def set_power_command(current_mode: OperatingMode | str | int, on: bool) -> bytes | None:
    next_mode = power_mode(current_mode, on)
    if next_mode is None:
        return None
    return set_operating_mode_command(next_mode)


def system_on_from_mode(mode: OperatingMode | int) -> bool:
    if not isinstance(mode, OperatingMode):
        try:
            mode = OperatingMode(mode)
        except ValueError:
            return False
    return mode in ON_MODES


def set_continuous_fan_command(current_fan_mode: FanMode | str, on: bool) -> bytes:
    current_fan_mode = coerce_fan_mode(current_fan_mode)
    base = base_fan_mode(current_fan_mode)
    if base is FanMode.OFF or base is FanMode.UNKNOWN:
        raise ValueError(f"cannot derive continuous fan command from {current_fan_mode.value}")
    return set_fan_mode_command(with_continuous_fan(base, on))


def base_fan_mode(fan_mode: FanMode | str) -> FanMode:
    fan_mode = coerce_fan_mode(fan_mode)
    return {
        FanMode.LOW_CONTINUOUS: FanMode.LOW,
        FanMode.MEDIUM_CONTINUOUS: FanMode.MEDIUM,
        FanMode.HIGH_CONTINUOUS: FanMode.HIGH,
        FanMode.ESP_CONTINUOUS: FanMode.ESP,
    }.get(fan_mode, fan_mode)


def with_continuous_fan(fan_mode: FanMode | str, continuous: bool) -> FanMode:
    base = base_fan_mode(fan_mode)
    if not continuous:
        return base
    return {
        FanMode.LOW: FanMode.LOW_CONTINUOUS,
        FanMode.MEDIUM: FanMode.MEDIUM_CONTINUOUS,
        FanMode.HIGH: FanMode.HIGH_CONTINUOUS,
        FanMode.ESP: FanMode.ESP_CONTINUOUS,
    }[base]


def coerce_operating_mode(mode: OperatingMode | str | int) -> OperatingMode:
    if isinstance(mode, OperatingMode):
        return mode
    if isinstance(mode, str):
        normalized = mode.lower().replace("-", "_").replace(" ", "_")
        aliases = {
            "off": OperatingMode.OFF,
            "off_heat": OperatingMode.OFF_HEAT,
            "off_cool": OperatingMode.OFF_COOL,
            "off_auto": OperatingMode.OFF_AUTO,
            "heat": OperatingMode.HEAT,
            "cool": OperatingMode.COOL,
            "auto": OperatingMode.AUTO,
            "fan_only": OperatingMode.FAN_ONLY,
            "fan": OperatingMode.FAN_ONLY,
        }
        try:
            return aliases[normalized]
        except KeyError as exc:
            raise ValueError(f"unknown operating mode {mode!r}") from exc
    return OperatingMode(mode)


def coerce_fan_mode(fan_mode: FanMode | str) -> FanMode:
    if isinstance(fan_mode, FanMode):
        return fan_mode
    normalized = fan_mode.lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "off": FanMode.OFF,
        "low": FanMode.LOW,
        "medium": FanMode.MEDIUM,
        "med": FanMode.MEDIUM,
        "high": FanMode.HIGH,
        "esp": FanMode.ESP,
        "auto": FanMode.ESP,
        "low_continuous": FanMode.LOW_CONTINUOUS,
        "medium_continuous": FanMode.MEDIUM_CONTINUOUS,
        "med_continuous": FanMode.MEDIUM_CONTINUOUS,
        "high_continuous": FanMode.HIGH_CONTINUOUS,
        "esp_continuous": FanMode.ESP_CONTINUOUS,
        "auto_continuous": FanMode.ESP_CONTINUOUS,
    }
    try:
        return aliases[normalized]
    except KeyError as exc:
        raise ValueError(f"unknown fan mode {fan_mode!r}") from exc


def set_zone_setpoint_custom_command(zone: int, temperature: float, adjust_master: bool = False) -> bytes:
    validate_zone(zone)
    raw_temperature = _encode_half_degree(temperature, "zone setpoint")
    return bytes((0x3F, zone, raw_temperature, int(adjust_master)))


def master_to_zone_command(
    *,
    zone: int,
    temperature: float,
    min_setpoint: float,
    setpoint: float,
    max_setpoint: float,
    on: bool,
    compressor_mode: bool,
    fan_mode: bool,
    heating: bool,
    compressor_active: bool,
    damper_position: int,
    maybe_adjusting: bool = False,
) -> bytes:
    validate_zone(zone)
    if not 0 <= damper_position <= 5:
        raise ValueError("damper position must be in the range 0..5")

    zone_temp_raw = _encode_tenth_degree(temperature, "zone temperature")
    data = bytearray(7)
    data[0] = 0x80 | zone
    data[1] = zone_temp_raw & 0xFF
    data[2] = (
        (0b10000000 if compressor_mode else 0)
        | (0b01000000 if on else 0)
        | ((damper_position << 2) & 0b00011100)
        | (0b00000010 if maybe_adjusting else 0)
        | ((zone_temp_raw >> 8) & 0b00000001)
    )
    data[3] = (0b10000000 if heating else 0) | (_encode_half_degree(min_setpoint, "min setpoint") & 0x3F)
    data[4] = (0b10000000 if fan_mode else 0) | (_encode_half_degree(setpoint, "zone setpoint") & 0x3F)
    data[5] = (0b10000000 if compressor_active else 0) | (_encode_half_degree(max_setpoint, "max setpoint") & 0x3F)
    data[6] = _ones_complement_checksum(data[:6])
    return bytes(data)


def master_to_zone_from_state(message: MasterToZone, **overrides: object) -> bytes:
    values = {
        "zone": message.zone,
        "temperature": message.temperature,
        "min_setpoint": message.min_setpoint,
        "setpoint": message.setpoint,
        "max_setpoint": message.max_setpoint,
        "on": message.on,
        "compressor_mode": message.compressor_mode,
        "fan_mode": message.fan_mode,
        "heating": message.heating,
        "compressor_active": message.compressor_active,
        "damper_position": message.damper_position,
        "maybe_adjusting": message.maybe_adjusting,
    }
    values.update(overrides)
    return master_to_zone_command(**values)


def set_zone_setpoint_spoof_command(message: MasterToZone, temperature: float) -> bytes:
    return master_to_zone_from_state(
        message,
        min_setpoint=temperature,
        setpoint=temperature,
        max_setpoint=temperature,
    )


def zones_to_mask(zones_on: Iterable[bool]) -> int:
    mask = 0
    for index, on in enumerate(zones_on):
        if index >= 8:
            raise ValueError("Actron supports up to 8 zones")
        if on:
            mask |= 1 << index
    return mask


def set_zone_mask_command(mask: int) -> bytes:
    if not 0 <= mask <= 0xFF:
        raise ValueError("zone mask must fit in one byte")
    return bytes((0x3D, mask))


def set_zone_on_command(current_mask: int, zone: int, on: bool) -> bytes:
    validate_zone(zone)
    if not 0 <= current_mask <= 0xFF:
        raise ValueError("current zone mask must fit in one byte")

    bit = 1 << (zone - 1)
    next_mask = current_mask | bit if on else current_mask & ~bit
    return set_zone_mask_command(next_mask)


def _encode_half_degree(temperature: float, label: str) -> int:
    if not 16.0 <= temperature <= 30.0:
        raise ValueError(f"{label} must be between 16.0 and 30.0 C")
    raw = round(temperature * 2)
    if abs(raw / 2.0 - temperature) > 0.001:
        raise ValueError(f"{label} must be in 0.5 C increments")
    return raw


def _encode_tenth_degree(temperature: float, label: str) -> int:
    if not 0 <= temperature <= 51.1:
        raise ValueError(f"{label} must be between 0.0 and 51.1 C")
    raw = round(temperature * 10)
    if abs(raw / 10.0 - temperature) > 0.001:
        raise ValueError(f"{label} must be in 0.1 C increments")
    return raw


def _ones_complement_checksum(data: bytes | bytearray) -> int:
    return (~sum(data)) & 0xFF


def validate_zone(zone: int) -> None:
    if not 1 <= zone <= 8:
        raise ValueError("zone must be in the range 1..8")
