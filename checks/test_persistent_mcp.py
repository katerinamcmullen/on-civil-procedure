from __future__ import annotations

import asyncio
import json
import os
import socket
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from agent_checks.persistent_mcp import PersistentMcpServer
from ontario_civil_procedure import Registry, build_release, get_authority
from ontario_civil_procedure.mcp_server import create_mcp_server

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"
ARGUMENTS = {
    "authority_id": "authority.filing-league-handbook",
    "query": "silver eligibility",
    "limit": 2,
}


async def _snapshot(client: Client) -> dict[str, Any]:
    tools = await client.list_tools()
    result = await client.call_tool("get_authority", ARGUMENTS)
    refusal = await client.call_tool("get_authority", {**ARGUMENTS, "unknown": 1})
    return {
        "instructions": client.instructions,
        "tools": tools.model_dump(mode="json", by_alias=True),
        "result": result.model_dump(mode="json", by_alias=True),
        "refusal": refusal.model_dump(mode="json", by_alias=True),
    }


async def _remote_snapshot(url: str, run_id: str, mode: str) -> dict[str, Any]:
    async with (
        httpx2.AsyncClient(
            headers={"X-Benchmark-Run": run_id}, trust_env=False
        ) as http,
        Client(streamable_http_client(url, http_client=http), mode=mode) as client,
    ):
        return await _snapshot(client)


async def _direct_snapshot(registry: Registry, mode: str) -> dict[str, Any]:
    async with Client(create_mcp_server(registry), mode=mode) as client:
        return await _snapshot(client)


def _assert_stopped(server: PersistentMcpServer) -> None:
    with pytest.raises(ProcessLookupError):
        os.kill(server.pid, 0)
    address = urlsplit(server.url)
    assert address.hostname == "127.0.0.1"
    assert address.port is not None
    with pytest.raises(OSError), socket.create_connection(
        (address.hostname, address.port), timeout=0.2
    ):
        pass


@pytest.mark.parametrize("mode", ("auto", "legacy"))
def test_independent_sessions_reuse_registry_and_preserve_mcp_results(
    tmp_path: Path, mode: str,
) -> None:
    release = build_release(FIXTURE, tmp_path / "release")
    with Registry.open(release.directory) as registry:
        expected = asyncio.run(_direct_snapshot(registry, mode))
        direct = get_authority(
            registry, "authority.filing-league-handbook", query="silver eligibility",
            limit=2,
        ).model_dump(mode="json")
    with PersistentMcpServer(release.directory, tmp_path / "server") as server:
        first = asyncio.run(_remote_snapshot(server.url, "first", mode))
        (release.directory / "manifest.json").rename(
            release.directory / "manifest.removed"
        )
        second = asyncio.run(_remote_snapshot(server.url, "second", mode))
        assert first == second == expected
        assert first["result"]["structuredContent"] == direct
        assert server.startup_receipt["pid"] == server.pid
        assert server.startup_receipt["startup_seconds"] > 0
    _assert_stopped(server)
    rows = [
        json.loads(line)
        for line in server.request_timings_path.read_text().splitlines()
    ]
    calls = [row for row in rows if row["rpc_method"] == "tools/call"]
    assert len(calls) == 4
    assert {row["pid"] for row in calls} == {server.pid}
    assert {row["run_id"] for row in calls} == {"first", "second"}
    handshake = "initialize" if mode == "legacy" else "server/discover"
    assert len([row for row in rows if row["rpc_method"] == handshake]) == 2
    if mode == "legacy":
        assert len({row["session_id"] for row in calls}) == 2
    assert all(row["duration_seconds"] > 0 for row in calls)
    assert all(row["status_code"] == 200 for row in calls)


def test_body_failure_stops_the_persistent_process(tmp_path: Path) -> None:
    release = build_release(FIXTURE, tmp_path / "release")
    server = PersistentMcpServer(release.directory, tmp_path / "server")
    with pytest.raises(ValueError, match="caller failed"), server:
        raise ValueError("caller failed")
    _assert_stopped(server)
    assert (server.output_directory / "shutdown.json").exists()


def test_invalid_registry_cleans_up_failed_startup(tmp_path: Path) -> None:
    server = PersistentMcpServer(tmp_path / "missing", tmp_path / "server")
    with pytest.raises(RuntimeError, match="exited before readiness"), server:
        pytest.fail("an invalid release cannot become ready")
    with pytest.raises(ProcessLookupError):
        os.kill(server.pid, 0)
    assert (server.output_directory / "shutdown.json").exists()
