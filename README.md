# agent-launchpad

[![ci](https://github.com/dpelezo/agent-launchpad/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/dpelezo/agent-launchpad/actions/workflows/ci.yml) [![security](https://github.com/dpelezo/agent-launchpad/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/dpelezo/agent-launchpad/actions/workflows/security.yml)

**Confidence you can measure.** agent-launchpad takes an agent idea to a live demo with a real accuracy number, in a day, on free tiers.

One command gives you a working agent, a demo chat page, an eval set with held-out cases, CI, a daily spending cap and a deploy guide. For each decision your agent makes (which model, which router, which guard), it gives you a researched shortlist and a way to compare them on your own cases, so you choose from your own numbers.

> **Status:** before 1.0, so a recipe's file format can still change. Every release's update path is tested from the previous release on PyPI, and the [changelog](https://github.com/dpelezo/agent-launchpad/blob/main/CHANGELOG.md) says what changes. The [example agent](https://github.com/dpelezo/agent-launchpad/tree/main/example) is what `create --all` generates, and it's [live](https://agent-launchpad-production.up.railway.app/) with Postgres, a daily dollar cap, a rate limit and an approval gate. What's next is in the [milestones](https://github.com/dpelezo/agent-launchpad/milestones).

## Get started

You need [uv](https://docs.astral.sh/uv/) (and git, for `update`).

```bash
uvx agent-launchpad create my-agent      # asks which recipes you want
cd my-agent
cp .env.example .env                     # then fill in the values it lists
uv run pytest -m unit                    # no model, no network
```

`uvx` runs it once without installing; `uv tool install agent-launchpad` keeps the `agent-launchpad` command for `add`, `update` and `eval` later.

| Command | What it does |
| --- | --- |
| `agent-launchpad recipes` | Lists the recipes (postgres, guards, approvals, tracing, demo, knowledge) and what each requires |
| `agent-launchpad create DIR [--recipes a,b \| --all \| --core]` | A new project. Every combination of recipes passes its own lint, types and tests in CI |
| `agent-launchpad add RECIPE...` | Adds recipes to your project, keeping your edits ([ADR 0006](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adr/0006-recipes-plug-in-through-hooks.md)) |
| `agent-launchpad update` | Merges a newer template into your project three ways, keeping your edits ([ADR 0007](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adr/0007-update-merges-three-ways.md)) |
| `agent-launchpad eval draft \| check \| review` | Your coding agent drafts eval cases, and you approve each one ([ADR 0008](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adr/0008-drafted-cases-a-person-decides.md)) |

Then [adapt it to your own agent](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adapting.md), and [deploy it](https://github.com/dpelezo/agent-launchpad/blob/main/docs/deploy.md).

## The example agent, in numbers

**[Try the live demo →](https://agent-launchpad-production.up.railway.app/)** Pick a sample customer and ask about an order; under each reply, "How it answered" shows what the agent looked up and cited.

The [example](https://github.com/dpelezo/agent-launchpad/tree/main/example) is a support agent for a fictional outdoor store, running on the open model GLM-5.2. Every change to it was measured twice: on the cases it was tuned on, and on held-out cases it had never seen. A case counts only if it passes on all 3 runs (pass^3). The held-out set was replaced three times, each time it had helped decide what to tune, and each new set was harder than the last. After the last change (#94), on the held-out set it was measured on (H51–H69; H70–H74 were added later and haven't been run):

| Cases | Result |
| --- | --- |
| Tuning (19) | 18/19 (94.7%, 95% CI 75.4%–99.1%) |
| Held out, never seen before (19) | **17/19 (89.5%, 95% CI 68.6%–97.1%)** |
| The same held-out cases, rule-based baseline with no model (one run, deterministic checks only, no judge) | 8/19 (42.1%, 95% CI 23.1%–63.7%) |

The turning points, and what the numbers caught at each:

| PR | What the numbers said | What happened |
| --- | --- | --- |
| #2 | A rule-based baseline scored 11/16 on the first held-out set (H01–H16), mostly single-policy questions | That became the floor every real agent has to beat. On later, harder sets the same baseline scored 8/16, 9/18 and 8/19 |
| #55 | 16/16 on held-out (H01–H16) by the deterministic checks, but 14/16 once a judge read the replies | An LLM judge now checks every reply for unsupported claims. The judge itself was chosen against hand labels ([ADR 0003](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adr/0003-the-judge-is-chosen-by-measurement.md)) |
| #77 | 9/16 → 14/16 on tuning cases written for misses that held-out found | One prompt change, compared case by case (paired p = 0.062) |
| #87 | The best tuning score yet (15/16), but held-out (H17–H32) fell from 14/16 to 11/16 | Not merged: it fitted the tuning cases. #89 redid it |
| #90 | Moving date arithmetic into code fixed every date, but held-out caught a new overclaim (H41) | The held-out set was retired to regression and rewritten. #94 fixed the overclaim on a tuning copy |
| #94 | 18/19 tuning, 17/19 on the fresh held-out set | The agent is frozen, by a stop rule written before the runs |

What this shows:

- **Deterministic checks alone overstate an agent.** They said 16/16; a judge reading for unsupported claims said 14/16.
- **A tuning score alone would have shipped a regression.** #87 was the best on tuning and worse on held-out.
- **Code beats prompts for anything code can compute.** Return windows, arrival dates and refund dates come from code, and the model stopped getting them wrong.
- **The limits are written down.** What's left is in a [known-limitations table](https://github.com/dpelezo/agent-launchpad/blob/main/example/evals/results/README.md#known-limitations), with what a fix would take.

Every run, with its interval and every movement explained, is in [the results log](https://github.com/dpelezo/agent-launchpad/blob/main/example/evals/results/README.md).

## What it does

- **Start from the eval:** example cases split into tuning and held-out sets, a scorer, and a log of every run.
- **Give your agent reviewed knowledge:** the `knowledge` recipe turns your docs into facts that quote their source, reviewed as pull requests and released with a hash. The agent searches only the current release, and a before/after gate tells you whether the review paid off on your own cases (see below).
- **Protect your demo:** a daily dollar cap, a rate limit per visitor, and human approval before risky actions.
- **Keep cost down:** recorded replies, so tests and re-scoring cost nothing. Prompt and embedding caches are planned (#6).
- **Deploy on free tiers,** with the traps we already hit written down.
- **Set the rules for coding agents:** AGENTS.md and skills, so Claude Code, pi and others follow the same discipline. An agent shouldn't grade its own code, so add an independent pull-request reviewer too: [Qodo](https://docs.qodo.ai/open-source-program) is free for public open-source repositories on GitHub.

## Reviewed knowledge

`agent-launchpad add knowledge` adds a pipeline your agent reads from, built once, by hand:

1. **Sources**, locked by a hash of their text, so every fact is checked against what it was taken from.
2. **Extraction**, one model call per topic and passage. Code keeps a fact only when every quote it gives is really in the source.
3. **Resolve**, with no model: duplicates merged, near duplicates linked, and sources that disagree on a number listed for you.
4. **Review as pull requests:** approve, reword or drop each fact. Merging appends a release, with a hash of every approved fact.
5. **The agent** loads the current release, refuses one that doesn't match its hash, and searches it with a read-only tool. It can cite a fact only after the search returned it. The release can also come from an MCP server.

Then the **before/after gate** answers the only question that matters: does it help? The same agent answers the same cases twice, once searching your raw docs and once the reviewed release. You get both scores with 95% intervals, and every case that changed. The method comes from [collector-rights](https://github.com/dpelezo/collector-rights), the template's reference build: a legal-rights agent on 37 cases. Over nine runs on the same rules, the reviewed release passed 161 of 333 case-runs (48.3%, 95% CI 43.0%–53.7%) against 113 from the raw sources (33.9%, 29.1%–39.2%). Counted per case, it did better on 12 cases and worse on 6 (p = 0.24). Most of the gain was on cases tuned in view; held-out cases moved less, and one of the nine runs missed its pre-set range. So the release helps on average, single runs swing by several cases, and that's why the gate reports intervals and every case that changed. See the [recipe's guide](https://github.com/dpelezo/agent-launchpad/blob/main/example/knowledge/README.md) and [ADR 0009](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adr/0009-open-core-line.md).

## What it won't do

- It isn't an agent framework: it uses LangGraph and FastAPI, and your agent logic is your own code.
- It isn't a hosting platform: it deploys to hosts you own.
- It doesn't make your agent good. It tells you honestly whether it is.

## How it's built

Every piece is a self-contained recipe ([ADR 0001](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adr/0001-everything-is-a-recipe.md)), and [`example/`](https://github.com/dpelezo/agent-launchpad/tree/main/example) is the template's golden output ([ADR 0002](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adr/0002-example-is-the-golden-output.md)). Even the eval's judge is picked by measurement, not by habit ([ADR 0003](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adr/0003-the-judge-is-chosen-by-measurement.md), [ADR 0004](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adr/0004-a-cascade-judge-for-close-calls.md)), and the agent is tuned by rules written down in advance ([ADR 0005](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adr/0005-how-the-example-agent-is-tuned.md)). All the records are listed in [docs/adr](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adr/README.md). Working rules for people and coding agents are in [AGENTS.md](https://github.com/dpelezo/agent-launchpad/blob/main/AGENTS.md). To build your own agent on the same loop, start with [Adapting the example to your own agent](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adapting.md). To put it online, follow [the deploy guide](https://github.com/dpelezo/agent-launchpad/blob/main/docs/deploy.md); [traps.md](https://github.com/dpelezo/agent-launchpad/blob/main/docs/traps.md) lists the deploy bugs it's built to avoid.

It grows out of two projects: [docs2mcp](https://github.com/dpelezo/docs2mcp) and [helpdesk-copilot](https://github.com/dpelezo/helpdesk-copilot).

## License

[MIT](https://github.com/dpelezo/agent-launchpad/blob/main/LICENSE)
