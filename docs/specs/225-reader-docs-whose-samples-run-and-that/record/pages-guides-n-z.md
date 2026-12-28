# Pages: guides N to Z (task c5)

Date: 2026-11-28. Sources compared: `plugins/*/commands/*.md`, `plugins/*/agents/*.md`, `scripts/cplat/*`, `templates/*`, `shapes.yml`, `devbox.json`.

| Page | Result |
|---|---|
| `docs/REVIEWING-A-SPEC.md` | fixed: the red flag about earlier specs said the old criterion is "struck through as withdrawn"; the product-manager marks the new criterion `(replaces AC-<NNN>.<n>)` and the old one `superseded by` it |
| `docs/UPGRADES.md` | consistent |
| `docs/USER-JOURNEY.md` | fixed: the gitops repo is `<owner>/<system>-gitops` (was `<you>/taskboard`, also in `--system` and `bootstrap`); build phase 3 is one `devbox run ci` with an agent only for a red gate (was three parallel agents); `/instance:secret set` takes `<component>/<env>`; triage also routes `needs-exploring`; shape list and starter set are generated regions |
| `docs/self-hosted-runners.md` | fixed: the reference image linked a private repository no reader can open (checked 2026-12-27, when the page joined the site, against `templates/*/.github/workflows/ci.yml`, `templates/system/.github/workflows/alerts.yml`, `scripts/cplat/doctor.py` and `scripts/cplat/assets/workflows/cplat-retro.yml`; the timings of the ARC section are not checkable) |
| `docs/templates.md` | fixed: the shape list is the generated `shapes` region (it lacked `cluster-gitops` in the sentence); plugin per shape kept in one sentence from `shapes.yml` |
| `docs/unattended-delivery.md` | consistent |

## Blocks by marker

- ``docs/USER-JOURNEY.md``, Line: `cd taskboard-api && devbox shell` block, Marker: manual, Result: manual: needs the repository created in chapter 2, devbox and network access
- ``docs/unattended-delivery.md``, Line: `cplat headless` block, Marker: manual, Result: manual: starts Claude Code sessions on a real repository and needs a Claude account

The other fenced blocks on these pages have no language or are `text`, `xml` or `mermaid`, so they need no marker. `docsamples_run.py --mode fast` over the five pages: 0 run, 0 failed.

## Statements compared

- `/system:new` takes a manifest with `system`, `owner`, `components`; creates `<system>-gitops` plus each component, `--resume`, `--public`, `--no-github` (`plugins/system/commands/new.md`, `cplat system new --dry-run --no-github` on a sample manifest; `scripts/cplat/newapp.py` line 139 for the repo name, `templates/gitops-app/applications/{{ app_name }}/`).
- `devbox run bootstrap` with `KUBE_CONTEXT`, `cluster-up`, `cluster-down`, local cluster name `<app>-local`, host `{component}.{system}-dev.localhost` (`templates/gitops-app/devbox.json`, `scripts/local-cluster.sh`, `system.yaml.jinja`).
- `/component:new` flags and defaults (`plugins/component/commands/new.md`); `/component:add` and `/component:set` flags (`plugins/component/commands/add.md`, `scripts/cplat/compose.py`); web template routes `/api/health|ready|metrics` (`templates/web-nextjs/app/api`).
- `/component:build` phases 0 to 7 (`plugins/component/commands/build.md`): phase 3 corrected.
- `/instance:promote` flags, digest rule, prod gate (`plugins/instance/commands/promote.md`); `/instance:secret` argument form (`scripts/cplat/secret.py`).
- `/system:set --observability`, `/resource:add --type` flags (command files).
- Triage classes and priority (`plugins/issue/commands/triage.md`); dispatcher default rules start `label:p0` (`scripts/cplat/dispatch_policy.py`).
- Upgrades: 60 minute backup rule, 15 minute health wait, ConfigMap `<system>-<resource>-upgrade`, supported majors and deprecated 15, `--component-dir`, `--context`, `--verify` (`scripts/cplat/upgrade.py`, `upgradeverify.py`, `update.py`, `doctor.py`, `templates/gitops-app/scripts/render.py`).
- Template guide: `_templates_suffix`, `_answers_file`, `scripts/gate.sh`, `.claude/project-notes.md`, `bump_template_pins.py` `UPDATERS` list, `smoke-<id>` recipes (`templates/service-go`, `scripts/bump_template_pins.py`, `devbox.json`).
- Headless flags, default `acceptEdits`, logs path, budget defaults and scaling, loop guard default `10/5`, auto-issue cap of 10 per 24 h (`scripts/cplat/headless.py`, `budget.py`, `autoissue.py`).
- Spec review: criteria cap of 12, assumptions and open questions, approve and amend commands (`plugins/svc/agents/product-manager.md`, `plugins/component/commands/spec.md`).

Note: for `docs/unattended-delivery.md` the loops, ADR-linked rules and the long budget and policy prose are not checkable against code; the statements compared are listed below.
