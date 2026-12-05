"""The root README is also the PyPI page, where relative links don't resolve."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/dpelezo/agent-launchpad/"


class Readme(unittest.TestCase):
    def test_every_link_works_on_pypi_too(self) -> None:
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        targets = re.findall(r"\]\(([^)]+)\)", text)
        relative = [t for t in targets if not re.match(r"(https?://|#|mailto:)", t)]
        self.assertEqual(relative, [], "use full GitHub links: the README is the PyPI page")

    def test_links_into_the_repo_point_at_files_that_exist(self) -> None:
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        for url in re.findall(r"\]\((" + re.escape(REPO) + r"[^)#]+)", text):
            kind, _, path = url.removeprefix(REPO).partition("/main/")
            if kind in ("blob", "tree"):
                self.assertTrue((ROOT / path).exists(), url)


if __name__ == "__main__":
    unittest.main()
