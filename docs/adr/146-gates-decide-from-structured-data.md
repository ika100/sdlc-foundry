# ADR-146: Gates decide from structured data

**Status:** Proposed (2026-12-07)

## Context

Issue #1263 listed six false verdicts from the gates: `release wait` answered RED or TIMEOUT from a scan table scraped out of a job log, `release target` called an unreadable staging pin "not a commit", the prod evidence printed a WARNING for data it had never read, and `cplat next` called Dev done while a job still ran. Each one guessed from text, a missing record or a failed read, and sent the person to chase a problem that did not exist or let a real one pass.

## Decision

A gate decides only from structured sources and answers UNKNOWN with a reason and one re-check command, never RED, WARNING or ready, on missing or running data.

- Structured sources only: Trivy JSON artifacts (`image-scan-*`), run and job states from `gh ... --json`, full commit SHAs.
- UNKNOWN is exit 3, printed as `UNKNOWN: <what>`, a one-line reason and a `Re-check:` command.
- A failed read is not "no record": only a read that worked and found nothing is NotFound.
- No log fallback: the scan table in the job log is not read.

## Consequences

- Repos not yet updated answer UNKNOWN on scan findings until `/platform:update` brings the template that uploads `image-scan-*`.
- The captured gate samples must be recaptured when the service-python workflow changes; a freshness check names the stale sample.
- Callers (`/component:release`, `/instance:promote`) read exit 3 and never tag or promote on it.
- Other gates follow in later specs.
