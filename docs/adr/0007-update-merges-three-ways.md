# ADR 0007: `update` merges three ways, from a recorded template version

- Status: accepted
- Date: 2026-12-04

## Context

A project made by `create` is the user's from the first minute. They edit the README, the agent and the tests. A template fix released later (a safer default, a CI change) should still reach them, without overwriting their edits and without making them diff two trees by hand.

A two-way comparison can't tell "you changed this line" from "the template changed this line". That needs the file as it was first generated: the base.

## Decision

- Every generated project has `.agent-launchpad.toml`, holding `template = "<version>"`. It's part of `example/`, so the golden check covers it, and a unit test checks it equals the package version.
- `update` renders the base by running the recorded version, fetched from PyPI with `uv tool run --from agent-launchpad==<version>`, with the project's recipes (read from `app/recipes.py`, as `add` does). The project carries no copy of the base.
- Each file is merged with `git merge-file`:
  - yours equals the base: the new file is written;
  - both changed: a three-way merge. Conflicts keep their markers, and `update` exits 1.
  - New and removed template files are copied or deleted only when that loses nothing of yours; otherwise they're listed and left alone.
- `uv.lock` is never merged. It's re-locked once everything merged cleanly. `--check` shows the result and writes nothing.

## Consequences

- `update` needs git, uv and network, and the project's version must be on PyPI. A project without the file, or from an unpublished build, gives the version with `--from`.
- The first real update is 0.1.0 → 0.1.1. Until then, CI runs the same path against a 0.0.9 built from the checkout and served to uv with `--find-links` (`tools/e2e_update.sh`).
- A recipe added to the template after a project's version can't be part of that project's base. Recipes are fixed per project until `add` brings new ones.
