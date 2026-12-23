# Design — 274 The 4.x commands and migration are removed

## Decisions

- **One line for every 4.x repo the update meets (AC-274.4, AC-274.6).** `scripts/cplat/model.py` gets the constants `LAST_5X_TAG`, `GUIDE_4X`, `FROM_4X` and `FROM_4X_HINT` (Contract below). `cplat platform update`, the fleet and the doctor import them, so the tag and the guide link live in one place. The last 5.x tag is `v5.42.2` (A2). Before 6.0.0 is tagged, a person checks that it is still the newest 5.x tag (plan `human_steps`).
- **The 4.x check comes first in `update.resolve`.** It runs after the git, platform-repo, answers-file, clean-tree and `--data` checks and before shape detection and the several-systems refusal. A 4.x system repo with several systems therefore gets the 4.x line, not the split instructions. A repo stamped below 5.0, a repo with no `.platform-version`, or any repo with `applications/*/app.yaml` or `applications/*/services.yaml` counts as 4.x. The check ignores `--migrate`, `--dry-run` and `--json`. It raises `PlatformError(FROM_4X, hint=FROM_4X_HINT)` before any change, so `cplat` exits 1.
- **`--migrate` stays as a flag.** Without spec 247 it runs the normal update. Spec 247 hooks its 5.x → 6.0 migration into this flag (AC-274.8), so this spec removes only the 4.x branch: `convert_systems`, `reference_render`, `apply_systems`, `plan_migration`, the `k8s/` removal (a v1 step that ran only inside the 4.x migration), the `unmigrated` request field, the `migration` JSON key and the line `already migrated to 5.0`. `_tree`, `_normalised`, `_digested_refs`, `_without_namespace_label`, `_without_credential_writers`, `_without_log_tailer` and `rollback` stay: `_lost`, the re-render paths and tests use them, and spec 247's byte-identical proof (AC-247.9) reuses them.
- **The fleet refuses before it clones (AC-274.6).** `fleet._update` returns a `failed` row with reason `FROM_4X` for a stamp whose major is below 5. It does this in dry runs too, and before any clone, branch or PR. A repo whose stamp cannot be read still goes through `update.resolve`, which raises the same line, and its row's reason is the error's first line. `fleet_pr` no longer passes `--migrate`, and `_proved_migration` is removed, so a major update always waits for review (as AC-247.11 also wants).
- **The doctor names the fix (AC-274.3).** `check_migration` keeps its name, because doctor tests monkeypatch it by that name. It reports one `plugins (removed)` row per settings file that enables `app@sdlc-foundry` or `gitops@sdlc-foundry`. It reads the list from `settingsmerge.DROPPED_PLUGINS`, so the doctor and the update share it. The 4.x-files row now points to `FROM_4X_HINT`. `settingsmerge` already removes the two entries on every update of a repo stamped 5.0 or later. The update now also reports `plugins removed: …` outside a migration.
- **The tombstone mechanism stays; its 5.0 instances go (AC-274.1, AC-274.7).** ADR-054 decision 3 is still the rule for a future rename (`retro_explore` already plans tombstones for `/component:explore`). So `plugin_set.is_tombstone_only`, `promptrules.is_tombstone`, the tombstone rule of `check-docs.py`, the `check-plugin-deps.py` rule and the skip in `generate-reference.mjs` stay unchanged. Deleted: the 27 command files, `plugins/app/`, `plugins/gitops/`, `scripts/tombstones.py` and its `ci-local.sh` step.
- **`check-docs.py` accepts a name that is not a command only under a `## … 4.x …` heading.** Outside that section, a removed command fails as `is not a command`, even on a line that names a live command. The 4.x guide keeps its old-to-new table under that heading.
- **The `cplat` 4.x names go (A1, AC-274.2).** `cplat.MOVED` and its branch are deleted, and so is the `MOVED` branch of `scripts/docrefs.py`. An old name falls through to the normal unknown-command path, which prints the usage and exits 2. The verb-less `cplat runs` listing (spec 122) stays.
- **The frozen 4.7 render becomes a recorded fixture.** The tests of AC-114.5, .7, .9, .12, .15, .17, .19 and .21 compare the 5.x render with what 4.7 rendered, and those checks still guard existing systems against renamed paths. Before `render_v4.py` is deleted, its output for `FULL4_APP`/`FULL4_SERVICES` is recorded once, with and without `PINS`, in `tests/cplat/fixtures/render4_shop.json`. `same_as_4x` reads that file. This is "fixtures get their documents another way" (A3).
- **Superseded criteria of spec 114 (A4).** Build task t5 strikes these in `docs/specs/114-…/spec.md`: AC-114.26 by AC-274.2; AC-114.27, AC-114.65 and AC-114.66 by AC-274.1; AC-114.39 by AC-274.3; AC-114.40 to AC-114.49 and AC-114.67 by AC-274.7; AC-114.68 by AC-274.6. AC-114.22 and AC-114.23 stay active, because the renderer's message does not change (see the departure below). AC-114.54 stays active: the guide keeps its `## Migrating from 4.x to 5.0` section and describes the 5.x migration it now runs at `v5.42.2`.
- **The rule "a major migrates from the previous major only" is recorded in ADR-054, not in a new ADR.** ADR-054 gets a dated "6.0" section. It says the promised removal is done, that a repo two majors behind first steps through the last release of the major in between (`CPLAT_REF=<tag>`), and that decision 3 still governs later renames.
- Departs from note "Users of the code to remove: … `newsvc.py`, `model.py`, … `check-plugin-deps.py`, `plugin_set.py`, `promptrules.py`, `rulescheck.py`": the generic tombstone code stays (see above). `newsvc.py` keeps its pointers for the 4.x flags, because spec 248 (AC-248.1 tests) re-asserted them for 6.0 and A1 covers command names, not flags. `model.py` changes only by gaining the 4.x constants.
- Departs from note "`alerts.py` and `alertsources.py` … can say the same line as AC-274.4 or drop the case": both keep `model.NOT_MIGRATED`. Changing it would mean changing the renderer's equal constant (`templates/system/scripts/render.py`, ADR-054 decision 1), which spec 247 rewrites, and would supersede AC-114.22 and AC-114.23. The old line sends the user to `cplat platform update`, which now prints the AC-274.4 line.
- Departs from note "the rule register's entries for them go too": `docs/rules/register.yml` has no entry for the tombstones. Its one mention is a `baseline.history` reason, which is history and never edited. The prompt size only falls, so no rebaseline is needed.
- **Order (A5).** Spec 247 is approved but not built. This plan keeps `--migrate` as the hook 247 uses. Conflicts in `update.py`, `doctor.py`, `marketplace.json` and `plugins/platform/commands/update.md` go to the land re-plan, whichever spec lands second.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/model.py` | `LAST_5X_TAG`, `GUIDE_4X`, `FROM_4X`, `FROM_4X_HINT` | changed |
| `scripts/cplat/update.py` | 4.x refusal first; 4.x migration and `k8s/` removal gone; `plugins removed` line | changed |
| `scripts/cplat/fleet.py`, `fleet_pr.py` | 4.x row `failed` before cloning; no automatic `--migrate`, no proved-migration merge | changed |
| `scripts/cplat/doctor.py`, `settingsmerge.py` | `plugins (removed)` rows from the shared `DROPPED_PLUGINS` | changed |
| `scripts/cplat/splitsteps.py` | reads `system.yaml` only (no 4.x `app.yaml`/`services.yaml` branch) | changed |
| `scripts/cplat/cplat.py`, `scripts/docrefs.py` | no `MOVED` table | changed |
| `scripts/check-docs.py` | non-commands allowed only in a 4.x section | changed |
| `scripts/cplat/migrate5.py`, `scripts/cplat/assets/render_v4.py`, `scripts/tombstones.py`, `plugins/app/`, `plugins/gitops/`, `plugins/{shared,svc}/commands/` | — | deleted |

## Contract

**Constants** (`scripts/cplat/model.py`):

```python
LAST_5X_TAG = "v5.42.2"
GUIDE_4X = "https://github.com/ika100/sdlc-foundry/blob/main/docs/migrating-from-4x.md"
FROM_4X = f"6.0 cannot update a 4.x repo: move it to the last 5.x release ({LAST_5X_TAG}) first, as {GUIDE_4X} describes"
FROM_4X_HINT = f"CPLAT_REF={LAST_5X_TAG} cplat platform update --migrate, merge its PR, then cplat platform update --migrate"
```

The phrases "removed in 6.0", "leaves the marketplace in 6.0" and "removed from the marketplace in 6.0" appear in no tracked file outside the excluded paths, because `platrelease_state.removal_promises` would flag them at the 6.0 release. The reworded `settingsmerge` comment and doctor text use "no longer exist".

**`cplat platform update` on a 4.x repo** (AC-274.4), with any of `--migrate`, `--dry-run`, `--json`: exit 1, nothing written, no branch. Stderr:

```
ERROR: 6.0 cannot update a 4.x repo: move it to the last 5.x release (v5.42.2) first, as https://github.com/ika100/sdlc-foundry/blob/main/docs/migrating-from-4x.md describes
  fix: CPLAT_REF=v5.42.2 cplat platform update --migrate, merge its PR, then cplat platform update --migrate
