# ADR 0002: The example project is the template's golden output

- Status: accepted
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
