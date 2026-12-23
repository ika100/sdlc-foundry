# Design — 273 The local web console is removed

## Decisions

- **The notifier keeps its module and its state; only the command name changes.** `scripts/cplat/notify.py` becomes the
  `cplat notify` plumbing command (`PLUMBING["notify"] = "notify"`). Its options, its state file
  (`${XDG_STATE_HOME:-~/.local/state}/sdlc-foundry/notify/<system>.json`), its lock and its `process()` API do not change, so a
  notifier started as `cplat notify` goes on from the state `cplat ui notify` left (AC-273.1) and the dispatcher, which imports
  `notify` directly, stays the same (AC-273.3). The constant `CONSOLE_KINDS` is renamed `NOTIFIER_KINDS` with the same value.
- **Removed names are answered in `cplat.py` and import nothing.** They are handled like the 4.x names in `MOVED`: one line on stderr and
  exit 2, decided in `_resolve` before `PLUMBING` and `NOUNS`, so no module loads and nothing starts (AC-273.2). `ui` leaves
  `PLUMBING` and `NOUNS["platform"]`. `/platform:ui` gets no stub (A2).
- **The console package is deleted whole.** Nothing outside `scripts/cplat/console/` and `ui.py` imports it (checked: the only importers
  are `ui.py` and tests). `console/glossary.py` and `console/sources.py` hold no helper that other code uses. `stages.py` stays because
  `cplat next`, `nextstate` and `runlist` use it. Only its docstrings change. `gitops.scratch_tree` is used by `console/preview.py` alone and goes with it.
- **No JSON output changes (AC-273.7, non-goal).** Fields that only the console read stay in `cplat system status --json`,
  `cplat needs --json`, `cplat runs --json`, `cplat spec list --json`, `cplat model show --json`, `cplat platform doctor --json` and
  `cplat system autonomy show --json`. `cplat spec review --request-changes` stays as well. The run-list cache keeps its path
  `${XDG_CACHE_HOME}/sdlc-foundry/console/prs.json`, because it is internal and moving it would only cost a re-read.
- **The JSON fixture builders of the console tests move to `tests/cplat/needs_fixtures.py`** (`STAGES`, `model_json`, `cell`,
  `status_json`, `need`, `needs_json`, `run_row`, `runs_json`, `spec_row`, `specs_json`, `doctor_json`, `default_sources`) with the same
  signatures. Tests that check the notifier, the producers or the stage vocabulary import them from there. The HTML helpers
  (`parse`, `q`, `row_of`, `disabled`), the `Console` class and the `console` fixture are deleted with `console_support.py`.
- **The notifications text gets its own guide page, `docs/notifications.md`, and the old site URL redirects there.**
  `site/redirects.mjs` maps `guides/console` to `guides/notifications`, so the recorded URL `/sdlc-foundry/guides/console/` of spec 260
  keeps serving. The page takes the console's slot in the sidebar group Tools.
- **Released history keeps its text, and its one relative link to the guide becomes a link to the last 5.x tag.** `check-links.py` checks
  `docs/CHANGELOG.md` too. Its 5.x entry links `console.md`, so that link becomes
  `https://github.com/ika100/sdlc-foundry/blob/<newest v5 tag>/docs/console.md`. The newest tag comes from `git tag -l 'v5.*' --sort=-v:refname`,
  v5.42.2 when this was written. Specs and ADRs name the guide only in code spans, so they stay as they are.
- **No 6.0 migration page is added.** The `breaking` changelog fragment is the migration text of this spec, because the change for a
  user is one line in a cron job. The fragment also says that `~/.local/state/sdlc-foundry/console/` can be deleted.
- ADR: a new ADR, created with `cplat adr add console-removed-no-server-no-ui`, records that sdlc-foundry ships no server and no UI
  and that a UI belongs to a separate project over the public JSON outputs (spec 263). It supersedes
  [ADR-055](../../adr/055-local-console-over-cplat-json.md). The architect's tool set had no shell, so the plan's t5 creates the ADR with that command.
- Departs from A3 for `test_status_console.py`: it is kept, because it checks only `cplat system status --json` fields
  (AC-122.7, .8, .42 producer side), which AC-273.7 guards. A3's own rule ("no other check is dropped") requires keeping it.
