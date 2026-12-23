# Verification — 248 Every component belongs to one system, one system per repo

**Result:** pass
**Commit:** 2d52cb85 · **Base:** d53f7336 · **Trace:** 10/10 criteria named by tests · **Tests:** `cplat quiet test-fast` 3329 passed, `cplat quiet ci` green

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-248.1 | met | `tests/cplat/test_248_component_new.py` (`test_without_system_it_fails_before_creating_anything`, `test_a_system_repo_that_fails_the_check_stops_before_creating_anything`, `test_it_checks_the_system_repo_before_it_creates_the_component_repo`, `test_it_creates_the_repo_links_it_to_the_system_and_opens_one_pull_request`, `test_a_library_gets_the_link_and_is_listed_too`, `test_a_failed_pull_request_keeps_the_repo_and_prints_the_command_that_finishes_the_step`, `test_the_default_is_a_python_service`, `test_an_invalid_pair_fails_listing_the_valid_pairs_and_creates_nothing`, `test_the_4x_flags_fail_naming_their_replacement`, dry-run / `--no-github` / `--in-system-new` cases); `test_248_unlisted.py` systemrepo reader cases | `scripts/cplat/newsvc.py:110`, `:112`, `:219`, `:506-510`; `scripts/cplat/systemrepo.py`; `scripts/cplat/compose.py:238` | Exact error texts, order (check before `gh repo create`), link for every type, one PR, kept repo plus `fix:` line are asserted. |
| AC-248.2 | met | `test_248_component_new.py::test_a_system_of_libraries_lists_every_library_in_one_pull_request`, `::test_every_library_repo_of_a_system_names_its_system_repo`, `::test_a_system_of_libraries_creates_no_cluster_repo_and_registers_nowhere` | `scripts/cplat/newapp.py:157`, `:255` | One `compose add --pr` with every library, `.platform-app.yml` per repo, no cluster repo or cluster step. |
| AC-248.3 | met | `test_248_nothing_to_deploy.py::test_quality_of_a_system_of_only_libraries_ends_green` (new, 2d52cb85), `::test_the_renderer_says_nothing_to_deploy_once_and_ends_green`, `::test_the_doctor_has_one_deploy_row_and_no_cluster_rows`, `::test_a_whole_doctor_run_has_no_warning_or_failure_for_the_idle_parts`, `::test_a_system_of_libraries_needs_no_deploy_secret`, `::test_the_token_check_says_nothing_to_deploy_once_before_its_other_lines`, `::test_the_status_*` | `templates/system/scripts/render.py:4973`; `templates/system/devbox.json:31` (`validate`), `:34`, `:36`; `scripts/cplat/doctor.py:130`; `scripts/cplat/status.py:583-589`; `scripts/cplat/tokens.py:520`; `scripts/cplat/secret_needs.py:52-66` | The new test runs the template's own `quality`, `validate` and `test-fast` shell lines (render `--check`, `plan.py validate`, label check, kustomize/kubeconform loops with the real "0 resources" gate, policies) on a library-only system: exit 0, no `checked nothing`, no `ERROR`/`WARN`, `nothing to deploy` printed; a kyverno stand-in that fails if called proves the policy gate skips. CI workflows: on `main` the system repo runs `ci.yml` (push: `devbox run quality`, `security`, optional `ci-extra`; `service-crds`, `upgrade-check`, `contract-pins` are `pull_request`-only, `ci.yml:44-77`) and `specs.yml` (spec check, unrelated to deployment). `pin-*.yml` fire only on `repository_dispatch` from a release, which a library never sends (AC-248.4); `tokens.yml` is scheduled and runs the token check tested here. So the only deployment-sensitive step of a `main` workflow is `quality`, which is now asserted. |
| AC-248.4 | met | `test_248_nothing_to_deploy.py::test_a_library_with_the_link_file_deploys_to_nothing`, `::test_a_library_needs_no_gitops_token_and_is_not_refused_for_one`, `::test_the_token_checks_of_a_library_have_no_deployment_target`, `::test_the_next_step_of_a_library_has_no_deploy_document`, `::test_a_library_has_no_smoke_run_against_its_system`, `::test_a_library_with_the_link_file_is_released_from_main_like_a_5x_library`, `::test_a_library_ship_waits_for_no_pin_pull_request_and_no_argo` | `scripts/cplat/ship.py:2182` (`deploy_targets`), `:2345`, `:504`; `scripts/cplat/smoke.py:542-555`; `scripts/cplat/tokens.py:51-54`; `scripts/cplat/secret_needs.py:66`; `scripts/cplat/shipcontext.py:36`; `scripts/cplat/spec_chain.py:382-388` | Spec chain: a library repo returns `library: no environments` (`spec_chain.py:382-383`) before the link is read, the same as a 5.x library without the file (spec-109 test). That is what the criterion asks ("exactly as for a library without that file"). |
| AC-248.5 | met | `test_248_one_system.py::test_a_repo_with_several_systems_is_refused_with_one_line_and_nothing_changes`, `::test_the_refusal_names_every_system_sorted_and_the_count`, `::test_the_option_that_names_a_system_does_not_reopen_a_repo_of_several`, `::test_the_renderer_refuses_several_systems_before_it_writes_anything`; `test_248_docs.py::test_the_cluster_guide_has_the_section_the_refusal_links_to` | `scripts/cplat/gitops.py:28-39`; `templates/system/scripts/render.py:4953-4955`; `docs/CLUSTERS.md:193` | Exit 1, one line, tree/HEAD/`git status` unchanged. No `check` recipe exists (design decision 7); render covers it. |
| AC-248.6 | met | `test_248_one_system.py::test_the_update_refuses_and_prints_one_block_per_system_that_moves` (plain, `--migrate`, `--dry-run`, both), `::test_the_system_that_stays_is_the_first_by_name_when_the_repo_carries_no_name`, `::test_the_owner_comes_from_the_answers_when_the_repo_has_no_origin`, `::test_the_split_steps_are_one_function_the_migration_of_spec_247_reuses`; `test_248_docs.py::test_the_guide_gives_the_five_steps_the_keeper_rule_and_the_prune_warning` | `scripts/cplat/splitsteps.py:63`, `:78`; `scripts/cplat/update.py:68` | Steps 1-5 verbatim in order, prune warning, keeper rule, nothing changed. |
| AC-248.7 | met | `test_248_unlisted.py` doctor and fleet cases, `component add --system` from another directory; `tests/cplat/test_fleet.py::test_json_is_the_only_thing_on_stdout_and_has_the_documented_shape` | `scripts/cplat/doctor.py:1000`; `scripts/cplat/fleet.py:193-206`, `:299-317`; `scripts/cplat/compose.py:222-238` | Exit codes compared with and without the lines. |
| AC-248.8 | met | `test_248_shape.py`; `test_platform_shape_123.py::test_a_former_id_reads_as_the_current_shape_and_is_refused_as_input`, `::test_a_former_copier_source_is_detected_as_the_current_shape` | `shapes.yml:110`; `scripts/shapes.py:65-83`, `:456`; `scripts/detect-shape.sh:24-25`, `:45`; `scripts/cplat/update.py:1234` | |
| AC-248.9 | met | `test_248_docs.py::test_the_user_docs_say_system_repo_not_gitops_app`, `::test_the_command_prompts_and_the_rules_that_guard_them_say_system_repo`, `::test_the_messages_of_cplat_and_the_scripts_say_system_repo`, `::test_the_templates_say_system_repo` | repo-wide rename; topic kept in `scripts/cplat/console/switcher.py` | History excluded as the criterion allows; `managed-by` label stays (design decision 3). |
| AC-248.10 | met | `test_248_docs.py::test_the_domain_model_shows_the_domain_as_decided_with_its_three_triggers`, `::test_the_domain_model_says_every_component_belongs_to_one_system_and_a_repo_holds_one`, `::test_the_domain_model_picture_shows_the_domain_as_decided`, `::test_adr_150_says_the_6_0_layout_is_what_the_domain_builds_on`, `::test_the_changelog_lists_the_change_in_the_breaking_section` | `docs/DOMAIN-MODEL.md:5-15`; `docs/img/model-system.svg`; `docs/adr/150-domains-are-github-orgs-built-when-needed.md:42`; `docs/changelog.d/248-every-component-belongs-to-one-system.changed.md`; `docs/adr/160-every-component-belongs-to-one-system.md` | BREAKING entry is a fragment (ADR-078). |

