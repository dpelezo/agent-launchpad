"""The `agent-launchpad` command. `create`, `add`, `update` and `eval draft` arrive in M3."""

from __future__ import annotations

import argparse

from agent_launchpad import __version__
from agent_launchpad.generate import TemplateError, load_recipes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="agent-launchpad",
        description="Generate a tested agent project with the recipes you choose.",
    )
    parser.add_argument("--version", action="version", version=f"agent-launchpad {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    commands.add_parser("recipes", help="list the recipes and what each requires")
    args = parser.parse_args(argv)
    if args.command == "recipes":
        try:
            recipes = load_recipes()
        except TemplateError as error:
            print(f"error: {error}")
            return 2
        for recipe in recipes.values():
            needs = f" (requires {', '.join(recipe.requires)})" if recipe.requires else ""
            print(f"{recipe.name}{needs}: {recipe.description}")
        return 0
    parser.print_help()
    return 0
