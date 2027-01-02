# ADR-188: Gate samples captured in a throwaway repo

**Status:** Proposed (2026-12-31)

## Context

The gate tests of spec 236 (ADR-146) read samples captured from a real GitHub run of the service-python template. Any change
to that template's `ci.yml` that touches a scan, upload or artifact line makes them stale, and only a real capture renews
them: a repository rendered from the branch, a pull request whose image `main` reuses (spec 255), a release tag, and then the
removal of the repository. Unattended runs could not do this: their `gh` calls to create or delete a repository are refused,
the dispatcher's App token cannot create repositories in an account (ADR-156), and the steps take longer than one foreground
shell call. Specs 255 and 280 stopped for a person each time. The full design is in the
[spec 298 design](../specs/298-unattended-runs-refresh-stale-gate/design.md).

## Decision

cplat platform gate-samples refresh captures stale gate samples itself in a marked, throwaway private repo on the capture runner, with the person's login scoped to that repo, and removes it and its leftovers without asking

## Consequences

- Easier: a template CI change no longer waits for a person when the machine can capture; the build runs the refresh after
  the last task that changes `ci.yml`, and a land re-plan captures when the restamp is refused (AC-298.8, AC-298.9).
- Easier: the account and the runner are one personal setting (`gate_capture` in the user settings file); nothing that names
  them is committed, and every CI job of the capture runs on the self-hosted runner, so it costs no Actions minutes.
- Harder: the person's full login is used inside unattended units for this one command (an exception to AC-242.6 and to the
  step list of ADR-184), and that login needs the `delete_repo` and `delete:packages` scopes.
- A later change must keep that only a repository with both the name pattern `gate-capture-<UTC stamp>-<id>` and the
  description marker `cplat-gate-capture:<id>` is ever listed or removed, that images are removed before their repository
  (the repository stays as the marker when they cannot be), that every full-login call goes through
  `ghaccess.full_login(step)` and prints `using your full GitHub login: capture gate samples in <owner/name>` first, and
  that the refresh never reads the run store.
