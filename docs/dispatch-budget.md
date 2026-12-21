# The dispatcher budget: cost, plan and the usage sensor

This page is for developers who set how much the dispatcher may spend. It covers the two budget modes and the sensor that reads your subscription's limits; the rest of the dispatcher is on the [dispatcher page](dispatch.md).

## Budget

The day is your local calendar day, and the month starts on the 1st. The mode is the one the policy states (`cost` by default) and never
changes on its own. `plan` and `status` print a hint only when another mode fits. That is the case with readings of a subscription found while the mode is
`cost`, or with a pay-per-use key and no readings in mode `plan`. Both verbs show the mode's line: `cost today: $1.20 of $5.00` or
`plan usage: 5h 83 % (stop 80 %, resets 15:45) · week 41 % (pace 46 %, target 92 %, resets Mon 00:00) · reading 4 min old`.

### Mode cost

The dispatcher adds up the US dollar cost of every unit and of its own model calls since local midnight. The cost of a call is the reported
cost, else its tokens priced from the platform's price table.

- At `budget.usd_per_day` no unit starts and no model call is made. Running units go on within their own budgets, and you get one `budget` need per day.
- With `budget.usd_per_month` the same holds for the sum since the 1st, with one need per month.
- Starts continue after midnight, on the 1st or when you raise the limit.
- When a unit's usage is unknown, or its model has no price in the table, no unit starts until it is known. `status` names the unit.

`budget.tokens_per_day` still works as a deprecated cap in raw tokens, and `plan` and `status` warn about it with the cost of today. With
both keys, the first limit reached holds starts. Without `budget.usd_per_day`, `plan` shows the key as unset with the cost of the last 7 days.

### Mode plan

On a subscription the limits are shares of your plan, not dollars. The dispatcher reads them from the [usage sensor](#plan-usage-sensor).
A reading comes from the status line of an interactive session or from a headless run (a unit or a dispatcher model call). The newest
wins. `plan` and `status` name which one is in use, as `reading 4 min old (headless run)` or `(status line)`. `plan --json` has it as
`plan.origin`:

- **Weekly target.** `budget.plan.weekly_target` (92 %) of the weekly limit is the target by its reset. The pace is the target times the
  elapsed share of the week. Ahead of the pace, or at the target, no unit starts. Up to 5 points behind the pace, at most 1 unit runs at a
  time; further behind, up to `slots`.
- **Window stop.** At `budget.plan.window_stop` (80 %) of the 5-hour window no unit starts. Running units always finish.
- **Stale reading.** A reading older than 30 minutes is estimated: the reading plus the tokens the dispatcher booked since then, divided by
  the tokens per percentage point of the readings of the last 7 days. A window whose reset has passed counts from 0 %. `plan` shows
  `source: estimate`. Without a calibration for a stale reading, no unit starts and `plan` shows
  `held: plan usage unknown (install the sensor and open an interactive session)`.
- **First reading.** With no reading at all, one unit runs, so that its run can produce the first reading. `plan` shows
  `plan usage unknown: 1 unit until the first reading`, and the other ready candidates show
  `held: plan usage unknown (waiting for the first reading)`. No `budget` need is raised for it.
- **Limit messages.** A unit may end with the usage-limit message (a session or weekly limit). That holds every start until the reset it names,
  or for 60 minutes without one, even when a later reading is lower. `plan` shows `source: limit`. Usage credits are never spent to go on.

`budget.usd_per_day`, `budget.usd_per_month` and `budget.tokens_per_day` are optional in mode `plan`; when set, they cap as in mode `cost`.
While a start is held, every candidate that would have taken a slot shows `held: <reason>` in `plan` and `status`; a paused or draining
dispatcher keeps its candidates ready.

## Plan usage sensor

The readings of mode `plan` come from the status line of your interactive Claude Code sessions, which passes the subscription's limits to
the sensor script. Install it once per machine:

```
cplat dispatch sensor install
cplat dispatch sensor remove
```

`install` copies the script to `${XDG_STATE_HOME:-~/.local/state}/sdlc-foundry/usage/` and sets it as the `statusLine` of
`${CLAUDE_CONFIG_DIR:-~/.claude}/settings.json`. A status line you had before keeps working: the sensor runs it and prints its output
unchanged. `remove` restores the earlier status line (and leaves a status line you changed since the install alone). Running `install`
again only refreshes the copy.

Readings are written while an interactive session runs and shows its status line. Every headless unit and dispatcher model call writes
one too, from the rate-limit event of its output, so a dispatcher on a host without a terminal gets readings. A reading
holds both windows with the time it was taken; input without a window leaves that window's last reading in place. Readings are kept for the
machine, not for a repo, because one subscription serves all repos.
