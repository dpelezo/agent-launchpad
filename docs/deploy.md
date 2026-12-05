# Deploying the example: Railway, with Railway Postgres

One page from a clone to a live link. The API and the demo page are one service built from [`example/Dockerfile`](../example/Dockerfile), and Postgres is a second service in the same Railway project. The same image and variables work on any host that runs a container. Only the steps below are Railway-specific.

Before you start, read [traps.md](traps.md): it lists the deploy bugs this setup is built to avoid.

## 1. Create the project

1. In Railway, **New Project → Deploy from GitHub repo**, and pick your copy of `agent-launchpad`.
2. Open the new service's **Settings**:
   - **Root Directory:** `example`. Railway then finds the Dockerfile and builds with it.
   - **Healthcheck Path:** `/health`. It answers as soon as the process is up, even while warm-up runs.
   - Leave the start command empty: the Dockerfile's command listens on the `PORT` Railway sets.
3. In the same project, **New → Database → PostgreSQL**.

Railway also reads settings from a `railway.json` file, but it has marked that format deprecated, so this guide uses the dashboard.

## 2. Set the variables

On the API service, open **Variables** and add the following. Never put a value in the repository.

| Variable | Value | Why |
| --- | --- | --- |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` | A reference to the Postgres service: the pool, the checkpointer, the daily spend and the approvals all live there. Without it the agent runs without saving anything, and approvals are off. |
| `LLM_MODEL` | `z-ai/glm-5.2` | The agent's model, as measured in the eval. |
| `OPENROUTER_API_KEY` | your key | Used for the model. |
| `LLM_EXTRA_BODY` | optional | The JSON that pins one OpenRouter host, if you pinned one for the eval. It's the same value as the `LLM_EXTRA_BODY` repository variable. |
| `DAILY_CAP_USD` | for example `1` | Required. Today's spend limit in US dollars, reset at midnight UTC. Without it, `/chat` refuses to run. |
| `PRICE_INPUT_USD_PER_MTOK` | from the model's price page | Required. What one million input tokens cost. |
| `PRICE_OUTPUT_USD_PER_MTOK` | from the model's price page | Required. What one million output tokens cost. |
| `RATE_LIMIT_HEADER` | `X-Real-IP` | Railway's edge sets this header to the client's IP and replaces any copy a client sends, so a visitor can't pick their own. |
| `RATE_LIMIT_PER_MINUTE` | optional, default `10` | Messages per visitor per minute. |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | optional, from a Langfuse project's API keys | Turn tracing on: one trace per chat and per approval. Without them, tracing is off. |
| `LANGFUSE_HOST` | optional | Defaults to `https://cloud.langfuse.com` (EU). Use `https://us.cloud.langfuse.com` for a US project. |
| `TRACE_CONTENT` | optional, `1` | Also records the customer's message and the agent's reply in traces. Leave it unset on a public demo unless you want to read what visitors typed. Their email and any secret are never recorded. |
| `APPROVAL_TOKEN` | a long random string | The secret a person sends to list and decide paused changes. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Without it, approvals are off. |

`POSTGRES_USER`, `POSTGRES_PASSWORD` and `POSTGRES_DB` are only for `docker compose` on your machine. Railway's Postgres doesn't need them.

## 3. Get a public link

In the API service, **Settings → Networking → Generate Domain**. Railway deploys on every push to `main` from then on.

## 4. Check it

Replace `<app>` with your domain.

```bash
curl https://<app>/health    # {"status":"ok"}
curl https://<app>/ready     # {"ready":true,"checkpointer":"postgres","error":null}
```

With the Langfuse keys set, the deploy logs show `tracing to <host>` at startup, and each chat appears in Langfuse as a `chat` trace with its `model.complete` and `tool.lookup_order` steps.

If `/ready` shows an `error`, warm-up failed. The message names what failed, such as a wrong `DATABASE_URL`, and never shows a password. `/chat` answers 503 with the same reason until you fix it and redeploy.

Then open `https://<app>/`, pick a sample customer and ask their question. To check the approval gate, ask to cancel BP-1029 as maya.chen@example.com, then:

```bash
curl -H "Authorization: Bearer $APPROVAL_TOKEN" https://<app>/approvals
curl -X POST -H "Authorization: Bearer $APPROVAL_TOKEN" -H "Content-Type: application/json" \
  -d '{"approve": false, "note": "demo check"}' https://<app>/approvals/<thread_id>
```

## 5. Link the demo

Put the link in the root README, next to "The example agent, in numbers", so a visitor can try the agent whose scores they just read.

## What this deploy doesn't have yet

- **The full console** (#7): streaming, an agent panel, and a replay mode when the API is down. It's planned for after 0.1.0. Until then, the demo page is one HTML file served by the API.
- **More than one instance.** The rate limit is kept in memory per process. With several instances, each one counts separately. The daily cap is in Postgres, so it holds across instances.
