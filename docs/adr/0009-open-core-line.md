# ADR 0009: The knowledge recipe builds a release once; keeping it correct is KFaaS

- Status: accepted
- Date: 2026-12-10

## Context

agent-launchpad is the open-source way into KFaaS, a hosted product that keeps knowledge correct for AI agents and serves it over MCP. The knowledge-factory recipe (#131) is where the two meet, so it needs a written rule for what goes in the template and what stays in the product.

M4 in [collector-rights](https://github.com/dpelezo/collector-rights) showed what the method is worth and where its cost lies. On 37 cases, the reviewed release answered 20 against 12 from raw sources (54.1%, 95% CI 38.4% to 69.0%, against 32.4%, 19.6% to 48.5%), with p = 0.021 on a sign test. Building that one release took 13 review PRs and 48 rewordings on 6 frozen sources. A team can do that once. It can't keep doing it by hand as Slack threads, tickets and documents change every week, and that ongoing upkeep is what KFaaS sells.

Shipping the whole loop free would leave KFaaS selling hosting for something users can already build. Shipping only measurement would show users a gap they can't close, and a starter like that loses them before they ever reach the product.

## Decision

**If it builds and measures a release once, it's open. If it keeps knowledge correct over time, at scale or for many people, it's KFaaS.**

Open, in the `knowledge` recipe:
- the block format: Markdown with YAML frontmatter, citation, sources, evidence and approval;
- extraction with every quote checked against its source in code;
- deterministic resolve: exact duplicates merged, near duplicates and conflicts listed for review;
- review as pull requests, and versioned releases with a hash;
- a release client that reads a release from files, or from any MCP server that serves one;
- the before/after gate: raw retrieval against the release, on the same cases, with 95% intervals.

KFaaS only:
- detecting gaps and conflicts in use, and the store that collects them;
- re-extraction when a source changes, and review aimed only at what changed;
- connectors and incremental sync;
- the hosted MCP server, with versions, rollback, auth and metering;
- reviewer tools beyond pull requests (Slack), permissions and multi-tenancy.

The recipe depends on two packages, PyYAML and `mcp`, both approved on 2026-12-10.

## Consequences

- Every future recipe or feature is judged against this rule. One that sits on the KFaaS side doesn't go in the template, however useful it is.
- The release format is the same on both sides, so a project moves to KFaaS without converting anything.
- collector-rights stays public as the worked example. It already contains gap flagging; the recipe doesn't generate it.
- The risk runs both ways. If the open part is too complete, nobody upgrades; if it's too thin, nobody adopts it. Early design partners are the check: they should ask for the hosted loop, not try to rebuild it.
