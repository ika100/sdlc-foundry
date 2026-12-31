# Verification — 280 Service images carry provenance and an SBOM

**Commit:** 61951dad · **Base:** 6fca65e^ (spec 280's commits only; the branch carries other specs' commits) · **Trace:** 8/8 criteria named by tests

Line numbers are for `templates/service-python/.github/workflows/ci.yml` (`ci.yml` below). The other five templates have the same job at the matching place, with unescaped expressions; the workflow tests run on all six. `image-attest.sh` is `templates/service-python/scripts/image-attest.sh`, and the other five are byte-identical copies.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-280.1 | met | `tests/cplat/test_280_attest_workflows.py::test_the_provenance_is_attested_for_the_manifest_digest_ac_280_1`, `::test_attest_has_the_permissions_for_provenance_and_the_registry_ac_280_1`, `::test_the_job_logs_in_to_ghcr_and_checks_out_the_script_ac_280_1`, `::test_attest_runs_after_the_publish_on_main_only_ac_280_4`; `tests/cplat/test_image_attest_script.py::test_prepare_resolves_the_manifest_digest_and_flags_everything_ac_280_2` | `ci.yml:818` (job `attest`, `if` covers both `docker-publish` and `publish-reused`), `ci.yml:872` (provenance on `steps.prepare.outputs.digest`), `image-attest.sh:29-33` (manifest digest of `sha-<40>`) | The tests check the workflow structure and the digest resolution. GitHub's actual verify answer can only come from a real run: t9 (commit d86cabe0) ran on a temporary public repo, full path and reused path, and `gh attestation verify … --repo … --signer-workflow …/ci.yml --format json` exited 0 on both `sha-<40>` tags. See the departure below |
| AC-280.2 | met | `test_280_attest_workflows.py::test_one_cyclonedx_sbom_is_attested_for_each_architecture_ac_280_2[*]`, `::test_provenance_then_sbom_amd64_then_sbom_arm64_in_one_job_ac_280_2`, `::test_the_job_reads_this_runs_sbom_and_digest_artifacts_ac_280_2`; `test_image_attest_script.py::test_each_sbom_copy_names_its_architecture_and_digest_ac_280_2`, `::test_stamping_replaces_old_image_properties_ac_280_2`, `::test_an_sbom_without_properties_is_stamped_too_ac_280_2`, `::test_an_sbom_directly_in_the_directory_is_found_ac_280_2` | `ci.yml:883` and the arm64 step after it (`actions/attest`, `predicate-type: https://cyclonedx.org/bom`, manifest digest), `image-attest.sh:52-87` (stamps `sdlc-foundry:image:arch` and `sdlc-foundry:image:digest` with the per-arch digest) | The script tests check that each SBOM names its per-architecture digest. In t9 the `--predicate-type` call returned one SBOM each for amd64 and arm64, exit 0 |
| AC-280.3 | met | `test_280_attest_workflows.py::test_the_release_run_creates_no_attestation_ac_280_3`, `::test_attest_is_never_run_for_a_tag_ac_280_3` | `ci.yml:610` `release-image` is unchanged (no `id-token`, no `attestations`, no attest step), `ci.yml:818` `if` needs `refs/heads/main` and a push | `X.Y.Z` re-tags the same manifest digest (spec 106), so it inherits the attestations. In t9 both commands exited 0 on `:0.1.0`, and the release run had no attest job |
| AC-280.4 | met | `test_280_attest_workflows.py::test_attest_runs_after_the_publish_on_main_only_ac_280_4`, `::test_nothing_that_pins_dev_waits_for_attest_ac_280_4` | `ci.yml:818-821` (`needs` includes the publish jobs), `ci.yml:928` (`pin-dev` still `needs: docker-publish`); no job `needs: attest` | In t9's reused run, attest started at 00:15:06Z, after `publish-reused` ended at 00:14:49Z |
| AC-280.5 | met | `test_image_attest_script.py::test_a_user_owned_private_repository_is_never_tried_ac_280_5`, `::test_report_of_a_never_mode_is_one_notice_ac_280_5`, `::test_a_refusal_in_a_private_repository_is_one_notice_ac_280_5[*]`; `test_280_attest_workflows.py::test_the_job_runs_the_script_and_gives_it_the_run_context_ac_280_5`, `::test_no_attest_step_can_fail_the_run_ac_280_6` | `image-attest.sh:27` (`mode=never`), `:40-47`, `:142-147` (exactly one `::notice::`), `:165-170` (always exit 0); every step but Report has `continue-on-error` (`ci.yml:856` onward) | The release path (`main-ci`, `release-image`) is unchanged, so a release goes through as before |
| AC-280.6 | met | `test_image_attest_script.py::test_a_failure_in_a_public_repository_is_one_warning_naming_digest_and_rerun_ac_280_6[*]`, `::test_what_this_run_already_attested_is_not_attested_again_ac_280_6`, `::test_an_attestation_of_another_run_does_not_count_ac_280_6`, `::test_a_missing_bad_or_huge_sbom_is_reported_and_unflagged_ac_280_6[*]`, `::test_report_without_a_digest_names_the_sha_tag_ac_280_6`; `test_280_attest_workflows.py::test_no_attest_step_can_fail_the_run_ac_280_6` | `image-attest.sh:149` (the `::warning::` names the subject digest and says to rerun the job `attest`), `:89-107` (a rerun skips what this run already attested), `ci.yml:872/883` (`timeout-minutes: 5`, `continue-on-error: true`) | |
| AC-280.7 | met | `test_280_attest_workflows.py::test_the_section_shows_both_verify_commands_ac_280_7`, `::test_the_section_says_which_repositories_have_attestations_ac_280_7`, `::test_the_section_explains_the_reused_image_attestations_ac_280_7`, `::test_the_section_follows_the_hardening_list_ac_280_7` | `SECURITY.md` `## Verifying a service image` (after "Hardening already in place") | Has both commands, which repositories get attestations, the notice, and the reused-image explanation |
| AC-280.8 | met | `test_280_attest_workflows.py::test_sboms_are_still_uploaded_for_90_days_and_scans_still_report_only_ac_280_8` | `ci.yml:434`, `ci.yml:531` (`retention-days: 90`, unchanged); scan `exit-code`s and `release-image` are unchanged (the diff only adds the job `attest`) | Guard criterion |

