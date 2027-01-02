# Notifications

This page is for people who run a [system](GLOSSARY.md#system) and want to choose which event reaches them, and where. You pick a channel per event: GitHub, the desktop, Slack or email.

## Who notifies

- The system's notifier, `cplat notify`, sends the events about decisions and runs.
- The dispatcher sends `budget`, `stuck` and `hold` itself, and the watchdog notices `idle`, `slow` and `reminder`, in [system repos](GLOSSARY.md#system-repo) too ([dispatcher watchdog](dispatch.md#watchdog)). It also sends one `drained` notice when a drain is over.

To see what waits for you right now, run `cplat next` or `cplat needs`. Notifications tell you when something new waits.

## Events

| Event | When it fires |
|---|---|
| `approve` | a draft spec waits for your approval |
| `answer` | a draft spec has open questions |
| `escalation` | a run stopped and needs you |
| `promote` | a verified release waits for promotion |
| `alert` | an alert fired, or a smoke check failed in an environment |
| `smoke` | a smoke check failed |
| `run-done` | a run finished |
| `retro` | a retro has findings |
| `review` | an engine's fix waits for your review |
| `signal` | an engine filed a signal issue |
| `done-on-its-own` | an engine did something on its own |
| `triage` | an alert or failed smoke waits for triage |
| `budget` | a run used up its budget (sent by the dispatcher) |
| `stuck` | a run made no progress (sent by the dispatcher) |
| `hold` | a run is on hold (sent by the dispatcher) |
| `idle` | slots stay free while work waits (sent by the dispatcher) |
| `slow` | a unit runs much longer than similar units (sent by the dispatcher) |
| `reminder` | an escalation or stuck need is still unanswered (sent by the dispatcher); never sent to GitHub |
| `drained` | a drain is over: no unit runs any more (sent by the dispatcher, desktop only by default) |

## Channels

An event has one value per channel: `github`, `slack`, `email` and `desktop`. Values are `off`, `instant` or `digest` (`digest` for Slack and email only). Each event is sent once per channel.

## Choose channels

Set them in `~/.config/sdlc-foundry/notify.yaml`:

<!-- sample: illustration -->
```yaml
preset: recommended          # GitHub and desktop for decisions and alerts
events:                      # approve answer escalation promote alert smoke run-done retro ...
  promote: {github: instant, slack: digest}
slack: {channels: ["#shop-dev"]}
email: {to: me@example.com, from: cplat@example.com, host: smtp.example.com, port: 587, user: me}
digest: {at: "09:00", days: [mon, tue, wed, thu, fri]}
quiet_hours: "22:00-07:00"
```

## Quiet hours and the digest

Quiet hours hold instant sends, except an alert on prod. Held events go into the next digest, except `idle`, `slow`, `reminder` and `drained`: these are delayed until the window ends, not put in the digest. The digest goes out at the time and on the days you set. When someone resolves an event anywhere, the notification issue is closed and the next digest marks it done.

## Platform repo escalations

Escalations of runs in the platform repo (`shape: platform`) go to the desktop, never to GitHub, unless you set `events.escalation.github` yourself. Reminders stay on the desktop (and Slack or email where you set them) in every repo, never on GitHub: `events.reminder.github` has no effect, and `cplat platform doctor` warns when `notify.yaml` sets it ([ADR-192](adr/192-reminders-never-go-to-github.md)). The issues a platform run files by itself are unaffected. Other [shapes](GLOSSARY.md#shape) are unchanged.

## Where secrets go

Secrets never go in the file. It refuses `webhook`, `url`, `password` and `token`. Set `CPLAT_SLACK_WEBHOOK_<CHANNEL>` (`#shop-dev` becomes `SHOP_DEV`) and `CPLAT_SMTP_PASSWORD` as variables of the notifier's shell. Or store them in the OS keychain under service `sdlc-foundry`, with the accounts `slack-webhook:#shop-dev` and `smtp:<user>@<host>`.

## Run it on a schedule

The notifier does one pass with `--once`. Schedule it from a clone of your [system repo](GLOSSARY.md#system-repo):

<!-- sample: illustration -->
```
*/5 * * * *  cplat notify --once --repo-dir <system repo clone>
```

On macOS, use a launchd job with a `StartInterval` of 300 that runs the same command.

`cplat notify --loop` does a pass every 60 seconds until you stop it.

## Troubleshooting

Run `/platform:doctor`. It checks every channel that is on but lacks a webhook, address, host or password.
