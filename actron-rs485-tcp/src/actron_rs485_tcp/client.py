from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from .models import DecodedFrame, Frame
from .protocol import FrameDecoder, decode_frame


class ActronTcpClient:
    """Async read-only TCP client for an Ethernet-to-RS485 bridge."""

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
        if self._writer is None:
            return
        self._writer.close()
        await self._writer.wait_closed()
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

    async def __aenter__(self) -> ActronTcpClient:
        await self.connect()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()
