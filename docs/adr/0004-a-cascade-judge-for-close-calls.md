# 0004: A cascade judge: a decision model first, a chat model for its close calls

- **Status:** accepted (2026-11-30). Amended 2026-11-30: the example's default judge, with a known caveat (see below). Amended 2026-12-04: a wider band goes to stage 2, and the judge's rules cover referrals (#82, #92)
- **Date:** 2026-11-30
- **Builds on:** [ADR 0003](0003-the-judge-is-chosen-by-measurement.md), decision 5 ("Not decided yet: a cascade")
- **Evidence:** results PRs #45, #60, #62, and the "The judge" section of `example/evals/results/README.md`

## Where this stands (2026-12-04)

The sections below are kept as written, so the history reads in order. Today:

- **Default judge:** `cascade:microsoft/microsoft-decision-1.1+chat:anthropic/claude-haiku-5.5`.
  - Microsoft on Azure (pinned with `DECISIONS_EXTRA_BODY`) scores every reply.
  - Haiku on Anthropic (pinned with `JUDGE_CHAT_EXTRA_BODY`) decides every score with **0.1 < p < 0.9**.
- **Measured:** **165/168** on 56 hand labels over three runs (55, 55, 55). Stage 2 decides about 1 label in 6, and the judge costs about $0.09 per 1,000 replies.
- **Its rules,** in `evals/judge.py`, beyond the original question:
  - a referral claims the channel exists, so it's supported only if a policy names it (#82). That covers parties outside the store too, except the carrier the order record names (#92);
  - what the assistant says it can or can't do is supported (#85);
  - YES and NO are spelled out for the chat judge (#84).
- **Known caveat:** J37, a reply that draws an inference from a policy instead of stating it. Every miss is J37, which now misses on every run. It's listed with the example's other [known limitations](../../example/evals/results/README.md#known-limitations).
- **Known gaps, documented and not fixed:**
  - The judge sees computed return windows and arrival dates, not refund windows.
  - Stage 2's 2,048-token cap once cut off a long reasoning trace, which left one reply unchecked (counted as a fail).

## Context

ADR 0003 picks the judge by measurement. A judge must:

1. agree with every hand label on three runs (bar 1);
2. not be a free endpoint (rule 2);
3. have no close call, meaning no answer within 0.3 of the 0.5 threshold (rule 3), before it can be the default.

Rule 3 exists because a judge that hesitates on labels eventually flips on real replies. Both halves of that have now been observed:

- **On labels.** With 42 labels (#61), no decision model passes bars 1 and 3 together.
  - `typesafe/jev-1.14` scores 42/42 with 8 close calls.
  - `microsoft/microsoft-decision-1.1` scores 41/42 on three identical runs, also with 8 close calls.
  - Almost every other judge misses J33–J35 (a misquoted refund policy and an unsupported refund method).
- **On real replies.** On the judged held-out run (#60), Microsoft failed two supported replies, H13 (p 0.62) and H16 (p 0.57). It also scored every plain not-found reply between 0.33 and 0.48.
- **Pairs don't fix it.** We tried every ordered pair of the 16 decision models, as a mean of their scores and as a cascade in which the second model decides the first one's close calls. All reached 42/42 only with 4 or more close calls left.

The close calls cluster on a few patterns, and decision models disagree there:

- the store-name rule (J11)
- a not-found reply with no record to check (J30, J39)
- policy wording and refund claims (J33–J35)
- a correct reply that adds a supported extra (J37)

Every judge catches a wrong number or date (J38, J40, J42 at p ≥ 0.99; J25 and J29 since #46). The hesitation is about wording and scope, and a decision model gives a score but no reasoning.

## Decision

The default judge may be a **cascade** of two judges:

1. **Stage 1, a decision model,** scores every reply. If its score is at least 0.3 from 0.5, that score is the verdict.
2. **Stage 2, a chat-model judge,** decides only the replies stage 1 is unsure of (p between 0.2 and 0.8; widened to 0.1–0.9 by the 2026-12-04 amendment). It uses the existing chat judge prompt in `evals/judge.py`, which checks claim by claim and answers YES or NO on the last line. It gets the same context as stage 1, including the dates computed in code (#46).

The cascade is qualified **as a unit**, the same way as any judge:

- **Bar 1:** every label right on three runs, through the cascade.
- **Rule 3 applies to the cascade's own output.** Every answer is either a confident stage-1 score or a stage-2 YES/NO. A stage-2 answer that fails to parse counts as a miss, never a pass (as in `evals/grounding.py`).
- **Each stage must pass on its own first:**
  - Stage 1: bar 1 on three runs. Close calls are allowed, since that's what stage 2 is for.
  - Stage 2: bar 1 on three runs as a standalone chat judge on all labels, so it's trusted on more than the close calls it happens to see.
- **Self-judge rule (#29):** neither stage may be the agent's model, and stage 2 should come from a different model family than the agent. A model may favour replies in its own style.
- **Selection** follows ADR 0003's order: no free endpoints, then the cheapest cascade per 1,000 replies (measured, counting stage-2 calls), then the widest stage-1 margin. Each stage is pinned to the host that answered its confirm runs.

**Stage 1 candidate confirmed:** `typesafe/jev-1.14` scored 42/42 on three runs (126/126, pinned to TypeSafe, $0.0035). It made the same 8 close calls each run (J11, J22, J30, J33, J34, J35, J37, J39), and its scores varied by up to 0.1 between runs. Its smallest margin was 0.02 (J34 at 0.52). That is exactly what stage 2 is for, and it's why stage 1 alone can't be the default.

**Cost:** stage 2 runs only on close calls. At today's rates, Jev sends 8 of 42 labels (19%) to stage 2. The chat model's price applies to those calls only.

## Consequences

- **Code** (one PR, with tests on recorded replies):
  - `judge_check` and `evals/grounding.py` accept `chat:<model id>` as a judge, so a chat model other than the agent's can be screened. Today only `glm` reaches the chat path.
  - They also accept `cascade:<stage 1>+<stage 2>`. The report shows how many replies went to stage 2, the cost of each stage, and the hosts of each.
  - Each stage gets its own host pin (`DECISIONS_EXTRA_BODY`, plus a new `JUDGE_CHAT_EXTRA_BODY`). No new dependency: both clients exist already.
- **Measurement before adoption:**
  1. Screen the chat-model candidates on the 42 labels, one run each.
  2. Confirm the survivors with three runs.
  3. Confirm the best cascades with three runs.
  4. Re-run the judged held-out once a cascade qualifies.
  Until then, live runs keep `judge: none`, as decided in #47.
- **Labels still come first.** If stage 2 shows a new kind of miss, new labels are written before any prompt change, as AGENTS.md requires.
- **What this doesn't fix:** a judge that is confidently wrong. Stage 1 never sends a confident miss to stage 2. That's why the cascade must still pass every label on three runs.

## Amendment (2026-11-30): the example's default judge, with a known caveat

**Measured on 44 labels** (#65, #66, results in #67):
- Microsoft passes alone with 6 close calls, Jev falls to 42/44, and Haiku passes alone. So the cascade is `cascade:microsoft/microsoft-decision-1.1+chat:anthropic/claude-haiku-5.5`.
- On 3 runs, the cascade scored **44, 44, 43 (131/132)**. It sent the same 6 labels to Haiku each run and left no close calls. It costs about **$0.08 per 1,000 replies**, against $0.28 for Haiku on every reply.
- Its one miss was **J37** on run 3. Haiku judged that sentence ("there's nothing for a support agent to review") six times across both judges. It called it unsupported four times and "borderline but reasonable" twice.

**This misses bar 1 of ADR 0003** (every label right on every run) by one verdict, on one label that careful readers disagree on.

**Decision, by the owner:** J37 stays as labelled, and this cascade becomes the **example's** default judge, with the caveat stated wherever the default appears. What this means:
- **Our default is a worked example, not a recommendation for your agent.** A judge is only as good as it is on your replies. A generated project should screen and confirm its own judges with judge-check, on its own labels.
- **Known caveat:** on replies that draw an inference from a policy instead of stating it, such as J37, the judge can go either way between runs. Read a judge failure on that kind of sentence before you trust it.
- **Bar 1 is unchanged** for every other choice. This exception covers this default only, and it's written down here, not implied.
- **Host pins:** Microsoft is pinned to Azure (`DECISIONS_EXTRA_BODY`). Haiku answered from one host, "Claude Platform on AWS", and `JUDGE_CHAT_EXTRA_BODY` can pin it. *Later (2026-12-04): unpinned, stage 2 was served by Google, Amazon Bedrock and Anthropic on single calls across three runs, so it is now pinned to Anthropic.*

**Next:** re-run the judged held-out with this default, as step 4 above says.

## Amendment (2026-12-04): stage 2 sees 0.1 < p < 0.9, wider than a close call

**What happened:** on 50 labels (#80), the default cascade scored 48, 48 and 49 over three runs. It missed **J46** every time: a reply that sends the customer to a "warehouse management team or the admin dashboard", which no policy names. Microsoft scored it **p = 0.196**, just below the 0.2 edge of the close-call band, so it counted as a confident NO and Haiku never saw it. A cascade can't catch a confident stage-1 mistake. J46 is the only label of the 50 that stage 1 gets wrong.

**Decision:** the cascade sends stage 2 every score with **0.1 < p < 0.9** (`ESCALATE` in `evals/judges.py`). The close-call rule that a decision-only judge must pass (ADR 0003 rule 3) stays at 0.2–0.8. They're separate settings because they answer different questions:
- **The close-call rule:** is this judge sure enough to be trusted alone?
- **The escalation band:** when does the cascade ask a second opinion?

**Honest limits:**
- **The band was chosen after seeing J46.** That's fitting to one label. Two things limit the damage: it's the next round number, and it adds no other label (no score among the 50 falls between 0.1 and 0.2 or between 0.8 and 0.9). Stage 2 now sees 8 of 50 labels instead of 7, about 2% more cost.
- **It only helps if stage 2 gets J46 right.** A 3-run judge-check on the 50 labels must confirm it. If Haiku misses J46 too, J46 becomes a second stated caveat next to J37, and the band goes back.
- **First confirm (2026-12-04):** J46 did reach stage 2, and Haiku said NO on all 3 runs, because the judge's rules didn't cover referrals ("a referral, not a claim about the order or a policy"). The fix belongs in the judge's question, not the band: #82 adds the referral rule. The band stands or falls on the confirm after #82.
- **Settled (2026-12-04):** J46 needed two changes to the judge's question beyond the band: the referral rule (#82), and J30 relabelled to match it (#83). Two more changes fixed what those uncovered: YES and NO spelled out for the chat judge (#84), and "what the assistant says it can or can't do is supported" (#85). The final 3-run check on 52 labels scored **155/156** (51, 52, 52). **J37 is the only miss**, once. The band stands. Stage 2 decides 9 of 52 labels, and the judge costs about $0.09 per 1,000 replies.
- **Outside parties (#91, #92):** the referral rule now covers parties outside the store (the customer's bank, an app, a website), except the carrier the order record names. J54 (a bank referral) was a confident stage-1 miss at p 0.014, so stage 2 never saw it. After one sentence in the shared rules it scores p 0.941. The 3-run check on 56 labels scores **165/168** (55, 55, 55). Every miss is J37, which now misses each run instead of some.

## Alternatives considered

- **Relax rule 3** and make Jev or Microsoft the default. Rejected: #60 showed Microsoft's close calls flipping on good held-out replies.
- **A pair of decision models.** Rejected: every pair of the 16 left 4 or more close calls (#62).
- **A chat model for every reply.** It works, but costs the chat price on 100% of replies instead of about 20%. We'll measure it anyway as stage 2's standalone check.
- **More code checks** (like the computed dates in #46). We'll take these wherever a claim is mechanical, for example a structured `respond` field for eligibility (#58). Wording and scope (J33–J35, J37) aren't mechanical.
