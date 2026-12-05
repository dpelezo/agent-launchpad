"""The approval gate's record of requests waiting for a person (#4).

When the agent answers a cancellation or address change it can make, code (never the model)
pauses the agent's graph in Postgres and adds a row here. A person lists what's pending and
approves or rejects it; the decision resumes the paused graph, even after a restart.

Reads never pause: only replies routed `needs_approval` do. The row holds the order id and
the customer's message, never their email.
"""

from __future__ import annotations

import hmac
import os
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.agent import Route, StoreAgent
from app.hooks import ChatContext, Recipe
from app.runtime import ConnectionPool, Runtime, agent_dependency
from app.telemetry import tracer

STATUSES = ("pending", "approved", "rejected")


def approval_token() -> str | None:
    """The shared secret an approver sends as `Authorization: Bearer <token>`."""
    return os.environ.get("APPROVAL_TOKEN") or None


def token_matches(authorization: str | None, expected: str) -> bool:
    scheme, _, token = (authorization or "").partition(" ")
    return scheme.lower() == "bearer" and hmac.compare_digest(token.strip(), expected)


class ApprovalStore:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    async def setup(self) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(
                "CREATE TABLE IF NOT EXISTS approvals ("
                " thread_id text PRIMARY KEY,"
                " order_id text,"
                " request text NOT NULL,"
                " created_at timestamptz NOT NULL DEFAULT now(),"
                " status text NOT NULL DEFAULT 'pending'"
                "  CHECK (status IN ('pending', 'approved', 'rejected')),"
                " decided_at timestamptz,"
                " note text)"
            )

    async def add(self, thread_id: str, order_id: str | None, request: str) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(
                "INSERT INTO approvals (thread_id, order_id, request) VALUES (%s, %s, %s)",
                (thread_id, order_id, request),
            )

    async def pending(self) -> list[dict[str, Any]]:
        async with self._pool.connection() as conn:
            cursor = await conn.execute(
                "SELECT thread_id, order_id, request, created_at FROM approvals"
                " WHERE status = 'pending' ORDER BY created_at"
            )
            rows = await cursor.fetchall()
        return [{**row, "created_at": row["created_at"].isoformat()} for row in rows]

    async def status(self, thread_id: str) -> str | None:
        async with self._pool.connection() as conn:
            cursor = await conn.execute(
                "SELECT status FROM approvals WHERE thread_id = %s", (thread_id,)
            )
            row = await cursor.fetchone()
        return str(row["status"]) if row else None

    async def claim(self, thread_id: str, status: str, note: str | None) -> bool:
        """Record a decision, only if still pending; False when someone decided first."""
        async with self._pool.connection() as conn:
            cursor = await conn.execute(
                "UPDATE approvals SET status = %s, note = %s, decided_at = now()"
                " WHERE thread_id = %s AND status = 'pending' RETURNING thread_id",
                (status, note, thread_id),
            )
            return await cursor.fetchone() is not None

    async def release(self, thread_id: str) -> None:
        """Put a claimed request back to pending, when resuming the graph failed."""
        async with self._pool.connection() as conn:
            await conn.execute(
                "UPDATE approvals SET status = 'pending', note = NULL, decided_at = NULL"
                " WHERE thread_id = %s",
                (thread_id,),
            )


class Decision(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=500)


class ApprovalsRecipe(Recipe):
    """Pauses changes until a person decides (#4). Needs the postgres recipe."""

    name = "approvals"

    def __init__(self) -> None:
        self.store: ApprovalStore | None = None

    async def warm_up(self, runtime: Runtime) -> None:
        if runtime.pool is not None:
            store = ApprovalStore(runtime.pool)
            await store.setup()
            self.store = store

    async def shut_down(self, runtime: Runtime) -> None:
        del runtime
        self.store = None

    async def after_reply(self, chat: ChatContext) -> None:
        reply = chat.reply
        if reply and reply.route == Route.NEEDS_APPROVAL and chat.thread_id and self.store:
            await self.store.add(chat.thread_id, reply.order_id, chat.message)

    def approver(self, authorization: str | None) -> ApprovalStore:
        """Only a person holding APPROVAL_TOKEN can list or decide approvals."""
        token = approval_token()
        if token is None:
            raise HTTPException(status_code=503, detail="approvals are off: set APPROVAL_TOKEN")
        if not token_matches(authorization, token):
            raise HTTPException(status_code=401, detail="a valid approval token is required")
        if self.store is None:
            raise HTTPException(status_code=503, detail="approvals need DATABASE_URL")
        return self.store

    def routes(self) -> APIRouter:
        router = APIRouter()

        @router.get("/approvals")
        async def list_approvals(  # pyright: ignore[reportUnusedFunction]
            store: Annotated[ApprovalStore, Depends(_approver)],
        ) -> dict[str, list[dict[str, object]]]:
            """Changes the agent paused for a person, oldest first."""
            return {"pending": await store.pending()}

        @router.post("/approvals/{thread_id}")
        async def decide(  # pyright: ignore[reportUnusedFunction]
            thread_id: str,
            decision: Decision,
            store: Annotated[ApprovalStore, Depends(_approver)],
            agent: Annotated[StoreAgent, Depends(agent_dependency)],
        ) -> dict[str, object]:
            """Approve or reject a paused change; resumes the agent's graph from Postgres."""
            if await store.status(thread_id) is None:
                raise HTTPException(status_code=404, detail="no such approval")
            outcome = "approved" if decision.approve else "rejected"
            if not await store.claim(thread_id, outcome, decision.note):
                raise HTTPException(status_code=409, detail="already decided")
            with tracer.start_as_current_span("approval") as span:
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

        return router


RECIPE = ApprovalsRecipe()


def _approver(authorization: Annotated[str | None, Header()] = None) -> ApprovalStore:
    """The approvals routes' dependency; a module-level name, so FastAPI can resolve it."""
    return RECIPE.approver(authorization)
