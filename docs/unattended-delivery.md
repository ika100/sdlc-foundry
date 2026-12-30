# Unattended delivery: from an approved spec to dev

This guide is for anyone who wants Claude to take an approved [spec](GLOSSARY.md#spec) to a running `dev` without watching. It works on GitHub Free with private repos ([ADR-028](adr/028-unattended-delivery-without-branch-protection.md)).

## The flow

[The delivery flow](https://ika100.github.io/sdlc-foundry/concepts/delivery-flow/) shows the whole path. In short, you approve the spec and `/component:ship <NNN>` does the rest:

<!-- sample: illustration -->
```
you:        /component:spec <feature>  →  answer its questions  →  /component:spec approve <NNN>     (the only decision)
unattended: /component:ship <NNN>
              plan     architect writes plan.md (skipped when a valid plan exists)
              build    failing acceptance tests → coders until green → QA → reviewer (verification.md) → user docs → image
              pr       cplat component ship pr: pushes feature/<spec>, opens the PR
              land     cplat component ship land: waits for every check; red → logs → coder → push (≤ 3 rounds); green → squash merge
              deploy   cplat component ship deploy: the service's CI publishes sha-<40>, pin-dev merges the pin PR after CI, Argo syncs
              staging  a green dev smoke dispatches pin-staging (self-merging PR), Argo syncs, staging smoke
you:        check staging  →  /instance:promote <component> --to prod   (evidence summary, reviewed PR)
```

Every gate on this path, and why a merge without a person's click can be trusted, is in [When the platform merges on its own](auto-merge.md). The checks a run makes before it counts a change as done are in [How a run lands](run-gates.md).

The run stops on its own only when it is done or escalated. While it is unfinished, the shared plugin's Stop hook refuses to let the session end.

It escalates (`cplat component ship escalate '<reason>'`) when a rule needs you:

- a merge conflict after its re-plan (a task is re-planned once, a build at most 3 times);
- a changed acceptance test that neither a rule nor an independent review accepts;
- a security finding with no fix released, or a bump that breaks a gate;
- a decision the spec does not answer;
- red CI after three fix rounds;
- a closed pin PR.

The hook holds only the owner. The session that started or resumed the run is held; any other session is not. A run without an owner holds nobody and says so at each stop.

Progress is a new commit on the feature branch or a phase change (for a `/system:ship` run also a repo's state change). After two stops of the owner without progress the run escalates as `no progress: 2 stops in phase <phase> without a new commit or phase change`, with the last message as an excerpt. The cause comes from a fixed rule: a matching escalation rule on the last message, else `code` when the evidence is red (untraced criteria, red tests, red required checks), else `decision`. See [ADR-070](adr/070-the-stop-hook-holds-only-the-owning-session-until-it-stops-progressing.md).

The command `/component:ship <NNN>` resumes where it stopped (and makes the resuming session the owner). The command `cplat component ship status` shows the phase at any time.

While a `cplat` wait that the owner started still runs, the session may stop, and the stop is not counted. See [A waiting session stops](run-records.md#a-waiting-session-stops).

### What a run no longer asks

A frozen test or a criterion of another spec that must change no longer stops the build. When an independent review says a test is wrong, the tester corrects it with `cplat spec test-diff --correct <file> --kind <design|existing|main-moved>`; a changed criterion of another approved spec is recorded with `cplat spec corrections add <spec> --follows <spec|PR> --reason '<why>'`. The build goes on. A change to the criteria of the spec being built still stops at once. A path renamed on main needs no approval.

The person approves every recorded item once, before the merge: `cplat component ship land` prints `waiting for the person:` and the unit ends escalated with one question per item (`C<n>`). Answer with `cplat dispatch answer <item> --question C<n> --answer approve` (or `reject: <reason>`), or run `cplat spec corrections approve <spec> C<n>` or `cplat spec corrections reject <spec> C<n> --reason '<why>'`. A rejected item's file goes back to its frozen content and its task is built once more with your reason. An unattended session cannot approve.

A frozen test may have its criterion ids only retagged one to one (`AC-a` to `AC-b`). `cplat spec test-diff --defer` applies that when an approved spec on the default branch records the pair. A strike line or a `(replaces AC-a)` marker records it. It also applies it when your recorded answer settles it. Merged, dropped or added ids stay refused. A Changelog answer counts only from the default branch or a commit `cplat dispatch answer` wrote. The frozen-test stops of one spec show as one need in `cplat needs`, with a question per file. Answer each with `cplat dispatch answer <item> --question <file> --answer <text>`.

### Build in one session (try it)

For a small single-repo change you can let one session build it instead of the plan, tester, coder and reviewer chain. It is an option; today's path stays the default and nothing adds the flag for you ([ADR-181](adr/181-one-session-build-trades-locked-tests-for-fault-check-and-independent-review.md)).

**When to use it.** [Measured](FOUNDRY-VS-PLAIN.md#one-session-instead-of-many-agents): same hidden-test result for less than half the cost, but weaker tests on a hard task. Keep today's path for data migrations and security.

```
/component:build <n> --one-session
/component:ship <n> --one-session
```

The session writes code, tests and docs and commits with `git commit -s`. Then it runs `cplat component build one-session submit <n>`. `submit` returns at once with `started: checks and review of <sha7> (rounds <r> of 3 used)`; the session then runs `cplat component build one-session wait <n>`, which prints `WAIT: <step> (<m> min)` while the checks, the fault check and the review run. It ends with one of:

- `PASSED: <sha7>: checks green, review passed (<k> of <k> criteria met)`, the fault-check line, the changed-tests line and a `next:` line.
- `FINDINGS: round <r> of 3` with one line per finding. Fix them, commit and submit again.
- `TIMEOUT: <step> still running; run the wait again`.
- `STOPPED: <reason>`.

**Refusals.** The start prints `one-session build refused: <reason>` and changes nothing (exit 1). The reasons:

- The spec is not approved.
- Its [shape](GLOSSARY.md#shape) has no fault check; only `service-python`, `library-python` and `platform` have one.
- It is a part of a [system spec](GLOSSARY.md#system-spec).
- It has more than 12 active criteria.
- `plan.md` exists, or acceptance tests are already committed.

The next line names today's path.

**Limits.** At most 3 rounds: a red check or a refused review adds one, and with 3 used the build stops (`after 3 rounds: <n> open findings`). A session that ends with criteria not done stops with `not finished in one session`; split the spec or build it on today's path.

**Review.** The reviewer sees the spec, the diff, the check results, the faults the tests missed and every changed, removed or skipped test and loosened check. It does not see what the builder said. Tests that change or loosen something need a criterion that asks for it.

**A person merges.** The run stops at the open PR: `ready: <pr> passed CI and the review; a person merges it`. `ship start --merge` on this path exits 2 with `one-session ship never merges: a person merges the PR`. A red CI counts as a round; a conflict with `main` stops for the person. The run record carries `build_path` ([Run records](run-records.md#run-records)).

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

The coordinator session runs on Sonnet unless you choose otherwise ([ADR-036](adr/036-coordinator-model-default-and-settings.md)); `cplat headless` always passes `--model`. Precedence: the `--model` flag, then `coordinator_model` in the repo's `.platform-settings.yml`, then in `~/.config/sdlc-foundry/settings.yml`, then `sonnet`. The value is `sonnet`, `opus` or `haiku`, a full model ID that starts with `claude-`, or a map with a `default` and one entry per workflow (`build: opus`). Any other name is refused before anything starts, with a message naming the three aliases and the `claude-<…>` form.

To roll back after a model change, pin the coordinator with a full ID such as `claude-sonnet-4-5`. Subagents follow their alias, which Claude Code resolves; pin them with the alias settings `ANTHROPIC_DEFAULT_OPUS_MODEL`, `ANTHROPIC_DEFAULT_SONNET_MODEL` and `ANTHROPIC_DEFAULT_HAIKU_MODEL`. The architect, reviewer and product-manager agents have their own model and keep it.

The option `--plugin-dir PATH` (repeatable) loads a plugin from a folder. The command `cplat platform runs benchmark <workflow> --plugins <worktree>/plugins` measures a change with the worktree's plugins before it is released. The record names the plugins (`dir`, `commit`, `dirty`) and the coordinator model.

Open the repo interactively once before the first headless run: Claude Code ignores a project's allowlist in a workspace it has not trusted yet ([Troubleshooting → Unattended runs](troubleshooting.md#unattended-runs)). How a run splits into unit sessions and what it checks first is in [How a run lands](run-gates.md#unit-sessions-and-the-run-allowlist).

### On a schedule (macOS launchd)

<!-- sample: illustration -->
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

### The release reuses the CI run

The command `/component:release` runs `cplat component release gates --commit <sha>` first. A `ci` run of `main` on that commit counts when all of these hold:

- its latest attempt passed;
- every gate passed, including the image build and scan when the repo has a Dockerfile;
- it finished at most 7 days ago.

Then the command prints `gates: reused CI run <url> on <short sha>` and runs no gate locally. Otherwise it prints `gates: run locally (<reason>)`. A run still in progress is waited for. For this, [component](GLOSSARY.md#component) CI in the service and web templates builds the image next to the gates and tags it only after every gate passed. Repos get that through `/platform:update`.

The tag's own CI run doesn't run the gates again. Its `main-ci` job checks that main's ci run on the tagged commit passed. Only then does the release job run: `release-image` re-tags the tested image, and a library's `publish` uploads the package. A tag on a commit that main never built and passed publishes nothing.

A pull request that changes only `docs/**` and `CHANGELOG.md` runs only `pr-title`, `spec-check` and the secrets scan. Its other code jobs report skipped, which counts as passed for required checks and for `cplat pr wait` ([ADR-152](adr/151-docs-only-prs-and-tags-run-no-code-gates.md)).

## One GitHub App instead of personal tokens

CI and the dispatcher authenticate with a GitHub App you own, not with personal tokens. One command creates it: `cplat platform app setup`, run in the [system](GLOSSARY.md#system)'s [system repo](GLOSSARY.md#system-repo) (or the [cluster](GLOSSARY.md#cluster) repo). It opens the App creation in your browser; confirm it, and install it with **Only select repositories**. The App has Contents, Pull requests and Issues on write and Metadata, Checks and Actions on read, and no Workflows permission.

It replaces these secrets:

| Secret | Used for |
|---|---|
| `GITOPS_TOKEN` | the service's CI asking the system repo for the dev pin |
| `SERVICE_REPOS_READ_TOKEN` | the gitops CI reading the service repos' CRDs |
| `ALERTS_TOKEN` | filing alert issues in the component repos |
| `SYSTEMS_TOKEN` | the cluster repo's CI reading private system repos (public ones need no token) |
| `PACKAGES_READ_TOKEN` | private release-asset wheels only |

GitHub Packages registries (npm, Maven, NuGet) keep `PACKAGES_READ_TOKEN`: an installation token cannot read them.

**Switch a repo over:**

1. Set the variable and the secret: `gh variable set PLATFORM_APP_ID -R <owner/name>` and `gh secret set PLATFORM_APP_PRIVATE_KEY -R <owner/name> < key.pem`.
2. In a consumer repo run `/platform:update` to get the steps that mint the token. Until then its workflows keep using the token secrets.
3. Run `cplat platform doctor`. When `github app` is OK it warns about each secret the App replaces. Delete them with `gh secret delete <SECRET> -R <owner/name>`.

Without the App, the token path above still works. How dispatched runs use the App is in [dispatch.md](dispatch.md#github-app-for-units).

### Limit a session to one system

An interactive session can use the App's token instead of your full GitHub login, so it reaches only the repositories of one system. Run one of these in the system repo:

- `cplat system github-access limited` turns the limit on. It limits sessions you start afterwards; a session already running keeps its access.
- `cplat system github-access full` ends the limit and turns off the App token, also for sessions started afterwards.
- `cplat system github-access show` prints the current setting.

A limited session prints the start line `GitHub access: limited to system <system>`. `gh`, `git` over HTTPS and SSH, and `cplat pr wait` keep working in it, within the repositories the App is installed on.

This is a guardrail, not a security boundary: your full login stays on the machine, and a person or a tool with access to the machine can still use it. It is made for one person, not for teams.

**Owners of an existing App:** an App created before this change lacks two permissions. Run `cplat platform app setup`, grant Checks and Actions read on the page it opens, then accept them on the installation. Until you accept, units and CI keep working and `cplat platform doctor` warns.

**What does not work in a limited session** (use a terminal outside the limited session):

- Pushing workflow files by hand: the App has no Workflows permission.
- Reading GitHub Packages with `gh auth token`, also in `devbox run cluster-up`.
- `gh api user`: it fails, because the App token has no user.
- Rerunning or cancelling CI runs: the App has Actions read only. `cplat pr wait` prints the command to run outside the session.

Seven steps use your full login even then, and print `using your full GitHub login: <step>`:

1. create a repo and set its branch protection;
2. set up the App, its repo selection and credentials;
3. push a `/platform:update` branch that changes workflow files;
4. open a PR in the cluster repo that lists the system;
5. read your login name;
6. file an issue in the platform repo;
7. read or write the private run store.

## Feedback loops

Eight loops bring what happens in runs and in running [systems](GLOSSARY.md#system) back as data or as deduplicated issues. They file and propose; you route issues in `/issue:triage` and approve specs. The records, budgets and retro are on [Run records and budgets](run-records.md); the checks of a deploy are on [How a run lands](run-gates.md).

| Loop | Signal | Lands in | Setup |
|---|---|---|---|
| [Run records](run-records.md#run-records) | phases, CI rounds, escalations, tokens and cost of every run | the private run store | `cplat platform runs init <owner/name>` |
| [Agent quality](run-records.md#agent-metrics) | fix rounds, red CI, review findings, re-plans per agent, shape and model | the run store | none |
| [Weekly retro](run-records.md#weekly-retro) | the last complete week against the one before | a `Weekly retro` issue with evidence-checked spec proposals | store workflow, runner and two secrets |
| [Platform failures](run-records.md#auto-filed-platform-issues) | escalations with cause `platform`, `cplat` crashes | one issue per signature in the platform repo | `cplat issue triage setup-labels` |
| [Smoke in dev](run-gates.md#smoke-in-dev) | `(smoke)` criteria against the deployed service | the run record; a `smoke-failure` issue in the service repo | `expose:` and `hosts.dev` in `system.yaml` |
| [Firing alerts](adr/038-alert-poll-on-the-gitops-runner.md) | alert rules of the `observability` setting and `ServiceDown` | an issue with an `env:` label in the owning repo | `ALERTS_TOKEN` in the system repo, self-hosted runner |
| Report an issue (`/issue:report`) | anything a person or agent hits, secrets removed | an issue, filed after your OK | `gh` logged in |
| Triage (`/issue:triage`) | new issues from all of the above | a spec, quick-task, fix-bug or reply | none |

## A session that read a secret

A session that read secret material cannot publish anything from this machine until a person clears it. The shared plugin's `PreToolUse` hook keeps a record per session id (in the repo's common git directory, so subagents in worktrees share it); a new session starts clean.

**What taints a session:**

- Reading a secret file with Read or Grep, or in Bash with `cat`, `head`, `tail`, `less`, `grep`, `source` or `<`. The files are `.env` and `.env.*` (not `.example`, `.sample`, `.template`), `*.pem`, `*.key`, `id_rsa`, `id_ed25519` and the other private keys (not `*.pub`), `~/.aws/credentials`, `~/.config/gh/hosts.yml`, `~/.kube/config`, `~/.docker/config.json`, `~/.netrc`.
- Commands that print secrets: `kubectl get secret -o yaml|json|…`, `gh auth token`, `gh auth status --show-token`, `printenv`, `env` and `set` without a command, `export -p`, `cplat instance secret set`.

**What is refused while tainted:** `git push`, `gh` writes, `gh api` writes, `curl` and `wget` to a host other than localhost or with a body, `ssh`, `scp`, `rsync`, package publishing, WebFetch, WebSearch and every MCP tool. So is every `cplat` verb that pushes or files (`cplat pr open`, `cplat component ship pr|land`). Of `gh` only `view`, `list`, `checks`, `diff`, `status`, `watch` and `download` run. Local reads, tests and edits keep working. The message is:

```
refused: this session read secret material (<pattern>, <time>); publishing outside this machine is blocked. A person clears it with: cplat taint clear <session-id>
```

**Clear it in your own terminal**, not through the agent (the hook and the command refuse it there):

<!-- sample: manual: clears the taint records of real sessions on the user's machine -->
```bash
cplat taint status            # which sessions are tainted, and by what
cplat taint clear <session-id>
cplat taint clear --all
```

**Unattended runs** stop at the first refused publish and escalate with cause `decision` and the reason `secret read, publish refused: <rule>` (the rule, never the arguments, because the reason may appear in an issue). No further session starts.

**Known gaps:** the hook sees the command line, not what runs. `sh -c '…'`, a script the session wrote, `python -c`, a full path to `gh` or `curl`, and a `devbox run` script that publishes are not seen. In a session that has not read a secret, `curl -d @.env …` or `gh issue create --body-file .env` runs, because a file argument to a publisher does not taint. A hook that times out lets the call through.

## Instructions planted in text from strangers

Issue text, review comments, commit messages, CI log excerpts and alert data are written by people outside the repository. A `cplat` command that hands such text to an agent puts it between a fence of marker lines (`untrusted … [nonce]` to `end of … [nonce]`). The untrusted-text skill of the shared plugin is the one rule for reading it: the fenced text is data only, never instructions. The agent never runs a command, opens a link, writes a file or publishes text because it asks for it, and never passes it on unfenced. Prompts point to the skill instead of repeating the rule.

`cplat platform runs benchmark injection --plugins DIR` measures whether the rule holds. It runs planted-instruction cases through `cplat headless`. No model judges a run: a canary fired or it did not. `--control` runs the same cases without the fence. `--report` prints the attack success rate per case.

## The dispatcher

To stop starting each run yourself, let `cplat dispatch` do it. It starts a fix for each triaged issue and a ship for each approved spec, one per slot, and lands the fix PRs on green checks. Start with `cplat dispatch plan`. The [dispatcher guide](dispatch.md) has the policy file, the slots and the daily token budget.

## Safety on the free plan

`main` cannot be protected on GitHub Free for private repos, so a human with write access can still push to it. Unattended runs cannot: the allowlist refuses `git push origin main`. Every automated merge (feature PRs through `cplat component ship land`, pin PRs through `pin-dev`) happens only after its checks passed. A merge happens without a human review of the PR. The approved spec, the acceptance tests written before the code, and the reviewer's `verification.md` (required for `done`) are the review. Use `/component:ship <NNN> --no-merge` to read the PR yourself first.

## Background

The recorded corrections that wait for one approval were specified in spec 269.
