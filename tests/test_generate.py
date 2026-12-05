"""Tests for the generator. Standard library only: `python -m unittest discover tests`."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agent_launchpad import generate

ALL_FIVE = {"postgres", "tracing", "guards", "approvals", "demo"}


class FilterBlocks(unittest.TestCase):
    def test_keeps_a_chosen_block_and_its_markers(self) -> None:
        text = "a\n# >>> recipe: guards\nb\n# <<< recipe: guards\nc\n"
        self.assertEqual(generate.filter_blocks(text, {"guards"}), text)

    def test_drops_an_unchosen_block_with_its_markers(self) -> None:
        text = "a\n# >>> recipe: guards\nb\n# <<< recipe: guards\nc\n"
        self.assertEqual(generate.filter_blocks(text, set()), "a\nc\n")

    def test_markdown_markers(self) -> None:
        text = "x\n<!-- >>> recipe: demo -->\ny\n<!-- <<< recipe: demo -->\n"
        self.assertEqual(generate.filter_blocks(text, set()), "x\n")

    def test_a_combined_block_needs_every_recipe(self) -> None:
        text = "# >>> recipe: guards+postgres\nz\n# <<< recipe: guards+postgres\n"
        self.assertEqual(generate.filter_blocks(text, {"guards"}), "")
        self.assertEqual(generate.filter_blocks(text, {"guards", "postgres"}), text)

    def test_indented_markers(self) -> None:
        text = '    # >>> recipe: postgres\n    "psycopg",\n    # <<< recipe: postgres\n'
        self.assertEqual(generate.filter_blocks(text, set()), "")

    def test_blank_lines_left_by_a_dropped_block_are_tidied(self) -> None:
        text = (
            "x = 1\n\n\n# >>> recipe: a\ny = 2\n# <<< recipe: a\n\n\n"
            "z = 3\n\n\n# >>> recipe: b\n# <<< recipe: b\n"
        )
        self.assertEqual(generate.filter_blocks(text, set(), "f.py"), "x = 1\n\n\nz = 3\n")

    def test_bad_markers_are_errors(self) -> None:
        nested = "# >>> recipe: a\n# >>> recipe: b\n# <<< recipe: b\n# <<< recipe: a\n"
        with self.assertRaisesRegex(generate.TemplateError, "can't nest"):
            generate.filter_blocks(nested, set())
        with self.assertRaisesRegex(generate.TemplateError, "never closed"):
            generate.filter_blocks("# >>> recipe: a\n", set())
        with self.assertRaisesRegex(generate.TemplateError, "not open"):
            generate.filter_blocks("# >>> recipe: a\n# <<< recipe: b\n", set())


class Recipes(unittest.TestCase):
    def test_the_five_recipes_load(self) -> None:
        self.assertEqual(set(generate.load_recipes()), ALL_FIVE)

    def test_a_requirement_must_be_chosen_too(self) -> None:
        recipes = generate.load_recipes()
        with self.assertRaisesRegex(generate.TemplateError, "approvals requires postgres"):
            generate.resolve({"approvals"}, recipes)
        with self.assertRaisesRegex(generate.TemplateError, "unknown recipe"):
            generate.resolve({"nope"}, recipes)

    def test_combinations_are_every_valid_set_but_the_full_one(self) -> None:
        combos = [set(c) for c in generate.combinations(generate.load_recipes())]
        self.assertEqual(len(combos), 23)  # 2**5 sets, less 8 with approvals alone, less all
        self.assertIn(set(), combos)
        self.assertNotIn(ALL_FIVE, combos)
        self.assertFalse(any("approvals" in c and "postgres" not in c for c in combos))

    def test_a_with_file_needs_both_recipes(self) -> None:
        recipes = generate.load_recipes()
        files = generate.tracked_files()
        guards_only = generate.plan({"guards"}, recipes, files)
        both = generate.plan({"guards", "postgres"}, recipes, files)
        self.assertIn("app/guards.py", guards_only)
        self.assertNotIn("tests/test_guards_postgres.py", guards_only)
        self.assertIn("tests/test_guards_postgres.py", both)


class Names(unittest.TestCase):
    def test_the_name_is_in_each_name_file_exactly_once(self) -> None:
        files = generate.render(set())
        for path in generate.NAME_FILES:
            self.assertEqual(files[path].count(b'"launchpad-example"'), 1, path)

    def test_a_name_replaces_it_in_those_files_only(self) -> None:
        default, named = generate.render(set()), generate.render(set(), name="shop")
        changed = {p for p in default if default[p] != named[p]}
        self.assertEqual(changed, set(generate.NAME_FILES))
        for path in generate.NAME_FILES:
            self.assertIn(b'"shop"', named[path])

    def test_project_names(self) -> None:
        self.assertEqual(generate.project_name("My Agent"), "my-agent")
        self.assertEqual(generate.project_name("  shop_bot.v2 "), "shop-bot-v2")
        for bad in ("", "!!!", "---"):
            with self.assertRaises(generate.TemplateError):
                generate.project_name(bad)


class Generate(unittest.TestCase):
    def test_every_recipe_reproduces_the_example(self) -> None:
        self.assertEqual(generate.golden(), [])

    def test_core_only_has_no_recipe_file_or_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "core"
            generate.generate(set(), out, lock=False)
            for name in ("app/db.py", "app/guards.py", "app/tracing.py", "app/demo.py"):
                self.assertFalse((out / name).exists(), name)
            recipes_py = (out / "app/recipes.py").read_text()
            self.assertNotIn("RECIPES.append", recipes_py)
            self.assertNotIn("psycopg", (out / "pyproject.toml").read_text())
            self.assertNotIn("DAILY_CAP_USD", (out / ".env.example").read_text())

    def test_every_project_has_its_own_ignore_rules_ci_rules_and_license(self) -> None:
        sets: list[set[str]] = [set(), set(generate.load_recipes())]
        for chosen in sets:
            files = generate.render(chosen)
            ignored = files[".gitignore"].decode().splitlines()
            self.assertIn(".env", ignored)
            self.assertIn("!.env.example", ignored)
            self.assertIn(".venv/", ignored)
            for name in (".github/workflows/ci.yml", "AGENTS.md", "LICENSE"):
                self.assertIn(name, files)
            ci = files[".github/workflows/ci.yml"].decode()
            self.assertEqual("integration:" in ci, "postgres" in chosen)

    def test_the_output_folder_must_be_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "x").write_text("x")
            with self.assertRaisesRegex(generate.TemplateError, "isn't empty"):
                generate.generate(set(), Path(tmp), lock=False)


if __name__ == "__main__":
    unittest.main()
