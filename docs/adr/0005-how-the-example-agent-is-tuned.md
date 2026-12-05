# 0005: How the example agent is tuned: rotate held-out, compute facts in code, stop by rule

- **Status:** accepted (2026-12-04)
- **Date:** 2026-12-04
- **Builds on:** [ADR 0003](0003-the-judge-is-chosen-by-measurement.md) and [ADR 0004](0004-a-cascade-judge-for-close-calls.md), which choose the judge. This record is about the agent the judge scores.
- **Evidence:** #59, #74, #77, #87, #88, #89, #90, #93, #94, and the History table in `example/evals/results/README.md`

## Context

These three rules grew up in issues, pull requests and the results log, and AGENTS.md states the first as a one-line rule. None of them had a design record. They're the part of the example most worth copying, so they get one here.

The example agent was tuned from 9/16 to 18/19 on tuning cases (#76 to #94). Three problems came up on the way, each more than once.

1. **A held-out set stops being held out once it has steered a decision.**
   - H01–H16 was run three times and shaped what was tuned (#59).
   - H17–H32 chose between #77 and #87: #87 scored 15/16 on tuning but 11/16 on held-out, against 14/16 for #77 alone, so #87 wasn't merged.
   - H33–H50 found a regression in #90 (H41) that the next change was aimed at.

   After each of these, a held-out score no longer measured unseen cases.
2. **The model was unreliable at anything code can compute.** When the agent worked an arrival date out itself, it was wrong in 2 of 3 runs (T18 on #89). No judge model passed labels that needed date arithmetic either (ADR 0003, amendment of 2026-11-30).
3. **Tuning had no end.** Each run turned up a new edge case, and the remaining misses kept changing shape. A small set can't tell a 1-in-3 miss from noise, and each extra round of fixes costs paid runs and fits the tuning cases a little more.

## Decision

1. **Held-out sets retire.** Once a held-out result has decided something (which change to merge, or what to tune next), the set moves to the `regression` split and a fresh set is written. The fresh set comes from the policies and new fictional records only, before any agent sees it, and is at least as large as tuning. If a held-out miss needs fixing, it's copied as a tuning case on a new record (T19 for H41), never tuned on directly. The example has rotated three times: H01–H16, H17–H32 and H33–H50 are now regression, and H51–H69 is held out.
2. **Facts that code can compute come from code.**
   - `lookup_order` returns the computed facts:
     - return eligibility and window;
     - whether an order can still change;
     - the expected arrival dates;
     - the refund due dates;
     - whether the record shows a refund at all.
   - Each fact names the policies it comes from, so the agent can cite them. The prompt tells the agent to use these facts instead of working dates out (#49, #90, #94).
   - The judge gets the same computed facts (`computed_dates`).
   - After #90, every date was right in every run.
3. **Tuning stops by a rule written before the last runs** (results README, "When tuning stops"):
   - A change ships if no tuning case it doesn't target breaks, and no held-out failure is classified as caused by it.
   - Each kind of miss gets one attempt. What doesn't move goes into a known-limitations table, with where it shows up and what a fix would take.
   - After the final change (#94) the agent is frozen. New tuning starts only from a new failure, recorded as a case first.

## Consequences

- **Held-out scores are comparable only within one set.** The baseline scored 11/16, 8/16, 9/18 and 8/19 on the four sets. That isn't the baseline getting worse: later sets were written after seeing how agents fail. Every score names its set.
- **Each rotation costs an eval PR:** new records, new cases and a baseline run, kept apart from the code they measure. The example spent three.
- **Moving a fact into code can nudge the model elsewhere.** #90's `window_passed: false` led the agent to say a refund "has not yet been issued" when the record was silent (H41). Held-out caught it, and #94 added `refund_in_record`. Each new computed field needs a held-out run, like any other change.
- **The agent ships with known misses.** #94 ended at 18/19 on tuning and 17/19 on H51–H69, with five rows of known limitations. The alternative, tuning until every case passes, would fit 19 tuning cases and say little about the next 19.

## Alternatives considered

- **Keep one held-out set and run it less often.** Rejected: running it less often doesn't undo a decision it has already made.
- **Tune on held-out misses directly.** Rejected: this is the leak the split exists to prevent.
- **A prompt rule against date math.** Already in place on #89 ("instead of working dates out yourself"). With no computed arrival date to use, the model still counted one itself and got T18 wrong in 2 of 3 runs. A prompt can make an arithmetic mistake less likely. Code makes it impossible.
- **Stop at a target score.** Rejected: on 19 cases a target like 95% is one case, and the 95% interval at 18/19 still runs from 75% to 99%. A rule about what kind of change ships is easier to keep honest than a number.
