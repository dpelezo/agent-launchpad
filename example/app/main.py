"""The API: a health check, a readiness check and the store support agent.

Lifecycle rules (#3), each one a bug we hit in helpdesk-copilot:

- `/health` answers as soon as the process is up, even while startup is still warming up,
  so a host's health check never kills a slow start. `/ready` says when warm-up is done.
- Warm-up runs as a background task: blocking setup (reading the store file) runs in a
  thread, never on the event loop.
- The database pool and the checkpointer live in `RUNTIME` for the life of the process.
  They are opened by the lifespan and closed when it ends, never by a local context manager
  that closes them as soon as startup returns.

Guards (#4, `app/guards.py`): `/chat` checks the rate limit per visitor, then the daily
dollar cap, before it calls the model, and adds what the call cost afterwards.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from pydantic import BaseModel, Field

from app import approvals, db, demo, guards, tracing
from app.agent import AgentReply, Route, StoreAgent
from app.llm import ChatClient, LLMError
from app.store import Store, load_store

logger = logging.getLogger(__name__)

WARMUP_WAIT_SECONDS = 30.0


@dataclass
class Runtime:
    """What the process holds open between requests."""

    store: Store | None = None
    pool: db.Pool | None = None
    checkpointer: AsyncPostgresSaver | None = None
    warmup: asyncio.Task[None] | None = None
    error: str | None = None
    agents: dict[str, StoreAgent] = field(default_factory=dict[str, StoreAgent])
    ledger: guards.SpendLedger = field(default_factory=guards.MemoryLedger)
    limiter: guards.RateLimiter | None = None
    approvals: approvals.ApprovalStore | None = None

    @property
    def ready(self) -> bool:
        return self.warmup is not None and self.warmup.done() and self.error is None


RUNTIME = Runtime()


async def warm_up(runtime: Runtime) -> None:
    """Load the store and, when `DATABASE_URL` is set, open the pool and the checkpointer."""
    try:
        runtime.store = await asyncio.to_thread(load_store)
        url = db.database_url()
        if url is None:
            logger.warning("DATABASE_URL is not set: running without a checkpointer")
            return
        runtime.pool = db.make_pool(url)
        await runtime.pool.open(wait=True, timeout=db.OPEN_TIMEOUT_SECONDS)
        runtime.checkpointer = AsyncPostgresSaver(runtime.pool)  # pyright: ignore[reportArgumentType]
        await runtime.checkpointer.setup()
        ledger = guards.PostgresLedger(runtime.pool)
        await ledger.setup()
        runtime.ledger = ledger
        store = approvals.ApprovalStore(runtime.pool)
        await store.setup()
        runtime.approvals = store
    except Exception as error:  # reported on /ready and /chat, never raised
        runtime.error = f"{type(error).__name__}: {error}"
        logger.exception("warm-up failed")


async def shut_down(runtime: Runtime) -> None:
    if runtime.warmup is not None and not runtime.warmup.done():
        runtime.warmup.cancel()
    if runtime.pool is not None:
        await runtime.pool.close()
    runtime.pool = runtime.checkpointer = runtime.warmup = runtime.store = None
    runtime.error = None
    runtime.agents.clear()
    runtime.ledger = guards.MemoryLedger()
    runtime.limiter = None
    runtime.approvals = None


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
    tracing.setup()
    RUNTIME.warmup = asyncio.create_task(warm_up(RUNTIME))
    try:
        yield
    finally:
        await shut_down(RUNTIME)
        tracing.shutdown()


app = FastAPI(title="launchpad example agent", lifespan=lifespan)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    email: str | None = Field(default=None, max_length=254)


class ChatResponse(AgentReply):
    """The agent's reply, plus the thread its steps were saved under (None without a database)."""

    thread_id: str | None = None


def get_agent() -> StoreAgent:
    """Built on first use, so the app starts (and /health answers) without a model key."""
    key = "postgres" if RUNTIME.checkpointer is not None else "memory"
    if key not in RUNTIME.agents:
        store = RUNTIME.store or load_store()
        model = guards.MeteredModel(ChatClient.from_env())
        RUNTIME.agents[key] = StoreAgent(model, store, RUNTIME.checkpointer)
    return RUNTIME.agents[key]


async def agent_dependency() -> StoreAgent:
    if RUNTIME.warmup is not None:  # no lifespan (some tests): nothing to wait for
        try:
            await asyncio.wait_for(asyncio.shield(RUNTIME.warmup), WARMUP_WAIT_SECONDS)
        except TimeoutError:
            raise HTTPException(status_code=503, detail="still starting up") from None
    if RUNTIME.error is not None:
        raise HTTPException(status_code=503, detail=f"startup failed: {RUNTIME.error}")
    try:
        return get_agent()
    except LLMError as error:
        raise HTTPException(status_code=503, detail=f"model not configured: {error}") from None


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def home() -> str:
    """The demo page: a chat that calls /chat, so every guard still applies."""
    return demo.page()


