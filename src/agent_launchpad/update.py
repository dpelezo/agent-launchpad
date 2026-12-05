"""Bring template changes into a project made by `create`, keeping the user's edits.

Each file is merged three ways with `git merge-file`:

- base: what the template gave at the project's version (`.agent-launchpad.toml`), rendered by
  running that version of agent-launchpad from PyPI with `uv tool run`;
- yours: the project's file now;
- new: what this version's template gives for the same recipes.

`uv.lock` is never merged: it's re-locked once everything merged cleanly.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from agent_launchpad.add import installed
from agent_launchpad.generate import DEFAULT_NAME, TemplateError, load_recipes, name_of, render

VERSION_FILE = ".agent-launchpad.toml"
LOCK = "uv.lock"

BaseProvider = Callable[[str, set[str], str], dict[str, bytes]]


@dataclass
class Plan:
    base_version: str
    new_version: str
    written: dict[str, bytes] = field(default_factory=dict[str, bytes])  # clean results
    conflicted: dict[str, bytes] = field(default_factory=dict[str, bytes])  # with markers
    deleted: list[str] = field(default_factory=list[str])
    kept: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])  # (file, why)

    @property
    def clean(self) -> bool:
        return not self.conflicted and not self.kept


def version_of(files: dict[str, bytes] | Path) -> str:
    if isinstance(files, Path):
        path = files / VERSION_FILE
        if not path.is_file():
            raise TemplateError(
                f"{files} has no {VERSION_FILE}; pass --from VERSION, the version it was made with"
            )
        text = path.read_text(encoding="utf-8")
    else:
        text = files[VERSION_FILE].decode("utf-8")
    try:
        return str(tomllib.loads(text)["template"])
    except (tomllib.TOMLDecodeError, KeyError) as error:
        raise TemplateError(f"{VERSION_FILE} has no readable `template` version") from error


def from_pypi(version: str, recipes: set[str], name: str) -> dict[str, bytes]:
    """Render the base by running that version of agent-launchpad, fetched by uv."""
    if shutil.which("uv") is None:
        raise TemplateError("update needs uv on PATH to fetch the version you created with")
    every = set(load_recipes())
    flags = ["--all"] if recipes == every else ["--recipes", ",".join(sorted(recipes))]
    if not recipes:
        flags = ["--core"]
    if name != DEFAULT_NAME:  # 0.1.0 had no --name, and its projects all have the default
        flags += ["--name", name]
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "base"
        command = [
            *("uv", "tool", "run", "--from", f"agent-launchpad=={version}"),
            *("agent-launchpad", "create", str(out), *flags, "--no-lock"),
        ]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            raise TemplateError(
                f"couldn't render agent-launchpad {version} (is it on PyPI?):\n{result.stderr}"
            )
        return {
            p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*") if p.is_file()
        }


def merge_file(name: str, yours: bytes, base: bytes, new: bytes) -> tuple[bytes, bool]:
    """Three-way merge with git. Returns the result and whether it merged cleanly."""
    if shutil.which("git") is None:
        raise TemplateError("update needs git on PATH for its three-way merge")
    with tempfile.TemporaryDirectory() as tmp:
        paths = [Path(tmp) / part for part in ("yours", "base", "new")]
        for path, content in zip(paths, (yours, base, new), strict=True):
            path.write_bytes(content)
        result = subprocess.run(
            [
                *("git", "merge-file", "-p"),
                *("-L", f"yours: {name}", "-L", "base", "-L", "template"),
                *(str(p) for p in paths),
            ],
            capture_output=True,
        )
    if result.returncode < 0 or result.returncode > 127:
        raise TemplateError(f"git merge-file failed on {name}: {result.stderr.decode()}")
    return result.stdout, result.returncode == 0


def _text(content: bytes) -> bool:
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return b"\0" not in content


def plan(
    project: Path, *, from_version: str | None = None, base_provider: BaseProvider = from_pypi
) -> Plan:
    recipes = installed(project)
    name = name_of(project)
    new = render(recipes, name=name)
    base_version = from_version or version_of(project)
    result = Plan(base_version, version_of(new))
    if base_version == result.new_version:
        return result
    base = base_provider(base_version, recipes, name)
    for name in sorted((set(base) | set(new)) - {LOCK}):
        target = project / name
        yours = target.read_bytes() if target.is_file() else None
        old, now = base.get(name), new.get(name)
        if old == now or yours == now:
            continue  # the template didn't change it, or you already have the new version
        if now is None:  # the template removed it
            if yours is None:
                continue
            if yours == old:
                result.deleted.append(name)
            else:
                result.kept.append((name, "removed from the template, but you changed it"))
        elif old is None:  # the template added it
            if yours is None:
                result.written[name] = now
            else:
                result.kept.append((name, "new in the template, but you have a different file"))
        elif yours is None:
            result.kept.append((name, "the template changed it, but you deleted it"))
        elif yours == old:
            result.written[name] = now
        elif not (_text(yours) and _text(old) and _text(now)):
            result.kept.append((name, "a binary file both you and the template changed"))
        else:
            merged, clean = merge_file(name, yours, old, now)
            (result.written if clean else result.conflicted)[name] = merged
    return result


def apply(project: Path, changes: Plan, *, lock: bool = True) -> None:
    for name, content in {**changes.written, **changes.conflicted}.items():
        target = project / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    for name in changes.deleted:
        (project / name).unlink()
    if lock and changes.clean and shutil.which("uv") is not None:
        subprocess.run(["uv", "lock", "--quiet"], cwd=project, check=True)
