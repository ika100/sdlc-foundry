# Design — 299 Retire the explore commands

## Decisions

- **The two commands become `moved-to:` tombstones**, the marker every check already reads (`plugin_set.is_tombstone_only`, `promptrules.is_tombstone`, `generate-reference.mjs`, `test_plugins_114.WORKING`). `moved-to:` names the command to use now (`/component:spec`, `/system:spec`), although nothing moved: one marker keeps one code path in every check. ADR-054 governs their removal in the next major (non-goal). No new ADR: the retirement is recorded in ADR-107 (AC-299.8).
- **`disable-model-invocation: true`** in each tombstone keeps the model from starting it (AC-299.1), as the 5.0 tombstones did (register history, #869). No `allowed-tools` and no `$ARGUMENTS`: the body ignores any argument.
- **`scripts/check-docs.py` detects a tombstone by its `moved-to:` front-matter key** (`promptrules.is_tombstone`) instead of a description starting `Moved in`, because the new tombstones were not moved in 5.0. Its message becomes `<name> is a tombstone`. The mapping exemption (a tombstone on a line with a live command) stays.
- **`cplat explore` is a removed name in `cplat._removed`** (the spec 273 mechanism): fixed text, exit 2, nothing imported (AC-299.5). `cplat spec new --explored`, `cplat spec discard` and the `explore-stop` benchmark workflow go from their argparse definitions, so argparse gives the normal usage error and exit 2.
- **The topic matching of `cplat spec related` moves to a new module `scripts/cplat/spec_related.py`** (`words`, `rank`, `find_specs`, `spec_text`, unchanged code), and `explore.py` is deleted. The ADR, issue and system-model parts of `explore.py` served only `explore context` and go with it.
- **`explored:` is no longer read anywhere.** The `explored must be true or false` check goes too: nothing reads the key, and `explored: true` stays accepted (AC-299.6). `cplat spec list --json` (both the normal and the broken-spec row) drops the field.
- **The retro's Explore section goes completely** (`retro_explore.py`, the `explore` argument and key of `retro_report.build`, the render branch). An older stored `report.json` with an `explore` key renders without it.
- **Triage keeps `needs-exploring`** (A1) and stops naming a command. Such a row falls into the existing `nothing` group of `_next`, and `_choice` loses its explore branch.
- **An ambiguous request is a normal open question** (A2): the product-manager's rule 3(d) gets the most likely reading as its suggested answer; rule 3a (`DECIDED:`) goes (A3). The spec commands lose `--explored`, the `explore context` brief and the `explore first` option. `## Notes for the architect` stays in the format reference, now described as hints from the request.
- **Versions** (bump from what `main` holds when the task runs): `component` and `system` a new major (A7: a removed command), `svc` minor (the product-manager and the format reference change behaviour, no agent goes), `issue` patch (wording).
- **Order of the work:** reader pages drop explore before the tombstones exist (the docs check flags a page that names a tombstone), and the prompts stop naming `cplat explore`, `--explored` and `cplat spec discard` before `cplat` removes them (`cplat platform rules check` resolves what a prompt names). The plan's dependencies follow this.
- All four notes for the architect are followed: `spec related` and its test survive (module above; the test's `add_spec` helper moves into `tests/cplat/test_spec_related.py`); the tombstone check of spec 274 and the working-command list of spec 114 are updated; the 284 pointer list drops the explore prompts; the site, domain-model and spec-documents pages, the diagram and the rule register are updated.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `plugins/{component,system}/commands/explore.md` | tombstones | changed |
| `plugins/{component,system}/commands/spec.md`, `plugins/svc/agents/product-manager.md`, `plugins/svc/skills/spec-format/references/spec.md`, `plugins/issue/commands/triage.md` | no explore, no `DECIDED:` | changed |
| `scripts/check-docs.py` | tombstone by `moved-to:` | changed |
| `scripts/cplat/cplat.py` | `cplat explore` removed name | changed |
| `scripts/cplat/spec_related.py` | topic matching of `spec related` | new |
| `scripts/cplat/explore.py`, `spec_discard.py`, `retro_explore.py` | — | deleted |
| `scripts/cplat/spec.py` | no `--explored`, no `discard`, no `explored` field | changed |
| `scripts/cplat/retro.py`, `retro_report.py` | no Explore section | changed |
| `scripts/cplat/runs.py`, `runs_bench.py`, `benchmark/tasks.json` | no `explore-stop` | changed |
| `scripts/cplat/triage_act.py`, `triage_view.py` | `needs-exploring` texts | changed |
| `scripts/cplat/taintrules.py` | drop `("explore", "context")` from the read-only prefixes | changed |

## Contract

### Tombstones (AC-299.1, AC-299.2)

`plugins/component/commands/explore.md`, byte for byte:

```markdown
---
description: "Retired in 7.0: use /component:spec <description>."
moved-to: /component:spec
disable-model-invocation: true
---

Run no tool, agent or command, whatever the arguments. Reply with exactly this one line and nothing else:

`/component:explore` is retired: use `/component:spec <description>`.
```

`plugins/system/commands/explore.md`: the same with `system` for `component` in all four places.

After the change the only files under `plugins/*/commands/` with `moved-to` in their front matter are these two.

### `cplat` (AC-299.5)

| Call | Exit | stdout | stderr |
|---|---|---|---|
| `cplat explore` with any or no arguments | 2 | nothing | exactly the line `RETIRED` below and a newline |
| `cplat spec new … --explored` | 2 | nothing | argparse usage + `unrecognized arguments: --explored` |
| `cplat spec discard <id>` | 2 | nothing | argparse usage + `invalid choice: 'discard'` |
| `cplat platform runs benchmark explore-stop` | 2 | nothing | argparse usage + `invalid choice: 'explore-stop'` |
| `cplat spec related "<topic>" [--limit N] [--json]` | 0 | unchanged: rows `{"id","title","status"}` (JSON) or `<id>  <status>  <title>` lines, most matched words first, then the higher number | — |

`RETIRED`:

```text
`cplat explore` was retired in 7.0: use `cplat spec related "<topic>"`
```

None of the refused calls creates, removes or starts anything. The `cplat` usage text loses its `cplat explore context` line.

`cplat spec list --json` rows: the same keys as before minus `explored`.

### Triage texts (AC-299.4)

| Where | Key | Text |
|---|---|---|
| `triage_view.ACTION` (overview) | `needs-exploring` | `too open to spec, stays open` |
| `triage_view.PLAN` (confirm) | `needs-exploring` | `nothing posted, too open to spec, stays open` |
| `triage_act.DONE_TEXT` (result) | `needs-exploring` | `too open to spec, stays open` |
| `act --json` `next` | — | the issue is in `{"kind": "nothing", "who": "nobody", "numbers": [...], "command": null}` |
| `act --json` `choice` | — | the explore choice is gone; with nothing else to approve, the default "The triage is done. What next?" |

Labels, comments and the open state stay as they are (no call), so the next `batch` lists the issue again.

`plugins/issue/commands/triage.md` step 5: `- **needs-exploring:** too open to spec; it stays open and in the queue, with no label and no comment, because a label would hide it.` (the wording may shorten; it names no command).

### Product-manager rule 3(d) (AC-299.3)

The sentence ``For (d) the suggested answer is `explore first`, …`` becomes: `For (d) the suggested answer is the most likely reading of the request, with one or two other readings as alternatives.` Rule 3a goes. The spec commands' question loop keeps "the suggested answer first marked "(Recommended)", 1-2 alternatives" and loses the `explore first` sentence; the draft stays.

### Retro (AC-299.6)

`retro_report.build(...)` has no `explore` parameter; the report JSON has no `explore` key; the rendered report has no `## Explore` heading and no line with `kill rule`.

### Changelog fragment (AC-299.8)

`docs/changelog.d/299-retire-the-explore-commands.breaking.md` names, each with its replacement:

- `/component:explore` → `/component:spec <description>` (talk the topic through in the chat first); `/system:explore` → `/system:spec <description>`; both stay as one-line tombstones until the next major.
- `cplat explore context` → `cplat spec related "<topic>"`.
- `cplat spec new --explored`, `cplat spec discard`, `cplat platform runs benchmark explore-stop` → no replacement.
- Also: the `DECIDED:` block has no special meaning any more; `cplat spec list --json` has no `explored` field; the retro has no Explore section. `component` and `system` get a new major.

### Superseded criteria (A8)

Struck as `- ~~**AC-<old>**~~ superseded by AC-<new> on <date>: <old text>`, one Changelog line per spec:

| Old | New |
|---|---|
| AC-188.1, .3, .4, .11 | AC-299.1 |
| AC-188.2 | AC-299.5 |
| AC-188.5 | AC-299.7 |
| AC-188.6, .9 | AC-299.3 |
| AC-188.7, .8 | AC-299.6 |
| AC-188.10 | AC-299.4 |
| AC-188.12 | AC-299.8 |
| AC-274.1 | AC-299.2 |

### ADR-107

Status becomes `Retired (2026-12-31), with spec 299`; a dated section `## Retired (spec 299)` gives the figures: 17 explored specs with a mean of 0.12 revised assumptions and 6.18 amendments, against 0.10 and 2.40 for the 87 others (retro 2026-W52, issue #1811); the kill rule of AC-188.8 is met; the prompts stood at 428,015 of 428,035 allowed bytes. It names what stays: `## Notes for the architect` and the `(decided in explore)` assumptions of old specs. The ADR index row of 107 says it is retired.