Departure from a practice: AC-280.1 to AC-280.3 are rated `met` and not `TEST LOOSER`, although their tests check structure rather than GitHub's verify answer. That answer can only come from a real GitHub run. The plan gives that proof to t9, and the person's real public run (d86cabe0) shows exit 0 on all three tags and both paths.

## Non-goals

- No cosign signing was added. ✔
- No deploy, promotion or release refuses an image without an attestation: `release-image`, `main-ci` and `pin-dev` are unchanged. ✔
- What blocks a release is unchanged: scan `exit-code`s are as before. ✔
- The pull request's attestation and the `reuse`/`publish-reused` decision are unchanged. ✔
- Library and system templates are not touched. ✔
- No header, footer or navigation changes. ✔

## Deviations from the plan

- `docs/adr/185-service-images-carry-provenance-and-sbom-attestations.md` (renamed from 183) and `docs/adr/README.md` are in no task's `files`. They come from the architect's ADR and the renumber needed because 183 was taken on another branch. Acceptable.
- `design.md`, `plan.md` and `spec.md` changed: the ADR renumber, task `done` flags, and the recorded answer to the stop. Acceptable.
- `tests/cplat/fixtures/gates/pin-pr-list.json` is in t9's `files` but did not change. Acceptable, since the capture did not alter it.
- Every task t1 to t9 has `done: true`. The human step (delete the sample repo) is settled: the t9 commit and the spec answer both say the repository and its package were deleted.
- Observation, not a criterion failure: if the sparse `actions/checkout` step itself fails, the Report step cannot find `scripts/image-attest.sh`, and the job, and so the run, would fail. This is unlikely, and the design accepts this contract as written.

## Contract

The job `attest` matches design.md's contract in all six templates: the `needs`, the `if`, the permissions, step order, `continue-on-error`, the timeouts (3 min for prepare, 5 for each attest), the pins (`attest-build-provenance@4d10147… # v4.2.2`, `actions/attest@1e69f48… # v4.2.2`) and the env. `image-attest.sh prepare` and `report` match the design's inputs, outputs, the four report cases and the `missing` texts. The doc and guide rows (`docs/templates.md`, `docs/auto-merge.md`, the ADR-019 amendment) and the changelog fragment are present. ✔

## Unresolved test-review findings

None. The test review raised 3 findings (contract 1, design 1, criterion 1), and no unresolved lines remain.

**Result:** pass

## Mutation check (report only)

Skipped: no changed source line to mutate.
