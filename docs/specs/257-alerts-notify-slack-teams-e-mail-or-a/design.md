# Design — 257 Alerts notify Slack, Teams, e-mail or a webhook

## Decisions

- **Messages follow the issue actions, not a second firing detector.** `alertissues.reconcile` already acts once per change (file, reopen, fired-again, resolve, defer). The poll turns each such `Action` into a message, so "one message per change" (AC-257.5) follows from the issue rules. The state file only records which targets got a firing (so the resolved message goes to the same targets, AC-257.4) and what still has to be retried (AC-257.6).
- **Notify secrets reach the poll step by name through nine fixed slots.** A step before the poll (`cplat alerts notify-secrets`) reads every `notify.secret` from `applications/*/system.yaml`. It keeps only names matching `^ALERTS_NOTIFY_[A-Z0-9_]+$` and writes them, sorted and distinct, to step outputs `slot1`…`slot9`. The poll step gets `secrets[steps.notify.outputs.slotN]` for each slot and nothing else, so it never sees the whole secrets context. Nine is the most one system can name (three environments, three targets each). A repo with several systems that names more than nine gets one error line per secret left out. The name filter runs in the step itself, so a tampered `system.yaml` cannot pull `PLATFORM_APP_PRIVATE_KEY` or any other non-notify secret. GitHub environments were rejected: they need a job per environment and still name arbitrary secrets. ADR: [ADR-171](../../adr/171-alert-notify-secrets-by-named-slots.md).
- **The notify config is read from the raw `system.yaml`, not through `model.py`.** Adding `notify` to `model.Observability` would change `cplat model show --json` and render's `model_document`, which must stay byte-equal to it. AC-257.1 and AC-257.8 require that rendered output does not change.
- **Transports use only the standard library** (`urllib.request`, `smtplib`). No new dependency.
- **The secret value is checked before sending, never printed.** Slack, Teams and webhook secrets must start with `https://`. E-mail secrets must start with `smtps://`. A failure reason is only `HTTP <code>`, `timeout`, `connection failed` or `not an https:// URL` / `not an smtps:// URL`, never the exception text, because exception text can carry the host or the URL.
- **A preflight runs on every poll.** For every configured target of a reconciled application, the poll checks that its secret reached it, and prints the AC-257.7 line if not. The "old workflow" line prints once per poll. Both lines make the run exit 1 and do not touch filing.
- **Environment `*` meta alerts (`AlertPollFailing`, `AlertsDeferred` as an issue) send no message of their own.** They have no environment, so no targets. The cap still sends its one summary per target (AC-257.5).
- **`/system:set --notify` refuses an environment without an `observability` block.** Creating the block only to hold `notify` would add the collector to the manifests.
- **`notify` stays out of `model_document`, the console and `cplat model show`.** No rendered or printed model changes.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/gitops-app/scripts/render.py` (+ copy `templates/cluster-gitops/scripts/system_render.py`) | `validate_notify(obs, where)` called from `validate_alerts`; docstring example | changed |
| `scripts/cplat/alertnotify.py` | `Target`, `check_targets()` (same rules and lines as render), `load_targets(app_dir)`, `secret_names(repo_dir)`, `secrets_from_env(environ)` | new |
| `scripts/cplat/alertsend.py` | `Message`, payload builders per target type, seams `http_post` / `smtp_send`, `send()` with one retry | new |
| `scripts/cplat/alertdeliver.py` | actions → messages, preflight, dry-run lines, pending retries, notify state | new |
| `scripts/cplat/alertissues.py` | `Action.alert` and `Action.signature` filled for file, fired-again, reopen, defer and resolve | changed |
| `scripts/cplat/alerts.py` | calls `alertdeliver.run` per application, carries the `notify` state, exit code; new subcommand `notify-secrets` | changed |
| `scripts/cplat/systemset.py` | `--notify` key | changed |
| `templates/gitops-app/.github/workflows/alerts.yml`, `scripts/alert-poll.sh`, `devbox.json` | names step, slots, `--notify-secrets` mode | changed |

## Contract

### `system.yaml` (AC-257.1)

```yaml
environments:
  prod:
    observability:
      ui: lgtm
      notify:                                   # at most three
        - {to: slack,   secret: ALERTS_NOTIFY_PROD_SLACK}                      # severity default warning
        - {to: email,   secret: ALERTS_NOTIFY_SMTP, severity: critical, address: oncall@example.com}
        - {to: webhook, secret: ALERTS_NOTIFY_PAGER, severity: info}
