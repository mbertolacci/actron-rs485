from __future__ import annotations

import asyncio
from contextlib import suppress
from collections.abc import AsyncIterator

from .commands import (
    set_fan_mode_command,
    set_master_setpoint_command,
    set_operating_mode_command,
    set_zone_mask_command,
    set_zone_on_command,
)
from .models import DecodedFrame, FanMode, Frame, OperatingMode
from .protocol import FrameDecoder, decode_frame


class ActronTcpClient:
    """Async TCP client for an Ethernet-to-RS485 bridge."""

    def __init__(
        self,
        host: str,
        port: int = 4196,
        *,
        connect_timeout: float = 5.0,
        read_size: int = 256,
    ) -> None:
        self.host = host
        self.port = port
        self.connect_timeout = connect_timeout
        self.read_size = read_size
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._decoder = FrameDecoder()

    async def connect(self) -> None:
        self._reader, self._writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, self.port),
            timeout=self.connect_timeout,
        )

    async def close(self) -> None:
        self._decoder = FrameDecoder()
        if self._writer is None:
            self._reader = None
            return
        self._writer.close()
        with suppress(OSError, TimeoutError):
            await asyncio.wait_for(self._writer.wait_closed(), timeout=2)
        self._reader = None
        self._writer = None

    async def frames(self) -> AsyncIterator[Frame]:
        if self._reader is None:
            await self.connect()
        assert self._reader is not None

        while True:
            chunk = await self._reader.read(self.read_size)
            if not chunk:
                return
            for frame in self._decoder.feed(chunk):
                yield frame

    async def decoded_frames(self) -> AsyncIterator[DecodedFrame]:
        async for frame in self.frames():
            yield decode_frame(frame)

    async def write(self, data: bytes) -> None:
        if self._writer is None:
            await self.connect()
        assert self._writer is not None
        self._writer.write(data)
        await self._writer.drain()

    async def set_zone_mask(self, mask: int) -> None:
        await self.write(set_zone_mask_command(mask))

    async def set_zone_on(self, current_mask: int, zone: int, on: bool) -> None:
        await self.write(set_zone_on_command(current_mask, zone, on))

    async def set_master_setpoint(self, temperature: float) -> None:
        await self.write(set_master_setpoint_command(temperature))

    async def set_fan_mode(self, fan_mode: FanMode | str) -> None:
        await self.write(set_fan_mode_command(fan_mode))

    async def set_operating_mode(self, mode: OperatingMode | str | int) -> None:
        await self.write(set_operating_mode_command(mode))

    async def __aenter__(self) -> ActronTcpClient:
        await self.connect()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()
