"""Check the judge against the hand labels. It is trusted only if it agrees with all of them.

    LLM_MODEL=... LLM_API_KEY=... uv run python -m evals.judge_check --runs 3
    OPENROUTER_API_KEY=... uv run python -m evals.judge_check --judge typesafe/jev-1.14
    LLM_RECORDING=replay LLM_RECORDING_PATH=evals/recordings/judge.jsonl LLM_MODEL=... \\
        uv run python -m evals.judge_check

Paid when run live; free when replaying a recorded run. Exits 1 on any disagreement in
any run, so a workflow fails loudly instead of trusting a judge that is wrong. The same
model can answer the same prompt differently, so one clean run is not enough to trust it.

`--judge` defaults to DEFAULT_JUDGE, the decision model picked by the comparison of
2026-11-30 (evals/results/README.md). `glm` uses the chat model in LLM_MODEL; any other
value is a decision model (see app/decisions.py), asked the same question about the same
labels, so judges are compared on equal terms. ADR 0003 explains why.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.decisions import DecisionClient
from app.llm import (
    BudgetExceededError,
    ChatClient,
    LLMError,
    _budget,  # pyright: ignore[reportPrivateUsage]
)
from evals.judge import RULES, Complete, JudgeLabel, build_state, judge, load_labels
from evals.schema import load_store
from evals.stats import share, wilson

# Reasoning models think before answering; GLM-5.2 used up to 512 tokens on one
# label and was cut off before saying YES or NO.
JUDGE_MAX_TOKENS = 2048
RAW_SHOWN = 300  # characters of a disagreeing answer printed in the log
# A decision model answers with a probability of YES (unsupported). At or above this it
# counts as YES. Answers this close to the threshold are listed as close calls.
# Picked by measurement (ADR 0003 and its amendment): no close calls, cheapest such,
# widest margin. Provisional until the harder labels of #28 rerun the confirm.
DEFAULT_JUDGE = "liquid/d1.2-ultra"
YES_AT = 0.5
MISSED_SHOWN = 6  # label ids listed per judge in the comparison table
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
    total = len(verdicts)
    lines = [f"judge agreed with {agreed}/{total} hand labels ({share(agreed, total)})"]
    for v in verdicts:
        if not v.agrees:
            said = "no clear answer" if v.answer is None else ("YES" if v.answer else "NO")
            want = "YES" if v.label.unsupported else "NO"
            lines.append(f"  {v.label.id}: judge said {said}, label says {want}: {v.label.reply}")
            lines.append(f"    raw answer: {v.raw[:RAW_SHOWN]!r}")
    return "\n".join(lines)


@dataclass
class Row:
    """One judge's line in the comparison table."""

    judge: str
    scores: list[int] = field(default_factory=list[int])
    labels: int = 0
    missed: list[str] = field(default_factory=list[str])
    close: int = 0
    seconds: list[float] = field(default_factory=list[float])
    calls: int = 0
    cost: float = 0.0
    tokens: int = 0
    hosts: dict[str, int] = field(default_factory=dict[str, int])
    error: str = ""

    @property
    def passed(self) -> bool:
        return not self.error and bool(self.scores) and all(s == self.labels for s in self.scores)

    def cells(self) -> list[str]:
        ordered = sorted(self.seconds)
        median = f"{ordered[len(ordered) // 2]:.2f}s" if ordered else "-"
        per_1k = f"${self.cost / self.calls * 1000:.2f}" if self.calls and self.cost else "-"
        scores = ", ".join(f"{s}/{self.labels}" for s in self.scores) or "-"
        shown = ", ".join(self.missed[:MISSED_SHOWN])
        more = len(self.missed) - MISSED_SHOWN
        missed = self.error or ((shown + (f" +{more} more" if more > 0 else "")) or "-")
        hosts = ", ".join(sorted(self.hosts)) or "-"
        verdict = "pass" if self.passed else "fail"
        interval = "-"
        if self.scores and not self.error:
            low, high = wilson(self.labels - len(self.missed), self.labels)
            interval = f"{low:.0%}-{high:.0%}"
        return [
            self.judge,
            verdict,
            scores,
            interval,
            missed,
            str(self.close),
            median,
            per_1k,
            hosts,
        ]


