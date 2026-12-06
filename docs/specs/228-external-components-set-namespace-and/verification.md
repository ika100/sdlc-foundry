# Verification — 228 External components set namespace and CRDs per environment

**Result:** pass
**Commit:** 0bd5f8d2 · **Base:** 0ab86c1^ · **Trace:** 9/9 criteria named by tests (`cplat quiet ci` green; e2e wiring tests 47 passed; `tests/e2e/external-namespace.sh` was judged by reading it. It runs on k3d in the CI job `e2e-external-namespace` and was not run locally.)

This re-verifies after t6. The render, cplat and docs code has not changed since b3689da5: `git diff --stat df657f74..HEAD -- templates scripts/cplat docs/EXTERNAL-COMPONENTS.md` is empty, so the line references below still hold.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-228.1 | met | `tests/cplat/test_228_render.py::test_a_helm_application_deploys_into_the_namespace_of_its_environment`, `::test_a_kustomize_overlay_sets_the_namespace_of_its_environment`, `::test_an_environment_missing_from_envnamespace_falls_back_to_the_global_namespace`, `::test_without_any_namespace_the_fallback_is_system_and_environment`, `::test_a_kustomize_overlay_without_a_resolved_namespace_sets_none` | `templates/gitops-app/scripts/render.py:1883` (`external_namespace`), `:1889` (`external_namespace_set`), `:1967-1970`, `:2001` (helm `destination.namespace`) | Tests cover helm and kustomize, all three fallbacks, and assert the Application name `<c>-<env>-chart`. |
| AC-228.2 | met | `test_228_render.py::test_skipcrds_for_one_environment_reaches_only_that_application`, `::test_a_plain_boolean_skips_the_crds_in_every_environment`, `::test_false_or_a_missing_key_changes_nothing` | `render.py:1896` (`skip_crds`), `:1989-1992` | When off, the `skipCrds` key is absent rather than `false`, so files without the new keys stay byte-equal. |
| AC-228.3 | met | `test_228_render.py::test_a_malformed_key_fails_render_with_one_line_naming_the_component` (9 cases; each asserts exactly one stderr line, exit 1 and nothing written) | `render.py:904-934` (`validate_external_envs`), `:1806-1807` (`PlainRenderError` passes `load_system` without a prefix) | The check half isn't tested case by case. `check.py` calls the same `sr.load_system` and wraps its error (`templates/cluster-gitops/scripts/check.py:136`), and `test_228_cplat.py::test_check_fails_a_shared_helm_namespace_with_the_render_error` covers that path. |
| AC-228.4 | met | `test_228_render.py::test_a_helm_namespace_shared_by_two_environments_with_no_cluster_named_fails`, `::..._of_a_named_cluster_fails`, `::test_the_collision_comes_from_the_resolved_namespace_not_the_key`, `::test_the_same_helm_namespace_on_different_clusters_is_fine`, `::test_a_kustomize_namespace_shared_on_one_cluster_warns_and_renders`, `::test_the_kustomize_warning_names_the_cluster_and_each_colliding_pair`, `::test_no_warning_when_the_namespaces_differ_or_the_clusters_do`; `test_228_cplat.py::test_check_prints_the_kustomize_warning_and_still_succeeds`, `::test_check_fails_a_shared_helm_namespace_with_the_render_error` | `render.py:937` (`namespace_collisions`), `:1847-1853`, `:4899-4903`, `:4944`; `check.py:134` | The tests assert the exact line: component, both environments, cluster (`(unnamed)` / `local`) and namespace. For kustomize, both render and check exit 0. |
| AC-228.5 | met | `test_228_cplat.py::test_the_json_namespace_of_each_instance_is_its_environments` (helm, kustomize), `::test_an_environment_without_a_value_falls_back_to_the_global_namespace_then_system_env`, `::test_the_model_report_prints_the_namespace_of_each_environment`, `::test_the_rendered_model_document_equals_the_cplat_model`, `::test_ship_reads_the_dev_namespace_of_the_environment` | `scripts/cplat/model.py:125` (`namespace_in`), `:506-508`, `:730`; `scripts/cplat/ship.py:1901-1905`; `scripts/cplat/status.py:229,346`; `render.py:3960` (`_m_external_namespace`) | Every reader goes through `Instance.namespace`. `system wait` reads the chart Application's own destination (`scripts/cplat/envwait.py:494-504`), so it builds no namespace itself. See the unresolved test-review finding below. |
| AC-228.6 | met | `test_228_render.py::test_external_components_without_the_new_keys_render_as_before` (golden file `zz_gen228.json`, committed in the test phase before any feature commit), `::test_a_second_render_changes_nothing_and_prints_no_move_line`; `test_228_cplat.py::test_without_the_keys_the_json_is_what_it_was`, `::test_the_json_external_block_keeps_two_keys_even_with_the_new_keys` | `render.py:1883`, `:1931` (keeps `<c>-<env>-chart` when the namespace is unchanged); `model.py:730` | Covers repos that pass AC-228.4. A repo without the keys whose helm component shares one namespace on one cluster now fails (see deviations). |
| AC-228.7 | met | `tests/e2e/external-namespace.sh` (steps "AC-228.7: …", lines 350-373); `test_228_docs.py::test_the_guide_gives_the_crd_steps_in_their_order`, `::test_the_guide_keeps_the_crds_in_the_first_environment_of_the_cluster` | `docs/EXTERNAL-COMPONENTS.md:46-53`; `render.py:1896` (`skip_crds`), `:1989-1992` | The e2e installs a chart with its CRD in `crds/`, waits until `wid-dev-chart` is `Synced Healthy`, creates the custom resource `w1` and records both UIDs. It then runs the guide's four steps in order: annotate the CRD `Prune=false`; merge `skipCrds: {dev: true}` and wait until the live Application has the field; strip `tracking-id` (Argo CD v3.4.12 tracks by annotation, `system_render.py:292`); wait for `Synced Healthy`. It asserts that the CRD and CR UIDs are unchanged (lines 371-372), so a delete followed by a re-create also fails the test. The `|| true` in step 3 does no harm: if the release fails, the app stays OutOfSync and the wait at line 370 fails. |
| AC-228.8 | met | `test_228_docs.py::test_the_system_file_format_comment_documents_both_keys_with_the_example`, `::test_the_agent_guide_names_both_keys_and_links_the_guide`, `::test_the_guide_has_the_example_of_two_environments_on_one_cluster_and_prod_on_another`, `::test_the_guide_says_a_namespace_change_is_not_a_data_move`, `::test_the_guide_is_linked_where_environments_share_a_cluster`, `::test_adr_029_records_the_per_environment_namespace_in_an_amendment`, `::test_the_changelog_lists_a_minor_entry_that_is_not_breaking` | `render.py:154-164`; `templates/gitops-app/CLAUDE.md.jinja:34-35`; `docs/EXTERNAL-COMPONENTS.md`; `docs/adr/029-external-services.md:33-38`; `docs/changelog.d/228-external-namespace-per-environment.added.md` | No plugin changed, so no version bump is due. The fragment is `added` (minor) and not BREAKING. |
| AC-228.9 | met | `tests/e2e/external-namespace.sh` (steps "AC-228.9: …", lines 375-404); `test_228_render.py::test_a_helm_move_prints_the_line_and_exits_zero`, `::test_a_helm_move_gives_the_application_a_new_name_without_finalizers`, `::test_a_moved_helm_application_keeps_its_name_on_the_next_render`, `::test_a_helm_move_from_the_default_namespace_names_it`, `::test_the_move_line_is_printed_by_a_check_run_too`, `::test_a_kustomize_move_keeps_a_prune_protected_copy_of_the_old_namespace`, `::test_the_retained_copy_stays_until_a_person_deletes_it`, `::test_moving_back_takes_the_objects_over_and_retains_the_other_copy`; `test_228_docs.py::test_the_guide_says_what_a_move_leaves_and_how_to_release_the_kustomize_copy` | `render.py:4703` (`namespace_moves`), `:1910` (`existing_namespace`), `:1931` (`chart_app_name`), `:1949`, `:1964-1985`, `stale_paths` | The pytest half asserts the exact line, exit 0 and the render mechanism. The e2e covers the cluster half for one helm move and one kustomize move. It writes a marker file to each PVC, moves both components, and requires render to exit 0 (`render_commit`, line 177) and to print both exact `UNMANAGED` lines (`grep -qxF`, lines 383-386). After the sync it checks that the new `wid-dev-widgets-b-chart` and `kwid-dev` are `Synced Healthy` and ready in the new namespaces. It also checks that the old `wid-dev-chart` is gone, so any cascade would already have run. It then asserts that the Deployment, the PVC and the marker data are still in each old namespace, and that the new namespace has no marker, so nothing was copied. The chart has only a Deployment and a PVC, so "every resource" is fully checked. PVC-backed data stands in for the database. That is enough for the criterion's claim about volumes and data. |

