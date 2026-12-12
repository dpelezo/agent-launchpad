# Changelog

## Unreleased

### Documentation

- **AGENTS.md in generated projects** gains four working rules learned while building collector-rights:
  - cut each branch from the current main;
  - check `git status --short` against the files you meant to change before every commit;
  - write a paid run's pass condition down before the run, and record a miss as a miss;
  - take every published claim from the output that shows it, and correct mistakes where they were published;
  - have every pull request reviewed by something other than the agent that wrote it, such as [Qodo](https://docs.qodo.ai/open-source-program), free for public open-source repositories on GitHub. The README suggests it too.

## 0.2.6 (2026-12-11)

### Changed

- **Development status is now Beta** (`Development Status :: 4 - Beta`). The block format and the generated layout haven't changed since 0.2.2. Since then, 0.2.3 to 0.2.6 added features, fixes and a security update, each update path tested from the previous PyPI release. It's still before 1.0, so a recipe's file format can still change, and the changelog will say so.

### Documentation

- The README (also the PyPI description) gives collector-rights' before/after over all nine runs, with 95% intervals: reviewed release 161/333 (48.3%) against raw sources 113/333 (33.9%), per case 12 better and 6 worse. It names collector-rights as the reference build (#159).

### Fixed

- **A knowledge server that refuses or can't be reached is a clear error** (#150). `McpSource` used to surface a refused token or a down server as nested exception groups around `MCPError: Server returned an error response`. It now raises `ReleaseError`, naming the server (scheme, host and path only, never userinfo or a query) and the settings to check (`KNOWLEDGE_MCP_URL`, `KNOWLEDGE_MCP_TOKEN`), and the token never appears in it.

### Tests

- **The knowledge recipe loads a release over real MCP HTTP with a bearer token** (`tests/test_knowledge_http.py`, integration). A real MCP server runs on localhost over streamable HTTP, behind a bearer check. The tests check that:
  - the release it serves equals the one on disk (id, hash, facts), also through `KNOWLEDGE_MCP_URL` and `KNOWLEDGE_MCP_TOKEN`;
  - a missing or wrong token is refused;
  - a down server is a clear error;
  - a release changed on the way fails its hash.

### Updating

```bash
uvx agent-launchpad@0.2.6 update --check   # what changes, nothing written
uvx agent-launchpad@0.2.6 update
```

## 0.2.5 (2026-12-11)

### Security

- **orjson is replaced by meteorjson** (#150). On 2026-12-10, Trail of Bits and OpenAI disclosed unpatched vulnerabilities in orjson, including code execution when serializing untrusted data. No fixed orjson release exists, and every version from 3.10.6 is affected. Generated projects (`postgres` recipe and others) had orjson 3.13.0 through three packages. They now use versions that depend on meteorjson instead, Trail of Bits' fork, which keeps orjson's API and is security-maintained until May 31, 2027:
  - `langgraph-checkpoint-postgres` 3.2.1 → 3.3.0. The cap below 3.3 is lifted; the range is now `>=3.3.0,<4`.
  - `langgraph-sdk` 0.4.14 → 0.4.17.
  - `langsmith` 0.16.3 → 0.16.12.

  orjson is no longer in the lock. **Projects generated earlier keep orjson until they update and run `uv lock`.**

### Documentation

- **Writing `must_not` texts** (#150): `evals/DRAFTING.md` and the scorer's docstring say that a `must_not` text is a substring check that also matches inside a denial, so it should name the wrong claim as a reply would state it, while a bare word stays right for things that must not be shared at all. Found in collector-rights, where "too late to dispute" failed the correct "it is not too late to dispute". The scorer doesn't change.

### Updating

```bash
uvx agent-launchpad@0.2.5 update --check   # what changes, nothing written
uvx agent-launchpad@0.2.5 update
uv lock --upgrade-package langgraph-checkpoint-postgres --upgrade-package langgraph-sdk --upgrade-package langsmith
```

The last line moves an existing project's lock off orjson.

## 0.2.4 (2026-12-11)

### Added

- **The knowledge gate records which hosts answered each arm** (#153): each arm's results gain `hosts` (calls per host) and `cost_usd`, counted for that arm alone, from what the endpoint reports (OpenRouter does). No extra calls or cost. A project's own `--evaluate` gets them too, unless it sets them itself.
- **`evals.compare` warns when two runs were answered by different hosts** (#153), since a host change alone can move a score, and points to `LLM_EXTRA_BODY` for pinning one. Pinning stays your choice. Files without `hosts` compare as before.

### Updating

```bash
uvx agent-launchpad@0.2.4 update --check   # what changes, nothing written
uvx agent-launchpad@0.2.4 update
```

## 0.2.3 (2026-12-11)

### Added

- **A knowledge `Fact` carries its sources** (#142): each block's source references, in order, as `Fact.sources`, so your agent can point a reader at where a fact comes from. The format and hashes don't change.
- **The knowledge gate takes your own raw arm** (#142): `--raw module:function` or the `KNOWLEDGE_GATE_RAW` repository variable names a function returning the raw arm's source. It's for a project that already cuts its sources its own way, so the raw arm reads what its earlier runs read. Without it, the raw arm is chunks of the locked sources, as before.

### Documentation

- The README (also the PyPI description) covers the `knowledge` recipe and its before/after gate. Its status line no longer names a version, so it can't go stale again: 0.2.0 to 0.2.2 shipped still saying "early (0.1.x)".

### Updating

```bash
uvx agent-launchpad@0.2.3 update --check   # what changes, nothing written
uvx agent-launchpad@0.2.3 update
```

Only projects with the `knowledge` recipe change: `app/knowledge.py`, `evals/knowledge_gate.py`, the gate workflow, the README and the tests. The format and release hashes stay the same.

## 0.2.2 (2026-12-11)

### Changed

- **Knowledge block ids can be natural** (#142). An id may hold any characters except spaces and slashes, such as a legal citation like `12cfr1006.14(a):413e19`. The file name is the id in lower case, with each run of other characters replaced by `-`. An id that was valid before is still its own file name, so no existing file or release hash changes. `check` refuses two ids that would share a file name.

### Fixed

- The tests that pin a 0.2.0 block's hash and cover empty and filled `fields:` are now actually in `tests/test_knowledge_blocks.py`. #144 described them, but they never landed. The behaviour they check was already right.

### Updating

```bash
uvx agent-launchpad@0.2.2 update --check   # what changes, nothing written
uvx agent-launchpad@0.2.2 update
```

Only projects with the `knowledge` recipe change: `knowledge/blocks.py` and its tests. Existing ids, file names and release hashes stay the same.

## 0.2.1 (2026-12-11)

### Added

- **Your own fields on a knowledge block** (#142). A block's frontmatter may carry a `fields:` mapping for what your project needs beyond the recipe, such as a rule's kind or the facts a guidance page explains. It's hashed with the block, reviewed like the rest, and reaches the agent as `Fact.fields`. A block without it is written and hashed exactly as in 0.2.0, so existing releases stay valid.
- **The knowledge gate takes your own agent** (#142). A project whose agent isn't the store agent writes one async function that scores an arm, and names it with `--evaluate module:function` or the `KNOWLEDGE_GATE_EVALUATE` repository variable. The arms, the release checks before any model call, and the paired comparison are the same. Without it, the gate runs the store agent exactly as before.

### Updating

```bash
uvx agent-launchpad@0.2.1 update --check   # what changes, nothing written
uvx agent-launchpad@0.2.1 update
```

Only projects with the `knowledge` recipe change. Their releases keep their hash, and the gate runs the store agent as before unless you set `--evaluate`.

## 0.2.0 (2026-12-11)

### Added

- **The `knowledge` recipe** (#131, ADR 0009). Facts live as Markdown blocks in `knowledge/`, each with its sources' exact words. They're reviewed as pull requests (`python -m knowledge.blocks approve | drop | rollback | check`) and released with a hash. The agent loads the current release at start-up, refuses one that doesn't match its hash, and gets a read-only `search_knowledge` tool once the release has a fact. A reply can cite a fact only after the tool returned it. Set `KNOWLEDGE_MCP_URL` to read the release from an MCP server (KFaaS or your own) instead of the files. Adds PyYAML to projects that choose it.
- **Building a release, in the `knowledge` recipe** (#131). `knowledge.sources fetch` locks each listed source (a URL or a file in the repo) by the hash of its text. Pages stay in an ignored cache, and errors, other-site redirects and bot challenges are refused. `knowledge.extract run` makes one model call per topic and passage, keeps a fact only when code finds every quote in the passage, caches replies, and stops at the token budget. `knowledge.resolve draft` writes the review drafts without a model: exact duplicates merged, near duplicates linked, and conflicting numbers listed for the reviewer. The generated CI checks that sources are locked and drafts are current.
- **The knowledge before/after gate** (#131). `evals.knowledge_gate` runs the same agent on the same cases twice. One arm searches chunks of your locked sources, the other the reviewed release, so you can see whether review pays off on your own cases. It reports pass^N with 95% intervals and a paired comparison of every case that changed. It runs on demand from **Actions > knowledge gate**, with a token budget. `knowledge.sources fetch --keep-lock` fetches texts without rewriting the lock, and fails when a page changed since it was locked.
- **A `tools()` hook for recipes** (ADR 0006, amended): a recipe can give the agent read-only tools, and citations stay checked in code.

### Fixed

- Messages about the current folder say "this folder": `add` used to end with "Added guards to ..". The same applies to `update` and the two errors for a folder that isn't a project.
- `add` locks the packages a recipe brings in at the template's tested versions, as `create` does, instead of whatever is newest that day. A recipe added later now gives the same `uv.lock` as choosing it at `create`.
- `langgraph-checkpoint-postgres` is held below 3.3. Version 3.3.0 (2026-12-10) swaps orjson for meteorjson, a new fork, and is held until reviewed.

### Updating

```bash
uvx agent-launchpad@0.2.0 update --check   # what changes, nothing written
uvx agent-launchpad@0.2.0 update
uvx agent-launchpad@0.2.0 add knowledge    # optional: the new recipe
```

`update` brings the `tools()` hook and the fixes. The `knowledge` recipe is opt-in: `add` it when you want it. A project with no recipe tools behaves exactly as before.

## 0.1.2 (2026-12-05)

### Added

- Every generated project gets a `.gitignore` (so `.env` is never committed), a CI workflow (lint, Pyright, unit tests with the 80% floor, and an image and compose check, plus the Postgres integration job when the postgres recipe is in), an `AGENTS.md` with the working rules, and an MIT `LICENSE`. Found by the first real build (#122) and fixed in #133.

### Updating

```bash
uvx agent-launchpad@0.1.2 update --check   # the four new files, nothing else
uvx agent-launchpad@0.1.2 update
```

## 0.1.1 (2026-12-05)

### Changed

- `create` names the project after its folder ("My Support Agent" becomes `my-support-agent`), or `--name`. The name goes in `pyproject.toml`, the trace service name and `.agent-launchpad.toml`. Before, every project was called `launchpad-example` (#111, #119).
- `add` and `update` keep the name. A project made by 0.1.0 has no name line, so it keeps `launchpad-example`, which is what 0.1.0 gave it, and its update to 0.1.1 merges cleanly (tested from PyPI before release).
- The README's links are full GitHub links, so they work on PyPI too (#120).

### Updating a 0.1.0 project

```bash
uvx agent-launchpad@0.1.1 update --check   # see what would change
uvx agent-launchpad@0.1.1 update
```

## 0.1.0 (2026-12-05)

The first release: an eval-first agent starter that generates a tested project with the recipes you choose.

### The command

- `agent-launchpad create` makes a project from the template, with `--recipes`, `--all`, `--core`, or a question per recipe. Requirements are checked first (approvals needs postgres). It runs `uv lock` and prints the next steps.
- `agent-launchpad recipes` lists the recipes and what each requires.
- `agent-launchpad add` adds recipes to an existing project. Each new block goes next to the line it follows in the template; a block with no unique place is printed for you to paste, never guessed (#112).
- `agent-launchpad update` merges a newer template into a project three ways with `git merge-file`, from the version in `.agent-launchpad.toml`. Conflicts keep their markers. `--check` writes nothing (ADR 0007, #113).
- `agent-launchpad eval draft | check | review`: a coding agent drafts eval cases, the mechanical checks run with no model, and a person approves each one. A fixed hash picks the split (ADR 0008, #114).
- Standard library only, Python 3.11+. No runtime dependencies.

### The template

- Five recipes plug into the core through hooks (ADR 0006): **postgres** (pool and LangGraph checkpointer), **guards** (daily dollar cap and rate limit), **approvals** (changes wait for a person), **tracing** (Langfuse over OpenTelemetry) and **demo** (a one-file chat page).
- `example/` is the template's source and golden output (ADR 0002). CI checks that every recipe reproduces it byte for byte, and that each of the other 23 valid sets passes its own lint, Pyright strict, unit tests with an 80% floor, and Postgres integration tests (#107).
- The example agent is a support agent for a fictional store, on GLM-5.2. Its last measured scores: 18/19 on tuning and 17/19 pass^3 on held-out cases it had never seen (89.5%, 95% CI 68.6%–97.1%), against a rule-based baseline's 8/19. It has 98 eval cases, including ten drafted with `eval draft` and approved by the owner, which haven't been run yet.

### Releasing

- Tags publish to TestPyPI, install back and check, then publish to PyPI after approval, with Trusted Publishing and no tokens ([docs/releasing.md](docs/releasing.md)).
