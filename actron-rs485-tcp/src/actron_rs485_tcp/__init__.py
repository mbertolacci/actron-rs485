"""TCP client and protocol decoder for ActronAir RS485 buses."""

from .client import ActronTcpClient
from .commands import set_zone_mask_command, set_zone_on_command, zones_to_mask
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
    "set_zone_mask_command",
    "set_zone_on_command",
    "zones_to_mask",
]
