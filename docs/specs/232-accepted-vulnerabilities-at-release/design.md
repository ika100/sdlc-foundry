# Design — 232 Accepted vulnerabilities at release

## Decisions

- **Trivy's own YAML ignore file (A1).** `.trivyignore.yaml` at the repo root, entries `id`, `statement`, `expired_at`
  (optional `paths` etc. pass through). Trivy reads `statement` and stops ignoring an entry on its `expired_at` day by
  itself, so the scans need no translation step. `trivy-action` v0.36.0 takes a single YAML file as `trivyignores` and
  refuses a missing one; the check writes `vulnerabilities: []` when the file is missing, so the scan never fails on that.
- **Repo-owned list, platform-owned check.** The list is in `_skip_if_exists` of the six image templates (seeded empty
  on create and on the first `/platform:update`, never overwritten). `scripts/accepted-cves.sh` is not, so a fix to the
  check reaches every repo with the next update. It is one byte-identical file per template, kept so by
  `scripts/sync-template-copies.py` with `service-python` as the source.
- **Shell and awk for CI (A2).** The image jobs run without devbox and possibly on self-hosted runners without Python, so
  the check is bash plus POSIX awk (tested with BSD awk and gawk; no `exp`/hex escapes). It reads the documented layout
  only: one line per key, entries at one indent, nested lists skipped. A layout it cannot read is an `INVALID:` line,
  never a pass.
- **Where it runs.** In the `docker` job right after checkout, without an `if`, so pull requests, main and every arch
  check the list before building; in the `release-image` job after a sparse checkout of exactly the list and the
  script (`sparse-checkout-cone-mode: false`). A failure fails the job, so main publishes no image and the tag no
  release tags.
- **The same rules in cplat.** `scripts/cplat/accepted.py` (`parse(text, today) -> (entries, problems)`, `at_commit`,
  `summary`) parses the file with PyYAML. `cplat component release accepted` prints the result. `release wait
  --commit` reads the file at the commit (`git show <sha>:.trivyignore.yaml`). A problem gives `RED` before the scan
  logs are read, because the tag's job would refuse it. The ids of valid entries are removed from the scan findings,
  and GREEN gains the `ACCEPTED:` line.
- **Release notes = the CHANGELOG entry (A4).** The Phase 6 brief of `/component:release` passes the `ACCEPTED:` line
  to the release agent as a `### Accepted vulnerabilities` section. No release agent prompt changes, and the command
  stays within its byte size: two non-rule phrases were shortened to make room.
- **Evidence.** `evidence._accepted(repo, ref)` reads the file through `gh api repos/<repo>/contents/.trivyignore.yaml?ref=<evidence commit>`.
  A 404 means no entries, and any other error is kept in `accepted_error` and never raised. Valid entries go on one line,
  and entries that are no longer valid get one `WARNING:` line each.
- **No ADR.** The decision is the user's design answer recorded in the spec. It changes no lasting platform rule beyond
  this feature.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/<image shape>/.trivyignore.yaml`, `copier.yml` | the seeded list, `_skip_if_exists` | new / changed |
| `templates/<image shape>/scripts/accepted-cves.sh` | the CI check | new |
| `templates/<image shape>/.github/workflows/ci.yml` | check steps, sparse checkout, `trivyignores` | changed |
| `scripts/sync-template-copies.py` | the byte copies of the check | changed |
| `scripts/cplat/accepted.py` | parse and rules | new |
| `scripts/cplat/comprelease.py` | `release accepted`, `wait --commit` | changed |
| `scripts/cplat/evidence.py` | accepted ids in the prod evidence | changed |
| `plugins/component/commands/release.md` | Phase 6 brief | changed |
