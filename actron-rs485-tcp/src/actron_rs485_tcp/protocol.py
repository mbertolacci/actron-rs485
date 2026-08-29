from __future__ import annotations

import math
from collections.abc import Iterable

from .models import (
    CompressorMode,
    DecodedFrame,
    FanMode,
    Frame,
    MasterToZone,
    ModbusFrame,
    OperatingMode,
    SystemState,
    UltimaState,
    ZoneMessageType,
    ZoneMode,
    ZoneToMaster,
)

ACTRON_FIXED_LENGTHS = {
    0x02: 18,
    0x3A: 2,
    0x3B: 2,
    0x3C: 2,
    0x3D: 2,
    0x3F: 4,
    0xA0: 23,
    0xE0: 32,
    0xFE: 19,
}

MODBUS_FUNCTIONS = {0x03, 0x04, 0x06, 0x10}


def detect_actron_length(first: int) -> int | None:
    if first in ACTRON_FIXED_LENGTHS:
        return ACTRON_FIXED_LENGTHS[first]
    if 0xC1 <= first <= 0xC8:
        return 5
    if 0x81 <= first <= 0x88:
        return 7
    return None


def detect_kind(first: int) -> str:
    if first == 0xA0:
        return "state"
    if first == 0x02:
        return "state2"
    if first == 0xFE:
        return "stat2_unknown"
    if first == 0xE0:
        return "ultima_state"
    if 0xC1 <= first <= 0xC8:
        return "zone_to_master"
    if 0x81 <= first <= 0x88:
        return "master_to_zone"
    if first in {0x3A, 0x3B, 0x3C, 0x3D, 0x3F}:
        return "command"
    return "unknown"


def modbus_crc16(data: bytes) -> int:
    checksum = 0xFFFF
    for byte in data:
        checksum ^= byte
        for _ in range(8):
            if checksum & 0x0001:
                checksum = (checksum >> 1) ^ 0xA001
            else:
                checksum >>= 1
    return checksum


def checksum_ok(data: bytes) -> bool:
    return bool(data) and (sum(data) & 0xFF) == 0xFF


