"""Generate an agent project from `example/` and the recipes chosen (ADR 0002, ADR 0006).

`example/` is the project with every recipe. This script copies its core, the files of the
recipes chosen, and the marked blocks of shared files that belong to those recipes:

    python tools/generate.py --recipes postgres,guards --out ../my-agent
    python tools/generate.py --all --out /tmp/all      # the same as example/
    python tools/generate.py --golden                   # checks exactly that

The same module ships in the `agent-launchpad` package, where `create` wraps it.

Standard library only. When the recipes chosen differ from `example/`'s, `uv lock` runs in
the new project so its lock file matches its dependencies (skip with `--no-lock`).
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
BUNDLED = PACKAGE / "_template"
# Installed from a wheel, the template is package data; in the repo, it's example/ itself.
INSTALLED = BUNDLED.is_dir()
ROOT = BUNDLED if INSTALLED else PACKAGE.parents[1]
EXAMPLE = ROOT / "example"
RECIPES_DIR = BUNDLED / "recipes" if INSTALLED else ROOT / "template" / "recipes"

OPEN = re.compile(r"^\s*(?:#|<!--)\s*>>> recipe: ([a-z0-9_+-]+)\s*(?:-->)?\s*$")
CLOSE = re.compile(r"^\s*(?:#|<!--)\s*<<< recipe: ([a-z0-9_+-]+)\s*(?:-->)?\s*$")


DEFAULT_NAME = "launchpad-example"
# The project's name appears, quoted, exactly once in each of these files (a test checks it).
NAME_FILES = ("pyproject.toml", "app/telemetry.py", ".agent-launchpad.toml")
PROJECT_FILE = ".agent-launchpad.toml"
NAME_RULE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")


def project_name(text: str) -> str:
    """A valid project name from a folder name or what the user typed: "My Agent" -> my-agent."""
    name = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
    if not NAME_RULE.match(name):
        raise TemplateError(f"{text!r} doesn't make a project name; pass --name, e.g. my-agent")
    return name


def name_of(project: Path) -> str:
    """The name a generated project records; projects from 0.1.0 have none, so the default."""
    path = project / PROJECT_FILE
    if not path.is_file():
        return DEFAULT_NAME
    try:
        return str(tomllib.loads(path.read_text(encoding="utf-8")).get("name", DEFAULT_NAME))
    except tomllib.TOMLDecodeError as error:
        raise TemplateError(f"{PROJECT_FILE} isn't valid TOML: {error}") from error


class TemplateError(Exception):
    """The template or the choice of recipes is invalid."""


@dataclass(frozen=True)
class Recipe:
    name: str
    description: str
    requires: tuple[str, ...]
    files: tuple[str, ...]
    with_: dict[str, tuple[str, ...]] = field(default_factory=dict[str, tuple[str, ...]])


def load_recipes(directory: Path = RECIPES_DIR) -> dict[str, Recipe]:
    recipes: dict[str, Recipe] = {}
    for path in sorted(directory.glob("*.toml")):
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        recipes[path.stem] = Recipe(
            name=path.stem,
            description=data["description"],
            requires=tuple(data.get("requires", [])),
            files=tuple(data["files"]),
            with_={k: tuple(v) for k, v in data.get("with", {}).items()},
        )
    for recipe in recipes.values():
        for other in (*recipe.requires, *recipe.with_):
            if other not in recipes:
                raise TemplateError(f"{recipe.name}: unknown recipe {other!r}")
    return recipes


def resolve(chosen: set[str], recipes: dict[str, Recipe]) -> set[str]:
    """Check the choice: every name known and every requirement chosen too."""
    unknown = chosen - set(recipes)
    if unknown:
        raise TemplateError(f"unknown recipe(s): {', '.join(sorted(unknown))}")
    for name in sorted(chosen):
        missing = [r for r in recipes[name].requires if r not in chosen]
        if missing:
            raise TemplateError(f"{name} requires {', '.join(missing)}")
    return chosen


def combinations(recipes: dict[str, Recipe]) -> list[list[str]]:
    """Every valid set of recipes except all of them, which is example/ itself."""
    names = sorted(recipes)
    valid: list[list[str]] = []
    for size in range(len(names)):
        for combo in itertools.combinations(names, size):
            chosen = set(combo)
            if all(set(recipes[n].requires) <= chosen for n in chosen):
                valid.append(list(combo))
    return valid


def filter_blocks(text: str, chosen: set[str], where: str = "") -> str:
    """Keep each marked block only when all of its recipes are chosen; keep the markers."""
    out: list[str] = []
    open_block: str | None = None
    keep = True
    for number, line in enumerate(text.splitlines(keepends=True), start=1):
        opened, closed = OPEN.match(line), CLOSE.match(line)
        if opened:
            if open_block is not None:
                raise TemplateError(f"{where}:{number}: blocks can't nest")
            open_block = str(opened.group(1))
            keep = all(name in chosen for name in open_block.split("+"))
            if keep:
                out.append(line)
        elif closed:
            if closed.group(1) != open_block:
                raise TemplateError(f"{where}:{number}: closes {closed.group(1)!r}, not open")
            if keep:
                out.append(line)
            open_block, keep = None, True
        elif keep:
            out.append(line)
    if open_block is not None:
        raise TemplateError(f"{where}: block {open_block!r} is never closed")
    result = "".join(out)
    if result != text:
        result = tidy(result, python=where.endswith(".py"))
    return result


def tidy(text: str, *, python: bool) -> str:
    """Remove the blank lines a dropped block leaves: at the end, and runs too long for Python."""
    if python:
        text = re.sub(r"\n{4,}", "\n\n\n", text)
    stripped = text.rstrip("\n")
    return stripped + "\n" if stripped else ""


def tracked_files(source: Path = EXAMPLE) -> list[str]:
    """The example's files as git tracks them, so caches and secrets never travel.

    Installed, the wheel holds only those files already (CI checks it), so it lists them.
    """
    if INSTALLED and source == EXAMPLE:
        return sorted(p.relative_to(source).as_posix() for p in source.rglob("*") if p.is_file())
    result = subprocess.run(
        ["git", "ls-files", "-z", "--", "."],
        cwd=source,
        capture_output=True,
        check=True,
    )
    return sorted(name for name in result.stdout.decode().split("\0") if name)


def plan(chosen: set[str], recipes: dict[str, Recipe], files: list[str]) -> list[str]:
    """The example's files that belong in a project with these recipes."""
    owner: dict[str, str] = {}
    conditional: dict[str, tuple[str, str]] = {}
    for recipe in recipes.values():
        for name in recipe.files:
            owner[name] = recipe.name
        for other, names in recipe.with_.items():
            for name in names:
                conditional[name] = (recipe.name, other)
    for name in [*owner, *conditional]:
        if name not in files:
            raise TemplateError(f"a manifest lists {name}, which isn't in example/")
    keep: list[str] = []
    for name in files:
        if name in conditional:
            recipe, other = conditional[name]
            if recipe in chosen and other in chosen:
                keep.append(name)
        elif name not in owner or owner[name] in chosen:
            keep.append(name)
    return keep


