# Unattended delivery: from an approved spec to dev

This guide is for anyone who wants Claude to take an approved [spec](GLOSSARY.md#spec) to a running `dev` without watching. It works on GitHub Free with private repos ([ADR-028](adr/028-unattended-delivery-without-branch-protection.md)).

## The flow

```
you:        /component:spec <feature>  →  answer its questions  →  /component:spec approve <NNN>     (the only decision)
unattended: /component:ship <NNN>
              plan     architect writes plan.md (skipped when a valid plan exists)
              build    failing acceptance tests → coders until green → QA → reviewer (verification.md) → image
              pr       cplat component ship pr: pushes feature/<spec>, opens the PR
              land     cplat component ship land: waits for every check; red → logs → coder → push (≤ 3 rounds); green → squash merge
              deploy   cplat component ship deploy: the service's CI publishes sha-<40>, pin-dev merges the pin PR after CI, Argo syncs
              staging  a green dev smoke dispatches pin-staging (self-merging PR), Argo syncs, staging smoke
you:        check staging  →  /instance:promote <component> --to prod   (evidence summary, reviewed PR)
```

Every gate on this path, and why a merge without a person's click can be trusted, is in [When the platform merges on its own](auto-merge.md).

The run stops on its own only when it is done or escalated. While it is unfinished, the shared plugin's Stop hook refuses to let the session end.

It escalates (`cplat component ship escalate '<reason>'`) when a rule needs you:

- a merge conflict after its re-plan (a task is re-planned once, a build at most 3 times);
- a changed acceptance test;
- a security finding with no fix released, or a bump that breaks a gate;
- a decision the spec does not answer;
- red CI after three fix rounds;
- a closed pin PR.

The hook holds only the owner. The session that started or resumed the run is held; any other session is not. A run without an owner holds nobody and says so at each stop.

Progress is a new commit on the feature branch or a phase change (for a `/system:ship` run also a repo's state change). After two stops of the owner without progress the run escalates as `no progress: 2 stops in phase <phase> without a new commit or phase change`, with the last message as an excerpt. The cause comes from a fixed rule: a matching escalation rule on the last message, else `code` when the evidence is red (untraced criteria, red tests, red required checks), else `decision`. See [ADR-070](adr/070-the-stop-hook-holds-only-the-owning-session-until-it-stops-progressing.md).

The command `/component:ship <NNN>` resumes where it stopped (and makes the resuming session the owner). The command `cplat component ship status` shows the phase at any time.

A `cplat` wait that the owner started in the run's checkout blocks the stop without counting it, as long as it still runs. Such waits are `cplat pr wait`, `cplat system ship next --wait` and `cplat dispatch wait`. The first line of the block reason reads `waiting: <command>; stops without progress: <n>/2`. The count only moves again once no wait runs ([ADR-093](adr/093-running-cplat-waits-are-visible-to-the-stop-hook.md)).

### Dependency patches

When the security gate is red because of dependencies with a released fix, the run bumps them itself (`cplat deps patch`), re-runs the gates and commits the bump, or reverts it exactly. The PR body lists each bump under "Dependency patches" (a major bump is marked) and the run record has a `patches` section. At most 2 rounds; a finding without a fix, or a bump that breaks a gate, escalates.

### Code-scanning alerts

When a code-scanning check is red, the failure summary lists its open alerts as `alert #<n> <rule> <severity> <path>:<line>: <message>` lines (worst first, at most 20). `cplat component ship land` settles them itself; the session never calls the code-scanning [API](GLOSSARY.md#api).

Each alert gets one restructure round. The coder receives the `restructure:` lines and changes the code so the flagged pattern no longer applies, without a suppression comment or a change to the scanning configuration.

An alert still open afterwards is dismissed by `cplat` only in two cases. It is in a test file (reason `used in tests`). Or it is in production code, below critical severity, with a rule from the platform's list of four clear-text rules (`py/clear-text-logging-sensitive-data`, `py/clear-text-storage-sensitive-data`, `js/clear-text-logging`, `js/clear-text-storage-of-sensitive-data`; reason `false positive`). Alerts in a frozen acceptance test file are dismissed at once. At most 5 alerts are dismissed per run, all or nothing: if any alert needs a decision, nothing is dismissed and the run stops with the alert details.

Each dismissal is written to the PR body under "Code-scanning alerts dismissed by the run" and to the run record, with a command that undoes it: `cplat component ship reopen-alert <owner>/<repo> <number> --run <run id>`. It works after the merge too. Everything else stops the run: a critical alert, another rule, or production code the list does not name.

The `gh` login of the run must read and dismiss alerts. Use a classic or OAuth token with `repo`, or a fine-grained token with Code scanning alerts: read and write. Without it the run stops and says so.

## Run it without a terminal session

<!-- sample: manual: starts Claude Code sessions on a real repository and needs a Claude account -->
```bash
cplat headless "/component:ship 012"                         # in the repo; resumes in fresh sessions until done or escalated
cplat headless "/component:ship 012" --quiet 23:30-07:00     # never start inside that window (wait for it to end)
cplat headless "/component:ship 012" --max-runs 6 --max-minutes 240 --model opus
```

Each session is `claude -p <prompt> --permission-mode acceptEdits`:

- file edits inside the repo are accepted;
- the repo's committed allowlist (`.claude/settings.json`) governs every other tool;
- everything else is refused instead of prompting.

Until 4.5.0 this was `dontAsk`, which also refused every file edit, because no allowlist grants `Edit` or `Write`. The commands `git push origin main` and `gh pr create` are `ask` rules there, so they are refused. The tool `cplat component ship` does the narrow pushes and the PR itself.

Logs are in `~/.cache/sdlc-foundry/headless/<repo>/`. The file `summary.log` has one line per run, and a desktop notification says how it ended: exit 0 shipped, 1 needs you, 3 inside the quiet window with `--no-wait`.

The coordinator session runs on Sonnet unless you choose otherwise ([ADR-036](adr/036-coordinator-model-default-and-settings.md)); `cplat headless` always passes `--model`. Precedence: the `--model` flag, then `coordinator_model` in the repo's `.platform-settings.yml`, then in `~/.config/sdlc-foundry/settings.yml`, then `sonnet`. The value is `sonnet`, `opus` or `haiku`, or a map with a `default` and one entry per workflow (`build: opus`). Any other name is refused before anything starts. The architect, reviewer and product-manager agents have their own model and keep it.

The option `--plugin-dir PATH` (repeatable) loads a plugin from a folder. The command `cplat platform runs benchmark <workflow> --plugins <worktree>/plugins` measures a change with the worktree's plugins before it is released. The record names the plugins (`dir`, `commit`, `dirty`) and the coordinator model.

Open the repo interactively once before the first headless run: Claude Code ignores a project's allowlist in a workspace it has not trusted yet ([ADOPTING.md → Unattended runs](ADOPTING.md#unattended-runs)).

### On a schedule (macOS launchd)

```xml
<!-- ~/Library/LaunchAgents/com.me.shop-api-ship.plist -->
<plist version="1.0"><dict>
  <key>Label</key><string>com.me.shop-api-ship</string>
  <key>WorkingDirectory</key><string>/Users/me/Dev/shop-api</string>
  <key>ProgramArguments</key><array>
    <string>/bin/zsh</string><string>-lc</string>
    <string>cplat headless "/component:ship 012" --quiet 23:30-07:00 --no-wait</string>
  </array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>0</integer></dict>
</dict></plist>
```

Outside a Claude session `cplat` is not on the PATH: use the plugin's launcher (`~/.claude/plugins/marketplaces/sdlc-foundry/plugins/shared/bin/cplat`), or `uv run <sdlc-foundry checkout>/scripts/cplat/cplat.py`.

## What has to be in place

| Piece | Why | Check |
|---|---|---|
| The repo is a platform repo (`.copier-answers.yml`) | shape routing, recipes, allowlist | `/platform:doctor`; existing repos: `cplat adopt --type <shape>` |
| CI on pull requests reports checks | `land` never merges without a check | a PR shows checks; self-hosted runners: `vars.CI_RUNNER` ([guide](self-hosted-runners.md)) |
| `.platform-app.yml` and the `GITOPS_TOKEN` secret | the service's CI asks the system repo for the dev pin (ADR-027) | the `pin-dev` job on `main` does not print a notice |
| The `SERVICE_REPOS_READ_TOKEN` secret in each system repo | `cplat component ship gitops pr` marks its PRs with `Service-ref: <owner>/<repo>@<branch>`; the gitops CI reads that branch's CRDs with this token (fine-grained, Contents: read on the service repos) and validates the Components against them. Without it a marked PR fails its check | `cplat platform doctor` in the system repo (a warning when missing) |
| The component is in the system's `system.yaml` | pin-dev pins only composed components; for services the generator cannot express, use an `external` entry ([ADR-029](adr/029-external-services.md)) | `/system:status` in the system repo |
| Actions may open PRs in the system repo | pin-dev opens the pin PR | `gh api repos/<org>/<gitops>/actions/permissions/workflow` |
| Optional: a kube context | `cplat component ship deploy --context <ctx>` also waits for Argo `Synced/Healthy` | `kubectl --context <ctx> -n argocd get applications` |

## One GitHub App instead of personal tokens

CI and the dispatcher authenticate with a GitHub App you own, not with personal tokens. One command creates it: `cplat platform app setup`, run in the [system](GLOSSARY.md#system)'s [system repo](GLOSSARY.md#system-repo) (or the [cluster](GLOSSARY.md#cluster) repo). It opens the App creation in your browser; confirm it, and install it with **Only select repositories**. The App has Contents, Pull requests and Issues on write and Metadata on read, and no Workflows permission.

It replaces these secrets:

| Secret | Used for |
|---|---|
| `GITOPS_TOKEN` | the service's CI asking the system repo for the dev pin |
| `SERVICE_REPOS_READ_TOKEN` | the gitops CI reading the service repos' CRDs |
| `ALERTS_TOKEN` | filing alert issues in the component repos |
| `SYSTEMS_TOKEN` | the cluster repo's CI reading the system repos |
| `PACKAGES_READ_TOKEN` | private release-asset wheels only |

GitHub Packages registries (npm, Maven, NuGet) keep `PACKAGES_READ_TOKEN`: an installation token cannot read them.

**Switch a repo over:**

1. Set the variable and the secret: `gh variable set PLATFORM_APP_ID -R <owner/name>` and `gh secret set PLATFORM_APP_PRIVATE_KEY -R <owner/name> < key.pem`.
2. In a consumer repo run `/platform:update` to get the steps that mint the token. Until then its workflows keep using the token secrets.
3. Run `cplat platform doctor`. When `github app` is OK it warns about each secret the App replaces. Delete them with `gh secret delete <SECRET> -R <owner/name>`.

Without the App, the token path above still works. How dispatched runs use the App is in [dispatch.md](dispatch.md#github-app-for-units).

## Feedback loops

Eight loops bring what happens in runs and in running [systems](GLOSSARY.md#system) back as data or as deduplicated issues. They file and propose; you route issues in `/issue:triage` and approve specs.

| Loop | Signal | Lands in | Setup |
|---|---|---|---|
| [Run records](#run-records) | phases, CI rounds, escalations, tokens and cost of every run | the private run store | `cplat platform runs init <owner/name>` |
| [Agent quality](#agent-metrics) | fix rounds, red CI, review findings, re-plans per agent, shape and model | the run store | none |
| [Weekly retro](#weekly-retro) | the last complete week against the one before | a `Weekly retro` issue with evidence-checked spec proposals | store workflow, runner and two secrets |
| [Platform failures](#auto-filed-platform-issues) | escalations with cause `platform`, `cplat` crashes | one issue per signature in `ika100/sdlc-foundry` | `cplat issue triage setup-labels` |
| [Smoke in dev](#smoke-in-dev) | `(smoke)` criteria against the deployed service | the run record; a `smoke-failure` issue in the service repo | `expose:` and `hosts.dev` in `system.yaml` |
| [Firing alerts](adr/038-alert-poll-on-the-gitops-runner.md) | alert rules of the `observability` setting and `ServiceDown` | an issue with an `env:` label in the owning repo | `ALERTS_TOKEN` in the system repo, self-hosted runner |
| Report an issue (`/issue:report`) | anything a person or agent hits, secrets removed | an issue, filed after your OK | `gh` logged in |
| Triage (`/issue:triage`) | new issues from all of the above | a spec, quick-task, fix-bug or reply | none |

## Run records

Every run is recorded as one JSON record in a private GitHub repo ([ADR-032](adr/032-private-run-store.md)).

- **Setup:** `cplat platform runs init <owner/name>` creates the repo private (or checks an existing one) and prints `export CPLAT_RUNS_REPO=<owner/name>`. Put that line where non-interactive shells read it too, because the shells of Claude Code's Bash tool do not load an interactive profile: `~/.zshenv` for zsh (not `~/.zshrc`); for bash, a file named in `BASH_ENV`. Without it, the runs of an agent's `cplat` calls are only buffered locally. `cplat platform doctor` run from inside Claude Code shows whether the run store is configured there.
- **Store host:** the store is on github.com. For a store on another GitHub host, also set `CPLAT_RUNS_HOST=<host>`. A `GH_HOST` you set yourself counts too.
- **A record holds** kind, repo, spec, phases with durations, CI rounds, reruns, the escalation reason and cause, and the outcome. **It never holds** secrets (redacted), file contents or logs.
- **Offline:** without a store, or when it is unreachable, records wait in a local buffer (1000) and one warning line says so. After a timeout or network error the store is skipped for 3 minutes, so later records, in that command and the next ones, are buffered without waiting. The run itself is never affected. `cplat platform runs flush` writes the buffer; `cplat platform doctor` shows what is waiting.
- **Read it:** `cplat platform runs report [--json] [--since DAYS]`.
- **Why a `pr wait` ended:** its own record carries `pr_wait.result` (`green`, `merged`, `red`, `budget-refused`, `timeout`, `no-checks`, `closed`, `merge-failed` or `error`) with the failing or pending check names. The report and the weekly retro show the count per result and the 5 checks that fail most. They count a red result as `red-ci` instead of `failed`: red CI means the gate worked, not that the wait broke. Records from before this have no result and count as `unrecorded`.

### Token usage and cost

A record also holds a `usage` section ([ADR-035](adr/035-token-usage-from-session-transcripts.md)): calls and tokens (input, output, cache read, cache write) and an estimated cost, in total and by phase, role and model. It is read from the local Claude Code session transcripts, so it needs Claude Code 2.1.132 or later and the machine that ran the session. Nothing but numbers and names of phases, roles and models is stored.

- **Keep the context small:** almost all tokens are cache reads of the context the session carries into every call. So the session's length, not the size of the answers, drives the usage (journey 4: about 183 k tokens re-read per call of the main session, 71 % of all tokens). Every command keeps its state in the repos and in `cplat`, so start a fresh session (`/clear`) after a finished feature or step; `/system:ship` and `/component:ship` resume from their state files. Agents keep their final reports to at most 15 lines for the same reason.
- **Read it:** `cplat platform runs usage <run_id>` (or `--session <id>`, `--json`); `cplat platform runs report` adds usage per kind.
- **As reported:** output tokens are shown as the transcripts report them, so the output cost is a lower bound. Costs are estimates from the price table in the repo (its date is printed); a model without a price shows `unknown` and marks the cost incomplete.
- **Delivered vs. gate-failed:** a run is delivered when its outcome is `done` and neither gate (`cplat platform runs gate acceptance|security`, set by `/component:build`) failed. A `done` run with a failed gate counts as gate-failed, next to the failed, escalated and abandoned runs.
- **Benchmark:** `cplat platform runs benchmark <quick-task|build|ship>` runs one fixed task headless against `ika100/todo-api` at a pinned revision and appends a `benchmark` record.
  - `build` is two phases: `/component:plan 900`, then `/component:build 900`.
  - `cplat platform runs report --benchmarks` shows median tokens and cost per workflow and platform version.
  - `ship` merges and deploys to the sample's dev, so the command resets the sample repo to the pinned revision afterwards (force-push of its main branch).
  - `--reset-first` repairs a sample left in a bad state by an earlier failed reset.
  - Benchmark runs never count in the normal report.
  - Each workflow reuses one clone, `~/.local/state/sdlc-foundry/runs/benchmark/<workflow>`, reset before every run.
  - Claude Code ignores a repo's permission rules in an untrusted folder, so trust it once: `cd` there, run `claude`, accept the dialog. The benchmark refuses to start until you have.
  - A run counts as `done` only when it produced its result: a new open PR for `quick-task` and `build`, a new merged PR for `ship`. Otherwise it is `failed` and `result_check` says why.
  - The reset leaves PRs, branches and tags that existed before the run alone.

### Agent metrics

A build record also says how each agent did, per agent, [shape](GLOSSARY.md#shape) and model: `cplat platform runs report --agents [--json] [--since DAYS] [--repo R] [--agent NAME] [--shape SHAPE]`.

- **What is counted, against whom:**
  - coder: hand-backs (`fix rounds` by cause lint/type, test, ci, verification), red PR CI rounds (`cplat component ship land` records them, always against the coder), review findings (first pass and after a fix) and refused acceptance-test diffs;
  - architect: files outside the plan, merge conflicts (and the share that was resolved) and re-plans;
  - quality: refused test diffs; tester: untraced criteria and tests that failed for the wrong reason.
- **Not measured:** a metric whose point the run never reached is `n/a`, never 0. It is left out of the averages. Examples are an escalated Phase 0, a ship that never built and a record older than the per-agent metrics.
- **`few runs`** marks a row with fewer than 5 runs: do not read a trend into it.
- **Releases:** `--by-version` splits every row by platform version, versions side by side, so you can compare before and after a release.
- **Incomplete:** a recording call that failed or was malformed never stops the build; it marks the run `incomplete` (counted in the row) and the report still shows what was recorded.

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
- **Proposals are checked:** each cites evidence refs of the report with their exact values. A proposal without a matching ref, with a bad format, or over the limit (5 specs, 3 prompt changes) is refused and counted. A finding an open spec or issue already covers is shown as `amends spec NNN` or `see #N`.
- **Public and private:** the issue `Weekly retro <week>` in `ika100/sdlc-foundry` has counts and placeholders only. A leak check stops the post if a repo, spec or store name remains. The full report goes to `retros/<week>.md` and `.json` in the run store. An earlier week's open retro issue is commented on and closed.
- **Setup:** `cplat platform runs init <owner/name>` adds `.github/workflows/cplat-retro.yml` and the daily token check `.github/workflows/cplat-tokens.yml` (warns before `RETRO_GH_TOKEN` expires) to the store (it needs `gh auth refresh -h github.com -s workflow` once). Give the store repo a self-hosted runner (variable `CI_RUNNER`) and the secrets `CLAUDE_CODE_OAUTH_TOKEN` (`claude setup-token`) and `RETRO_GH_TOKEN` (fine-grained: Issues read/write on the platform repo, Contents read/write on the store). `cplat platform doctor` warns about what is missing.
- **By hand:** `cplat platform retro` prints the report and writes nothing; `cplat platform retro --week 2026-W42` picks another complete week.

## Auto-filed platform issues

When a run stops because the platform itself misbehaves, the failure is filed as an issue in `ika100/sdlc-foundry` ([ADR-033](adr/033-auto-filed-issues-with-signatures.md)).

- **What is filed:** an escalation with `--cause platform`, and a crash (stack trace) of any `cplat` command inside a recorded run.
- **Never filed:** causes `code`, `decision`, `environment` and `unknown`, and crashes outside a recorded run (those print the `/issue:report` hint).
- **Escalations without a cause are classified.** When no allowed cause is given, fixed rules match the reason text (case-insensitive). They record the cause with `cause_source: rule`, printing `classified as <cause> by rule <name>`.
  - A session waiting for approval of a git action and a dirty working tree are `environment`. A spec/test conflict and a build left open for review are `decision`.
  - A stated cause always wins (`cause_source: given`). No rule ever yields `platform`. An unmatched reason stays `unknown` (`cause_source: none`).
  - The stop gate giving up and headless `no progress` record `environment`.
  - `cplat platform runs report` and the weekly retro show `Unclassified escalations: <n> of <m> (<p>%)` and the reasons still unknown, so the rules can be extended. Older records are classified when read, never rewritten.
- **One issue per failure:** the body has a `Signature:` line. A repeat adds a +1 comment (occurrence number, date, platform version, shape, run id) to the oldest open issue. After the issue was closed, a repeat files a new issue that says `Seen again after #<n> was closed`, unless the closed one is labelled `wontfix`: then nothing is filed and the run record notes `suppressed by #<n>`.
- **Redaction:** tokens, passwords, e-mail addresses and home paths are removed, and your repo, spec and branch are replaced by `<repo>`, `<spec>` and `<branch>`. The issue names the run id but never links the private run store.
- **Cap:** at most 10 new issues per 24 h per machine. +1 comments are not capped.
- **Offline:** filing can fail (`gh` missing or not logged in, no network) or the cap can be reached. The escalation still completes with the same exit status and prints `not filed: <reason>`. The filing is retried at the next `cplat platform runs flush`.
- **Off switch:** `CPLAT_AUTO_ISSUES=off` sends nothing and prints the draft instead. `CPLAT_FEEDBACK_REPO=<owner/name>` files in another repo. Run `cplat issue triage setup-labels` once so the `auto-filed` label exists.

## Smoke in dev

The deploy step needs the system's kube context to check Argo, run smoke and read the image digest. Pass `--context`, or set it once: `export CPLAT_KUBE_CONTEXT=<context>` or `kube_context: <context>` in `.platform-settings.yml` or `~/.config/sdlc-foundry/settings.yml`. Without one, smoke is reported as not run.

After dev is healthy, `cplat component ship deploy` checks the spec in dev ([ADR-040](adr/040-smoke-tests-against-a-deployed-environment.md)).

- **The marker:** end a criterion line with `(smoke)` when its behaviour is observable through the service's public URL. The tester writes a smoke-tagged test for it (`cplat spec trace` reports `smoke: no smoke-tagged test` until there is one).
- **The guard marker:** `(guard)` (alone or beside `(smoke)`) marks a criterion that keeps existing behaviour: the build's red check expects its tests to pass (`passes (guard: <AC>)`) and sends back one that fails. An unmarked criterion whose test passes escalates with a reason that names this fix.
- **A missing dependency in the red phase:** a red test that errors on a missing package, fixture or executable is not the tester's. `cplat component build deps` adds one dependency-files-only task and the red check runs again. If anything is still missing, the build escalates with cause `environment`.
- **The recipe:** every deployable template has `devbox run smoke`. It runs only the smoke-tagged tests against `SMOKE_BASE_URL` (exit 2 without it) and prints `PASS|FAIL|SKIP  <path>::<name>` lines, then `smoke: <p> passed, <f> failed, <s> skipped` (or `0 smoke tests`). Web repos use standard Playwright tests in `e2e/` tagged `@smoke`.
- **Retry and limit:** a red run is repeated once after 30 s; a pass on retry is reported as `passed on retry`. A run is killed after 600 s and counts as red.
- **Red:** deploy escalates with cause `code` (`smoke red in dev: <n> failing (<spec>)`) and prints the failing tests and the last 60 output lines (secrets redacted). It files one `smoke-failure` issue in the service repo; one issue per failing set, a repeat adds a +1 comment. Dev is not rolled back. `/component:ship <spec>` resumes with smoke only.
- **Not run:** no `--context`, a service not exposed in dev, an unreachable URL, a repo without the recipe or without a system repo link. Deploy finishes `done`, never reports "passed", and lists the unchecked `(smoke)` criteria.
- **The record:** the run record has a `smoke` section (outcome, counts, duration, retry, per-criterion result, failing tests, filed issue).
- **By hand:** `cplat instance verify [dev] [--base-url URL] [--spec SPEC] [--json]` in a service repo (exit 0 passed, 1 red, 3 not run); it files no issue.
- **The dev URL** comes from the linked system repo: the service must have `expose:` and a `hosts.dev` template in `system.yaml`. An optional `urls.dev` in `system.yaml` overrides it (`{host}` is the host from `hosts`). For `*.localhost` hosts the port is `LOCAL_HTTP_PORT` when it is a number, else the port the k3d [cluster](GLOSSARY.md#cluster)'s Gateway listens on (cluster `LOCAL_CLUSTER`, a configured `k3d-<name>` context, else `<system>-local`), else 8088.

## Deploy gate

A deploy counts only after every step below. Each step is enforced by `code` (a test pins it) or by an `agent` (a rule in a prompt, no test).

| step | enforced by | check | test |
|---|---|---|---|
| pin confirmed | code | the pin PR for the merge commit is merged and its pin-dev run is not red | `test_deploy_fails_at_once_on_a_red_pin_dev_run` |
| Argo healthy | code | Argo CD runs the pinned build and reports Synced/Healthy | `test_argo_old_image_is_waiting_not_healthy` |
| smoke | code | the spec's smoke tests pass in dev and the record names the image digest the cluster runs | `test_deploy_runs_every_smoke_test_against_the_published_dev_url_ac_091_6`, `test_the_smoke_record_holds_the_digest_dev_runs_ac_105_1` |
| retry | code | an application failure is retried once, an environment failure up to three times in total, 30 s apart | `test_an_application_failure_keeps_the_single_retry_ac_105_5`, `test_an_environment_failure_is_tried_three_times_30_seconds_apart_ac_105_5` |
| escalation | code | a red smoke escalates: cause `code` with an issue, cause `environment` without one | `test_an_application_failure_still_escalates_with_cause_code_ac_105_5`, `test_a_persistent_environment_failure_escalates_without_an_issue_ac_105_5` |
| digest match | code | staging is pinned only while the registry digest of the tag equals the smoked digest | `test_a_changed_digest_pins_nothing_and_says_so_ac_105_2` |
| promotion | code | a smoke that was not run is reported `NOT VERIFIED` and promotes nothing | `test_a_not_run_smoke_reports_not_verified_and_promotes_nothing_ac_105_6`, `test_a_dev_smoke_that_was_not_run_promotes_nothing_ac_093_3` |

A spec that is `building` or `done` and lists `environments:` without staging skips the staging pin with `not promoted: environment limit <spec_id> allows <envs>`; the step is not red, and the person widens the spec to lift it.

A replay of `cplat component ship deploy` skips the dev smoke only when the record holds a pass for the digest dev runs now (`test_a_replay_with_the_same_digest_does_not_smoke_dev_again_ac_105_7`). `cplat instance promote … --to prod` prints the checked digest and flags `digest differs from what staging runs`.

### Prod runs what staging tested

The command `cplat instance promote <component> --to prod` compares the registry digest of the `sha-<40>` image staging runs with the release `X.Y.Z` image before it writes anything, for all services first.

- **Equal digests:** the promotion goes on. The evidence and the PR body say `image digest: <digest> (same in staging and prod)`.
- **A mismatch** refuses with "prod would not run what staging tested", both tags and both digests, and the fix. Either re-publish the release from the tested image (the release job re-tags the `sha-<40>` image instead of rebuilding it), or promote the release whose image is the staging one.
- **A missing tag,** a failed lookup (`gh auth refresh -s read:packages`) and a staging tag that is not a `sha-<40>` build refuse too.

- `--dry-run` prints `staging: <tag> <digest>`, `prod: <tag> <digest>` and `match` or `mismatch` per service (`data.digests` with `--json`). A mismatch exits 1.
- `--accept-digest-mismatch "<reason>"` accepts a mismatch only, and records it in the output and the PR body. The reason is a sentence of 3 or more words ending in `.`, `!` or `?`.
- `--no-verify` skips the check and prints `image identity not verified (--no-verify)`.

## Unit sessions and the run allowlist

The command `cplat headless` runs a ship or build as a series of short sessions, one **unit** each, instead of one long session ([ADR-075](adr/075-an-unattended-ship-runs-one-session-per-unit-saved-at-checkpoints.md)). The units are:

- `plan`;
- `red-tests`;
- `task:<id>`, one per plan task, or `batch:<id>,<id>`;
- `verification`;
- `land`.

A batch holds up to `--parallel N` tasks (default 3) of one level that are `parallel_safe` with disjoint files. The session runs their coders at once and merges them in order, as build Phase 2 does. `--parallel 1` keeps one task per session.

A plan of at most 2 tasks, or a chain of tasks (each depends on the one before) none of which is `parallel_safe`, is one unit `task:<id>,<id>`, whatever `--parallel` says. Its session builds the tasks in order and marks each done in a commit, so a later session of the unit starts at the first open task. This saves a session start and a briefing per task.

A session gets `--unit <unit>`, follows only that unit (`plugins/component/references/unit-mode.md`) and stops at its checkpoint, a commit recorded in the run's units file. The next session starts the next unit, so one hard task no longer uses up the context, the stops and the budget of everything after it.

Every unattended session starts lean. It has no MCP server and only the plugins the repo's shape and the command use. It has only the built-in tools such a session and its subagents call: `Bash`, `Read`, `Edit`, `Write`, `Agent`, `SendMessage`. The `plan` unit and a session that runs a whole command also keep `Glob`, `Grep`, `WebSearch` and `WebFetch` for the architect, which has no `Bash` to search with.

The tool list also bounds the subagents: a call to a tool left out is denied, even when the agent names it. A unit session's first model call went from 33 k to 21 k tokens of context. Every later call reads that context again. Set `CPLAT_HEADLESS_LEAN=0` to keep the defaults.

A unit session starts from its **briefing**. The command `cplat component ship start <spec> --unit <unit>` prints it (a build unit uses `cplat component ship unit --brief`; without `--brief` that command prints only where the run stands, so the briefing reaches a session once). It shows where the run stands and the unit's own instructions, cut at print time from the build instructions and `unit-mode.md` by heading ([ADR-128](adr/128-unit-briefings-are-cut-from-the-build-instructions.md)). When the briefing cannot be cut (a file is unreadable or a mapped section is missing) the command says why and the session falls back to reading `unit-mode.md` and the build instructions in full. Interactive runs always read the full instructions.

In a unit session the Stop hook also runs when `CPLAT_UNIT` is set, not only when `cplat-ship.json` exists. It holds the session until the unit has its checkpoint, once per `HEAD`. A stop without a new commit since the last hold is let through, and the supervisor counts it as a stall. Two sessions in a row on the same unit without a new commit **escalate the run** as `no progress: unit <unit> after 2 sessions without a commit`. A session that moves `HEAD` resets the count.

Before the first session, `cplat headless` and `cplat system ship repo start` run a preflight and print `preflight failed: <category>: <detail>` on a failure. The run is then escalated with cause `environment` and no session, branch, commit or PR is started. In a system ship only that repo is escalated.

The preflight first checks the run's refused rules against two sets of commands. One set is what the run needs, such as `git push origin feature/x`, `gh pr create` and a `gh api` read of a pull request. The other is what it must never run: a push to the default branch, a force push, a merge.

- A refused rule that blocks a needed command prints `preflight failed: deny-rules: <rule> refuses "<command>", which the run needs; use: <corrected rule>`.
- A command that no rule refuses prints `preflight failed: deny-rules: no rule refuses "<command>"; add: <rule>`.

The run stops before any session, so a rule that is too wide no longer shows only after two sessions without a commit. A `gh api` read of a pull request's `mergeable` or `mergeStateStatus` is not refused; the merge calls still are.

| Category | What to do |
|---|---|
| `no-repo-allowlist` | `.claude/settings.json` is missing: run `/platform:update` or `cplat adopt` |
| `blocked-by-settings` | a `deny` or `ask` rule matches a git or gh command the run needs: remove or narrow the rule, or run the command attended |
| `git-identity` | set `git config --global user.name` and `user.email` (needed for `commit -s`) |
| `gh-auth` | `gh auth login --hostname <host>`; the login is tried three times over 45 s, so a login that fails for a moment passes, and on macOS a locked login keychain is a possible cause: unlock it |
| `no-push-access` | ask for write access to the repository |
| `untrusted-folder` | the folder is not trusted and its committed settings set `env`, `permissions.additionalDirectories` or a plugin that is neither installed nor passed with `--plugin-dir`: open `claude` in the folder once and accept the trust dialog |
| `subagent-tools` | an agent of the run is refused its shell or a command it needs (a deny or ask rule, a missing allow rule, a definition without `Bash`): remove or narrow the named rule, add the allow rule it prints, or add `Bash` to the agent's `tools` |
| `agent-worktree` | an agent worktree cannot be created, or lands outside the folders the session may work in: run `git worktree prune`, and make `.claude/worktrees` a plain folder inside the repo |
| `model-unreachable` | a model the run uses is excluded by `availableModels` or `deniedModels`, or cannot be called with this machine's login: change the setting, run `claude /login`, or set a model the account may use |

The checks run in this order: the existing ones, then the trust of each folder, the commands the agents run, the agent definitions, the agent worktree, and the models' settings. A model check call happens only when every other check passed. That call is not counted in the budget. It is cached for an hour per model and account, and its tokens are listed under `preflight` in the run's log. The tool `cplat` never accepts a trust dialog itself: you do that once in `claude`.

The sessions get a **run allowlist** ([ADR-076](adr/076-an-unattended-run-gets-its-permissions-per-session-from-a-checked-run-allowlist.md)): the feature branch (switch, create), `commit -s`, `push` of that branch without force and `gh pr create`. It applies to this run's sessions only and no settings file is changed; `cplat headless` prints it at the start. Force pushes, pushes to the default branch and merges outside `cplat component ship land` stay refused.

### A system ship answers or holds an escalated repo

The command `cplat system ship next --json` returns the action `answer` for an escalated repo, even while other repos still run. It carries the repo id, the cause, the reason and the questions with their suggested answers. `next --wait` returns it at the first poll. The system ship then decides per repo:

- **Answer:** an escalation with cause `decision` that has a suggested answer is resumed with it: `cplat system ship repo resume <repo> --answer '<text>'` restarts that repo's ship in its own session with the answer. The resume is recorded in the run, the repo shows `running` and the next `next` is `wait`.
- **Hold:** every other escalation (cause `code`, `environment`, `platform`, `unknown`, or a decision without a suggested answer) is held with `cplat system ship repo hold <repo>`. The repo stays escalated and `next` stops returning `answer` for it. Running repos finish and nothing that depends on the held repo starts. Once nothing runs or can start, `next` returns `escalate` and the run ends escalated with the repo table.

### Merging two tasks when the checks need both

When a build task's checks fail only because a later task that depends on it has not landed yet, the session runs `cplat plan merge <task> <later task> --reason '<why>'` and goes on without escalating. The later task keeps its id and takes the union of the files, criteria and dependencies, tasks that depended on either are rewritten, and the spec hash stays the same. The PR body names both tasks. The architect plans such a pair as one task from the start.

### The release reuses the CI run

The command `/component:release` runs `cplat component release gates --commit <sha>` first. A `ci` run of `main` on that commit counts when all of these hold:

- its latest attempt passed;
- every gate passed, including the image build and scan when the repo has a Dockerfile;
- it finished at most 7 days ago.

Then the command prints `gates: reused CI run <url> on <short sha>` and runs no gate locally. Otherwise it prints `gates: run locally (<reason>)` and the gates run as before. A run still in progress is waited for. For this, [component](GLOSSARY.md#component) CI in the service and web templates builds the image next to the gates and tags it only after every gate passed. Repos get that through `/platform:update`.

The tag's own CI run doesn't run the gates again. Its `main-ci` job checks that main's ci run on the tagged commit passed (`quality`, `test` and `security` included). Only then does the release job run: `release-image` re-tags the tested image, and a library's `publish` uploads the package. A tag on a commit that main never built and passed publishes nothing.

A pull request that changes only `docs/**` and `CHANGELOG.md`, such as a spec, plan or a library's CHANGELOG follow-up, runs only `pr-title`, `spec-check` and the secrets scan. Its other code jobs report skipped, which counts as passed for required checks and for `cplat pr wait` ([ADR-152](adr/151-docs-only-prs-and-tags-run-no-code-gates.md)).

## Budgets and repeated failures

Every unattended run tree shares one budget ([ADR-043](adr/043-one-budget-per-run-tree.md)): wall-clock minutes, agent invocations (sessions and subagents), CI reruns and estimated cost. The outermost run owns it (`cplat headless`, `/system:ship`, or a ship or build started by hand); every ship, build and CI wait below it counts against the same budget.

| Limit | Per ship | Counted by |
|---|---|---|
| `minutes` | 180 | wall clock from the root's start, carried across resumes |
| `invocations` | 60 | each headless session, and each subagent (the shared plugin's `PreToolUse` hook runs `cplat budget gate --invocation`) |
| `reruns` | 6 | each CI rerun of `cplat component ship land` and `cplat pr wait` |
| `cost` | $15 | estimated from the local transcripts; `unknown` when a price is missing, then only the other three apply |

A root that covers several ships multiplies the defaults: `cplat headless "/component:ship 102 103"` gets twice the limits, a system ship one set per repo in its plan. Change a limit with `--budget minutes=240` (repeatable, `off` turns one off) on `cplat headless`, `cplat component ship start`, `cplat system ship start` or `cplat platform runs begin`, or set `budget:` in `.platform-settings.yml` or `~/.config/sdlc-foundry/settings.yml`. `cplat budget show` prints the limits and what is used.

Limits are checked at safe points (before a session, a subagent or a CI rerun, at the end of a phase, before a system ship starts a repo). A run that hits one starts nothing new, escalates with cause `decision` and reason `budget exhausted: <limit>`, and stays resumable: run it again with a higher limit, and the usage continues from where it stopped. Running work is never killed, and no gate is skipped or counted as passed (`not run`).

A stage that fails twice in a row with the same error (timestamps, paths, ids, line numbers and durations removed) and no fewer failing checks stops with `no progress: <stage>`.

Every escalation leaves a recovery snapshot in `<git dir>/cplat-recovery.json`. It holds the stage, a redacted excerpt, changed files, criteria and earlier attempts, and is never uploaded. The command `cplat budget resume` shows which stages are still verified for the current HEAD, so a resumed run starts at the failing one. Run state (`cplat-ship.json`, the recovery snapshot) lives in the worktree's own git dir, so a run in one worktree never blocks or attaches to another checkout's session ([ADR-051](adr/051-run-state-is-per-worktree.md)).

### Scaled budgets and the verification grace

Once the plan exists, the default limits follow its size ([ADR-077](adr/077-budgets-scale-with-the-plan-and-verification-gets-one-grace.md)). For T tasks and C active criteria: cost `max(15, 10 + 1.5·T + 0.5·C)` USD, minutes `max(180, 60 + 15·T + 5·C)`, invocations `max(60, 20 + 5·T + C)`, reruns 6. A plan with 8 tasks and 14 criteria gets $29, 250 minutes and 74 invocations. A `budget:` setting replaces the floor and an option replaces the limit. A run covering several specs gets the sum of each spec's defaults (a part per spec), raised at the plan checkpoint and never lowered. This replaces the multiplication in the table above for runs with a plan.

When a limit is used up and every task is done, only verification is left. It then starts within a **grace** of 20 % of each limit (at least $3, 30 minutes and 10 invocations), once per run. If that is used up too, the run escalates with `budget exhausted: <limit> (grace used)`. The grace never skips a check. An incomplete transcript read counts as an `unknown` cost, not a partial sum, and subagent costs are read from cached transcripts.

## Change-aware validation in fix rounds

Inside a build or ship, fix rounds run only what the change can affect ([ADR-044](adr/044-change-aware-validation-in-the-inner-loop.md)): `cplat validate run` plans every check of `devbox run ci` as `run`, `reused` or `skipped` and names the rule that decided it. The rules are:

- A change to dependencies, the Dockerfile, CI, secrets or auth, a spec or an acceptance test runs the full suite and the security scan.
- So does a change that is specific to the shape: the [API](GLOSSARY.md#api) contract or migrations of a service, a system repo's manifests, a web repo's routes or build config.
- A change that touches only documentation runs lint and the secret scan.
- A mapped change runs the tests of its criteria and its component's unit tests.
- Anything the rules cannot place runs everything.

A passed check is reused only when its inputs are byte-for-byte unchanged, and only on this machine.

The final gate is never selective. Before a PR is marked ready or landed, `devbox run ci` runs in full, and the PR's CI is unchanged.

- A check that the loop skipped or reused and the final gate then finds red is counted as a `miss` for its rule. `cplat platform runs report` shows the counts and misses per rule.
- The same holds for the red checks of the PR's CI (`cplat component ship land` records them).
- `--full` (also as an argument of `/component:build` and `/component:ship`), `validation: full` in `.platform-settings.yml` or `CPLAT_VALIDATION=full` turn selection off.
- Every spec file under `docs/specs/` counts as a spec change, never as documentation.
- Checks that never started because an earlier one was red are reported as `not started`.
- Java, Go and system repos have no test selector yet and always run everything.

## Failure summaries

A failing check reaches an agent as a compact summary made by fixed rules, not as a raw log tail. These print it: `cplat quiet`, `cplat validate run`, the pre-push `devbox run ci` and the red CI checks of `cplat component ship land` and `cplat pr wait`. The summary has the check's format and the failing tests or files with line and message. Repeated entries count once, and secrets are redacted.

A format the parsers do not know is printed as `format: unknown` with the last 40 lines. The full log stays on disk next to a `<log>.summary.json` sidecar. The agents are told to read the summary first and to open the full log only when the summary is not enough. The budget's no-progress signature and recovery snapshot use the summary ([ADR-071](adr/071-a-failing-check-reaches-an-agent-as-a-rule-made-summary.md)).

To get the earlier output back, run `cplat quiet --raw <script>` or set `failure_summary: off` in `.platform-settings.yml`. `cplat platform runs benchmark fix-rounds` compares a build with summaries on and off.

## Live usage in Grafana (optional)

`cplat headless` and `cplat platform runs benchmark` can turn on Claude Code's own OpenTelemetry export for the sessions they start, so tokens and estimated cost show up live, per run, model and day. The run store stays the system of record: phases, roles and the figures in `cplat platform runs report` always come from the transcripts.

- **Explicit endpoint:** `export CPLAT_OTLP_ENDPOINT=http://localhost:4318`, or `telemetry: {endpoint: …}` in `.platform-settings.yml` or `~/.config/sdlc-foundry/settings.yml`. It must be local (`localhost`, `127.x`, `::1`, `*.localhost`, a cluster `*.svc` name). A remote backend needs `telemetry: {allow_remote: true}` (or `CPLAT_OTLP_ALLOW_REMOTE=1`); without it the endpoint is refused with one line.
- **The observability setting:** when the system repo has `observability: {ui: lgtm}` and a kube context is set (`telemetry: {context: k3d-<app>-local}` or `CPLAT_KUBE_CONTEXT`), cplat port-forwards to the local Grafana stack for the session. The context is never guessed. Grafana gets a **Claude Code usage** dashboard: tokens and cost per run, per model, per day, and the coordinator's share.
- Nothing configured means telemetry stays off, with no output and no delay. An unreachable backend shows one warning and never changes the run's result.
- cplat forces every content switch off (`OTEL_LOG_USER_PROMPTS`, `OTEL_LOG_TOOL_DETAILS`, `OTEL_LOG_TOOL_CONTENT`, `OTEL_LOG_ASSISTANT_RESPONSES`, `OTEL_LOG_RAW_API_BODIES`), even if your shell sets them. Only metrics are exported (no events, logs or traces): counts, model, cost, the attributes `cplat.run_id`, `cplat.kind`, `cplat.repo` and `cplat.platform_version`, and the attributes Claude Code always attaches without a switch (`user.id`, `user.email`, `organization.id`, `terminal.type`). Every attribute that has a switch (session id, account UUID, version, entrypoint, repository) is turned off, and your own `OTEL_*` variables (endpoints, headers, exporters) do not reach the session. Because the always-attached identity leaves the machine, the endpoint must be local unless `allow_remote` is set.
- After a run with telemetry, the record gets `usage.otel`: the OTel totals queried by run id and their difference from the transcript totals per token type. Use it to check the transcript counting.

## Watching runs live (optional)

To see running sessions, their status and a way to step in while a run works, you can use [dot-agent-deck](agent-deck.md) next to the platform. It is optional and only shows activity: outcomes, costs and gates still come from the run store, CI and the ship gates.

## The dispatcher

To stop starting each run yourself, let `cplat dispatch` do it. A repo opts in with `.platform/dispatch.yml`: slots, a daily token budget and the sources `issues` and `specs`. The dispatcher then:

- starts `/component:fix` for each triaged issue and `/component:ship` for each approved spec, one per slot;
- lands the fix PRs on green checks;
- escalates what needs you (`needs-decision`, the console Inbox and your notifications).

Start with `cplat dispatch plan`, then one slot for fixes, then specs and more slots. Parallel merges are safe because every merge holds a per-repo lock and re-checks a branch that fell behind `main`. See the [dispatcher guide](dispatch.md).

## What a land settles by itself

`cplat component ship land` and `cplat pr wait --merge` settle the small problems that have an obvious answer and stop only for a decision that is yours ([ADR-092](adr/092-a-land-settles-what-has-an-obvious-answer.md)):

- **Merged is merged.** When GitHub accepted the merge, a failed local step after it prints one `WARNING:` line naming the step and the git error. Such steps are switching to or updating `main` and deleting the branch. The command exits 0 with the merge recorded. With `main` checked out in another worktree nothing tries to switch to it. The "merge conflicts" message appears only when GitHub reports the PR as conflicting with its base.
- **The head guard.** The merge is made only if the PR head is still the commit whose checks were judged; a commit pushed in between means no merge and a wait for the checks of the new head.
- **Local commits go first.** Commits of the feature branch that the PR's head lacks are pushed the way `cplat component ship pr` does (local checks, no force), and only the checks of the pushed commit count. A refused push stops with `local commits not pushed` and the command to run.
- **Generated-file conflicts.** A conflict only in the backlog index (`docs/backlog.md`, written by `cplat spec index`) is settled by merging `main`, regenerating the file, committing with sign-off and pushing; the land then waits for the new checks. This happens at most 3 times per land.
- **Stated modes.** Every merge into `main` takes one land path ([ADR-100](adr/100-every-merge-into-main-takes-one-land-path-with-a-stated-mode.md)). A release never catches up: when `main` moved it pushes and merges nothing and stops with `main moved: start the release again` (close the release PR, delete the release branch, run `cplat platform release`). The other commands update a branch that fell behind and wait for the required checks of the new head (and the checks that passed before) before they merge.
- **A refused merge is waited for.** When GitHub refuses the merge because a required check is pending or the head moved, the land goes back to waiting for the checks of the current head. It does so at most 3 times inside the merge lock, then stops with `merge refused 3 times: <reason>`.
- **A ship's land sends a hand-written conflict back to the build.** `cplat component ship land` exits 3 with `back to build:`; the build re-plans the tasks that touch the paths on top of `main`, rebuilds, verifies and lands again. One land re-plan per run, then it stops with cause `decision` ([ADR-166](adr/166-land-conflict-goes-back-to-build.md)). `cplat pr wait --merge` outside a ship is unchanged.
- **Everything else is a person's decision.** A conflict in any other file, a rebase or a force-push stops the run with "rebase is a human decision", and the merge attempt that stopped is aborted so the branch holds no half-merged state.

## What a run no longer asks

A run settles these itself instead of stopping for you:

- **[Instance](GLOSSARY.md#instance) settings.** Settings from the system plan (the gitops entry operations replicas, CPU and memory, host and env, in order `before-merge`) are applied as planned.
- **Removing tracked files.** `git rm` is on the allowlist; a forced removal is still refused, and a removed frozen test is still flagged by `cplat spec test-diff`.
- **Type-only test changes.** A change to a test's types alone is recorded with `--tighten` and does not wait for you.
- **A defective frozen test.** When every test, criterion id and assertion is kept (or an answer from the shipping session names the file), the run records it with `cplat spec test-diff --defer` as a deferred approval. The PR lists it under "Deferred test approvals" and does not wait for it; you settle it later with `cplat spec deferred confirm` or `revert`.
- **One test review.** The acceptance tests are reviewed once, before they freeze ([ADR-101](adr/101-acceptance-tests-are-reviewed-once-before-they-freeze.md)).
- **Smoke-test findings.** The tester fixes them in the build.

## Safety on the free plan

`main` cannot be protected on GitHub Free for private repos, so a human with write access can still push to it. Unattended runs cannot: the allowlist refuses `git push origin main`. Every automated merge (feature PRs through `cplat component ship land`, pin PRs through `pin-dev`) happens only after its checks passed. A merge happens without a human review of the PR. The approved spec, the acceptance tests written before the code, and the reviewer's `verification.md` (required for `done`) are the review. Use `/component:ship <NNN> --no-merge` to read the PR yourself first.

## A waiting session stops

A session that waits for a `cplat` command (`cplat pr wait`, `cplat component ship land`, ...) may stop. The Stop hook lets it through with one line (`ship <spec>: waiting for <command> in phase <phase>`) and does not count the stop. So a wait no longer makes the session answer the hook again and again with model calls ([ADR-115](adr/115-a-waiting-session-stops-and-its-wait-outlives-it.md), replacing the block of ADR-093).

Under `cplat headless` such a wait runs detached from the session. The command `cplat headless` starts no next session while it runs, polling local files and making no model call. The next session learns the result at its start (`wait <command> ended: exit <code>`). After 120 minutes it stops the wait and escalates with cause `environment`. An interactive Claude Code session keeps its background task and wakes when it ends.

**The loop guard.** `cplat headless` reads the session's transcript. A session is stopped when it makes `calls` model calls within `minutes` minutes with no tool call, no new commit, no phase change and no unit progress. The run then escalates with cause `platform` and the reason `looping: <n> model calls in <m> min without progress in phase <phase>; last message: ...`. Set it with `--loop-guard <calls>/<minutes>` (calls 3 to 100, minutes 1 to 60; default `10/5`); under the dispatcher it comes from `guard.loop_calls` and `guard.loop_minutes` in [`.platform/dispatch.yml`](dispatch.md#the-policy-file-platformdispatchyml). A bad value is refused before anything starts.

## Several runs and the usage limit

Several `cplat headless` runs in one repo, in worktrees or clones, and the usage limit of your account no longer stop each other.

**Slots.** A run needs a slot before it starts a session. The repo allows `slots` runs at once (`slots` in `.platform/dispatch.yml`, else 1; `cplat dispatch slots N` overrides it). Every worktree and clone of the repo on the machine counts, and the dispatcher's units take slots from the same pool. When all slots are held, the run starts no session and prints `waiting for a slot: held by <command> (pid <pid>, since <time>, <checkout>)`. It starts within 60 seconds after a holder ends, and waiting costs no budget. With `--no-wait` it exits 1 with `slot busy: held by <command> …` instead. `--dry-run` takes no slot. A slot whose holder no longer runs is freed with `freed a stale slot of <command> (pid <pid> gone)`; nothing to do.

**The usage limit.** A session that ends within 60 seconds with no output, or with the usage-limit message without a reset time, pauses the run for 5, 10, 20, 40, then 60 minutes between tries and prints `paused: usage limit, next try at <local time>`. With a given reset time the line is `paused: usage limit, resumes at <time>`, one minute after the reset. A pause counts neither as a stall, an invocation nor budget minutes.

Once the pauses of one run would exceed 360 minutes in total, or a given reset time lies beyond that, the run starts no further session. It exits 1 with `environment pause: usage limit resets at <time or "unknown">` and is recorded as escalated with cause `environment`. Nothing is wrong with the work: run the same command again after the limit resets and it continues.

**Renumbering in a land.** When another PR took the same ADR or rule number, the land renumbers yours and prints `renumbered ADR-<old> to ADR-<n> (<k> references)` or `renumbered R<old> to R<new> in <path> (<k> references)`. A conflict in any other part of the ADR index or the rule register stays a human decision.
