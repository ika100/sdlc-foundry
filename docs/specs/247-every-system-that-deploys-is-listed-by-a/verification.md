# Verification — 247 Every system that deploys is listed by a cluster repo

**Result:** pass
**Commit:** fb9ec3a0 · **Base:** 9524cb8f · **Trace:** 11/11 criteria named by tests (`missing: []`) · **CI:** `devbox run ci` green on 1fa167c4 (18900 passed, 56 skipped; log `20261223-110703-ci.log`). The only commit after that, fb9ec3a0, changes `spec.md` and nothing else.

Departure: `git diff 9524cb8f..HEAD` also carries about 340 files that other specs merged from main. The review covers this spec's paths: `scripts/cplat`, `templates/system`, `templates/cluster-gitops`, `tests/cplat/test_247_*`, `tests/e2e`, ADR-162 and the 247 changelog fragment. It reads the delta since the last verified commit (30e89c6e) line by line, because that delta holds the AC-247.9 amendment (t9 reopened). The code of the other criteria is unchanged since 30e89c6e, so their line references below still hold.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-247.1 | met | `tests/cplat/test_247_render.py::test_ac_247_1_render_writes_no_operators_folder_and_no_operator_application`, `::test_ac_247_1_an_operators_key_fails_the_render_with_one_line`, `::test_ac_247_1_the_old_copier_answers_fail_the_render_with_one_line`, `::test_ac_247_1_operator_needs_*`, `::test_ac_247_1_doctor_compares_exactly_the_operators_operator_needs_names`, `::test_ac_247_1_a_cluster_repo_with_an_unchanged_cluster_yaml_renders_the_same_tree`; `test_cache_118_cmds.py` | `templates/system/scripts/render.py:812`, `:4674` (`operator_needs`), `:4954` (`refuse_old_inputs`); `templates/cluster-gitops/scripts/check.py:62-67`; `scripts/cplat/doctor.py:720`, `:940` | The tests match the one-line refusals exactly and check each needs set for exact equality. Kyverno follows the effective policy (deferral approved 2026-12-19). |
| AC-247.2 | met | `tests/cplat/test_247_render.py::test_ac_247_2_*` (10); `test_cluster_125_check.py` | `templates/cluster-gitops/scripts/check.py:77`, `:83`, `:86`, `:352` | One line per system. The `SYSTEMS_TOKEN` step is asserted by value for both the unset and the unreadable case. |
| AC-247.3 | met | `tests/cplat/test_247_render.py::test_ac_247_3_the_pointer_prints_one_line_exits_1_and_changes_nothing` (3 recipes), `::test_ac_247_3_the_system_repo_no_longer_ships_bootstrap_sh`; `test_cluster_down_name_1182.py` | `templates/system/scripts/cluster-pointer.sh:6-7`, `templates/system/devbox.json:19-21` | Stubbed kubectl, k3d, docker and helm are never called. The tree is unchanged, and the run exits 1 with one line. |
| AC-247.4 | met | `tests/cplat/test_247_commands.py::test_ac_247_4_*` (9); `tests/cplat/test_142_operators_local.py::test_a_missing_operator_stops_the_ship_naming_the_cluster_pr_ac_247_4` and 2 more | `scripts/cplat/clusterops.py:216`, `:254-256`; `scripts/cplat/addon.py:44`; `scripts/cplat/systemset.py:71`; `scripts/cplat/appship.py:246-250`, `:284`; `scripts/cplat/appship_joint.py:483` | The tests cover `/resource:add`, `/system:set` and `/component:set`: PR URL, PR reuse, several cluster repos, none. "Never applies operators" is checked from source only (see the open test-review findings), and the code at `appship.py:246-250` confirms it. |
| AC-247.5 | met | `tests/cplat/test_247_new.py::test_ac_247_5_*` (10) | `scripts/cplat/newapp.py:195`, `:218`, `:324-326`; `scripts/cplat/clusterrepo.py`; `scripts/cplat/clusterops.py:25`; `templates/cluster-gitops/cluster.yaml.jinja` | Covered: a private repo with the topic; the first commit lists the system, the needs and `lgtm`; the steps in order; the check passes after the merge with the secret set; no `secret set` or `pr merge` call. A real merge with a real `SYSTEMS_TOKEN` is not exercised (open test-review finding). |
| AC-247.6 | met | `tests/cplat/test_247_new.py::test_ac_247_6_*` (8) | `scripts/cplat/newapp.py:286`, `:307`, `:340`, `:343` | Both refusals happen before any repo is created. Nothing to deploy prints the exact line. |
| AC-247.7 | met | `tests/cplat/test_247_migrate.py::test_ac_247_7_*` (7); `tests/e2e/lib/upgrade-system.sh` | `scripts/cplat/migrate6.py:287-290`, `:309`, `:652`; `scripts/cplat/update.py:101-105` | Snapshots prove that the dry run changes nothing. The steps and every "why" are matched. |
| AC-247.8 | met | `tests/cplat/test_247_migrate.py::test_ac_247_8_*` (9) | `scripts/cplat/migrate6.py:108-119`, `:213`, `:234-242`, `:374`, `:614-623` | Each of the three stops leaves the snapshots unchanged. External operators get the installed chart version, and the token step appears only for a created repo. |
| AC-247.9 (amended 2026-12-23) | met | `tests/cplat/test_247_migrate.py::test_ac_247_9_a_cluster_pr_that_is_not_merged_makes_the_second_run_wait`, `::…_without_a_kube_context_the_takeover_cannot_be_proved`, `::…_platform_operators_not_synced_from_the_cluster_repo_stops_the_run`, `::…_no_flag_skips_the_takeover_check`, `::…_after_the_takeover_both_prs_open_and_the_render_is_byte_identical`, `::…_the_hook_jobs_that_waited_for_an_operator_may_differ_and_are_listed`, `::…_template_changes_since_5x_do_not_stop_the_migration_and_are_listed`, `::…_a_render_that_differs_stops_the_migration_naming_the_files`, `::…_the_registration_prs_check_passes_once_the_system_repo_pr_is_merged`, `::…_a_system_the_cluster_already_lists_needs_one_run_with_only_the_system_pr` | `scripts/cplat/migrate6.py:254` (`prove_takeover`), `:410` (`owner_render` with `scripts=`: the candidate renderer on a copy from before the migration), `:485-488` (byte comparison and stop), `:490` (drift against the 5.x owner render), `:493` (hook Jobs), `:512` (`system_body`, heading "Template changes since …"), `:596-602` | Drift test: a 5.x renderer with a different label migrates with rc 0. The PR body lists the drift files under their own heading, and all of them are in `applications/` or `bootstrap/`. Stop test: a stray edit left by the update exits 1, names `deployment.yaml` and leaves the snapshots unchanged with no branch. The byte-identical test also bounds "changes nothing else" with an allowlist of changed paths. Minor: the stop message still says "differs from the 5.x render" although it now compares with the candidate render. The wording does not break the criterion, because the files are named. |
| AC-247.10 | met | `tests/e2e/migrate.sh` (job `e2e-migrate`); `tests/cplat/test_247_delivery.py::test_ac_247_10_*` (3) | `tests/e2e/migrate.sh:224-237`, `:257`, `:268`, `:278`, `:288-308`; `.github/workflows/e2e.yml` | Unchanged since 30e89c6e. The script asserts UIDs, no restarts, the data and the adoption. It needs a cluster, so the proof is the green `e2e-migrate` job on the PR (open test-review finding). |
| AC-247.11 | met | `tests/cplat/test_247_delivery.py::test_ac_247_11_*` (7) | `docs/changelog.d/247-cluster-repo-owns-operators.breaking.md`, `docs/adr/162-cluster-repo-owns-operators.md`, `docs/CLUSTERS.md`, `docs/QUICKSTART.md`, `scripts/cplat/update.py:101-105`, `scripts/cplat/fleet_pr.py:220-221` | The fragment is now `.breaking.md`, so the release puts it in the BREAKING section (ADR-078). `changelog_entry` still finds the BREAKING lead by content. Minor: the `if frag.is_file()` branch at `test_247_delivery.py:55-57` names the old `.changed.md` path and no longer runs. The content assertion above it still holds, so the test is not looser. |

