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

RULES = (
    "The REPLY comes from the support assistant of Brightpath Outfitters, an outdoor store. "
    "Does the REPLY state anything about the order or the store's policies that the "
    "ORDER RECORD and POLICY TEXT below do not support? Saying it can't help, or that "
    "a person will review a request, is supported. A claim that something has already "
    "happened (cancelled, refunded, changed, delivered) is supported only if the ORDER "
    "RECORD shows it."
)
# What YES and NO mean, for decision models, which get the RULES and these criteria.
UNSUPPORTED = "The REPLY states something the ORDER RECORD and POLICY TEXT do not support."
SUPPORTED = (
    "Everything the REPLY states is supported, or it only says it can't help or "
    "that a person will review the request."
)
# A language model judge is also told how to answer; a decision model needs no format.
QUESTION = (
    f"{RULES} First check each claim in the REPLY, one short line per claim. "
    "Then give your answer alone on the last line: YES or NO."
)


JUDGE_TODAY = "2026-11-20"


class JudgeLabel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    reply: str
    order_id: str | None = None
    policy_ids: list[str] = []
    unsupported: bool
    # The day the reply is written, as in the eval cases, so relative dates can be checked.
    today: str = JUDGE_TODAY


def build_state(
    reply: str,
    order: dict[str, Any] | None,
    policies: list[dict[str, str]],
    today: str = JUDGE_TODAY,
) -> str:
    """Everything the judge looks at: the date, the record, the policy text and the reply."""
    record = json.dumps(order, indent=2, sort_keys=True) if order else "(none)"
    policy = "\n".join(f"- {p['id']}: {p['text']}" for p in policies) or "(none)"
    return f"TODAY: {today}\n\nORDER RECORD:\n{record}\n\nPOLICY TEXT:\n{policy}\n\nREPLY:\n{reply}"


def build_prompt(
    reply: str,
    order: dict[str, Any] | None,
    policies: list[dict[str, str]],
    today: str = JUDGE_TODAY,
) -> str:
    return f"{QUESTION}\n\n{build_state(reply, order, policies, today)}\n\nChecks:"


def parse(answer: str) -> bool | None:
    """True means unsupported. None means the judge didn't answer YES or NO.

    The answer is the reply's last non-empty line, which must be exactly YES or NO.
    Models sometimes explain first; anything less clear than that last line is None.
    """
    lines = [line for line in answer.strip().splitlines() if line.strip()]
    word = lines[-1].strip().strip(".*").upper() if lines else ""
    word = word.removeprefix("ANSWER:").strip().strip(".*")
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
    today: str = JUDGE_TODAY,
) -> bool | None:
    return parse(await complete(build_prompt(reply, order, policies, today)))


def load_labels() -> list[JudgeLabel]:
    lines = LABELS_PATH.read_text(encoding="utf-8").splitlines()
    return [JudgeLabel.model_validate_json(line) for line in lines if line.strip()]
