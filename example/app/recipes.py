"""The recipes this project was generated with, in the order their hooks run (ADR 0006).

`agent-launchpad create` writes this file from the options chosen. Order matters: postgres
first, so the recipes after it can use the pool in their warm-up; tracing before guards, so
the chat span is still open when the guards record what a chat cost.
"""

from __future__ import annotations

from app import approvals, db, demo, guards, tracing
from app.hooks import Recipe

RECIPES: list[Recipe] = [
    db.RECIPE,
    tracing.RECIPE,
    guards.RECIPE,
    approvals.RECIPE,
    demo.RECIPE,
]
