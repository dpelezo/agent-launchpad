"""The agent end to end against a real Postgres (#3). Skipped unless DATABASE_URL is set.

Locally: `docker compose up postgres`, set DATABASE_URL (for example
postgresql://launchpad:<password>@localhost:5432/launchpad), then `uv run pytest -m integration`.
"""

import os
from datetime import date
from typing import Any, cast

import httpx
import pytest
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from app import guards, main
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


async def test_a_question_runs_end_to_end_and_its_steps_are_saved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script(monkeypatch)
    async with main.lifespan(main.app), client() as http:
        assert main.RUNTIME.warmup is not None
        await main.RUNTIME.warmup
        # The regression test for the closed checkpointer: startup has returned, and the
        # pool and checkpointer it opened are still open.
        pool = main.RUNTIME.pool
        assert isinstance(pool, AsyncConnectionPool)
        assert not cast("AsyncConnectionPool[Any]", pool).closed
        assert (await http.get("/ready")).json()["checkpointer"] == "postgres"

        response = await http.post("/chat", json={"message": "Where is BP-1002?", "email": BEN})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["order_id"] == "BP-1002"
        assert body["thread_id"]

        assert main.RUNTIME.checkpointer is not None
        saved = await main.RUNTIME.checkpointer.aget_tuple(
            {"configurable": {"thread_id": body["thread_id"]}}
        )
        assert saved is not None
        assert saved.checkpoint["channel_values"]["result"].order_id == "BP-1002"

    assert main.RUNTIME.pool is None  # shutdown closed it


async def test_a_connection_the_server_dropped_is_replaced_before_use(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script(monkeypatch, replies=2)
    url = os.environ["DATABASE_URL"]
    async with main.lifespan(main.app), client() as http:
        assert main.RUNTIME.warmup is not None
        await main.RUNTIME.warmup
        first = await http.post("/chat", json={"message": "Where is BP-1002?", "email": BEN})
        assert first.status_code == 200, first.text

        # What a host does to an idle connection: the server ends it.
        async with await AsyncConnection.connect(url, autocommit=True) as admin:
            await admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = current_database() AND pid <> pg_backend_pid()"
            )

        second = await http.post("/chat", json={"message": "Where is BP-1002?", "email": BEN})
        assert second.status_code == 200, second.text


async def test_the_daily_cap_survives_a_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    test_day = date(2099, 1, 1)  # a day no real run uses, so the test owns its row
    monkeypatch.setattr(guards, "utc_today", lambda: test_day)
    script(monkeypatch)
    async with await AsyncConnection.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        await conn.execute("DELETE FROM daily_spend WHERE day = %s", (test_day,))

    async with main.lifespan(main.app):
        assert main.RUNTIME.warmup is not None
        await main.RUNTIME.warmup
        await guards.RECIPE.ledger.add(test_day, 1.00)  # today's cap, spent

    main.RUNTIME.agents.clear()
    async with main.lifespan(main.app), client() as http:
        assert main.RUNTIME.warmup is not None
        await main.RUNTIME.warmup
        response = await http.post("/chat", json={"message": "Where is BP-1002?", "email": BEN})

    assert response.status_code == 503
    assert response.json()["detail"] == guards.CAP_REACHED_MESSAGE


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
