"""Tests for `agent-launchpad update`. Standard library only; git must be on PATH.

An older template is simulated by changing this version's render in memory, so no test fetches
anything from PyPI.
"""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agent_launchpad import cli, generate, update

ROOT = Path(__file__).resolve().parents[1]
RECIPES = {"guards"}
OLD = "0.0.9"


def older() -> dict[str, bytes]:
    """The 'old' template: one README line differs, hooks.py is new, old.py was removed."""
    files = dict(generate.render(RECIPES))
    readme = files["README.md"].decode()
    title = readme.splitlines()[0]
    files["README.md"] = readme.replace(title, "# The old title", 1).encode()
    del files["app/hooks.py"]
    files["app/old.py"] = b"OLD = True\n"
    files[".agent-launchpad.toml"] = f'template = "{OLD}"\n'.encode()
    return files


class Update(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name) / "p"
        for name, content in older().items():  # the project as created with the old version
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        self.asked: list[tuple[str, set[str]]] = []
        self.names: list[str] = []

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def base(self, version: str, recipes: set[str], name: str) -> dict[str, bytes]:
        self.asked.append((version, recipes))
        self.names.append(name)
        return older()

    def plan(self) -> update.Plan:
        return update.plan(self.project, base_provider=self.base)

    def readme(self) -> str:
        return (self.project / "README.md").read_text()

    def test_an_untouched_project_ends_up_as_the_new_template(self) -> None:
        changes = self.plan()
        self.assertEqual(self.asked, [(OLD, RECIPES)])
        update.apply(self.project, changes, lock=False)
        now = {
            p.relative_to(self.project).as_posix(): p.read_bytes()
            for p in self.project.rglob("*")
            if p.is_file()
        }
        self.assertEqual(now, generate.render(RECIPES))
        self.assertTrue(changes.clean)
        self.assertEqual(changes.deleted, ["app/old.py"])

    def test_your_edit_elsewhere_merges_cleanly(self) -> None:
        (self.project / "README.md").write_text(self.readme() + "\nMy notes.\n")
        changes = self.plan()
        update.apply(self.project, changes, lock=False)
        self.assertTrue(changes.clean)
        self.assertNotIn("# The old title", self.readme())
        self.assertTrue(self.readme().endswith("\nMy notes.\n"))

    def test_the_same_line_changed_by_both_is_a_conflict(self) -> None:
        (self.project / "README.md").write_text(self.readme().replace("# The old title", "# Mine"))
        changes = self.plan()
        self.assertEqual(list(changes.conflicted), ["README.md"])
        update.apply(self.project, changes, lock=False)
        self.assertIn("<<<<<<< yours: README.md", self.readme())
        self.assertIn("# Mine", self.readme())

    def test_a_removed_file_you_changed_is_kept(self) -> None:
        (self.project / "app/old.py").write_text("OLD = 'mine'\n")
        changes = self.plan()
        self.assertEqual(changes.deleted, [])
        self.assertIn(("app/old.py", "removed from the template, but you changed it"), changes.kept)
        update.apply(self.project, changes, lock=False)
        self.assertEqual((self.project / "app/old.py").read_text(), "OLD = 'mine'\n")

    def test_a_new_file_never_overwrites_yours(self) -> None:
        (self.project / "app/hooks.py").write_text("mine\n")
        changes = self.plan()
        self.assertNotIn("app/hooks.py", changes.written)
        self.assertIn(
            ("app/hooks.py", "new in the template, but you have a different file"), changes.kept
        )

    def test_a_file_you_deleted_stays_deleted(self) -> None:
        (self.project / "README.md").unlink()
        changes = self.plan()
        self.assertIn(("README.md", "the template changed it, but you deleted it"), changes.kept)
        update.apply(self.project, changes, lock=False)
        self.assertFalse((self.project / "README.md").exists())

    def test_the_version_file_is_bumped(self) -> None:
        update.apply(self.project, self.plan(), lock=False)
        self.assertEqual(update.version_of(self.project), update.version_of(generate.render(set())))

    def test_already_current_asks_for_no_base(self) -> None:
        update.apply(self.project, self.plan(), lock=False)
        self.asked.clear()
        changes = self.plan()
        self.assertEqual(self.asked, [])
        self.assertEqual(changes.base_version, changes.new_version)

    def test_a_project_from_0_1_0_has_the_default_name(self) -> None:
        self.plan()
        self.assertEqual(self.names, [generate.DEFAULT_NAME])

    def test_a_named_project_keeps_its_name_through_an_update(self) -> None:
        for path in ("pyproject.toml", "app/telemetry.py"):  # as if created as "shop"
            target = self.project / path
            target.write_text(target.read_text().replace('"launchpad-example"', '"shop"'))
        (self.project / ".agent-launchpad.toml").write_text(f'template = "{OLD}"\nname = "shop"\n')

        def named_base(version: str, recipes: set[str], name: str) -> dict[str, bytes]:
            self.names.append(name)
            files = older()
            for path in ("pyproject.toml", "app/telemetry.py"):
                files[path] = files[path].replace(b'"launchpad-example"', f'"{name}"'.encode())
            files[".agent-launchpad.toml"] = f'template = "{OLD}"\nname = "{name}"\n'.encode()
            return files

        changes = update.plan(self.project, base_provider=named_base)
        update.apply(self.project, changes, lock=False)
        self.assertEqual(self.names, ["shop"])
        self.assertTrue(changes.clean)
        self.assertIn('name = "shop"', (self.project / "pyproject.toml").read_text())
        self.assertEqual(generate.name_of(self.project), "shop")

    def test_without_the_version_file_from_is_needed(self) -> None:
        (self.project / ".agent-launchpad.toml").unlink()
        with self.assertRaisesRegex(generate.TemplateError, "--from VERSION"):
            self.plan()
        changes = update.plan(self.project, from_version=OLD, base_provider=self.base)
        self.assertEqual(changes.base_version, OLD)

    def test_without_git_it_stops(self) -> None:
        (self.project / "README.md").write_text(self.readme() + "\nMy notes.\n")
        with (
            mock.patch.object(update.shutil, "which", return_value=None),
            self.assertRaisesRegex(generate.TemplateError, "git"),
        ):
            self.plan()

    def test_check_writes_nothing_and_reports(self) -> None:
        (self.project / "README.md").write_text(self.readme().replace("# The old title", "# Mine"))
        before = self.readme()
        out = io.StringIO()

        def planned(project: Path, from_version: str | None) -> update.Plan:
            del project, from_version
            return self.plan()

        with (
            mock.patch.object(cli, "plan", planned),
            contextlib.redirect_stdout(out),
        ):
            code = cli.main(["update", "--project", str(self.project), "--check"])
        self.assertEqual(code, 1)
        self.assertIn("conflict  README.md", out.getvalue())
        self.assertIn("delete    app/old.py", out.getvalue())
        self.assertEqual(self.readme(), before)


class VersionFile(unittest.TestCase):
    def test_the_template_version_is_the_package_version(self) -> None:
        package = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
        self.assertEqual(update.version_of(ROOT / "example"), package)


if __name__ == "__main__":
    unittest.main()
