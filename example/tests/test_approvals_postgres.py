"""The approvals recipe with Postgres: a decision after a restart resumes the change (#4).

Skipped unless DATABASE_URL is set; see tests/test_postgres.py.
"""

import os
from typing import Any

import httpx
import pytest

from app import main
from tests.fakes import ScriptedModel, calls, tool_call

pytestmark = [
    pytest.mark.integration,
    pytest.mark.anyio,
    pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs DATABASE_URL"),
]

BEN = "ben.okafor@example.com"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def fresh_agents() -> Any:
    main.RUNTIME.agents.clear()
    yield
    main.RUNTIME.agents.clear()


def script(monkeypatch: pytest.MonkeyPatch, replies: int = 1) -> None:
    lookup = calls(tool_call("lookup_order", {"order_id": "BP-1002"}))
    respond = calls(
        tool_call(
            "respond",
            {
                "route": "order_status",
                "reply": "It shipped with FedEx, tracking TRK-7C3D10.",
                "order_id": "BP-1002",
                "citations": ["BP-1002"],
            },
            "r1",
        )
    )
    model = ScriptedModel(*[lookup, respond] * replies)
    monkeypatch.setattr(main.ChatClient, "from_env", lambda: model)


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test")


async def test_an_approval_after_a_restart_resumes_the_paused_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APPROVAL_TOKEN", "test-not-a-real-token")
    auth = {"Authorization": "Bearer test-not-a-real-token"}
    cancel = {
        "route": "needs_approval",
        "order_id": "BP-1003",
        "reply": "A support agent will review your cancellation request.",
        "citations": ["BP-1003", "P-CANCELLATION"],
    }
    status = {
        "route": "order_status",
        "order_id": "BP-1003",
        "reply": "BP-1003 is still processing.",
        "citations": ["BP-1003"],
    }
    lookup = calls(tool_call("lookup_order", {"order_id": "BP-1003"}))
    model = ScriptedModel(
        lookup, calls(tool_call("respond", cancel, "r1")),
        lookup, calls(tool_call("respond", status, "r1")),
    )  # fmt: skip
    monkeypatch.setattr(main.ChatClient, "from_env", lambda: model)
    chloe = "chloe.martin@example.com"

    async with main.lifespan(main.app), client() as http:
        assert main.RUNTIME.warmup is not None
        await main.RUNTIME.warmup
        change = await http.post("/chat", json={"message": "Cancel BP-1003", "email": chloe})
        read = await http.post("/chat", json={"message": "Where is BP-1003?", "email": chloe})
        assert change.status_code == read.status_code == 200
        thread = change.json()["thread_id"]

        pending = (await http.get("/approvals", headers=auth)).json()["pending"]
        threads = [p["thread_id"] for p in pending]
        assert thread in threads  # the change waits for a person
        assert read.json()["thread_id"] not in threads  # the read never paused
        mine = next(p for p in pending if p["thread_id"] == thread)
        assert mine["order_id"] == "BP-1003"
        assert chloe not in str(mine)  # no email in the approvals list

    main.RUNTIME.agents.clear()
    async with main.lifespan(main.app), client() as http:  # after a restart
        assert main.RUNTIME.warmup is not None
        await main.RUNTIME.warmup
        decided = await http.post(
            f"/approvals/{thread}", json={"approve": True, "note": "checked"}, headers=auth
        )
        assert decided.status_code == 200, decided.text
        assert decided.json()["status"] == "approved"
        assert decided.json()["approval"]["approved"] is True

        again = await http.post(f"/approvals/{thread}", json={"approve": False}, headers=auth)
        assert again.status_code == 409
        missing = await http.post("/approvals/no-such-thread", json={"approve": True}, headers=auth)
        assert missing.status_code == 404

        assert main.RUNTIME.checkpointer is not None
        saved = await main.RUNTIME.checkpointer.aget_tuple({"configurable": {"thread_id": thread}})
        assert saved is not None
        assert saved.checkpoint["channel_values"]["approval"]["note"] == "checked"
