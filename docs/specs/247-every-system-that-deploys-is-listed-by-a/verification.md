# Verification — 247 Every system that deploys is listed by a cluster repo

**Result:** pass
**Commit:** 30e89c6e · **Base:** ac2abd32 (merge-base with `origin/main`) · **Trace:** 11/11 criteria named by tests (`missing: []`)

Departure: the diff was read against `git merge-base origin/main HEAD`. The local `main` ref is stale, and its merge-base (9524cb8f) would have pulled about 340 files of other specs into the review.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-247.1 | met | `tests/cplat/test_247_render.py::test_ac_247_1_render_writes_no_operators_folder_and_no_operator_application`, `::test_ac_247_1_an_operators_key_fails_the_render_with_one_line` (3 envs), `::test_ac_247_1_the_old_copier_answers_fail_the_render_with_one_line` (4 answers), `::test_ac_247_1_an_existing_operators_folder_fails_the_render_with_one_line`, `::test_ac_247_1_with_several_offenders_the_first_in_contract_order_is_printed`, `::test_ac_247_1_operator_needs_*` (6), `::test_ac_247_1_doctor_compares_exactly_the_operators_operator_needs_names`, `::test_ac_247_1_a_cluster_repo_with_an_unchanged_cluster_yaml_renders_the_same_tree` | `templates/system/scripts/render.py:812` (key refusal), `:4674` (`operator_needs`), `:4954` (`refuse_old_inputs`); `templates/cluster-gitops/scripts/check.py:62-67` (needs through `operator_needs`); `scripts/cplat/doctor.py:720` (`check_operators`), `:940` (fix line) | The tests compare exact one-line refusals. They assert the needs rules for each environment and check the doctor rows for set equality. The guard for an unchanged cluster tree checks a re-render plus `operator_application` rather than a real 5.x render. That holds, because the cluster renderer's own functions are unchanged in this diff. |
| AC-247.2 | met | `tests/cplat/test_247_render.py::test_ac_247_2_*` (10 tests) | `templates/cluster-gitops/scripts/check.py:77`, `:83`, `:86` (migrate lines), `:352` (unreadable repo with the `SYSTEMS_TOKEN` step) | One line per system: the first that applies. AC-125.10 needs are kept. The unset-token and unreadable-repo cases name `gh secret set SYSTEMS_TOKEN -R <org>/<cluster>`. |
| AC-247.3 | met | `tests/cplat/test_247_render.py::test_ac_247_3_the_pointer_prints_one_line_exits_1_and_changes_nothing` (3 recipes), `::test_ac_247_3_the_system_repo_no_longer_ships_bootstrap_sh` | `templates/system/scripts/cluster-pointer.sh:6-7`, `templates/system/devbox.json:19-21` | Stubs for kubectl, k3d, docker and helm prove that none of them is called. The file tree is unchanged, and the run exits 1 with one stderr line. |
| AC-247.4 | met | `tests/cplat/test_247_commands.py::test_ac_247_4_*` (9), `tests/cplat/test_142_operators_local.py::test_a_missing_operator_stops_the_ship_naming_the_cluster_pr_ac_247_4`, `::test_without_a_cluster_pr_the_stop_says_to_run_the_command_again_ac_247_4`, `::test_a_cluster_that_provides_every_operator_lets_the_ship_go_on_ac_247_4` | `scripts/cplat/clusterops.py:216` (`report_missing`), `:254-256`; `scripts/cplat/addon.py:44`; `scripts/cplat/systemset.py:71`; `scripts/cplat/appship.py:246` (gate before `appship_merge.land` at `:250`), `:284` (`operator_gate`); `scripts/cplat/appship_joint.py:483` | The tests cover `/resource:add`, `/system:set` and `/component:set` and assert the PR URL, PR reuse, several cluster repos and no cluster repo. The stop line is asserted by value. Placing the gate before the merge is checked from source, and the code at `appship.py:246-250` confirms it. The gate compares dev, the environment ship deploys. |
| AC-247.5 | met | `tests/cplat/test_247_new.py::test_ac_247_5_*` (10) | `scripts/cplat/newapp.py:195` (`dev_observability=lgtm`), `:218` (preview), `:324-326` (token and cluster-up steps); `scripts/cplat/clusterrepo.py` (`create`); `scripts/cplat/newsvc.py` (topic); `scripts/cplat/clusterops.py:25` (`TOPIC`); `templates/cluster-gitops/cluster.yaml.jinja` | The repo is private and has the topic. The first commit lists the system and the full `needs` union plus `lgtm`. The next steps come in order, and the cluster repo's check passes after the merge with the secret set. No `secret set` or `pr merge` call is made. The deferred change (shape id `gitops-app` → `system`) is a string only. |
| AC-247.6 | met | `tests/cplat/test_247_new.py::test_ac_247_6_*` (8) | `scripts/cplat/newapp.py:307` (`registered in`), `:340` (bad `--cluster`), `:343` (several), `:286` (nothing to deploy) | The registration PR is a real branch. LGTM is unchanged. Both refusals happen before any repo is created. |
| AC-247.7 | met | `tests/cplat/test_247_migrate.py::test_ac_247_7_*` (7) | `scripts/cplat/migrate6.py:287-290` (several systems), `:309` (`resolve_cluster`), `:348`, `:652` (`_dry_run`); `scripts/cplat/update.py:101-105` | Snapshots prove that the dry run changes nothing. The four steps are matched line by line, together with every "why". |
| AC-247.8 | met | `tests/cplat/test_247_migrate.py::test_ac_247_8_*` (9) | `scripts/cplat/migrate6.py:108-119` (version stop), `:213`, `:234-242` (installed version), `:374` (`_add_operators`, external), `:614-623` (`_first_run`, release stop) | One cluster PR with today's versions and no system PR. All three stops leave the snapshots unchanged. External entries use the installed chart version. The token step appears only for a created repo. |
| AC-247.9 | met | `tests/cplat/test_247_migrate.py::test_ac_247_9_*` (9) | `scripts/cplat/migrate6.py:253-263` (`prove_takeover`), `:409` (`owner_render`), `:450-471` (`open_system_pr`, byte comparison), `:491` (body lists hook Jobs), `:555` (waiting), `:593` (`_register`) | The proof compares byte for byte with the 5.x owner-mode render. Only the hook-Job files may differ, and the PR body lists them. No flag skips the takeover check, and the registration PR's check passes after the merge. The tightened `support_247_migrate.py` only follows the template rename (see below). |
| AC-247.10 | met | `tests/e2e/migrate.sh` (job `e2e-migrate`); `tests/cplat/test_247_delivery.py::test_ac_247_10_*` (3) | `tests/e2e/migrate.sh:234-237` (UIDs, restarts), `:224-227`, `:306` (row), `:257`, `:268`, `:278` (run 1, bootstrap into the same context, run 2), `:288-308` (adoption, Application UID); `.github/workflows/e2e.yml` | The script asserts every clause. It needs a cluster, so it did not run in Phase 3: the green `e2e-migrate` job on the PR is the proof. |
| AC-247.11 | met | `tests/cplat/test_247_delivery.py::test_ac_247_11_*` (7) | `docs/changelog.d/247-cluster-repo-owns-operators.changed.md`, `docs/adr/162-cluster-repo-owns-operators.md`, `docs/CLUSTERS.md`, `docs/QUICKSTART.md` step 3, `scripts/cplat/update.py:101-105`, `scripts/cplat/fleet_pr.py:220-221` | The BREAKING fragment is assembled into `docs/CHANGELOG.md` at release (ADR-078). The ADR number changed from 153 to 162 by an approved deferral, with its content checks kept. The AC-161.5 quickstart test is green in Phase 3. |