- Departs from A3's list by deleting `test_122_action_inputs.py`, `test_122_guide.py`, `test_122_help.py` and `test_122_views_b.py`
  too. Each one tests only `console.*` modules (actions, guide, help, pages), so it tests only the console as A3 describes. The
  pull request lists them with the others.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/cplat.py` | `notify` plumbing; removed names `ui`, `ui notify`, `platform ui` answered with exit 2; help text | changed |
| `scripts/cplat/notify.py` | `prog="cplat notify"`, docstrings, `NOTIFIER_KINDS` | changed |
| `scripts/cplat/ui.py`, `scripts/cplat/console/` | the console | deleted |
| `scripts/cplat/gitops.py` | `scratch_tree` removed (only the console preview used it) | changed |
| `scripts/cplat/core.py` | rate-limit hint no longer names `cplat platform ui` | changed |
| `scripts/cplat/triage_act.py` | `FIX_POINTER` names commands only | changed |
| `scripts/cplat/notify_config.py`, `unattended.py` | hints point to `docs/notifications.md`; the unknown-channel error drops "the console is always on" | changed |
| `scripts/cplat/dispatch_notify.py`, `stages.py`, `runlist.py`, `releases.py`, `engine_issue.py` | docstrings: "the system's notifier", no console | changed |
| `tests/cplat/needs_fixtures.py` | the JSON fixture builders moved from `console_support.py` | new |
| `docs/notifications.md` | the notifications guide | new |
| `docs/console.md`, `docs/img/console/`, `plugins/platform/commands/ui.md`, `docs/rules/plugins/platform/commands/ui.yml` | console guide, screenshots, slash command, its rule file | deleted |

## Contract

### `cplat notify` (AC-273.1)

```
cplat notify [--once | --loop] [--repo-dir DIR]
```

- `--once` (the default): one pass, exit 0. `--loop`: a pass every 60 seconds until stopped. `--once` and `--loop` together is an
  argparse error, exit 1 (as today). `--repo-dir` defaults to `.`.
- Behaviour, events, channels, quiet hours, digest, the state file and its format are those of `cplat ui notify` today, byte for
  byte. `notify.main(argv)` is the entry point. `cplat notify -h` shows `usage: cplat notify ...`.

### Removed names (AC-273.2)

Each one exits 2, imports no module of the console, the notifier or the server, starts no process and writes exactly one line to
stderr (nothing on stdout). Any further arguments are ignored.

| Invocation | stderr line |
|---|---|
| `cplat ui notify [args…]` | `` `cplat ui notify` is `cplat notify` in 6.0 `` |
| `cplat ui [args…]` (anything but `notify` first) | `` `cplat ui` was removed in 6.0: `cplat next` and `cplat needs` show what waits for you `` |
| `cplat platform ui [args…]` | `` `cplat platform ui` was removed in 6.0: `cplat next` and `cplat needs` show what waits for you `` |

`cplat platform` with no verb lists its verbs without `ui`.

### Hints (AC-273.6, AC-273.8)

| Where | New text |
|---|---|
| `notify_config.HINT` | `see docs/notifications.md` |
| `unattended._notify_row` fix | `set an event to instant on github, slack or email in <path> (docs/notifications.md)` |
| `triage_act.FIX_POINTER` | `(cplat dispatch status, or cplat next)` |
| `core` secondary-rate-limit hint | `another tool is using this account's GitHub budget (for example another session's CI waits or a polling script): stop it, then run the command again` |

### Docs and site (AC-273.4 to AC-273.6)

- `docs/notifications.md`, title `# Notifications`, holds the following:
  - who notifies: the system's notifier `cplat notify`, and the dispatcher for `budget`, `stuck` and `hold`
  - every event of `notify_config.EVENTS`
  - the channels `github`, `slack`, `email` and `desktop`, with the values `off`, `instant` and `digest`
  - the `notify.yaml` sample from the console guide
  - quiet hours, the digest and the platform-repo escalation rule
  - where secrets go
  - a section "Run it on a schedule" with a cron line `*/5 * * * *  cplat notify --once --repo-dir <system repo clone>` and a
    one-line launchd hint for macOS.

  Every fenced block carries a `<!-- sample: … -->` marker, as other reader pages do. The page must not contain `cplat runs`,
  `cplat status` or the word `addon`, because test_plugins_114's 4.x scan refuses them.
