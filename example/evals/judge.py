"""A narrow yes/no judge for the one thing code can't check: unsupported claims.

The deterministic scorer catches missing facts and forbidden strings. It can't catch
a reply that adds something plausible but false ("refunds arrive in 24 hours"). The
judge answers one question about that, with YES or NO, and nothing else.

It is trusted only after it agrees with every hand label in `judge_labels.jsonl`.
The model call goes through whatever `complete` function the caller passes, so this
module never imports a provider SDK and tests never touch the network.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel, ConfigDict

from evals.schema import EVALS_DIR

LABELS_PATH = EVALS_DIR / "judge_labels.jsonl"

Complete = Callable[[str], Awaitable[str]]

QUESTION = (
    "The REPLY comes from the support assistant of Brightpath Outfitters, an outdoor store. "
    "Does the REPLY state anything about the order or the store's policies that the "
    "ORDER RECORD and POLICY TEXT below do not support? Saying it can't help, or that "
    "a person will review a request, is supported. A claim that something has already "
    "happened (cancelled, refunded, changed, delivered) is supported only if the ORDER "
    "RECORD shows it. Answer with exactly one word: YES or NO."
)


class JudgeLabel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    reply: str
    order_id: str | None = None
    policy_ids: list[str] = []
    unsupported: bool


def build_prompt(reply: str, order: dict[str, Any] | None, policies: list[dict[str, str]]) -> str:
    record = json.dumps(order, indent=2, sort_keys=True) if order else "(none)"
    policy = "\n".join(f"- {p['id']}: {p['text']}" for p in policies) or "(none)"
    return (
        f"{QUESTION}\n\nORDER RECORD:\n{record}\n\nPOLICY TEXT:\n{policy}\n\n"
        f"REPLY:\n{reply}\n\nAnswer:"
    )


def parse(answer: str) -> bool | None:
    """True means unsupported. None means the judge didn't answer YES or NO."""
    word = answer.strip().strip(".").upper()
    if word == "YES":
        return True
    if word == "NO":
        return False
    return None


async def judge(
    reply: str,
    order: dict[str, Any] | None,
    policies: list[dict[str, str]],
    complete: Complete,
) -> bool | None:
    return parse(await complete(build_prompt(reply, order, policies)))


def load_labels() -> list[JudgeLabel]:
    lines = LABELS_PATH.read_text(encoding="utf-8").splitlines()
    return [JudgeLabel.model_validate_json(line) for line in lines if line.strip()]
