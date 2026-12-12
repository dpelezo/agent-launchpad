# Working rules for AI coding agents in this repo

These rules apply to any AI assistant (Claude Code, Codex, Cursor, pi and others) and to humans. Add a rule here whenever an agent or a person makes a mistake that a rule would have prevented.

## What this repo is

agent-launchpad is an eval-first agent starter. Its promise is **confidence you can measure**: users compare options on their own cases and choose from their own numbers.

- `example/` is a complete, standalone agent project: exactly what `agent-launchpad create` generates. It is also the golden test for the template (ADR 0002).
- `docs/adr/` records every design decision. Read the ADRs before proposing a change to the design.
- Every piece of a generated project is a self-contained recipe with its own files and one wiring step (ADR 0001).
- A recipe builds and measures; keeping knowledge correct over time belongs to KFaaS, not the template (ADR 0009).

## Before changing code

- Read the files you will touch, the tests that cover them, and the ADRs.
- Run the baseline first: lint, types and tests must pass on `main` before you change anything, so an inherited failure is never blamed on new code.
- For anything expensive to undo (deleting data, changing eval cases or scoring, changing the recipe format or the generated layout), write the plan first and wait for approval.

## While changing code

- One change per branch, small commits, [Conventional Commits](https://www.conventionalcommits.org/) messages (`feat:`, `fix:`, `docs:`, `test:`, `chore:`).
- Cut every branch from the current main (`git fetch origin && git switch -c <branch> origin/main`), never from the branch you happen to be on. A branch cut from a release branch once shipped a duplicate CHANGELOG heading.
- Before every commit, compare `git status --short` with the files you meant to change, and add files by name, not a whole directory. A directory-wide `git add` once committed six duplicate result folders.
- No new dependency, and no dependency upgrade, without asking. Pin every GitHub Action by commit SHA, with the version in a comment. `uv.lock` is committed.
- Never write an action's commit SHA from memory. Copy it from a workflow that already pins it, or resolve the tag (`gh api repos/<owner>/<action>/git/ref/tags/<tag>`). A wrong SHA either fails or runs code nobody reviewed.
- Never print, log or commit secrets. Refer to environment variables by name only; `.env` is ignored by git and `.env.example` holds names only. Never put a key as a default value in code.
- Model calls go through one client per API shape: `app/llm.py` for OpenAI-compatible chat, `app/decisions.py` for decision models (ADR 0003). No provider SDK or hard-coded model name in agent code.
- The judge is a default like any other: change it only with a judge-check run that supports it, and write new hand labels before changing the judge's prompt, never after (ADR 0003).
- Unit tests never call a live model or the network. Use recorded replies. Live calls belong in the eval, which runs only on demand.
- Keep the eval honest: never change an eval case, an expected answer or a scorer in the same pull request as the code it measures (CI refuses a pull request that changes both: `tools/check_repo.py`). Held-out cases are never used for tuning. Once a held-out set has shaped what you tune on, move it to the regression split and write a fresh held-out set (#59).
- Anything code can compute (dates, windows, eligibility) comes from code with the policies it rests on, never from the model's arithmetic. Tuning stops by a stop rule written before the final runs (ADR 0005).
- Drafted eval cases go to `evals/cases/drafts.jsonl` only. An agent never approves a draft, never chooses or steers its split (the hash decides), and never edits a draft after running the eval on it (ADR 0008).
- `example/data/store.json` is the fictional store the eval is scored against: it is eval ground truth too, and changes only in an eval pull request.
- The baseline in `example/evals/baseline.py` takes its keywords from the policy titles only. Never add a keyword because a case failed: that tunes the floor against the test.
- Workflows that call a paid model run only on demand (`workflow_dispatch`), never on push or pull requests, and each has a token budget.
- Defaults for models, routers and guards are provisional until the eval picks them. Never change a default without an eval run that supports it.
- Write a paid run's pass condition down before the run. A miss is recorded as a miss: never re-run until it passes, and never widen the condition afterwards.
- A score without its interval is not evidence. Report every score with its 95% interval, and compare two runs with `evals.compare` (paired, on the same cases), never by their totals alone (#27).
- No real personal or company data anywhere. Test keys are obviously fake.

## Before saying "done"

- In `example/`: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright` and `uv run pytest -m unit` pass.
- New behaviour has tests, including the failure paths.
- If you changed what a function returns, search for the tests and callers that read it.
- Every claim you publish (a pull request body, an issue comment, a README line, an article) comes from the output that shows it: test counts from the test run, scores from the result files, never from memory or from what you meant to do. A cause is stated only when a run shows the mechanism; otherwise say what you observed alongside it.
- Check a number before it's posted: measure it a second way, or have a fresh reviewer read it against its source. When a published number or claim turns out wrong, correct it where it was published (a comment on the same pull request or issue) and say what was wrong.
- A release is tested on the user's path: projects created with the previous PyPI version, updated with the new build, pass lint, types and tests (`CHANGELOG.md`'s Updating section says how).
- Every pull request also gets an independent review: Qodo reviews every repository of this owner. An agent doesn't grade its own work, so read the reviewer's findings and fix or answer each one before calling the pull request ready.
- Summarise what changed, what you verified, and what you did not verify.

## Project facts

- Python 3.14, managed with [uv](https://docs.astral.sh/uv/), for `example/`; run its commands from `example/`. The `agent-launchpad` package (`src/agent_launchpad/`) supports Python 3.11+ and uses the standard library only: no runtime dependency, ever, without asking. Its tests are `python -m unittest discover tests`, and it borrows ruff and Pyright from `example/` (`uv run --project example ...`).
- Run locally: `cd example && cp .env.example .env`, fill in values, `docker compose up --build`.
- `main` changes only through pull requests with passing checks; merges happen when the owner approves.
