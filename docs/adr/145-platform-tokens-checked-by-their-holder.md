# ADR-145: Platform tokens checked by their holder

**Status:** Proposed (2026-12-06)

## Context

Platform secrets (`GITOPS_TOKEN`, `SERVICE_REPOS_READ_TOKEN`, `ALERTS_TOKEN`, `SYSTEMS_TOKEN`, `RETRO_GH_TOKEN`) are fine-grained tokens that expire. An expired token showed up only as a bare HTTP 401 in a failed step, long after the fact. A secret's value is only visible inside the repo that holds it, so no other repo can check it.

## Decision

Platform tokens are checked daily by the repo that holds them, via cplat tokens check filing one platform-token issue per secret.

One tested command (`cplat tokens check`) probes each secret with one GitHub request, reads its expiry header and keeps one open `platform-token` issue per (holder, secret): edited in place, commented only when the state changes, closed once the token is accepted again. Any answer other than accepted, expiring or rejected changes nothing. Steps that fail with a 401 print one line naming the secret and the fix.

## Consequences

- A token problem is found up to 14 days before it breaks, and a 401 names the secret to renew.
- Each holder repo carries a daily `tokens.yml` workflow; the run store gets `cplat-tokens.yml` from `cplat runs init`.
- Doctor and `cplat next` read the open token issues; a later change must keep the signature `token:<hash>` and the label `platform-token`.
- The issue never contains a token value.
