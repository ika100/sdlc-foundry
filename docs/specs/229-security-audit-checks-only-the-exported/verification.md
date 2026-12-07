# Verification — 229 Security audit checks only the exported lock file

**Result:** pass
**Commit:** bb152204 · **Base:** ca0c125e · **Trace:** 4/4 active criteria named by tests (AC-229.1 to AC-229.3 withdrawn)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-229.4 | met | `tests/cplat/test_229_audit_reads_the_lock.py::test_java_scans_only_the_tracked_poms`, `::test_dotnet_scans_only_the_tracked_lock_files`, `::test_java_audit_recipe_is_the_platform_owned_script` | `templates/service-java/scripts/deps.sh:31-38` (`stage_tracked`), `:46-49`, `:61-62`; `templates/service-dotnet/scripts/deps.sh:20-37`, `:41`, `:52`; `templates/service-java/devbox.json.jinja:25` | Since the tightening, the untracked `.venv`/`node_modules` files hold the vulnerable package. The fake trivy reports a HIGH CVE-2099-0001 for every file below its target that holds it, and exits with the `--exit-code` it is given. The tests check that both recipes exit 0, that no `CVE-2099` appears in the output, that only the tracked lock files are scanned, and that the real `deps.findings()` returns `[]` (`cplat deps findings` reports none). A recipe that scanned the working tree would fail every one of these checks. `NVD_API_KEY` is removed from the env (`run`, line 116), which is the Java no-key path. |
| AC-229.5 | met | `test_229_audit_reads_the_lock.py::test_python_without_uv_lock_fails_naming_it`, `::test_python_with_a_stale_uv_lock_fails_naming_the_step`, `::test_java_without_a_tracked_pom_fails_naming_it`, `::test_java_with_a_failing_resolve_fails_naming_the_step`, `::test_dotnet_without_a_tracked_lock_fails_naming_it`, `::test_dotnet_with_a_stale_lock_fails_naming_the_step` | `templates/service-python/scripts/deps.sh:28-38`, `:51`, `:70`; `templates/service-java/scripts/deps.sh:16-25`; `templates/service-dotnet/scripts/deps.sh:29-36` | Each test checks exit 1, the exact last stderr line from the design.md table, that no scanner ran (trivy, pip-audit, uvx) and that no report was written. That covers "audits no other source", for both recipes and all six templates. |
| AC-229.6 | met | `tests/cplat/test_229_outside_lock.py::test_findings_fails_for_a_package_outside_the_lock`, `::test_patch_fails_on_the_first_read_without_a_bump_or_an_escalation`, `::test_patch_recheck_after_a_round_fails_and_reverts_the_round`, `::test_the_cli_prints_the_update_fix_hint_on_stderr`, `::test_outside_lock_*` | `scripts/cplat/deps_parse.py:171`; `scripts/cplat/deps.py:38`, `:126-129`, `:283-284` | Checks the exact message, the `/platform:update` hint on stderr, exit 1, no bump, unchanged HEAD, no `ESCALATE` or `PATCHED`, and that the round is reverted on re-check. Lock membership is tested for Python, .NET and Java. |
| AC-229.7 | met | `test_229_audit_reads_the_lock.py::test_update_does_not_skip_deps_sh_or_the_recipes`, `::test_every_template_ships_the_recipes_that_read_the_lock`, `::test_update_merge_replaces_the_old_inline_audit_recipe` | `templates/{service,library}-{python,java,dotnet}/scripts/deps.sh` (not in `_skip_if_exists`); `templates/library-java/devbox.json.jinja`; `update.merge_devbox` | `deps.sh` and `devbox.json` are not skipped on update. All six templates ship the lock-reading recipes. The update merge replaces the old inline Java `audit` with no hand edit (`replaced == []`). |

## Non-goals

TypeScript, Next.js, Go and gitops-app templates are untouched. Thresholds and patch logic are unchanged. The Java `NVD_API_KEY` branch moved into `deps.sh audit` with the same command. No Python isolation code beyond the `--locked` read check. No template layout changes (header, footer, navigation). ✔

## Deviations from the plan

- `docs/adr/143-audit-reads-only-the-lock.md` and `docs/adr/README.md` are in no task's `files`. Acceptable: design.md (Decisions) asks for this ADR.
- `tests/cplat/test_229_audit_reads_the_lock.py` and `tests/cplat/test_229_outside_lock.py` are in no task's `files`. Acceptable: these are the frozen acceptance tests (the first one was tightened, see below).
- `docs/specs/229-.../spec.md` changed (status `building`). Acceptable.
- t3 said to drop the .NET `skip` array, but the `--skip-dirs` flags are still passed to trivy, now applied to the staging dir. Acceptable: the staging dir holds no such paths, so the flags do nothing.
- A5 asks for a real known-vulnerable package in the scanner's database as the fixture. The tests use a marker that the fake trivy reports as CVE-2099-0001. Acceptable: the criterion's outcome (exit 0, no finding, `cplat deps findings` empty) is asserted and fails if the untracked directory is scanned. A real trivy database would make the unit suite depend on the network and on a database that changes over time.
- All tasks are `done: true`. The library copies are byte-identical to the service copies (Java, .NET).

## Contract

Matches design.md: the failure lines (all six cases, exact text), the scan scope (`git ls-files -z` into `mktemp -d`, trivy run from the repo root), the `outside_lock` signature and behaviour, `OutsideLock(PlatformError)`, `LOCK_HINT`, and the re-raise in `_cmd_patch`. ✔

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_229_audit_reads_the_lock.py` | AC-229.4: the fake scanner always returned no findings, and the untracked fixtures held no vulnerable package. Now the untracked files hold a marker that the fake trivy reports (CVE-2099-0001). The tests assert that it never appears and run the real `deps.findings()`. | yes: exit 0, no finding named, `cplat deps findings` reports none; each check fails if the untracked dir is scanned |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `test_java_scans_only_the_tracked_poms` / `test_dotnet_scans_only_the_tracked_lock_files` | AC-229.4 | the fake scanner proves the scan target only (now: the scanner reports the marker, so scanning the untracked dir fails the test) |

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