## Practices departed from

- AC-248.3 "CI workflows": met without running GitHub workflows; their `main` jobs reduce to `devbox run quality` (asserted) plus deploy-independent checks, so running them would add no evidence for this criterion.
- AC-248.3 fixture: hand-built library-only system repo with the template's `scripts/` copied in, instead of the design's `cplat system new --no-github`; it carries the same system document and template scripts, so the recipes run as in a created repo.

## Non-goals

- No domain noun, key or command added; ADR-150 gained one line only. ✔
- `.platform-app.yml`, `app_name`, `CPLAT_*`, workflow names and the topic `gitops-app` keep their names; repo names stay `<system>-gitops`. ✔
- Tombstone plugins `app` and `gitops` remain. ✔
- No automatic split: `/platform:update` prints steps only. ✔
- No cross-system relations, deployment component or two-owner cluster repo. ✔
- No template-owned page layout touched. ✔

## Deviations from the plan

- `docs/adr/159-*.md`, `docs/adr/README.md`: in no task's `files`; required by design decision 13. Acceptable.
- `docs/img/model-today.svg`, `docs/plan/new-app.md`, `site/src/content/docs/scenarios/own-clusters.md`: wording for AC-248.9. Acceptable.
- `docs/specs/113-*`, `docs/specs/117-*`, `tests/cplat/test_upgrade_121.py`, `test_backup_117.py`, `test_model_show.py`, `test_broker_119.py`: user-approved fix task of 2026-12-18. Acceptable.
- `tests/cplat/support_248.py`, `tests/cplat/fleet_world.py`: test support. Acceptable.
- `tests/cplat/test_platform_shape_123.py::test_ac_123_10_…`: last assertion flipped to `platform` in `shapes.py ids` (`scripts/shapes.py:529`), as AC-248.8 requires. Acceptable.
- All tasks `done: true`. No `ux.md` (platform shape).

## Contract

Matches `design.md` except the spec-chain reason for a library (AC-248.4): `not deployable (library)` is never shown for a library because the library branch at `spec_chain.py:382` comes first; that is the 5.x behaviour the criterion asks for. Acceptable.

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_248_nothing_to_deploy.py` | AC-248.3: the criterion says quality ends green for a system of only libraries, no test ran it | Yes: `test_quality_of_a_system_of_only_libraries_ends_green` runs the template's `quality`/`validate`/`test-fast` lines and asserts exit 0, no warning/error, `nothing to deploy` once; stand-ins only for kubeconform (counts real documents, so the "0 resources" gate runs) and kyverno (fails if called). |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_248_nothing_to_deploy.py` | AC-248.4 | criterion: spec-chain deploy link `n/a` reason `not deployable (library)` is untested; the spec-109 test asserts `library: no environments`. Judged not failing: a library gets the 5.x reason, which the criterion requires; the contract line describes a branch a library never reaches. |

## Approved test change

`tests/cplat/test_248_nothing_to_deploy.py`: `shim_tools` writes the executable with `fake_prelude("sh")` (AC-178.5), approved by the user on 2026-12-18. No assertion dropped. Not looser.

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
