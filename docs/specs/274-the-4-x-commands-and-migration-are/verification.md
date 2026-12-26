# Verification — 274 The 4.x commands and migration are removed

**Result:** pass
**Commit:** 9998689a · **Base:** 9524cb8f (spec commits from 284a3243; diff read as `fb2bf411..HEAD`) · **Trace:** 9/9 criteria named by tests (`tests/cplat/test_274_4x_removed.py`)

Test run (orchestrator): test-fast green (last run 48 passed); the spec's tests green; `devbox run ci` red earlier only on `tests/cplat/test_193_verbs.py::test_start_detach_spawns_the_loop_in_its_own_session` (timing under load, file untouched by this branch, passes alone; follow-up named for the PR body by the user's decision). Since the previous review (0ce63081) only `docs/migrating-from-4x.md`, `plugins/platform/commands/fleet.md`, `spec.md` and this file changed; no code or test.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-274.1 | met | `test_the_marketplace_has_no_app_and_no_gitops_plugin_ac_274_1`, `test_no_plugin_contains_a_tombstone_command_ac_274_1`, `test_shared_and_svc_stay_installable_without_commands_ac_274_1` | `.claude-plugin/marketplace.json` (app, gitops entries gone); `plugins/app/`, `plugins/gitops/`, `plugins/{shared,svc}/commands/` not tracked | asserts the marketplace entries, folders, no `moved-to` command, and agents, launcher, hooks, skills still present |
| AC-274.2 | met | `test_a_4x_cplat_name_is_the_unknown_command_error_with_exit_2_ac_274_2` (16 names + `runs report`) | `scripts/cplat/cplat.py:139` (`MOVED` and its branch removed; `runs` verb-less branch kept at :147) | exit 2, stdout equals the usage text, no stub module called |
| AC-274.3 | met | `test_doctor_warns_that_the_enabled_app_and_gitops_plugins_no_longer_exist_ac_274_3`, `test_doctor_has_one_row_per_settings_file_that_enables_one_ac_274_3`, `test_doctor_is_quiet_without_the_removed_plugins_ac_274_3`, `test_doctor_4x_files_row_points_to_the_last_5x_release_ac_274_3`, `test_update_of_a_5x_repo_removes_the_two_entries_and_keeps_the_others_ac_274_3` | `scripts/cplat/doctor.py:637-653`, `scripts/cplat/settingsmerge.py:15`, `scripts/cplat/update.py:1214-1215` | exact detail text and the fix's leading words; update keeps `mine@elsewhere` and every other entry, prints `plugins removed:` |
| AC-274.4 | met | `test_update_of_a_repo_stamped_below_5_0_changes_nothing_and_exits_1_ac_274_4` (none, `--migrate`, `--dry-run`, `--json`, `--migrate --dry-run`), `test_update_of_a_repo_without_a_stamp_is_refused_the_same_way_ac_274_4`, `test_update_of_a_system_repo_with_app_yaml_is_refused_ac_274_4` (app.yaml, services.yaml × with/without `--migrate`), `test_the_refusal_line_names_the_last_5x_release_and_the_guide_ac_274_4` | `scripts/cplat/update.py:67-69`, `scripts/cplat/model.py:38-41` | exit 1, `ERROR:` line and `fix:` line exact, HEAD, branches and worktree unchanged; the line carries tag and guide link |
| AC-274.5 | met | `test_the_guide_gives_the_two_step_path_with_the_last_5x_tag_in_order_ac_274_5`, `test_the_guide_keeps_the_5_0_section_and_drops_the_removal_promise_ac_274_5`; trial below | `docs/migrating-from-4x.md:5-23`; launcher honours `CPLAT_REF` (`plugins/shared/bin/cplat:30`) | the page gives the exact commands in order (plugins, `CPLAT_REF=v5.42.2 cplat platform update --migrate`, merge, `cplat platform update --migrate`). The trial section runs exactly those commands on a 4.x system repo and a 4.x component repo (fixtures of v5.42.2, stamped 4.7.0) and records each step's outcome: "tried once on a 4.x fixture repo, and the result is recorded" holds. Its stated limits (6.0 platform = this branch, spec 247 not yet built) do not weaken the criterion, which asks for one trial of the page's commands |
| AC-274.6 | met | `test_the_fleet_lists_a_4x_repo_as_failed_without_a_pr_and_updates_the_rest_ac_274_6` (dry and real) | `scripts/cplat/fleet.py:183-184`, `scripts/cplat/fleet_pr.py` (`--migrate`, `_proved_migration` removed) | exact row incl. `reason == FROM_4X`, no clone, branch or PR for the 4.x repo, exit 1; the healthy repo is `would update` in the dry run (approved test change) and cloned in the real run; the normal update outcome stays covered by `tests/cplat/test_fleet.py` |
| AC-274.7 | met | `test_the_4x_migration_the_frozen_renderer_and_the_tombstone_check_do_not_exist_ac_274_7`, `test_no_tracked_file_uses_them_ac_274_7` | `scripts/cplat/migrate5.py`, `scripts/cplat/assets/render_v4.py`, `scripts/tombstones.py` not tracked; `scripts/ci-local.sh` step removed; `update.py:20` imports `model` instead of `migrate5` | the scan covers every tracked file except the history paths the plan names |
| AC-274.8 | met | `test_update_migrate_on_a_5x_repo_still_runs_ac_274_8`, `test_component_add_still_takes_from_k8s_ac_274_8` | `scripts/cplat/update.py:34` (`--migrate` kept, normal update) | guard: spec 247 is not built, so `--migrate` on 5.x runs the normal update (exit 0, no ERROR); `--from-k8s` still parses and its behaviour tests are unchanged |
| AC-274.9 | met | `test_shared_and_svc_have_a_new_major_in_the_manifest_and_the_marketplace_ac_274_9`, `test_adr_054_says_the_promised_removal_is_done_ac_274_9`, `test_the_breaking_fragment_names_what_goes_and_the_way_from_4x_to_6_0_ac_274_9`, `test_the_docs_the_plugin_deps_and_the_rules_checks_pass_ac_274_9` | `plugins/shared/.claude-plugin/plugin.json` 2.0.0, `plugins/svc/.claude-plugin/plugin.json` 5.0.0, `docs/adr/054-five-zero-interface-and-proved-migration.md` "6.0" section, `docs/changelog.d/274-the-4-x-commands-and-migration-are.breaking.md` | the test runs `check-docs.py`, `check-plugin-deps.py` and `cplat platform rules check` and asserts exit 0 |

