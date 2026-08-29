"""TCP client and protocol decoder for ActronAir RS485 buses."""

from .client import ActronTcpClient
from .commands import (
    set_continuous_fan_command,
    set_fan_mode_command,
    set_master_setpoint_command,
    set_operating_mode_command,
    set_power_command,
    set_zone_mask_command,
    set_zone_on_command,
    set_zone_setpoint_custom_command,
    set_zone_setpoint_spoof_command,
    zones_to_mask,
)
from .controller import ActronController
from .models import (
    CompressorMode,
    DecodedFrame,
    FanMode,
    Frame,
    MasterToZone,
    OperatingMode,
    SystemState,
    UltimaState,
    ZoneMode,
    ZoneToMaster,
)
from .protocol import FrameDecoder, decode_frame

__all__ = [
    "ActronController",
    "ActronTcpClient",
    "CompressorMode",
    "DecodedFrame",
    "FanMode",
    "Frame",
    "FrameDecoder",
    "MasterToZone",
    "OperatingMode",
    "SystemState",
    "UltimaState",
    "ZoneMode",
    "ZoneToMaster",
    "decode_frame",
    "set_continuous_fan_command",
    "set_fan_mode_command",
    "set_master_setpoint_command",
    "set_operating_mode_command",
    "set_power_command",
    "set_zone_mask_command",
    "set_zone_on_command",
    "set_zone_setpoint_custom_command",
    "set_zone_setpoint_spoof_command",
    "zones_to_mask",
]
