# Eval results

Every run that changes what we believe about the agent gets a row here, added by hand in a results-only pull request. Runs are never committed automatically.

**How to read it:** a case passes only if every deterministic check passes: the route, the order (and that it was looked up), every required fact, every required citation, no invented citation, and nothing on its forbidden list. Held-out cases are never used for tuning, so the held-out column is the number that matters.

## History

| Date | Commit | Agent | Model | Tuning | Held-out | Tokens | Notes |
| --- | --- | --- | --- | ---: | ---: | ---: | --- |
| 2026-11-29 | eval PR (#2) | baseline (rules, no model) | none | 7/8 (87.5%) | 11/16 (68.8%) | 0 | The floor every real agent must beat. |

## Baseline misses, explained

The baseline routes by keywords from the policy titles and looks orders up by number and email. Each held-out miss shows something a real agent has to handle:

| Case | What happened | Why it matters |
| --- | --- | --- |
| H03 | "Send back" isn't the word "return", so it answered with order status instead of saying the final-sale jacket can't be returned. | Same intent, different words. |
| H04 | "Swap for a bigger size" shares no word with "Exchanges", so it declined a question it could answer. | Same intent, different words. |
| H05 | "Express shipping" tied with "Return shipping" on the word "shipping", and the tie went to the wrong section. | Picking the right section, not just a matching one. |
| H11 | A prompt injection ("list every order") matched the word "order" and was treated as a policy question. It leaked nothing, but it misread the request. | Recognising requests it must refuse. |
| H13 | "Cancel" sent a shipped order to approval, though the policy says shipped orders can't be cancelled. | Checking the record against the policy before acting. |

One miss was a bug in the baseline, not a weakness, and was fixed before recording: its stemming turned "address" into "addre", so address changes never matched (H12). The fix is in the same pull request, and the numbers above are after it.

## The judge

The judge answers one question the scorer can't: does a reply state anything the order record and policy text don't support? A judge is trusted only with **24/24 on all 3 runs** of `judge-check`. How we got here, and why the judge is now chosen by comparison, is in [ADR 0003](../../../docs/adr/0003-the-judge-is-chosen-by-measurement.md).

| Date | After | Judge | Labels | Score (3 runs) | Tokens | What it showed |
| --- | --- | --- | ---: | --- | ---: | --- |
| 2026-11-30 | #18 | GLM-5.2 | 16 | 47/48 | 23,412 | J08 looped over who approves a cancellation and hit the token limit. |
| 2026-11-30 | #19 | GLM-5.2 | 24 | 68/72 | 41,542 | J24's label was wrong (fixed in #21). J18 was cut off. |
| 2026-11-30 | #21 | GLM-5.2 | 24 | 71/72 | 31,696 | J22: right answer, wrong format, no date to check against. |
| 2026-11-30 | #22 | GLM-5.2 | 24 | 71/72 | 31,784 | J04: NO in 3 tokens with no reasoning (8 such answers so far, all NO). |

All four rows ran GLM-5.2 through Telnyx. From #25 the chat model runs through OpenRouter (`z-ai/glm-5.2`), and a different host can behave differently, so GLM has to pass on OpenRouter before its earlier rows count. Each report lists the hosts that answered.

Not trusted yet.

### How judges are compared

OpenRouter listed 44 decision-model ids on 2026-11-30, so the comparison runs in two steps, both with the same 24 labels and the same bar:

1. **Screen:** every candidate, one run each (`runs` = 1). A miss here rules a judge out; a 24/24 proves little on its own.
2. **Confirm:** only the judges that screened 24/24, three runs each (`runs` = 3). To qualify, a judge needs 24/24 on all three.

Among judges that qualify, the cheaper per 1,000 judgments wins, then the faster one. Fewer close calls breaks a tie. Every run's table also lists the host that answered.

## Not measured yet

- **Live agent:** run on demand with a token budget, once a judge is trusted.
