# launchpad example agent

This folder is what `agent-launchpad create` will generate: a complete, standalone agent project. It is also the template's golden test (ADR 0002): from Milestone 2, CI checks that `create` reproduces it.

It's a support agent for **Brightpath Outfitters**, a fictional outdoor store: it looks up orders (only when the email matches), answers return and shipping policy questions with citations, sends cancellations and address changes to a person for approval, and declines anything else. The store's data is in [`data/store.json`](data/store.json); every name and email in it is made up.

The eval came first. Right now the project has an API with a health check and the eval (cases, scorer, judge and a rule-based baseline). The agent, guards, jobs, cache and console arrive with the other Milestone 1 issues.

## The eval

24 cases in [`evals/cases/`](evals/cases/): 8 for tuning, 16 held out and never tuned against. A rule-based baseline with no model sets the floor; results and every explained miss are in [`evals/results/README.md`](evals/results/README.md).

```bash
uv run python -m evals.run --split heldout   # free: the baseline needs no model
uv run python -m evals.judge_check           # paid: checks the judge against its 16 hand labels
```

Paid runs normally happen on GitHub, started by hand: **Actions → eval → Run workflow**, with a token budget. Each one records every model reply, so it can be replayed later for free.

## Run it

Needs [uv](https://docs.astral.sh/uv/) and Docker.

```bash
cd example
cp .env.example .env      # then set POSTGRES_PASSWORD
docker compose up --build
curl localhost:8000/health
```

## Check it

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run pyright
uv run pytest -m unit
```