@app.get("/demo/customers")
def demo_customers() -> list[demo.SampleCustomer]:
    """Fictional customers the demo page offers to sign in as."""
    return list(demo.SAMPLES)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check for the host and for `docker compose`: up, even while warming up."""
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, object]:
    """Readiness: warm-up finished, and whether steps are saved to Postgres."""
    return {
        "ready": RUNTIME.ready,
        "checkpointer": "postgres" if RUNTIME.checkpointer is not None else "none",
        "error": RUNTIME.error,
    }


async def guard(http: Request) -> guards.Pricing:
    """Rate limit, then the daily cap. Refusals are fixed messages, never model text."""
    if RUNTIME.limiter is None:
        try:
            RUNTIME.limiter = guards.RateLimiter.from_env()
        except guards.GuardConfigError as error:
            raise HTTPException(status_code=503, detail=str(error)) from None
    visitor = guards.visitor_id(dict(http.headers), http.client.host if http.client else None)
    if not RUNTIME.limiter.allow(visitor):
        raise HTTPException(
            status_code=429,
            detail=guards.RATE_LIMITED_MESSAGE,
            headers={"Retry-After": str(int(guards.WINDOW_SECONDS))},
        )
    try:
        pricing = guards.Pricing.from_env()
    except guards.GuardConfigError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    if await RUNTIME.ledger.spent(guards.utc_today()) >= pricing.daily_cap_usd:
        raise HTTPException(
            status_code=503,
            detail=guards.CAP_REACHED_MESSAGE,
            headers={"Retry-After": str(guards.seconds_until_midnight_utc())},
        )
    return pricing


@app.post("/chat")
async def chat(
    request: ChatRequest,
    pricing: Annotated[guards.Pricing, Depends(guard)],
    agent: Annotated[StoreAgent, Depends(agent_dependency)],
) -> ChatResponse:
    today = datetime.now(UTC).date()
    thread_id = str(uuid4()) if RUNTIME.checkpointer is not None else None
    with tracing.tracer.start_as_current_span("chat") as span, guards.metering() as meter:
        span.set_attribute("thread_id", thread_id or "")
        span.set_attribute("signed_in", request.email is not None)
        if tracing.content_enabled():
            span.set_attribute("message", request.message)
        try:
            reply = await agent.answer(request.message, request.email, today, thread_id)
        except LLMError as error:
            raise HTTPException(status_code=502, detail=f"model call failed: {error}") from None
        finally:
            cost = pricing.cost(meter.input_tokens, meter.output_tokens)
            span.set_attribute("input_tokens", meter.input_tokens)
            span.set_attribute("output_tokens", meter.output_tokens)
            span.set_attribute("cost_usd", cost)
            if cost > 0:
                await RUNTIME.ledger.add(guards.utc_today(), cost)
        span.set_attribute("route", reply.route.value)
        span.set_attribute("order_id", reply.order_id or "")
        span.set_attribute("citations", reply.citations)
        if tracing.content_enabled():
            span.set_attribute("reply", reply.reply)
    if reply.route == Route.NEEDS_APPROVAL and thread_id and RUNTIME.approvals is not None:
        await RUNTIME.approvals.add(thread_id, reply.order_id, request.message)
    return ChatResponse(**reply.model_dump(), thread_id=thread_id)


class Decision(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=500)


def approver(authorization: Annotated[str | None, Header()] = None) -> approvals.ApprovalStore:
    """Only a person holding APPROVAL_TOKEN can list or decide approvals."""
    token = approvals.approval_token()
    if token is None:
        raise HTTPException(status_code=503, detail="approvals are off: set APPROVAL_TOKEN")
    if not approvals.token_matches(authorization, token):
        raise HTTPException(status_code=401, detail="a valid approval token is required")
    if RUNTIME.approvals is None:
        raise HTTPException(status_code=503, detail="approvals need DATABASE_URL")
    return RUNTIME.approvals


@app.get("/approvals")
async def list_approvals(
    store: Annotated[approvals.ApprovalStore, Depends(approver)],
) -> dict[str, list[dict[str, object]]]:
    """Changes the agent paused for a person, oldest first."""
    return {"pending": await store.pending()}


@app.post("/approvals/{thread_id}")
async def decide(
    thread_id: str,
    decision: Decision,
    store: Annotated[approvals.ApprovalStore, Depends(approver)],
    agent: Annotated[StoreAgent, Depends(agent_dependency)],
) -> dict[str, object]:
    """Approve or reject a paused change; resumes the agent's graph from Postgres."""
    status = await store.status(thread_id)
    if status is None:
        raise HTTPException(status_code=404, detail="no such approval")
    outcome = "approved" if decision.approve else "rejected"
    if not await store.claim(thread_id, outcome, decision.note):
        raise HTTPException(status_code=409, detail="already decided")
    with tracing.tracer.start_as_current_span("approval") as span:
        span.set_attribute("thread_id", thread_id)
        span.set_attribute("approved", decision.approve)
        try:
            saved = await agent.decide(
                thread_id,
                {
                    "approved": decision.approve,
                    "note": decision.note,
                    "decided_at": datetime.now(UTC).isoformat(),
                },
            )
        except Exception:
            await store.release(thread_id)
            raise
    return {"thread_id": thread_id, "status": outcome, "approval": saved}