```

Validation (`devbox run render`, also `cplat system set`). The first failing rule wins, and its message is exactly one line. `<where>` is `environments.<env>.observability`:

| Case | Line |
|---|---|
| `notify` not a list | `<where>.notify must be a list of {to, secret, severity, address}` |
| more than three | `<where>.notify: at most three targets (got <n>)` |
| `alerts: false` | `<where>.notify: alerts is false in this environment; remove notify or set alerts: true` |
| item not a mapping | `<where>.notify[<i>] must be a mapping {to, secret, severity, address}` |
| any value with `://` (checked first per item) | `<where>.notify[<i>].<key>: the address belongs in the secret <name>` (`<name>`: the item's `secret` if it is a valid name, else `ALERTS_NOTIFY_<NAME>`) |
| unknown key | `<where>.notify[<i>].<key>: unknown key (allowed: to, secret, severity, address)` |
| bad `to` | `<where>.notify[<i>].to: '<v>' must be one of slack, teams, email, webhook` |
| missing `secret` | `<where>.notify[<i>].secret: required: a GitHub Actions secret name starting with ALERTS_NOTIFY_` |
| wrong name | `<where>.notify[<i>].secret: '<v>' must match ALERTS_NOTIFY_[A-Z0-9_]+` |
| bad `severity` | `<where>.notify[<i>].severity: '<v>' must be one of critical, warning, info` |
| email without `address` | `<where>.notify[<i>].address: required for email` |
| `address` on another target | `<where>.notify[<i>].address: only email takes an address` |
| `address` not `local@domain.tld` | `<where>.notify[<i>].address: '<v>' is not an e-mail address` |

Valid `notify` changes no rendered file.

### `cplat system set --notify` (AC-257.2)

`--notify <to>=<SECRET>[,severity=<s>][,address=<a>]` | `--notify off`, inside an `--env` group like the other keys.

- Adds the target, or replaces an existing target with the same `to` and `secret`. The result is checked with `alertnotify.check_targets`, so the lines are the ones above, raised as `PlatformError`.
- Without an `observability` block: `environments.<env>.observability: notify needs observability (set --observability lgtm or none first)`.
- A malformed value: `environments.<env>.observability.notify: '<value>' is not <to>=<SECRET>[,severity=<s>][,address=<a>]`.
- will_do / did line: `add notify <to> to environments.<env>.observability (secret <SECRET>, severity <s>)`. For `off`: `remove environments.<env>.observability.notify`. A no-op line: `environments.<env>.observability.notify is not set; nothing to remove`.
- Next step, always and after the PR line: ``set the secret: `gh secret set <SECRET> -R <owner>/<repo>` `` (`<owner>/<repo>` from `origin` via `core.parse_remote` and `core.gh_repo`). The command never reads or prints a value. `--json` data adds `"notify_secret": "<SECRET>"` (null for `off`).

### Workflow → poll (AC-257.7)

```yaml
      - name: Notify secrets (spec 257)
        id: notify
        continue-on-error: true
        run: devbox run alert-notify-secrets          # = bash scripts/alert-poll.sh --notify-secrets
      - name: Poll
        env:
          # existing GH_TOKEN, ALERTS_TOKEN, ALERTS_QUERY_AUTHORIZATION, ALERTS_PROMETHEUS_URL, ALERTS_DRY_RUN unchanged
          ALERTS_NOTIFY_WORKFLOW: "1"
          ALERTS_NOTIFY_SLOT_1_NAME: ${{ steps.notify.outputs.slot1 }}
          ALERTS_NOTIFY_SLOT_1: ${{ steps.notify.outputs.slot1 != '' && secrets[steps.notify.outputs.slot1] || '' }}
          # … slots 2 to 9 alike
```

- `cplat alerts notify-secrets [--repo-dir .]` writes `slot<n>=<NAME>` lines to the file in `$GITHUB_OUTPUT` (stdout when it is unset). It prints `notify secrets: <n>` plus the names, and for each name past nine `notify secrets: <NAME> left out: at most 9 per repo`. It always exits 0.
- `alert-poll.sh --notify-secrets` checks out the same platform as the poll. When that platform's `alerts.py` lacks `notify-secrets`, it prints `notify secrets: platform <ref> has no notify (spec 257)` and exits 0.
- `alertnotify.secrets_from_env(environ) -> (workflow_ok: bool, values: dict[name, str])`. `workflow_ok` is `ALERTS_NOTIFY_WORKFLOW == "1"`, and empty values count as not set.

### Poll output lines (AC-257.5 to AC-257.7)

| When | Line | Exit |
|---|---|---|
| sent | `notified <env> <to>: <alert> <event>` | — |
| dry run | `would notify <env> <to>: <alert> <event>` | — |
| failure after the retry | `ERROR: notify <env> <to>: HTTP <code>` / `timeout` / `connection failed` / `the secret <SECRET> is not an https:// URL` (`smtps://` for email) | 1 |
| secret missing | `ERROR: notify <env> <to>: secret <SECRET> is not set (gh secret set <SECRET> -R <owner>/<repo>)` | 1 |
| secret beyond the nine slots | `ERROR: notify <env> <to>: secret <SECRET> does not reach the poll: at most 9 notify secrets per repo` | 1 |
| old workflow, `notify` set | `ERROR: notify needs the current alerts workflow: run /platform:update` (once per poll) | 1 |
| late delivery | `notified <env> <to>: <alert> <event> (retried)` | — |
| dropped | `notify <env> <to>: dropped <alert> <event>: undelivered for one hour` | — |

