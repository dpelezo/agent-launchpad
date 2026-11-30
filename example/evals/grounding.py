"""The judge's check on a live reply: does it state anything the record doesn't support?

`evals.run --judge <id>` adds this check to every case, next to the deterministic
scorer. The judge sees what its hand labels were checked on (evals/judge_labels.jsonl):
the case's date, the order record, the policy text that matters, and the reply. A reply
the judge finds unsupported fails its case, and so does a judge that gives no answer:
an unchecked reply is never counted as a pass.

The judge must be a different model from the agent (#29): a model may favour its own
replies, and agreeing with fixed hand labels doesn't rule that out. `glm`, or any id
equal to LLM_MODEL, is refused unless `allow_self` is set for an experiment.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from app.decisions import DecisionClient
from app.llm import ChatClient, LLMError
from evals.judge import RULES, SUPPORTED, UNSUPPORTED, build_state, judge
from evals.judge_check import YES_AT, as_complete
from evals.schema import AgentResult, Case

GLM = "glm"


class SelfJudgeError(LLMError):
    """The judge would be the agent's own model."""


def context(
    case: Case, result: AgentResult, store: dict[str, Any]
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    """The order record and policy text the reply should be checked against.

    The order is the one the case is about, or else the one the reply names. The
    policies are those the case expects plus those the reply cites, so a reply that
    quotes the wrong policy is still checked against the right one.
    """
    orders = {o["id"]: o for o in store["orders"]}
    policies = {p["id"]: p for p in store["policy"]}
    order_id = case.expected.order_id or result.order_id
    wanted = [*case.expected.citations, *result.citations]
    chosen = list(dict.fromkeys(pid for pid in wanted if pid in policies))
    return orders.get(order_id) if order_id else None, [policies[pid] for pid in chosen]


@dataclass
class Grounding:
    """Runs one judge over live replies and keeps its usage."""

    judge: str
    decisions: DecisionClient | None = None
    chat: ChatClient | None = None
    unchecked: list[str] = field(default_factory=list[str])

    @classmethod
    def from_env(cls, judge_id: str, *, allow_self: bool = False) -> Grounding:
        agent_model = (os.environ.get("LLM_MODEL") or "").strip()
        is_self = judge_id == GLM or (bool(agent_model) and judge_id == agent_model)
        if is_self and not allow_self:
            raise SelfJudgeError(
                f"the judge {judge_id!r} is the agent's own model ({agent_model or 'LLM_MODEL'}); "
                "pick a different judge (#29) or pass --allow-self-judge for an experiment"
            )
        if judge_id == GLM:
            return cls(judge_id, chat=ChatClient.from_env())
        return cls(judge_id, decisions=DecisionClient.from_env(judge_id))

    async def failure(self, case: Case, result: AgentResult, store: dict[str, Any]) -> str | None:
        """The reason the reply fails, or None if the judge finds it supported."""
        order, policies = context(case, result, store)
        if self.decisions is not None:
            state = build_state(result.reply, order, policies, case.input.today)
            p = (await self.decisions.yes_no(state, RULES, UNSUPPORTED, SUPPORTED)).yes
            if p is None:
                self.unchecked.append(case.id)
                return f"judge: {self.judge} gave no answer, so the reply is unchecked"
            if p >= YES_AT:
                return f"judge: unsupported claim (p = {p:.2f})"
            return None
        if self.chat is None:
            raise LLMError(f"judge {self.judge!r} has no client")
        verdict = await judge(
            result.reply, order, policies, as_complete(self.chat), case.input.today
        )
        if verdict is None:
            self.unchecked.append(case.id)
            return f"judge: {self.judge} gave no answer, so the reply is unchecked"
        return "judge: unsupported claim" if verdict else None

    def usage(self) -> dict[str, Any]:
        client = self.decisions or self.chat
        report: dict[str, Any] = client.usage_report() if client else {}
        return {"judge": self.judge, **report, "unchecked": self.unchecked}
