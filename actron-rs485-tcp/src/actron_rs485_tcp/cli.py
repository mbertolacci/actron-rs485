from __future__ import annotations

import argparse
import asyncio
import json
import sys

from .client import ActronTcpClient


async def capture(host: str, port: int, seconds: float | None) -> int:
    client = ActronTcpClient(host, port)
    deadline = asyncio.get_running_loop().time() + seconds if seconds is not None else None

    try:
        async with client:
            async for decoded in client.decoded_frames():
                print(json.dumps(decoded.as_dict(), separators=(",", ":")), flush=True)
                if deadline is not None and asyncio.get_running_loop().time() >= deadline:
                    return 0
    except TimeoutError:
        print(f"Timed out connecting to {host}:{port}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"TCP error connecting to {host}:{port}: {exc}", file=sys.stderr)
        return 2
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read and decode Actron RS485 frames from a TCP bridge.")
    parser.add_argument("--host", default="192.168.2.200", help="TCP bridge address")
    parser.add_argument("--port", default=4196, type=int, help="TCP bridge port")
    parser.add_argument("--seconds", type=float, default=None, help="Stop after this many seconds")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    raise SystemExit(asyncio.run(capture(args.host, args.port, args.seconds)))


if __name__ == "__main__":
    main()
