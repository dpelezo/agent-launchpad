"""Check a wheel ships exactly the files git tracks: `python tools/check_wheel.py dist/*.whl`.

Normal inclusion honours .gitignore, but a stray untracked file (a local .env.local, a scratch
script) would still ship. This compares the wheel's bundled files with `git ls-files`.
"""

import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLES = {
    "agent_launchpad/_template/example/": "example",
    "agent_launchpad/_template/recipes/": "template/recipes",
}


def tracked(folder: str) -> set[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--", folder], cwd=ROOT, capture_output=True, check=True
    ).stdout.decode()
    return {name.removeprefix(folder + "/") for name in out.split("\0") if name}


def check(wheel: Path) -> list[str]:
    names = set(zipfile.ZipFile(wheel).namelist())
    problems: list[str] = []
    for prefix, folder in BUNDLES.items():
        shipped = {n.removeprefix(prefix) for n in names if n.startswith(prefix)}
        expected = tracked(folder)
        problems += [f"missing from wheel: {folder}/{n}" for n in sorted(expected - shipped)]
        problems += [f"untracked in wheel: {folder}/{n}" for n in sorted(shipped - expected)]
    package = {n for n in names if n.startswith("agent_launchpad/") and "/_template/" not in n}
    source = {"agent_launchpad/" + n for n in tracked("src/agent_launchpad")}
    problems += [f"untracked in wheel: {n}" for n in sorted(package - source)]
    problems += [f"missing from wheel: {n}" for n in sorted(source - package)]
    return problems


if __name__ == "__main__":
    problems = [p for wheel in sys.argv[1:] for p in check(Path(wheel))]
    for problem in problems:
        print(problem)
    print("wheel: OK" if not problems else f"wheel: {len(problems)} problem(s)")
    sys.exit(1 if problems else 0)
