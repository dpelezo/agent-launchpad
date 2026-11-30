# launchpad example agent

This folder is what `agent-launchpad create` will generate: a complete, standalone agent project. It is also the template's golden test (ADR 0002): from Milestone 2, CI checks that `create` reproduces it.

Right now it only has an API with a health check. The agent, its eval, guards, jobs, cache and console arrive with the Milestone 1 issues.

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
