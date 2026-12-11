"""The before/after gate for reviewed knowledge (ADR 0009, #131): does the release help?

The same agent answers the same cases twice, and only what `search_knowledge` searches
differs:

- **raw**: chunks of the locked source texts, about RAW_CHUNK characters each, the way
  plain retrieval over your docs would see them;
- **release**: the current reviewed release in `knowledge/`.

Both arms use the same model, retriever, prompt and scorer. Each is scored like any eval
run (pass^N over `--runs`), and the two are compared case by case with the same paired
test as `evals.compare`: a case that passed in both arms says nothing about which is
better. Every score comes with its 95% interval.

Score knowledge cases by the facts the reply must state (`expected.facts`), not by block
ids: the raw arm can't cite a block, so a block id in `expected.citations` would fail it by
construction. Either arm may cite what its own search returned.

    LLM_TOKEN_BUDGET=200000 uv run python -m evals.knowledge_gate --split tuning --runs 3

Paid: two arms x cases x runs agent calls. Writes `.eval-runs/knowledge-raw.json` and
`.eval-runs/knowledge-release.json`, which `evals.compare` also reads.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from app.agent import ChatModel, StoreAgent
from app.knowledge import Fact, FileSource, KnowledgeRecipe, Release, ReleaseSource
from app.llm import ChatClient
from app.runtime import Runtime
from app.store import load_store as load_app_store
from evals.compare import compare
from evals.run import LiveAgent, evaluate_runs, every_run, flaky, known_citations, report_runs
from evals.schema import SPLITS, Case, load_cases, load_store
from evals.stats import wilson
from knowledge import sources

RAW_CHUNK = 600  # characters: a common chunk size for plain retrieval
ARMS = ("raw", "release")


class RawSource:
    """The locked source texts, cut into chunks, served as if they were a release."""

    def __init__(self, root: Path = sources.ROOT, size: int = RAW_CHUNK) -> None:
        self.root = root
        self.size = size

    async def load(self) -> Release | None:
        return await asyncio.to_thread(self._load)

    def _load(self) -> Release | None:
        facts = [
            Fact(id=p.id, statement=p.text, cite=p.id, topics=())
            for source in sources.load(self.root / "sources.toml")
            for p in sources.split(source.id, sources.text_of(source.id, self.root), self.size)
        ]
        return Release("raw", "", tuple(facts)) if facts else None


class GateError(Exception):
    """An arm that has nothing to search, so the gate would measure nothing."""


async def arm_agent(
    arm: str, client: ChatModel, source: ReleaseSource
) -> tuple[LiveAgent, set[str]]:
    """The live agent for one arm, and the ids it may cite."""
    recipe = KnowledgeRecipe(source)
    await recipe.warm_up(Runtime())
    if recipe.release is None or not recipe.release.facts:
        where = (
            "list sources in knowledge/sources.toml and fetch them"
            if arm == "raw"
            else ("approve a topic so knowledge/releases.jsonl has a release")
        )
        raise GateError(f"the {arm} arm has nothing to search: {where}")
    agent = StoreAgent(client, load_app_store(), tools=recipe.tools())
    ids = {f.id for f in recipe.release.facts}
    return LiveAgent(agent), known_citations(load_store()) | ids


def payload(arm: str, split: str, runs: int, tokens: int, all_runs: list[Any]) -> dict[str, Any]:
    """The same shape as `evals.run --out`, so `evals.compare` reads it."""
    combined = every_run(all_runs)
    passed = sum(s.passed for s in combined)
    return {
        "agent": f"live+knowledge:{arm}",
        "split": split,
        "runs": runs,
        "judge": None,
        "tokens": tokens,
        "passed": passed,
        "total": len(combined),
        "interval_95": list(wilson(passed, len(combined))),
        "passed_per_run": [sum(s.passed for s in run) for run in all_runs],
        "flaky": flaky(all_runs),
        "scores": [asdict(s) for s in combined],
    }


async def gate(
    cases: list[Case],
    runs: int,
    client: ChatModel,
    split: str,
    arms: dict[str, ReleaseSource],
) -> dict[str, dict[str, Any]]:
    """Run every arm over the same cases, one after the other, with the same client."""
    results: dict[str, dict[str, Any]] = {}
    built = {arm: await arm_agent(arm, client, source) for arm, source in arms.items()}
    for arm, (agent, citations) in built.items():
        before = client.used
        all_runs, _ = await evaluate_runs(agent, cases, citations, runs)
        results[arm] = payload(arm, split, runs, client.used - before, all_runs)
        print(f"knowledge: {arm}  split: {split}  runs: {runs}  tokens: {client.used - before:,}")
        print(report_runs(cases, all_runs))
    return results


def main(
    argv: list[str] | None = None,
    client: ChatModel | None = None,
    arms: dict[str, ReleaseSource] | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.knowledge_gate", description=__doc__)
    parser.add_argument("--split", default="tuning", choices=[*SPLITS, "all"])
    parser.add_argument("--runs", type=int, default=3, help="run every case this many times")
    parser.add_argument("--out", type=Path, default=Path(".eval-runs"))
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    chosen = arms or {"raw": RawSource(), "release": FileSource()}
    model: ChatModel = client or ChatClient.from_env()
    try:
        results = asyncio.run(gate(load_cases(args.split), args.runs, model, args.split, chosen))
    except (GateError, sources.SourceError) as error:
        print(error)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    for arm, data in results.items():
        path = args.out / f"knowledge-{arm}.json"
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    text, same = compare(results["raw"], results["release"])
    print(text)
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
