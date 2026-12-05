"""Tests for the `agent-launchpad` command. Standard library only."""

from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agent_launchpad import cli


def run(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            code = cli.main(list(argv))
        except SystemExit as exit_:
            code = int(exit_.code or 0)
    return code, out.getvalue()


class Cli(unittest.TestCase):
    def test_recipes_lists_each_with_its_requirements(self) -> None:
        code, out = run("recipes")
        self.assertEqual(code, 0)
        self.assertIn("approvals (requires postgres):", out)
        self.assertEqual(len(out.splitlines()), 5)

    def test_version(self) -> None:
        code, out = run("--version")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("agent-launchpad "))

    def test_no_command_prints_help(self) -> None:
        code, out = run()
        self.assertEqual(code, 0)
        self.assertIn("recipes", out)


if __name__ == "__main__":
    unittest.main()
