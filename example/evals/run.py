"""Run an agent over the eval cases and report every miss.

    uv run python -m evals.run --agent baseline --split all
    uv run python -m evals.run --agent baseline --split heldout --out .eval-runs/baseline.json

    LLM_MODEL=... LLM_API_KEY=... uv run python -m evals.run --agent live --split tuning
    LLM_RECORDING=replay LLM_RECORDING_PATH=... uv run python -m evals.run --agent live

`baseline` is free. `live` is the real agent: paid when it calls the model, free when it
replays a recorded run (LLM_RECORDING=replay).
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import defaultdict
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from app.agent import StoreAgent
from app.llm import ChatClient
from app.store import load_store as load_app_store
from evals.baseline import BaselineAgent
from evals.schema import AgentResult, Case, CaseInput, load_cases, load_store
from evals.scorer import CaseScore, score
from evals.stats import rate, wilson


class Agent(Protocol):
    name: str

    async def answer(self, message: CaseInput) -> AgentResult: ...


class LiveAgent:
    """The real agent, adapted to the eval's shapes."""

    name = "live"

    def __init__(self, agent: StoreAgent) -> None:
        self._agent = agent

    async def answer(self, message: CaseInput) -> AgentResult:
        reply = await self._agent.answer(
            message.message, message.email, date.fromisoformat(message.today)
        )
        return AgentResult.model_validate(reply.model_dump(mode="json"))


def build_agent(name: str) -> Agent:
    if name == "live":
        return LiveAgent(StoreAgent(ChatClient.from_env(), load_app_store()))
    return BaselineAgent(load_store())


def known_citations(store: dict[str, Any]) -> set[str]:
    """Ids an agent may cite: every policy section and every order."""
    return {p["id"] for p in store["policy"]} | {o["id"] for o in store["orders"]}


async def evaluate(
    agent: Agent, cases: list[Case], citations: set[str]
) -> tuple[list[CaseScore], int]:
    """Score every case. Returns the scores and the tokens the agent spent."""
    scores: list[CaseScore] = []
    tokens = 0
    for case in cases:
        result = await agent.answer(case.input)
        tokens += result.tokens
        scores.append(score(case, result, citations))
    return scores, tokens


def report(cases: list[Case], scores: list[CaseScore]) -> str:
    by_route: dict[str, list[bool]] = defaultdict(list)
    for case, result in zip(cases, scores, strict=True):
        by_route[case.expected.route].append(result.passed)
    passed = sum(s.passed for s in scores)
    lines = [f"passed {rate(passed, len(scores))}", "", "by route:"]
    lines += [f"  {route:<20} {rate(sum(r), len(r))}" for route, r in sorted(by_route.items())]
    misses = [s for s in scores if not s.passed]
    if misses:
        lines += ["", "misses:"]
        for miss in misses:
            lines.append(f"  {miss.case_id}")
            lines += [f"    - {reason}" for reason in miss.failures]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", default="baseline", choices=["baseline", "live"])
    parser.add_argument("--split", default="all", choices=["tuning", "heldout", "all"])
    parser.add_argument("--out", type=Path, help="write per-case results as JSON")
    args = parser.parse_args(argv)

    cases = load_cases(args.split)
    agent = build_agent(args.agent)
    scores, tokens = asyncio.run(evaluate(agent, cases, known_citations(load_store())))
    print(f"agent: {agent.name}  split: {args.split}  tokens: {tokens:,}")
    print(report(cases, scores))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        passed = sum(s.passed for s in scores)
        payload = {
            "agent": agent.name,
            "split": args.split,
            "tokens": tokens,
            "passed": passed,
            "total": len(scores),
            "interval_95": list(wilson(passed, len(scores))),
            "scores": [asdict(s) for s in scores],
        }
        args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
