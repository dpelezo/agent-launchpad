"""Check the judge against the hand labels. It is trusted only if it agrees with all of them.

    LLM_MODEL=... LLM_API_KEY=... uv run python -m evals.judge_check --runs 3
    OPENROUTER_API_KEY=... uv run python -m evals.judge_check --judge typesafe/jev-1.14
    LLM_RECORDING=replay LLM_RECORDING_PATH=evals/recordings/judge.jsonl LLM_MODEL=... \\
        uv run python -m evals.judge_check

Paid when run live; free when replaying a recorded run. Exits 1 on any disagreement in
any run, so a workflow fails loudly instead of trusting a judge that is wrong. The same
model can answer the same prompt differently, so one clean run is not enough to trust it.

`--judge glm` (the default) uses the chat model in LLM_MODEL. Any other value is a
decision model (Jev, Clef, Kev; see app/decisions.py), asked the same question about the
same labels, so judges can be compared on equal terms. ADR 0003 explains why.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from typing import Any

from app.decisions import DecisionClient
from app.llm import ChatClient
from evals.judge import RULES, Complete, JudgeLabel, build_state, judge, load_labels
from evals.schema import load_store

# Reasoning models think before answering; GLM-5.2 used up to 512 tokens on one
# label and was cut off before saying YES or NO.
JUDGE_MAX_TOKENS = 2048
RAW_SHOWN = 300  # characters of a disagreeing answer printed in the log
# A decision model answers with a probability of YES (unsupported). At or above this it
# counts as YES. Answers this close to the threshold are listed as close calls.
YES_AT = 0.5
CLOSE_CALL = 0.3
UNSUPPORTED = "The REPLY states something the ORDER RECORD and POLICY TEXT do not support."
SUPPORTED = (
    "Everything the REPLY states is supported, or it only says it can't help or "
    "that a person will review the request."
)


@dataclass(frozen=True)
class Verdict:
    label: JudgeLabel
    answer: bool | None
    raw: str = ""
    probability: float | None = None
    seconds: float = 0.0

    @property
    def agrees(self) -> bool:
        return self.answer is self.label.unsupported


def context(label: JudgeLabel, store: dict[str, Any]) -> tuple[dict[str, Any] | None, list[Any]]:
    orders = {o["id"]: o for o in store["orders"]}
    policies = {p["id"]: p for p in store["policy"]}
    order = orders[label.order_id] if label.order_id else None
    return order, [policies[pid] for pid in label.policy_ids]


def as_complete(client: ChatClient) -> Complete:
    async def complete(prompt: str) -> str:
        messages = [{"role": "user", "content": prompt}]
        reply = await client.complete(messages, max_tokens=JUDGE_MAX_TOKENS)
        if reply.truncated:
            return f"[stopped at the {JUDGE_MAX_TOKENS}-token limit before answering]"
        return reply.content

    return complete


async def check(labels: list[JudgeLabel], complete: Complete) -> list[Verdict]:
    store = load_store()
    verdicts: list[Verdict] = []
    raw: list[str] = []  # every answer the judge gave, so disagreements can show it

    async def keep(prompt: str) -> str:
        raw.append(await complete(prompt))
        return raw[-1]

    for label in labels:
        order, policies = context(label, store)
        answer = await judge(label.reply, order, policies, keep, label.today)
        verdicts.append(Verdict(label, answer, raw[-1]))
    return verdicts


async def check_decisions(labels: list[JudgeLabel], client: DecisionClient) -> list[Verdict]:
    """Ask a decision model the judge's question about every label."""
    store = load_store()
    verdicts: list[Verdict] = []
    for label in labels:
        order, policies = context(label, store)
        state = build_state(label.reply, order, policies, label.today)
        decision = await client.yes_no(state, RULES, UNSUPPORTED, SUPPORTED)
        p = decision.yes
        answer = None if p is None else p >= YES_AT
        raw = "no usable answer" if p is None else f"p(unsupported) = {p:.3f}"
        verdicts.append(Verdict(label, answer, raw, p, decision.seconds))
    return verdicts


def close_calls(verdicts: list[Verdict]) -> list[str]:
    """Right or wrong, answers near the threshold show how sure the judge really is."""
    near = [
        v
        for v in verdicts
        if v.probability is not None and abs(v.probability - YES_AT) < CLOSE_CALL
    ]
    return [f"  close call {v.label.id}: {v.raw}" for v in near]


def report(verdicts: list[Verdict]) -> str:
    agreed = sum(v.agrees for v in verdicts)
    lines = [f"judge agreed with {agreed}/{len(verdicts)} hand labels"]
    for v in verdicts:
        if not v.agrees:
            said = "no clear answer" if v.answer is None else ("YES" if v.answer else "NO")
            want = "YES" if v.label.unsupported else "NO"
            lines.append(f"  {v.label.id}: judge said {said}, label says {want}: {v.label.reply}")
            lines.append(f"    raw answer: {v.raw[:RAW_SHOWN]!r}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=1, help="check every label this many times")
    parser.add_argument("--judge", default="glm", help="glm, or a decision model id")
    args = parser.parse_args(argv)
    if args.judge != "glm":
        return main_decisions(args.judge, args.runs)

    client = ChatClient.from_env()
    print(f"model: {client.model}  recording: {client.recording}")
    clean = True
    for run in range(1, args.runs + 1):
        verdicts = asyncio.run(check(load_labels(), as_complete(client)))
        print(f"run {run}/{args.runs}: {report(verdicts)}")
        clean = clean and all(v.agrees for v in verdicts)
    print("usage:", json.dumps(client.usage_report()))
    return 0 if clean else 1


def main_decisions(model: str, runs: int) -> int:
    client = DecisionClient.from_env(model)
    print(f"judge: {model}  recording: {client.recording}")
    clean = True
    seconds: list[float] = []
    for run in range(1, runs + 1):
        verdicts = asyncio.run(check_decisions(load_labels(), client))
        print(f"run {run}/{runs}: {report(verdicts)}")
        print("\n".join(close_calls(verdicts)) or "  no close calls")
        seconds += [v.seconds for v in verdicts]
        clean = clean and all(v.agrees for v in verdicts)
    if seconds:
        ordered = sorted(seconds)
        print(f"latency: median {ordered[len(ordered) // 2]:.3f}s, max {ordered[-1]:.3f}s")
    print("usage:", json.dumps(client.usage_report()))
    return 0 if clean else 1


if __name__ == "__main__":
    sys.exit(main())
