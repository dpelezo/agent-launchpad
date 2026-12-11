"""The `agent-launchpad` command: `recipes`, `create`, `add`, `update` and `eval`."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from agent_launchpad import __version__
from agent_launchpad.add import add, where
from agent_launchpad.generate import (
    DEFAULT_NAME,
    Recipe,
    TemplateError,
    generate,
    load_recipes,
    project_name,
    resolve,
)
from agent_launchpad.update import apply, plan

Ask = Callable[[str], str]


def _ordered(recipes: dict[str, Recipe]) -> list[Recipe]:
    """Recipes with each one's requirements first, so a question is never asked too early."""
    done: list[Recipe] = []

    def visit(recipe: Recipe) -> None:
        if recipe in done:
            return
        for name in recipe.requires:
            visit(recipes[name])
        done.append(recipe)

    for recipe in recipes.values():
        visit(recipe)
    return done


def choose(recipes: dict[str, Recipe], ask: Ask = input) -> set[str]:
    """Ask yes or no for each recipe, skipping one whose requirement was declined."""
    chosen: set[str] = set()
    print("Choose recipes. Enter keeps the default (Y). The core agent is always included.")
    for recipe in _ordered(recipes):
        missing = [r for r in recipe.requires if r not in chosen]
        if missing:
            print(f"  {recipe.name}: skipped, it requires {', '.join(missing)}")
            continue
        while True:
            answer = ask(f"  {recipe.description} [Y/n] ").strip().lower()
            if answer in ("", "y", "yes", "n", "no"):
                break
            print("    Answer y or n.")
        if answer in ("", "y", "yes"):
            chosen.add(recipe.name)
    return chosen


def next_steps(out: Path, chosen: set[str]) -> list[str]:
    steps = [f"cd {out}", "cp .env.example .env    # then fill in the values it lists"]
    if "postgres" in chosen:
        steps.append("docker compose up --build    # the API and Postgres")
    else:
        steps.append("uv run uvicorn app.main:app --reload")
    steps.append("uv run pytest -m unit    # the tests, no model or network needed")
    return steps


def create(args: argparse.Namespace, ask: Ask = input) -> int:
    recipes = load_recipes()
    out: Path = args.directory
    name = project_name(args.name or out.resolve().name)
    if out.exists() and any(out.iterdir()):
        raise TemplateError(f"{out} already exists and isn't empty")
    chosen: set[str]
    if args.all:
        chosen = set(recipes)
    elif args.core:
        chosen = set()
    elif args.recipes is not None:
        chosen = {name.strip() for name in args.recipes.split(",") if name.strip()}
    elif sys.stdin.isatty():
        chosen = choose(recipes, ask)
    else:
        raise TemplateError("not a terminal: pass --recipes NAME,NAME, --all or --core")
    resolve(chosen, recipes)

    lock = not args.no_lock and (chosen != set(recipes) or name != DEFAULT_NAME)
    if lock and shutil.which("uv") is None:
        print("warning: uv isn't on PATH, so uv.lock is example/'s; run `uv lock` in the project")
        lock = False
    try:
        generate(chosen, out, lock=lock, name=name)
    except subprocess.CalledProcessError:
        print(f"warning: `uv lock` failed; the project is in {out}, run `uv lock` there")

    print(f"\nCreated {name} in {out} with: {', '.join(sorted(chosen)) or 'the core agent only'}\n")
    for step in next_steps(out, chosen):
        print(f"  {step}")
    return 0


def add_command(args: argparse.Namespace) -> int:
    project: Path = args.project
    wanted = {name.strip() for name in args.recipes for name in name.split(",") if name.strip()}
    report = add(project, wanted, lock=not args.no_lock)
    for name in report.added:
        print(f"  added    {name}")
    for name in report.updated:
        print(f"  updated  {name}")
    for name in report.kept:
        print(f"  kept     {name} (already the recipe's)")
    if not report.complete:
        print("\nThese blocks couldn't be placed: their neighbouring lines were edited or moved.")
        print("Paste each into its file by hand, then run `uv lock`:\n")
        for name, block in report.by_hand:
            print(f"--- {name}\n{block}")
        return 1
    print(f"\nAdded {', '.join(sorted(wanted))} to {where(project)}.")
    if ".env.example" in report.updated:
        print("  .env.example has new settings: copy them into .env")
    print("  uv sync && uv run pytest -m unit")
    return 0


