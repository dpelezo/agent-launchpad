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
from typing import Any

from app.db import Pool

STATUSES = ("pending", "approved", "rejected")


def approval_token() -> str | None:
    """The shared secret an approver sends as `Authorization: Bearer <token>`."""
    return os.environ.get("APPROVAL_TOKEN") or None


def token_matches(authorization: str | None, expected: str) -> bool:
    scheme, _, token = (authorization or "").partition(" ")
    return scheme.lower() == "bearer" and hmac.compare_digest(token.strip(), expected)


class ApprovalStore:
    def __init__(self, pool: Pool) -> None:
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
