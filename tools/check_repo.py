"""Repository rules that CI enforces, so they don't depend on anyone remembering them.

Standard library only. Run from the repository root:

    python tools/check_repo.py                        # the CHANGELOG checks
    python tools/check_repo.py --base origin/main     # + this branch's changes against main

1. **CHANGELOG.** Every `## x.y.z (date)` heading appears once, newest first, and the
   newest released version is the one in `pyproject.toml` (an `## Unreleased` section may
   sit above it). A duplicate heading once shipped because a branch was cut from a
   release branch instead of main.
2. **Eval ground truth changes alone** (AGENTS.md, "Keep the eval honest"). A change to the
   example's eval cases, judge labels, store data or scorer may not share a branch with a
   change to the agent's code: the eval is the fixed target and the code is what moves.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

GROUND_TRUTH = (
    "example/evals/cases/*",
    "example/evals/judge_labels.jsonl",
    "example/evals/scorer.py",
    "example/data/store.json",
)
AGENT_CODE = ("example/app/*",)

_HEADING = re.compile(r"^## (\d+)\.(\d+)\.(\d+)\b", re.M)


def changelog_problems(text: str, version: str) -> list[str]:
    """What's wrong with the CHANGELOG, as sentences; empty when it's fine."""
    found = [tuple(int(n) for n in m.groups()) for m in _HEADING.finditer(text)]
    names = [".".join(map(str, v)) for v in found]
    counts = {n: names.count(n) for n in names}
    problems = [f"`## {n}` appears {c} times" for n, c in sorted(counts.items()) if c > 1]
    if found != sorted(found, reverse=True):
        problems.append("version headings aren't newest first: " + ", ".join(names))
    if names and names[0] != version:
        problems.append(f"the newest heading is {names[0]} but pyproject.toml says {version}")
    return problems


def matches(path: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch(path, p) for p in patterns)


def scope_problems(changed: list[str]) -> list[str]:
    """Eval ground truth and agent code changed on the same branch."""
    truth = sorted(p for p in changed if matches(p, GROUND_TRUTH))
    code = sorted(p for p in changed if matches(p, AGENT_CODE))
    if truth and code:
        return [
            "eval ground truth and agent code change together; split them into two pull "
            f"requests. Ground truth: {', '.join(truth)}. Code: {', '.join(code)}."
        ]
    return []


def changed_files(base: str) -> list[str]:
    out = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [line for line in out.splitlines() if line]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="compare this branch's changes with BASE, e.g. origin/main")
    args = parser.parse_args(argv)
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = str(project["version"])
    problems = changelog_problems((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), version)
    if args.base:
        problems += scope_problems(changed_files(args.base))
    for problem in problems:
        print(f"check_repo: {problem}")
    if not problems:
        print("check_repo: OK")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