## Non-goals

- No data move or automated rename: render only prints `UNMANAGED` and keeps the old resources. ✔
- ai-ops itself is untouched. ✔
- Only the chart's `crds/` folder is covered (`skipCrds`). Cluster roles and webhooks are not handled. ✔
- No other per-environment external keys were added (`repoURL`/`path`/`revision`/`releaseName` stay global). ✔
- No CRD handling for kustomize: `skipCrds` on a kustomize component is an error (`render.py:920-922`). ✔
- No template-owned layout changes (header, footer, navigation). ✔

## Deviations from the plan

- `tests/cplat/test_zz_gen228.py` is still an empty leftover module ("Delete it … when a shell is available"), and `tests/cplat/zz_gen228.json` keeps a generator-style name. Neither is in any task's `files`. Acceptable, but delete the empty module before the PR.
- t6 says the e2e "is not wired into the PR e2e jobs", but 0bd5f8d2 wires it in:
  - the job `e2e-external-namespace` in `.github/workflows/e2e.yml`;
  - `scripts/e2e-scope.py` (E2E_SCRIPTS, FILES);
  - the job lists in `tests/cplat/test_1045_docker_hub_429.py` and `tests/cplat/test_e2e_workflows_134.py`.

  None of these files is in t6's `files`. Acceptable, and better than planned: the e2e is the only evidence for the cluster half of AC-228.7 and AC-228.9, and wiring it in means CI runs it on every PR in scope. The job copies its siblings: `needs: decide`, the Docker Hub login, pinned actions and k3d v5.8.3.