def render(chosen: set[str], source: Path = EXAMPLE, name: str = DEFAULT_NAME) -> dict[str, bytes]:
    """The project's files for these recipes, by relative path, without writing them."""
    recipes = load_recipes()
    resolve(chosen, recipes)
    files: dict[str, bytes] = {}
    for path in plan(chosen, recipes, tracked_files(source)):
        raw = (source / path).read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            files[path] = raw
        else:
            files[path] = filter_blocks(text, chosen, path).encode("utf-8")
    if name != DEFAULT_NAME:
        for path in NAME_FILES:
            if path in files:
                quoted = files[path].decode("utf-8").replace(f'"{DEFAULT_NAME}"', f'"{name}"')
                files[path] = quoted.encode("utf-8")
    return files


def generate(
    chosen: set[str],
    out: Path,
    *,
    lock: bool = True,
    source: Path = EXAMPLE,
    name: str = DEFAULT_NAME,
) -> None:
    files = render(chosen, source, name)  # validates the choice before anything is written
    if out.exists() and any(out.iterdir()):
        raise TemplateError(f"{out} isn't empty")
    for name, content in files.items():
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        shutil.copymode(source / name, target)
    # example/'s lock fits only every recipe under the default name; anything else re-locks.
    if lock and (chosen != set(load_recipes()) or name != DEFAULT_NAME):
        subprocess.run(["uv", "lock", "--quiet"], cwd=out, check=True)


def golden() -> list[str]:
    """Generate with every recipe and list every way it differs from example/."""
    recipes = load_recipes()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "all"
        generate(set(recipes), out, lock=False)
        expected = tracked_files()
        produced = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
        problems = [f"missing: {n}" for n in sorted(set(expected) - set(produced))]
        problems += [f"extra: {n}" for n in sorted(set(produced) - set(expected))]
        problems += [
            f"differs: {n}"
            for n in sorted(set(expected) & set(produced))
            if (out / n).read_bytes() != (EXAMPLE / n).read_bytes()
        ]
        return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--recipes", default="", help="comma-separated recipe names")
    parser.add_argument("--all", action="store_true", help="every recipe (example/ itself)")
    parser.add_argument("--out", type=Path, help="an empty or new folder")
    parser.add_argument("--no-lock", action="store_true", help="don't run `uv lock`")
    parser.add_argument("--golden", action="store_true", help="check --all reproduces example/")
    parser.add_argument("--list", action="store_true", help="list the recipes and exit")
    parser.add_argument(
        "--combinations",
        action="store_true",
        help="print every valid set but the full one, as JSON for a CI matrix",
    )
    args = parser.parse_args(argv)
    try:
        recipes = load_recipes()
        if args.list:
            for recipe in recipes.values():
                needs = f" (requires {', '.join(recipe.requires)})" if recipe.requires else ""
                print(f"{recipe.name}{needs}: {recipe.description}")
            return 0
        if args.combinations:
            print(json.dumps([",".join(c) for c in combinations(recipes)]))
            return 0
        if args.golden:
            problems = golden()
            for problem in problems:
                print(problem)
            print("golden: OK" if not problems else f"golden: {len(problems)} difference(s)")
            return 1 if problems else 0
        if args.out is None:
            parser.error("--out is required")
        chosen = set(recipes) if args.all else {n for n in args.recipes.split(",") if n}
        generate(chosen, args.out, lock=not args.no_lock)
    except TemplateError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(f"generated {args.out} with: {', '.join(sorted(chosen)) or 'core only'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
