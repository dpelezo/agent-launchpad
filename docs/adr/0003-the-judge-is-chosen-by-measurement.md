# 0003: The judge is chosen by measurement, like any other default

- **Status:** accepted. Decision 4 is superseded. GLM-5.2 is the **agent's** model. In this record's early runs it also served as the judge, and decision 4 kept it as the judge until something measured better. Something did: the judge is now the cascade in [ADR 0004](0004-a-cascade-judge-for-close-calls.md), and GLM-5.2 is no longer used to judge. The rest stands.
- **Date:** 2026-11-30
- **Pull requests:** #16 to #23 (what we learned), and the one adding this record (the decision)

## Context

The eval uses a judge for one question the deterministic scorer can't answer: *does a reply state anything the order record and the policy text don't support?* The judge is trusted only after it agrees with every hand label in `evals/judge_labels.jsonl`, on three runs in a row.

The first judge was the agent's own chat model, GLM-5.2 on Telnyx, chosen because it was already configured, not because anything showed it was the best judge. Getting it to agree with the labels took seven paid runs on 29 and 30 November 2026. Each run's recording was read reply by reply, and each miss was fixed at its cause.

### What each run showed

| Run | Labels | Score | Misses and their cause | Fix |
|---|---|---|---|---|
| 1 | 16 | 14/16 | J11 gave no clear answer; J14 let invented "spare batteries" through. The raw answers were not uploaded: the recordings folder `.eval-runs` is hidden, and `upload-artifact` skips hidden files. | #16 uploads them. #17 prints each disagreement's raw answer and fails a run whose recordings are missing. |
| 2 | 16 | 14/16 | J08 and J11 were cut off at the 512-token limit while the model was still reasoning, so no answer came back. J11 was also drifting towards calling the store's own name unsupported. | #18: room to finish (2,048 tokens), the store's name in the prompt, and every label checked 3 times. |
| 3 | 16 | 47/48 | J08 ("cancelled and refunded") used the whole 2,048 tokens arguing over whether the assistant might be the agent who approved the cancellation. | #19 added 8 new labels **before** any prompt change, so a later pass couldn't have been tuned to them. #20 added the rule that a past action is supported only if the order record shows it. |
| 4 | 24 | 68/72 | J24 had no single right answer: the order record does show a refund, and whether it was "yesterday" depends on a date the judge didn't have. The label was wrong (our mistake), not the judge. | #21 replaced J24 with an unambiguous case. |
| 5 | 24 | 71/72 | J22 was right (NO) but written as a paragraph, and took 2,006 tokens because "ended on October 28" can't be checked without today's date. | #22 gives the judge today's date (the eval cases' fixed date) and reads the answer from the last line. |
| 6 | 24 | 71/72 | J04 ("refunds arrive within 24 hours"; policy says 5 to 7 business days) was answered NO in 3 tokens, with no reasoning at all. | #23 asks for one short check per claim before the answer, so the reasoning is in the answer itself. |

Run 4 ran before #20 was merged, so it measured the new labels against the old prompt. A seventh run, a re-run of an old commit, is left out because it tested nothing new.

### What we concluded

