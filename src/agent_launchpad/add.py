"""Add recipes to a project that `create` made, keeping the user's own edits (ADR 0006).

The project's recipes are read from the markers in `app/recipes.py`. The template is rendered
twice, with the project's recipes and with the new ones too:

- a file only the new render has (a recipe's own file) is copied, never over a different file;
- in a shared file, each block only the new render has is inserted next to the line it follows
  in the template (or, failing that, the line it precedes). If neither line is found exactly
  once, the block isn't guessed into place: it's reported for the user to paste by hand.
"""

from __future__ import annotations

import re
import shutil
import stat
import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from agent_launchpad.generate import (
    CLOSE,
    EXAMPLE,
    OPEN,
    TemplateError,
    load_recipes,
    name_of,
    render,
)

RECIPES_FILE = "app/recipes.py"
RECIPE_MARKER = re.compile(r"^\s*#\s*>>> recipe: ([a-z0-9_-]+)\s*$", re.MULTILINE)


@dataclass
class Report:
    added: list[str] = field(default_factory=list[str])
    updated: list[str] = field(default_factory=list[str])
    kept: list[str] = field(default_factory=list[str])  # a recipe file already there, unchanged
    by_hand: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])

    @property
    def complete(self) -> bool:
        return not self.by_hand


def installed(project: Path) -> set[str]:
    """The recipes a project has, from the blocks in its `app/recipes.py`."""
    path = project / RECIPES_FILE
    if not path.is_file():
        raise TemplateError(
            f"{where(project)} has no {RECIPES_FILE}; was it made by agent-launchpad?"
        )
    return set(RECIPE_MARKER.findall(path.read_text(encoding="utf-8")))


def blocks(lines: list[str]) -> list[tuple[str, int, int]]:
    """Each marked block as (recipes, first line, last line), markers included."""
    found: list[tuple[str, int, int]] = []
    start: tuple[str, int] | None = None
    for index, line in enumerate(lines):
        if (opened := OPEN.match(line)) is not None:
            start = (str(opened.group(1)), index)
        elif CLOSE.match(line) is not None and start is not None:
            found.append((start[0], start[1], index))
            start = None
    return found


def _only(lines: list[str], wanted: str) -> int | None:
    """The index of the one line equal to `wanted`, or None if it's missing or repeated."""
    hits = [i for i, line in enumerate(lines) if line.rstrip() == wanted.rstrip()]
    return hits[0] if len(hits) == 1 else None


def merge_blocks(theirs: str, new: str, before: set[str], after: set[str]) -> tuple[str, list[str]]:
    """Insert into `theirs` each block of `new` that `after` enables and `before` didn't.

    Returns the merged text and the blocks that couldn't be placed.
    """
    mine = theirs.splitlines(keepends=True)
    template = new.splitlines(keepends=True)
    unplaced: list[str] = []
    for recipes, first, last in blocks(template):
        names = set(recipes.split("+"))
        if not names <= after or names <= before:
            continue  # not enabled, or the project has it already
        previous = next((i for i in range(first - 1, -1, -1) if template[i].strip()), None)
        following = next((i for i in range(last + 1, len(template)) if template[i].strip()), None)
        gap_before = template[(previous + 1 if previous is not None else 0) : first]
        gap_after = template[last + 1 : following if following is not None else len(template)]
        block = template[first : last + 1]
        if previous is None:
            at = 0
        elif (hit := _only(mine, template[previous])) is not None:
            at = hit + 1
        elif following is not None and (hit := _only(mine, template[following])) is not None:
            at = hit
            while at > 0 and not mine[at - 1].strip():
                at -= 1
        else:
            unplaced.append("".join(block))
            continue
        # The blank lines around the block are the template's, whatever the file had there.
        end = at
        while end < len(mine) and not mine[end].strip():
            end += 1
        mine[at:end] = [*gap_before, *block, *gap_after]
    return "".join(mine), unplaced


def where(project: Path) -> str:
    """How messages name a project folder: "this folder" for the default ".", not "."."""
    return "this folder" if project == Path() else str(project)


PACKAGE = re.compile(r"(?m)^(?=\[\[package\]\]\n)")


def seed_lock(mine: str, template: str) -> str:
    """Append the template's lock entries for packages `mine` lacks.

    `uv lock` treats locked versions as preferences, so the packages a recipe brings in get
    the versions the template was tested with, as `create` gives them, rather than whatever
    is newest that day. Entries nothing needs are dropped by the lock that follows.
    """
    have = {package["name"] for package in tomllib.loads(mine).get("package", [])}
    extra = [
        chunk.rstrip("\n") + "\n"
        for chunk in PACKAGE.split(template)[1:]
        if tomllib.loads(chunk)["package"][0]["name"] not in have
    ]
    if not extra:
        return mine
    return mine.rstrip("\n") + "\n\n" + "\n".join(extra)


def add(project: Path, wanted: set[str], *, lock: bool = True, source: Path = EXAMPLE) -> Report:
    recipes = load_recipes()
    unknown = wanted - set(recipes)
    if unknown:
        raise TemplateError(f"unknown recipe(s): {', '.join(sorted(unknown))}")
    before = installed(project)
    after = before | wanted
    missing = sorted({r for n in wanted for r in recipes[n].requires} - after)
    if missing:
        names = " ".join(sorted(wanted | set(missing)))
        raise TemplateError(f"needs {', '.join(missing)} too: `add {names}`")
    name = name_of(project)
    old, new = render(before, source, name), render(after, source, name)

    report = Report()
    clashes = [
        name
        for name in sorted(set(new) - set(old))
        if (project / name).exists() and (project / name).read_bytes() != new[name]
    ]
    if clashes:
        raise TemplateError(
            "these files exist and differ from the recipe's; move them first: " + ", ".join(clashes)
        )
    for name in sorted(set(new) - set(old)):
        target = project / name
        if target.exists():
            report.kept.append(name)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(new[name])
        shutil.copymode(source / name, target)
        report.added.append(name)
    for name in sorted(set(new) & set(old)):
        if new[name] == old[name]:
            continue
        target = project / name
        if not target.exists():
            report.by_hand.append((name, new[name].decode("utf-8")))
            continue
        merged, unplaced = merge_blocks(
            target.read_text(encoding="utf-8"), new[name].decode("utf-8"), before, after
        )
        if merged != target.read_text(encoding="utf-8"):
            mode = stat.S_IMODE(target.stat().st_mode)
            target.write_text(merged, encoding="utf-8", newline="")
            target.chmod(mode)
            report.updated.append(name)
        report.by_hand += [(name, block) for block in unplaced]
    if lock and report.complete and shutil.which("uv") is not None:
        lockfile = project / "uv.lock"
        if lockfile.exists() and "uv.lock" in new:
            seeded = seed_lock(lockfile.read_text(encoding="utf-8"), new["uv.lock"].decode("utf-8"))
            lockfile.write_text(seeded, encoding="utf-8", newline="")
        subprocess.run(["uv", "lock", "--quiet"], cwd=project, check=True)
    return report
