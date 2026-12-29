# Verification — 277 Dependency audits honour the accepted list in every template

**Result:** pass
**Commit:** 37dcb7f1 · **Base:** d03501d3 · **Trace:** 7/7 criteria named by tests (`tests/cplat/test_277_audits_honour_the_accepted_list.py`)

Test file below: `T` = `tests/cplat/test_277_audits_honour_the_accepted_list.py`. The tests copy each template's real
`scripts/` (helper, `accepted-cves.sh`, `audit-verdict.mjs`, `vulncheck-verdict.go`) and use fake scanners.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-277.1 | met | `T::test_a_valid_entry_accepts_the_only_finding` (8 templates + 2 Java `-nvd` cases), `T::test_pnpm_matches_a_cve_and_go_a_ghsa_alias`, `T::test_java_and_dotnet_match_the_id_the_scanner_reports`, `T::test_an_entry_that_matches_no_finding_does_not_fail_the_audit`, `T::test_the_audit_recipe_runs_the_accepted_list_audit` | `templates/service-typescript/scripts/audit-accepted.sh:10-24`; `templates/service-typescript/scripts/audit-verdict.mjs:33-34`; `templates/service-go/scripts/vulncheck-verdict.go:101-110`; `templates/service-java/scripts/deps.sh:60-78` (suppression XML with NVD key, `--ignorefile` without); `templates/service-dotnet/scripts/deps.sh:45-52`; `devbox.json.jinja` `audit` = `bash scripts/deps.sh audit` (TS x3, Go) | asserts exit 0 and the exact `accepted: <id> (until <date>: <statement>)` line; Go alias and npm CVE matching; Java with and without `NVD_API_KEY` |
| AC-277.2 | met | `T::test_a_second_finding_fails_and_is_named`, `T::test_a_scanner_failure_fails_and_is_named` | `audit-verdict.mjs:7-20,41-45`; `service-go/scripts/deps.sh:36-40` (`audit: govulncheck failed (exit <n>)`); Java/.NET keep scanner exit codes (`service-java/scripts/deps.sh:72,78`, `service-dotnet/scripts/deps.sh:51`) | non-zero exit, second finding id or scanner failure text named, accepted id not reported |
| AC-277.3 | met | `T::test_an_invalid_entry_fails_without_a_scanner` (4 problems x 10 cases), `T::test_every_problem_gets_its_invalid_line` | `audit-accepted.sh:15-20`; called before any scanner/Maven/restore: `service-typescript/scripts/deps.sh:36`, `service-go/scripts/deps.sh:34`, `service-java/scripts/deps.sh:62` (before `read_check`), `service-dotnet/scripts/deps.sh:47` (before `lock_stage`) | one `INVALID:` line per problem, valid entry beside it, `calls(log) == []` |
| AC-277.4 | met | `T::test_npm_findings_name_their_ghsa_id`, `T::test_go_findings_name_their_alias_or_say_there_is_none` | `audit-verdict.mjs:36-38`; `vulncheck-verdict.go:114-118` | exact `FINDING:` line format, `accept with: <GHSA>` / `<CVE>, <GHSA>` and `cannot be accepted: no CVE or GHSA id` |
| AC-277.5 | met | `T::test_the_cutoff_is_a_minor_release`, `T::test_before_the_cutoff_plain_ids_hide_findings_with_a_warning`, `T::test_from_the_cutoff_plain_ids_hide_nothing_and_are_still_named`, `T::test_without_a_readable_stamp_plain_ids_do_not_count`, `T::test_every_audit_prints_one_warning_for_the_plain_ids`, `T::test_no_plain_ids_no_warning`, `T::test_the_list_and_the_plain_file_work_together_before_the_cutoff`, `T::test_deps_findings_follow_the_cutoff_without_a_warning`, `T::test_the_changelog_names_the_release_the_plain_file_stops_counting` | `audit-accepted.sh:8,26-50` (`PLAIN_TRIVYIGNORE_STOPS=6.4.0`, `sort -V` against `.platform-version`); `service-java/scripts/deps.sh:64,89-93`; `service-dotnet/scripts/deps.sh:48,61-64`; `docs/changelog.d/1697-dependency-audits-honour-the-accepted-list.changed.md` | exact WARNING text before/after the cutoff; findings hide plain ids only before 6.4.0 and print no WARNING; newest release is 6.2.0, so 6.3.0 is the first release and 6.4.0 the cutoff, as designed |
| AC-277.6 | met | `T::test_a_library_ships_an_empty_list`, `T::test_update_leaves_an_existing_list_alone`, `T::test_a_library_has_the_same_check_script`, `T::test_the_helper_is_one_copy_in_the_eight_templates` | `templates/library-{typescript,java,dotnet}/.trivyignore.yaml` (`vulnerabilities: []`), `.../scripts/accepted-cves.sh`, `copier.yml` `_skip_if_exists: .trivyignore.yaml`; `scripts/sync-template-copies.py:33-45` | checks the template files and `_skip_if_exists` statically (Copier adds a missing skip-if-exists file on update, and leaves an existing one alone) |
| AC-277.7 | met | `T::test_without_entries_a_finding_still_fails_and_nothing_else_does`, `T::test_without_entries_a_clean_audit_passes`, `T::test_pnpm_below_high_does_not_gate`, `T::test_govulncheck_gates_only_a_called_symbol`, `T::test_deps_findings_reports_an_accepted_finding_and_never_reads_the_list`; Python: `tests/cplat/test_1625_audit_accepted_list.py::test_nothing_is_ignored_without_entries`, `::test_the_findings_report_is_never_filtered` | `audit-accepted.sh:12-13` (no list: nothing written, file never created); `service-java/scripts/deps.sh:66-71` (no `-DsuppressionFiles` without ids); `findings` never sources the list (`service-typescript/scripts/deps.sh:15-28`, `service-go/scripts/deps.sh:22`, Java/.NET use only plain ids) | the old recipe runs as the "before" verdict (`by_recipe`); Python `scripts/` are unchanged by this diff (only `.trivyignore.yaml` comments), and the pre-existing test_1625 tests still cover their guard |

