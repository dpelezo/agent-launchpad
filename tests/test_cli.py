"""Tests for the `agent-launchpad` command. Standard library only."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agent_launchpad import cli, generate

ALL = {"postgres", "tracing", "guards", "approvals", "demo", "knowledge"}


def run(*argv: str, answers: list[str] | None = None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    replies: Iterator[str] = iter(answers or [])

    def ask(prompt: str) -> str:
        print(prompt, end="")
        return next(replies)

    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv), ask)
        except SystemExit as exit_:
            code = int(exit_.code or 0)
    return code, out.getvalue(), err.getvalue()


class Basics(unittest.TestCase):
    def test_recipes_lists_each_with_its_requirements(self) -> None:
        code, out, _ = run("recipes")
        self.assertEqual(code, 0)
        self.assertIn("approvals (requires postgres):", out)
        self.assertEqual(len(out.splitlines()), 6)

    def test_version(self) -> None:
        code, out, _ = run("--version")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("agent-launchpad "))

    def test_no_command_prints_help(self) -> None:
        code, out, _ = run()
        self.assertEqual(code, 0)
        self.assertIn("create", out)


class Create(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "my-agent"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def chosen(self) -> set[str]:
        recipes_py = (self.out / "app/recipes.py").read_text()
        return {name for name in ALL if f"# >>> recipe: {name}" in recipes_py}

    def test_recipes_flag(self) -> None:
        code, out, _ = run("create", str(self.out), "--recipes", "guards, demo", "--no-lock")
        self.assertEqual(code, 0)
        self.assertEqual(self.chosen(), {"guards", "demo"})
        self.assertIn("uv run uvicorn app.main:app", out)

    def test_all_with_the_default_name_reproduces_the_example(self) -> None:
        code, out, _ = run("create", str(self.out), "--all", "--name", "launchpad-example")
        self.assertEqual(code, 0)
        for name in generate.tracked_files():
            self.assertEqual(
                (self.out / name).read_bytes(), (generate.EXAMPLE / name).read_bytes(), name
            )
        self.assertIn("docker compose up --build", out)

    def test_the_name_comes_from_the_folder(self) -> None:
        out = Path(self.tmp.name) / "My Support Agent"
        code, text, _ = run("create", str(out), "--core", "--no-lock")
        self.assertEqual(code, 0)
        self.assertIn('name = "my-support-agent"', (out / "pyproject.toml").read_text())
        self.assertIn('SERVICE = "my-support-agent"', (out / "app/telemetry.py").read_text())
        self.assertEqual(generate.name_of(out), "my-support-agent")
        self.assertIn("Created my-support-agent", text)

    def test_name_flag_and_a_bad_name(self) -> None:
        code, _, _ = run("create", str(self.out), "--core", "--no-lock", "--name", "Shop Bot")
        self.assertEqual(code, 0)
        self.assertEqual(generate.name_of(self.out), "shop-bot")
        other = Path(self.tmp.name) / "other"
        code, _, err = run("create", str(other), "--core", "--no-lock", "--name", "!!!")
        self.assertEqual(code, 2)
        self.assertIn("--name", err)
        self.assertFalse(other.exists())

    def test_core(self) -> None:
        code, _, _ = run("create", str(self.out), "--core", "--no-lock")
        self.assertEqual(code, 0)
        self.assertEqual(self.chosen(), set())

    def test_a_missing_requirement_is_an_error(self) -> None:
        code, _, err = run("create", str(self.out), "--recipes", "approvals", "--no-lock")
        self.assertEqual(code, 2)
        self.assertIn("approvals requires postgres", err)
        self.assertFalse(self.out.exists())

    def test_a_folder_with_files_is_refused(self) -> None:
        self.out.mkdir()
        (self.out / "keep.txt").write_text("mine")
        code, _, err = run("create", str(self.out), "--core", "--no-lock")
        self.assertEqual(code, 2)
        self.assertIn("isn't empty", err)
        self.assertEqual((self.out / "keep.txt").read_text(), "mine")

    def test_without_a_terminal_a_recipe_flag_is_needed(self) -> None:
        with mock.patch.object(sys.stdin, "isatty", return_value=False):
            code, _, err = run("create", str(self.out))
        self.assertEqual(code, 2)
        self.assertIn("--recipes", err)

    def test_questions_ask_about_postgres_before_approvals(self) -> None:
        # Order: postgres, approvals (its requirement first), then demo, guards, knowledge, tracing.
        with mock.patch.object(sys.stdin, "isatty", return_value=True):
            code, out, _ = run(
                "create", str(self.out), "--no-lock", answers=["y", "yes", "n", "", "n", "N"]
            )
        self.assertEqual(code, 0)
        self.assertEqual(self.chosen(), {"guards", "postgres", "approvals"})
        self.assertLess(out.index("Postgres:"), out.index("Approvals:"))

    def test_declining_postgres_skips_approvals(self) -> None:
        with mock.patch.object(sys.stdin, "isatty", return_value=True):
            code, out, _ = run(
                "create", str(self.out), "--no-lock", answers=["n", "y", "y", "n", "y"]
            )
        self.assertEqual(code, 0)
        self.assertIn("approvals: skipped, it requires postgres", out)
        self.assertEqual(self.chosen(), {"demo", "guards", "tracing"})

    def test_an_unclear_answer_is_asked_again(self) -> None:
        with mock.patch.object(sys.stdin, "isatty", return_value=True):
            code, out, _ = run(
                "create", str(self.out), "--no-lock", answers=["maybe", "n", "y", "n", "n", "n"]
            )
        self.assertEqual(code, 0)
        self.assertIn("Answer y or n.", out)
        self.assertEqual(self.chosen(), {"demo"})

    def test_without_uv_the_project_is_still_created(self) -> None:
        with mock.patch.object(cli.shutil, "which", return_value=None):
            code, out, _ = run("create", str(self.out), "--core")
        self.assertEqual(code, 0)
        self.assertIn("uv isn't on PATH", out)
        self.assertTrue((self.out / "app/main.py").exists())


class AddCommand(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name) / "p"
        generate.generate(set(), self.project, lock=False)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_lists_what_changed_and_the_env_reminder(self) -> None:
        code, out, _ = run("add", "guards", "--project", str(self.project), "--no-lock")
        self.assertEqual(code, 0)
        self.assertIn("added    app/guards.py", out)
        self.assertIn("updated  .env.example", out)
        self.assertIn("copy them into .env", out)

    def test_comma_and_space_separated_names(self) -> None:
        code, _, _ = run(
            "add", "postgres,guards", "demo", "--project", str(self.project), "--no-lock"
        )
        self.assertEqual(code, 0)
        recipes_py = (self.project / "app/recipes.py").read_text()
        for name in ("postgres", "guards", "demo"):
            self.assertIn(f"# >>> recipe: {name}", recipes_py)

    def test_an_unplaceable_block_is_printed_and_exits_1(self) -> None:
        recipes_py = self.project / "app/recipes.py"
        recipes_py.write_text("# rewritten by hand\n")
        code, out, _ = run("add", "guards", "--project", str(self.project), "--no-lock")
        self.assertEqual(code, 1)
        self.assertIn("--- app/recipes.py", out)
        self.assertIn("RECIPES.append(guards.RECIPE)", out)

    def test_the_default_project_is_called_this_folder_not_a_dot(self) -> None:
        with contextlib.chdir(self.project):
            code, out, _ = run("add", "guards", "--no-lock")
        self.assertEqual(code, 0)
        self.assertIn("Added guards to this folder.", out)
        self.assertNotIn("to ..", out)
        code, out, _ = run("add", "demo", "--project", str(self.project), "--no-lock")
        self.assertIn(f"Added demo to {self.project}.", out)

    def test_update_on_a_current_project_says_this_folder(self) -> None:
        with contextlib.chdir(self.project):
            code, out, _ = run("update")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"^This folder is already on template \S+\.$")

    def test_a_folder_that_isnt_a_project_is_named_too(self) -> None:
        with contextlib.chdir(self.tmp.name):
            code, _, err = run("add", "guards", "--no-lock")
        self.assertEqual(code, 2)
        self.assertIn("error: this folder has no app/recipes.py", err)

    def test_a_missing_requirement_exits_2(self) -> None:
        code, _, err = run("add", "approvals", "--project", str(self.project), "--no-lock")
        self.assertEqual(code, 2)
        self.assertIn("add approvals postgres", err)


class EvalCommand(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name) / "p"
        generate.generate(set(), self.project, lock=False)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_draft_prints_the_steps(self) -> None:
        code, out, _ = run("eval", "draft", "--project", str(self.project))
        self.assertEqual(code, 0)
        self.assertIn("agent-launchpad eval review", out)
        self.assertTrue((self.project / ".claude/skills/eval-draft/SKILL.md").is_file())

    def test_check_and_review_run_the_projects_module(self) -> None:
        for action in ("check", "review"):
            with mock.patch.object(cli.subprocess, "run") as ran:
                ran.return_value.returncode = 0
                code, _, _ = run("eval", action, "--project", str(self.project))
            self.assertEqual(code, 0)
            self.assertEqual(ran.call_args.args[0][-2:], ["evals.drafts", action])
            self.assertEqual(ran.call_args.kwargs["cwd"], self.project)

    def test_an_older_project_is_told_to_update(self) -> None:
        (self.project / "evals/drafts.py").unlink()
        code, _, err = run("eval", "draft", "--project", str(self.project))
        self.assertEqual(code, 2)
        self.assertIn("agent-launchpad update", err)


if __name__ == "__main__":
    unittest.main()