class FrameDecoder:
    """Incrementally split a raw TCP byte stream into known frames.

    Waveshare TCP transport preserves byte order, but not the original serial
    idle gaps. For the known native Actron packets we use fixed frame lengths
    from the upstream Actron485 research and resynchronize one byte at a time
    if an unknown prefix appears.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._offset = 0

    def feed(self, data: bytes) -> list[Frame]:
        self._buffer.extend(data)
        frames: list[Frame] = []

        while self._buffer:
            frame = self._try_pop_frame()
            if frame is None:
                break
            frames.append(frame)

        return frames

    def _try_pop_frame(self) -> Frame | None:
        first = self._buffer[0]
        actron_length = detect_actron_length(first)
        if actron_length is not None:
            if len(self._buffer) < actron_length:
                return None
            return self._pop(actron_length, detect_kind(first))

        modbus_length = self._expected_modbus_length()
        if modbus_length is not None:
            if len(self._buffer) < modbus_length:
                return None
            candidate = bytes(self._buffer[:modbus_length])
            if _modbus_checksum_ok(candidate):
                return self._pop(modbus_length, "modbus")

        return self._pop(1, "unknown")

    def _pop(self, length: int, kind: str) -> Frame:
        data = bytes(self._buffer[:length])
        del self._buffer[:length]
        frame = Frame(offset=self._offset, kind=kind, data=data)
        self._offset += length
        return frame

    def _expected_modbus_length(self) -> int | None:
        if len(self._buffer) < 2:
            return None
        slave, function = self._buffer[0], self._buffer[1]
        if slave == 0x00 or slave > 0xF7 or function not in MODBUS_FUNCTIONS:
            return None
        if function == 0x06:
            return 8
        if function in {0x03, 0x04}:
            if len(self._buffer) < 3:
                return 8
            response_length = 5 + self._buffer[2]
            if 8 <= response_length <= 256:
                return response_length
            return 8
        if function == 0x10:
            if len(self._buffer) < 7:
                return 8
            request_length = 9 + self._buffer[6]
            if 8 <= request_length <= 256:
                return request_length
            return 8
        return None


def decode_frame(frame: Frame) -> DecodedFrame:
    data = frame.data
    payload = None
    if frame.kind == "state":
        payload = decode_system_state(data, source="state")
    elif frame.kind == "state2":
        payload = decode_system_state2(data)
    elif frame.kind == "master_to_zone":
        payload = decode_master_to_zone(data)
    elif frame.kind == "zone_to_master":
        payload = decode_zone_to_master(data)
    elif frame.kind == "ultima_state":
        payload = decode_ultima_state(data)
    elif frame.kind == "modbus":
        payload = decode_modbus(data)
    return DecodedFrame(frame=frame, payload=payload)


def decode_many(frames: Iterable[Frame]) -> list[DecodedFrame]:
    return [decode_frame(frame) for frame in frames]


def decode_system_state(data: bytes, source: str = "state") -> SystemState:
    _require_length(data, 23, source)
    return _decode_system_state_common(
        source=source,
        operating_raw=data[13],
        setpoint_raw=data[14],
        fan_raw=data[15],
        temperature_msb=data[16],
        temperature_lsb=data[17],
        zones_raw=data[11],
        zone_setpoints=tuple(value / 2.0 for value in data[3:11]),
        extra_flag=data[18],
    )


def decode_system_state2(data: bytes) -> SystemState:
    _require_length(data, 18, "state2")
    return _decode_system_state_common(
        source="state2",
        operating_raw=data[3],
        setpoint_raw=data[4],
        fan_raw=data[5],
        temperature_msb=data[9],
        temperature_lsb=data[10],
        zones_raw=data[6],
        zone_setpoints=None,
        extra_flag=None,
    )


def decode_master_to_zone(data: bytes) -> MasterToZone:
    _require_length(data, 7, "master_to_zone")
    zone_temp_raw = data[1] | ((data[2] & 0b1) << 8)
    return MasterToZone(
        zone=data[0] & 0x0F,
        temperature=zone_temp_raw / 10.0,
        min_setpoint=(data[3] & 0b00111111) / 2.0,
        setpoint=(data[4] & 0b00111111) / 2.0,
        max_setpoint=(data[5] & 0b00111111) / 2.0,
        on=bool(data[2] & 0b01000000),
        compressor_mode=bool(data[2] & 0b10000000),
        fan_mode=bool(data[4] & 0x80),
        heating=bool(data[3] & 0b10000000),
        maybe_adjusting=bool(data[2] & 0b00000010),
        compressor_active=bool(data[5] & 0x80),
        damper_position=(data[2] & 0b00011100) >> 2,
        checksum_ok=checksum_ok(data),
    )


def decode_zone_to_master(data: bytes) -> ZoneToMaster:
    _require_length(data, 5, "zone_to_master")
    flags = data[2]
    zone_on = bool(flags & 0b10000000)
    open_mode = bool(flags & 0b01000000)
    if zone_on and open_mode:
        mode = ZoneMode.OPEN
    elif zone_on:
        mode = ZoneMode.ON
    else:
        mode = ZoneMode.OFF

    if flags & 0b00100000:
        message_type = ZoneMessageType.CONFIG
        temperature = _signed_byte(data[3]) / 10.0
        temperature_pre = None
    elif flags & 0b00010000:
        message_type = ZoneMessageType.INIT_ZONE
        temperature = None
        temperature_pre = None
    else:
        message_type = ZoneMessageType.NORMAL
        raw_temp = _decode_zone_raw_temperature(flags, data[3])
        temperature_pre = (250 - raw_temp) * 0.1
        temperature = _zone_temp_from_master(raw_temp)

    return ZoneToMaster(
        zone=data[0] & 0x0F,
        message_type=message_type,
        mode=mode,
        setpoint=data[1] / 2.0,
        temperature=temperature,
        temperature_pre_adjustment=temperature_pre,
        checksum_ok=checksum_ok(data),
    )


def decode_ultima_state(data: bytes) -> UltimaState:
    _require_length(data, 32, "ultima_state")
    setpoints = tuple(value / 2.0 for value in data[9:17])
    temperatures: list[float] = []
    for raw, setpoint in zip(data[1:9], setpoints, strict=True):
        signed = _signed_byte(raw)
        if signed < 0:
            temperatures.append(setpoint - ((signed + 128.0) / 10.0))
        else:
            temperatures.append(setpoint + (signed / 10.0))

    return UltimaState(
        zone_temperatures=tuple(round(value, 1) for value in temperatures),
        zone_setpoints=setpoints,
        zones_on=_zone_bitmap(data[20]),
        zone_damper_positions=tuple(value / 20.0 for value in data[21:29]),
    )


def decode_modbus(data: bytes) -> ModbusFrame:
    _require_min_length(data, 4, "modbus")
    return ModbusFrame(slave=data[0], function=data[1], checksum_ok=_modbus_checksum_ok(data))


def _decode_system_state_common(
    *,
    source: str,
    operating_raw: int,
    setpoint_raw: int,
    fan_raw: int,
    temperature_msb: int,
    temperature_lsb: int,
    zones_raw: int,
    zone_setpoints: tuple[float, ...] | None,
    extra_flag: int | None,
) -> SystemState:
    running_fan = FanMode.running_from_bits((fan_raw & 0b111100) >> 2)
    fan_mode = FanMode.ESP if fan_raw & 0b10 else running_fan
    return SystemState(
        source=source,
        operating_mode=OperatingMode.from_raw(operating_raw & 0b00011111),
        compressor_mode=CompressorMode.from_bits((operating_raw & 0b01100000) >> 5),
        setpoint=setpoint_raw / 2.0,
        temperature=((temperature_msb << 8) | temperature_lsb) / 10.0,
        fan_mode=fan_mode,
        running_fan_mode=running_fan,
        continuous_fan=bool(fan_raw & 0b10000000),
        fan_active=(fan_raw & 0b1) == 0,
        zones_on=_zone_bitmap(zones_raw),
        zone_setpoints=zone_setpoints,
        raw_flags=(operating_raw, fan_raw, extra_flag),
    )


def _decode_zone_raw_temperature(flags: int, value: int) -> int:
    leading_bits = flags & 0b00000011
    negative = bool(leading_bits & 0b10)
    raw = (((0b11111100 if negative else 0) | leading_bits) << 8) | value
    if raw & 0x8000:
        raw -= 0x10000
    return raw + (512 if negative else -512)


def _zone_temp_from_master(raw_value: int) -> float:
    if raw_value < -58:
        out = 0.00007124 * math.pow(raw_value, 2) - 0.1052 * raw_value + 24.5
        return round(out, 1)
    if raw_value > 81:
        out = -0.00001457 * math.pow(raw_value, 2) - 0.0988 * raw_value + 24.923
        return round(out, 1)
    return (250 - raw_value) * 0.1


def _zone_bitmap(value: int) -> tuple[bool, ...]:
    return tuple(bool(value & (1 << bit)) for bit in range(8))


def _signed_byte(value: int) -> int:
    return value - 256 if value >= 128 else value


def _modbus_checksum_ok(data: bytes) -> bool:
    if len(data) < 4:
        return False
    expected = modbus_crc16(data[:-2])
    return data[-2] == (expected & 0xFF) and data[-1] == ((expected >> 8) & 0xFF)


def _require_length(data: bytes, length: int, name: str) -> None:
    if len(data) != length:
        raise ValueError(f"{name} frame must be {length} bytes, got {len(data)}")


def _require_min_length(data: bytes, length: int, name: str) -> None:
    if len(data) < length:
        raise ValueError(f"{name} frame must be at least {length} bytes, got {len(data)}")
