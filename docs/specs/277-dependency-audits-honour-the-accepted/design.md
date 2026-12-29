# Design — 277 Dependency audits honour the accepted list in every template

## Decisions

- **One sourced helper, one check.** `scripts/audit-accepted.sh` is a new platform-owned bash library, one
  byte-identical copy in each of the eight templates (source: `templates/service-typescript/scripts/`), kept by
  `scripts/sync-template-copies.py`. Each `scripts/deps.sh audit` sources it, checks the list first and applies the
  accepted ids in the way its scanner allows. The rules stay in the unchanged `scripts/accepted-cves.sh`. The three
  library templates get the same copy (AC-277.6). The Python templates keep their own `accepted_ignores` in `deps.sh`
  (#1625), and this spec does not change them (AC-277.7).
- **The list is checked before any scanner, Maven or restore step** (AC-277.3). When there is no `.trivyignore.yaml`,
  the helper writes nothing and the audit runs with the same arguments as before (AC-277.7). The helper never calls
  `accepted-cves.sh` on a missing file, because that call would create the file.
- **How each scanner applies the ids:**
  - **trivy** (Java without `NVD_API_KEY`, both .NET templates): `--ignorefile <tmp>`, a plain id file the audit
    writes. With an explicit `--ignorefile`, trivy stops reading `./.trivyignore` by itself, so the audit alone
    decides whether plain ids count (AC-277.5). The scan target stays the last argument.
  - **OWASP Dependency-Check** (Java with `NVD_API_KEY`, A6): a generated suppression XML is passed as
    `-DsuppressionFiles=<tmp>`, with `<cve>` for CVE ids and `<vulnerabilityName>` for GHSA ids. It is passed only when
    there are accepted ids, so with no entries the command is unchanged.
  - **pnpm** (no ignore option; its documented one writes `pnpm-workspace.yaml`): `pnpm audit --prod --json`, then
    `node scripts/audit-verdict.mjs` decides. It applies the same threshold as `--audit-level high` (severity `high` or
    `critical`) and leaves out advisories whose `github_advisory_id` or one of whose `cves` is accepted.
  - **govulncheck** (no ignore option; `-json` exits 0 with findings): `govulncheck -json ./...`, then
    `go run scripts/vulncheck-verdict.go` (`//go:build ignore`, standard library only, like `smoke-summary.go`)
    decides. A finding gates only when `trace[0].function` is set (the symbol is called), which matches
    `govulncheck ./...` exiting 3 today. It is accepted when one of the `aliases` of its `osv` entry is accepted (A1).
- **Nested entry fields (`paths`, `purls`, ...) are not applied by any audit.** An entry accepts its id across the whole
  dependency audit. Trivy audits get only ids, so all four scanners follow one rule, and an image-scan `paths` value
  names image paths, which the lock-file scan does not have.
- **`deps-findings` never reads `.trivyignore.yaml`** (AC-277.7, as in Python): the patch step needs the unfiltered
  report. Java and .NET findings also run with `--ignorefile <tmp>`, which holds the plain ids while they still count
  and is empty after that (AC-277.5). Findings print no `WARNING:` line.
- **The plain `.trivyignore` is retired by the repo's platform version, not by a later spec (A3).** The helper has one
  constant, `PLAIN_TRIVYIGNORE_STOPS=<X.Y.0>`, and reads `platform:` from `.platform-version`. Plain ids count only
  when that version sorts before the constant (`sort -V`). A missing or unreadable stamp means they do not count (fail
  safe). Every repo has a stamp from `/component:new`, `/platform:update` or adopt. The constant is the minor release
  after the first release that ships this change. The latest release today is 6.2.0 and unreleased `added` fragments
  wait, so the first release is 6.3.0 and the constant is **6.4.0**. If a minor release ships before this merges, the
  t1 coder raises both numbers. The changelog fragment names the same version, and a test compares the two.
- **The plain file stays in the Java templates with a deprecation comment, still in `_skip_if_exists`.** Removing it
  from the template could make `copier update` conflict on a repo that edited it (A4: never converted, left in place).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/<8>/scripts/audit-accepted.sh` | checks the list, writes the accepted ids, reads the plain `.trivyignore` and the cutoff | new |
| `templates/{library-typescript,library-java,library-dotnet}/{.trivyignore.yaml,scripts/accepted-cves.sh}` | seeded empty list and the shared check | new |
| `templates/{service-typescript,web-nextjs,library-typescript}/scripts/{deps.sh,audit-verdict.mjs}` | `audit` subcommand, pnpm verdict | changed / new |
| `templates/service-go/scripts/{deps.sh,vulncheck-verdict.go}` | `audit` subcommand, govulncheck verdict | changed / new |
| `templates/{service,library}-java/scripts/deps.sh` | suppression XML, trivy ignorefile, plain ids | changed |
| `templates/{service,library}-dotnet/scripts/deps.sh` | trivy ignorefile, plain ids | changed |
| `devbox.json.jinja` (TS ×3, Go) | `"audit": "bash scripts/deps.sh audit"` | changed |
| `scripts/sync-template-copies.py` | new copy pairs | changed |

## Contract

### `scripts/audit-accepted.sh` (sourced; `set -euo pipefail` in the caller)

```bash
PLAIN_TRIVYIGNORE_STOPS=6.4.0
audit_accepted <ids-file>          # 0: ids of valid entries in <ids-file>, one per line (empty when there is no list);
                                   #    each `accepted: <id> (until <date>: <statement>)` line of accepted-cves.sh on stderr
                                   # 1: accepted-cves.sh output (its `INVALID:` lines) and then
                                   #    `audit: .trivyignore.yaml has an invalid or expired entry: fix it before the audit can pass` on stderr
plain_trivyignore <ids-file> warn|quiet
                                   # always 0. Writes the ids of ./.trivyignore that still count (first token of each line
                                   # that is not blank or a comment) to <ids-file>; after the cutoff the file is empty.
                                   # `warn` and at least one id: one WARNING line on stderr (below)
```

The WARNING line (AC-277.5), with ids joined by `, `:

- before the cutoff: `WARNING: .trivyignore lists <ids>: move each to .trivyignore.yaml with a statement and an expired_at at most 30 days ahead; .trivyignore stops counting with platform 6.4.0`
- from the cutoff on: `WARNING: .trivyignore lists <ids>: they hide no finding since platform 6.4.0; move each to .trivyignore.yaml with a statement and an expired_at at most 30 days ahead`

### Audit output (AC-277.1, AC-277.2, AC-277.4)

Every audit prints the `accepted:` lines first. Each verdict script then prints one line per gating finding that is
not accepted:

- npm: `FINDING: <GHSA-id> <package>@<version>[,<version>…] (<severity>): <title>; accept with: <GHSA-id>`
- Go with aliases: `FINDING: <GO-id> <module>@<version>: <summary>; accept with: <CVE/GHSA aliases joined by ", ">`
- Go without: `FINDING: <GO-id> <module>@<version>: <summary>; cannot be accepted: no CVE or GHSA id`

The last line starts with `audit:`. With unaccepted findings it reads `audit: <n> finding(s) not accepted; to accept one after a review, add its id to .trivyignore.yaml (statement, expired_at at most 30 days ahead)` and the exit is 1. Without them it reads `audit: no finding outside the accepted list` and the exit is 0.

Scanner failure, exit 1, with the scanner's stderr passed through:

- `audit: pnpm audit failed: <reason>`: the report is not JSON, or it has no `advisories` object.
- `audit: govulncheck failed (exit <n>)`.

Java and .NET keep their scanner's own output and exit codes. trivy's table and the Dependency-Check report name the
second finding or the failure.

### Verdict scripts

```text
node scripts/audit-verdict.mjs <pnpm-report.json> <ids-file>
go run scripts/vulncheck-verdict.go <govulncheck.jsonl> <ids-file>
```

Both scripts exit 0 when no gating finding is outside the list, 1 when one is, and 1 when the report cannot be read.

### Dependency-Check suppression file (generated)

```xml
<?xml version="1.0" encoding="UTF-8"?>
<suppressions xmlns="https://jeremylong.github.io/DependencyCheck/dependency-suppression.1.3.xsd">
  <suppress><notes>accepted in .trivyignore.yaml</notes><cve>CVE-2026-1234</cve></suppress>
  <suppress><notes>accepted in .trivyignore.yaml</notes><vulnerabilityName>GHSA-abcd-1234-wxyz</vulnerabilityName></suppress>
</suppressions>
```