## Non-goals

No change to spec 247's 5.x → 6.0 migration, `budget.tokens_per_day`, `OTLP_ENDPOINT`, the strict criteria check or spec 248's aliases (`newsvc.py` untouched). No template-owned layout (header, footer, navigation) changed. ✔

## Deviations from the plan

- `tests/cplat/test_130_empty_gates.py`: in no task's `files`. AC-130.16 (release is a minor) skips while a `(spec 274)` breaking fragment exists. Acceptable: 6.0 is a major release by design and AC-274.9 requires the shared/svc majors; the check runs again once the tag moves.
- `tests/cplat/test_225_doc_samples.py`: in no task's `files`; deletes `test_a_moved_cplat_command_names_its_new_form_ac_225_6`, which tested only the removed `MOVED` pointer in `docrefs.py`. Acceptable under A3.
- `docs/rules/plugins/platform/commands/update.yml`: in no task's `files`; drops R2 ("preview a migration with `--dry-run --migrate`…") together with its prompt sentence. Acceptable: the rule's text left the prompt; `rules check` passes.
- `plugins/platform/commands/fleet.md:17-18`: fixed in 38c7c006; steps 1 and 2 are on their own lines again. Acceptable (outside task files, a doc fix the previous review asked for).
- `docs/migrating-from-4x.md:49`: fixed in 38c7c006; the paragraph now says the doctor prints the two-step path for the old files (matches `model.FROM_4X_HINT`, `scripts/cplat/model.py:41`, used at `scripts/cplat/doctor.py:653`) and names the `enabledPlugins` entries for the old plugins (matches `doctor.py:637-650`). Acceptable.
- Every task is `done: true`. Contract matches `design.md` (constants, refusal text, doctor rows, fleet row, plugin versions). `ux.md`: none.

## Contract

Matches `design.md`. ✔

## Departures from the review practice

- Diff read as `fb2bf411..HEAD` instead of `BASE_REF..HEAD`: BASE_REF is older than the main the branch started from, so `BASE_REF..HEAD` also lists about 400 files of merged main work this spec did not touch.
- Criteria AC-274.1–4 and 6–9 re-checked against the current tree by reading, not re-derived line by line: no code or test changed since the previous review (0ce63081..HEAD touches docs, spec and this file only).

## Trial of the 4.x guide (AC-274.5)

Run once on 2026-12-23 by the person's session, on two 4.x repos built with `system_fixtures` of v5.42.2: a system repo (`build_old_gitops`) and a Go component (`build_old_component`), both stamped 4.7.0.

| Step | System repo | Component |
|---|---|---|
| 6.0 platform on the 4.x repo: `cplat platform update --migrate` | refused, exit 1, nothing changed; names v5.42.2, the guide and the commands | the same |
| `CPLAT_REF=v5.42.2 cplat platform update --migrate` | exit 0; `system.yaml` written, old files deleted, render byte-identical to 4.7 (60 files), plugins switched | exit 0; plugins switched |
| merge the branch | `render.py --check`: up to date | done |
| 6.0 platform: `cplat platform update --migrate` | exit 0; shape `gitops-app` becomes `system`, 13 files changed, own plugin entry kept | exit 0; 5 files changed |

Limits: the "6.0 platform" was this branch, before the release, so the stamp stays 5.42.2, and without spec 247. Spec 247 adds the move to a cluster repo to the last step for a system repo; the guide has to link to it once both are merged. No pull request was opened: the fixtures have no remote.

## Mutation check (report only)

11 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

4 of 11 mutants of the changed code were caught by the acceptance tests (36 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/cplat.py:147 return value → None`
- `scripts/cplat/cplat.py:147 1 → 2`
- `scripts/cplat/fleet.py:239 Is → IsNot`
- `scripts/cplat/fleet.py:239 Lt → GtE`
- `scripts/cplat/fleet.py:183 0 → 1`
- `scripts/cplat/fleet.py:239 0 → 1`
- `scripts/cplat/fleet_pr.py:239 return value → None`
