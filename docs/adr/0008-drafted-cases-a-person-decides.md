# ADR 0008: A coding agent drafts eval cases; a person approves each, and a hash picks the split

- Status: accepted
- Date: 2026-12-05

## Context

Writing eval cases is the step most teams skip (#36). A coding agent can draft them quickly, but drafted cases can come out too easy, ambiguous, or written to pass, and an agent that picks which split a case joins can steer the held-out set.

## Decision

- **Drafting:** a coding agent drafts, following `evals/DRAFTING.md` (and the `eval-draft` skill). The `agent-launchpad` CLI never calls a model. Sources: real failures and tickets first, then an interview. Every batch includes cases where the agent must not act.
- **The queue:** drafts wait in `evals/cases/drafts.jsonl`. Each carries the case, a second expected outcome written independently, a reference reply and a deliberately wrong reply.
- **Checks, with no model:** `evals.drafts check` runs both replies through the real scorer. The reference must pass and the wrong reply must fail, so the case can tell right from wrong. It checks the case against the store, and compares the two expected outcomes. A disagreement on route, order or citations marks the case ambiguous for the person to decide; it is never reconciled by the agent.
- **Approval:** only `evals.drafts review`, run by a person, moves a draft into a split. A broken draft can't be approved.
- **The split:** a fixed SHA-256 hash of the normalised message decides, even to `tuning` and odd to `heldout`, with the next id in that split. Nobody chooses, so nobody can steer a case.

## Consequences

- New cases arrive in their own pull request, as every eval change does.
- The hash doesn't balance a small batch. `tests/test_cases.py` requires held out to be at least as large as tuning, so a batch that lands mostly in tuning fails that test. Fixing it means writing more held-out cases, never moving one by hand.
- The trace-driven queue (#11) can feed the same file later.
