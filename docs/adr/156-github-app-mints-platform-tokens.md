# ADR-156: Github app mints platform tokens

**Status:** Proposed (2026-12-12)

## Context

CI and unattended runs reached other repos with fine-grained personal tokens: up to five kinds per system, created and stored by
hand, each with its own expiry date. A missed renewal stops a run; one journey waited 141 minutes for a new token. A GitHub App
is installed once per owner and hands out short-lived tokens for only the repos a step needs. GitHub Packages registries do not
accept such tokens, and on the free plan organization secrets do not reach private repos.
The full design is in the [spec](../specs/242-ci-and-the-dispatcher-authenticate-with/design.md).

## Decision

A GitHub App per owner mints short-lived CI and dispatcher tokens through cplat; personal tokens remain only for GitHub Packages registries

## Consequences

- Easier: nothing expires that a person must renew, and a leaked token is worthless after an hour.
- Harder: the owner confirms the App twice in the browser, and its id and key are stored in each repo.
- Harder: the App has no `workflows` permission, so a dispatched unit that changes `.github/workflows/` is refused and escalates.
- A later change must keep that nothing falls back to an old token when minting fails, so that a broken App is seen at once.
  A repo without `PLATFORM_APP_ID` keeps working with its tokens.
