---
spec_id: 274-the-4-x-commands-and-migration-are
shape: platform
spec_hash: 8a8c996168b0
summary: Remove the 27 tombstones, the app and gitops plugins, the cplat 4.x names, the 4.x migration and its frozen renderer; a 4.x repo is refused with one line pointing to the last 5.x release
tasks:
  - id: t1
    title: Remove the tombstone commands and the app and gitops plugins
    files: [.claude-plugin/marketplace.json, plugins/app/.claude-plugin/plugin.json, plugins/app/README.md, plugins/app/commands/build.md, plugins/app/commands/plan.md, plugins/app/commands/ship.md, plugins/app/commands/spec.md, plugins/app/commands/specs.md, plugins/gitops/.claude-plugin/plugin.json, plugins/gitops/README.md, plugins/gitops/commands/addon.md, plugins/gitops/commands/compose.md, plugins/gitops/commands/promote.md, plugins/gitops/commands/secret.md, plugins/shared/commands/check-quality.md, plugins/shared/commands/doctor.md, plugins/shared/commands/fleet.md, plugins/shared/commands/new-app.md, plugins/shared/commands/new-service.md, plugins/shared/commands/report-issue.md, plugins/shared/commands/status.md, plugins/shared/commands/triage.md, plugins/shared/commands/update-service.md, plugins/svc/commands/build.md, plugins/svc/commands/fix-bug.md, plugins/svc/commands/plan.md, plugins/svc/commands/quick-task.md, plugins/svc/commands/release.md, plugins/svc/commands/ship.md, plugins/svc/commands/spec.md, plugins/svc/commands/specs.md, plugins/svc/commands/verify.md, plugins/shared/.claude-plugin/plugin.json, plugins/svc/.claude-plugin/plugin.json, plugins/shared/README.md, plugins/svc/README.md, scripts/tombstones.py, scripts/ci-local.sh, scripts/check-docs.py, tests/cplat/test_plugins_114.py, tests/cplat/test_spec_driven.py, tests/cplat/test_174_plugin_deps.py, tests/cplat/test_161_docs.py]
    covers: [AC-274.1, AC-274.7, AC-274.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: The 4.x constants, no cplat 4.x names, doctor names the removed plugins
    files: [scripts/cplat/model.py, scripts/cplat/cplat.py, scripts/docrefs.py, scripts/cplat/doctor.py, scripts/cplat/settingsmerge.py, tests/cplat/test_nouns_114.py, tests/cplat/test_model_release.py]
    covers: [AC-274.2, AC-274.3, AC-274.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: The 4.x guide, ADR-054, the breaking fragment and the superseded criteria
    files: [docs/migrating-from-4x.md, docs/adr/054-five-zero-interface-and-proved-migration.md, docs/changelog.d/274-the-4-x-commands-and-migration-are.breaking.md, docs/ARCHITECTURE.md, CLAUDE.md, .github/ISSUE_TEMPLATE/bug_report.yml, .github/ISSUE_TEMPLATE/config.yml, scripts/cplat/platrelease_state.py, docs/specs/114-the-platform-speaks-the-domain-model-5-0/spec.md]
    covers: [AC-274.5, AC-274.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Remove the 4.x migration from update and fleet; refuse a 4.x repo
    files: [scripts/cplat/update.py, scripts/cplat/fleet.py, scripts/cplat/fleet_pr.py, scripts/cplat/splitsteps.py, scripts/cplat/migrate5.py, scripts/cplat/assets/render_v4.py, tests/cplat/fixtures/render4_shop.json, tests/cplat/system_fixtures.py, tests/cplat/test_migrate_114.py, tests/cplat/test_system_render_114.py, tests/cplat/test_system_model_114.py, tests/cplat/test_resources_115_cmds.py, tests/cplat/test_update_doctor.py, tests/cplat/test_update_1173_safety.py, tests/cplat/test_update_1188_keeps.py, tests/cplat/test_update_lost.py, tests/cplat/test_rename_migration.py, tests/cplat/fleet_world.py, tests/cplat/test_fleet.py, tests/cplat/test_fleet_pr.py, tests/cplat/test_248_docs.py, tests/cplat/test_e2e_scope_134.py]
    covers: [AC-274.3, AC-274.4, AC-274.6, AC-274.7, AC-274.8]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t4
    title: The platform, api and component prompts and their versions
    files: [plugins/platform/commands/update.md, plugins/platform/commands/fleet.md, plugins/platform/commands/doctor.md, plugins/platform/README.md, plugins/platform/.claude-plugin/plugin.json, plugins/api/commands/list.md, plugins/api/.claude-plugin/plugin.json, plugins/component/commands/add.md, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json]
    covers: [AC-274.3, AC-274.4, AC-274.6, AC-274.9]
    parallel_safe: true
    depends_on: [t1]
    done: true
human_steps:
  - Before tagging 6.0.0, check that v5.42.2 is still the newest 5.x tag; otherwise change LAST_5X_TAG in scripts/cplat/model.py, docs/migrating-from-4x.md and the 274 changelog fragment to the newest one.
---

# Plan — 274 The 4.x commands and migration are removed

Levels: t1, t2, t5 run in parallel; then t3 (needs t2's constants) and t4 (shares `marketplace.json` with t1). The contract, the reasons and the list of superseded criteria are in [design.md](design.md). Approving the spec approved deleting frozen tests that test only the removed parts (A3). The PR body lists every frozen test it changes or deletes.

## t1 — Remove the tombstone commands and the app and gitops plugins

**Files:** `.claude-plugin/marketplace.json`, every file under `plugins/app/` and `plugins/gitops/`, the 9 `plugins/shared/commands/*.md`, the 9 `plugins/svc/commands/*.md`, `plugins/{shared,svc}/.claude-plugin/plugin.json`, `plugins/{shared,svc}/README.md`, `scripts/tombstones.py`, `scripts/ci-local.sh`, `scripts/check-docs.py`, `tests/cplat/test_plugins_114.py`, `tests/cplat/test_spec_driven.py`, `tests/cplat/test_174_plugin_deps.py`, `tests/cplat/test_161_docs.py`
**Covers:** AC-274.1, AC-274.7, AC-274.9
**Goal:** the marketplace holds only plugins that do something, and no plugin holds a tombstone. `shared` and `svc` keep their agents, hooks, launcher and skills under a new major.

**Implementation notes:**
- Delete the 27 tombstone files, `plugins/app/` and `plugins/gitops/` (the `commands/` folders of `shared` and `svc` disappear). Remove the `app` and `gitops` entries from `marketplace.json`. Set `shared` to 2.0.0 and `svc` to 5.0.0 in `marketplace.json` and in their `plugin.json`. Drop the `/svc:…` command list from the svc `plugin.json` description.
- `plugins/shared/README.md` and `plugins/svc/README.md`: replace the "Commands moved in 5.0" sections with one sentence saying the plugin has no commands, and where the pipeline commands live (`component`, `platform`, `issue`, `system`). Do not use the words "removed in 6.0" (design, Contract).
- Delete `scripts/tombstones.py` and the `4.x slash-command tombstones` step of `scripts/ci-local.sh`.
- `scripts/check-docs.py`: a `/<plugin>:<command>` that is not a command is accepted only while `history` is set (under a `## … 4.x …` heading). Everything else about tombstones stays: `commands()`, `live_plugins()`, the mapping exemption for tombstones. Update the module docstring sentence about tombstones.
- Tests (A3):
  - `test_plugins_114.py`: delete the AC-114.27/AC-114.65 tombstone tests and `test_app_and_gitops_hold_only_tombstones_ac_114_66`. `test_shared_holds_…_ac_114_66` asserts that `plugins/shared/commands` does not exist. Keep every other test, including `test_adopting_has_the_migration_section_ac_114_54`.
  - `test_spec_driven.py`: drop the `plugins/app/commands` assertion.
  - `test_174_plugin_deps.py`: `TOMBS = ()`; the synthetic tombstone tests of `plugin_set` stay.
  - `test_161_docs.py`: the `/svc:ship` case expects `/svc:ship is not a command`, and the history test puts its `/svc:ship` row under the `## Migrating from 4.x` heading.

**Done when:** the AC-274.1 acceptance tests and the AC-274.9 checks this task can make true pass: `python3 scripts/check-plugin-deps.py`, `uv run --with-requirements requirements-test.txt python scripts/check-docs.py`, `cplat platform rules check`, `devbox run validate` and `devbox run test-fast`.

## t2 — The 4.x constants, no cplat 4.x names, doctor names the removed plugins

**Files:** `scripts/cplat/model.py`, `scripts/cplat/cplat.py`, `scripts/docrefs.py`, `scripts/cplat/doctor.py`, `scripts/cplat/settingsmerge.py`, `tests/cplat/test_nouns_114.py`, `tests/cplat/test_model_release.py`
**Covers:** AC-274.2, AC-274.3, AC-274.4
**Goal:** a 4.x `cplat` name is an unknown command, the doctor warns about `app`/`gitops` with the fix, and the line every 4.x refusal prints exists in one place.

**Implementation notes:**
- `model.py`: add `LAST_5X_TAG`, `GUIDE_4X`, `FROM_4X` and `FROM_4X_HINT` exactly as the design's Contract gives them, and name them in the module docstring. `NOT_MIGRATED` and `NotMigrated` stay unchanged.
- `cplat.py`: delete `MOVED`, its comment and the `if name in MOVED` branch. Keep the verb-less `runs` branch. `scripts/docrefs.py`: delete the `c.MOVED` branch and the docstring mention.
- `settingsmerge.py`: reword the `DROPPED_PLUGINS` comment ("plugins that no longer exist"; none of the phrases the release flags).
- `doctor.py` `check_migration`: one `plugins (removed)` row per settings file, read from `settingsmerge.DROPPED_PLUGINS`. The 4.x-files row's fix is `model.FROM_4X_HINT`. Detail and fix texts are exactly as in the design's table. Reword the docstring of `_models` if needed.
- Tests (A3):
  - `test_nouns_114.py`: delete `test_a_4x_name_exits_2_…_ac_114_26` and `test_promote_is_instance_promote_…_ac_114_26` and the `MOVED` table; keep `MODULE_OF_OLD`/`stubs`, which the routing tests use.
  - Update the doctor tests (the `plugins (4.x)` name, `tombstones` in the detail, the `--migrate` fix) to the new rows.
  - The `not migrated to 5.0` assertions stay, because `NOT_MIGRATED` does not change.
  - `test_model_release.py`: a 4.7 command is plumbing or gone; drop the `cplat.MOVED` part.

**Done when:** the acceptance tests of AC-274.2 and of AC-274.3's doctor half pass, plus `devbox run test-fast`.

## t5 — The 4.x guide, ADR-054, the breaking fragment and the superseded criteria

**Files:** `docs/migrating-from-4x.md`, `docs/adr/054-five-zero-interface-and-proved-migration.md`, `docs/changelog.d/274-the-4-x-commands-and-migration-are.breaking.md`, `docs/ARCHITECTURE.md`, `CLAUDE.md`, `.github/ISSUE_TEMPLATE/bug_report.yml`, `.github/ISSUE_TEMPLATE/config.yml`, `scripts/cplat/platrelease_state.py`, `docs/specs/114-the-platform-speaks-the-domain-model-5-0/spec.md`
**Covers:** AC-274.5, AC-274.9
**Goal:** the owner of a 4.x repo gets exact commands to 6.0. The records say the promised removal is done.

**Implementation notes:**
- `docs/migrating-from-4x.md`: retitle it "Moving a 4.x repo to 6.0". Lead with the two-step path of the design's Guide paragraph, with the exact commands. It keeps a `## Migrating from 4.x to 5.0` section: what the `v5.42.2` migration does (byte-identical proof, plugin switch that drops `app@sdlc-foundry`), `cplat platform update --migrate` and `/platform:fleet update` for many repos. It also keeps the old-to-new table and the 4.7 model notes. `check-docs.py` and its sample markers must pass. The phrase "removed in 6.0" goes.
- `docs/adr/054-…md`: add a dated "6.0 (spec 274)" section. It says the tombstones, `app`, `gitops`, the `cplat` 4.x names, `render_v4.py` and the 4.x migration are gone, and that the promise is kept. It records that a major's update migrates only from the previous major: an older repo steps through the last release of each major in between with `CPLAT_REF=<tag>`. It also says decision 3 still governs later renames. Update the Status line.
- Changelog fragment (`breaking`): name the 27 removed commands by plugin, the `app` and `gitops` plugins, the `cplat` 4.x names, the removed 4.x migration, and the way from 4.x to 6.0 (`CPLAT_REF=v5.42.2 cplat platform update --migrate`, then `cplat platform update --migrate`, with a link to the guide). Follow `docs/changelog.d/README.md`.
- `docs/ARCHITECTURE.md` (line about `app`/`gitops` tombstones), `CLAUDE.md` ("Add an agent" step 1): drop the two plugins. The issue forms name `/issue:report`, `/component:add` and `/platform:doctor` instead of `/shared:report-issue`, `/gitops:compose` and `/shared:doctor`.
- `platrelease_state.py`: reword the `removal_promises` docstring so it does not itself match its pattern (write "removed in <major>.0").
- `docs/specs/114-…/spec.md`: strike AC-114.26, .27, .39, .40 to .49, .65, .66, .67 and .68 as `- ~~**AC-114.n**~~ superseded by AC-274.m on 2026-12-23: <old text>`, using the mapping in the design. Add one Changelog line; the status stays unchanged.

**Done when:** the AC-274.5 page tests and the AC-274.9 records tests pass, and `check-docs.py`, `cplat spec check` and `devbox run test-fast` pass. `/component:verify` runs the guide's commands once on a 4.x fixture (`system_fixtures.build_old_gitops`) and records the result in `verification.md`.

## t3 — Remove the 4.x migration from update and fleet; refuse a 4.x repo

**Files:** `scripts/cplat/update.py`, `scripts/cplat/fleet.py`, `scripts/cplat/fleet_pr.py`, `scripts/cplat/splitsteps.py`, `scripts/cplat/migrate5.py` (deleted), `scripts/cplat/assets/render_v4.py` (deleted), `tests/cplat/fixtures/render4_shop.json` (new), `tests/cplat/system_fixtures.py`, `tests/cplat/test_migrate_114.py` (deleted), `tests/cplat/test_system_render_114.py`, `tests/cplat/test_system_model_114.py`, `tests/cplat/test_resources_115_cmds.py`, `tests/cplat/test_update_doctor.py`, `tests/cplat/test_update_1173_safety.py`, `tests/cplat/test_update_1188_keeps.py`, `tests/cplat/test_update_lost.py`, `tests/cplat/test_rename_migration.py`, `tests/cplat/fleet_world.py`, `tests/cplat/test_fleet.py`, `tests/cplat/test_fleet_pr.py`, `tests/cplat/test_248_docs.py`, `tests/cplat/test_e2e_scope_134.py`
**Covers:** AC-274.3, AC-274.4, AC-274.6, AC-274.7, AC-274.8
**Goal:** `cplat platform update` and the fleet refuse a 4.x repo with the AC-274.4 line and change nothing. The 4.x conversion and the frozen renderer are gone, and `--migrate` stays as the hook for spec 247.

**Implementation notes:**
- First, while `render_v4.py` still exists, record its output for `FULL4_APP`/`FULL4_SERVICES` without pins and with `PINS` (`write_old` + `render(…, script=RENDER4)` + `generated`) into `tests/cplat/fixtures/render4_shop.json` as `{"plain": {path: text}, "pinned": {path: text}}`. `same_as_4x` in `test_system_render_114.py` loads it instead of rendering. Drop `RENDER4` from `system_fixtures.py` and its docstring. Keep `write_old`, `FULL4_*`, `build_old_gitops`, `build_old_component` and `archive_4x`, which the 4.x acceptance tests use.
- `update.py` `resolve`: the 4.x check (stamp major below 5, or `_old_files`) right after the `--data` check, raising `PlatformError(model.FROM_4X, hint=model.FROM_4X_HINT)`. Delete `import migrate5`, `RENDER_V4`, `OLD_NAMES` (`NOT_RENDERED` keeps `system.yaml`), `convert_systems`, `reference_render`, `apply_systems` and `plan_migration`. Also delete the `unmigrated` field, the `k8s/` removal, the `mig`/`migration` data, the `already migrated` line and the `--migrate` paths in `plan`/`main`. Keep the helpers the design lists.
- `update.py`: new `--migrate` help ("the migration a major release needs; a repo that needs none gets the normal update"). `_finish` reports `plugins removed: …` whenever `settings["plugins"]["removed"]` is not empty.
- `fleet.py` `_update`: the `failed` row with `model.FROM_4X` for a stamp major below 5, before the dry-run branch and before cloning. Delete the `5.0 migration` dry-run line. `fleet_pr.py`: delete the automatic `--migrate`, the `cannot migrate` special case and `_proved_migration`.
- `splitsteps.py`: systems and components come from `system.yaml` only.
- Delete `migrate5.py`, `assets/render_v4.py` and `test_migrate_114.py`.
- Other tests (A3):
  - `test_resources_115_cmds.py`: delete the AC-115.6 migration fixture and its tests.
  - `test_system_model_114.py`: drop `migrate5.py` from the scanned set.
  - `test_248_docs.py` and `test_e2e_scope_134.py`: drop the `render_v4.py` path.
  - Tests that update a repo stamped below 5.0 only to exercise the normal update move to a 5.x stamp and drop `--migrate`. These are `test_update_doctor.py`, `test_update_1173_safety.py`, `test_update_1188_keeps.py`, `test_update_lost.py` and `test_rename_migration.py`.
  - In `test_update_doctor.py`, delete `test_migrate_removes_k8s_dir_…`. `test_without_migrate_k8s_dir_is_left_alone` asserts the 4.x refusal.
  - `fleet_world.OLD` becomes a 5.x version below the current one.
  - `test_fleet.py`'s `MAJOR_OLD` tests keep the major-version hold, using a 5.x stamp against a target patched to a 6.x version. The `--migrate` reference update at its line 157 drops the flag.
  - `test_fleet_pr.py` loses nothing but proved-migration cases, if any.

**Done when:** the acceptance tests of AC-274.4, AC-274.6, AC-274.7 and AC-274.8 and the update half of AC-274.3 pass, plus `devbox run test-fast`. `git grep -n "migrate5\|render_v4\|tombstones.py"` finds nothing outside `docs/CHANGELOG.md`, `docs/changelog.d`, `docs/specs`, `docs/adr` and `tests/cplat/fixtures/e2e_scope_134_prs.json`.

## t4 — The platform, api and component prompts and their versions

**Files:** `plugins/platform/commands/update.md`, `plugins/platform/commands/fleet.md`, `plugins/platform/commands/doctor.md`, `plugins/platform/README.md`, `plugins/platform/.claude-plugin/plugin.json`, `plugins/api/commands/list.md`, `plugins/api/.claude-plugin/plugin.json`, `plugins/component/commands/add.md`, `plugins/component/.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`
**Covers:** AC-274.3, AC-274.4, AC-274.6, AC-274.9
**Goal:** the prompts describe what the code does after t2 and t3, and the plugins that changed carry new versions.

**Implementation notes:**
- `update.md`: the description and the `--migrate` paragraph lose the 4.x → 5.0 migration. A 4.x repo is refused with one line and a `fix:`, which the prompt relays verbatim, naming the guide. `--migrate` runs the migration a major needs. The "restart after a migration" sentence stays, for the `plugins removed` line.
- `fleet.md`: no `5.0 migration` preview. A 4.x repo is `failed` with the 4.x line and gets no PR.
- `doctor.md`: the `plugins (removed)` and `system.yaml` warnings and their fixes, as in the design.
- `plugins/platform/README.md`: the `/platform:update` row loses "`--migrate` converts a 4.x repo to 5.0".
- `api/commands/list.md`: on `NOT_MIGRATED`, tell the user to run `/platform:update`, which names the way.
- `component/commands/add.md`: after `--from-k8s`, the component repo deletes its `k8s/` directory in a commit of its own (the update no longer does).
- Versions in `plugin.json` and `marketplace.json`: `platform` 1.11.0, `api` 1.4.3, `component` 1.37.1. Prompts only shrink; a rule that changes keeps its register entry (`cplat platform rules check`).

**Done when:** `cplat platform rules check`, `python3 scripts/check-plugin-deps.py`, `devbox run validate` and `devbox run test-fast` pass, and the prompt tests of AC-274.4 and AC-274.6 pass, if the testers wrote any.
