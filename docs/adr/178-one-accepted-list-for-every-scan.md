# ADR-178: One accepted list for every scan

**Status:** Proposed (2026-12-29)

## Context

The accepted list `.trivyignore.yaml` (an id, a statement and an `expired_at` at most 30 days ahead per entry) was read
by the image scan and the Python dependency audit only. The Java, .NET, TypeScript, Go and web templates audited their
dependencies without it, so an accepted finding still failed the audit, and the Java and .NET templates took accepted ids
from a plain `.trivyignore` that carries no statement and no expiry. The scanners differ: trivy and OWASP
Dependency-Check have an ignore option, `pnpm audit` and `govulncheck` have none that fits.

## Decision

Every dependency audit and image scan of a repo reads `.trivyignore.yaml`; a scanner without an ignore option gets a
verdict script; the plain `.trivyignore` is retired.

- One sourced helper, `scripts/audit-accepted.sh`, checks the list before any scanner runs and writes the accepted ids.
  Each template keeps one byte-identical copy (kept by `scripts/sync-template-copies.py`).
- trivy gets `--ignorefile`, Dependency-Check a generated suppression file, pnpm and govulncheck a verdict script that
  leaves out accepted ids.
- Plain `.trivyignore` ids count, with a warning, until the platform version stamped in the repo reaches the cutoff
  named in the helper; after that they hide nothing.
- Nested entry fields are not applied by any audit: an entry accepts its id across the whole dependency audit.

## Consequences

- An accepted finding passes the audit in every template, with the same statement and expiry rules as the image scan.
- A repo that still lists ids in `.trivyignore` gets a warning to move them before the cutoff.
- A later change to the list format or the scanner arguments touches the helper and the verdict scripts of all eight
  templates, and the copies must stay identical.
- Python templates keep their own audit handling (#1625); a later change may move them onto the helper.