- The e2e has not run yet, because k3d is not available locally. Its CI run on the PR is its first real execution. A red `e2e-external-namespace` reopens AC-228.7 and AC-228.9.
- `tests/cplat/support_228.py`, `test_228_*.py` and `zz_gen228.json` are acceptance-test files from the test phase, so they're outside the task files by design. Acceptable.
- `tests/cplat/test_gitops.py::test_pin_and_promote_move_external_services` changed its fixture after the freeze (no global `namespace`). This was planned in t1 and explained in design.md. Acceptable.
- `test_228_docs.py` lost 4 `# interface:` comment marks after the freeze. The change is comment-only (checked in `git diff 2e35b8fa^..c2145c27`) and was authorised. Acceptable.
- Two criteria conflict for one case, and the design resolves it. AC-228.4 makes a repo without the keys fail if its helm component shares one `external.namespace` in two environments of one cluster, a case AC-228.6 would otherwise leave unchanged. design.md records this, and the changelog fragment carries an `**Action:**`. Acceptable, because AC-228.4 states the failure explicitly. Spec owner: worth confirming "minor, not BREAKING" for such repos.
- The kustomize move keeps a retained copy that stays managed and keeps running, not an orphaned one. This is the design's recorded departure. The top-level `images` pin also applies to the retained copy, so the old namespace follows new image tags until the person releases it. Acceptable per the design, and the guide gives the release step.
- All tasks (t1-t6) are `done: true`. There is no `ux.md`.

## Contract

Matches `design.md` on all of these points. ✔
- the error texts and their order;
- the warning line and the `UNMANAGED` line;
- the retained layout;
- the helm rename rule (63-character hash);
- `components[].external` staying `{kind, namespace}`;
- the `system_render.py` byte copy (`cmp` equal).

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_228_cplat.py` | AC-228.5 | `status._replicas_of` is unreachable for external components (they have no `scale`), so no test can fail for it now. Accepted: `system status` JSON carries no instance namespace, and the change only replaces a hard-coded `<system>-<env>` for when the path becomes reachable. |

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