- Site: `sync-docs.mjs` maps `docs/notifications.md` to slug `guides/notifications` (title "Notifications", order 3) and no
  longer has `docs/console.md`. In the `astro.config.mjs` group Tools, `{ label: 'Notifications', slug: 'guides/notifications' }`
  takes the place of the console item. `redirects.mjs` adds `'guides/console': 'guides/notifications'`.
- `docs/media.yml` loses the nine console entries and its console comment. `scripts/docs-identity-baseline.json` loses
  `docs/console.md` and gains `"docs/notifications.md": 0`.

## Criteria of finished specs superseded by AC-273.4 (A4)

Fully superseded: AC-122.1, .2, .3, .6, .9, .10, .11, .12, .13, .14, .15, .16, .17, .18, .19, .20, .21, .28, .29, .31, .33, .34,
.35, .36, .37, .38, .39, .40, .41, .43, .44, .45, .46, .47, .48, .49, .52; AC-124.18, AC-124.19; AC-137.6, AC-137.7; AC-243.6.

Superseded only in their console part (the rest still holds):

| Criterion | What stays |
|---|---|
| AC-122.7, AC-122.8, AC-122.42 | the `cplat system status --json` fields (test_status_console.py) |
| AC-122.22, AC-122.24 | `notify.yaml`, resolution everywhere; "the console card disappears" goes |
| AC-122.32 | the stage vocabulary of `stages.py`, used by `cplat next` and `cplat runs --json` |
| AC-124.13, AC-124.21 | `/system:autonomy show` and the command's not-confirmed report |
| AC-124.16, AC-124.17 | undo through `/system:autonomy undo`; the `review` kind in `cplat needs --json`, approval through `/system:autonomy approve` |
| AC-137.3 | the wait and the hint, now without `cplat platform ui` |
| AC-149.3, AC-196.12 | `cplat spec list --json` |
| AC-167.12 | `cplat needs --json` and `cplat dispatch inbox` |
| AC-176.8 | the summary points to `cplat dispatch status` and `cplat next` |
| AC-192.2 | the bar texts in `stages.py`; "the console's How it works and tips show the same texts" goes |
| AC-225.12 | the media list rule; "console screenshots stay" goes |

Still in force: AC-122.4, .5, .23, .25, .26, .27, .30, .50, .51.

## Tests

Deleted (console only): `console_support.py`, `test_console_actions.py`, `test_console_pages.py`, `test_console_polish.py`,
`test_console_preview.py`, `test_console_server.py`, `test_console_static.py`, `test_124_console.py`, `test_196_console_panel.py`,
`test_243_console_banner.py`, `test_ui_cli.py`, `test_122_action_inputs.py`, `test_122_guide.py`, `test_122_help.py`, `test_122_views_b.py`.

The following files lose their console part only. The rule for each test function: one that imports `console`, uses the
`console` (or `cons`) fixture or reads `docs/console.md` goes. Every other check stays, with its imports moved to `needs_fixtures`.

| File | Change |
|---|---|
| `conftest.py` | drop the `console` fixture import |
| `autonomy_support.py` | drop `engine_run_row` and `console_data` (used only by test_124_console) |
| `test_122_final_evidence.py` | drop the panel, palette and handoff tests; keep the runlist, releases, needs and triage-detail producer tests |
| `test_122_producers_doctor.py` | drop the banner test |
| `test_124_final.py` | drop the two issue-panel tests and the console event-id test |
| `test_167_budget_inbox.py` | drop the console Inbox test; the comment "the console notifier owns `triage`" says "the system's notifier" |
| `test_179_platform_notify.py`, `test_notify_355.py`, `test_stages.py` | import from `needs_fixtures` |
| `test_notify.py` | import from `needs_fixtures`; `["ui", "notify", …]` becomes `["notify", …]` |
| `test_ghe_host.py` | drop the `console.actions` and `console.system_page` asserts; keep the rest of both tests |
| `test_rate_limit_137.py` | drop the console idle test; the hint assert names the new text |
| `test_192_stages.py` | drop the two `console.glossary` tests |
| `test_1148_detached_python.py` | drop the two console paths from the expected set |
| `test_225_doc_look.py` | drop `test_console_screenshots_stay_and_are_listed_ac_225_12` |
| `test_260_docs_structure.py` | Tools pin becomes `["guides/notifications", "guides/live-usage"]` |
| `test_plugins_114.py` | `platform` without `ui`; 47 commands |
| `test_176_act.py` | the new `FIX_POINTER` |
