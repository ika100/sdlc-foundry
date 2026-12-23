# Alerts and notifications

An [environment](GLOSSARY.md#environment) with `observability` and `alerts` gets alert rules. A poll on the gitops runner turns a firing alert into a GitHub issue,
and `notify` also sends a message to Slack, Teams, e-mail or a webhook.

## How alerts become issues

The alerts workflow of the gitops repo runs the poll on the repo's own runner ([ADR-038](adr/038-alert-poll-on-the-gitops-runner.md)).
It asks the query [API](GLOSSARY.md#api) which alerts fire, files one issue per alert (keyed by a `signature`), reopens or comments on it when the alert fires again and closes it when
the alert resolves. A cap defers new alerts to the next poll and says so in one summary issue. Runner needs are in
[self-hosted-runners.md](self-hosted-runners.md).

## Notify

`observability.notify` is a list of at most three targets on an environment in `system.yaml`:

<!-- sample: illustration -->
```yaml
environments:
  prod:
    observability:
      ui: lgtm
      notify:
        - {to: slack,   secret: ALERTS_NOTIFY_PROD_SLACK}
        - {to: email,   secret: ALERTS_NOTIFY_SMTP, severity: critical, address: oncall@example.com}
```

Teams and webhook targets take the same keys (no `address`):

<!-- sample: illustration -->
```yaml
      notify:
        - {to: teams,   secret: ALERTS_NOTIFY_PROD_TEAMS, severity: critical}
        - {to: webhook, secret: ALERTS_NOTIFY_PAGER, severity: info}
```

| Key | Meaning |
|---|---|
| `to` | `slack`, `teams`, `email` or `webhook` |
| `secret` | The name of a GitHub Actions secret that holds the address. It must match `ALERTS_NOTIFY_[A-Z0-9_]+`. |
| `severity` | The lowest severity that is sent: `critical`, `warning` (default) or `info`. |
| `address` | The recipient, for `email` only. |

The address of the webhook never goes into `system.yaml`: a value with `://` is refused. The secret holds it, so the file stays safe to commit.
`notify` needs `alerts` on (the default) and changes no rendered manifest.

### Targets

- **slack**: the secret is an incoming webhook URL (`https://hooks.slack.com/…`). The message is one text with the alert, severity,
  `<system>/<environment>/<component>`, the summary and the issue link.
- **teams**: the secret is the URL of a Teams workflow webhook (`https://…`). The message is an Adaptive Card with a fact set and an
  `Issue` button.
- **email**: the secret is `smtps://<user>:<password>@<host>[:<port>][?from=<addr>]` (port 465 by default; user and password are
  URL-encoded). `address` is the recipient. The subject is `[FIRING] <alert> in <system>/<environment> (<severity>)`.
- **webhook**: the secret is an `https://` URL. The poll sends a `POST` with `Content-Type: application/json` and this body:

  ```json
  {"event": "firing", "alert": "HighErrorRate", "severity": "critical", "system": "shop", "environment": "prod",
   "component": "shop-api", "summary": "5xx rate above 5%", "issue": "https://github.com/acme/shop-gitops/issues/12",
   "signature": "alert:0123456789abcdef", "at": "2026-12-19T10:00:00Z"}
  ```

  A `resolved` message also has `duration_s`.

### Set it up

1. `/system:set --env prod --notify slack=ALERTS_NOTIFY_PROD_SLACK[,severity=warning][,address=<a>]` opens one PR. `--notify off` removes every target
   of that environment.
2. Set the secret: `gh secret set ALERTS_NOTIFY_PROD_SLACK -R <owner>/<repo>`. The command never reads or prints a value.
3. Repos that already had the alerts workflow run `/platform:update` once, so the workflow passes the named secrets to the poll.

The workflow hands the poll only the secrets that `system.yaml` names and that match `ALERTS_NOTIFY_`, in nine slots (three environments with
three targets each). It never passes the whole secrets context ([ADR-171](adr/171-alert-notify-secrets-by-named-slots.md)).

### No duplicates

The poll sends one message per change, taken from the issue actions: when the issue is filed, reopened or fires again, and when it resolves. The same alert
that stays firing sends nothing on the next poll. A resolved message goes only to the targets that got the firing message. When the poll defers
alerts because of the cap, each target gets one summary (`AlertsDeferred`) and no resolved message for it.

A message that fails is tried once more after 2 seconds, and on later polls for at most one hour or four polls. Then it is dropped with a line.
The state is in `.alert-poll/state.json` under `notify`, and only a repo that uses `notify` has that key. A dry run
(`ALERTS_DRY_RUN`) sends nothing and prints `would notify …`.

### Failure lines

A failure makes the poll exit 1, and no line holds an address, a recipient or a secret value.

| Line | Cause |
|---|---|
| `ERROR: notify <env> <to>: HTTP <code>` | the endpoint refused the message (also `timeout`, `connection failed`) |
| `ERROR: notify <env> <to>: the secret <SECRET> is not an https:// URL` | wrong secret value (`smtps://` for email) |
| `ERROR: notify <env> <to>: secret <SECRET> is not set (gh secret set <SECRET> -R <owner>/<repo>)` | the secret does not exist |
| `ERROR: notify <env> <to>: secret <SECRET> does not reach the poll: at most 9 notify secrets per repo` | more than nine names in the repo |
| `ERROR: notify needs the current alerts workflow: run /platform:update` | the repo's workflow is older than this feature |
| `ERROR: notify: <line>` | `system.yaml` has an invalid `notify` (the line names the key) |
| `notify <env> <to>: dropped <alert> <event>: undelivered for one hour` | the retries ran out (no exit 1) |