No line ever holds an address, an e-mail recipient or a secret value. `<owner>/<repo>` is the gitops repo.

### Messages (AC-257.3, AC-257.4)

`Message` fields are `event` (`firing`|`resolved`), `alert`, `severity`, `system` (the application directory), `environment`, `component` (`Alert.service`), `summary` (scrubbed), `issue` (URL or null), `signature` (`alert:<16 hex>`), `at` (RFC 3339 UTC, the poll's now), and `duration_s` (int, resolved only: now minus the alert's `started_at` recorded at firing).

- **webhook**: `POST <secret>`, `Content-Type: application/json`, `User-Agent: sdlc-foundry-alert-poll`. The body is exactly the fields above. `duration_s` is present only on `resolved`.
- **slack**: `POST <secret>` `{"text": "<text>"}`. `<text>` is `FIRING <alert> (<severity>) in <system>/<environment>/<component>\n<summary>\n<<issue>|issue>`. For resolved: `RESOLVED <alert> (<severity>) in <system>/<environment>/<component>, fired for <Hh MMm>\n<<issue>|issue>`. `&`, `<` and `>` in values are escaped as Slack requires.
- **teams** (workflow webhook): `POST <secret>` `{"type":"message","attachments":[{"contentType":"application/vnd.microsoft.card.adaptive","content":{"$schema":"http://adaptivecards.io/schemas/adaptive-card.json","type":"AdaptiveCard","version":"1.4","body":[{"type":"TextBlock","weight":"Bolder","text":"FIRING|RESOLVED <alert>"},{"type":"FactSet","facts":[severity, system, environment, component, summary | fired for]}],"actions":[{"type":"Action.OpenUrl","title":"Issue","url":"<issue>"}]}}]}`. `actions` is left out when `issue` is null.
- **email**: the secret is `smtps://<user>:<password>@<host>[:<port>][?from=<addr>]`, port default 465, user and password URL-decoded. The poll sends one `smtplib.SMTP_SSL(host, port, timeout=10)` + `login` (when a user is given) + `send_message`. `To` is `address`. `From` is `from`, else the user when it contains `@`, else `alert-poll@<host>`. The subject is `[FIRING] <alert> in <system>/<environment> (<severity>)` (`[RESOLVED] …`). The plain-text body has one `<field>: <value>` line per message field.
- Each HTTP call has a 10 s timeout. Any status outside 200–299, a timeout or a connection error is retried once after 2 s.
- **Cap summary** (AC-257.5): one message per target per poll when that poll deferred alerts of the target's environment that are at or above its severity. It is sent as `event: firing`, `alert: AlertsDeferred`, `component: alert-poll`, `severity` the highest deferred, `summary: "<n> new alerts wait for the next poll: <names>"`, `issue` the deferred-list issue URL when known. It is not recorded as firing, so it never gets a resolved message.

### Which action sends what

| `Action.verb` | Message |
|---|---|
| `file`, `reopen`, `fired-again` (env ≠ `*`) | `firing` to each target of `alert.environment` with `SEVERITIES.index(alert.severity) <= SEVERITIES.index(target.severity)` |
| `resolve` | `resolved` to the targets recorded as delivered for that signature, then the record is deleted. No record means no message. |
| `defer` | counted into the cap summary |
| `suppressed`, `close`, `summary`, `summary-comment`, `quiet` | nothing |

## Data

`.alert-poll/state.json` keeps `version: 1` and gains an optional top-level `notify` key. It is written only when non-empty, so a repo without `notify` writes the same file as before (AC-257.8):

```json
"notify": {
  "<app>": {
    "firing": {"alert:0123456789abcdef": {"message": {"<Message fields, event firing>": "…"}, "started": "<RFC 3339>",
                                          "delivered": ["prod/slack/ALERTS_NOTIFY_PROD_SLACK"]}},
    "pending": [{"target": "prod/slack/ALERTS_NOTIFY_PROD_SLACK", "message": {"…": "…"}, "since": "<RFC 3339>", "polls": 1}]
  }
}
```

- A target key is `<env>/<to>/<secret>`. A pending entry whose target is no longer configured is dropped with the drop line.
- On each poll, pending entries are tried first (oldest first), then the new messages. A failed new message becomes pending with `polls: 0`. Each later failed attempt adds 1. An entry is dropped after a failed attempt once `polls >= 4` or `now - since >= 60 min`. A missing secret or an old workflow counts as a failed attempt.
- `delivered` grows when a firing reaches a target, on the first try or a retry.
- A dry run reads the state but never writes it, as today.
