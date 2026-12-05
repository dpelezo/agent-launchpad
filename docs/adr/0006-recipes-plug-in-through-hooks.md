# 0006: Recipes plug into the core through hooks

- **Status:** accepted (2026-12-04)
- **Date:** 2026-12-04
- **Builds on:** [ADR 0001](0001-everything-is-a-recipe.md) (everything is a recipe) and [ADR 0002](0002-example-is-the-golden-output.md) (the example is the golden output)

## Context

ADR 0001 says every piece of a generated project is a recipe with its own files, one wiring step and its own tests. Milestone 1 built those pieces straight into `app/main.py`:
- `warm_up` opened the pool, the checkpointer, the spend ledger and the approvals table;
- `/chat` checked the guards, metered tokens, opened a span and recorded approvals inline;
- the approvals and demo routes sat next to the core's.

To generate a project with only some of them (Milestone 2's gate: every option combination green in CI), each has to come out cleanly. The wiring also has to be a step that `add` can later perform in a repo we didn't write.

Two ways were considered for the wiring:
- **Comment anchors** in core files, where a generator inserts code.
- **A hook registry**, where the core calls the same hooks on every listed recipe.

## Decision

- **The core** is the agent, the store, the model client, `app/runtime.py` (what the process holds and how it starts and stops), `app/telemetry.py` (spans, through the OpenTelemetry API only), `/health`, `/ready` and `/chat`. It names no recipe.
- **A recipe** is one `Recipe` object (`app/hooks.py`) in its own module. It overrides only the hooks it needs:

  | Hook | When | Used by |
  | --- | --- | --- |
  | `routes()` | when the app is built | approvals, demo |
  | `startup()` | at process start, before warm-up | tracing |
  | `warm_up(runtime)` | in the background warm-up task, in list order | postgres, guards, approvals |
  | `shut_down(runtime)` | when the app stops, in reverse order | postgres, guards, approvals, tracing |
  | `wrap_model(model)` | when the agent is built | guards (metering) |
  | `before_chat(chat)` | before the model is called; may refuse with `HTTPException` | guards |
  | `around_chat(chat)` | an async context around the answer, exited even when it fails | guards |
  | `after_reply(chat)` | after a reply, before it's returned | approvals |

- **The wiring step** is one line in `app/recipes.py`: the generated list of recipes, in the order their hooks run. That order is a rule, not a detail:
  - postgres comes first, so the recipes after it can use the pool in their warm-up;
  - guards comes before approvals.
- **Shared slots:** recipes share state only through the core's `Runtime`. That means `pool` (typed by a small `ConnectionPool` protocol, so no recipe imports psycopg types from another) and `checkpointer`. A recipe keeps its own state on its own object, such as the guards' ledger and the approvals store.
- **Spans** are created through the OpenTelemetry API by the core and by any recipe. Without an exporter they are no-ops. So the tracing recipe is only the exporter, its setup and its flush, and other recipes never depend on it.

## Consequences

- **Removing a recipe** is deleting its module and its line in `app/recipes.py`. Approvals needs postgres, because it pauses graphs in the checkpointer. That requirement goes in each recipe's manifest when the generator arrives (Milestone 2, next PR).
- **Behaviour didn't change.** Every test passes, with only tests that reached into moved internals updated: the guards' ledger is on `guards.RECIPE` rather than the runtime, and the warm-up wait lives in `app/runtime.py`.
- **`opentelemetry-api` is a direct core dependency.** It was already installed, through LangChain.
- **A new recipe adds a hook only when no existing one fits,** and that means amending this record.

## Alternatives considered

- **Comment anchors in core files.** Rejected. Inserting code makes every core file a merge target for `update`, and `add` would have to find anchors in code we didn't write.
- **FastAPI middleware for guards and tracing.** Rejected. Middleware sees bytes, not the chat. The guards need the parsed request and the reply, and they must run before the agent's dependency waits for warm-up.
