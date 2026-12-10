# Knowledge

Reviewed facts your agent can search, kept in Git. The method is the one [collector-rights](https://github.com/dpelezo/collector-rights) used to raise its eval from 12/37 to 20/37 cases, against retrieval over the raw sources ([ADR 0009](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adr/0009-open-core-line.md)).

## How a fact gets to the agent

1. **Draft.** Each fact is one Markdown file in `draft/<topic>/<id>.md`. The YAML frontmatter says what it rests on: its sources, with the source's exact words as evidence. The body is the statement the agent will read.

   ```markdown
   ---
   id: returns-window
   topics: [returns]
   sources:
   - source: help-center/returns
     evidence:
     - Unworn items can be returned within 30 days of delivery.
   cite: Returns policy
   related: []
   eval_cases: [T03]
   version: 1
   ---
   Unworn items can be returned within 30 days of delivery.
   ```

2. **Review as a pull request.** Open a PR with a topic's drafts and review them like code: reword a statement, drop a fact, fix the evidence. When they're right, move them in the same PR:

   ```bash
   uv run python -m knowledge.blocks approve --topic returns --pr 12   # stamps them, appends a release
   uv run python -m knowledge.blocks drop returns-window --pr 12      # a fact that shouldn't ship
   ```

   Merging the PR approves them. `releases.jsonl` gains one line, with a hash of every published block.

3. **Release.** At start-up the agent reads the current release and checks it against that hash. A release that doesn't match is refused and shown on `/ready`. Once a release has at least one fact, the agent gets a read-only `search_knowledge` tool, and a reply can cite a fact only after the tool returned it.

`uv run python -m knowledge.blocks check` runs in CI: ids are unique, every published block is approved, and the release lines are in sequence and match the published blocks. To go back, `rollback r0003 --pr N` appends a line pointing at an earlier release; revert the pull requests after it, so the files match its hash again.

## Reading the release from an MCP server

Set `KNOWLEDGE_MCP_URL` and the agent reads the current release from that server's `knowledge://release/current` resource instead of these files, with the same hash check. The resource is JSON: `{"id": ..., "hash": ..., "blocks": [...]}`, each block as the files store it. `KNOWLEDGE_MCP_TOKEN`, when set, is sent as a bearer token.

## What this doesn't do

This recipe builds and checks a release once, by hand. Keeping it correct as your sources change is the part [KFaaS](https://github.com/dpelezo/agent-launchpad/blob/main/docs/adr/0009-open-core-line.md) runs for you: finding gaps and conflicts from real conversations, re-extracting when a source changes, and sending reviewers only what changed.
