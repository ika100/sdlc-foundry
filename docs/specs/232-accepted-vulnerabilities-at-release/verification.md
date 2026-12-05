# Verification — 232 Accepted vulnerabilities at release

**Result:** pass
**Trace:** 8/8 criteria named by tests (`cplat spec trace 232`). Test file `T` = `tests/cplat/test_232_accepted_cves.py`. Local `devbox run test-fast --full`: 14829 passed, 6 failed on release-prompt and docs wording that this change had touched. All six were fixed, and they and the release, evidence and rules suites pass (827 passed). The six rendered `ci.yml` files were not run on GitHub. The wiring is checked by parsing them, and service-python was rendered with copier and its check run.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-232.1 | met | `T::test_image_templates_ship_a_repo_owned_ignore_file_and_the_check_ac_232_1`, `T::test_the_check_is_kept_identical_by_the_copy_sync_ac_232_1`, `T::test_the_check_has_no_jinja_so_the_rendered_python_template_keeps_it_ac_232_1` | `templates/<shape>/.trivyignore.yaml`, `copier.yml` `_skip_if_exists`, `scripts/accepted-cves.sh`, `scripts/sync-template-copies.py` | six image shapes |
| AC-232.2 | met | `T::test_both_image_scans_read_the_list_after_checking_it_ac_232_2` (6 shapes) | `templates/<shape>/.github/workflows/ci.yml` (`docker` and `release-image`) | check without `if`; sparse checkout of the two files |
| AC-232.3 | met | `T::test_valid_entries_pass_and_are_listed_ac_232_3`, `T::test_expired_unreasoned_and_too_long_entries_fail_the_build_ac_232_3` (each awk found: BSD awk, gawk), `T::test_an_entry_valid_today_fails_once_its_day_comes_ac_232_3`, `T::test_an_empty_or_missing_list_passes_ac_232_3` | `templates/service-python/scripts/accepted-cves.sh` | mawk is not installed locally; the script uses only POSIX awk |
| AC-232.4 | met | `T::test_parse_applies_the_same_rules_as_the_ci_check_ac_232_4`, `T::test_the_cplat_check_lists_and_refuses_ac_232_4` | `scripts/cplat/accepted.py`, `scripts/cplat/comprelease.py` (`accepted` subcommand) | |
| AC-232.5 | met | `T::test_accepted_findings_do_not_block_and_are_named_ac_232_5`, `T::test_a_finding_that_is_not_accepted_still_refuses_the_tag_ac_232_5`, `T::test_an_expired_entry_refuses_the_tag_before_the_scan_is_read_ac_232_5`, `T::test_a_commit_without_the_file_is_unchanged_ac_232_5`; the #1177 tests unchanged | `scripts/cplat/comprelease.py` (`_scanned`, `SCAN_NEXT`) | |
| AC-232.6 | met | `T::test_the_release_brief_puts_the_accepted_line_in_the_changelog_ac_232_6` | `plugins/component/commands/release.md` Phase 6 | the agent's behaviour is left to the eval gate (ADR-103) |
| AC-232.7 | met | `T::test_evidence_lists_the_accepted_ids_at_the_evidence_commit_ac_232_7`, `T::test_evidence_without_the_file_or_unreadable_adds_no_line_and_never_raises_ac_232_7` | `scripts/cplat/evidence.py` (`_accepted`, `Evidence.lines`, `data`) | |
| AC-232.8 | met | `T::test_docs_and_template_guides_name_the_list_ac_232_8` | `docs/templates.md`, `docs/AGENTS.md`, template `CLAUDE.md` files, `docs/changelog.d/1224-accepted-vulnerabilities.added.md` | |

## Non-goals

- Dependency audits, misconfigurations, secrets: untouched; the check refuses any top-level key but `vulnerabilities`. ✔
- `devbox run image-scan` unchanged. ✔
