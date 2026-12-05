"""The approval gate (#4): changes pause for a person, reads never do."""

from datetime import date

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app import main
from app.agent import Route, StoreAgent
from app.approvals import token_matches
from app.store import load_store
from tests.fakes import ScriptedModel, calls, tool_call

pytestmark = [pytest.mark.unit, pytest.mark.anyio]

TODAY = date(2026, 11, 20)
CHLOE = "chloe.martin@example.com"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def cancel_script() -> ScriptedModel:
    return ScriptedModel(
        calls(tool_call("lookup_order", {"order_id": "BP-1003"})),
        calls(
            tool_call(
                "respond",
                {"route": "needs_approval", "order_id": "BP-1003",
                 "reply": "A support agent will review your cancellation request.",
                 "citations": ["BP-1003", "P-CANCELLATION"]},
                "r1",
            )
        ),
    )  # fmt: skip


def status_script() -> ScriptedModel:
    return ScriptedModel(
        calls(tool_call("lookup_order", {"order_id": "BP-1003"})),
        calls(
            tool_call(
                "respond",
                {"route": "order_status", "order_id": "BP-1003",
                 "reply": "BP-1003 is still processing.", "citations": ["BP-1003"]},
                "r1",
            )
        ),
    )  # fmt: skip


async def test_a_change_pauses_the_graph_until_a_person_decides() -> None:
    saver = InMemorySaver()
    agent = StoreAgent(cancel_script(), load_store(), saver)

    reply = await agent.answer("Cancel BP-1003", CHLOE, TODAY, "t-1")
    assert reply.route == Route.NEEDS_APPROVAL  # the customer gets the reply at once

    paused = await saver.aget_tuple({"configurable": {"thread_id": "t-1"}})
    assert paused is not None
    assert paused.pending_writes  # the interrupt, waiting

    decision = await agent.decide("t-1", {"approved": False, "note": "customer called back"})
    assert decision == {"approved": False, "note": "customer called back"}


async def test_reads_never_pause() -> None:
    saver = InMemorySaver()
    agent = StoreAgent(status_script(), load_store(), saver)

    reply = await agent.answer("Where is BP-1003?", CHLOE, TODAY, "t-2")
    assert reply.route == Route.ORDER_STATUS

    state = await saver.aget_tuple({"configurable": {"thread_id": "t-2"}})
    assert state is not None
    assert state.checkpoint["channel_values"].get("approval") is None
    assert not state.pending_writes


async def test_without_a_checkpointer_nothing_pauses() -> None:
    agent = StoreAgent(cancel_script(), load_store())
    reply = await agent.answer("Cancel BP-1003", CHLOE, TODAY)
    assert reply.route == Route.NEEDS_APPROVAL


def test_the_token_must_match_exactly() -> None:
    assert token_matches("Bearer s3cret-test", "s3cret-test")
    assert token_matches("bearer s3cret-test", "s3cret-test")
    assert not token_matches("Bearer wrong", "s3cret-test")
    assert not token_matches("s3cret-test", "s3cret-test")
    assert not token_matches(None, "s3cret-test")


async def get_approvals(headers: dict[str, str] | None = None) -> httpx.Response:
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        return await http.get("/approvals", headers=headers)


async def test_approvals_are_off_without_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APPROVAL_TOKEN", raising=False)
    response = await get_approvals({"Authorization": "Bearer anything"})
    assert response.status_code == 503
    assert response.json()["detail"] == "approvals are off: set APPROVAL_TOKEN"


async def test_approvals_need_the_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPROVAL_TOKEN", "test-not-a-real-token")
    assert (await get_approvals()).status_code == 401
    assert (await get_approvals({"Authorization": "Bearer wrong"})).status_code == 401


async def test_approvals_need_a_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPROVAL_TOKEN", "test-not-a-real-token")
    response = await get_approvals({"Authorization": "Bearer test-not-a-real-token"})
    assert response.status_code == 503
    assert response.json()["detail"] == "approvals need DATABASE_URL"
