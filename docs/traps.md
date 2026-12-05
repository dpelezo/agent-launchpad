# Deploy traps we already hit

These five bugs broke helpdesk-copilot's live demo (its issue #68). Each entry gives the symptom you'd see, the cause, and what in this template now prevents it, so you can check your own agent for the same thing.

## 1. A blocking startup that freezes the whole API

- **Symptom:** after a deploy, the first request hangs, `/health` hangs too, and a front end falls back to its offline mode. ([helpdesk-copilot #81](https://github.com/dpelezo/helpdesk-copilot/issues/81))
- **Cause:** setup was `async` in name only. It called blocking clients on the server's single event loop, so every request waited for it. A request arriving mid-setup started a second setup, and a failed setup was retried by every request.
- **Prevented by:** [`app/runtime.py`](../example/app/runtime.py) and the lifespan in [`app/main.py`](../example/app/main.py).
  - Warm-up runs once, as a background task started by the lifespan.
  - Blocking work (reading the store file) runs in a thread.
  - `/health` answers immediately, and `/ready` says when warm-up has finished.
  - Requests wait on the one warm-up task, never start their own, and give up with a 503 after 30 seconds.
  - A failed warm-up is reported, not retried.
  - Tested in [`tests/test_lifecycle.py`](../example/tests/test_lifecycle.py).

## 2. A credential under a name the host doesn't use

- **Symptom:** the API fails to start with an authentication error, though the password is right. ([helpdesk-copilot #83](https://github.com/dpelezo/helpdesk-copilot/issues/83))
- **Cause:** the deploy guide said to set `NEO4J_USER` to `neo4j`. Newer AuraDB instances use the instance ID as the username, and the host's credentials file calls it `NEO4J_USERNAME`.
- **Prevented by:** this template has no Neo4j, but the lesson applies to any database. Use the variable the host itself provides. [deploy.md](deploy.md) sets `DATABASE_URL` as a reference to Railway's own Postgres variable (`${{Postgres.DATABASE_URL}}`), not as a URL assembled by hand. `/ready` shows the startup error, without the password, so a wrong value shows up on the first check.

## 3. Idle connections that the network drops

- **Symptom:** the demo works, then a request about ten minutes later fails with `OperationalError`. ([helpdesk-copilot #84](https://github.com/dpelezo/helpdesk-copilot/issues/84))
- **Cause:** each Postgres store opened one connection at startup and kept it forever. Once the network or the database dropped it, every later request failed, because nothing reconnected.
- **Prevented by:** [`app/db.py`](../example/app/db.py).
  - One pool for the process.
  - A connection is checked with `SELECT 1` before it's handed out, so a dead one is replaced first.
  - Idle connections retire after 240 seconds, and every connection after 30 minutes.
  - [`tests/test_postgres.py`](../example/tests/test_postgres.py) terminates every pooled connection from the server side and checks the next request still succeeds.

## 4. A checkpointer closed as soon as startup returned

- **Symptom:** `PoolClosed: the pool 'pool-3' is already closed`, at the first checkpoint read after startup. ([helpdesk-copilot #85](https://github.com/dpelezo/helpdesk-copilot/issues/85))
- **Cause:** the checkpointer was opened inside an `AsyncExitStack` held in a local variable. When setup returned, Python garbage-collected the stack, and the async-generator finaliser closed the pool it held. The first diagnosis, an idle drop (trap 3), was wrong. Both fixes were needed.
- **Prevented by:** the pool and the checkpointer live in a module-level `Runtime` in [`app/runtime.py`](../example/app/runtime.py); the postgres recipe ([`app/db.py`](../example/app/db.py)) opens them in warm-up and closes them at shut-down. They are opened by the lifespan and closed only when it ends. The integration test checks that the pool is still open after warm-up and that a `/chat` after it reads and writes checkpoints.

## 5. Tracing set up only in scripts, never in the app

- **Symptom:** spans are created, but none ever reach Langfuse, whatever keys are set. ([helpdesk-copilot #86](https://github.com/dpelezo/helpdesk-copilot/issues/86))
- **Cause:** `tracing.setup()` was only called by the eval scripts. The API never set up an exporter.
- **Prevented by:** the tracing recipe in [`app/tracing.py`](../example/app/tracing.py): the lifespan in [`app/main.py`](../example/app/main.py) calls its `startup()` hook before warm-up and its `shut_down()` hook when the app stops.
  - `setup()` runs at startup and logs `tracing to <host>` or `tracing off`.
  - `shutdown()` flushes queued spans when the app stops.
  - A second startup in the same process replaces the exporter instead of adding one, so spans are never sent twice.
  - [`tests/test_tracing.py`](../example/tests/test_tracing.py) runs the app's real startup and shutdown, and checks that a chat's spans were exported by the time the app stopped, in one trace.
