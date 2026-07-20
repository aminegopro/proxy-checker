from __future__ import annotations

import asyncio
import contextlib
import json

from proxy_checker.config import NetworkConfig


class JudgeServer:
    """A simple HTTP server that returns a JSON response with the origin IP."""

    def __init__(self) -> None:
        self.host = "127.0.0.1"
        self.port = 0
        self._server: asyncio.AbstractServer | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/ip"

    async def start(self) -> None:
        async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            try:
                data = await asyncio.wait_for(reader.read(4096), timeout=5)
                if not data:
                    return
                body = json.dumps({"origin": "127.0.0.1"})
                response = (
                    "HTTP/1.1 200 OK\r\n"
                    "Content-Type: application/json\r\n"
                    f"Content-Length: {len(body)}\r\n"
                    "Connection: close\r\n"
                    "\r\n"
                    f"{body}"
                )
                writer.write(response.encode())
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        self._server = await asyncio.start_server(handler, self.host, 0)
        addr = self._server.sockets[0].getsockname()
        self.port = addr[1]

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()


class HangingServer:
    """A server that accepts TCP connections but never responds."""

    def __init__(self) -> None:
        self.host = "127.0.0.1"
        self.port = 0
        self._server: asyncio.AbstractServer | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(self) -> None:
        async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(reader.read(4096), timeout=1)
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                pass
            finally:
                writer.close()
                await writer.wait_closed()

        self._server = await asyncio.start_server(handler, self.host, 0)
        addr = self._server.sockets[0].getsockname()
        self.port = addr[1]

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            await asyncio.sleep(0.5)


def make_network_config(**overrides: int) -> NetworkConfig:
    defaults: dict[str, int] = {
        "timeout_ms": 3000,
        "connect_timeout_ms": 1000,
        "retries": 0,
        "retry_backoff_ms": 100,
        "concurrency": 10,
    }
    defaults.update(overrides)
    return NetworkConfig(**defaults)  # type: ignore[arg-type]
