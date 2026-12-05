# The template

`example/` is the template's source and its golden output ([ADR 0002](../docs/adr/0002-example-is-the-golden-output.md), amended): it is the project generated with every recipe. This folder holds only what's needed to cut other projects out of it.

- **`recipes/<name>.toml`**: one manifest per recipe. It gives the recipe's description, the recipes it `requires`, the `files` it owns in `example/`, and `[with]`: files kept only when another recipe is chosen too.
- **Markers** in shared files mark the lines a recipe owns. They're the same in Python, TOML, YAML and `.env` files (`# >>> recipe: guards` … `# <<< recipe: guards`) and in Markdown (`<!-- >>> recipe: guards -->` … `<!-- <<< recipe: guards -->`). A block is kept only when its recipe is chosen. Markers stay in the output, so `update` and `add` can find the blocks later.
- **Core** is every other file in `example/`.

Users run `agent-launchpad create` (the package in `src/agent_launchpad/`). In a checkout, `python tools/generate.py --recipes postgres,guards --out ../my-agent` does the same without installing anything. `--all` gives back `example/`, and `--golden` checks exactly that.

CI checks every valid set of recipes, not just the full one: `--combinations` lists the 23 other valid sets, and each runs lint, Pyright strict, unit tests with the 80% floor and, when it includes postgres, the integration tests against a real Postgres.

`agent-launchpad add` inserts a recipe's blocks into an existing project; `agent-launchpad update` merges a newer template three ways from the version recorded in `.agent-launchpad.toml` ([ADR 0007](../docs/adr/0007-update-merges-three-ways.md)).
