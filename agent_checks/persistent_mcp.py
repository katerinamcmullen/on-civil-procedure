"""Benchmark-only loopback MCP process with one validated registry lifetime."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Any, BinaryIO, TextIO

import uvicorn
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ontario_civil_procedure import Registry
from ontario_civil_procedure.mcp_server import create_mcp_server

_ROOT = Path(__file__).resolve().parents[1]
_STARTUP_TIMEOUT_SECONDS = 60.0
_SHUTDOWN_TIMEOUT_SECONDS = 5.0


class PersistentMcpServer:
    """Reuse one HTTP server across client sessions; output_directory must be new.

    Retrieval stays on the server event loop, as in the production adapter.
    Concurrent clients therefore share serialized synchronous retrieval work.
    """

    def __init__(self, registry_directory: Path, output_directory: Path):
        self.registry_directory = registry_directory.resolve()
        self.output_directory = output_directory.resolve()
        self.request_timings_path = self.output_directory / "requests.jsonl"
        self.startup_receipt: dict[str, Any] = {}
        self._process: subprocess.Popen[bytes] | None = None
        self._log: BinaryIO | None = None

    @property
    def url(self) -> str:
        if not self.startup_receipt:
            raise RuntimeError("persistent MCP server is not ready")
        return str(self.startup_receipt["url"])

    @property
    def pid(self) -> int:
        if self._process is None:
            raise RuntimeError("persistent MCP server has not started")
        return self._process.pid

    def __enter__(self) -> PersistentMcpServer:
        self.output_directory.mkdir(parents=True, exist_ok=False)
        started = time.monotonic()
        try:
            self._log = (self.output_directory / "server.log").open("xb")
            self._process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "agent_checks.persistent_mcp",
                    str(self.registry_directory),
                    str(self.output_directory),
                ],
                cwd=_ROOT,
                stdin=subprocess.DEVNULL,
                stdout=self._log,
                stderr=subprocess.STDOUT,
            )
            receipt_path = self.output_directory / "startup.json"
            while not receipt_path.exists():
                if self._process.poll() is not None:
                    raise RuntimeError(
                        "persistent MCP server exited before readiness; see "
                        f"{self.output_directory / 'server.log'}"
                    )
                if time.monotonic() - started >= _STARTUP_TIMEOUT_SECONDS:
                    raise TimeoutError("persistent MCP server did not become ready")
                time.sleep(0.01)
            self.startup_receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            self.startup_receipt["startup_seconds"] = time.monotonic() - started
            receipt_path.write_text(
                json.dumps(self.startup_receipt, indent=2) + "\n", encoding="utf-8"
            )
            return self
        except BaseException:
            self.close()
            raise

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Stop and reap the child, including after failed startup."""

        process = self._process
        if process is not None:
            started = time.monotonic()
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=_SHUTDOWN_TIMEOUT_SECONDS)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=_SHUTDOWN_TIMEOUT_SECONDS)
            (self.output_directory / "shutdown.json").write_text(
                json.dumps(
                    {
                        "pid": process.pid,
                        "returncode": process.returncode,
                        "shutdown_seconds": time.monotonic() - started,
                    },
                    indent=2,
                ) + "\n",
                encoding="utf-8",
            )
        if self._log is not None:
            self._log.close()
            self._log = None


class _RequestTiming:
    def __init__(self, app: ASGIApp, output: TextIO):
        self.app = app
        self.output = output

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.monotonic()
        body = bytearray()
        status: int | None = None
        headers = dict(scope.get("headers", ()))

        async def observed_receive() -> Message:
            message = await receive()
            if message["type"] == "http.request" and len(body) <= 65536:
                body.extend(message.get("body", b"")[: 65537 - len(body)])
            return message

        async def observed_send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, observed_receive, observed_send)
        finally:
            request: dict[str, Any] = {}
            if len(body) <= 65536:
                try:
                    parsed = json.loads(body)
                    if isinstance(parsed, dict):
                        request = parsed
                except (ValueError, UnicodeError):
                    pass
            params = request.get("params")
            row = {
                "pid": os.getpid(),
                "completed_at": datetime.now(UTC).isoformat(),
                "run_id": headers.get(b"x-benchmark-run", b"").decode("latin-1"),
                "session_id": headers.get(b"mcp-session-id", b"").decode("latin-1"),
                "http_method": scope["method"],
                "path": scope["path"],
                "status_code": status,
                "rpc_method": request.get("method"),
                "rpc_id": request.get("id"),
                "tool_name": params.get("name") if isinstance(params, dict) else None,
                "duration_seconds": time.monotonic() - started,
            }
            self.output.write(json.dumps(row) + "\n")
            self.output.flush()


async def _serve(registry_directory: Path, output_directory: Path) -> None:
    started = time.monotonic()
    registry = Registry.open(registry_directory)
    registry_open_seconds = time.monotonic() - started
    with (
        registry,
        (output_directory / "requests.jsonl").open("x", encoding="utf-8") as timings,
        socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener,
    ):
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        app = create_mcp_server(registry).streamable_http_app(host="127.0.0.1")
        server = uvicorn.Server(
            uvicorn.Config(
                _RequestTiming(app, timings),
                log_level="warning",
                timeout_graceful_shutdown=2,
            )
        )
        serving = asyncio.create_task(server.serve(sockets=[listener]))
        while not server.started:
            if serving.done():
                await serving
                raise RuntimeError("MCP HTTP server stopped before readiness")
            await asyncio.sleep(0.01)
        receipt = {
            "pid": os.getpid(),
            "url": f"http://127.0.0.1:{port}/mcp",
            "registry_directory": str(registry_directory),
            "release_id": registry.release_id,
            "registry_open_seconds": registry_open_seconds,
            "worker_ready_seconds": time.monotonic() - started,
            "request_duration_scope": "ASGI handling; excludes queueing before entry",
            "tool_execution": "serialized on the server event loop",
        }
        pending = output_directory / "startup.pending.json"
        pending.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        pending.replace(output_directory / "startup.json")
        await serving


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry_directory", type=Path)
    parser.add_argument("output_directory", type=Path)
    arguments = parser.parse_args()
    asyncio.run(_serve(arguments.registry_directory, arguments.output_directory))


if __name__ == "__main__":
    main()
