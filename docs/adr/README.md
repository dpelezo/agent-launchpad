# Architecture decision records

Each record states one decision, the evidence behind it, and what it costs. Records are amended in place with a dated section, so the history reads in order. Each record that has been amended more than once opens with where it stands today.

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-everything-is-a-recipe.md) | Every piece of a generated project is a self-contained recipe with one wiring step | accepted |
| [0002](0002-example-is-the-golden-output.md) | `example/` is the template's golden output, and CI will check that `create` reproduces it | accepted, amended: `example/` is also the source |
| [0003](0003-the-judge-is-chosen-by-measurement.md) | The eval's judge is chosen by measurement against hand labels, like any other default | accepted; decision 4 (the agent's model, GLM-5.2, as the interim judge) superseded by 0004 |
| [0004](0004-a-cascade-judge-for-close-calls.md) | The default judge is a cascade: a decision model first, a chat model for its uncertain scores | accepted, amended |
| [0005](0005-how-the-example-agent-is-tuned.md) | Held-out sets retire once they steer a decision, computable facts come from code, and tuning stops by a written rule | accepted |
| [0006](0006-recipes-plug-in-through-hooks.md) | Recipes plug into the core through hooks, wired by one generated list in `app/recipes.py` | accepted, amended: `tools()` |
| [0007](0007-update-merges-three-ways.md) | `update` merges three ways with git, from the template version each project records | accepted |
| [0008](0008-drafted-cases-a-person-decides.md) | A coding agent drafts eval cases; a person approves each, and a hash picks the split | accepted |
| [0009](0009-open-core-line.md) | The knowledge recipe builds a release once; keeping it correct is KFaaS | accepted |