## Non-goals

Nothing else is made ignorable (secrets, bandit, licences, misconfigs untouched). There is no new list place or format. The entry rules,
the 30-day limit and the thresholds are unchanged: pnpm high/critical, DC `-DfailBuildOnCVSS=7`, trivy HIGH,CRITICAL, Go gates on called symbols only.
`pnpm-workspace.yaml`/`pom.xml` are not policed. The patch step is unchanged, and so are the system/cluster templates. No header, footer or navigation layout changed. ✔

## Deviations from the plan

- `docs/adr/178-one-accepted-list-for-every-scan.md` and `docs/adr/README.md` are not in any task's `files`: the plan commit added them as an ADR stub (`Status: Proposed`, empty `Context` and `Consequences` placeholders). The plan does not mention it. **Not acceptable as is:** fill in Context/Consequences, or drop the stub, before the PR.
- `service-go/scripts/deps.sh:44`: builds the verdict with `go build`, then runs it. The design says `go run`. Acceptable: the comment gives the reason (`go run` adds its own `exit status 1` line), and the contract is unchanged.
- `service-typescript/scripts/deps.sh:38`: pnpm's stderr goes to `/dev/null`, but the design says "with the scanner's stderr passed through". Acceptable: the `audit: pnpm audit failed: <reason>` line still names the failure (AC-277.2). Small contract difference.
- `plugins/shared` 2.0.0→2.1.0 and `.claude-plugin/marketplace.json` come from merged main work (#1823/#1829), not from spec 277. Acceptable.
- All tasks t1–t6 are `done: true`. There is no `ux.md`.

## Contract

Matches `design.md`: helper functions and constant, WARNING texts, `FINDING:`/`audit:` lines, DC suppression XML, trivy `--ignorefile` with the staging dir last. The two exceptions are listed above.

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `T::test_a_valid_entry_accepts_the_only_finding` | AC-277.1 | design: trivy `--ignorefile` and `-DsuppressionFiles=` pinned by design. Judged consistent: the design's contract decides both, so the test follows the design and contradicts nothing |
| warning tests | AC-277.5 | design: exact WARNING text pinned by the design contract. Consistent with the contract, so no conflict |
| `T::test_the_changelog_names_the_release_the_plain_file_stops_counting` | AC-277.5 | design: `*.changed.md` and `**Action:**` pinned by plan t6. The fragment satisfies both |
| `without_entries` tests | AC-277.7 | criterion: Python templates are not covered by the guard. Resolved by the existing `test_1625_audit_accepted_list.py` guard tests; the Python audit code is unchanged |

## Mutation check (report only)

Skipped: no changed source line to mutate.
