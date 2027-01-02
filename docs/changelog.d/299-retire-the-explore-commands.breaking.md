**The explore commands are retired (spec 299).** An explored spec was not better than one without exploration (17 explored specs: 0.12 revised assumptions and 6.18 amendments on average, against 0.10 and 2.40 for the 87 others), so the feature goes and its prompts stop costing bytes. Replacements:

- `/component:explore` is replaced by `/component:spec <description>`: talk the topic through in the chat first. `/system:explore` is replaced by `/system:spec <description>`. Both stay as one-line tombstones until the next major.
- `cplat explore context` is replaced by `cplat spec related "<topic>"`; `cplat explore` now exits 2 with a one-line notice.
- `cplat spec new --explored`: no replacement.
- `cplat spec discard`: no replacement.
- `cplat platform runs benchmark explore-stop`: no replacement.
- Also: a `DECIDED:` block has no special meaning any more; `cplat spec list --json` has no `explored` field; the weekly retro has no Explore section and no kill rule. An ambiguous request is a normal open question with its most likely reading as the suggested answer.

**Action:** update the plugins (`/plugin marketplace update`); `component` and `system` get a new major version.