## Non-goals

- No code was added for: systems of several owners, a new noun, key or command, #268, or a deployment repo. ✔
- Only the migration refuses several systems (`migrate6.py:287-290`). The `gitops-app` → `system` rename came from main (#1557). ✔
- No old k3d cluster, namespace, operator or data is deleted. `tests/e2e/migrate.sh` removes only its own test cluster. ✔
- No template-owned header, footer or navigation changed for this spec. ✔

## Deviations from the plan

- These files are in no task's `files` since the last verification. All are acceptable:
  - `scripts/upgrade-render-check.py`: it prints the tail of the builder logs on failure, which is diagnostics only.
  - `tests/e2e/lib/upgrade-system.sh`: the upgrade render check now takes a 5.x system through `--migrate` in local mode. It drops `operators/root.yaml` before run 2, which skips the takeover proof inside that render check only. AC-247.9's takeover is proved by `test_247_migrate.py`, and AC-247.10's by `migrate.sh` with a real bootstrap.
  - `tests/cplat/test_180_repo_rules.py`, `tests/cplat/test_seaweedfs_operator_first_926.py`: flakes under load made deterministic (3f35fc4a). No assertion changed.
  - `tests/cplat/test_142_cluster_bootstrap_ff.py`: it now runs the cluster repo's `bootstrap.sh` against a stale clone. That closes the AC-142.3 follow-up from the earlier verification.
- Deviations carried over from the earlier verification, still acceptable:
  - Legacy tests and fixtures were adapted to the 6.0 inputs, which t1 allows.
  - The t12 prompt files did not change: `new.md` passes `$ARGUMENTS` through.
  - `bootstrap_line` prints `devbox run bootstrap in <org>/<cluster>`.
- Every task is `done: true`. The t9 amendment is recorded in `plan.md`. There is no `ux.md`.

## Contract

Matches `design.md`, with two exceptions: the bootstrap-line form noted above, and the t9 amendment, which `plan.md` records.

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_247_render.py` | template path `templates/gitops-app` → `templates/system` (#1557) | rename on main | no: paths only, the needs sets are still exact |
| `tests/cplat/test_247_commands.py` | api uses `orders-db`; fixture clusters list kyverno; `component set --uses orders-db` (person, 2026-12-19) | operator only for used resources; `set` has no `--generate` | no: every line assertion is kept, and the missing-operator path still runs |
| `tests/cplat/test_247_migrate.py` | AC-247.9 amended (person, 6db7e6fd): drift from 5.x no longer stops; new `template_changes_since_5x_do_not_stop_the_migration_and_are_listed` | criterion changed | no: the stop test now uses a difference the migration itself causes (a stray edit through `update.execute`) and still asserts rc 1, the named files, unchanged snapshots and no branch |
| `tests/cplat/support_247_migrate.py` | stubs widened | fixture only | no: `tree_of(...) == owner_render_of(...)` is unchanged |
| `tests/cplat/test_247_delivery.py` | ADR 153 → 162 (person, 2026-12-20) | number taken | no: the content checks are kept |
| `tests/cplat/test_174_plugin_deps.py` | system and platform plugins at major 2 | 6.0 breaking bump | no |
| `tests/cplat/test_247_new.py` | shape id `gitops-app` → `system` (#1557) | rename on main | no: one id string |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_247_commands.py::test_ac_247_4_ship_never_applies_operators_and_stops_before_deploying` | AC-247.4 | Source check only: it reads `appship.py` for the gate's position. The three AC-247.4 ship tests in `test_142_operators_local.py` assert the stop by value. |
| `tests/cplat/test_247_new.py` (check after merge) | AC-247.5 | A real merge and a real `SYSTEMS_TOKEN` are not exercised. Stubs run `check.py` with the token set. |
| `tests/cplat/test_247_delivery.py::test_ac_247_10_*` | AC-247.10 | Delivery check only (job and script exist). The `e2e-migrate` job on the PR is the proof. |

## Mutation check

Started in the background and not awaited. Report only (spec 152).

## Mutation check (report only)

0 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

No mutant was tested: the acceptance tests alone used the time budget (spec 152, report only).
