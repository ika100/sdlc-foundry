# Run records and budgets

This page is for anyone who runs the platform unattended and wants to know what each run recorded, what it may spend and what happens when it fails. It lists the run store, the weekly retro, the auto-filed issues, the budgets and the limits that stop a run.

## Run records

Every run is recorded as one JSON record in a private GitHub repo ([ADR-032](adr/032-private-run-store.md)).

- **Setup:** `cplat platform runs init <owner/name>` creates the repo private (or checks an existing one) and prints `export CPLAT_RUNS_REPO=<owner/name>`. Put that line where non-interactive shells read it, since Claude Code's Bash tool loads no interactive profile: `~/.zshenv` for zsh (not `~/.zshrc`); for bash, a file named in `BASH_ENV`. Without it, records are only buffered locally. `cplat platform doctor` run from inside Claude Code shows whether the store is configured there.
- **Store host:** the store is on github.com. For a store on another GitHub host, also set `CPLAT_RUNS_HOST=<host>`. A `GH_HOST` you set yourself counts too.
- **A record holds** kind, repo, [spec](GLOSSARY.md#spec), phases with durations, CI rounds, reruns, the escalation reason and cause, and the outcome. **It never holds** secrets (redacted), file contents or logs.
- **Offline:** without a store, or when it is unreachable, records wait in a local buffer (1000) and one warning line says so. After a timeout or network error the store is skipped for 3 minutes. The run is never affected. `cplat platform runs flush` writes the buffer; `cplat platform doctor` shows it.
- **Read it:** `cplat platform runs report [--json] [--since DAYS]`; `Build paths:` splits runs by `build_path` and `one_session`.
- **Why a `pr wait` ended:** its own record carries `pr_wait.result` (`green`, `merged`, `red`, `budget-refused`, `timeout`, `no-checks`, `closed`, `merge-failed` or `error`) with the failing or pending check names. The report and the weekly retro show the count per result and the 5 checks that fail most. They count a red result as `red-ci`, not `failed`: red CI means the gate worked. Older records count as `unrecorded`.

### Token usage and cost

A record also holds a `usage` section ([ADR-035](adr/035-token-usage-from-session-transcripts.md)): calls and tokens (input, output, cache read, cache write) and an estimated cost, in total and by phase, role and model. It is read from the local Claude Code session transcripts, so it needs Claude Code 2.1.132 or later and the machine that ran the session. Only numbers and the names of phases, roles and models are stored.

- **Keep the context small:** almost all tokens are cache reads of the context the session carries into every call, so the session's length drives the usage (in one measured journey, 71 % of all tokens). Every command keeps its state in the repos and in `cplat`: start a fresh session (`/clear`) after a finished feature or step, and `/system:ship` and `/component:ship` resume from their state files. Agents keep their final reports to at most 15 lines for the same reason.
- **Read it:** `cplat platform runs usage <run_id>` (or `--session <id>`, `--json`); `cplat platform runs report` adds usage per kind.
- **As reported:** output tokens are shown as the transcripts report them, so the output cost is a lower bound. Costs are estimates from the price table in the repo (its date is printed); a model without a price shows `unknown` and marks the cost incomplete.
- **Delivered vs. gate-failed:** a run is delivered when its outcome is `done` and neither gate (`cplat platform runs gate acceptance|security`, set by `/component:build`) failed. A `done` run with a failed gate counts as gate-failed.
- **Benchmark:** `cplat platform runs benchmark <quick-task|build|ship>` runs one fixed task headless against the platform's sample service at a pinned revision and appends a `benchmark` record.
  - `build` is two phases: `/component:plan 900`, then `/component:build 900`.
  - `cplat platform runs report --benchmarks` shows median tokens and cost per workflow and platform version.
  - `ship` merges and deploys to the sample's dev. So the command resets the sample repo to the pinned revision afterwards (force-push of its main branch).
  - `--reset-first` repairs a sample left in a bad state by an earlier failed reset.
  - Benchmark runs never count in the normal report.
  - Each workflow reuses one clone, `~/.local/state/sdlc-foundry/runs/benchmark/<workflow>`, reset before every run. The reset leaves PRs, branches and tags that existed before alone.
  - Claude Code ignores a repo's permission rules in an untrusted folder. Trust the clone once: `cd` there, run `claude`, accept the dialog. The benchmark refuses to start until you have.
  - A run counts as `done` only when it produced its result: a new open PR for `quick-task` and `build`, a new merged PR for `ship`. Otherwise it is `failed` and `result_check` says why.

### Agent metrics

A build record also says how each agent did, per agent, [shape](GLOSSARY.md#shape) and model: `cplat platform runs report --agents [--json] [--since DAYS] [--repo R] [--agent NAME] [--shape SHAPE]`.

- **What is counted, against whom:**
  - coder: hand-backs (`fix rounds` by cause lint/type, test, ci, verification), red PR CI rounds (`cplat component ship land` records them, always against the coder), review findings (first pass and after a fix) and refused acceptance-test diffs;
  - architect: files outside the plan, merge conflicts (and the share that was resolved) and re-plans;
  - quality: refused test diffs; tester: untraced criteria and tests that failed for the wrong reason.
- **Not measured:** a metric whose point the run never reached is `n/a`, never 0. It is left out of the averages. Examples are an escalated Phase 0, a ship that never built and a record older than the per-agent metrics.
- **`few runs`** marks a row with fewer than 5 runs: do not read a trend into it.
- **Releases:** `--by-version` splits every row by platform version, so you can compare before and after a release.
- **Incomplete:** a recording call that failed never stops the build. It marks the run `incomplete` (counted in the row).

### Transcript reviews

A failed run gets one read-only transcript review that names its cause ([ADR-190](adr/190-failed-runs-get-a-transcript-review.md)).

- **Which runs:** benchmark runs that failed or were graded wrong, journeys that are not done or broke the guard (over 90 wall-clock minutes, over USD 14, or more than 0 platform defects), and escalated runs in headless mode. A headless run whose driven ship run is reviewed is not reviewed twice.
- **When:** `cplat headless`, `cplat platform runs benchmark` and `cplat platform runs journey end` review their own run tree right after the run record is written, and print one last line: `review: <run_id> <class>[; <run_id> unreviewable (<reason>)][; <run_id> pending (<why>)]`. The line holds no finding and does not change the exit code. Any other selected run stays pending.
- **By hand:** `cplat platform runs review <run_id> [--again] [--model M]` reviews one run (`--again` replaces a stored review), and `cplat platform runs review --pending` reviews every pending run, oldest first. `--model` defaults to `haiku`.
- **What the reviewer is:** a headless Claude session with `Read`, `Grep` and `Glob` only, working on a temporary copy of the run's transcripts. It answers with one of eight causes (`platform-defect`, `agent-behaviour`, `wrong-result`, `spec-gap`, `environment`, `external`, `slow`, `unknown`), the session and step it found the cause in, and a finding. An answer without a valid cause or evidence pointer is refused and nothing is stored.
- **Weekly limit:** at most 20 reviewer sessions per machine and ISO week (UTC). Over it, a run stays `pending (weekly limit)` until the next week or a later `--pending`.
- **Off switch:** `CPLAT_REVIEW=off` turns the automatic review off. Selected runs are still queued.
- **Where it is stored:** as a `review` follow-up next to the run record in the run store (the same buffering and private-store check as other follow-ups). The finding is redacted and cut to 300 characters.

### Weekly retro

Every Monday the platform looks back at the last complete week and proposes what to build next ([ADR-039](adr/039-weekly-retro-evidence-checked-proposals.md)).

- **Three steps, one directory:** `cplat platform retro --out DIR` builds the report (`report.json`, `report.md`, `prompt.md`), `cplat platform retro propose --dir DIR` lets headless Claude write `proposals.json`, `cplat platform retro post --dir DIR` checks and posts. A failed proposal step still posts the report with `Proposals: not generated (<reason>)`.
- **The report** covers an ISO week, Monday to Sunday UTC, with every figure next to the week before:
  - runs per kind and outcome;
  - phase durations;
  - CI rounds and reruns;
  - escalations by cause with the top reasons;
  - reruns by check;
  - platform issues counted again in the week;
  - the per-agent metrics.
- **Failure causes:** the report counts the reviewed runs of the week per cause next to the week before, with the unreviewable and not reviewed runs (and those held back by the weekly limit). The public issue shows counts and run ids only; findings and evidence pointers stay in the private report, and `retro post` refuses a body that holds one. A cause with at least 3 runs (not `unknown`) can back a spec proposal.
- **Proposals are checked:** each cites evidence refs of the report with their exact values. A proposal without a matching ref, with a bad format, or over the limit (5 specs, 3 prompt changes) is refused and counted. A finding an open spec or issue already covers is shown as `amends spec NNN` or `see #N`.
- **Public and private:** the issue `Weekly retro <week>` in the platform repo has counts and placeholders only. A leak check stops the post if a repo, spec or store name remains. The full report goes to `retros/<week>.md` and `.json` in the run store. An earlier week's open retro issue is commented on and closed.
- **Setup:** `cplat platform runs init <owner/name>` adds `.github/workflows/cplat-retro.yml` and the daily token check `.github/workflows/cplat-tokens.yml` (warns before `RETRO_GH_TOKEN` expires) to the store; it needs `gh auth refresh -h github.com -s workflow` once. Give the store repo a self-hosted runner (variable `CI_RUNNER`) and the secrets `CLAUDE_CODE_OAUTH_TOKEN` (`claude setup-token`) and `RETRO_GH_TOKEN` (fine-grained: Issues read/write on the platform repo, Contents read/write on the store). `cplat platform doctor` warns about what is missing.
- **By hand:** `cplat platform retro` prints the report and writes nothing; `cplat platform retro --week 2026-W42` picks another complete week.

## Auto-filed platform issues

When a run stops because the platform itself misbehaves, the failure is filed as an issue in the platform repo ([ADR-033](adr/033-auto-filed-issues-with-signatures.md)).

- **What is filed:** an escalation with `--cause platform`, and a crash (stack trace) of any `cplat` command inside a recorded run.
- **Never filed:** causes `code`, `decision`, `environment` and `unknown`, and crashes outside a recorded run (those print the `/issue:report` hint).
- **Escalations without a cause are classified.** When no allowed cause is given, fixed rules match the reason text (case-insensitive). They record the cause with `cause_source: rule`, printing `classified as <cause> by rule <name>`.
  - A session waiting for approval of a git action and a dirty working tree are `environment`. A spec/test conflict and a build left open for review are `decision`.
  - A stated cause wins (`cause_source: given`). Only the rule `permission-denied` (a command the allowlist denied) yields `platform`, over a stated `environment`. An unmatched reason stays `unknown` (`cause_source: none`).
  - The stop gate giving up and headless `no progress` take the matching rule's cause, else `code` (red evidence) or `decision`.
  - `cplat platform runs report` and the weekly retro show `Unclassified escalations: <n> of <m> (<p>%)` and the reasons still unknown, so the rules can be extended. Older records are classified when read, never rewritten.
- **One issue per failure:** the body has a `Signature:` line. A repeat adds a +1 comment (occurrence number, date, platform version, shape, run id) to the oldest open issue. After the issue was closed, a repeat files a new issue that says `Seen again after #<n> was closed`, unless the closed one is labelled `wontfix`: then nothing is filed and the run record notes `suppressed by #<n>`.
- **Redaction:** tokens, passwords, e-mail addresses and home paths are removed, and your repo, spec and branch are replaced by `<repo>`, `<spec>` and `<branch>`. The issue never links the private run store.
- **Cap:** at most 10 new issues per 24 h per machine. +1 comments are not capped.
- **Offline:** filing can fail (`gh` missing or not logged in, no network) or the cap can be reached. The escalation still completes with the same exit status and prints `not filed: <reason>`. The filing is retried at the next `cplat platform runs flush`.
- **Off switch:** `CPLAT_AUTO_ISSUES=off` sends nothing and prints the draft instead. `CPLAT_FEEDBACK_REPO=<owner/name>` files in another repo. Run `cplat issue triage setup-labels` once so the `auto-filed` label exists.

## Budgets and repeated failures

Every unattended run tree shares one budget ([ADR-043](adr/043-one-budget-per-run-tree.md)): wall-clock minutes, agent invocations (sessions and subagents), CI reruns and estimated cost. The outermost run owns it (`cplat headless`, `/system:ship`, or a ship or build started by hand); every ship, build and CI wait below it counts against the same budget.

| Limit | Per ship | Counted by |
|---|---|---|
| `minutes` | 180 | wall clock from the root's start, carried across resumes |
| `invocations` | 60 | each headless session, and each subagent (the shared plugin's `PreToolUse` hook runs `cplat budget gate --invocation`) |
| `reruns` | 6 | each CI rerun of `cplat component ship land` and `cplat pr wait` |
| `cost` | $15 | estimated from the local transcripts; `unknown` when a price is missing, then only the other three apply |

A root that covers several ships multiplies the defaults: `cplat headless "/component:ship 102 103"` gets twice the limits, a [system](GLOSSARY.md#system) ship one set per repo in its plan. Change a limit with `--budget minutes=240` (repeatable, `off` turns one off) on `cplat headless`, `cplat component ship start`, `cplat system ship start` or `cplat platform runs begin`, or set `budget:` in `.platform-settings.yml` or `~/.config/sdlc-foundry/settings.yml`. `cplat budget show` prints the limits and what is used.

Limits are checked at safe points (before a session, a subagent or a CI rerun, at the end of a phase, before a system ship starts a repo). A run that hits one starts nothing new, escalates with cause `decision` and reason `budget exhausted: <limit>`, and stays resumable: run it again with a higher limit, and the usage continues from where it stopped. Running work is never killed, and no gate is skipped or counted as passed (`not run`).

A stage that fails twice in a row with the same error (timestamps, paths, ids, line numbers and durations removed) and no fewer failing checks stops with `no progress: <stage>`.

Every escalation leaves a recovery snapshot in `<git dir>/cplat-recovery.json`. It holds the stage, a redacted excerpt, changed files, criteria and earlier attempts, and is never uploaded. The command `cplat budget resume` shows which stages are still verified for the current HEAD, so a resumed run starts at the failing one. Run state (`cplat-ship.json`, the recovery snapshot) lives in the worktree's own git dir, so a run in one worktree never blocks or attaches to another checkout's session ([ADR-051](adr/051-run-state-is-per-worktree.md)).

### Scaled budgets and the verification grace

Once the plan exists, the default limits follow its size ([ADR-077](adr/077-budgets-scale-with-the-plan-and-verification-gets-one-grace.md)). For T tasks and C active criteria: cost `max(15, 10 + 1.5·T + 0.5·C)` USD, minutes `max(180, 60 + 15·T + 5·C)`, invocations `max(60, 20 + 5·T + C)`, reruns 6. A plan with 8 tasks and 14 criteria gets $29, 250 minutes and 74 invocations. A `budget:` setting replaces the floor and an option replaces the limit. A run covering several specs gets the sum of each spec's defaults (a part per spec), raised at the plan checkpoint and never lowered. This replaces the multiplication in the table above for runs with a plan.

When a limit is used up and every task is done, only verification is left. It then starts within a **grace** of 20 % of each limit (at least $3, 30 minutes and 10 invocations), once per run. If that is used up too, the run escalates with `budget exhausted: <limit> (grace used)`. The grace never skips a check. An incomplete transcript read counts as an `unknown` cost, not a partial sum, and subagent costs are read from cached transcripts.

## Failure summaries

A failing check reaches an agent as a compact summary made by fixed rules, not as a raw log tail. These print it: `cplat quiet`, `cplat validate run`, the pre-push `devbox run ci` and the red CI checks of `cplat component ship land` and `cplat pr wait`. The summary has the check's format and the failing tests or files with line and message. Repeated entries count once, and secrets are redacted.

A format the parsers do not know is printed as `format: unknown` with the last 40 lines. The full log stays on disk next to a `<log>.summary.json` sidecar. Agents read the summary first and open the full log only when it is not enough. The budget's no-progress signature and recovery snapshot use the summary ([ADR-071](adr/071-a-failing-check-reaches-an-agent-as-a-rule-made-summary.md)).

To get the earlier output back, run `cplat quiet --raw <script>` or set `failure_summary: off` in `.platform-settings.yml`. `cplat platform runs benchmark fix-rounds` compares a build with summaries on and off.

## A waiting session stops

A session that waits for a `cplat` command (`cplat pr wait`, `cplat component ship land`, ...) may stop. The Stop hook lets it through with one line (`ship <spec>: waiting for <command> in phase <phase>`) and does not count the stop. So a wait causes no repeated model calls ([ADR-115](adr/115-a-waiting-session-stops-and-its-wait-outlives-it.md), replacing the block of ADR-093).

Under `cplat headless` such a wait runs detached from the session. The command `cplat headless` starts no next session while it runs, polling local files and making no model call. The next session learns the result at its start (`wait <command> ended: exit <code>`). After 120 minutes it stops the wait and escalates with cause `environment`. An interactive Claude Code session keeps its background task and wakes when it ends.

**The loop guard.** `cplat headless` reads the session's transcript. A session is stopped when it makes `calls` model calls within `minutes` minutes with no tool call, no new commit, no phase change and no unit progress. The run then escalates with cause `platform` and the reason `looping: <n> model calls in <m> min without progress in phase <phase>; last message: ...`. Set it with `--loop-guard <calls>/<minutes>` (calls 3 to 100, minutes 1 to 60; default `10/5`); under the dispatcher it comes from `guard.loop_calls` and `guard.loop_minutes` in [`.platform/dispatch.yml`](dispatch.md#the-policy-file-platformdispatchyml). A bad value is refused before anything starts.

## Several runs and the usage limit

Several `cplat headless` runs in one repo, and the usage limit of your account, do not stop each other.

**Slots.** A run needs a slot before it starts a session. The repo allows `slots` runs at once (`slots` in `.platform/dispatch.yml`, else 1; `cplat dispatch slots N` overrides it). Every worktree and clone of the repo on the machine counts, and the dispatcher's units take slots from the same pool. When all slots are held, the run prints `waiting for a slot: held by <command> (pid <pid>, since <time>, <checkout>)`. It starts within 60 seconds after a holder ends, and waiting costs no budget. With `--no-wait` it exits 1 with `slot busy: held by <command> …` instead. `--dry-run` takes no slot. A slot whose holder no longer runs is freed with `freed a stale slot of <command> (pid <pid> gone)`; nothing to do.

**The usage limit.** A session that ends within 60 seconds with no output, or with the usage-limit message without a reset time, pauses the run for 5, 10, 20, 40, then 60 minutes between tries and prints `paused: usage limit, next try at <local time>`. With a given reset time the line is `paused: usage limit, resumes at <time>`, one minute after the reset. A pause counts neither as a stall, an invocation nor budget minutes.

Once the pauses of one run would exceed 360 minutes in total, or a given reset time lies beyond that, the run starts no further session. It exits 1 with `environment pause: usage limit resets at <time or "unknown">` and is recorded as escalated with cause `environment`. Run the same command again after the limit resets and it continues.
