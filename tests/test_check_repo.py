"""Tests for tools/check_repo.py. Standard library only."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "check_repo", Path(__file__).resolve().parents[1] / "tools" / "check_repo.py"
)
assert _SPEC and _SPEC.loader
check_repo = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(check_repo)


class Changelog(unittest.TestCase):
    def test_a_clean_changelog_passes(self) -> None:
        text = "# Changelog\n\n## Unreleased\n\n## 0.2.6 (2026-12-11)\n\n## 0.2.5 (2026-12-11)\n"
        self.assertEqual(check_repo.changelog_problems(text, "0.2.6"), [])

    def test_a_duplicate_heading_is_named(self) -> None:
        text = "## 0.2.5 (2026-12-11)\n\n## 0.2.5 (2026-12-11)\n"
        problems = check_repo.changelog_problems(text, "0.2.5")
        self.assertEqual(problems, ["`## 0.2.5` appears 2 times"])

    def test_headings_out_of_order(self) -> None:
        text = "## 0.2.4 (x)\n\n## 0.2.10 (x)\n"
        problems = check_repo.changelog_problems(text, "0.2.4")
        self.assertIn("newest first", problems[0])

    def test_the_newest_heading_matches_pyproject(self) -> None:
        problems = check_repo.changelog_problems("## 0.2.5 (x)\n", "0.2.6")
        self.assertEqual(problems, ["the newest heading is 0.2.5 but pyproject.toml says 0.2.6"])

    def test_the_repository_changelog_passes(self) -> None:
        self.assertEqual(check_repo.main([]), 0)


class Unreleased(unittest.TestCase):
    def test_shipped_changes_need_an_unreleased_section(self) -> None:
        problems = check_repo.unreleased_problems("## 0.2.6 (x)\n", ["README.md"])
        self.assertEqual(len(problems), 1)
        self.assertIn("README.md", problems[0])

    def test_an_unreleased_section_satisfies_it(self) -> None:
        text = "# Changelog\n\n## Unreleased\n\n## 0.2.6 (x)\n"
        self.assertEqual(check_repo.unreleased_problems(text, ["example/AGENTS.md"]), [])

    def test_nothing_shipped_or_no_tag_yet_is_fine(self) -> None:
        self.assertEqual(check_repo.unreleased_problems("## 0.2.6 (x)\n", []), [])
        self.assertEqual(check_repo.unreleased_problems("## 0.2.6 (x)\n", None), [])

    def test_only_shipped_paths_count(self) -> None:
        self.assertTrue(check_repo.matches("src/agent_launchpad/cli.py", check_repo.SHIPPED))
        self.assertTrue(check_repo.matches("README.md", check_repo.SHIPPED))
        self.assertFalse(check_repo.matches("tools/check_repo.py", check_repo.SHIPPED))
        self.assertFalse(check_repo.matches("docs/adapting.md", check_repo.SHIPPED))

    def test_a_missing_tag_reads_as_none(self) -> None:
        self.assertIsNone(check_repo.shipped_since("v0.0.0-no-such-tag"))


class Scope(unittest.TestCase):
    def test_ground_truth_with_agent_code_is_refused(self) -> None:
        problems = check_repo.scope_problems(
            ["example/evals/cases/tuning.jsonl", "example/app/agent.py", "README.md"]
        )
        self.assertEqual(len(problems), 1)
        self.assertIn("example/evals/cases/tuning.jsonl", problems[0])
        self.assertIn("example/app/agent.py", problems[0])

    def test_either_alone_is_fine(self) -> None:
        self.assertEqual(check_repo.scope_problems(["example/evals/scorer.py", "CHANGELOG.md"]), [])
        self.assertEqual(
            check_repo.scope_problems(["example/app/agent.py", "example/tests/x.py"]), []
        )

    def test_store_data_counts_as_ground_truth(self) -> None:
        problems = check_repo.scope_problems(["example/data/store.json", "example/app/store.py"])
        self.assertEqual(len(problems), 1)


if __name__ == "__main__":
    unittest.main()
