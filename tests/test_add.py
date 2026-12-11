"""Tests for `agent-launchpad add`. Standard library only."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agent_launchpad import add, generate


def snapshot(project: Path) -> dict[str, bytes]:
    return {
        p.relative_to(project).as_posix(): p.read_bytes()
        for p in project.rglob("*")
        if p.is_file() and p.name != "uv.lock"  # add re-locks; the lock is uv's to compare
    }


class Merge(unittest.TestCase):
    def test_a_block_goes_after_the_line_it_follows(self) -> None:
        new = "a\nb\n# >>> recipe: x\nX\n# <<< recipe: x\nc\n"
        merged, unplaced = add.merge_blocks("a\nb\nmine\nc\n", new, set(), {"x"})
        self.assertEqual(merged, "a\nb\n# >>> recipe: x\nX\n# <<< recipe: x\nmine\nc\n")
        self.assertEqual(unplaced, [])

    def test_falls_back_to_the_line_it_precedes(self) -> None:
        new = "a\n# >>> recipe: x\nX\n# <<< recipe: x\nc\n"
        merged, unplaced = add.merge_blocks("edited a\nc\n", new, set(), {"x"})
        self.assertEqual(merged, "edited a\n# >>> recipe: x\nX\n# <<< recipe: x\nc\n")
        self.assertEqual(unplaced, [])

    def test_an_ambiguous_place_is_left_to_the_user(self) -> None:
        new = "a\n# >>> recipe: x\nX\n# <<< recipe: x\nc\n"
        merged, unplaced = add.merge_blocks("b\nb\n", new, set(), {"x"})
        self.assertEqual(merged, "b\nb\n")
        self.assertEqual(unplaced, ["# >>> recipe: x\nX\n# <<< recipe: x\n"])

    def test_an_installed_recipes_blocks_are_left_alone(self) -> None:
        new = "a\n# >>> recipe: x\nX\n# <<< recipe: x\n"
        mine = "a\n# >>> recipe: x\nmy X\n# <<< recipe: x\n"
        self.assertEqual(add.merge_blocks(mine, new, {"x"}, {"x", "y"}), (mine, []))

    def test_every_block_of_a_recipe_is_inserted(self) -> None:
        new = "a\n# >>> recipe: x\n1\n# <<< recipe: x\nb\n# >>> recipe: x\n2\n# <<< recipe: x\n"
        merged, _ = add.merge_blocks("a\nb\n", new, set(), {"x"})
        self.assertEqual(merged, new)

    def test_a_combined_block_comes_when_its_last_recipe_does(self) -> None:
        new = "a\n# >>> recipe: x+y\nXY\n# <<< recipe: x+y\n"
        merged, _ = add.merge_blocks("a\n", new, {"x"}, {"x", "y"})
        self.assertIn("XY", merged)


class Where(unittest.TestCase):
    def test_the_current_folder_is_this_folder(self) -> None:
        self.assertEqual(add.where(Path()), "this folder")
        self.assertEqual(add.where(Path(".")), "this folder")

    def test_any_other_path_is_shown_as_given(self) -> None:
        self.assertEqual(add.where(Path("../shop")), "../shop")
        self.assertEqual(add.where(Path("/tmp/My Shop")), "/tmp/My Shop")


class SeedLock(unittest.TestCase):
    MINE = 'version = 1\n\n[[package]]\nname = "a"\nversion = "1.0"\n'
    TEMPLATE = (
        'version = 1\n\n[[package]]\nname = "a"\nversion = "0.9"\n\n'
        '[[package]]\nname = "b"\nversion = "2.0"\n'
    )

    def test_a_missing_package_gets_the_templates_entry(self) -> None:
        seeded = add.seed_lock(self.MINE, self.TEMPLATE)
        self.assertIn('name = "b"\nversion = "2.0"', seeded)

    def test_a_locked_package_keeps_the_projects_version(self) -> None:
        seeded = add.seed_lock(self.MINE, self.TEMPLATE)
        self.assertIn('name = "a"\nversion = "1.0"', seeded)
        self.assertNotIn('version = "0.9"', seeded)

    def test_nothing_missing_changes_nothing(self) -> None:
        self.assertEqual(add.seed_lock(self.TEMPLATE, self.MINE), self.TEMPLATE)


class Add(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_create_then_add_equals_create_with_both(self) -> None:
        recipes = generate.load_recipes()
        sets = [set(c) for c in generate.combinations(recipes)]
        checked = 0
        for start in sets:
            for name in sorted(set(recipes) - start):
                if set(recipes[name].requires) - start:
                    continue
                checked += 1
                with self.subTest(start=sorted(start), add=name):
                    made, expected = self.root / f"{checked}a", self.root / f"{checked}b"
                    generate.generate(start, made, lock=False)
                    generate.generate(start | {name}, expected, lock=False)
                    report = add.add(made, {name}, lock=False)
                    self.assertTrue(report.complete)
                    self.assertEqual(snapshot(made), snapshot(expected))
        self.assertGreater(checked, 40)

    def test_a_named_project_keeps_its_name(self) -> None:
        made, expected = self.root / "a", self.root / "b"
        generate.generate(set(), made, lock=False, name="shop")
        generate.generate({"guards"}, expected, lock=False, name="shop")
        add.add(made, {"guards"}, lock=False)
        self.assertEqual(snapshot(made), snapshot(expected))

    def test_the_users_edits_are_kept(self) -> None:
        project = self.root / "p"
        generate.generate({"postgres"}, project, lock=False)
        readme = project / "README.md"
        readme.write_text(readme.read_text() + "\nMy own notes.\n")
        main_py = project / "app/main.py"
        main_py.write_text(main_py.read_text() + "\n# my change\n")
        add.add(project, {"guards"}, lock=False)
        self.assertTrue(readme.read_text().endswith("\nMy own notes.\n"))
        self.assertTrue(main_py.read_text().endswith("\n# my change\n"))
        self.assertIn("guards", add.installed(project))

    def test_a_requirement_is_named(self) -> None:
        project = self.root / "p"
        generate.generate(set(), project, lock=False)
        with self.assertRaisesRegex(generate.TemplateError, "add approvals postgres"):
            add.add(project, {"approvals"}, lock=False)
        self.assertEqual(add.installed(project), set())

    def test_a_different_file_in_the_way_stops_everything(self) -> None:
        project = self.root / "p"
        generate.generate(set(), project, lock=False)
        (project / "app/guards.py").write_text("mine\n")
        before = snapshot(project)
        with self.assertRaisesRegex(generate.TemplateError, "app/guards.py"):
            add.add(project, {"guards"}, lock=False)
        self.assertEqual(snapshot(project), before)

    def test_not_a_launchpad_project(self) -> None:
        with self.assertRaisesRegex(generate.TemplateError, "app/recipes.py"):
            add.add(self.root, {"guards"}, lock=False)

    def test_adding_an_installed_recipe_changes_nothing(self) -> None:
        project = self.root / "p"
        generate.generate({"guards"}, project, lock=False)
        before = snapshot(project)
        report = add.add(project, {"guards"}, lock=False)
        self.assertEqual((report.added, report.updated), ([], []))
        self.assertEqual(snapshot(project), before)


if __name__ == "__main__":
    unittest.main()
