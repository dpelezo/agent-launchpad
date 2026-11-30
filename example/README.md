# launchpad example agent

This folder is what `agent-launchpad create` will generate: a complete, standalone agent project. It is also the template's golden test (ADR 0002): from Milestone 2, CI checks that `create` reproduces it.

It's a support agent for **Brightpath Outfitters**, a fictional outdoor store: it looks up orders (only when the email matches), answers return and shipping policy questions with citations, sends cancellations and address changes to a person for approval, and declines anything else. The store's data is in [`data/store.json`](data/store.json); every name and email in it is made up.

The eval came first, then the agent. Guards, background jobs, caching and the console arrive with the other Milestone 1 issues.

## The agent

A small LangGraph loop in [`app/agent.py`](app/agent.py). The model either looks an order up or finishes by calling `respond`; then **code decides** what the customer sees:

- The customer's email comes from the session, never from the model, so "my email is ..." can't unlock someone else's order.
- Facts code can work out (return window, final sale, whether an order can still change) come computed from [`app/store.py`](app/store.py), never from the model's date math.
- Citations survive only if they name a real policy or a verified order; an order answer with no verified lookup becomes a fixed "not found" reply.

```bash
uv run uvicorn app.main:app --reload       # POST /chat {"message": "...", "email": "..."}
uv run python -m app.mcp_server            # the same read-only tools over MCP (stdio)
```

`/chat` has no spending cap or rate limit yet (#4); don't expose it publicly before then.

## The eval

24 cases in [`evals/cases/`](evals/cases/): 8 for tuning, 16 held out and never tuned against. A rule-based baseline with no model sets the floor; results and every explained miss are in [`evals/results/README.md`](evals/results/README.md).

```bash
uv run python -m evals.run --split heldout                # free: the baseline needs no model
uv run python -m evals.run --agent live --split tuning   # paid: the real agent
uv run python -m evals.judge_check                       # paid: the judge against its 16 hand labels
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
