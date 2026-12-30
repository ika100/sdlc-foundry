# Verification — 247 Every system that deploys is listed by a cluster repo

**Result:** pass
**Commit:** 9daaec85 · **Base:** d4eb2769 (main with spec 274, #1673) · **Trace:** 11/11 criteria named by tests. No `tests/cplat/test_247_*` or `support_247*` file changed since the last trace (fb9ec3a0). · **CI:** the last green `devbox run ci` ran on 1fa167c4 (18900 passed, log `20261223-110703-ci.log`). That is before the merge of main with spec 274 (7096e0e9) and the t9/t12 re-plan (7b257d9a, 12fe60ae). No test run on 9daaec85 was given to this review. The full CI of `ship pr` on this head has to confirm the static findings below.

Scope: `git diff d4eb2769..HEAD`, which is now this spec's change only (128 files). The review reads the delta since the last verification line by line: the e2e hardening (b5e8e428, 7fb475cf, 70bf83ee, 345527b4), the merge resolution of `update.py`, `fleet_pr.py`, `doctor.py` and `test_174_plugin_deps.py`, and the re-applied t9/t12 commits. The code of the other criteria did not change after fb9ec3a0. Only `render.py` line numbers moved, by +52 lines from spec 257, which came from main.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-247.1 | met | `tests/cplat/test_247_render.py::test_ac_247_1_render_writes_no_operators_folder_and_no_operator_application`, `::test_ac_247_1_an_operators_key_fails_the_render_with_one_line`, `::test_ac_247_1_the_old_copier_answers_fail_the_render_with_one_line`, `::test_ac_247_1_operator_needs_*`, `::test_ac_247_1_doctor_compares_exactly_the_operators_operator_needs_names`, `::test_ac_247_1_a_cluster_repo_with_an_unchanged_cluster_yaml_renders_the_same_tree` | `templates/system/scripts/render.py:863-864` (key refusal), `:4726` (`operator_needs`), `:5006` (`refuse_old_inputs`); `templates/cluster-gitops/scripts/check.py:62-67`; `scripts/cplat/doctor.py:720`, `:940` | The one-line refusals are matched exactly, and each needs set is compared for equality. Kyverno follows the effective policy (approved 2026-12-19). The doctor merge with 274 touched only `check_migration`, and the operator rows are unchanged. |
| AC-247.2 | met | `tests/cplat/test_247_render.py::test_ac_247_2_*` (10) | `templates/cluster-gitops/scripts/check.py:77`, `:83`, `:86`, `:352` | One line per system. The `SYSTEMS_TOKEN` step is asserted by value for both the unset and the unreadable case. |
| AC-247.3 | met | `tests/cplat/test_247_render.py::test_ac_247_3_the_pointer_prints_one_line_exits_1_and_changes_nothing` (3 recipes), `::test_ac_247_3_the_system_repo_no_longer_ships_bootstrap_sh` | `templates/system/scripts/cluster-pointer.sh:6-7`, `templates/system/devbox.json:19-21` | Stubbed kubectl, k3d, docker and helm are never called. The tree stays unchanged, and the run exits 1 with one line. The only `devbox.json` change since then is spec 257's `alert-notify-secrets` recipe. |
| AC-247.4 | met | `tests/cplat/test_247_commands.py::test_ac_247_4_*` (9); `tests/cplat/test_142_operators_local.py::test_a_missing_operator_stops_the_ship_naming_the_cluster_pr_ac_247_4` and 2 more | `scripts/cplat/clusterops.py:216`, `:254-256`; `scripts/cplat/addon.py:44`; `scripts/cplat/systemset.py:366`, `:396`; `scripts/cplat/appship.py:246-250`, `:284`; `scripts/cplat/appship_joint.py:483` | Covered for `/resource:add`, `/system:set` and `/component:set`: the PR URL, PR reuse, several cluster repos and none. "Never applies operators" is checked from source only (open test-review finding below), and the code confirms it. |
| AC-247.5 | met | `tests/cplat/test_247_new.py::test_ac_247_5_*` (10) | `scripts/cplat/newapp.py:195`, `:218`, `:324-326`; `scripts/cplat/clusterrepo.py`; `scripts/cplat/clusterops.py:25`; `templates/cluster-gitops/cluster.yaml.jinja` | The repo is private and carries the topic. Its first commit lists the system, its needs and `lgtm`. The steps come in order. The check passes after the merge with the secret set, and no `secret set` or `pr merge` call is made. |
| AC-247.6 | met | `tests/cplat/test_247_new.py::test_ac_247_6_*` (8) | `scripts/cplat/newapp.py:286`, `:307`, `:340`, `:343` | Both refusals come before any repo is created. "Nothing to deploy" prints the exact line. |
| AC-247.7 | met | `tests/cplat/test_247_migrate.py::test_ac_247_7_*` (7) | `scripts/cplat/update.py:94-98` (a 5.x system repo with `--migrate` goes to `migrate6`), `scripts/cplat/update.py:1326`; `scripts/cplat/migrate6.py:287-291`, `:309`, `:652` | The tests run `cplat.main(["platform", "update", "--migrate", ...])`, so they exercise the entry re-applied on spec 274's `update.py`. Snapshots prove that the dry run changes nothing. The several-systems refusal still comes from `migrate6`, because `update.py:94` skips the `splitsteps` refusal when the migration is needed. |
| AC-247.8 | met | `tests/cplat/test_247_migrate.py::test_ac_247_8_*` (9) | `scripts/cplat/migrate6.py:108-119`, `:213`, `:234-242`, `:374`, `:614-623` | Each of the three stops leaves the snapshots unchanged. External operators get the installed chart version. The token step appears only for a created repo. |
| AC-247.9 (amended 2026-12-23) | met | `tests/cplat/test_247_migrate.py::test_ac_247_9_*` (10, including `…_template_changes_since_5x_do_not_stop_the_migration_and_are_listed` and `…_a_render_that_differs_stops_the_migration_naming_the_files`) | `scripts/cplat/migrate6.py:254` (`prove_takeover`), `:410` (`owner_render` on a copy from before the migration), `:485-493`, `:512-521` (the "Template changes since …" heading), `:596-602`, `:711` (`update.resolve(..., allow6=True)`) | `migrate6.py` is unchanged since the last verification. `resolve(allow6=True)` still runs spec 274's 4.x check first (`update.py:91-92`) and then skips only the 6.0 branching. Minor: the stop message still says "differs from the 5.x render". The files are named, so this does not break the criterion. |
| AC-247.10 | met | `tests/e2e/migrate.sh` (job `e2e-migrate`); `tests/cplat/test_247_delivery.py::test_ac_247_10_*` (3) | `tests/e2e/migrate.sh:224-237`, `:245-262` (new: wait for every CNPG Cluster to be healthy before the snapshot), `:288-308`; `.github/workflows/e2e.yml` | Since the last verification the script also wires the external-secrets chart repository and waits for complete databases before the first snapshot. It still asserts UIDs, no restarts, the data and the adoption, so it is not looser. The proof is the green `e2e-migrate` job on the PR (open test-review finding below). |
| AC-247.11 | met | `tests/cplat/test_247_delivery.py::test_ac_247_11_*` (7); `tests/cplat/test_174_plugin_deps.py` (`SHIPPED` platform/system `(2, 0)`); `tests/cplat/test_274_4x_removed.py::test_update_of_a_repo_stamped_below_5_0_changes_nothing_and_exits_1_ac_274_4` (with `--migrate` and `--migrate --dry-run`), `::test_update_of_a_system_repo_with_app_yaml_is_refused_ac_274_4` (with `--migrate`) | `docs/changelog.d/247-cluster-repo-owns-operators.breaking.md`; `docs/adr/162-cluster-repo-owns-operators.md`; `docs/CLUSTERS.md`; `docs/QUICKSTART.md`; `scripts/cplat/update.py:91-92` (FROM_4X before anything else), `:96-100` (5.x refusal without `--migrate`); `scripts/cplat/fleet_pr.py:207`, `:214`; `plugins/platform/.claude-plugin/plugin.json`, `plugins/system/.claude-plugin/plugin.json` and `marketplace.json` at 2.0.0 (shared 2.0.0 and svc 5.0.0 from 274) | The orchestrator's conditions hold. A 4.x repo is refused with `model.FROM_4X`, with or without `--migrate`, before the shape is read. A 5.x system repo gets the 6.0 migration. `git grep` finds no `migrate5`, `render_v4`, `convert_systems` or 4.x conversion left in `scripts/`. The fleet no longer passes `--migrate` at all (`fleet_pr._run_update`). Minor: the `if frag.is_file()` branch at `test_247_delivery.py:55-57` names the old `.changed.md` path and no longer runs. The content assertion above it still holds, so the test is not looser. |

## Non-goals

- No code was added for systems of several owners, a new noun, key or command, #268, or a deployment repo. ✔
- Only the migration refuses several systems (`migrate6.py:287-291`). The `gitops-app` → `system` rename came from main (#1557). ✔
- No old k3d cluster, namespace, operator or data is deleted. `tests/e2e/migrate.sh` removes only its own test cluster. ✔
- No template-owned header, footer or navigation changed for this spec. ✔
- Nothing of spec 274's removed 4.x conversion came back. The merge kept 274's deletions in `update.py` and `fleet_pr.py`. ✔

## Deviations from the plan

- `tests/e2e/lib/upgrade-system.sh` is in no task's `files`. Since the last verification it takes the `chore/platform-migrate-6` branch after the 6.0 migration (b5e8e428). That only follows the migration's branch in the upgrade render check, so it is acceptable.
- `plugins/system/commands/new.md` gained one descriptive sentence (`--cluster`) in the t12 re-plan. The earlier verification noted that it was unchanged. The sentence states behaviour and adds no rule, so it is acceptable. `cplat platform rules check` runs in CI.
- `plan.md` t12 lists `docs/changelog.d/247-cluster-repo-owns-operators.changed.md`. The file is `.breaking.md`, renamed by the person's answer to stop 247.18. Acceptable.
- Carried over from the earlier verification and still acceptable: `scripts/upgrade-render-check.py` (diagnostics only); deterministic flake fixes in `test_180_repo_rules.py` and `test_seaweedfs_operator_first_926.py`; `test_142_cluster_bootstrap_ff.py`; legacy fixtures adapted to the 6.0 inputs; the `bootstrap_line` form `devbox run bootstrap in <org>/<cluster>`.
- Every task is `done: true`, and t9 and t12 were re-done after the 274 land conflict. There is no `ux.md`.

## Contract

Matches `design.md`, with the same two exceptions as before: the bootstrap-line form and the t9 amendment recorded in `plan.md`.

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_247_render.py` | template path `templates/gitops-app` → `templates/system` (#1557) | rename on main | no: paths only, the needs sets are still exact |
| `tests/cplat/test_247_commands.py` | api uses `orders-db`; the fixture clusters list kyverno; `component set --uses orders-db` (person, 2026-12-19) | an operator only for used resources; `set` has no `--generate` | no: every line assertion is kept |
| `tests/cplat/test_247_migrate.py` | AC-247.9 amended (person, 6db7e6fd) | criterion changed | no: the stop test uses a difference the migration itself causes, and still asserts rc 1, the named files, unchanged snapshots and no branch |
| `tests/cplat/support_247_migrate.py` | stubs widened | fixture only | no |
| `tests/cplat/test_247_delivery.py` | ADR 153 → 162 (person, 2026-12-20) | number taken | no |
| `tests/cplat/test_174_plugin_deps.py` | `SHIPPED` platform and system `(2, 0)`, beside 274's shared `(2, 0)` and svc `(5, 0)` | 6.0 breaking bump; merge with 274 | no: still a `>=` floor with the same major |
| `tests/cplat/test_247_new.py` | shape id `gitops-app` → `system` (#1557) | rename on main | no |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_247_commands.py::test_ac_247_4_ship_never_applies_operators_and_stops_before_deploying` | AC-247.4 | Source check only. The three AC-247.4 ship tests in `test_142_operators_local.py` assert the stop by value. |
| `tests/cplat/test_247_new.py` (check after merge) | AC-247.5 | A real merge and a real `SYSTEMS_TOKEN` are not exercised. The stubs run `check.py` with the token set. |
| `tests/cplat/test_247_delivery.py::test_ac_247_10_*` | AC-247.10 | Delivery check only. The `e2e-migrate` job on the PR is the proof. |
