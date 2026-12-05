# Adapting the example to your own agent

The [example](../example/) is a support agent for a fictional store. This guide is about the part worth keeping when you build something else: the measurement loop that took it from 9/16 to 18/19 on tuning cases and 17/19 on held-out cases it had never seen (see [the results log](../example/evals/results/README.md)).

Until `agent-launchpad create` exists (Milestone 3), generate a project from the repo root: `python tools/generate.py --recipes postgres,guards --out ../my-agent` (`--list` shows the recipes). Or copy `example/`, which has every recipe. Everything below is relative to the new project.

## 1. Replace the world

The agent only knows what you give it, so start with the data, not the prompt.

- **Records and rules.** [`data/store.json`](../example/data/store.json) holds the policies (each with an id like `P-RETURN-WINDOW`, a title and a text) and the records the agent can look up. Swap both for your own domain: tickets, accounts, bookings, whatever your agent answers about. Make all of it fictional. Real names, emails or company data never go in the repo.
- **Tools.** [`app/store.py`](../example/app/store.py) holds the lookup, and the `TOOLS` list in [`app/agent.py`](../example/app/agent.py) describes it to the model. Keep the shape: the model asks, and code decides what it may see. In the example, the customer's email comes from the session and never from the model.
- **Routes.** A route is the kind of answer a message needs (`order_status`, `policy`, `needs_approval`, `out_of_scope` and so on). They're defined twice, in `evals/schema.py` and in `app/agent.py`, and both must match. Keep the list short. Every route is a decision the scorer checks.

## 2. Write the cases before the agent

Write the eval first, from the data alone, before any agent has answered.

- **Two splits, then a third.** `evals/cases/tuning.jsonl` is what you tune against. `evals/cases/heldout.jsonl` is never tuned against and runs once per finished change. Keep held-out at least as large as tuning. `regression.jsonl` starts empty and fills up as held-out sets retire (step 5).
- **One case per line.** Each case has `id`, `input` (`message`, `email`, `today`), `expected` and `note`. `expected` has these fields:
  - `route`;
  - `order_id`, the record it must look up;
  - `facts`: strings the reply must contain. A list inside the list means "any of these spellings", such as `["December 8", "2026-12-08", "Dec 8"]`;
  - `citations`: the policy ids it must cite;
  - `must_not`: strings that must not appear.
- **Fix the date.** Give every case a `today`, so date answers don't change when you rerun next month.
- **`must_not` matches substrings, case-insensitively.** "UPS" also matches "groups". Prefer a tracking number or a full phrase.
- **Use the `note`** to say why the case exists and what the right answer is. It's what a reviewer reads when the case fails.
- **The baseline sets the floor.** [`evals/baseline.py`](../example/evals/baseline.py) answers with rules and no model. Take its keywords from your policy titles only, and never add one because a case failed: that tunes the floor against the test. Run it first. It's free:

  ```bash
  uv run python -m evals.run --split tuning
  uv run python -m evals.run --split heldout
  ```

Cases, labels, store data and the scorer change only in their own pull request, never in the one with the code they measure.

## 3. Run the agent

Set `LLM_MODEL` and `OPENROUTER_API_KEY` (or `LLM_BASE_URL` and `LLM_API_KEY` for another OpenAI-compatible endpoint). Paid runs happen on GitHub, started by hand, each with a token budget: **Actions → eval → Run workflow**, or:

```bash
gh workflow run eval.yml -f task=agent -f split=tuning -f runs=3 -f token_budget=200000
```

Every paid run uploads its result JSON and a recording of every model reply. Keep both. `evals.compare` reads the JSON, and `evals.rescore` replays the recording for free when a case or the scorer changes.

For scale: in this project a 19-case tuning run, 3 runs each with the judge, used about 157,000 tokens and $0.006 of judge calls.

## 4. Choose a judge on your own replies

Deterministic checks catch wrong routes and missing facts. They don't catch a reply that makes up a promise. In the example, the same agent scored 16/16 on held-out by the checks and 14/16 once a judge read the replies.

The example's default judge was chosen on the example's replies, so it proves nothing about yours. Follow [Choosing a judge for your agent](../example/README.md#choosing-a-judge-for-your-agent):
1. Write hand labels from your own agent's replies.
2. Screen candidate judges once.
3. Confirm the survivors over three runs.
4. Pin the host that answered.

Write new labels before you change a judge's rules, never after ([ADR 0003](adr/0003-the-judge-is-chosen-by-measurement.md)).

## 5. Change one thing at a time

The loop, for every change:

1. **Name the failure.** Point to the cases that fail today and quote the reply. If no case shows the problem, write one first, in its own PR, and check that it fails.
2. **Make one change.** Prompt, code or data, behind a unit test that uses recorded replies, never a live model.
3. **Run tuning, then compare case by case:**

   ```bash
   uv run python -m evals.compare before.json after.json
   ```

   It lists what was fixed and broken, with a paired test. Totals alone can hide a fix and a break that cancel out.
4. **Explain every movement.** Each case that moved is one of:
   - caused by the change, where the reply shows how;
   - run-to-run variation, where the change doesn't touch that case;
   - a case or label gap, which is fixed in its own PR.
5. **Run held-out once**, when the change is finished. If tuning rose and held-out fell, the change fitted the tuning cases. In the example, #87 was the best on tuning (15/16) and dropped held-out from 14/16 to 11/16, so it wasn't merged.
6. **Retire held-out when it has shaped what you tune.** Once a held-out result has decided something, move the set to `regression.jsonl` and write a fresh one. The example did this three times.

Report every score with its 95% interval. With 19 cases, intervals are wide, and two runs whose intervals overlap may not differ at all.

## 6. Give the model facts, not arithmetic

If code can work something out, compute it in code and hand the model the answer. The example's lookup returns:
- the return window;
- the expected arrival dates;
- the refund due dates;
- whether the record shows a refund at all.

Each fact names the policy it comes from, so the model can cite it. When the model worked an arrival date out itself, it got it wrong in 2 of 3 runs (T18 on #89). Once code computed the dates, every date was right in every run.

Give the judge the same computed facts ([`evals/judge.py`](../example/evals/judge.py), `computed_dates`). No judge model passed labels that needed date arithmetic.

## 7. Decide when to stop

Each run turns up a new edge case, so tuning has no natural end. Write a stop rule down before the last runs, for example:

- **The change ships** if no tuning case it doesn't target breaks, and no held-out failure is caused by it.
- **Each kind of miss gets one attempt.** If it doesn't move, it goes into a known-limitations table with where it shows up and what a fix would take.
- **After that, the agent is frozen.** New tuning starts only from a new failure, recorded as a case first.

The example's rule and its [known limitations](../example/evals/results/README.md#known-limitations) are in the results log.

## Checklist

- [ ] Fictional data and policies in `data/store.json`; no real personal or company data.
- [ ] Routes match in `evals/schema.py` and `app/agent.py`.
- [ ] Tuning and held-out cases written before the agent, held-out at least as large as tuning.
- [ ] Baseline run on both splits, keywords from policy titles only.
- [ ] Hand labels from your own replies; the judge chosen by judge-check, with its host pinned.
- [ ] Every change: one PR, a tuning run, `evals.compare`, every movement explained, one held-out run.
- [ ] Held-out retired to regression once it has shaped tuning.
- [ ] A stop rule written down, and a known-limitations table.
