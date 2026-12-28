---
spec_id: 229-security-audit-checks-only-the-exported
shape: platform
spec_hash: 8e69869ce396
summary: "Java and .NET audits scan only git-tracked lock files, all three shapes fail with one line on an unreadable or stale lock, and cplat rejects a finding outside the lock"
tasks:
  - id: t1
    title: "Python deps.sh: uv.lock read check, uv export --locked, findings stops on an export failure"
    files: [templates/service-python/scripts/deps.sh, templates/library-python/scripts/deps.sh, tests/cplat/test_audit_the_lock_936.py]
    covers: [AC-229.5, AC-229.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "Java deps.sh audit and findings: pom.xml read check, resolve, trivy on a staging dir of tracked poms; audit recipe moves into deps.sh"
    files: [templates/service-java/scripts/deps.sh, templates/library-java/scripts/deps.sh, templates/service-java/devbox.json.jinja, templates/library-java/devbox.json.jinja, templates/service-java/CLAUDE.md.jinja, templates/library-java/CLAUDE.md.jinja]
    covers: [AC-229.4, AC-229.5, AC-229.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: ".NET deps.sh audit and findings: lock read check, dotnet restore --locked-mode, trivy on a staging dir of tracked lock files"
    files: [templates/service-dotnet/scripts/deps.sh, templates/library-dotnet/scripts/deps.sh]
    covers: [AC-229.4, AC-229.5, AC-229.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: "cplat deps: outside_lock check, OutsideLock error in findings and patch, changelog fragment"
    files: [scripts/cplat/deps_parse.py, scripts/cplat/deps.py, docs/changelog.d/229-security-audit-reads-only-the-lock.fixed.md]
    covers: [AC-229.6]
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 229 Security audit checks only the exported lock file

Every task runs at level 1; no two of them share a file. The contract (the failure lines, the scan scope, the cplat error) is in [design.md](design.md).

## t1 — Python deps.sh: uv.lock read check, uv export --locked, findings stops on an export failure

**Files:** templates/service-python/scripts/deps.sh, templates/library-python/scripts/deps.sh, tests/cplat/test_audit_the_lock_936.py
**Covers:** AC-229.5, AC-229.7
**Goal:** An absent or stale `uv.lock` fails `audit` and `deps-findings` with the one design.md line, and pip-audit never runs.

**Implementation notes:**
- Split `locked_audit` into `export_lock <recipe> <req-file>` and the pip-audit call. `export_lock` checks `[ -f uv.lock ]` (`<recipe>: uv.lock: read failed (missing)`), then runs `uv export --locked --no-hashes --no-emit-workspace --all-packages --all-extras`. On failure it prints `<recipe>: uv.lock: uv export --locked failed (out of date with pyproject.toml, or unreadable)` as the last stderr line and returns 1.
- `findings` calls `export_lock deps-findings` first and exits 1 on failure. Only pip-audit's exit 1 ("vulnerabilities found") stays tolerated, as today.
- The two files stay byte-identical (`test_the_python_templates_ship_the_same_scripts_and_no_jinja_syntax`).
- `test_audit_the_lock_936.py` is an existing #936 test, not one of this spec's acceptance tests: switch its `--frozen` assertion to `--locked`, and have `run()` write a placeholder `uv.lock` into the work dir so the fake-uv cases pass the read check. The workspace case already has one.

**Done when:** the AC-229.5 Python acceptance tests pass, and `test_audit_the_lock_936.py` and `test_deps_templates.py` pass.

## t2 — Java deps.sh audit and findings: pom.xml read check, resolve, trivy on a staging dir of tracked poms; audit recipe moves into deps.sh

**Files:** templates/service-java/scripts/deps.sh, templates/library-java/scripts/deps.sh, templates/service-java/devbox.json.jinja, templates/library-java/devbox.json.jinja, templates/service-java/CLAUDE.md.jinja, templates/library-java/CLAUDE.md.jinja
**Covers:** AC-229.4, AC-229.5, AC-229.7
**Goal:** Without an NVD key, the Java audit and findings scan only the git-tracked `pom.xml` files. A missing or untracked `pom.xml`, or a failing resolve, fails with the design.md line.

**Implementation notes:**
- Add `read_check <recipe>`: `pom.xml` exists and `git ls-files --error-unmatch pom.xml` succeeds. Otherwise print `<recipe>: pom.xml: read failed (missing or not tracked by git)` and exit 1. A work dir that is not a git repo fails the same way.
- Add `stage_tracked` (design.md, Scan scope) with pathspecs `pom.xml ':(glob)**/pom.xml'`, an `EXIT` trap that removes the stage, and trivy run from the repo root on `"$stage"` with today's flags (`--offline-scan --scanners vuln --severity HIGH,CRITICAL`; `--skip-dirs` is no longer needed).
- New subcommand `audit`: run `read_check audit`. With `NVD_API_KEY` set, run today's dependency-check command unchanged. Otherwise print the existing "NVD_API_KEY not set" notice, then resolve (`audit: pom.xml: mvn dependency:resolve failed` on error), then stage, then `trivy fs … --exit-code 1 "$stage"`.
- `findings`: `read_check deps-findings`, resolve (`deps-findings: pom.xml: mvn dependency:resolve failed`), stage, then trivy JSON into `$out`. Keep the "trivy wrote no report" check.
- The `audit` recipe in both `devbox.json.jinja` files becomes `bash scripts/deps.sh audit`. Update the usage line and header comment of `deps.sh`.
- In both `CLAUDE.md.jinja` files, the `audit` row says trivy scans the git-tracked `pom.xml` files.
- library-java's `deps.sh` is a copy of service-java's (`scripts/sync-template-copies.py --check`).

**Done when:** the AC-229.4 and AC-229.5 Java acceptance tests pass, plus `test_deps_templates.py`, `test_217_library_java.py` and `sync-template-copies.py --check`.

## t3 — .NET deps.sh audit and findings: lock read check, dotnet restore --locked-mode, trivy on a staging dir of tracked lock files

**Files:** templates/service-dotnet/scripts/deps.sh, templates/library-dotnet/scripts/deps.sh
**Covers:** AC-229.4, AC-229.5, AC-229.7
**Goal:** The .NET audit and findings scan only the git-tracked `packages.lock.json` files, after checking that they match the project files.

**Implementation notes:**
- Add `read_check <recipe>`: `git ls-files -- ':(glob)**/packages.lock.json'` (bin/ and obj/ dropped) is not empty. Otherwise print `<recipe>: packages.lock.json: read failed (none tracked by git)` and exit 1.
- Then `dotnet restore --locked-mode >&2`. On failure print `<recipe>: packages.lock.json: dotnet restore --locked-mode failed (out of date with the project files)` and exit 1.
- Stage the tracked lock files (design.md, Scan scope). `audit` runs `trivy fs --scanners vuln --severity HIGH,CRITICAL --exit-code 1 "$stage"`, and `findings` runs the same with `--format json --output "$out"`. Both run from the repo root. Drop the old `skip` array.
- `bump` and `locked_versions` stay unchanged (`test_218_service_dotnet.py` reads `--force-evaluate` from the script).
- library-dotnet's `deps.sh` is a copy of service-dotnet's.

**Done when:** the AC-229.4 and AC-229.5 .NET acceptance tests pass, plus `test_218_service_dotnet.py`, `test_221_library_dotnet.py` and `sync-template-copies.py --check`.

## t4 — cplat deps: outside_lock check, OutsideLock error in findings and patch, changelog fragment

**Files:** scripts/cplat/deps_parse.py, scripts/cplat/deps.py, docs/changelog.d/229-security-audit-reads-only-the-lock.fixed.md
**Covers:** AC-229.6
**Goal:** A report that names a package outside the lock makes `cplat deps findings` and `cplat deps patch` fail with the design.md message. Nothing is bumped and no decision is asked.

**Implementation notes:**
- `deps_parse.outside_lock(shape, repo, findings)` follows the design.md signature. It reads files only, like `declared`: `uv.lock` with `tomllib`, each `dep_files()` `packages.lock.json` with `json`, and the Maven coordinate regex for Java. It returns `[]` for the pnpm and govulncheck shapes and for an empty finding list.
- In `deps.py`: `class OutsideLock(PlatformError)`, `LOCK_HINT`, and in `findings()` the check between `parse` and `group`, raising with the first sorted package.
- `_cmd_patch`: in the post-round `try: new = findings(repo) except PlatformError: new = None`, re-raise `OutsideLock` first, so the outer handler reverts the round and cplat exits 1 without `ESCALATE`.
- Update the module docstring line for `findings`.
- Changelog fragment (`fixed`): the Java and .NET audits read only the git-tracked lock files, every shape fails on an unreadable or stale lock, cplat rejects findings outside the lock, and `/platform:update` brings the recipes.

**Done when:** the AC-229.6 acceptance tests pass, plus `test_deps_patch.py` and the `deps_parse` tests.
