"""A release over real MCP HTTP with a bearer token (#150): what a KFaaS deployment does.

The unit tests in test_knowledge.py hand `McpSource` an in-process server. This one runs
a real MCP server on localhost over streamable HTTP, behind a bearer-token check, and
loads the release the way a deployment would: from KNOWLEDGE_MCP_URL and
KNOWLEDGE_MCP_TOKEN. Localhost only: no outside network, no model, nothing to pay.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Awaitable, Callable, Iterator, MutableMapping
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from mcp.server.mcpserver import MCPServer

from app import knowledge
from app.knowledge import FileSource, McpSource, ReleaseError
from tests.test_knowledge import payload_of, released

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

TOKEN = "fake-token-for-tests"  # noqa: S105 - obviously fake, localhost only
Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
App = Callable[[Scope, Receive, Send], Awaitable[None]]


class BearerOnly:
    """Refuses every HTTP request without `Authorization: Bearer <token>`, and counts them."""

    def __init__(self, app: App, token: str) -> None:
        self.app, self.token = app, token
        self.refused = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = dict(scope.get("headers") or [])
            if headers.get(b"authorization") != f"Bearer {self.token}".encode():
                self.refused += 1
                await send({"type": "http.response.start", "status": 401, "headers": []})
                await send({"type": "http.response.body", "body": b"unauthorized"})
                return
        await self.app(scope, receive, send)


class Served:
    """The payload the server returns; a test may change it between loads."""

    def __init__(self, payload: dict[str, Any], gate: BearerOnly, url: str, root: Path) -> None:
        self.payload, self.gate, self.url, self.root = payload, gate, url, root


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


@pytest.fixture
def served(tmp_path: Path) -> Iterator[Served]:
    root = released(tmp_path)
    state: dict[str, Any] = {"payload": payload_of(root)}
    server = MCPServer(name="kfaas-test")

    @server.resource(knowledge.RELEASE_URI, mime_type="application/json")
    def current() -> str:  # pyright: ignore[reportUnusedFunction]
        return json.dumps(state["payload"])

    gate = BearerOnly(server.streamable_http_app(), TOKEN)
    port = free_port()
    web = uvicorn.Server(uvicorn.Config(gate, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=web.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not web.started:
        if time.monotonic() > deadline:
            raise RuntimeError("the MCP server didn't start")
        time.sleep(0.05)
    result = Served(state["payload"], gate, f"http://127.0.0.1:{port}/mcp", root)
    try:
        yield result
    finally:
        web.should_exit = True
        thread.join(timeout=10)


async def test_the_release_over_http_is_the_release_on_disk(served: Served) -> None:
    over_http = await McpSource(served.url, TOKEN).load()
    on_disk = await FileSource(served.root).load()
    assert over_http is not None
    assert on_disk is not None
    assert (over_http.id, over_http.hash) == (on_disk.id, on_disk.hash)
    assert over_http.facts == on_disk.facts
    assert served.gate.refused == 0


async def test_a_deployment_loads_it_from_the_environment(
    served: Served, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KNOWLEDGE_MCP_URL", served.url)
    monkeypatch.setenv("KNOWLEDGE_MCP_TOKEN", TOKEN)
    release = await knowledge.source_from_env().load()
    assert release is not None
    assert release.id == "r0001"


@pytest.mark.parametrize("token", [None, "wrong-fake-token"])
async def test_a_missing_or_wrong_token_is_refused_with_a_clear_error(
    served: Served, token: str | None
) -> None:
    with pytest.raises(ReleaseError, match="couldn't read the release") as raised:
        await McpSource(served.url, token).load()
    assert served.gate.refused > 0
    message = str(raised.value)
    assert served.url in message
    assert "KNOWLEDGE_MCP_TOKEN" in message
    assert TOKEN not in message  # the right token is never echoed
    assert "wrong-fake-token" not in message


async def test_an_unreachable_server_is_a_clear_error_too() -> None:
    url = f"http://127.0.0.1:{free_port()}/mcp"  # nothing listens there
    with pytest.raises(ReleaseError, match="couldn't read the release"):
        await McpSource(url, TOKEN).load()


async def test_a_release_changed_on_the_way_fails_its_hash(served: Served) -> None:
    served.payload["blocks"][0]["statement"] = "Changed on the way."
    with pytest.raises(ReleaseError):
        await McpSource(served.url, TOKEN).load()
