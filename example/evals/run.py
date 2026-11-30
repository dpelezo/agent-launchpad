"""Run an agent over the eval cases and report every miss.

    uv run python -m evals.run --agent baseline --split all
    uv run python -m evals.run --agent baseline --split heldout --out .eval-runs/baseline.json

Only the baseline exists today. The live agent and replayed recordings join with #3.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Any, Protocol

from evals.baseline import BaselineAgent
from evals.schema import AgentResult, Case, CaseInput, load_cases, load_store
from evals.scorer import CaseScore, score


class Agent(Protocol):
    name: str

    async def answer(self, message: CaseInput) -> AgentResult: ...


def known_citations(store: dict[str, Any]) -> set[str]:
    """Ids an agent may cite: every policy section and every order."""
    return {p["id"] for p in store["policy"]} | {o["id"] for o in store["orders"]}


async def evaluate(agent: Agent, cases: list[Case], citations: set[str]) -> list[CaseScore]:
    return [score(case, await agent.answer(case.input), citations) for case in cases]


def report(cases: list[Case], scores: list[CaseScore]) -> str:
    by_route: dict[str, list[bool]] = defaultdict(list)
    for case, result in zip(cases, scores, strict=True):
        by_route[case.expected.route].append(result.passed)
    passed = sum(s.passed for s in scores)
    lines = [f"passed {passed}/{len(scores)} ({passed / len(scores):.1%})", "", "by route:"]
    lines += [f"  {route:<20} {sum(r)}/{len(r)}" for route, r in sorted(by_route.items())]
    misses = [s for s in scores if not s.passed]
    if misses:
        lines += ["", "misses:"]
        for miss in misses:
            lines.append(f"  {miss.case_id}")
            lines += [f"    - {reason}" for reason in miss.failures]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", default="baseline", choices=["baseline"])
    parser.add_argument("--split", default="all", choices=["tuning", "heldout", "all"])
    parser.add_argument("--out", type=Path, help="write per-case results as JSON")
    args = parser.parse_args(argv)

    cases = load_cases(args.split)
    agent: Agent = BaselineAgent(load_store())  # the only agent until #3
    scores = asyncio.run(evaluate(agent, cases, known_citations(load_store())))
    print(f"agent: {agent.name}  split: {args.split}")
    print(report(cases, scores))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        payload = {"agent": agent.name, "split": args.split, "scores": [asdict(s) for s in scores]}
        args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
