# ADR 0002: The example project is the template's golden output

- Status: accepted, amended 2026-12-04 (see Amendment)
- Date: 2026-11-29

## Context

Milestone 1 builds a working example agent. Milestone 2 turns it into a template with options, and Milestone 3 adds the `create` command. If the example lives at the repository root, it has to move when the template and the CLI arrive, and its history and links break.

A template also needs a test that proves what it generates is correct, not just that it generates something.

## Decision

- `example/` is a complete, standalone agent project, with its own `pyproject.toml`, lock file, Dockerfile, tests and docs: exactly what a user gets.
- From Milestone 2, CI runs `create` with the example's choices and checks that the output matches `example/`, file for file. Any change to the template must update `example/` in the same pull request.
- The CLI package (Milestone 3) lives at the root under `src/`, separate from `example/`.

## Consequences

- `example/` is never edited by hand once the template exists; it is regenerated, and the diff is reviewed like code.
- The example stays runnable and deployable on its own, so its live demo is always the real output of the template.
- Until Milestone 3, development commands run from `example/`.

## Amendment (2026-12-04): `example/` is also the source

The first decision assumed a separate template that renders `example/`. Two copies of every file would drift, and every change would be made twice. Instead:

- `example/` is the template's source as well as its golden output: it is the project with every recipe.
- Each recipe has a manifest in `template/recipes/<name>.toml` listing the files it owns in `example/`, the recipes it requires, and files kept only alongside another recipe. Lines a recipe owns inside shared files sit between `>>> recipe: NAME` and `<<< recipe: NAME` markers, which stay in the output.
- `tools/generate.py` (standard library only) cuts a project out of `example/` for any valid set of recipes and runs `uv lock` when the set differs. CI checks that every recipe gives back `example/` file for file, and that the core-only project passes lint, types and unit tests.
- `example/` is edited directly again, and the golden check now guards the manifests and markers rather than a second copy. The `create` command (Milestone 3) will wrap the generator.
