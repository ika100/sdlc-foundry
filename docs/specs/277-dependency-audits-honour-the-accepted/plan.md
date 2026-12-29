---
spec_id: 277-dependency-audits-honour-the-accepted
shape: platform
spec_hash: 6e88dbefac88
summary: "Every template's dependency audit checks .trivyignore.yaml first and applies its valid ids (trivy ignorefile, Dependency-Check suppressions, pnpm/govulncheck verdict scripts); plain .trivyignore warns, then stops at 6.4.0"
tasks:
  - id: t1
    title: "Shared helper audit-accepted.sh, library seeds and copy sync"
    files: [templates/service-typescript/scripts/audit-accepted.sh, templates/web-nextjs/scripts/audit-accepted.sh, templates/library-typescript/scripts/audit-accepted.sh, templates/service-go/scripts/audit-accepted.sh, templates/service-java/scripts/audit-accepted.sh, templates/library-java/scripts/audit-accepted.sh, templates/service-dotnet/scripts/audit-accepted.sh, templates/library-dotnet/scripts/audit-accepted.sh, templates/library-typescript/scripts/accepted-cves.sh, templates/library-java/scripts/accepted-cves.sh, templates/library-dotnet/scripts/accepted-cves.sh, templates/library-typescript/.trivyignore.yaml, templates/library-java/.trivyignore.yaml, templates/library-dotnet/.trivyignore.yaml, templates/library-typescript/copier.yml, templates/library-java/copier.yml, templates/library-dotnet/copier.yml, scripts/sync-template-copies.py]
    covers: [AC-277.3, AC-277.5, AC-277.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "TypeScript and Next.js audit: pnpm JSON report and audit-verdict.mjs"
    files: [templates/service-typescript/scripts/deps.sh, templates/web-nextjs/scripts/deps.sh, templates/library-typescript/scripts/deps.sh, templates/service-typescript/scripts/audit-verdict.mjs, templates/web-nextjs/scripts/audit-verdict.mjs, templates/library-typescript/scripts/audit-verdict.mjs, templates/service-typescript/devbox.json.jinja, templates/web-nextjs/devbox.json.jinja, templates/library-typescript/devbox.json.jinja]
    covers: [AC-277.1, AC-277.2, AC-277.3, AC-277.4, AC-277.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: "Go audit: govulncheck JSON and vulncheck-verdict.go"
    files: [templates/service-go/scripts/deps.sh, templates/service-go/scripts/vulncheck-verdict.go, templates/service-go/devbox.json.jinja]
    covers: [AC-277.1, AC-277.2, AC-277.3, AC-277.4, AC-277.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: "Java audit: Dependency-Check suppressions, trivy ignorefile, plain .trivyignore transition"
    files: [templates/service-java/scripts/deps.sh, templates/library-java/scripts/deps.sh]
    covers: [AC-277.1, AC-277.2, AC-277.3, AC-277.5, AC-277.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: ".NET audit: trivy ignorefile, plain .trivyignore transition"
    files: [templates/service-dotnet/scripts/deps.sh, templates/library-dotnet/scripts/deps.sh]
    covers: [AC-277.1, AC-277.2, AC-277.3, AC-277.5, AC-277.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t6
    title: "Template guides, list comments, docs/templates.md, ADR-009 note, changelog fragment"
    files: [templates/service-typescript/CLAUDE.md.jinja, templates/web-nextjs/CLAUDE.md.jinja, templates/library-typescript/CLAUDE.md.jinja, templates/service-go/CLAUDE.md.jinja, templates/service-java/CLAUDE.md.jinja, templates/library-java/CLAUDE.md.jinja, templates/service-dotnet/CLAUDE.md.jinja, templates/library-dotnet/CLAUDE.md.jinja, templates/service-python/.trivyignore.yaml, templates/library-python/.trivyignore.yaml, templates/service-typescript/.trivyignore.yaml, templates/web-nextjs/.trivyignore.yaml, templates/service-go/.trivyignore.yaml, templates/service-java/.trivyignore.yaml, templates/service-dotnet/.trivyignore.yaml, templates/service-java/.trivyignore, templates/library-java/.trivyignore, docs/templates.md, docs/adr/009-service-java-stack.md, docs/changelog.d/1697-dependency-audits-honour-the-accepted-list.changed.md]
    covers: []
    parallel_safe: true
    depends_on: [t1]
    done: true
---

# Plan — 277 Dependency audits honour the accepted list in every template

The contract is [design.md](design.md). The acceptance tests (`tests/cplat/test_277_*.py`) copy a template's
`scripts/`, use fake scanners as `test_229_audit_reads_the_lock.py` does, and run the real `accepted-cves.sh`,
`audit-accepted.sh` and verdict scripts. Every task runs `uv run scripts/sync-template-copies.py --check` and
`devbox run test-fast` before it is done.

## t1 — Shared helper audit-accepted.sh, library seeds and copy sync

**Files:** the eight `templates/*/scripts/audit-accepted.sh`; `scripts/accepted-cves.sh`, `.trivyignore.yaml` and `copier.yml` of library-typescript, library-java and library-dotnet; `scripts/sync-template-copies.py`
**Covers:** AC-277.3, AC-277.5, AC-277.6
**Goal:** the sourced helper of the design's contract, in all eight templates. The three libraries get the seeded empty list and the shared check.

**Implementation notes:**
- `audit_accepted` and `plain_trivyignore` exactly as in the contract. The helper finds `accepted-cves.sh` next to itself (`${BASH_SOURCE[0]}`). It contains no Jinja tokens, because the Python templates render every file.
- `PLAIN_TRIVYIGNORE_STOPS=6.4.0`. Before you commit, check that `docs/CHANGELOG.md`'s newest heading is still 6.2.x; if a newer minor shipped, use that minor + 2.
- The stamp is `platform:` of `.platform-version`. Compare with `sort -V`; a missing or unparsable value means plain ids do not count.
- The library `.trivyignore.yaml` files use the list comment that t6 gives the other templates: it names the dependency audit and the image scans where the shape has any (libraries: only the audit), and shows the example entry. Then `vulnerabilities: []`.
- Add `.trivyignore.yaml` to `_skip_if_exists` of the three library `copier.yml` files.
- `sync-template-copies.py`: add `accepted-cves.sh` for library-typescript, library-java and library-dotnet. Add `audit-accepted.sh` from service-typescript to the other seven. Add `deps.sh` and `audit-verdict.mjs` from service-typescript to web-nextjs and library-typescript; the TypeScript `deps.sh` copies are identical today, and a pair whose source is missing is skipped until t2.

**Done when:** the AC-277.6 tests and the helper-level AC-277.3/AC-277.5 tests pass (invalid list: exit 1 with `INVALID:`; WARNING text before and after the cutoff), and `sync-template-copies.py --check` is clean.

## t2 — TypeScript and Next.js audit: pnpm JSON report and audit-verdict.mjs

**Files:** `scripts/deps.sh`, `scripts/audit-verdict.mjs` and `devbox.json.jinja` of service-typescript, web-nextjs and library-typescript
**Covers:** AC-277.1, AC-277.2, AC-277.3, AC-277.4, AC-277.7
**Goal:** `devbox run audit` is `bash scripts/deps.sh audit`. It checks the list, runs `pnpm audit --prod --json` and gives the verdict from the report.

**Implementation notes:**
- `deps.sh audit`: `audit_accepted "$ids" || exit 1` first, then run pnpm (its non-zero exit with findings is expected), then `node "$here/audit-verdict.mjs" "$report" "$ids"`. Remove the temporary files on exit.
- `audit-verdict.mjs`: the report is unreadable, or has no `advisories` object: `audit: pnpm audit failed: <reason>`, exit 1. Gating severities are `high` and `critical`. An advisory is accepted when its `github_advisory_id` or one of its `cves` is in the ids file. Output lines as in the contract.
- Edit `service-typescript`, then run `sync-template-copies.py` for the other two copies. Change the `audit` recipe in all three `devbox.json.jinja` files.
- `findings` and `bump` stay unchanged.

**Done when:** the TypeScript cases of the AC-277.1–4 and AC-277.7 tests pass for all three templates.

## t3 — Go audit: govulncheck JSON and vulncheck-verdict.go

**Files:** templates/service-go/scripts/deps.sh, templates/service-go/scripts/vulncheck-verdict.go, templates/service-go/devbox.json.jinja
**Covers:** AC-277.1, AC-277.2, AC-277.3, AC-277.4, AC-277.7
**Goal:** `devbox run audit` is `bash scripts/deps.sh audit`. It checks the list, runs `govulncheck -json ./...` and gives the verdict from the stream.

**Implementation notes:**
- When govulncheck exits non-zero: `audit: govulncheck failed (exit <n>)`, exit 1, and the verdict program does not run.
- `vulncheck-verdict.go` starts with `//go:build ignore` and uses the standard library only. It decodes the stream object by object and collects `osv` entries by `id` (with `aliases` and `summary`). The gating findings are the `finding` objects whose `trace[0].function` is set, one per OSV id. Module and version come from `trace[0]`.
- A finding is accepted when one of its OSV entry's CVE or GHSA aliases is in the ids file. Output and exit as in the contract (`accept with:`, or `cannot be accepted: no CVE or GHSA id`).

**Done when:** the Go cases of the AC-277.1–4 and AC-277.7 tests pass; `go vet scripts/vulncheck-verdict.go` is clean.

## t4 — Java audit: Dependency-Check suppressions, trivy ignorefile, plain .trivyignore transition

**Files:** templates/service-java/scripts/deps.sh, templates/library-java/scripts/deps.sh
**Covers:** AC-277.1, AC-277.2, AC-277.3, AC-277.5, AC-277.7
**Goal:** both audit paths honour the list. The plain `.trivyignore` warns, and counts until the cutoff.

**Implementation notes:**
- `audit`: `audit_accepted` before `read_check`, then `plain_trivyignore "$plain" warn`.
- With `NVD_API_KEY`: when the accepted ids are not empty, write the suppression XML of the contract and add `-DsuppressionFiles=<file>`. Without accepted ids the command is unchanged. Plain ids are not used here, as before.
- trivy path: `--ignorefile <accepted ids + counting plain ids>`, with the staging dir still the last argument.
- `findings`: `plain_trivyignore "$plain" quiet` and `--ignorefile "$plain"` (never the accepted ids).
- Put every temporary file under the existing `cleanup` trap. Edit service-java, then sync library-java.

**Done when:** the Java cases of AC-277.1, .2, .3, .5 and .7 pass, with and without `NVD_API_KEY`, and `test_229_audit_reads_the_lock.py` stays green.

## t5 — .NET audit: trivy ignorefile, plain .trivyignore transition

**Files:** templates/service-dotnet/scripts/deps.sh, templates/library-dotnet/scripts/deps.sh
**Covers:** AC-277.1, AC-277.2, AC-277.3, AC-277.5, AC-277.7
**Goal:** the trivy audit honours the list. The plain `.trivyignore` warns, and counts until the cutoff.

**Implementation notes:**
- `audit`: `audit_accepted` and `plain_trivyignore warn` before `lock_stage`. Then `trivy fs ... --ignorefile <accepted + counting plain> ... "$stage"`.
- `findings`: `--ignorefile` with only the counting plain ids.
- `lock_stage` sets its own `trap ... EXIT`. Move the trap into one cleanup function that removes the stage and the id files, so that a second trap does not replace the first.
- Edit service-dotnet, then sync library-dotnet.

**Done when:** the .NET cases of AC-277.1, .2, .3, .5 and .7 pass, and `test_229_audit_reads_the_lock.py` stays green.

## t6 — Template guides, list comments, docs/templates.md, ADR-009 note, changelog fragment

**Files:** the eight `CLAUDE.md.jinja` files; the seven existing `.trivyignore.yaml` files; both Java `.trivyignore` files; `docs/templates.md`; `docs/adr/009-service-java-stack.md`; `docs/changelog.d/1697-dependency-audits-honour-the-accepted-list.changed.md`
**Covers:** none (documentation)
**Goal:** every place that called the list "for image scans" now says that the dependency audit reads it too, and the retirement of the plain file is announced.

**Implementation notes:**
- In each `audit` row of the recipe tables, say that ids accepted in `.trivyignore.yaml` (reason, expiry at most 30 days ahead) pass and are printed. In the Java rows, replace "accepted risks go in `.trivyignore`".
- The comment at the top of `.trivyignore.yaml`, the same in all ten templates (match t1's library text): the dependency audit (`devbox run audit`) reads the list, and so do the image scans where the shape has them. An npm finding needs its GHSA id. A Go finding is matched by its CVE or GHSA alias.
- Java `.trivyignore`: a deprecation comment that names `.trivyignore.yaml` and the cutoff (6.4.0). The file stays in `_skip_if_exists`.
- `docs/templates.md` row of `.trivyignore.yaml`: all ten dependency shapes; the new `audit-accepted.sh` copy.
- ADR-009: add one dated amendment line saying that accepted risks moved to `.trivyignore.yaml` (spec 277).
- Changelog fragment (`changed`): the audit reads the list in every template; the plain `.trivyignore` counts with a WARNING up to 6.4.0 and hides nothing from 6.4.0 on (A3). Use the same version as `PLAIN_TRIVYIGNORE_STOPS`, and add `**Action:**` telling the reader to move plain ids with a statement and an expiry.

**Done when:** `devbox run ci` (link check, fragment check) passes, and the doc test that compares the fragment's version with the helper constant passes.
