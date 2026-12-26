# ADR-171: Alert notify secrets by named slots

**Status:** Proposed (2026-12-19)

## Context

The alert poll now sends messages to Slack, Teams, e-mail or a webhook (spec 257). Each target needs an address or credential that must not
go into `system.yaml`, so it lives in a GitHub Actions secret. A workflow step can only read a secret by a name that the workflow file
spells out, or through the whole `secrets` context. The whole context would hand the poll every secret of the repo, including
`PLATFORM_APP_PRIVATE_KEY`, and a tampered `system.yaml` could name any of them. GitHub environments were rejected: they need a job per
environment and still name arbitrary secrets.

## Decision

Alert notifications are sent by the alert poll; their secrets reach the poll step only by name, through fixed slots filled from system.yaml

## Consequences

- The poll sees only secrets named in `system.yaml` that match `ALERTS_NOTIFY_[A-Z0-9_]+`. The filter runs in the step before the poll, so
  a tampered file cannot pull any other secret.
- A repo can use at most nine notify secrets (three environments, three targets each). Each name past nine gets one error line.
- Repos that already had the alerts workflow run `/platform:update` once to get the slots; an older workflow makes the poll print an error.
- A later change must keep the name filter in the step and must never pass the whole secrets context to the poll.