def update_command(args: argparse.Namespace) -> int:
    project: Path = args.project
    changes = plan(project, from_version=args.from_version)
    if changes.base_version == changes.new_version:
        folder = where(project)
        print(f"{folder[0].upper()}{folder[1:]} is already on template {changes.new_version}.")
        return 0
    print(f"Template {changes.base_version} -> {changes.new_version}:")
    for name in changes.written:
        print(f"  update    {name}")
    for name in changes.deleted:
        print(f"  delete    {name}")
    for name in changes.conflicted:
        print(f"  conflict  {name}")
    for name, why in changes.kept:
        print(f"  kept      {name} ({why})")
    if not (changes.written or changes.deleted or changes.conflicted or changes.kept):
        print("  nothing in your files to change")
    if args.check:
        print("\n--check: nothing written.")
        return 0 if changes.clean else 1
    apply(project, changes, lock=not args.no_lock)
    if changes.clean:
        print("\nDone. Review with `git diff`, then: uv sync && uv run pytest -m unit")
        return 0
    print("\nResolve the <<<<<<< markers and the kept files above, then run `uv lock`.")
    return 1


DRAFTS_MODULE = "evals/drafts.py"
DRAFT_STEPS = """Drafting eval cases: your coding agent drafts, you decide (evals/DRAFTING.md).

  1. Start your coding agent here and ask it to draft eval cases.
     Claude Code uses .claude/skills/eval-draft; point other agents at evals/DRAFTING.md.
  2. Give it real failures or tickets, or answer its questions about the agent's job.
  3. agent-launchpad eval check     the mechanical checks, free
  4. agent-launchpad eval review    approve, edit or skip each draft
"""


def eval_command(args: argparse.Namespace) -> int:
    project: Path = args.project
    if not (project / DRAFTS_MODULE).is_file():
        raise TemplateError(
            f"{where(project)} has no {DRAFTS_MODULE}; run `agent-launchpad update` first"
        )
    if args.action == "draft":
        print(DRAFT_STEPS)
        return 0
    if shutil.which("uv") is None:
        raise TemplateError("eval check and eval review run the project's code with uv")
    command = ["uv", "run", "python", "-m", "evals.drafts", args.action]
    return subprocess.run(command, cwd=project).returncode


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="agent-launchpad",
        description="Generate a tested agent project with the recipes you choose.",
    )
    root.add_argument("--version", action="version", version=f"agent-launchpad {__version__}")
    commands = root.add_subparsers(dest="command", metavar="COMMAND")
    commands.add_parser("recipes", help="list the recipes and what each requires")
    new = commands.add_parser(
        "create",
        help="create a new agent project",
        description="Create a new agent project. With no recipe flag, asks about each recipe.",
    )
    new.add_argument("directory", type=Path, help="a new or empty folder")
    which = new.add_mutually_exclusive_group()
    which.add_argument("--recipes", metavar="NAME,NAME", help="the recipes to include")
    which.add_argument("--all", action="store_true", help="every recipe (the example project)")
    which.add_argument("--core", action="store_true", help="the core agent with no recipe")
    new.add_argument("--name", help="the project's name (default: from the folder's name)")
    new.add_argument("--no-lock", action="store_true", help="don't run `uv lock`")
    extend = commands.add_parser(
        "add",
        help="add recipes to a project made by create",
        description="Add recipes to a project made by create, keeping your own edits.",
    )
    extend.add_argument("recipes", nargs="+", metavar="RECIPE", help="recipes to add")
    extend.add_argument(
        "--project", type=Path, default=Path(), help="the project folder (default: here)"
    )
    extend.add_argument("--no-lock", action="store_true", help="don't run `uv lock`")
    refresh = commands.add_parser(
        "update",
        help="merge this version's template changes into a project",
        description="Merge this version's template changes into a project, keeping your edits.",
    )
    refresh.add_argument(
        "--project", type=Path, default=Path(), help="the project folder (default: here)"
    )
    refresh.add_argument("--check", action="store_true", help="show the changes; write nothing")
    refresh.add_argument(
        "--from",
        dest="from_version",
        metavar="VERSION",
        help="the version the project was made with, if .agent-launchpad.toml is missing",
    )
    refresh.add_argument("--no-lock", action="store_true", help="don't run `uv lock`")
    evals = commands.add_parser(
        "eval",
        help="draft eval cases with your coding agent, then review them",
        description="Your coding agent drafts eval cases; you approve each one.",
    )
    evals.add_argument(
        "action",
        choices=["draft", "check", "review"],
        help="draft: how to start; check: the free checks; review: approve, edit or skip",
    )
    evals.add_argument(
        "--project", type=Path, default=Path(), help="the project folder (default: here)"
    )
    return root


def main(argv: list[str] | None = None, ask: Ask = input) -> int:
    root = parser()
    args = root.parse_args(argv)
    try:
        if args.command == "recipes":
            for recipe in load_recipes().values():
                needs = f" (requires {', '.join(recipe.requires)})" if recipe.requires else ""
                print(f"{recipe.name}{needs}: {recipe.description}")
            return 0
        if args.command == "create":
            return create(args, ask)
        if args.command == "add":
            return add_command(args)
        if args.command == "update":
            return update_command(args)
        if args.command == "eval":
            return eval_command(args)
    except TemplateError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    root.print_help()
    return 0