```

**`cplat platform update` on a repo stamped 5.0 or later** (AC-274.3, AC-274.8): `enabledPlugins` loses `app@sdlc-foundry` and `gitops@sdlc-foundry` and keeps every other entry. When it lost any, `did` has `plugins removed: <comma-separated>`. `--json` keeps `settings.plugins.{added,removed}` and has no `migration` key. `--migrate` is accepted and runs the normal update (spec 247 adds its migration).

**`cplat <4.x name> …`** (AC-274.2), for `new-app status app-ship new-service compose ship build addon promote secret smoke triage doctor update-service fleet retro`, and for `runs <verb>`: the usage text on stdout, exit 2. No module of that name is imported.

**Doctor rows** (AC-274.3), from `check_migration(repo)`:

| name | status | detail | fix |
|---|---|---|---|
| `plugins (removed)` | `warn` | `<names> enabled in .claude/settings.json: these plugins no longer exist` | `delete <names> from enabledPlugins in .claude/settings.json (cplat platform update does it)` |
| `plugins (removed)` | `warn` | `<names> enabled in ~/.claude/settings.json: these plugins no longer exist` | `delete <names> from enabledPlugins in ~/.claude/settings.json` |
| `system.yaml` | `warn` | `4.x files still in place: <paths>` | `FROM_4X_HINT` |

`<names>` lists the enabled ones of `settingsmerge.DROPPED_PLUGINS`, comma-separated, in that order. There is one row per file that enables one of them with value `true`.

**Fleet row** (AC-274.6) for a repo whose stamp major is below 5, in `update` and in `update --dry-run`: `{"repo": <slug>, "from": <old>, "to": null, "outcome": "failed", "reason": FROM_4X, "pr": null}`. There is no clone, branch or PR, and every other repo is processed as before. The exit code is 1, as for any failed row.

**Plugins** (AC-274.1, AC-274.9): the marketplace has no `app` and no `gitops` entry, and `plugins/app/` and `plugins/gitops/` do not exist. `shared` is 2.0.0 and `svc` is 5.0.0 in both `marketplace.json` and their `plugin.json`, and neither has a `commands/` folder. `platform` is 1.11.0, `api` is 1.4.3 and `component` is 1.37.1, for their prompt edits.

**Guide** (AC-274.5): `docs/migrating-from-4x.md` gives, in order: update the plugins; in each 4.x repo, `CPLAT_REF=v5.42.2 cplat platform update --migrate` (or `CPLAT_REF=v5.42.2 cplat platform fleet update` for many repos); merge; then `cplat platform update --migrate` with the 6.0 platform. It keeps a `## Migrating from 4.x to 5.0` section describing what the `v5.42.2` migration does (byte-identical proof, the plugin switch that drops `app@sdlc-foundry`) and the old-to-new table.