TABLE_HEAD = [
    "Judge",
    "Result",
    "Score per run",
    "Missed",
    "Close calls",
    "Median",
    "Per 1,000",
    "Hosts",
]


def table(rows: list[Row]) -> str:
    """Passing judges first, cheapest first; then the rest by best score."""

    def order(row: Row) -> tuple[int, float, int]:
        per_call = row.cost / row.calls if row.calls else float("inf")
        return (0 if row.passed else 1, per_call, -min(row.scores, default=-1))

    lines = ["| " + " | ".join(TABLE_HEAD) + " |", "|" + " --- |" * len(TABLE_HEAD)]
    lines += ["| " + " | ".join(row.cells()) + " |" for row in sorted(rows, key=order)]
    return "\n".join(lines)


def _note(row: Row, verdicts: list[Verdict]) -> None:
    row.labels = len(verdicts)
    row.scores.append(sum(v.agrees for v in verdicts))
    row.missed += [v.label.id for v in verdicts if not v.agrees and v.label.id not in row.missed]
    row.close += len(close_calls(verdicts))
    row.seconds += [v.seconds for v in verdicts if v.seconds]


def run_glm(row: Row, runs: int, budget: int | None) -> None:
    client = ChatClient.from_env()
    if budget is not None:
        client.budget = budget
    print(f"model: {client.model}  recording: {client.recording}")
    try:
        for run in range(1, runs + 1):
            verdicts = asyncio.run(check(load_labels(), as_complete(client)))
            print(f"run {run}/{runs}: {report(verdicts)}")
            _note(row, verdicts)
    finally:
        row.calls, row.cost, row.tokens = client.calls, client.cost, client.used
        row.hosts = dict(client.providers)
        print("usage:", json.dumps(client.usage_report()))


def run_decisions(row: Row, runs: int, budget: int | None) -> None:
    client = DecisionClient.from_env(row.judge)
    if budget is not None:
        client.budget = budget
    print(f"judge: {row.judge}  recording: {client.recording}")
    try:
        for run in range(1, runs + 1):
            verdicts = asyncio.run(check_decisions(load_labels(), client))
            print(f"run {run}/{runs}: {report(verdicts)}")
            print("\n".join(close_calls(verdicts)) or "  no close calls")
            _note(row, verdicts)
        if row.seconds:
            ordered = sorted(row.seconds)
            print(f"latency: median {ordered[len(ordered) // 2]:.3f}s, max {ordered[-1]:.3f}s")
    finally:
        row.calls, row.cost, row.tokens = client.calls, client.cost, client.used
        row.hosts = dict(client.providers)
        print("usage:", json.dumps(client.usage_report()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=1, help="check every label this many times")
    parser.add_argument(
        "--judge",
        default=DEFAULT_JUDGE,
        help="glm, a decision model id, or several, comma-separated",
    )
    args = parser.parse_args(argv)
    judges = [j.strip() for j in args.judge.split(",") if j.strip()]
    total = _budget(os.environ.get("LLM_TOKEN_BUDGET") or "")

    # One judge: any error stops the run, as before. Several: an error is a table cell,
    # so one unreachable model doesn't throw away the rest of a paid screen.
    single = len(judges) == 1
    rows: list[Row] = []
    spent = 0
    for name in judges:
        row = Row(name)
        rows.append(row)
        left = None if total is None else max(total - spent, 0)
        try:
            (run_glm if name == "glm" else run_decisions)(row, args.runs, left)
        except BudgetExceededError as error:
            row.error = "budget spent"
            print(f"stopping: {error}")
            break
        except LLMError as error:
            if single:
                raise
            row.error = str(error)[:120].replace("|", "/")
            print(f"{name}: {row.error}")
        finally:
            spent += row.tokens
    if single:
        return 0 if rows[0].passed else 1

    summary = table(rows)
    print("\n" + summary)
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with Path(step_summary).open("a", encoding="utf-8") as out:
            out.write(f"## Judge comparison ({args.runs} run(s) per judge)\n\n{summary}\n")
    return 0 if any(not r.error for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
