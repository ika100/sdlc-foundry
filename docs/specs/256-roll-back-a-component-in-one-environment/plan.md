---
spec_id: 256-roll-back-a-component-in-one-environment
shape: platform
spec_hash: cbba58a89b05
summary: cplat instance rollback and /instance:rollback pin a component back to a version its environment ran before, with promotion's gates
tasks:
  - id: t1
    title: Pin history per environment (pinhistory.py), dev rollback reads it
    files: [scripts/cplat/pinhistory.py, scripts/cplat/promote.py, tests/cplat/test_pinhistory.py]
    covers: [AC-256.1, AC-256.5, AC-256.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Rollback gates and output lines (rollback_gates.py)
    files: [scripts/cplat/rollback_gates.py, tests/cplat/test_rollback_gates.py]
    covers: [AC-256.2, AC-256.3, AC-256.5, AC-256.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: cplat instance rollback command
    files: [scripts/cplat/rollback.py, scripts/cplat/cplat.py, tests/cplat/test_rollback_cmd.py]
    covers: [AC-256.1, AC-256.2, AC-256.3, AC-256.4, AC-256.5, AC-256.6, AC-256.7]
    parallel_safe: true
    depends_on: [t1, t3]
    done: true
  - id: t4
    title: /instance:rollback command, plugin bump, promote step 4
    files: [plugins/instance/commands/rollback.md, plugins/instance/commands/promote.md, plugins/instance/README.md, plugins/instance/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/rules/plugins/instance/commands/rollback.yml, tests/cplat/test_plugins_114.py]
    covers: [AC-256.3, AC-256.7, AC-256.8]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t5
    title: Delivery guide, site page, AGENTS.md and changelog fragment
    files: [docs/HOW-IT-WORKS.md, site/src/content/docs/scenarios/promote-safely.md, docs/AGENTS.md, docs/changelog.d/256-roll-back-a-component.added.md]
    covers: [AC-256.8]
    parallel_safe: true
    depends_on: [t4]
    done: true
human_steps:
  - "Only if `cplat platform rules check` reports the prompts over `baseline.prompt_bytes` after t4: run the quick-task and build benchmarks, then `cplat platform rules rebaseline --reason \"/instance:rollback adds one command prompt\"` and commit docs/rules/register.yml"
---

# Plan — 256 Roll back a component in one environment

Levels: t1 and t3 run at the same time, then t2, then t4, then t5. The binding interfaces are in [design.md](design.md), under Contract. No template, rendered file or workflow changes (AC-256.7), so no `/platform:update` and no gitops task.

## t1 — Pin history per environment (pinhistory.py), dev rollback reads it

**Files:** scripts/cplat/pinhistory.py, scripts/cplat/promote.py, tests/cplat/test_pinhistory.py
**Covers:** AC-256.1, AC-256.5, AC-256.7
**Goal:** One module reads a component's pin history in one environment from git. It applies the previous-version rule and tells when a tag ran. The existing dev rollback uses it, without any change in behaviour.

**Implementation notes:**
- `@dataclass(frozen=True) class PinChange: commit: str; date: str; tag: str; before: str | None; subject: str; rollback: bool`.
- `changes(repo: Path, app_dir: Path, env: str, component: str) -> list[PinChange]`, newest first. Run `git log --format=%H%x1f%cs%x1f%s -- <rel>` with `rel = (app_dir / model.pin_path(env, component)).relative_to(repo)`, then `git show <rev>:<rel>` and `model.pin_of`. Keep only revisions where the value changed against the next older one. A revision where the file is unreadable is skipped, as `_dev_pins_before` does.
- `ROLLBACK = re.compile(r"^chore\(rollback\):|^chore\(promote\): rollback\b")` sets `rollback`.
- `previous(changes) -> str | None`: the pseudocode in design.md. `latest` is never returned.
- `ran(changes) -> set[str]`: every tag and `before` except `latest`. `ran_between(changes, tag) -> tuple[str, str] | None`.
- `promote._dev_pins_before` returns `pinhistory.ran(pinhistory.changes(repo, app_dir, "dev", component))`, keeping its name and signature (AC-256.5 guard). Nothing else in promote.py changes.
- Unit tests build a temporary git repo with pin commits, including two consecutive rollbacks and a render-only commit that leaves the tag as it is.

**Done when:** `tests/cplat/test_pinhistory.py` passes, the existing promote and dev-rollback tests (`test_124_actions.py`, `test_190_environment_limit.py`, `test_226_writers.py`) stay green, and the AC-256.1 history cases of the acceptance tests that need only `pinhistory` pass.

## t3 — Rollback gates and output lines (rollback_gates.py)

**Files:** scripts/cplat/rollback_gates.py, tests/cplat/test_rollback_gates.py
**Covers:** AC-256.2, AC-256.3, AC-256.5, AC-256.6
**Goal:** Pure functions, with no I/O, for every gate and every fixed line of the contract, so that the command only assembles them.

**Implementation notes:**
- `reason_problem(env, reason, dry_run) -> str | None`: staging and prod, not dry-run, need at least 3 words.
- `confirm_problem(env, confirm) -> str | None`: `--confirm` is valid only as `prod` with `--env prod`.
- `unattended(environ: Mapping[str, str]) -> bool`: `CPLAT_HEADLESS` or `CPLAT_UNIT` is non-empty.
- `autonomy_problem(env, levels: dict[str, str], unattended: bool, dry_run: bool) -> str | None`: prod is always refused when unattended. Dev and staging are refused below `act`. Dry-run is never refused.
- `about_line(pairs) -> str` (the `ABOUT TO ROLL BACK PRODUCTION` line), `digest_line(previous, start, end) -> str`, `DEV_LINE`.
- `db_warnings(component, previous, databases: list[str], migrate: bool) -> list[str]`: one line per database. Exactly one line when `migrate` is declared without a database (`its database`).
- `title(pairs, env) -> str` (shortens `sha-<40>` to `sha-<7>`), `branch(names, env) -> str`, `body(...) -> str`, all per design.md.

**Done when:** `tests/cplat/test_rollback_gates.py` passes, and the line-level acceptance checks for AC-256.3 and AC-256.6 that call these functions pass.

## t2 — cplat instance rollback command

**Files:** scripts/cplat/rollback.py, scripts/cplat/cplat.py, tests/cplat/test_rollback_cmd.py
**Covers:** AC-256.1, AC-256.2, AC-256.3, AC-256.4, AC-256.5, AC-256.6, AC-256.7
**Goal:** The `cplat instance rollback` verb as the contract describes it: the preview, the refusals in their fixed order, all or nothing for several components, and the one PR.

**Implementation notes:**
- Register `"rollback": ("rollback", [])` under `instance` in `cplat.py` `NOUNS`. `rollback.main(argv) -> int` and `build_parser()` follow `promote.py`.
- `gh(args, cwd)` wrapper (tests replace it). It covers the open-PR check (`gh pr list --state open --json number,url,files --limit 100`), the repo slug (`gh repo view --json nameWithOwner`) and set-by (`gh api repos/<slug>/commits/<sha>/pulls`). Set-by falls back to `(#n)` in the subject, then to the commit.
- Check every component before writing anything, in the design.md order. Collect the per-component results, then apply the gates from `rollback_gates`.
- The database warning reads `uses` resources of type `database` from `model.load_dir`, and the raw `migrate` key from `gitops.load(app_dir)`.
- Prod without `--confirm prod`: emit the preview, print `about_line`, return 1. With it: open the PR and never merge.
- Write: `model.write_pin` per component, then `gitops.render(repo)`. Then check `gitops.rendered_changes(repo)` against the allowed paths. On any failure call `gitops.discard_changes` and raise. Then `gitops.open_pr(repo, branch, title, body)`.
- Fill the `--json` keys of the contract. The undo line is `cplat instance rollback <c> --env <e> --to <current>`.
- `promote.py` stays untouched here: the dev form `promote --to dev --version` keeps working (AC-256.5), and promote behaves as before (AC-256.7).
- Unit tests use a temporary gitops repo fixture like `test_promote_*`, with `gh`, `registry.gh` and `gitops.open_pr` replaced.

**Done when:** the acceptance tests for AC-256.1 to AC-256.7 pass, `tests/cplat/test_rollback_cmd.py` passes, and `devbox run test-fast` is green.

## t4 — /instance:rollback command, plugin bump, promote step 4

**Files:** plugins/instance/commands/rollback.md, plugins/instance/commands/promote.md, plugins/instance/README.md, plugins/instance/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/rules/plugins/instance/commands/rollback.yml, tests/cplat/test_plugins_114.py
**Covers:** AC-256.3, AC-256.7, AC-256.8
**Goal:** The slash command that drives the person's gate, and the promotion command pointing to it.

**Implementation notes:**
- Description: `Roll one or more components of one environment back to the version it ran before; one PR, prod needs an explicit yes. Usage: /instance:rollback <component...> --env <env> [--to <version>] --reason "<text>"` (≤260 chars, `$ARGUMENTS` in the body).
- Body steps as in design.md (`/instance:rollback`). For the wait and the `RED:` handling, refer to `promote.md` step 5 instead of repeating it, so the prompt bytes stay small. Every rule sentence carries a reason. The prod sentence is `**Hard rule:**` and is registered with `hard: prod-needs-explicit-confirm` (an existing key, so `register.yml` does not change).
- In `promote.md` step 4, replace "Rollback = revert the merged PR." with a pointer to `/instance:rollback`. Shorten elsewhere in promote.md where possible, to offset the new file against the baseline.
- `docs/rules/plugins/instance/commands/rollback.yml`: one entry per rule sentence (`R1…`), with the classes and sources.
- Bump the `instance` plugin from 1.8.4 to 1.9.0 in `plugin.json` and `marketplace.json`. Add `/instance:rollback` to both descriptions and to the README table.
- `test_plugins_114.py`: add `rollback` to `WORKING["instance"]`, and change the count 47 to 48 with its comment (`spec 256: plus /instance:rollback`).
- Run `cplat platform rules check --only plugins/instance/commands/rollback.md`, then the full check. If the total is over the baseline, see human_steps.

**Done when:** `cplat platform rules check`, `devbox run validate` and `tests/cplat/test_plugins_114.py` pass, and the AC-256.8 check on promote.md passes.

## t5 — Delivery guide, site page, AGENTS.md and changelog fragment

**Files:** docs/HOW-IT-WORKS.md, site/src/content/docs/scenarios/promote-safely.md, docs/AGENTS.md, docs/changelog.d/256-roll-back-a-component.added.md
**Covers:** AC-256.8
**Goal:** The guides name `/instance:rollback` instead of "revert the PR".

**Implementation notes:**
- `HOW-IT-WORKS.md:157`: replace "To roll back, revert it." with a short subsection that covers:
  - how the previous version is found: the pin history, skipping versions a rollback moved away from, and `--to`;
  - the prod gate: preview, explicit yes, `--confirm prod`, review, no digest check, and never unattended;
  - the database warning: no downgrade, with `/resource:restore` for data;
  - that dev follows main.
- `promote-safely.md` "What you get": the rollback bullet points to `/instance:rollback`.
- `AGENTS.md:251`: list `/instance:rollback` and `cplat instance rollback` with the other cplat-only commands.
- The changelog fragment, in the format of `docs/changelog.d/README.md`, lists `/instance:rollback` and `cplat instance rollback`.

**Done when:** the AC-256.8 acceptance tests pass, `scripts/check-docs.py` and the Markdown link check are green, and `cplat platform pr-check` finds the fragment.
