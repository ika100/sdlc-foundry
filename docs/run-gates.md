# How a run lands

This page says what an unattended run checks before it counts a change as done, and what it settles without asking you. It covers the smoke test in dev, the deploy gate, the unit sessions and the run allowlist.

## Smoke in dev

The deploy step needs the [system](GLOSSARY.md#system)'s kube context to check Argo, run smoke and read the image digest. Pass `--context`, or set it once: `export CPLAT_KUBE_CONTEXT=<context>` or `kube_context: <context>` in `.platform-settings.yml` or `~/.config/sdlc-foundry/settings.yml`. Without one, smoke is reported as not run.

After dev is healthy, `cplat component ship deploy` checks the [spec](GLOSSARY.md#spec) in dev ([ADR-040](adr/040-smoke-tests-against-a-deployed-environment.md)).

- **The marker:** end a criterion line with `(smoke)` when its behaviour is observable through the service's public URL. The tester writes a smoke-tagged test for it (`cplat spec trace` reports `smoke: no smoke-tagged test` until there is one).
- **The guard marker:** `(guard)` (alone or beside `(smoke)`) marks a criterion that keeps existing behaviour: the build's red check expects its tests to pass (`passes (guard: <AC>)`) and sends back one that fails. An unmarked criterion whose test passes escalates with a reason that names this fix.
- **A missing dependency in the red phase:** a red test that errors on a missing package, fixture or executable is not the tester's. `cplat component build deps` adds one dependency-files-only task and the red check runs again. If anything is still missing, the build escalates with cause `environment`.
- **The recipe:** every deployable template has `devbox run smoke`. It runs only the smoke-tagged tests against `SMOKE_BASE_URL` (exit 2 without it) and prints `PASS|FAIL|SKIP  <path>::<name>` lines, then `smoke: <p> passed, <f> failed, <s> skipped` (or `0 smoke tests`). Web repos use standard Playwright tests in `e2e/` tagged `@smoke`.
- **Retry and limit:** a red run is repeated once after 30 s; a pass on retry is reported as `passed on retry`. A run is killed after 600 s and counts as red.
- **Red:** deploy escalates with cause `code` (`smoke red in dev: <n> failing (<spec>)`) and prints the failing tests and the last 60 output lines (secrets redacted). It files one `smoke-failure` issue in the service repo; one issue per failing set, a repeat adds a +1 comment. Dev is not rolled back. `/component:ship <spec>` resumes with smoke only.
- **Not run:** no `--context`, a service not exposed in dev, an unreachable URL, a repo without the recipe or without a [system repo](GLOSSARY.md#system-repo) link. Deploy finishes `done`, never reports "passed", and lists the unchecked `(smoke)` criteria.
- **The record:** the run record has a `smoke` section (outcome, counts, duration, retry, results, failing tests, issue).
- **By hand:** `cplat instance verify [dev] [--base-url URL] [--spec SPEC] [--json]` in a service repo (exit 0 passed, 1 red, 3 not run); it files no issue.
- **The dev URL** comes from the linked system repo: the service needs `expose:` and a `hosts.dev` template in `system.yaml`. An optional `urls.dev` overrides it (`{host}` is the host from `hosts`). For `*.localhost` hosts the port is `LOCAL_HTTP_PORT` when numeric, else the one the k3d [cluster](GLOSSARY.md#cluster)'s Gateway listens on, else 8088.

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
- **A mismatch** refuses with "prod would not run what staging tested", both tags and digests, and the fix. Either re-publish the release from the tested image (the release job re-tags the `sha-<40>` image instead of rebuilding it), or promote the release whose image is the staging one.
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

A batch holds up to `--parallel N` tasks (default 3) of one level that are `parallel_safe` with disjoint files. The session runs their coders at once and merges them in order. `--parallel 1` keeps one task per session.

A plan of at most 2 tasks, or a chain of tasks (each depends on the one before) none of which is `parallel_safe`, is one unit `task:<id>,<id>`, whatever `--parallel` says. Its session builds the tasks in order and marks each done in a commit, so a later session starts at the first open task.

A session gets `--unit <unit>`, follows only that unit (`plugins/component/references/unit-mode.md`) and stops at its checkpoint, a commit recorded in the run's units file. The next session starts the next unit, so one hard task cannot use up what the later ones need.

Every unattended session starts lean. It has no MCP server and only the plugins the repo's [shape](GLOSSARY.md#shape) and the command use. It has only the built-in tools it and its subagents call: `Bash`, `Read`, `Edit`, `Write`, `Agent`, `SendMessage`. The `plan` unit and a session that runs a whole command also keep `Glob`, `Grep`, `WebSearch` and `WebFetch` for the architect, which has no `Bash` to search with.

A call to a tool left out is denied, even when a subagent names it. Lean cuts a unit session's first call from 33 k to 21 k tokens of context. Set `CPLAT_HEADLESS_LEAN=0` to keep the defaults.

A unit session starts from its **briefing**. The command `cplat component ship start <spec> --unit <unit>` prints it (a build unit uses `cplat component ship unit --brief`; without `--brief` that command prints only where the run stands). It shows where the run stands and the unit's own instructions, cut at print time from the build instructions and `unit-mode.md` by heading ([ADR-128](adr/128-unit-briefings-are-cut-from-the-build-instructions.md)). When it cannot be cut, the command says why and the session reads `unit-mode.md` and the build instructions in full.

In a unit session the Stop hook also runs when `CPLAT_UNIT` is set, not only when `cplat-ship.json` exists. It holds the session until the unit has its checkpoint, once per `HEAD`. A stop without a new commit since the last hold is let through, and the supervisor counts it as a stall. Two sessions in a row on the same unit without a new commit **escalate the run** as `no progress: unit <unit> after 2 sessions without a commit`. A session that moves `HEAD` resets the count.

Before the first session, `cplat headless` and `cplat system ship repo start` run a preflight and print `preflight failed: <category>: <detail>` on a failure. The run is then escalated with cause `environment`, and no session, branch, commit or PR is started. In a system ship only that repo is escalated.

The preflight first checks the run's refused rules against two sets of commands. One set is what the run needs, such as `git push origin feature/x`, `gh pr create` and a `gh api` read of a pull request. The other is what it must never run: a push to the default branch, a force push, a merge.

The refused rules also block raw cluster writes in every unattended session: `kubectl apply`, `delete`, `patch`, `exec`, `rollout restart` and the other write verbs, and `helm install`, `upgrade`, `uninstall`, `delete`, `rollback`. They are refused plainly, with flags before the verb, in a pipe and with `--dry-run`. Reads stay open: `get`, `describe`, `logs`, `top`, `config`, `rollout status`, `wait`, `auth can-i`, `port-forward`, `helm list`, `helm template`. A run changes a cluster through `cplat` or a `devbox` script. The rules hold for every cluster, the local one included.

- A refused rule that blocks a needed command prints `preflight failed: deny-rules: <rule> refuses "<command>", which the run needs; use: <corrected rule>`.
- A command that no rule refuses prints `preflight failed: deny-rules: no rule refuses "<command>"; add: <rule>`.

A `gh api` read of a pull request's `mergeable` or `mergeStateStatus` is not refused; the merge calls still are.

| Category | What to do |
|---|---|
| `no-repo-allowlist` | `.claude/settings.json` is missing: run `/platform:update` or `cplat adopt` |
| `blocked-by-settings` | a `deny` or `ask` rule matches a git or gh command the run needs: remove or narrow the rule, or run the command attended |
| `git-identity` | set `git config --global user.name` and `user.email` (needed for `commit -s`) |
| `gh-auth` | `gh auth login --hostname <host>`; the login is tried three times over 45 s; on macOS a locked login keychain is a possible cause: unlock it |
| `no-push-access` | ask for write access to the repository |
| `untrusted-folder` | the folder is not trusted and its committed settings set `env`, `permissions.additionalDirectories` or a plugin that is neither installed nor passed with `--plugin-dir`: open `claude` in the folder once and accept the trust dialog |
| `subagent-tools` | an agent of the run is refused its shell or a command it needs (a deny or ask rule, a missing allow rule, a definition without `Bash`): remove or narrow the named rule, add the allow rule it prints, or add `Bash` to the agent's `tools` |
| `agent-worktree` | an agent worktree cannot be created, or lands outside the folders the session may work in: run `git worktree prune`, and make `.claude/worktrees` a plain folder inside the repo |
| `model-unreachable` | a model the run uses is excluded by `availableModels` or `deniedModels`, or cannot be called with this machine's login: change the setting, run `claude /login`, or set a model the account may use |
| `subagent-probe` | Claude Code refused an agent a command, or the probe ran over 300 s or USD 0.30: apply the printed fix (a rule, or `--add-dir <folder>`) |

The model check and the probe run only when every other check passed. Neither is in the budget; both are under `preflight` in the run's log. Both are cached for an hour. The probe tries each agent's commands in its own worktree.

The sessions get a **run allowlist** ([ADR-076](adr/076-an-unattended-run-gets-its-permissions-per-session-from-a-checked-run-allowlist.md)): the feature branch (switch, create), `commit -s`, `push` of that branch without force and `gh pr create`. It applies to this run's sessions only and no settings file is changed; `cplat headless` prints it at the start. Force pushes, pushes to the default branch and merges outside `cplat component ship land` stay refused.

### A system ship answers or holds an escalated repo

The command `cplat system ship next --json` returns the action `answer` for an escalated repo, even while other repos still run. It carries the repo id, the cause, the reason and the questions with their suggested answers. The system ship then decides per repo:

- **Answer:** an escalation with cause `decision` that has a suggested answer is resumed with it: `cplat system ship repo resume <repo> --answer '<text>'` restarts that repo's ship in its own session with the answer. The resume is recorded in the run, the repo shows `running` and the next `next` is `wait`.
- **Hold:** every other escalation (cause `code`, `environment`, `platform`, `unknown`, or a decision without a suggested answer) is held with `cplat system ship repo hold <repo>`. The repo stays escalated and `next` stops returning `answer` for it. Running repos finish and nothing that depends on the held repo starts. Once nothing runs or can start, `next` returns `escalate` and the run ends escalated with the repo table.

### Merging two tasks when the checks need both

When a build task's checks fail only because a later task that depends on it has not landed yet, the session runs `cplat plan merge <task> <later task> --reason '<why>'` and goes on without escalating. The later task keeps its id and takes the union of the files, criteria and dependencies, tasks that depended on either are rewritten, and the spec hash stays the same. The PR body names both tasks.

## Change-aware validation in fix rounds

Inside a build or ship, fix rounds run only what the change can affect ([ADR-044](adr/044-change-aware-validation-in-the-inner-loop.md)): `cplat validate run` plans every check of `devbox run ci` as `run`, `reused` or `skipped` and names the rule that decided it. The rules are:

- A change to dependencies, the Dockerfile, CI, secrets or auth, a spec or an acceptance test runs the full suite and the security scan.
- So does a change that is specific to the shape: the [API](GLOSSARY.md#api) contract or migrations of a service, a system repo's manifests, a web repo's routes or build config.
- A change that touches only documentation runs lint and the secret scan.
- A mapped change runs the tests of its criteria and its [component](GLOSSARY.md#component)'s unit tests.
- Anything the rules cannot place runs everything.

A passed check is reused only when its inputs are byte-for-byte unchanged, and only on this machine.

The final gate is never selective. Before a PR is marked ready or landed, `devbox run ci` runs in full, and the PR's CI is unchanged.

- A check that the loop skipped or reused and the final gate then finds red is counted as a `miss` for its rule. `cplat platform runs report` shows the counts and misses per rule.
- The same holds for the red checks of the PR's CI (`cplat component ship land` records them).
- `--full` (also as an argument of `/component:build` and `/component:ship`), `validation: full` in `.platform-settings.yml` or `CPLAT_VALIDATION=full` turn selection off.
- Every spec file under `docs/specs/` counts as a spec change, never as documentation.
- Checks that never started because an earlier one was red are reported as `not started`.
- Java, Go and system repos have no test selector yet and always run everything.

## What a land settles by itself

`cplat component ship land` and `cplat pr wait --merge` settle the small problems that have an obvious answer and stop only for a decision that is yours ([ADR-092](adr/092-a-land-settles-what-has-an-obvious-answer.md)):

- **Merged is merged.** When GitHub accepted the merge, a failed local step after it (switching to or updating `main`, deleting the branch) prints one `WARNING:` line naming the step and the git error. The command exits 0 with the merge recorded. With `main` checked out in another worktree nothing tries to switch to it. "Merge conflicts" appears only when GitHub reports the PR as conflicting with its base.
- **The head guard.** The merge is made only if the PR head is still the commit whose checks were judged. A commit pushed in between means no merge and a wait for the checks of the new head.
- **Local commits go first.** Commits of the feature branch that the PR's head lacks are pushed the way `cplat component ship pr` does (local checks, no force), and only the checks of the pushed commit count. A refused push stops with `local commits not pushed` and the command to run.
- **Generated-file conflicts.** A conflict only in the backlog index (`docs/backlog.md`, written by `cplat spec index`) is settled by merging `main`, regenerating the file, committing with sign-off and pushing. The land then waits for the new checks, at most 3 times per land.
- **Stated modes.** Every merge into `main` takes one land path ([ADR-100](adr/100-every-merge-into-main-takes-one-land-path-with-a-stated-mode.md)). A release never catches up: when `main` moved it merges nothing and stops with `main moved: start the release again` (close the release PR, delete the release branch, run `cplat platform release`). The other commands update a branch that fell behind and wait for the required checks of the new head before they merge.
- **A refused merge is waited for.** When GitHub refuses the merge because a required check is pending or the head moved, the land waits for the checks of the current head again. It does so at most 3 times inside the merge lock, then stops with `merge refused 3 times: <reason>`.
- **A ship's land sends a hand-written conflict back to the build.** `cplat component ship land` exits 3 with `back to build:`; the build re-plans the tasks that touch the paths on top of `main`, rebuilds, verifies and lands again. One land re-plan per run, then it stops with cause `decision` ([ADR-166](adr/166-land-conflict-goes-back-to-build.md)). `cplat pr wait --merge` outside a ship is unchanged.
- **Renumbering.** When another PR took the same ADR or rule number, the land renumbers yours and prints `renumbered ADR-<old> to ADR-<n> (<k> references)` or `renumbered R<old> to R<new> in <path> (<k> references)`. A conflict in any other part of the ADR index or the rule register stays a human decision.
- **Everything else is a person's decision.** A conflict in any other file, a rebase or a force-push stops the run with "rebase is a human decision", and the merge attempt that stopped is aborted so the branch holds no half-merged state.

## What a run no longer asks

A run settles these itself instead of stopping for you:

- **[Instance](GLOSSARY.md#instance) settings.** Settings from the system plan (the gitops entry operations replicas, CPU and memory, host and env, in order `before-merge`) are applied as planned.
- **Removing tracked files.** `git rm` is on the allowlist; a forced removal is still refused, and a removed frozen test is still flagged by `cplat spec test-diff`.
- **Type-only test changes.** A change to a test's types alone is recorded with `--tighten` and does not wait for you.
- **A defective frozen test.** When every test, criterion id and assertion is kept (or an answer from the shipping session names the file), the run defers its approval with `cplat spec test-diff --defer`. The PR lists it under "Deferred test approvals" and does not wait; settle it later with `cplat spec deferred confirm` or `revert`. A [correction](unattended-delivery.md#what-a-run-no-longer-asks) does wait.
- **One test review.** The acceptance tests are reviewed once, before they freeze ([ADR-101](adr/101-acceptance-tests-are-reviewed-once-before-they-freeze.md)).
- **Smoke-test findings.** The tester fixes them in the build.
