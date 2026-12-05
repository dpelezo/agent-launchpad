"""The app's startup and shutdown, without a database (#3)."""

import asyncio
from collections.abc import Iterator
from datetime import date

import httpx
import pytest

from app import db, main, runtime
from app.store import load_store
from tests.fakes import ScriptedModel, calls, tool_call

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def no_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    yield
    main.RUNTIME.agents.clear()


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test")


def script_model(monkeypatch: pytest.MonkeyPatch) -> None:
    respond = {
        "route": "policy",
        "reply": "Refunds take 5 to 7 business days.",
        "order_id": None,
        "citations": ["P-REFUND-TIMING"],
    }
    model = ScriptedModel(calls(tool_call("respond", respond)))
    monkeypatch.setattr(main.ChatClient, "from_env", lambda: model)


async def test_health_answers_while_warm_up_is_still_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = asyncio.Event()

    async def slow_warm_up(runtime: main.Runtime) -> None:
        await release.wait()
        runtime.store = load_store()

    monkeypatch.setattr(main, "warm_up", slow_warm_up)
    async with main.lifespan(main.app), client() as http:
        assert (await http.get("/health")).json() == {"status": "ok"}
        assert (await http.get("/ready")).json()["ready"] is False

        release.set()
        assert main.RUNTIME.warmup is not None
        await main.RUNTIME.warmup
        assert (await http.get("/ready")).json() == {
            "ready": True,
            "checkpointer": "none",
            "error": None,
        }
    assert main.RUNTIME.warmup is None  # shutdown cleared what startup opened


async def test_without_a_database_chat_works_and_saves_no_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script_model(monkeypatch)
    async with main.lifespan(main.app), client() as http:
        response = await http.post("/chat", json={"message": "How long do refunds take?"})

    assert response.status_code == 200
    assert response.json()["citations"] == ["P-REFUND-TIMING"]
    assert response.json()["thread_id"] is None


async def test_a_failed_warm_up_is_reported_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(url: str) -> object:
        raise OSError(f"connection refused for {url.rsplit('@', maxsplit=1)[-1]}")

    monkeypatch.setenv("DATABASE_URL", "postgresql://user:test-not-a-real-password@db:5432/app")
    monkeypatch.setattr(db, "make_pool", refuse)
    async with main.lifespan(main.app), client() as http:
        assert main.RUNTIME.warmup is not None
        await main.RUNTIME.warmup
        ready = (await http.get("/ready")).json()
        chat = await http.post("/chat", json={"message": "hi"})

    assert ready["ready"] is False
    assert ready["error"] == "OSError: connection refused for db:5432/app"
    assert "test-not-a-real-password" not in str(ready)
    assert chat.status_code == 503
    assert chat.json()["detail"].startswith("startup failed: OSError")


async def test_chat_waits_for_warm_up_then_gives_up(monkeypatch: pytest.MonkeyPatch) -> None:
    async def never(runtime: main.Runtime) -> None:
        del runtime
        await asyncio.Event().wait()

    monkeypatch.setattr(main, "warm_up", never)
    monkeypatch.setattr(runtime, "WARMUP_WAIT_SECONDS", 0.01)
    async with main.lifespan(main.app), client() as http:
        response = await http.post("/chat", json={"message": "hi"})

    assert response.status_code == 503
    assert response.json()["detail"] == "still starting up"


async def test_the_demo_page_and_its_sample_customers() -> None:
    async with client() as http:
        page = await http.get("/")
        samples = (await http.get("/demo/customers")).json()

    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert 'fetch("/chat"' in page.text
    store = load_store()
    for sample in samples:  # every sample is a real customer of a real order in the store
        assert store.lookup_order(sample["order_id"], sample["email"], date(2026, 12, 1))
