# Verification — 226 The gitops render writes the system model into the cluster for the ai-ops engine

**Result:** pass
**Commit:** adc6fc88 · **Base:** b708e182 · **Trace:** 8/8 criteria named by tests (test_226_render, test_226_model + support_226, test_226_writers)

`render.py` below means `templates/gitops-app/scripts/render.py`. `templates/cluster-gitops/scripts/system_render.py` is a byte copy of it (checked with `cmp`).

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-226.1 | met | `tests/cplat/test_226_render.py::test_the_configmap_has_the_name_namespace_one_key_and_the_labels_ac_226_1`, `::test_the_environment_renders_exactly_one_such_configmap_ac_226_1`, `::test_the_directory_has_a_kustomization_that_lists_the_configmap_ac_226_1`, `::test_an_applicationset_named_system_engine_env_syncs_the_directory_into_ai_ops_ac_226_1` | `render.py:4251` (owners, ApplicationSet `<system>-engine-<env>`, destination `ai-ops`), `render.py:4342-4348` (ConfigMap, labels, one key) | The tests assert the name, the namespace, the single `model.json` key with no `binaryData`, the exact labels, exactly one such ConfigMap across all rendered files, and the ApplicationSet path and destination. |
| AC-226.2 | met | `tests/cplat/test_226_model.py::test_model_json_parses_to_the_model_report_ac_226_2` (defaults, declared-improve, paused, instance-max), `::test_model_json_carries_each_environments_and_instances_autonomy_ac_226_2`, `::test_model_json_reports_the_pins_the_render_wrote_ac_226_2`, `::test_every_owning_environment_gets_the_same_whole_document_ac_226_2` | `render.py:3918` (`model_document`, schema 2 at `:4101`), `render.py:4337` | Parsed equality with `cplat model show --json` for all four cases the criterion lists. |
| AC-226.3 | met | `test_226_render.py::test_an_environment_without_engine_gets_no_configmap_ac_226_3` (both variants), `::test_removing_engine_removes_the_configmap_and_its_directory_ac_226_3`, `::test_a_system_without_engine_renders_as_before_ac_226_3`, `::test_the_split_form_engine_applicationset_deletes_its_configmap_with_it_ac_226_3` | `render.py:4119` (`engine_owners`), `render.py:4595` (stale engine dirs), `render.py:4718` (empty `engine/` removed), `render.py:4278` (split form not preserved) | The byte-for-byte check runs the renderer from the merge base against the current one. |
| AC-226.4 | met | `tests/cplat/test_226_writers.py::test_pin_dev_…`, `::test_pin_staging_…`, `::test_pin_changes_no_file_outside_…`, `::test_a_pin_whose_render_fails_…`, `::test_the_dev_rollback_…`, `::test_a_failed_render_of_the_dev_rollback_…`, `::test_a_forward_promotion_…`, `::test_autonomy_set_…`, `::test_autonomy_pause_…`, `::test_autonomy_resume_…`, `::test_a_system_yaml_edit_…`, `::test_the_refresh_treats_the_engine_directory_as_rendered_ac_226_4`, `::test_a_conflict_in_the_engine_directory_…` | `templates/gitops-app/scripts/pin.py:61-70`, `scripts/cplat/promote.py:188`, `scripts/cplat/appship_joint.py:237` | Each test asserts the new value in `model.json`, a clean `--check` and equality with `model show`. pin-dev and pin-staging commit with `git commit -am`, which picks up the tracked `engine/` file. The ship commits with `add -A`. |
| AC-226.5 | met | `test_226_render.py::test_a_clean_render_passes_check_ac_226_5`, `::test_a_hand_edited_configmap_fails_check_and_names_the_environment_ac_226_5`, `::test_a_stale_configmap_after_a_system_yaml_edit_fails_check_ac_226_5`, `::test_a_configmap_of_an_environment_without_engine_fails_check_ac_226_5`, `::test_engine_removed_but_not_rendered_fails_check_naming_the_environment_ac_226_5` | `render.py:4661` (`engine_env`), `render.py:4705`, `render.py:4713` | The tests assert exit 1, the header and the environment-naming line for the hand-edited, stale and no-engine cases. |
| AC-226.6 | met | `test_226_render.py::test_the_configmap_is_a_configmap_with_secret_names_keys_and_paths_only_ac_226_6`, `::test_model_json_has_no_key_that_could_hold_a_secret_value_ac_226_6` | `render.py` `_m_secret`/`_m_instance_secrets` (names, kinds, keys, `store_key` only), `render.py:4343` (kind ConfigMap) | The fixture has generated and remote secrets plus observability `headersSecret` and `querySecret`. |
| AC-226.7 | met | `test_226_render.py::test_a_model_json_over_the_limit_fails_with_the_exact_line_and_writes_no_file_ac_226_7`, `::test_a_model_json_of_exactly_the_limit_is_allowed_ac_226_7` | `render.py:4339` (`fail` inside `render_app`, before `main` writes anything) | The tests assert the exact message for 1,000,001 bytes, that no file is written, and that exactly 1,000,000 bytes passes. |
| AC-226.8 | met | `test_226_render.py::test_environments_in_one_cluster_render_the_configmap_once_in_the_first_ac_226_8` (no cluster key, same cluster), `::test_the_first_environment_with_engine_in_promotion_order_owns_it_ac_226_8`, `::test_environments_in_different_clusters_each_get_their_own_ac_226_8` | `render.py:4119` (grouping by `cfg["cluster"]`, ENVS order) | |

## Non-goals

- No engine-side code was added.
- No cluster or engine modelling was added. The namespace `ai-ops` is fixed.
- No new `system.yaml` key was added.
- `autonomy.json` is still rendered: `autonomy_json` was refactored into `autonomy_doc` and its output is unchanged, which the byte-for-byte test covers.
- The 4.x renderer was not touched.
- No template-owned layout was changed.

## Deviations from the plan

- `docs/adr/138-rendered-model-configmap.md` and `docs/adr/README.md` are in no task's `files`. Acceptable: design.md asks for this ADR.
- `tests/cplat/test_124_command.py` had two `changed` list assertions extended by `engine/dev/configmap.yaml`. Acceptable: AC-226.4 requires that file in the PR, and the spec 124 assertions are otherwise unchanged.
- `tests/cplat/test_144_joint_pr.py`: the fixture components gained `image`, `port` and `probes`, and `render.py` is copied into the fake gitops repo. Acceptable: `pin.py` now re-renders and needs a valid system. The fixture was enriched and no assertion was loosened.
- In the `render.py` module docstring, the `operators/` line lost one space of column alignment. Cosmetic: it is not rendered output.
- Every task has `done: true`. There is no `ux.md`.

## Contract

The build matches the design.md contract: the file paths, the ConfigMap shape, the kustomization, the ApplicationSet (finalizer, `CreateNamespace=true`, no `preserveResourcesOnDeletion` in the split form), the error text, the check lines and the writers.

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
