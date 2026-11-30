# agent-launchpad

[![ci](https://github.com/dpelezo/agent-launchpad/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/dpelezo/agent-launchpad/actions/workflows/ci.yml) [![security](https://github.com/dpelezo/agent-launchpad/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/dpelezo/agent-launchpad/actions/workflows/security.yml)

**Confidence you can measure.** agent-launchpad takes an agent idea to a live demo with a real accuracy number, in a day, on free tiers.

One command will give you a working agent, a chat console, an eval set with held-out cases, CI, a daily spending cap and a deploy guide. For each decision your agent makes (which model, which router, which guard), it gives you a researched shortlist and a way to compare them on your own cases, so you choose from your own numbers.

> **Status:** early. Milestone 1 is building the [example agent](example/) that the template will generate. Follow progress in the [milestones](https://github.com/dpelezo/agent-launchpad/milestones).

## What it will do

- **Start from the eval:** example cases split into tuning and held-out sets, a scorer, and a log of every run.
- **Protect your demo:** a daily dollar cap, a rate limit per visitor, and human approval before risky actions.
- **Keep cost down:** prompt caching, an embedding cache, and recorded replies so tests cost nothing.
- **Deploy on free tiers,** with the traps we already hit written down.
- **Set the rules for coding agents:** AGENTS.md and skills, so Claude Code, pi and others follow the same discipline.

## What it won't do

- It isn't an agent framework: it uses LangGraph and FastAPI, and your agent logic is your own code.
- It isn't a hosting platform: it deploys to hosts you own.
- It doesn't make your agent good. It tells you honestly whether it is.

## How it's built

Every piece is a self-contained recipe ([ADR 0001](docs/adr/0001-everything-is-a-recipe.md)), and [`example/`](example/) is the template's golden output ([ADR 0002](docs/adr/0002-example-is-the-golden-output.md)). Even the eval's judge is picked by measurement, not by habit ([ADR 0003](docs/adr/0003-the-judge-is-chosen-by-measurement.md)). Working rules for people and coding agents are in [AGENTS.md](AGENTS.md).

It grows out of two projects: [docs2mcp](https://github.com/dpelezo/docs2mcp) and [helpdesk-copilot](https://github.com/dpelezo/helpdesk-copilot).

## License

[MIT](LICENSE)
