# The dispatcher: run the backlog in parallel slots

This page is for developers who want to work through a repo's backlog without starting each run themselves. The command `cplat dispatch`
([ADR-088](adr/088-a-dispatcher-schedules-orchestrator-runs-from-a-policy-file.md)) reads a policy file, picks the issues and
[specs](GLOSSARY.md#spec) that are ready, and starts the existing `/component:fix` and `/component:ship` runs.

It runs one unit per slot, each in its own git worktree. It is plain code and calls a model only to check whether an issue is still true on `main` and whether a spec splits into parallel tasks.
You route issues, approve specs (unless you let the dispatcher) and promote to prod.

## Turn it on step by step

1. **Look first.** `cplat dispatch plan` reads only. It works without a policy file and shows the defaults, every candidate with its verdict
   (`ready` or `held: <reason>`), the order, the slot each would take and the daily token usage of the last 7 days. It writes nothing.
2. **One slot, issues only.** Commit `.platform/dispatch.yml` with a daily limit in US dollars and leave `slots` at 1 and `sources` at `[issues]`:

   <!-- sample: illustration -->
   ```yaml
   slots: 1
   budget:
     usd_per_day: 20
   ```

   Pick the limit from the 7-day cost hint of `plan`. On a subscription, set `budget.mode: plan` instead and install the
   [usage sensor](#plan-usage-sensor). Run `cplat dispatch start --once`, read its lines, then `cplat dispatch start` for the loop. Fix runs open a PR; the dispatcher lands it when the checks are green.
3. **Specs and more slots.** Add `specs` to `sources` and raise `slots` (or `cplat dispatch slots 3` for a try without a commit). Specs are
   still approved by you (`gates.approve_specs: human`); a draft waits as `held: needs-approval`.
4. **Optional: let the dispatcher approve.** `gates.approve_specs: self` approves a draft that has no open question and passes
   `cplat spec check`. The approval is a commit on the feature branch (`approved by cplat dispatch` in the changelog of the spec).

`/platform:next` does steps 2 and 3. Without a policy file it offers to set one up (`cplat dispatch setup`, a pull request
that merges on green CI). Then it starts the build (`cplat dispatch build --slots N`) in its own session.

`start` runs in the foreground until Ctrl-C or SIGTERM (`start --detach` returns at once). Units run detached, so ending the loop never kills one; the next `start`
adopts them. One loop per repo and machine.

## The policy file `.platform/dispatch.yml`

| Key | Values | Default |
|---|---|---|
| `slots` | integer 1 to 10: units building at once. A unit that only lands (status `landing`, or a ship in its land phase) holds no build slot, at most `slots` of them land at once (#1622); a unit beyond that waits, shown as phase `waits to land`; `status` shows `slots: 2 of 3 building, 3 landing`. A unit's end stops the detached test runs it left behind | `1` |
| `ship_slots` | integer 1 to `slots`: ship units that run at once per repo | `1` |
| `host.max_load` | number > 0 or `null`: no start at this 5-minute load | `null`: the CPU cores of the machine |
| `host.min_free_memory` | number >= 0: no start below this many GiB free; `0` is off | `4` |
| `budget.mode` | `cost`, `plan` | `cost` |
| `budget.usd_per_day` | number > 0: the daily limit in US dollars | none: in mode `cost`, `start` and `resume` refuse without it (or without the deprecated `budget.tokens_per_day`) |
| `budget.usd_per_month` | number > 0: the limit since the 1st of the local month | none |
| `budget.tokens_per_day` | integer >= 1; **deprecated**, use `budget.usd_per_day` | none |
| `budget.per_unit` | map of `minutes`, `invocations`, `reruns`, `cost` to a number > 0 or `off`; passed to `cplat headless` as `--budget KEY=VALUE` | `{}` (the budgets of [unattended delivery](run-records.md#budgets-and-repeated-failures)) |
| `budget.plan.weekly_target` | number 0.50 to 1.00: the share of the weekly limit to use by its reset; only with mode `plan` | `0.92` |
| `budget.plan.window_stop` | number 0.50 to 1.00: the share of the 5-hour window at which no unit starts; only with mode `plan` | `0.80` |
| `budget.plan.filler_only` | rules `label:<name>` or `priority:P0` to `P2`; only with mode `plan`; `[]` is allowed | `[priority:P2, label:enhancement]` |
| `budget.plan.filler_tasks` | list of `{name, command}` with unique names; only with mode `plan` | `[]` |
| `budget.plan.filler_drafts` | `true`, `false`; only with mode `plan` | `true` |
| `sources` | non-empty subset of `issues`, `specs` | `[issues]` |
| `ready.labels` | labels an issue needs besides `triaged` | `[]` |
| `ready.exclude_labels` | labels that hold an issue besides `needs-decision` and `wontfix` | `[]` |
| `priority` | rules `label:<name>`, `roadmap`, `spec-order`, `oldest` | `[label:p0, label:bug, label:p1, spec-order, oldest]` (a spec at `P0` matches `label:p0` and so sorts first); with a `docs/roadmap.md` on `main`: `[label:p0, label:bug, roadmap, label:p1, spec-order, oldest]` |
| `gates.approve_specs` | `human`, `self` | `human` |
| `gates.merge` | `green-ci` | `green-ci` |
| `serialize` | subset of `merge`, `e2e`; must contain `merge` | `[merge]` |
| `guard.loop_calls` | integer 3 to 100: model calls without a tool call or other progress that make a unit "looping" | `10` |
| `guard.loop_minutes` | integer 1 to 60: the window those calls are counted in | `5` |
| `watchdog.remind_after` | duration, at least `30m`: the wait between reminders of an unanswered need | `2h` |
| `watchdog.idle_after` | duration, at least `10m`: how long slots stay free with work waiting before an `idle` notice | `30m` |
| `watchdog.slow_factor` | number >= 1.5: a unit is slow when it runs longer than this factor times the median of similar units | `2` |

A full file:

<!-- sample: illustration -->
```yaml
slots: 2
budget:
  mode: cost
  usd_per_day: 20
  usd_per_month: 300
  per_unit:
    cost: 20
sources: [issues, specs]
ready:
  labels: [bug]
  exclude_labels: [blocked]
priority: [label:p0, label:bug, label:p1, spec-order, oldest]
gates:
  approve_specs: human
  merge: green-ci
serialize: [merge]
guard:
  loop_calls: 10
  loop_minutes: 5
```

A `budget.plan.*` key in mode `cost` fails with `budget.plan.<key>: needs budget.mode: plan`. A mistake in the file exits 1 and names the key, for example `ERROR: .platform/dispatch.yml: slots: 11 is not allowed (allowed: ...)`;
nothing is started. Every verb that reads the file checks it; only `start` and `resume` need it to exist and, in mode `cost`, to carry a daily limit.

## What is ready

A candidate is an open issue labelled `triaged` (`/issue:triage` adds it when it routes an issue to a fix or a spec), or a spec on `main`
with status `approved` or `building`, or a draft. A spec and the issues it tracks are one candidate: the spec. A fix run's task is the newest `Triage:` comment by a user with write access (the reporter's text is added fenced); without one it is `/component:fix #<n>`. The verdict is `ready` or
`held` with the first reason that applies; a held item gets no label, comment or claim.

| Held reason | Meaning and what to do |
|---|---|
| `hold` | a caller ran `dispatch hold`; `resume <item>` lifts it |
| `skipped` | you ran `cplat dispatch skip`; `resume <item>` lifts it |
| `needs-decision` | a run escalated; remove the label `needs-decision` from the issue (or `resume <item>` for a spec without issue) |
| `stuck` | the last unit ended twice without finishing; read its log, then remove the label or `resume <item>` |
| `claimed` | another person, branch, run or worktree holds the item |
| `blocked` | `blocked by #N` or `depends on #N` in the text and #N is open |
| `duplicate` | an open PR already closes the issue, or a spec tracks it |
| `needs-spec` | the issue is `tracked` and no approved spec tracks it yet |
| `needs-approval` | a draft waits for your approval (or, with `self`, has an open question or a failing spec check) |
| `ship-busy` | `ship_slots` ship units already run (default 1) |
| `overlaps` | a running ship unit's plan lists the same files |
| `host busy` | the machine's 5-minute load or free memory passes `host.max_load` or `host.min_free_memory`, (load 14.2 of 12, 3.1 GiB free); holds starts before any model call |
| `stale` | `plan` only: the premise check found the issue already resolved on `main` |

**Order.** Items you pinned with `prioritize` come first; then the `priority` rules, each breaking ties of the rules before it. A spec
matches `label:pN` through its `priority: PN` and through the labels of an open issue it tracks. The `roadmap` rule puts specs of Now goals before
those of Next goals before the rest and tags them `roadmap: now (<item>)`. A policy with its own `priority` list that omits it gets a `note:` line
in `plan` ([planning with a roadmap](planning-with-a-roadmap.md)).

**Premise check.** Before an issue takes a slot, one short read-only model call checks that it is still true on `main`. If it finds the
fix already merged (the evidence must be a commit on `main` or a merged PR, checked in code), `start` comments with the evidence, labels the
issue `stale-premise` and closes it. A reopened issue is never closed as stale again. A failed call counts as "still true".

## Units, claims and labels

Each unit runs `cplat headless` in its own worktree under `${XDG_STATE_HOME:-~/.local/state}/sdlc-foundry/dispatch/<owner>__<name>/worktrees/`
on `fix/issue-<N>` or `feature/<spec id>`. Before it starts, the dispatcher claims the issue (label `in-progress`, assignee `@me`, a comment
that names `cplat dispatch`). Fix units are landed by the dispatcher (`cplat dispatch land`); ship units land themselves.

- A unit that ends without finishing is **restarted once** in the same worktree; a second time it is `stuck` and you get a `stuck` need
  with the log path.
- A unit that **escalates** gets the label `needs-decision` and a comment with the reason and the log path. Remove the label to try again;
  the unit reuses the worktree and branch, and a ship resumes its run.
- A unit whose session only talks is stopped. That means `guard.loop_calls` model calls without a tool call or other progress within
  `guard.loop_minutes`. The unit **escalates** (cause `platform`, reason `looping:`). `status` lists it under `escalated today` as
  `escalated: looping`. The dispatcher passes the effective guard to every unit as `--loop-guard <calls>/<minutes>`
  ([ADR-115](adr/115-a-waiting-session-stops-and-its-wait-outlives-it.md)).
- **A conflict with `main` goes back to the build**, as in `ship land`.
- **Parallel ship units**: `status` shows `ship units: <k> of <N>` ([ADR-183](adr/183-ship-units-run-in-parallel-slots.md)).
- **Host**: `status` shows `host: load 3.2 of 12, 18.4 GiB free`. Test runs of a machine share `$CPLAT_TEST_WORKER_BUDGET`
  pytest workers (default: the CPU cores) and wait at most 10 minutes ([ADR-179](adr/179-host-load-cap-and-test-worker-budget.md)).
- Labels used: `triaged`, `needs-decision`, `stale-premise`, `in-progress`.

## The merge lock

Every merge into the default branch that cplat makes holds a machine-wide lock per repository ([ADR-089](adr/089-every-merge-into-main-holds-the-repo-merge-lock.md)),
with or without a policy file. Inside it, a branch behind `main` is updated with `gh pr update-branch`, its checks run again, and only then
does the merge happen with `--match-head-commit`. This is how parallel slots can land one after another without breaking `main`.

While it waits, cplat prints who holds the lock. Past its timeout the command fails with `the merge lock of <repo> is held by ...`: no red check, no fix round, run it again. With `serialize: [merge, e2e]` the lock covers the whole land phase, so only one PR at a time waits for its
end-to-end checks.

How a land behaves with the e2e scope (a repo without an e2e workflow that runs `scripts/e2e-scope.py` is not affected):

- A land inside the e2e scope lets go of the lock while it waits on the checks of its updated head, then queues its merge
  behind other in-scope lands.
- A land outside the e2e scope takes the fast lane and merges meanwhile (`fast lane: <PR> waits on its checks;
  merging <PR> outside the e2e scope`).
- When all commits that arrived in `main` since the last green e2e are outside the scope, the land keeps that e2e
  (`e2e: kept the green e2e of <sha>; <n> commit(s) since are outside the e2e scope`) and cancels the e2e runs of
  the new head after the merge.
- Otherwise it prints why it waits (`e2e: waiting for the e2e of <sha>: <reason> is inside the e2e scope`).

During a platform release every merge into that repository waits for the release hold instead. cplat prints
`waiting for the release hold of <repo>: release <version> since <time>` every minute. The wait has no timeout, and the merge continues by
itself when the hold is cleared or expires. `cplat dispatch status` shows it as `release hold:`. `cplat platform hold --clear` lifts a
hold a release left at a confirmation stop.

## Budget

The day is your local calendar day, and the month starts on the 1st. The mode is the one the policy states (`cost` by default) and never
changes on its own; `plan` and `status` only print a hint when another mode fits. Both verbs show the mode's line: `cost today: $1.20 of $5.00` or
`plan usage: 5h 83 % (stop 80 %, resets 15:45) · week 41 % (pace 46 %, target 92 %, resets Mon 00:00) · reading 4 min old`.

### Mode cost

The dispatcher adds up the dollar cost of every unit and its own model calls since local midnight (reported cost, else tokens priced from the platform's price table).

- At `budget.usd_per_day` no unit starts and no model call is made. Running units go on within their own budgets, and you get one `budget` need per day.
- With `budget.usd_per_month` the same holds for the sum since the 1st, with one need per month.
- Starts continue after midnight, on the 1st or when you raise the limit.
- When a unit's usage is unknown, or its model has no price in the table, no unit starts until it is known. `status` names the unit.

`budget.tokens_per_day` still works as a deprecated cap in raw tokens. With both keys, the first limit reached holds starts.

### Mode plan

On a subscription the limits are shares of your plan, not dollars. The dispatcher reads them from the [usage sensor](#plan-usage-sensor).
A reading comes from the status line of an interactive session or from a headless run. The newest
wins; `plan` and `status` name which one is in use (`plan.origin` in `--json`):

- **Weekly target.** `budget.plan.weekly_target` (92 %) of the weekly limit is the target by its reset. The pace is the target times the
  elapsed share of the week. Ahead of the pace, or at the target, no unit starts. Behind the pace, units start up to `slots`.
- **Window stop.** At `budget.plan.window_stop` (80 %) of the 5-hour window no unit starts. Running units always finish.
- **Stale reading.** A reading older than 30 minutes is estimated: the reading plus the tokens the dispatcher booked since then, divided by
  the tokens per percentage point of the readings of the last 7 days. A window whose reset has passed counts from 0 %. `plan` shows
  `source: estimate`. Without a calibration, no unit starts and `plan` shows
  `held: plan usage unknown (install the sensor and open an interactive session)`.
- **First reading.** With no reading at all, one unit runs to produce the first one. The other candidates show
  `held: plan usage unknown (waiting for the first reading)`. No `budget` need is raised.
- **Limit messages.** A unit may end with the usage-limit message. That holds every start until the reset it names,
  or for 60 minutes without one. `plan` shows `source: limit`. Usage credits are never spent.

`budget.usd_per_day`, `budget.usd_per_month` and `budget.tokens_per_day` are optional in mode `plan`; when set, they cap as in mode `cost`.
While a start is held, each candidate shows `held: <reason>` in `plan`, and `status` shows `starts: held: <reason>` and, under `queue`, `waits for: <reason>` per item.

## Plan usage sensor

Mode `plan` reads the subscription's limits through a status-line script. Install it once per machine:

```
cplat dispatch sensor install
cplat dispatch sensor remove
```

`install` copies the script to `${XDG_STATE_HOME:-~/.local/state}/sdlc-foundry/usage/` and sets it as the `statusLine` of
`${CLAUDE_CONFIG_DIR:-~/.claude}/settings.json`. A status line you had before keeps working: the sensor runs it and prints its output
unchanged. `remove` restores it (and leaves a status line you changed since). Running `install` again only refreshes the copy.

Readings are written while an interactive session shows its status line. Every headless unit and dispatcher model call writes
one too, from the rate-limit event of its output, so a host without a terminal gets readings. A reading
holds both windows with its time; input without a window keeps that window's last reading. Readings are kept per machine, not per repo.

## Run unattended

The loop can run without a terminal, for example in a Linux container, with credentials from [environment](GLOSSARY.md#environment) variables:

1. **Claude.** On a machine with a browser run `claude setup-token` once, then export `CLAUDE_CODE_OAUTH_TOKEN=<token>` where the
   dispatcher runs. (`ANTHROPIC_API_KEY` works for mode `cost`; mode `plan` needs the token, because a pay-per-use key has no plan limits.)
2. **GitHub.** Export `GH_TOKEN=<token with contents, pull requests and issues write>`, or use the [GitHub App](#github-app-for-units).
3. **A channel that reaches you.** In `notify.yaml` set the events you want to `instant` or `digest` on `github`, `slack` or `email`;
   a desktop channel reaches nobody on a server ([notifications](notifications.md)).
4. **Check.** `cplat platform doctor --unattended` checks five rows: the Claude credential, the GitHub credential,
   the state directory, the notification channel and the budget mode. Each failing row gets a `fix:` line; the exit is 0
   when all are `ok`. No row shows a value.
5. **Start.** `cplat dispatch start`.

`start` never prompts. When a credential is missing it prints `missing credential: <VARIABLE> (<why>)`, exits 1
and runs no cycle. A stored login of Claude Code or `gh` counts as a credential.

A container works like any host. With mode `plan`, one unit runs until the first reading ([mode plan](#mode-plan)).

## Filler work

Unused plan is spent on work that can wait, in the last 24 hours before the weekly reset. [Filler work](dispatch-filler.md) lists what runs then and how `cplat dispatch budget --today N` raises the day's limit.

## GitHub App for units

The dispatcher uses the owner's GitHub App ([guide](unattended-delivery.md#one-github-app-instead-of-personal-tokens)), not a personal token. Its private key is stored on the dispatcher host, outside every repo. Run `cplat platform app setup` once on the host, or `cplat platform app setup --key <pem>` to store a key you already have.

Each unit gets a `gh` shim and a git credential helper that mint a short-lived token limited to the unit's repo and its [system repo](GLOSSARY.md#system-repo). A unit never sees the key. A push that changes `.github/workflows` is refused (the App has no Workflows permission): change workflows yourself.

## Stops in your Claude session

An interactive session lists open stops until answered, resumed or skipped; you answer. A take leases a stop to one session for two hours.

## Verbs

All verbs take `--repo DIR` (default `.`); `plan`, `status`, `report` and `inbox` take `--json`. The `--json` of `plan`, `status` and `report` is public ([Public JSON outputs](JSON-OUTPUTS.md)); `inbox` stays internal.

| Verb | What it does |
|---|---|
| `cplat dispatch build --slots N` | start a build: set the slots (1 to 10, not written to the policy), lift a pause or drain, record the build and run the loop as `start --detach` does; needs the policy with a budget; prints `Undo: cplat dispatch pause --drain` |
| `cplat dispatch start --detach` | run the loop in its own session (log `loop.log` in the state directory) and return; a loop that runs already is adopted |
| `cplat dispatch budget [--today N \| --reset-today]` | the limit of the day; raise it for today only, or go back to the policy |
| `cplat dispatch setup (--show [--json] \| --tokens-per-day N)` | the policy file from the 7-day hint; `--tokens-per-day` commits it through a pull request that merges on green CI (refused when the file exists) |
| `cplat dispatch answer <item> --answer TEXT [--question K\|C<n>\|<file>]` | answer the stop of an item: a file question (a spec's frozen-test need) records the answer in the spec's Changelog, and the item goes on once its files are answered; a person-only frozen-test question (it names the file, the line ranges and the content's sha256) takes `approve` or `reject: <reason>`, only from the person's own session, and `approve` writes the approved content with the answer; a `C<n>` question (a [spec correction](unattended-delivery.md#what-a-run-no-longer-asks)) takes `approve` or `reject: <reason>`; any other answer goes into its spec as an assumption (back to draft when a criterion changes) or as a comment on its issue; the item goes on once every question has an answer |
| `cplat dispatch start [--once]` | run the loop (one cycle with `--once`); prints one line per action: `started`, `adopted`, `landing`, `done`, `escalated`, `restarted`, `stuck`, `closed ... as stale`, `approved`, `no starts: <why>` |
| `cplat dispatch plan` | read-only view: policy, tokens, candidates with verdict, mode, slot and premise |
| `cplat dispatch status [--all] [--watch] [--json]` | local reads, no model call and no `gh`: the loop, whether starts are allowed, the slots in use and why free ones stay free (`idle:`), a table of the running units (item, name, kind, phase, tasks done of total, since, tokens, last activity, PR; a unit without news for 30 minutes shows `quiet <m> min` and its log path, a unit in a recorded wait shows `waiting: <command>`), the queue with what each item `waits for`, what `needs you`, held items, today's escalations and a `today` line. `waits for` is one of: a start hold (`paused`, `draining`, `daily budget`, `monthly budget`, `usage unknown`, `pace`, `weekly target`, `5-hour stop`, `usage limit until HH:MM`), `pace band (at most N running)`, `first reading`, `no free slot`, `ship slot busy (<item>)`, `ship_slots reached`, `blocked (<why>)`, `overlaps (<what>)`, `filler only` or `premise not yet checked`. The queue shows 10 items; `--all` shows every one. `--watch` redraws every 30 s on a terminal (Ctrl-C stops; not with `--json`). The queue, reasons and titles are those of the last cycle. `--json` is public, see [Public JSON outputs](JSON-OUTPUTS.md) |
| `cplat dispatch wait [--timeout S]` | exit 0 `IDLE`; at the end of a drain the first line is `IDLE: ... drained since <time>`, followed by the units that ended, even when items are still queued; exit 1 `ESCALATED:` or `RED:` for an event you have not seen; exit 2 `TIMEOUT` after 540 s by default, with the running units; exit 3 during a drain when no dispatcher process has run for 60 s |
| `cplat dispatch report [--since D]` | per day: delivered, escalated, held, tokens (default 7 days) |
| `cplat dispatch inbox` | `cplat needs` for this repo: approvals, answers, escalations, triage, budget, stuck |
| `cplat dispatch pause [--drain [--wait [--timeout S]]]` | `pause` starts nothing new, and a running unit stops at its next stop (its session is let through and nothing is counted; `status` keeps `paused` and adds `paused_at`, the phase and last checkpoint); `--drain` lets running units finish and starts nothing new; `--drain --wait` also returns when the drain is over, with how each unit ended (exit 0 `DRAINED: since <time>`, also when a unit escalated or failed; exit 1 `LIFTED:` when the drain was lifted first, or wrong use: `--wait` without `--drain`, `--timeout` without `--wait`, a timeout outside 1 to 7200 s, which changes nothing; exit 2 `TIMEOUT`; exit 3 `GONE:` when no dispatcher process has run for 60 s and the drain is not over). Under `cplat headless` it is a wait |
| `cplat dispatch resume [<item>]` | continue; with an item, lift its skip or hold and remove `needs-decision` from its issues (`label removed: #<n>`) |
| `cplat dispatch slots <N>` | override the slots (1 to 10); a lower number stops nothing, it only delays starts |
| `cplat dispatch prioritize <item>` | pin an item first |
| `cplat dispatch skip <item> --reason <text>` | hold an item |
| `cplat dispatch take <item> --session <id>` | lease an open stop to one session |
| `cplat dispatch hold <item> --reason <text> \| --clear` | hold an item for a caller, or lift it; notifies as `hold`, routed like `stuck` unless `events.hold` is set |

When a `pause --drain` has run out (no unit is open and no remote claim is live), the dispatcher writes one `drained` event to the local event list, once per drain. To wait for it, run `cplat dispatch pause --drain --wait`: it starts the drain, or joins one that runs, and returns when it is over. Do not rely on `cplat events --follow --kind drained --once` for this: it sees only a `drained` event written after it starts, so it misses a drain that is already over. While a drain is over, `cplat dispatch status` ends its first line with `  [drain]  drained since <time>` and `status --json` has `drained_since`; the dispatcher also sends one desktop notice per drain (event `drained` in `notify.yaml`, see [notifications.md](notifications.md)). See [JSON-OUTPUTS.md](JSON-OUTPUTS.md) for the lines.

An item is `#<N>` or `issue-<N>` (the issue), or `spec-<N>`, a zero-padded number (`054`) or the spec id (the spec). A bare number is the spec or the open issue with that number; it is refused (exit 2) when it is both or neither, or the open issues cannot be read. Write `spec-<N>` or `#<N>`. Steering takes effect within one cycle (60 seconds) and survives a restart of the loop.

## Remote slots

A slot does not have to be on the dispatcher's machine. A plain script on another machine can ask for an item with `cplat dispatch claim`, build it with `cplat dispatch build-claim` and send the result back with `cplat dispatch report-claim`. The slot never merges: the dispatcher lands the pull request under its own merge lock. [Remote slots](dispatch-remote.md) has the loop, the leases, the admission step and what stays on the dispatcher.

## Needs and notifications

`cplat needs` in a repo with `.platform/dispatch.yml` but no [system](GLOSSARY.md#system) lists the needs of that repo. Inside a system nothing changes except two
new kinds: `budget` (the daily limit was reached) and `stuck` (a unit ended twice without finishing).

Each cycle the dispatcher sends notifications through the channels of `notify.yaml` ([notifications](notifications.md)). In a repo linked to a system the system's notifier (`cplat notify`) notifies `approve`,
`answer`, `escalation` and `triage`, and the dispatcher only `budget`, `stuck` and `hold`. Elsewhere it sends all seven. No event is notified twice;
starts and completions are not notified.

**Daily digest.** Once a day at `digest.at` of `notify.yaml` (default 09:00 local), outside quiet hours, a digest goes out. Every `slack` or `email` channel
with an event set to `digest` gets the sections Delivered, Escalated, Held, Queue and Tokens since the last digest. An empty digest is
not sent.

## Watchdog

Each cycle the watchdog raises notices. It only reports and never stops, restarts or kills a unit.

| Notice | Fires when | Not when |
|---|---|---|
| `idle` | slots (`ship_slots` for ship items) stay free for `idle_after` while queued items, or items held only for `ship-busy`, could start. A pace band that caps units counts, and the reason names it. Text: `idle: <k> of <n> slots used for <minutes> min while <m> items wait (<reasons>)` | paused, draining, a budget cap or the plan stop level holds starts, usage unknown, first reading, empty queue |
| `slow` | a unit runs longer than `slow_factor` times the median of the last 10 done units of its kind and mode (5 h when fewer than 3). Once per unit; closes when it ends | the unit is paused, or is a remote claim |
| `reminder` | an `escalation` or `stuck` need stays unanswered: every `remind_after`, at most 3 times. Quiet hours delay it. Desktop only by default, never a GitHub issue; the first cycle after the update closes the reminder issues opened before, and the counts carry on | answered, resumed or skipped. In a system repo only `stuck` |

`cplat dispatch status` lists open notices after the escalated-today lines: `watchdog: idle spec-266, slow spec-265.1, reminder #42`; `--json` has `watchdog[]`. The digest gains a Watchdog section.

## State

The loop rebuilds everything on start from `git worktree list`, the unit files, live processes, the claim
comments on GitHub and the run store. The state file `${XDG_STATE_HOME:-~/.local/state}/sdlc-foundry/dispatch/<owner>__<name>/state.json` holds only
steering (pause, slots override, pins, skips, holds), the token ledger, the check cache, the GitHub snapshot (read at most every 300
seconds) and the history behind `report`. Logs are in `logs/<unit>.log` next to it. Killing the loop or rebooting loses no unit: run
`cplat dispatch start` again.

The committed allowlist of the repo decides what a fix session may do; a repo that does not allow `cplat pr open` stops at the PR and the unit
escalates with the session's last message.