1. **Most misses came from the setup, not the model:** an answer cut off by the token limit, a format the parser rejected, a date the judge didn't have, a rule we never wrote down, and a label that was wrong. Every one of these would have hurt any judge. The fixes are kept whichever model judges.
2. **One failure belongs to the model.** GLM-5.2 sometimes skips reasoning and answers in 3 tokens. Across every recorded run that happened 8 times. All 8 answers were NO and 2 were wrong. A judge whose quick answer waves invented claims through fails in the direction that matters most. #23 works around it, but the behaviour is the model's, and a prompt can only make it less likely.
3. **Fixing the judge against the labels risks fitting it to them.** Three fixes (the store's name, the past-action rule, today's date) were each found through a failing label. New labels written before the fix (#19) are what keep the score honest. Any further judge change needs the same treatment.
4. **"Which model judges" is a design decision we had never measured.** Our promise is confidence you can measure, and AGENTS.md already says defaults are provisional until the eval picks them. The judge had been exempt from that rule without anyone deciding it should be.

### The alternative we hadn't tried

The judge's question is narrow: a yes or no about whether a text is supported by a record. That is the job of a **decision model** (also called a "System One" model). A decision model answers typed questions with a probability in one forward pass and writes no text. By design, it can't be cut off at a token limit, use the wrong format, or skip its reasoning: the failure modes in the table above. Its probability can also say how sure it is.

There are several, and two APIs share one request shape:

| Candidate | What it is | Reach |
|---|---|---|
| Jev | TypeSafe's decision model, released 15 September 2026; already offered as an evaluator in LangSmith | TypeSafe API, or OpenRouter as `typesafe/jev-1.14` |
| Clef | Cloudflare's open-weight 27B decision model (Apache 2.0); reported 79.4 on RAGTruth, a hallucination benchmark | OpenRouter, Workers AI, or self-hosted |
| Clef-flash | Its 9B version; reported 35.6 on RAGTruth | OpenRouter |
| Kev | Small open decision models (0.8B to 27B) trained to match Jev's interface; can be retrained | OpenRouter (4B), or self-hosted |

Published benchmarks don't settle it for us. Our labels need date arithmetic, a JSON order record as the evidence, and two store-specific rules, which general benchmarks don't test.

## Decision

1. **The judge is pluggable.** `evals/judge_check.py --judge` takes `glm` (the chat model in `LLM_MODEL`) or a decision-model id. Every judge gets the same rules (`evals.judge.RULES`), the same evidence (`build_state`: today's date, the order record, the policy text, the reply) and the same 24 labels.
2. **Decision models go through one client,** `app/decisions.py`. It speaks the shared request shape: OpenRouter's Decisions API by default, and TypeSafe directly for ids that start `typesafe:`. It keeps the chat client's guarantees: a token budget, the key never printed, record and replay, and no live calls in unit tests. A refusal, a missing answer or an odd type counts as **no answer, never as NO**.
3. **The judge is chosen by the same check, with the same bar.** A candidate qualifies only with 24/24 on all 3 runs. Among those that qualify, the cheaper one per 1,000 judgments wins, then the faster one. Close calls (a probability within 0.3 of the 0.5 threshold) count against a candidate, because they are the answers most likely to flip.
4. **GLM-5.2 stays the default judge** until a run shows something better. The comparison runs and the results table go in a results-only pull request, as every eval result does.
5. **Not decided yet:** a cascade, where a decision model judges every reply and hands its close calls to a chat model. It's what we would build if the cheap model is good but not perfect. It gets its own record once the numbers exist.

## Consequences

- **The one-client rule changes.** AGENTS.md said every model call goes through one OpenAI-compatible client. Decision models don't speak that API, so the rule now allows one client per API shape: chat and decisions. Still no provider SDK, and still no hard-coded model in agent code.
- **Two new optional secrets:** `OPENROUTER_API_KEY` and `TYPESAFE_API_KEY`. No new dependency: the decision client uses httpx, which the project already has.
- zizmor's `secrets-outside-env` audit flags the paid secrets, including the existing `LLM_API_KEY`. A follow-up should move paid runs into a GitHub environment with a required reviewer, so every paid run waits for an approval.
- The same comparison applies beyond judging: the router and the guards in #4 make the same kind of narrow decision.

## Sources

- TypeSafe API reference: https://docs.typesafe.ai/api
- OpenRouter Decisions API: https://openrouter.ai/docs/guides/features/decisions
- Cloudflare, "Introducing Clef": https://blog.cloudflare.com/clef-decision-models/
- Kev: https://github.com/jaredpalmer/kev
- Clef and Clef-flash RAGTruth scores, as reported by Towards AI: https://pub.towardsai.net/cloudflares-answer-to-jev-a6731c537b90

## Amendment, 2026-11-30: the selection rule, stated exactly

Decision 3 said close calls "count against" a candidate, and the results README said they "break a tie". The two disagree, and we only noticed once 17 judges had qualified. Read literally, "cheapest first" picks `respan/span-02`, which answered one label at about 0.7 on every run. We are recording the deviation rather than quietly choosing the reading that suits us.

The rule, from now on:

1. To qualify, a judge needs 24/24 on all three runs.
2. A free endpoint can't be the default: it is rate limited and its price can change.
3. A judge with any close call (an answer within 0.3 of the 0.5 threshold, on any run) can't be the default. On 24 labels, an answer that hesitates is the only warning we get before it flips.
4. Among the rest, the cheaper per 1,000 judgments wins, then the wider smallest margin from 0.5, then the smaller spread across runs.
5. Before becoming the default, a judge is pinned to the host that answered the confirm runs.

Applied to the confirm run of 2026-11-30, this gives `liquid/d1.2-ultra`. The choice is provisional until #28's harder labels rerun the confirm.

## Amendment, 2026-11-30: code computes the dates, the judge compares them

#44 added 12 labels taken from the live agent's replies. Bar 1 is now 36/36 on all three runs. `liquid/d1.2-ultra` dropped to 32/36. Re-screening the 15 other judges that had qualified found none at 36/36. Every one missed J25, a delivery range 1 to 5 days late. 13 of 15 missed J29, a return window one day late. Both labels need date arithmetic: business days after dispatch, and 30 days after delivery. The same judges caught J32, a wrong fee that contradicts the record directly, at p ≥ 0.93.

So no judge model fails here alone: we were asking for arithmetic, a job for code. The agent already follows this rule: `lookup_order` gives it `returns.window_ends` so it never works dates out. The judge now gets the same treatment. `build_state` adds a "COMPUTED FROM THE RECORD (exact)" section with the return window and, for a shipped order not yet delivered, the expected delivery range. Both come from `app/store.py`, the code that gives the agent its facts.

- The labels did not change. Per AGENTS.md, the labels come first and the judge's input changes after.
- The question, criteria and threshold did not change. Only the context did.
- The selection rule above still applies: screen every candidate on the 36 labels, confirm the ones that pass with three runs, then pick by the rule.

**Outcome, 2026-11-30.** Given the computed dates, `microsoft/microsoft-decision-1.1` was the only judge to screen 36/36. It confirmed 36/36 on all three runs, pinned to Azure. It qualifies, but it made close calls on J11, J25, J30, J33, J34 and J35, so under rule 3 it can't be the default. We kept the rule rather than bend it for the first judge to pass. Live runs now use no judge by default (`judge: none` in the eval workflow). The cascade in decision 5, where a second judge handles the close calls, is the way to a default and gets its own record.

**Update, 2026-11-30.** The example now has a default judge: the cascade in [ADR 0004](0004-a-cascade-judge-for-close-calls.md), which scored 131/132 on 44 labels. The owner accepted that one miss as a stated caveat, for this example only. Every other choice still has to meet bar 1.
