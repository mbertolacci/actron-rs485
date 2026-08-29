from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum, IntEnum
from typing import Any


class OperatingMode(IntEnum):
    OFF = 0x00
    OFF_HEAT = 0x01
    OFF_COOL = 0x02
    OFF_AUTO = 0x04
    HEAT = 0x09
    COOL = 0x0A
    AUTO = 0x0C
    FAN_ONLY = 0x12

    @classmethod
    def from_raw(cls, value: int) -> OperatingMode | int:
        try:
            return cls(value)
        except ValueError:
            return value


class CompressorMode(Enum):
    IDLE = "idle"
    HEATING = "heating"
    COOLING = "cooling"
    UNKNOWN = "unknown"

    @classmethod
    def from_bits(cls, value: int) -> CompressorMode:
        return {
            0: cls.IDLE,
            1: cls.HEATING,
            2: cls.COOLING,
        }.get(value, cls.UNKNOWN)


class FanMode(Enum):
    OFF = "off"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    ESP = "esp"
    LOW_CONTINUOUS = "low_continuous"
    MEDIUM_CONTINUOUS = "medium_continuous"
    HIGH_CONTINUOUS = "high_continuous"
    ESP_CONTINUOUS = "esp_continuous"
    UNKNOWN = "unknown"

    @classmethod
    def running_from_bits(cls, value: int) -> FanMode:
        return {
            0b0000: cls.OFF,
            0b1000: cls.LOW,
            0b0100: cls.MEDIUM,
            0b0010: cls.HIGH,
        }.get(value, cls.UNKNOWN)

    @property
    def is_continuous(self) -> bool:
        return self in {
            FanMode.LOW_CONTINUOUS,
            FanMode.MEDIUM_CONTINUOUS,
            FanMode.HIGH_CONTINUOUS,
            FanMode.ESP_CONTINUOUS,
        }


class ZoneMode(Enum):
    OFF = "off"
    ON = "on"
    OPEN = "open"


class ZoneMessageType(Enum):
    NORMAL = "normal"
    CONFIG = "config"
    INIT_ZONE = "init_zone"


@dataclass(frozen=True)
class Frame:
    """A raw Actron or Modbus frame split from the TCP byte stream."""

    offset: int
    kind: str
    data: bytes

    @property
    def hex(self) -> str:
        return self.data.hex(" ")


@dataclass(frozen=True)
class SystemState:
    source: str
    operating_mode: OperatingMode | int
    compressor_mode: CompressorMode
    setpoint: float
    temperature: float
    fan_mode: FanMode
    running_fan_mode: FanMode
    continuous_fan: bool
    fan_active: bool
    zones_on: tuple[bool, ...]
    zone_setpoints: tuple[float, ...] | None = None
    raw_flags: tuple[int, int, int | None] | None = None

    @property
    def zone_mask(self) -> int:
        mask = 0
        for index, on in enumerate(self.zones_on):
            if on:
                mask |= 1 << index
        return mask

    @property
    def on(self) -> bool:
        return self.operating_mode in {
            OperatingMode.FAN_ONLY,
            OperatingMode.AUTO,
            OperatingMode.COOL,
            OperatingMode.HEAT,
        }


@dataclass(frozen=True)
class MasterToZone:
    zone: int
    temperature: float
    min_setpoint: float
    setpoint: float
    max_setpoint: float
    on: bool
    compressor_mode: bool
    fan_mode: bool
    heating: bool
    maybe_adjusting: bool
    compressor_active: bool
    damper_position: int
    checksum_ok: bool


@dataclass(frozen=True)
class ZoneToMaster:
    zone: int
    message_type: ZoneMessageType
    mode: ZoneMode
    setpoint: float
    temperature: float | None
    temperature_pre_adjustment: float | None
    checksum_ok: bool


@dataclass(frozen=True)
class UltimaState:
    zone_temperatures: tuple[float, ...]
    zone_setpoints: tuple[float, ...]
    zones_on: tuple[bool, ...]
    zone_damper_positions: tuple[float, ...]


@dataclass(frozen=True)
class ModbusFrame:
    slave: int
    function: int
    checksum_ok: bool


@dataclass(frozen=True)
class DecodedFrame:
    frame: Frame
    payload: SystemState | MasterToZone | ZoneToMaster | UltimaState | ModbusFrame | None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "offset": self.frame.offset,
            "kind": self.frame.kind,
            "raw": self.frame.hex,
        }
        if self.payload is None:
            return out

        payload = asdict(self.payload)
        for key, value in payload.items():
            payload[key] = _to_jsonable(value)
        out["decoded"] = payload
        return out


def _to_jsonable(value: Any) -> Any:
    if isinstance(value, IntEnum):
        return value.name.lower()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple):
        return [_to_jsonable(item) for item in value]
    return value
