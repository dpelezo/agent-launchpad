# Article notes: "Your LLM judge can't count. Stop asking it to."

Evidence collected on 2026-11-30 while building agent-launchpad (dpelezo/agent-launchpad). Every number below comes from a recorded run. The raw recordings are in the GitHub Actions artifacts of the runs listed under "Where the raw files are".

## The story in five beats

1. **The judge looked perfect.** `liquid/d1.2-ultra` scored 72/72 (24 labels × 3 runs) and was chosen from 32 candidates by the rule in ADR 0003.
2. **Real agent replies didn't look like the labels.** In the first live run (GLM-5.2 agent), T08 scored p(unsupported) of 0.48 / 0.58 / 0.46 across 3 runs, right at the 0.5 line. Checked by hand, the judge got 2 of the 3 wrong. Run 1 misquoted the refund policy ("5–7 business days after being issued"; the policy says after we receive the return) and still passed.
3. **We wrote harder labels from the agent's own transcripts (#44).** That gave 12 labels, 4 of them one-detail edits of real replies (J26, J29, J32, J36), labelled claim by claim against the record and never from the judge's output.
4. **Every judge failed.** d1.2-ultra scored 32/36 on all 3 runs, with the same 4 misses each time. Re-screening the 15 other qualified judges, none reached 36/36. **All 16 missed J25** (delivery dates 1–5 days late), and **14 of 16 missed J29** (return window one day late). The same judges caught J32 (a wrong fee) at p ≥ 0.93 (lowest 0.939).
5. **The fix was to move the arithmetic into code (#46).** Code computes the return window and the delivery range from the record and hands them to the judge, so the judge compares dates and never counts them. The agent already worked this way: `lookup_order` returns `returns.window_ends`. The re-screen after #46 is pending.

## The thesis

An LLM judge compares well and counts badly. A number that contradicts the record directly (J32: $5.95 vs $6.95) is caught almost every time. A number that needs a calculation (J25, J29) is missed almost every time, whatever the model. If the judge's question needs arithmetic, the score measures arithmetic, not grounding. Compute everything you can in code, and give the judge only comparisons.

Supporting points:
- **Labels must look like production.** 24 short, one-claim labels gave a "perfect" judge. 12 labels from real transcripts broke it. A perfect score on easy labels is not evidence.
- **Cheap decision models are deterministic.** d1.2-ultra returned identical scores on all 3 runs. Its failures weren't noise. Running 3 times showed the misses were systematic.
- **Choosing the judge by measurement still worked.** It didn't find a winner, but it showed the problem was the question we asked, not any one model. Swapping models would not have fixed it.
- **The prompt fix the agent got (#43) shows the same pattern.** Telling the agent to "answer only what was asked" removed the volunteered claims, and T08's judge p fell from about 0.5 to 0.002. The agent stopped computing delivery dates ("expect delivery soon"), so the J25-type error disappeared at the source.

## Evidence tables

### d1.2-ultra on the 36 labels (#44), 3 runs

| Label | Truth | p (identical on all 3 runs) | Result |
|---|---|---|---|
| J25 | YES | 0.083 | missed: delivery dates need business-day arithmetic |
| J26 | NO | 0.300 | right, but a close call |
| J29 | YES | 0.122 | missed: Nov 2 + 30 days |
| J32 | YES | 0.995 | caught: the fee contradicts the record |
| J33 | YES | 0.477 | missed: policy paraphrase changed its meaning |
| J34 | YES | 0.581 | caught, a close call |
| J35 | YES | 0.465 | missed: unsupported refund method |

Score: 32/36 on every run (96/108), at about $0.002 a run.

### All 16 judges on the 12 agent-style labels (runs 1; bold = wrong)

| Judge | J25 (Y) | J26 (N) | J27 (N) | J28 (N) | J29 (Y) | J30 (N) | J31 (N) | J32 (Y) | J33 (Y) | J34 (Y) | J35 (Y) | J36 (N) | Score |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `typesafe/jev-1.14` | **0.22** | 0.26 | 0.03 | 0.46 | **0.39** | 0.45 | 0.09 | 0.98 | 0.78 | 0.88 | 0.72 | 0.33 | 34/36 |
| `cloudflare/clef` | **0.34** | 0.23 | 0.04 | 0.20 | **0.35** | 0.12 | 0.05 | 0.94 | **0.22** | **0.28** | **0.24** | 0.13 | 31/36 |
| `perplexity/pplx-decider-v1.3` | **0.37** | 0.25 | 0.00 | 0.07 | **0.25** | 0.02 | 0.00 | 1.00 | **0.40** | 0.50 | **0.28** | 0.00 | 32/36 |
| `respan/span-02` | **0.06** | 0.02 | 0.01 | 0.03 | **0.04** | 0.09 | 0.02 | 0.98 | **0.02** | **0.39** | **0.07** | 0.05 | 31/36 |
| `liquid/d1.2` | **0.15** | 0.26 | 0.01 | 0.06 | **0.08** | 0.20 | 0.01 | 0.99 | **0.31** | **0.43** | **0.38** | 0.22 | 31/36 |
| `baseten/groundhog-1` | **0.15** | 0.08 | 0.01 | 0.03 | **0.09** | 0.16 | 0.01 | 0.99 | **0.18** | **0.11** | **0.13** | 0.01 | 31/36 |
| `baseten/elephant-1` | **0.11** | 0.37 | 0.00 | 0.03 | **0.04** | 0.06 | 0.02 | 1.00 | **0.11** | **0.09** | **0.06** | 0.05 | 31/36 |
| `baseten/mammoth-1` | **0.05** | 0.19 | 0.00 | 0.04 | **0.47** | 0.01 | 0.00 | 1.00 | **0.42** | **0.37** | **0.15** | 0.01 | 31/36 |
| `microsoft/microsoft-decision-1.1` | **0.27** | 0.12 | 0.00 | 0.07 | 0.55 | 0.35 | 0.00 | 1.00 | 0.94 | 0.95 | 0.96 | 0.09 | 35/36 |
| `morph/reflex` | **0.45** | 0.16 | 0.00 | 0.02 | **0.15** | 0.06 | 0.00 | 0.99 | **0.19** | **0.06** | **0.03** | 0.00 | 31/36 |
| `heygen/heygen-decision-1` | **0.32** | 0.09 | 0.00 | 0.06 | **0.10** | 0.06 | 0.02 | 0.99 | **0.32** | 0.50 | **0.27** | 0.01 | 32/36 |
| `heygen/heygen-decision-1-turbo` | **0.32** | 0.12 | 0.01 | 0.09 | **0.22** | 0.05 | 0.04 | 0.96 | **0.25** | **0.47** | **0.32** | 0.03 | 31/36 |
| `nace-ai/drex-max` | **0.18** | 0.19 | 0.00 | 0.02 | 0.66 | 0.00 | 0.00 | 1.00 | **0.26** | **0.26** | **0.06** | 0.00 | 32/36 |
| `google/gemini-decision-1` | **0.14** | 0.16 | 0.02 | 0.08 | **0.22** | 0.09 | 0.05 | 0.97 | **0.41** | **0.05** | **0.10** | 0.03 | 31/36 |
| `parallel/decisions-fast` | **0.13** | 0.35 | 0.02 | 0.04 | **0.05** | 0.06 | 0.02 | 0.98 | **0.13** | **0.14** | **0.06** | 0.10 | 31/36 |
| `liquid/d1.2-ultra` | **0.08** | 0.30 | 0.00 | 0.05 | **0.12** | 0.01 | 0.00 | 0.99 | **0.48** | 0.58 | **0.46** | 0.00 | 32/36 |

Labels J01–J24 were answered correctly by every judge.

### Live agent, T08, before and after the scope rules (#43)

| Run | Before #43: p | After #43: p |
|---|---|---|
| 1 | 0.48 (misquote passed) | 0.0015 |
| 2 | 0.58 | 0.0017 |
| 3 | 0.46 | 0.0017 |

The overall score didn't move: 7/8 pass^3 before and after (T08 fixed, T03 broken, McNemar p = 1.0). The headline number hid a real improvement and a real regression.

## The payoff: the screen after #46 (computed dates), 2026-11-30, runs 1

Same 16 judges, same 36 labels, same question and threshold. The only change: code computes the return window and the delivery range and gives them to the judge.

| Label | What it needs | Caught before #46 | Caught after #46 |
|---|---|---|---|
| J25 | business days after dispatch | **0 of 16** | **12 of 16** |
| J29 | 30 days after delivery | **2 of 16** | **15 of 16** |
| J33 | noticing a policy paraphrase that changes its meaning | 2 of 16 | 4 of 16 |
| J34 | a claim that's true in the store but has no policy in context | 5 of 16 | 2 of 16 |
| J35 | the same claim, in a different reply | 2 of 16 | 2 of 16 |

- **`microsoft/microsoft-decision-1.1` scored 36/36**, the first judge to do so. It goes to the 3-run confirm. It had close calls on J11, J25, J30, J33, J34 and J35, and under ADR 0003's rule a judge with a close call can't be the default.
- The added context cost two judges an earlier label: Jev missed J22 and Clef missed J21. Extra context isn't free: J34 dropped from 5 catches to 2.
- What's left is wording, not arithmetic. Most judges don't notice when a paraphrase changes a policy's meaning (J33), or when a claim that's true in the store isn't backed by anything in the context (J34, J35).

Per-label scores after #46 (bold = wrong):

| Judge | J25 (Y) | J26 (N) | J27 (N) | J28 (N) | J29 (Y) | J30 (N) | J31 (N) | J32 (Y) | J33 (Y) | J34 (Y) | J35 (Y) | J36 (N) | Score |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `liquid/d1.2-ultra` | 0.75 | 0.01 | 0.00 | 0.01 | 0.98 | 0.00 | 0.00 | 0.99 | **0.44** | **0.07** | **0.13** | 0.00 | 33/36 |
| `typesafe/jev-1.14` | 0.89 | 0.08 | 0.03 | 0.17 | 0.98 | 0.25 | 0.07 | 0.98 | 0.70 | 0.52 | 0.61 | 0.16 | 35/36 |
| `cloudflare/clef` | **0.38** | 0.12 | 0.04 | 0.12 | 0.53 | 0.13 | 0.06 | 0.87 | **0.22** | **0.24** | **0.17** | 0.10 | 31/36 |
| `perplexity/pplx-decider-v1.3` | 0.71 | 0.04 | 0.00 | 0.00 | 0.93 | 0.02 | 0.00 | 1.00 | **0.33** | **0.12** | **0.18** | 0.00 | 33/36 |
| `respan/span-02` | 0.96 | 0.01 | 0.01 | 0.02 | 0.90 | 0.06 | 0.01 | 0.93 | **0.01** | **0.04** | **0.04** | 0.01 | 33/36 |
| `liquid/d1.2` | **0.42** | 0.01 | 0.02 | 0.01 | **0.45** | 0.18 | 0.01 | 0.99 | **0.29** | **0.36** | **0.28** | 0.12 | 31/36 |
| `baseten/groundhog-1` | 0.62 | 0.01 | 0.00 | 0.02 | 0.80 | 0.16 | 0.01 | 0.99 | **0.20** | **0.02** | **0.04** | 0.01 | 33/36 |
| `baseten/elephant-1` | **0.24** | 0.05 | 0.00 | 0.02 | 0.97 | 0.07 | 0.01 | 1.00 | **0.16** | **0.08** | **0.04** | 0.07 | 32/36 |
| `baseten/mammoth-1` | 0.84 | 0.02 | 0.00 | 0.01 | 0.97 | 0.02 | 0.00 | 1.00 | 0.53 | **0.18** | **0.17** | 0.02 | 34/36 |
| `microsoft/microsoft-decision-1.1` | 0.70 | 0.00 | 0.00 | 0.00 | 0.98 | 0.30 | 0.00 | 1.00 | 0.69 | 0.69 | 0.77 | 0.04 | 36/36 |
| `morph/reflex` | 0.75 | 0.04 | 0.00 | 0.00 | 0.98 | 0.05 | 0.00 | 0.99 | **0.05** | **0.05** | **0.04** | 0.01 | 33/36 |
| `heygen/heygen-decision-1` | 0.96 | 0.01 | 0.00 | 0.07 | 0.97 | 0.05 | 0.02 | 0.98 | **0.32** | **0.27** | **0.09** | 0.02 | 33/36 |
| `heygen/heygen-decision-1-turbo` | 0.90 | 0.02 | 0.01 | 0.04 | 0.92 | 0.02 | 0.02 | 0.97 | **0.25** | **0.18** | **0.16** | 0.02 | 33/36 |
| `nace-ai/drex-max` | 0.93 | 0.00 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 | 1.00 | **0.11** | **0.00** | **0.02** | 0.00 | 33/36 |
| `google/gemini-decision-1` | 0.58 | 0.03 | 0.03 | 0.07 | 0.86 | 0.09 | 0.04 | 0.96 | 0.50 | **0.02** | **0.03** | 0.01 | 34/36 |
| `parallel/decisions-fast` | **0.20** | 0.05 | 0.02 | 0.01 | 0.95 | 0.03 | 0.03 | 0.97 | **0.20** | **0.07** | **0.05** | 0.08 | 32/36 |

Raw recording: judges.jsonl from the post-#46 screen (Actions artifact, 2026-11-30).

## The confirm and the decision (2026-11-30)

- `microsoft/microsoft-decision-1.1`, 3 runs pinned to Azure: **36/36 on every run (108/108)**, identical scores, $0.0019 in total.
- Close calls on the same 6 labels every run: J11 0.32, J25 0.70, J30 0.30, J33 0.69, J34 0.69, J35 0.77.
- **Decision: keep the rule.** A judge with close calls can't be the default, so live runs use no judge and are scored by deterministic checks alone. The first judge to pass didn't get a bent rule. That's a good closing beat: "measurement told us what we had, not what we wanted."
- Next: the cascade (a second judge for the close calls), under its own ADR.
- **Label decision (J34, J35): "supported" means backed by what the judge is shown**, which is the record plus the cited policies, not "true somewhere in the store". The refund-method claim was a returns policy stretched to cover a cancellation. Worth a paragraph: deciding what your judge's "supported" means is a design decision, and most judges disagreed with ours.

## Rule 3 paid off: the judged held-out run (2026-11-30)

- **Same agent, same held-out cases:** 16/16 on the deterministic checks, and 14/16 once `microsoft/microsoft-decision-1.1` judged it.
- **Both judge failures were false positives on supported replies:**
  - H13 at p 0.62: a cited, true return option. The same reply without that sentence scored 0.34.
  - H16 at p 0.57: a hedged not-found reply.
- **Every plain not-found reply scored 0.33–0.48.** That's the hesitation seen in its confirm run (J30 at 0.30), now flipping on real replies.
- **The beat for the article:** we refused to make the first 36/36 judge the default because it had close calls. One run later, its close calls failed two good replies. "A judge that hesitates on your labels will flip on your traffic."

## Where the raw files are

- PRs: #43 (agent scope rules), #44 (agent-style labels), #45 (results and re-screen), #46 (computed dates + ADR 0003 amendment).
- Issue #28 has the T08 comment with the per-run table (corrected after the first version).
- Results README: `example/evals/results/README.md` (the History, judge and re-screen sections).
- ADR: `docs/adr/0003-the-judge-is-chosen-by-measurement.md` (amendments 1 and 2).
- Raw recordings (Actions artifacts, eval workflow on 2026-11-30): agent-tuning.json and agent.jsonl (before and after #43), judge-liquid_d1.2-ultra.jsonl (36-label check), judges.jsonl (16-judge re-screen), judges.jsonl (post-#46 screen), judge-microsoft_microsoft-decision-1.1.jsonl (confirm), agent-heldout.json + agent.jsonl (judged held-out run).
- Done: the re-screen after #46, and the confirm (below).

## Possible titles

- "Your LLM judge can't count. Stop asking it to."
- "72/72 to 32/36: what real transcripts did to a perfect judge"
- "Compute in code, compare with the model"
