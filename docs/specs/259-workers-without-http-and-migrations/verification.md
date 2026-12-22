# Verification — 259 Workers without HTTP and migrations before rollout

**Result:** pass
**Commit:** 9795ceda · **Base:** 158fbdc1 · **Trace:** 10/10 criteria named by tests (missing: none)

Test run (phase 3): test-fast 17933 passed; load run green; `devbox run ci` green; `tests/cplat/test_259_render.py` 44 passed after the tightening commit 9795ceda. Review cycle 2: the only change since cycle 1 (ed362b97) is that commit, two tests added to `tests/cplat/test_259_render.py`.

**Open human step (before release):** run `tests/e2e/run.sh` on a cluster with the release candidate and record the worker and migration steps here (plan human step 3). It has not been run, so no e2e result is recorded.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-259.1 | met | `tests/cplat/test_259_render.py::test_a_worker_has_no_port_no_port_variable_and_no_probes_ac_259_1`, `::test_a_worker_renders_no_service_and_no_httproute_ac_259_1`, `::test_a_worker_keeps_replicas_resources_secrets_and_uses_ac_259_1`, `::test_a_worker_scales_to_zero_on_queue_lag_as_any_component_ac_259_1`, `::test_a_worker_is_the_deployment_of_a_component_with_a_port_minus_http_ac_259_1` | `templates/gitops-app/scripts/render.py:2340` (`workload_pod` `http` switch), `:2381` (`deployment`), `:4707` (no Service/HTTPRoute for a worker) | the tests check the secret through the `envFrom` secretRef (test change the user approved on 2026-12-20) |
| AC-259.2 | met | `tests/cplat/test_259_render.py::test_exec_probes_run_the_command_with_the_http_periods_ac_259_2` | `templates/gitops-app/scripts/render.py:2356-2365` | the test asserts the exact periods and thresholds (3/40, 10, 5) |
| AC-259.3 | met | `tests/cplat/test_259_render.py::test_port_none_with_expose_or_metrics_is_refused_ac_259_3`, `::test_port_none_with_http_probe_paths_is_refused_ac_259_3`, `::test_port_none_providing_an_http_api_is_refused_ac_259_3`, `::test_exec_probes_with_a_port_are_refused_ac_259_3`, `::test_port_none_on_a_website_is_refused_ac_259_3`, `::test_a_component_without_port_still_fails_as_today_ac_259_3` (+3 more) | `templates/gitops-app/scripts/render.py:1169` (`check_worker`), `:1252-1262`, `:1310` (provides check); guard: `:1253-1255` (`missing 'port'`) | cycle 1 TEST LOOSER resolved: the new guard test asserts exit 1, exactly one line `components.api: missing 'port'`, and that nothing is written |
| AC-259.4 | met | `tests/cplat/test_259_cplat.py::test_dev_url_of_a_worker_is_the_skip_line_ac_259_4`, `::test_instance_verify_prints_the_line_and_exits_0_ac_259_4`, `::test_the_ship_smoke_step_adds_the_line_and_finishes_as_not_run_ac_259_4`; `::test_a_component_without_migrate_has_no_cell_and_no_call_ac_259_6` (the worker's cell is present) | `scripts/cplat/model.py:277`, `scripts/cplat/status.py:388-390` | status has no worker branch, so a worker's replicas cell uses the same code as any component (`test_status_migration_unit.py::test_worker_row_with_scale_shows_replicas_as_today`) |
| AC-259.5 | met | `tests/cplat/test_259_render.py::test_each_instance_renders_a_migrate_job_ac_259_5`, `::test_the_migrate_job_document_is_what_the_design_says_ac_259_5`, `::test_the_migrate_job_pod_is_the_deployments_pod_without_http_ac_259_5`, `::test_the_migrate_job_image_is_pinned_like_the_deployments_ac_259_5`, `::test_removing_migrate_removes_the_job_file_ac_259_5` | `templates/gitops-app/scripts/render.py:2397` (`migrate_job`), `:4714` | asserted: Sync hook wave 1, `BeforeHookCreation`, `backoffLimit: 0`, 600 s, `restartPolicy: Never`. The pod's equality with the Deployment container covers env (see the deferred approval below) |
| AC-259.6 | met | `tests/cplat/test_259_render.py::test_the_deployment_of_a_migrating_component_waits_for_the_job_ac_259_6`; `tests/cplat/test_259_cplat.py::test_judge_is_red_with_the_migration_line_even_while_argo_retries_ac_259_6`, `::test_ship_deploy_returns_the_migration_line_without_waiting_for_the_image_ac_259_6`, `::test_the_line_names_the_job_and_the_command_to_read_its_log_ac_259_6`, `::test_the_text_cell_says_migration_failed_with_the_job_name_ac_259_6`, `::test_the_prod_promotion_pr_names_each_migrating_component_and_its_command_ac_259_6`; `tests/cplat/test_259_docs.py` (run.sh steps) | `render.py:2384` (Deployment wave 2), `scripts/cplat/envwait.py:407,420,446`, `scripts/cplat/ship.py:2600`, `scripts/cplat/status.py:262,562`, `scripts/cplat/promote.py:510` | in the cluster, the order depends on Argo CD sync waves. The e2e section imitates the waves without Argo CD and has not been run (open human step) |
| AC-259.7 | met | `tests/cplat/test_259_render.py::test_migrate_must_be_a_list_of_strings_ac_259_7`, `::test_migrate_without_a_database_is_refused_ac_259_7`, `::test_migrate_with_only_a_cache_in_uses_is_refused_ac_259_7`, `::test_migrate_on_a_scheduled_component_is_refused_ac_259_7`, `::test_migrate_on_an_external_component_is_refused_ac_259_7`, `::test_migrate_on_a_library_keeps_the_unknown_key_line_and_a_service_allows_it_ac_259_7` | `render.py:1265-1270`, `:1965`, `:1226-1230` (external: `migrate` not in `EXTERNAL_KEYS`, `:217`) | cycle 1 TEST LOOSER resolved: the new external test asserts exit 1 and exactly one line `components.stock is external: migrate belongs in its package, not in system.yaml` |
| AC-259.8 | met | `tests/cplat/test_259_template.py::test_the_image_copies_the_migrations_and_alembic_ini_only_with_needs_migrations_ac_259_8`, `::test_the_migrate_image_job_and_its_gate_exist_only_for_postgres_compatible_migrations_ac_259_8`, `::test_the_migrate_image_job_runs_the_built_image_against_postgres_ac_259_8`; `tests/cplat/test_259_compose.py::test_add_with_a_database_in_uses_writes_migrate_and_renders_the_job_ac_259_8`, `::test_set_migrate_writes_the_split_command_and_renders_the_job_ac_259_8`, `::test_set_migrate_off_removes_the_key_and_the_job_ac_259_8`, `::test_the_set_command_lists_the_migrate_flag_ac_259_8` | `templates/service-python/Dockerfile:33-36`, `templates/service-python/.github/workflows/ci.yml:323-373,503`, `scripts/cplat/compose.py:298-304,392-396` | `migrations/env.py` reads `DATABASE_URL`, and `.dockerignore` does not exclude the migration files |
| AC-259.9 | met | `tests/cplat/test_259_render.py::test_a_system_without_the_new_keys_renders_the_same_files_ac_259_9` (full5 and rich5, each through `render.py` and `system_render.py`, compared with the frozen renderer at 158fbdc1), `::test_no_migrate_job_and_no_wave_appear_without_migrate_ac_259_9`; `tests/cplat/test_259_cplat.py::test_the_models_json_does_not_change_ac_259_9`; `test_service_python_migrations_unit.py::test_without_migrations_the_files_keep_their_layout` | `render.py:2381` (the `http=True` path is unchanged), template blocks under `needs_migrations` | see the unresolved test-review finding: judged no gap for this criterion |
| AC-259.10 | met | `tests/cplat/test_259_docs.py::test_the_domain_model_describes_port_none_exec_probes_and_migrate_ac_259_10`, `::test_the_domain_model_explains_transactions_repeatability_and_compatibility_ac_259_10`, `::test_a_changelog_fragment_lists_the_change_ac_259_10` | `docs/DOMAIN-MODEL.md:153,344-378`, `docs/changelog.d/259-workers-and-migrations.added.md:1` | |

## Non-goals

None of the excluded work was added: no downgrade migration, no migration code in the Java, Go, TypeScript or .NET templates, no deadline beyond 600 s or setting to change it, no one-off or scheduled job feature. No template-owned layout (header, footer, navigation) changed. ✔

## Deviations from the plan

- `plugins/component/commands/add.md` (in t9 `files`) was not changed. The add behaviour is documented in the README row, `DOMAIN-MODEL.md` and the changelog instead. No rule sentence changed, so the `docs/rules/...` files stay as they are. Acceptable: the behaviour is in cplat and tested.
- Files outside every task's `files`, all acceptable:
  - `docs/adr/167-migrations-as-sync-hook.md` and `docs/adr/README.md`: plan human step 1, done.
  - `scripts/shapes.py` (`drop_migrations`, so that checks that load YAML can read the Jinja `ci.yml`), with matching edits in `tests/cplat/test_104_private_packages.py`, `test_186_templates.py`, `test_232_accepted_cves.py`, `test_235_templates.py`, `test_242_templates.py`, `test_ci_gates.py`, `test_promote_digest.py` and `tests/cplat/conftest.py`: the t3 defect fix the user approved at stop 5.
  - `tests/cplat/fixtures/gates/manifest.yml`: restamped for the new job.
  - `tests/cplat/test_scale_120.py` and `tests/cplat/scale_fixtures.py`: key-list pins the user approved at stop 5. AC-120.26 does not require `scale` to be the last key.
- Plan human step 3 is not done: nobody has run `tests/e2e/run.sh` on a cluster or recorded the worker and migration steps. It is open before release (see the top of this report).
- The e2e section applies the manifests with `kubectl apply` in wave order instead of syncing through Argo CD (the script says so). Acceptable as a cluster check of the Job and the pods, but it does not test Argo CD's own hook ordering.
- Tightening commit 9795ceda adds two acceptance tests after the build. Acceptable: it adds assertions and changes no existing one.

## Contract

Matches `design.md`: render error lines, Job document, Deployment wave, `migrate_job_name`, `migration_failure`/`migration_line`, the status `migration` cell, `component set --migrate` refusals and hints, and the Python template job. ✔

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_259_render.py` | AC-259.3: the guard "a component without `port` still fails as today" had no test. Added `test_a_component_without_port_still_fails_as_today_ac_259_3` (commit 9795ceda) | yes: exit 1, the single line `components.api: missing 'port'`, no files written (`refused` → `resources_fixtures.fails`) |
| `tests/cplat/test_259_render.py` | AC-259.7: `migrate` on an external component had no test. Added `test_migrate_on_an_external_component_is_refused_ac_259_7` (commit 9795ceda) | yes: exit 1, one line naming `components.stock` and why (`migrate belongs in its package, not in system.yaml`), no files written |

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_259_render.py` | answer | the user approved on 2026-12-21: drop `OTEL_SERVICE_NAME` from the env assertion in `test_the_migrate_job_pod_is_the_deployments_pod_without_http_ac_259_5` and keep `DATABASE_URL` | no: the fixture has no observability, so the variable never applied, and the full-container equality with the Deployment still checks every env entry |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_259_render.py::_frozen_render` | AC-259.9 | design: the `system_render.py` comparison covers only the two sample systems, not output that only the cluster repo produces. Reviewer: the two renderer files are byte-identical, and the cluster repo uses from `system_render` only `OPERATORS`, `dump`, `operator_application`, `lgtm_*` and the `system.yaml` loading, none of which spec 259 changed. Not a gap for AC-259.9 |

## Mutation check (report only)

1 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

1 of 1 mutants of the changed code were caught by the acceptance tests (100 %; spec 152, report only).