## Non-goals

- Code for systems of several owners, a new domain noun, key or command, #268, or a deployment repo: none added. ✔
- Several systems are refused only by the migration (`migrate6.py:290`). The template and shape rename came from main (#1557), not from this spec. ✔
- No old k3d cluster, namespace, operator or data is deleted. `tests/e2e/migrate.sh` deletes only its own test cluster. ✔
- No template-owned layout (header, footer, navigation) changed. The site edits (`own-clusters.md`, `addons.md`) are wording only. ✔

## Deviations from the plan

- `tests/cplat/test_142_cluster_bootstrap_ff.py` is new and in no task's `files`. It replaces `test_142_bootstrap_ff.py`, which t3 lists and retires. Acceptable for this spec: see the AC-142.3 note below.
- Legacy tests and fixtures adapted to 6.0 inputs are outside every task's `files`. They include `conftest.py`, `cluster_fixtures.py`, `scale_fixtures.py`, `support_201.py` and `test_130`, `test_148`, `test_201_check`, `test_226`, `test_228`, `test_246`, `test_251`, `test_backup_plugin_wait_864`, `test_cache_118`, `test_cluster_125_render`, `test_cluster_233`, `test_cluster_check_cache`, `test_credentials_128_*`, `test_e2e_*_134`, `test_new_timings_1507`, `test_seaweedfs_926` and `test_spec_driven`. Acceptable: t1 allows such adaptations.
- t12 lists `plugins/system/commands/new.md` and the rule files `system/new.yml`, `resource/add.yml` and `register.yml`, but none of them changed. Acceptable: `new.md` passes `$ARGUMENTS` through to `cplat system new`, so `--cluster` reaches it. Only `/platform:update` changed a rule, and its rule file changed.
- Every task is `done: true`. There is no `ux.md`.
- Contract: `bootstrap_line` prints `devbox run bootstrap in <org>/<cluster>` instead of the optional `[ <cluster>]`. Acceptable.

## AC-142.3 coverage (spec 142)

The deleted `test_142_bootstrap_ff.py` ran the system repo's `bootstrap.sh`, which AC-247.3 deletes, for fast-forward and stop. For the cluster repo's copy it only checked the marker. The new test keeps that same marker check. This spec's criteria lose no coverage, and the cluster repo's script had no behavioural test before either. But the cluster repo's `bootstrap.sh` is now the only bootstrap a person runs, and its fast-forward behaviour is now asserted by no test. Follow-up: port the two behavioural tests to `templates/cluster-gitops/scripts/bootstrap.sh`.

## Contract

Matches `design.md`, apart from the optional bootstrap-line form noted above.

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/support_247_migrate.py` | The 5.x renderer path follows main's rename (`templates/gitops-app` → `templates/system`, REV5 → `5cf0838b`, which has the 5.x renderer with spec 249) | yes: the owner-mode baseline is still the real 5.x renderer, and the byte-identical assertions are unchanged |
| `tests/cplat/test_247_migrate.py` | AC-247.9 TEST LOOSER in an earlier cycle: the check after the merge was missing | yes: `test_ac_247_9_the_registration_prs_check_passes_once_the_system_repo_pr_is_merged` runs `check.py` on the registration branch against the merged system PR and expects exit 0 with no `ERROR`. AC-247.5's matching test is in `test_247_new.py` and also asserts the criterion |

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_247_commands.py` | api `uses: [orders-db]`; fixture clusters list kyverno; `component set --uses` (person, 2026-12-19) | an operator only for used resources; `component set` has no `--generate` | no: every line assertion is kept, and the missing-operator path still runs |
| `tests/cplat/test_247_delivery.py` | ADR 153 → 162 (person, 2026-12-20) | number taken | no: the ADR content checks are kept |
| `tests/cplat/test_247_new.py` | shape id `gitops-app` → `system` (#1557) | rename on main | no: one id string |
| `tests/cplat/test_247_render.py` | template paths `gitops-app` → `system` (#1557); kyverno follows the effective policy (person, 2026-12-19) | rename on main; the same rules as 5.x | no: paths only, and the needs sets are still exact |
| `tests/cplat/test_247_migrate.py`, `support_247_migrate.py` | stubs widened (copier writes answers, `cluster.yaml`, scripts; bare origin) | fixture only | no: `tree_of(...) == owner_render_of(...)` is unchanged |
| `tests/cplat/test_174_plugin_deps.py` | system and platform plugins at major 2 | 6.0 breaking bump | no |

## Mutation check (report only)

0 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

No mutant was tested: the acceptance tests alone used the time budget (spec 152, report only).
