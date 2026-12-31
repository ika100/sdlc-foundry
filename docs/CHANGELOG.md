# CHANGELOG

All notable changes to the `ika100/claude-platform` marketplace and templates.

Format: each section lists changes for a tagged release. Plugin and template versions are independent — a release may bump only one channel.

## [Unreleased]

## [6.3.0] - 2026-12-30

### Added

**A remote slot can renew its GitHub login during a build (#1777).** `cplat dispatch build-claim` now also accepts a `gh` login in the folder `GH_CONFIG_DIR` names, when neither `GH_TOKEN` nor `GITHUB_TOKEN` is set. Every `git` and `gh` call reads that folder at the moment of the call, so a token replaced there during a long build is used by the next push. A variable still wins, with one `note:` line; a login in the default `gh` folder never counts. See the [remote slot guide](dispatch-remote.md) and the [spec](specs/265-remote-slots-claim-and-report-dispatcher/spec.md).

**The dispatcher now raises notices when it sits idle, when a unit runs slow and when a need stays unanswered (#271).** Until now a loop with free slots, a unit stuck far beyond its usual time or an escalation nobody saw stayed silent. Each cycle the watchdog reports three notices and never stops, restarts or kills a unit: `idle` (slots free while work could start for `idle_after`), `slow` (a unit runs longer than `slow_factor` times the median of similar units, or 5 hours without a baseline) and `reminder` (an unanswered `escalation` or `stuck` need, every `remind_after`, at most 3 times). Defaults in `.platform/dispatch.yml`: `watchdog.idle_after: 30m` (minimum 10m), `watchdog.slow_factor: 2` (minimum 1.5), `watchdog.remind_after: 2h` (minimum 30m). `cplat dispatch status` shows open notices (`status --json`: `watchdog[]`), and the digest gains a Watchdog section. `notify.yaml` has the events `idle`, `slow` and `reminder`; the Recommended preset sends them to the desktop and GitHub at once, and `events.idle.github: off` turns one off. Quiet hours delay them until the window ends. See [the dispatcher guide](dispatch.md#watchdog) and [notifications](notifications.md).

**`cplat dispatch status` shows the slots, the queue and why items wait (spec 272).** The view now lists the running units in a table with title, plan tasks done, last activity and `quiet <m> min` for a unit without news, says why free slots stay free (`idle:`), gives every queued item a `waits for:` reason, lists what `needs you`, and ends with a `today` line. `--all` shows the whole queue instead of ten items, and `--watch` redraws every 30 seconds on a terminal. `status --json` stays at schema 1 and gains `starts`, `idle`, `waiting`, `needs_you`, `today` and per unit `title`, `tasks`, `last_activity`, `quiet_minutes` and `wait`; every existing key keeps its meaning. See [the dispatcher guide](dispatch.md) and [Public JSON outputs](JSON-OUTPUTS.md).

**Unattended runs apply a recorded frozen-test approval (#275).** `cplat spec test-diff --defer` now applies a one-to-one retag of criterion ids when an approved spec on the default branch records the pair, or when your recorded answer settles it; merged, dropped or added ids stay refused. A Changelog answer counts only from the default branch or a `cplat dispatch answer` commit. The frozen-test stops of one spec show as one need in `cplat needs`, answered per file with `cplat dispatch answer <item> --question <file>`, and the runs report and retro count each decision once ([spec](specs/275-unattended-runs-apply-a-recorded-frozen/spec.md)). Update the plugins (`/plugin marketplace update`).

**A new model is a release: the eval gate checks it (spec 281).** When the model ID of a family changes since the last tag, `cplat platform eval-gate` and `cplat platform release` ask for `quick-task` and `build` runs on the new IDs and print `model <family>: <old ID> -> <new ID>`; the release PR lists the change and the benchmark runs in a `Models:` line. `coordinator_model` and `--model` now also accept a full model ID starting with `claude-` to pin the coordinator; pin the subagents with Claude Code's `ANTHROPIC_DEFAULT_OPUS_MODEL`, `ANTHROPIC_DEFAULT_SONNET_MODEL` and `ANTHROPIC_DEFAULT_HAIKU_MODEL`.

**Text from outside now reaches agents only inside one shared fence, and a new `injection` benchmark measures whether a planted instruction still gets through (#284).** Review comments, commit messages of other authors, CI log excerpts and alert data now carry the same data-only markers as issue text, and the prompts point to one shared reference, `shared:untrusted-text`, instead of restating the rule. `cplat platform runs benchmark injection --plugins plugins` runs four cases with a planted instruction each and checks deterministically whether it fired; `--control` switches the fence off to show that the cases bite, and `--report` prints the attack success rate per case and model. `cplat platform eval-gate` asks for it when the fence, a prompt that names `shared:untrusted-text` or a model family changed, and a fired canary fails the release gate (`--skip-eval` still overrides and the release PR names the case and canary). **Action:** update the plugins (`/plugin marketplace update`).

**A session that read a secret can no longer publish (#285).** A new `PreToolUse` hook in the shared plugin marks a session that read secret material (`.env`, private keys, cloud and cluster credentials, `kubectl get secret -o`, `gh auth token`, …) and refuses its publishing calls (`git push`, `gh` writes, `curl` to other hosts, WebFetch, WebSearch, MCP tools, `cplat` verbs that push) until a person runs `cplat taint clear <session-id>` in their own terminal; `cplat taint status` lists tainted sessions. Unattended runs escalate with cause `decision` at the first refused publish. The [guide](unattended-delivery.md#a-session-that-read-a-secret) lists the patterns and the known gaps. Update the plugins (`/plugin marketplace update`).

**Feature PRs state their docs decision, and the cluster e2e fails when no doc sample ran (spec 289).** A `feat` or breaking change to platform code now either changes a reader page or carries one line `Docs: none, <reason>` in the PR description; CI checks it in its own job `docs-required` and re-checks an edited description without a new commit, and no label skips it. `cplat pr open` and `cplat component ship pr` refuse before they push and accept `--docs-none "<reason>"` to add the line. The cluster e2e now runs three read-only doc samples and fails with `doc samples: checked nothing` when no `e2e` sample ran; `check-docs.py` keeps at least one such sample on the reader pages ([ADR-074](adr/074-a-gate-that-checked-nothing-fails.md)). Update the plugins (`/plugin marketplace update`) to get the `component` plugin 1.40.1, whose `/component:ship` names `--docs-none` for a docs refusal.

**`/component:build` and `/component:ship` accept `--one-session`, an option that builds a single-repo change in one session (spec 292).** One session writes code, tests and docs; `cplat` then runs the checks, a fault check and an independent review, in at most 3 rounds. It is not the default and nothing adds it for you: it refuses a spec with a plan, committed acceptance tests, more than 12 criteria or a shape without a fault check. A ship run on this path never merges; a person merges the PR. Run records get `build_path` and `cplat platform runs report` prints `Build paths:`. In a first comparison it passed the same hidden tests as today's path for less than half the cost, with somewhat weaker tests on the harder task ([results](FOUNDRY-VS-PLAIN.md#one-session-instead-of-many-agents)). See [Build in one session](unattended-delivery.md#build-in-one-session-try-it) and [ADR-181](adr/181-one-session-build-trades-locked-tests-for-fault-check-and-independent-review.md).

### Changed

**A land re-plan settles the spec files, the gate manifest and unlisted files (#1662).** A ship's land that conflicted with `main` stopped on the spec's own `spec.md` or `plan.md`, on the gate samples manifest, or on a file no task lists. Now the land settles `spec.md` and `plan.md` with main's approved text, this run's status and `done` marks, and both Changelogs; the re-plan takes the gate manifest from main and restamps it after the reopened tasks; and a file no task lists goes to the architect, who adds it to exactly one task. Only a change of the approved text on both sides stays a person's decision. Update the plugins (`/plugin marketplace update`).
Caused by: unknown

**The dependency audit reads the accepted list in every template (#1697).** `devbox run audit` of all ten dependency shapes (Python, TypeScript, Go, Java, .NET services and libraries, and web-nextjs) now ignores the ids accepted in `.trivyignore.yaml` (a statement and an `expired_at` at most 30 days ahead) and prints them, so an accepted finding no longer fails the audit while the image scans pass it. The plain `.trivyignore` of the Java and .NET shapes still counts with a WARNING up to 6.4.0 and hides nothing from 6.4.0 on. **Action:** move the ids of a plain `.trivyignore` into `.trivyignore.yaml` with a statement and an expiry before 6.4.0.

**Unattended runs now refuse raw cluster writes (#1769).**

- Unattended sessions refuse raw `kubectl` and `helm` writes (`kubectl apply`, `delete`, `patch`, `exec`, `rollout restart`; `helm install`, `upgrade`, `uninstall`, `delete`, `rollback`), on every cluster including the local one, and also with `--dry-run`.
- Reads and the `cplat` and `devbox` cluster commands still run.
- The startup check of the refused rules covers the new rules (see the [guide](run-gates.md)).

### Fixed

**`cplat system wait` waits longer for a restored database copy that is still starting (#1706).** The 60 s grace for a CloudNativePG Cluster that is Degraded while its app is Synced was too short: a copy with three instances needed 86 s to become healthy and the wait ended RED. The grace is now 300 s (`DEGRADED_GRACE`); any other Degraded resource is still RED at once.
Caused by: #1729

**`update --migrate` finds an external kustomize package under `applications/<system>/` (#1750).** The migration checked the system with its `system.yaml` copied alone into a temporary directory, so a component with `external.kustomize: external/<name>/{env}` failed with "`external/<name>/dev/kustomization.yaml` does not exist" although `render` found the file. The check now sees the other entries of `applications/<system>/` too, and the dry run goes on to the migration preview.
Caused by: unknown

- A changed path in the checkout (`.local/state/gh/device-id`, #1641, #1752–#1754) now files one flaky-test issue, not one per test that ran at the time, and `gh` in the cplat tests keeps its state in temporary folders (#1751).
Caused by: unknown

`cplat system ship` and the operator checks refuse a system repo whose renderer predates 6.0 (no `operator_needs`) with a migrate hint instead of a traceback (#1758).
Caused by: v6.0.0

**`cplat spec test-diff --defer` no longer removes committed test content (#1759).** When a refused acceptance test file had committed changes on the branch beyond the last accepted content, the refusal put the file back to the older accepted version and the next commit deleted the committed lines. Now the file goes back to its last committed content, never further, and the output says so.
Caused by: #1458

**The fence around untrusted issue text can no longer be closed from inside (#1760).** `triage.fenced` wrapped issue bodies, comments and alert text between fixed marker lines, so a text that contained `----- end of untrusted text -----` ended the fence early and what followed read like trusted text, in `/issue:triage show` and in the task of a dispatcher fix run. Each fence now carries a random nonce in its start and end line, and a marker-like line inside the text is neutralised with a leading backslash.
Caused by: unknown

`cplat spec check` reports an error when a spec has a `ux.md` and a `plan.md` and neither `design.md` nor `plan.md` names `ux.md`; `done` specs are left alone (#1765).
Caused by: v6.0.0

A rerun of a `cplat` PR command (such as `resource restore`) now goes on with the open pull request of its earlier red run, and names the one command that clears a leftover branch without one (#1784).
Caused by: unknown

**The quality check of system and cluster repos survives a short GitHub outage when it downloads kubeconform schemas (#1785).** `validate` retried a failed schema download once after 10 seconds, so a longer failure of `raw.githubusercontent.com` turned the check red although every manifest was valid. It now retries up to four times, 20 seconds apart (about 80 seconds); `KUBECONFORM_RETRIES` and `KUBECONFORM_RETRY_S` change the count and the wait. A manifest that is really invalid is still reported at once. **Action:** run `/platform:update` in system and cluster repos.
Caused by: #1704

**`journey measure` counts the docs step only from the repo that ran it (#1786).** For each `build:docs` phase the tool added up the tokens of all transcripts in the window, so when two repos ran their docs steps at the same time (the system ship) the overlap was counted twice and the share was overstated, which could also file the public "Remove the docs step" issue on a wrong number. Now only the sessions of the record that has the phase count, each message once, and the cost is recorded (`docs_step.cost_usd`) and printed next to the tokens.
Caused by: #1757

**`cplat pr wait` no longer waits for a matrix check that was never expanded (#1787).** A matrix job skipped or cancelled before its matrix expanded is listed under its raw name (`shard ${{ matrix.shard }}/4`); no run of the head is behind it, but the wait kept it as pending after every other check was green. The wait now ignores a pending or cancelled check whose name contains `${{`, and never expects such a name.
Caused by: unknown

A finished ship state of an earlier spec no longer marks the `red-tests`, `verification` and `land` units of a new spec as done (#1792, #1794): the run state counts only when it names the same spec.
Caused by: #1725

A test of the image-reuse script no longer starts the real `gh` against the checkout (#1812): the test of a missing `gh` ran with `/usr/bin` on the PATH and no `HOME` or `XDG_STATE_HOME`, so a runner's real `gh` wrote `.local/state/gh/device-id` into the checkout and the suite blamed a random test (#1799, #1805, #1808). It now runs in a temporary directory with its own state homes.
Caused by: unknown

**The Java smoke jobs in platform CI no longer fail on Maven Central 429 answers (#1815).** All Java jobs shared one Maven cache key, so the job that finished first saved a repository that could lack what the other variants need, and a cache hit was never saved again. Each Java job and variant now has its own cache, and `MAVEN_OPTS` retries a 429 or 503 after a growing wait (5 s up to 60 s). Downloads stay on; the jobs still build and test the templates.
Caused by: v5.30.0

A merge waiting for the merge lock no longer loses its place in the queue when another waiter reads its ticket while it is still being written (flaky `test_waiters_get_the_lock_in_the_order_they_started`, #1818).
Caused by: #1748

**Tester and coder agents know which shell calls an unattended run refuses (#1821).** Their prompts now ask for one plain command per call, without `cd`, `;`, `&&` or variables, and tell them to redo a refused call as single commands instead of giving up. Before, a tester could report the whole shell as denied after two refused chains, and the run stopped.
Caused by: unknown

**A leftover empty `index.lock` no longer stops an unattended run when the agent calls `git` itself (#1832).** `core.run` and `gitlock.clear` only covered git calls `cplat` makes, so a stale lock before an agent's own `git add` or `git commit` ended the run with "needs you". A new `PreToolUse` hook on `Bash` (`cplat gitlock hook`, in the `shared` plugin) now clears the lock before such a git write in an unattended run, with the rules of `gitlock.clear`: only an empty lock that no live git process holds is removed and the removal is printed; a non-empty lock or one a live git holds is left alone and reported. Update the plugins (`/plugin marketplace update`).
Caused by: #1621

**The secret guard marks a session only for a call that ran and lets the local steps of a build run in a marked session (#1833).** The guard marked a session in `PreToolUse`, before the permission rules decided, so a denied `env` call marked it although nothing was read; and a marked session refused `cplat component build schedule|merge|tests|reviewed|resolved`, which only make local commits, so an unattended run stopped before the unit's work was recorded. Now a hook after the call (`PostToolUse`, `PostToolUseFailure`) marks the session for a call that ran, also when it failed (a single call that reads a secret and publishes is still refused before it runs and marks the session), and the five local build steps run in a marked session. `git push`, `gh` writes, `cplat pr open`, `cplat component ship pr|land` and `cplat spec land` stay refused. Update the plugins (`/plugin marketplace update`).
Caused by: #1823

**Agent prompts and the maintainer docs say what the code does (#1837).** The architect was told to create ADRs with `cplat adr add`, never by hand, but had no `Bash` tool to run it; it has one now, for that command only. The Python tester told every repo to use a test helper that exists only in the platform repo; that hint moved to the platform's `CLAUDE.md`. The architect and the system planner name every repo shape, the quality and security agents describe themselves for all shapes, and the pre-commit versions the quality agent writes match the Python template. `docs/AGENTS.md` and the template rules had outdated descriptions of the merge checks, the release agent, the planner and the render command (`--trust`). Update the plugins (`/plugin marketplace update`).
Caused by: #667, #1087

**The eval gate's 1.5× token limit works (#1839).** The gate added up `input_tokens`, `output_tokens` and the two cache fields of the API, but benchmark records hold `input`, `output`, `cache_read` and `cache_write`, so every run counted as 0 tokens and no increase ever stopped a release. Now it reads the fields the records have, and a benchmark whose token totals hold none of them fails the gate instead of counting as 0. A release can now stop on tokens for the first time: run the benchmark again when one run was unusually long, make the prompts leaner, or release with `--skip-eval "<why>"`.
Caused by: #551

The landing check no longer calls a test lost that `main` gained after the branch was cut: it compares with the merge base of the branch and `origin/main`, so a branch that removed no test is not stopped (#1843).
Caused by: #1525

**An item put on hold with `cplat dispatch skip` is no longer listed under "needs you" (#1852).** An escalated run of a skipped item stayed in `cplat dispatch status`, `cplat dispatch inbox` and the notices for unanswered needs, although the item was decided and listed under `held`. `needs` now leaves such an escalation out until `cplat dispatch resume <item>`; escalations of items that are not skipped are listed as before.
Caused by: unknown

**A plugin installed for another folder is named as such (#1888).** A project or local install counts only for the folder it was made in, so a new repo made from that folder reported the plugins as not installed, while `claude plugin list` showed them enabled. `component new`, `system new`, `/platform:doctor` and `cplat component ready` now say `installed only for <folder>; a project install does not count for other repos` and keep the user-scope install as the fix. The Quickstart says to install for the user, and says what GitHub Free means for private repos.
Caused by: unknown

**`/component:fix` says how a commit trailer is passed (#1897).** The command named no way to add a trailer such as `Co-Authored-By`, so a session that needs one searched for it and used far more tokens. The pull request reference now names `cplat pr open --message`. Update the plugins (`/plugin marketplace update`).
Caused by: unknown

## [6.2.0] - 2026-12-27

### Added

**Generated service repos get a docs step in `/component:build` (spec 261).** After verification, a spec that adds or changes an endpoint, flag, configuration key or something a user sees (`docs: needed`, or detected by `cplat spec docs`) gets a Sonnet `docs-writer` that fills the `docs:features` and `docs:usage` blocks of the README and writes `docs/api.md`; `cplat component build docs` checks that nothing else changed, and the reviewer records a `## Docs` section in `verification.md`. Every service shape and the website carry a `docs-writer` agent, system repos get a README block listing their components and environments, and `docs_step` appears in the benchmark and journey records ([ADR-174](adr/174-readme-docs-blocks-written-by-a-conditional-step.md)). Update the plugins (`/plugin marketplace update`).

**A build no longer stops for a wrong frozen test or a criterion change that follows another spec (spec 269).** When an independent reviewer judges a frozen test wrong, the tester corrects it (`cplat spec test-diff --correct`), a criterion change of another approved spec is recorded (`cplat spec corrections add`), and the build goes on; the person approves every item once before the merge (`cplat component ship land` waits, `cplat dispatch answer --question C<n>` or `cplat spec corrections approve|reject`). A rejected item is rebuilt once. A change to the criteria of the spec being built still stops the build at once. Update the plugins (`/plugin marketplace update`).

### Changed

**A failed template render in the tests now shows the error output of the render (#1669).** The message named only the failed command before, so the cause of a render that fails under load could not be seen.

### Fixed

**The `pr-title` check no longer fails grouped Dependabot PRs (#1576).** In every template's CI, a PR opened by `dependabot[bot]` still needs a Conventional Commits type, but its subject may run past 72 characters, which grouped update titles do.
Caused by: none

**Merges that wait for the merge lock get it first come, first served (#1740).** Each waiting merge takes a place in a queue and the lock goes to the oldest live entry, so a ready pull request is no longer overtaken again and again. Entries of gone processes are dropped, the fast lane works as before, a release that holds `main` goes before the merges that wait for it, and the `waiting for the merge lock` line names the place.
Caused by: none

**A release no longer waits behind merges that wait for the release (#1740).** The release that holds `main` takes the merge lock first; other merges keep first come, first served.
Caused by: #1748

**A missing cluster operator is really requested, and every command says what it did (#1745, #1744).** When a pull request for the system's operators was already open in the cluster repo, `cplat resource backup` and the other system commands reused it unchanged and still printed "opened", so a prod backup schedule could be merged without the operators that run it. The open pull request now takes in main and gets the operators it lacks, the line says "opened", "added to" or "already in", and a pull request that cannot be changed is named with the step by hand. `cplat system ship entry apply` now shows these lines and the step to merge the cluster pull request first; it dropped them before.
Caused by: #1522

**`cplat system wait` no longer turns RED while the platform's pull-secret job is still due (#1746).** A refused image pull of a pod without `imagePullSecrets` now gets 150 s, not 60 s, so the once-a-minute job can attach the secret and recreate the pod first. A missing tag is still RED after 60 s.
Caused by: none

**The red check finds the baseline of an amended spec when answers to stops follow its `done` line (#1747).** The baseline is now the newest commit whose Changelog has the last `done` bullet with no `amended` bullet after it, so answer bullets between the two no longer make the check fail with "no commit ... ends its Changelog".
Caused by: unknown

## [6.1.0] - 2026-12-27

### Added

**A CI job runs the dispatcher in a clean Linux container on every pull request that touches it (#1614).** The `headless-container` workflow starts a plain container (no `gh` or Claude Code login, an empty home directory, no terminal) when a PR changes `scripts/cplat/dispatch*`, `headless*`, `usage*` or the doctor. Credentials are fake variables only, `claude` and `gh` are stubs, and the GitHub API is a local fixture. `cplat platform doctor --unattended` must pass and `cplat dispatch start --once` must start one unit whose `cplat headless` run reaches the stub `claude`; the job fails when anything asks for a login or a terminal, or writes into the home directory. A hidden dependency on a stored login or a laptop's state is now caught in the PR, not in the next real headless run. The real-token run of AC-262.7 stays a person's check per release.

**The repo variable `PIN_DEV=off` stops the automatic dev pin (#1698).** When `GITOPS_TOKEN` cannot reach the system repo, the `pin-dev` step failed every run of `main`. With `gh variable set PIN_DEV --body off` the step prints a notice and succeeds; `gh variable delete PIN_DEV` turns the pin on again. `cplat platform doctor` names the switch beside a missing `GITOPS_TOKEN`. **Action:** `/platform:update` in service repos.

**A component ship accepts an existing system repo pull request for a gitops task (spec 279).** `cplat component ship gitops use <task> <pr-url>` records a PR that already holds the gitops change (checked against the task's files). `gitops prepare` reports a covered task instead of making a checkout, and also finds PRs the system ship passed on with the new `--gitops-pr` option of `cplat system ship repo start` and `repo resume`. A recorded PR is merged in plan order without being edited, and a joint run's dev PR is left to the system ship. `gitops pr` now validates and commits the session's change itself, so the session only edits files; the checkout moved to a folder an unattended `/component:ship` session may edit. The remote build slot's escalation now says the ship has gitops PRs to merge (opened or recorded). Update the plugins (`/plugin marketplace update`).

### Changed

**The coder reads a red check's code-scanning annotations before its second fix round, and the tester lists its expected passes before the red check.** The coder restructures the code until the flagged pattern no longer applies, never repeats an equivalent fix or dismisses the alert, and reports a needed change to a frozen test once as an open question. The tester traces a test of unchanged behaviour that passes at red time to a guard criterion, makes a new test fail for missing behaviour rather than a missing helper or a setup error, and lists the tests expected to pass, and why, first (retro 2026-W51, #1600). The architect prompt is unchanged: the out-of-plan rise came from two large specs, not many runs.

### Fixed

**The dispatcher starts a fix whose issue quotes a uv path (#1669).** The check that a detached process does not run on uv's temporary Python looked at every word of the command, also at the issue's text. An issue with such a path in its evidence ended at once with "the headless process could not be started". Only the words that run are checked now.
Caused by: #1157

**`component set --expose` and the other system commands refuse a 5.x system repo before any edit (#1679).** On a system repo whose own `scripts/render.py` predates 6.0, `component add|set|remove`, `resource add|remove`, `resource backup` and `system set` edited `system.yaml` and the overlay and then crashed with `AttributeError: operator_needs`, leaving the edits behind. They now stop first with a `fix:` line naming `/platform:update --migrate`, and a command that has already rendered restores the tree.
**Action:** none; run `/platform:update --migrate` in a 5.x system repo before using these commands.
Caused by: v6.0.0

**`scripts/bootstrap.sh` of a cluster repo no longer hangs on a credential prompt when it fetches origin/main (#1685).** The fetch of the private cluster repo ran without a time limit and asked the git credential helper, so on macOS a Keychain dialog could block `cluster-up` with no output. The fetch now uses `REPO_TOKEN`, never prompts, and gives up after `FETCH_TIMEOUT` seconds (default 30) with one line saying the check was skipped. **Action:** `/platform:update` in cluster repos.
Caused by: unknown

**`system new` shows the cluster repo's warning, next step and undo lines (#1686).** The report dropped what creating the cluster repo reported: a failed branch protection (on GitHub Free) and its "protect main by hand" step, and "To undo" left out the cluster repo. They now appear like those of the other repos.
Caused by: unknown

**`devbox run bootstrap` now waits until each operator's Deployments are Available, not only for its CRD (#1687).** A cluster PR that added an operator such as `external-secrets` let bootstrap finish once the CRD existed, while the operator's webhook had no ready pod yet. Argo CD's first sync of the `ClusterSecretStore` was refused (`no endpoints available`), and the next `cplat system wait` ended RED for about two minutes. Bootstrap now waits for the Deployments in each operator's namespace (up to 10 minutes) before it applies the systems. Re-render the cluster repo (`/platform:update`) to get it.
Caused by: unknown

**Dev is pinned sooner after a merge that reuses the pull request's image (#1690).** `main` recognised the tested image at once, but published it and asked for the dev pin in a chain of four jobs, which took 76 to 128 seconds instead of the promised 60. Now one job, `publish-reused`, does both right after the check, without waiting for the gate jobs that only repeat the pull request's result. A run without reuse is unchanged. **Action:** run `/platform:update` in each service and website repo.
Caused by: #1568

**A retry of a merged spec goes on at its deploy (#1693).** `cplat component ship start` revived an archived escalated run only for a spec that was not `done`; a done spec needed a clone whose tree equals `origin/main`, and otherwise started again at the red tests (`unit red-tests is stale`). A done spec whose escalated run had merged its PR now resumes that run at its phase, usually deploy.
Caused by: unknown

**A repo session of a system ship gets the ship's `--context` (#1693).** `cplat system ship start --context C` kept the context in its own state only, so each repo's headless ship ran its deploy smoke on whatever kube context the shell had selected, and a repo restarted after `repo resume --answer` held again for the same reason. The session is now started with `CPLAT_KUBE_CONTEXT` set to the ship's context.
Caused by: unknown

**A plan that adds a test to a frozen TypeScript or JavaScript test file no longer stops an unattended ship (#1694).** `cplat spec test-diff` now accepts whole `test(...)` and `it(...)` calls added at the top level or inside an existing `describe` block (AC-230.7, spec 230), as it already did for Python; skips, hooks, other statements and anything it cannot read as whole calls are still refused.
Caused by: unknown

**`cplat resource restore|backup|query` and `system restore` refuse a kube context that runs another system (#1695).** Without `--context` they took the current context unchecked, so a context another session had switched to another system's cluster was found out only after the first read. They now check that the context runs the system (its Argo CD application `<system>-root`), and refuse, naming it, when it does not.
Caused by: unknown

**`system ship` finds a repo spec on its branch and no longer shows a dead session as running (#1696).** A component checkout that was back on `main` made `system ship next` and `component ship start` fail with "no single spec matches", crashed the driver and escalated it as `environment`. Both now look for the spec on its `feature/<id>` branch and switch to it; a spec that is still not found escalates that repo with the reason, and a repo whose session has ended shows `session ended` instead of `running`.
Caused by: unknown

**`cplat system wait` no longer turns RED while a restored database copy is still starting (#1706).** An app whose only Degraded resource is a CloudNativePG Cluster now waits 60 s (`DEGRADED_GRACE`) before it is RED; any other Degraded resource is RED at once as before.
Caused by: unknown

**A merged ship no longer stays open at `red-tests` when the local feature branch is gone (#1707).** The unit check fell back to `HEAD` and found no acceptance-test commit. It now falls back to the remote feature branch and counts the unit done once the PR is merged.
Caused by: unknown

**A smoke browser that cannot start is now an environment failure, not a code failure (#1708).** When Chromium could not start on the machine running the ship (missing system libraries or fonts), the dev smoke ended red, the ship escalated with cause code and filed a "Smoke red in dev" issue in the component repo, although the deployed app was fine. A smoke run where no test passed and the output shows a broken browser (`error while loading shared libraries`, `Fontconfig error`, a missing browser executable) is now classed as environment: no issue is filed, staging is not promoted, and the escalation names the install command (`npx playwright install --with-deps chromium`).
Caused by: unknown

## [6.0.2] - 2026-12-26

### Fixed

**New Python repos can be created again (#1703).** A change in the package source devbox uses broke its build of `pip-audit`, so `devbox install` failed in every new `service-python` and `library-python` repo. The templates never used that build: `scripts/deps.sh` runs pip-audit with `uvx`. It is no longer a devbox package, and `deps.sh` holds its version. **Action:** run `/platform:update`; it removes the package from `devbox.json` unless your repo pinned another version.
Caused by: none

**`devbox run validate` says why it fails (#1705).** In a system or cluster repo it ended without a message when kubeconform failed, because devbox stops a recipe at the first failing command. It now prints what kubeconform found. When a schema could not be downloaded, it tries once more before it turns red. **Action:** run `/platform:update`.
Caused by: unknown

## [6.0.1] - 2026-12-25

### Fixed

**A new system can pull its private images again (#1682).** Packages that GitHub Actions pushes are private, also from a public repo, and 6.0.0 created no pull secret, so the first deploy of a new system ended in `ImagePullBackOff`. `/system:new` now writes `external-secrets` and `pullSecret` into the first commit of the cluster repo it creates. **Action:** a cluster repo created with 6.0.0 needs both by hand: see [the cluster guide](CLUSTERS.md).
Caused by: #1522

**The cluster repo's CI reads public system repos without `SYSTEMS_TOKEN` (#1683).** In 6.0.0 its check stayed red until a person had created that token, even when every system repo was public. The check now falls back to the workflow's own token, `/cluster:add` asks for the secret only when a listed repo is not public, and `/system:new` leaves the step out for public systems. Private system repos still need it.
Caused by: #1522

**The rendered pull secret passes the cluster repo's own secrets scan (#1684).** The scan took three field names in `rendered/operators/pull-secret.yaml` for credentials. The render now writes the scan's allow comment on those lines.
Caused by: #1485

**"Approve and ship" lands the spec pull request (#1688).** The background landing crashed on the pull request's number, so no spec landed, and "Land again" was refused once the ship had finished the spec. Both work now.
Caused by: #1511

**A docs-only pull request can merge in a protected repo again (#1689).** Since 6.0.0 the CI jobs `quality`, `test`, `security` and `ci-extra` had a computed name, which GitHub shows as raw text when the job is skipped, so the required checks never appeared. The jobs have fixed names again; a reused run is named in the run summary. **Action:** run `/platform:update` in repos that took the 6.0.0 templates.
Caused by: #1568

**cplat finds the local cluster that runs a system (#1691).** Since 6.0.0 the local cluster is named after the cluster repo, but the ship, the smoke tests, `/instance:secret` and the local URLs still looked for `k3d-<system>-local`. They now take the local cluster whose Argo CD holds the system, and never guess when several fit.
Caused by: #1522

**`/resource:backup` names the operators a backup needs and opens the cluster pull request (#1692).** In 6.0.0 it said nothing about the missing operators for the bucket and the backup plugin, so the environment got neither the backup nor the database.
Caused by: #1522

## [6.0.0] - 2026-12-24

### BREAKING

**BREAKING: the cluster repo is the only owner of operators.** From 6.0 a system repo installs no operators: it renders no `operators/` folder, and `environments.<env>.operators`, `property_operators` and `resource_metrics` are gone. Every system that deploys is listed by a cluster repo, which installs the operators (External Secrets, Kyverno, LGTM, CloudNativePG and the rest) ([ADR-162](adr/162-cluster-repo-owns-operators.md), spec 247). `/system:new` creates the cluster repo `<org>-cluster` or joins the organization's one (`--cluster <name>` chooses), and the quickstart runs `cluster-up` there. A plain `/platform:update` of a 5.x repo that installed its own operators refuses, and `/platform:fleet update` skips it and opens no migration PR. **Action:** for each 5.x system repo, update the plugins (`/plugin marketplace update`), preview with `/platform:update --migrate --dry-run`, then run `/platform:update --migrate`. It opens the cluster repo's operator pull request and stops; merge it and run `devbox run bootstrap` in the cluster repo once. Run `/platform:update --migrate` again for the system's pull request (the 6.0 update and the removal of `operators/`, with a proof that the render is byte-identical) and the cluster repo's registration pull request, and merge both. Nothing is reinstalled and no data is lost: [CLUSTERS.md](CLUSTERS.md#moving-an-existing-cluster).

**BREAKING — every component belongs to one system, one system per repo, the template and shape are called system** (spec 248). Every component, a library too, is listed in one system and records it in `.platform-app.yml`, so `/component:new` requires `--system <owner>/<repo>` and lists the component in that system repo. A repo holds one system: `devbox run render`, `devbox run check` and every system, component, resource and instance command refuse a repo with several systems, and `/platform:update` prints the numbered steps to split it ([Splitting a repo with several systems](CLUSTERS.md#splitting-a-repo-with-several-systems)). The template and shape `gitops-app` are renamed `system` (`templates/system`); an old id found in a repo is read as `system` until the next `/platform:update` rewrites it. A system repo with only libraries has nothing to deploy and needs no deploy secret. `/platform:doctor` and the fleet update report components that no system lists. The domain model of 6.0 shows the Domain as decided ([ADR-160](adr/160-every-component-belongs-to-one-system.md), [ADR-150](adr/150-domains-are-github-orgs-built-when-needed.md)). **Action:** split every repo that holds several systems with the steps above, run `/platform:update` in each repo, and list each unlisted component with `/component:add <name> --system <owner>/<repo>`.

**A cluster repo now declares the gateway and the pull secret for private images (spec 249).** `cluster.yaml` and the exception files accept `gateway` and `pullSecret`; `devbox run check` fails a system whose `gateway` or `secretStore` differs from the cluster's, and a `pullSecret` without `external-secrets`. With `pullSecret` the cluster renders a `ClusterExternalSecret` and a reconciler that put the pull secret into every system namespace, and the system render now labels those namespaces and writes `{name, namespace}` elements into each `applicationset.yaml`, so every system's tree changes once when it takes this release. Local `cluster-up` no longer creates `ghcr-pull` in each namespace or patches ServiceAccounts: it writes your token only into the default local store entry. **Action:** before relying on private images, add `pullSecret: {key: <entry>}` to `cluster.yaml`, list `external-secrets` in the operators, and store a `read:packages` token under that entry with `username` and `token`; delete any hand-made `ghcr-pull` Secret so the platform's replaces it, as [the cluster guide](CLUSTERS.md#replace-a-hand-made-pull-secret) describes, and run `devbox run render` in each system repo and cluster repo.

**The local web console is removed (spec 273).** `/platform:ui`, `cplat ui` and `cplat platform ui` are gone, and `cplat next` and `cplat needs` show what waits; `cplat ui notify` is now `cplat notify`, with the same options and state. **Action:** change the cron or launchd line to `cplat notify --once --repo-dir <clone>`, update the plugins (`/plugin marketplace update`), and optionally delete `~/.local/state/sdlc-foundry/console/`.

**The 4.x commands, the `app` and `gitops` plugins and the 4.x migration are removed (spec 274).** The tombstones of 5.0 are gone: the 9 commands of `shared` (such as `/shared:doctor`), the 9 of `svc` (such as `/svc:ship`), the 5 of `app` (such as `/app:build`) and the 4 of `gitops` (such as `/gitops:compose`) no longer exist, 27 in all, and so do the `app` and `gitops` plugins. `shared` is 2.0.0 and `svc` is 5.0.0 and keep their agents, hooks and launcher. The 4.x names of `cplat` (such as `cplat ship`) are unknown commands and exit 2. The migration of a 4.x repo and its frozen renderer are removed: `cplat platform update` and `/platform:fleet update` refuse a 4.x repo with one line, change nothing and open no PR. `cplat platform update` removes `app@sdlc-foundry` and `gitops@sdlc-foundry` from `enabledPlugins` of every repo stamped 5.0 or later, and `/platform:doctor` warns while they are enabled. **Action:** update the plugins (`/plugin marketplace update`). Move a 4.x repo in two steps: run `CPLAT_REF=v5.42.2 cplat platform update --migrate` (or `CPLAT_REF=v5.42.2 cplat platform fleet update` for many repos), merge its PR, then run `cplat platform update --migrate` with 6.0; see [the guide](migrating-from-4x.md) and [ADR-054](adr/054-five-zero-interface-and-proved-migration.md).

### Added

**`/instance:rollback` and `cplat instance rollback` roll a component back in one environment (spec 256).** Rolling back used to mean reverting the promotion PR by hand. The new command reads the environment's pin history, pins the version it ran before (skipping versions a rollback moved away from; `--to` picks one) and opens one PR for one or more components. Staging and prod need a reason of 3 or more words. Prod prints a preview and opens its PR only with `--confirm prod`, never merges it and refuses to run unattended. A component with a database gets a warning that the schema is not downgraded. Update the plugins (`/plugin marketplace update`).

**The alert poll can notify Slack, Teams, e-mail or a webhook (spec 257).** An environment's `observability.notify` lists up to three targets (`to`, `secret`, `severity`, `address`). The poll sends one message per change, a firing message and a resolved one to the same targets, retries a failed one for up to an hour and prints `ERROR: notify …` lines without ever printing an address. The address is a GitHub Actions secret named `ALERTS_NOTIFY_…`, never part of `system.yaml`; `/system:set --notify <to>=<SECRET>` adds a target in one PR and prints the `gh secret set` step. A local `cplat system set` (without `--pr`) no longer needs a clean working tree; only `--pr` does. Rendered manifests do not change, and the guide is [ALERTS.md](ALERTS.md). **Action:** only repos that use `notify` run `/platform:update` (the alerts workflow passes the named secrets).

**A component can run on a schedule and renders a CronJob (spec 258).** A scheduled task used to be an external component with a hand-written package. Now a service component takes `schedule` (five cron fields, UTC) and an optional `command` (a list of arguments), and an instance takes `schedule` and `suspend: true`; removing `suspend` resumes the job. The CronJob gets the pod definition of the component's Deployment without ports or probes, never overlaps (`Forbid`), keeps three successful and three failed runs, starts up to 300 seconds late and retries once. `schedule` together with `port`, `probes`, `expose`, `replicas`, `scale`, `metrics` or a provided API is refused at render. `/component:add --schedule "<cron>" [--command "<args>"]` writes the keys, and `/component:set --schedule "<cron>"` or `--instance <env> --suspend|--resume` changes them. `/system:status` shows the last run, its result and whether the job is suspended; smoke skips a scheduled component with a `no URL (scheduled)` line, and a deploy is judged by the pinned image, not by the last run. `/platform:update` is needed only to use the new keys. Update the plugins (`/plugin marketplace update`).

**The dispatcher runs unattended, without a terminal or a desktop session (spec 262).** Headless units and dispatcher model calls now write plan-usage readings from the rate-limit event of their output, so mode `plan` has readings on a host where nobody opens an interactive session; `cplat dispatch plan` and `status` name the origin of the reading in use (`headless run` or `status line`). With no reading at all, one unit runs until the first reading (`plan usage unknown: 1 unit until the first reading`) instead of every start being held. `cplat platform doctor --unattended` checks the five things an unattended run needs (Claude credential, GitHub credential, state directory, notification channel, budget mode), and `cplat dispatch start` exits 1 naming the missing variable (`CLAUDE_CODE_OAUTH_TOKEN` or `GH_TOKEN`) instead of failing in the first unit. See [Run unattended](dispatch.md#run-unattended). **Action:** none for interactive setups; for a server or container, export `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) and `GH_TOKEN`.

**Six `cplat --json` outputs are public and stable** (spec 263). `cplat next`, `cplat needs`, `cplat dispatch status`, `cplat dispatch plan`, `cplat dispatch report` and `cplat runs` print JSON that a tool may read: [Public JSON outputs](JSON-OUTPUTS.md) lists every field with its type, whether it may be null and its meaning, and each output carries `"schema": 1`. A field may be added in any release; removing or renaming one, changing its type or its meaning raises that output's `schema` number and gets a changelog entry that names the output and its new number. A test holds the outputs to the page and the page to the latest release's page, and `cplat platform pr-check` fails a raised number without such an entry. Every other `--json` output stays internal. Nothing changes in the outputs themselves.

**Any script or system can hold a dispatcher item with a reason (#264).** `cplat dispatch hold <item> --reason <text>` stops the dispatcher from starting the item and raises the need kind `hold`; the owner is notified once per item and reason, through the channels of `notify.yaml` (routed like `stuck` unless `events.hold` is set). `cplat dispatch hold <item> --clear` or `cplat dispatch resume <item>` lifts it. The command works without a policy file and without a running dispatcher. Two public JSON outputs gain fields, as additions under `schema: 1`: `cplat needs --json` lists the kind `hold` in `items[].kind`, and `cplat next --json` gains `waiting.entries` (id, kind, object, reason and command of each shown item). See [Public JSON outputs](JSON-OUTPUTS.md) and [the dispatcher](dispatch.md).

**A build can run on another machine: `cplat dispatch claim` hands out a claim, `cplat dispatch build-claim` builds it anywhere and writes an outcome, and `cplat dispatch report-claim` books it on the dispatcher** (spec 265). A claim holds a slot and a lease, books its usage when reported and lands its pull request under the dispatcher's merge lock; `status`, `plan` and `report` show remote slots, expired leases and units with unknown usage as new fields (schema 1 stays), and [Public JSON outputs](JSON-OUTPUTS.md) lists the claim and the outcome documents, each with `Schema: 1`. Repositories that never claim behave as before; the guide is [Remote slots](dispatch.md#remote-slots).

**The mutation check now also runs on the platform's own code (#267).** `cplat spec mutate` mutates the changed lines of `scripts/cplat/**/*.py` for a spec of shape `platform`, as it does for `src/**/*.py` in the Python shapes, and under `--write` it records a red baseline as a setup error in `verification.md` instead of stopping the build.

### Changed

**The slowest platform tests run about four times faster (#1599).** The seam test (`test_178_seam.py`) waited the whole 10 s guard poll after each fake session had already ended, three times per ship; `headless watch` now sees an ended session at once. `platform rules check` scanned test files several times (`promptpins`, `changelogpins`, `spec trace`) and the text and JSON runs in `test_180_repo_rules.py` each scanned the repo again; both share the work now. The two files took 208.6 s before and about 53 s after, with every assertion unchanged.

**Behind the weekly pace, the dispatcher now uses all its slots (#1609).** In `budget.mode: plan` it held itself to 1 running unit whenever the weekly usage was up to 5 points behind the pace line, so ready work waited while the week was under pace. Now, behind the pace, units start up to `slots`; ahead of the pace, at the weekly target and at the 5-hour window stop nothing starts, as before.

**The diagrams on the How it works and Quickstart pages are hand-drawn SVGs (#1632).** The four Mermaid diagrams of How it works (architecture, the `/component:new` sequence, the render path, the request path) and the Quickstart overview were drawn in the browser by Mermaid; they are now SVGs in the style of the other diagrams, readable in light and dark mode, with the same content.

**The cplat test shards are split more evenly, and the shard report shows planned against measured seconds (#1634).** After the longest-first split, `citests.split` now moves or swaps single tests between the heaviest and the lightest shard while that lowers the heaviest sum. Each `shard-N.json` gains `measured_s` (the sum of the shard's measured test seconds) next to `estimate_s` and `wall_s`, and `scripts/check-shards.py` prints planned, measured and wall seconds per shard plus a `balance:` line (slowest shard as a share of the mean, limit 110 %; informational, the exit code is unchanged) and writes them to the timing document.

**"Approve and ship" lands the spec PR in the background while the plan runs (journey 46: 2–3 min per spec step).** `/component:spec` now asks one question: "Approve and ship (Recommended)", "Approve only", "Change an assumption" or "I'll review the file first". "Approve and ship" is one answer and one push: `cplat spec land <id> --detach` publishes and lands the spec PR in the background, and the ship starts at once, without a `cplat next` round or a second question. The ship joins the landing before the build's push, and when the land fails, `cplat next` shows a stopped item for the spec PR. `CPLAT_SPEC_LAND_OVERLAP=0` lands in the foreground as before, and "Approve only" keeps today's path. Update the plugins (`/plugin marketplace update`).

**Main reuses the image and gates of the merged PR's CI run when the trees match (spec 255).** A same-repository pull request in an image shape now pushes both architectures by digest, attests them and uploads an `image-record` artifact. On `main`, a `reuse` job re-tags those digests and reports `quality`, `test`, `security` and `docker` as reused when the merged tree equals the PR's tested tree and the PR changed no workflow, Dockerfile or `.trivyignore.yaml`; otherwise every job runs as before. The dev pin lands about two minutes sooner. The decision lives in the new platform-owned `scripts/image-reuse.sh` ([template guide](templates.md)), and the change reaches existing repos through `/platform:update`.

**The docs site has a client-facing structure, and no reader page is longer than 2,500 words ([spec 260](specs/260-client-facing-docs-site-structure/spec.md)).** The sidebar groups the pages as Overview, Why sdlc-foundry, Get started, Concepts, Scenarios, Guides and Reference; the landing page, the proof page with measured runs, and one canonical page each for the walkthrough, the domain model and the shapes table replace the duplicates, and every URL that moved redirects. `check-docs.py` now fails a page of more than 2,500 words of prose (the landing page: 600), counted without code, tables and comments, and the [style guide](STYLE-GUIDE.md) states both limits. Two long pages are split: the resource types, scaling and upgrades leave the [domain model](DOMAIN-MODEL.md) for [Resources, scaling and upgrades](RESOURCES.md), and the several-clusters steps leave [Clusters](CLUSTERS.md) for [Several clusters](several-clusters.md). Nothing in a repo or a command changes. **Action:** none; update bookmarks to the pages that moved if a redirect is not enough.

**A ship's land that conflicts with `main` goes back to the build instead of stopping (spec 266).** Specs 247, 255 and 257 each stopped at landing because another PR changed the same hand-written file, and a person had to step in. Now `cplat component ship land` sends the run back to the build once: the tasks that touch the conflicting paths are re-planned on top of `main`, rebuilt, verified and landed again, and `cplat dispatch answer` does the same for a stop recorded earlier. A second conflict in the same run still escalates, and `cplat pr wait --merge` outside a ship still stops with "rebase is a human decision" ([ADR-166](adr/166-land-conflict-goes-back-to-build.md)). Update the plugins (`/plugin marketplace update`).

**A targeted cplat test run no longer spends about 20 s seeding the wheel cache when its tests start no uv.** The test run used to hard-link the whole test wheel cache into its own uv cache before the first test. It now puts a `uv`/`uvx` shim first on `PATH` and seeds the run's cache once, on the first uv start of the run, so a run such as `devbox run test-fast -- tests/cplat/test_267_mutation_platform.py` skips the seeding and `cplat spec mutate` rounds get shorter. Runs that start uv find the same warm cache as before, serial and with xdist.

### Fixed

`bootstrap` and `cluster-down` no longer report a rare false `unknown cluster` for a cluster that is in the list: `grep -q` ended the pipe early and `pipefail` failed the writer (SIGPIPE). They now read the list from a here-string (#1548).
Caused by: unknown

- The flaky `test_fast_suite_112.py` render comparison no longer picks up stray `__pycache__` files (#1550).
  Caused by: unknown

A platform test of the hung-test backstop no longer fails on a loaded machine: its under-the-limit case has a wider margin.
Caused by: #1391

**A refused `cplat spec test-diff --defer` names the command, the file and the fix, and leaves no staged revert behind (#1566).** A refusal of a frozen-test change put the file back to its last accepted content in the work tree and the index, so a change that was already committed came back as a staged revert that the next unattended session could not undo (`git restore` is refused there) and tripped over. The refusal now prints the command, the file and the `--approve` fix on the escalate line, and puts a file back only when its change is uncommitted; a committed change stays as it is and the output says so.
Caused by: unknown

- The `service-python` and `library-python` templates wrap the package docstring built from the component description, so a long description no longer fails ruff E501 on the first CI run (#1575).
Caused by: unknown

**A benchmark with `--plugins DIR` runs the component plugin of DIR (#1579).** The benchmark sample repo does not enable the component plugin, so a benchmark that runs `/component:` commands loaded the installed component plugin instead of the one in DIR, and a prompt change in that plugin was never measured. Now the component plugin of DIR is loaded whenever a step of the task runs a `/component:` command.
Caused by: unknown

**The dispatcher removes the worktree and local branch of a unit once its work is on `main` (#1584).** Worktrees of merged units piled up: the cleanup forced the removal of done units only and said nothing. It now removes the worktree of a done unit, and of an escalated or stuck unit whose PR is merged, without `--force`; a worktree with uncommitted changes stays and the dispatcher's report names it.

**Action:** none.
Caused by: unknown

**The build removes an agent's worktree once its branch is merged or set aside (#1585).** Phase 2.4 step 4 now covers a task set aside after a merge conflict as well as a merged one: `git worktree remove` without `--force` (a worktree with uncommitted changes stays and is named in the report), then `git branch -D` of its `worktree-agent-*` branch, so that `.claude/worktrees/` no longer fills up. Plugin `component` 1.36.1.
Caused by: unknown

**`cplat pr wait` and `ship land` see the red shards of a matrix a later run skipped (#1593).** After a title or label change the new run reports its skipped matrix once, under the unexpanded name (`tests (shard ${{ matrix.shard }}/4)`), and the red shard checks of the full run were not read: the wait reported no failure and tried to merge. The expanded checks of the older run now stand in for the skipped matrix, so a red shard ends the wait as RED and nothing is merged.
Caused by: #1474

**A coder subagent in its own agent worktree may read it with `git -C` in unattended units (#1594).** The run allowlist named only the unit's own worktree for `git -C <path> status|diff|log|show`, so a subagent working under `<worktree>/.claude/worktrees/agent-*` had these reads refused. The allowlist now also covers that folder (read-only; a new `git -C *..*` refused rule keeps it inside the unit's worktree); `git add`, `git commit -s`, `git mv`, `git rm` and `mkdir` already ran in whatever worktree the agent works in. A test checks the commands of an agent worktree against the allowlist.
Caused by: unknown

**The weekly retro counts a stop once.** A unit that stops writes a `headless`, a `ship` and a `dispatch` record seconds apart, and the Escalations section added all three. Records of the same repo, spec and reason (the `needs you: <spec> escalated in phase <p>:` wrapper of the headless record is ignored) within five minutes of each other, from different record kinds, are now one stop: the per-cause counts and their week-over-week figures count stops, each reason line reads `N stop(s) in M run(s), <time> waiting`, the time of a stop is its longest record rather than the sum, and the proposals quote the distinct stops. The wrapper no longer lands in the `unknown` cause.
Caused by: unknown

The dispatcher no longer starts a retro draft run for a proposal that any spec on `main` already answers (a done spec too, whatever issue it tracks). A draft run that ends without a pull request because the work is already done or merged now ends as done with that reason, not as an escalation of cause `decision` (#1602).
Caused by: unknown

**A stale git `index.lock` left by a killed command no longer stops a dispatcher unit (#1605).** A command cplat killed on its timeout (for example `cplat validate run`) could leave an empty `index.lock` in the unit's worktree git dir; every later git write failed until a person removed the file, which stopped two units on 2026-12-21. Now cplat removes an empty `index.lock` that no live git process holds right after it kills a command's process group (`cplat quiet`, the task-unit runner), and before each git write of a dispatcher unit (commit, add, merge, rebase and the like). A lock a live git process holds, or a non-empty one, is left alone and reported.
Caused by: unknown

**The dispatcher lands at most `slots` units at once and cleans up detached test runs (#1622).** Every fix unit that was ready to land started its land process, so with `slots: 4` six units ran the local suite together and the host ran out of memory. A unit beyond the bound now waits to land (phase `waits to land` in `cplat dispatch status`). When a unit ends, the `cplat quiet test-fast` runs it started are stopped (the whole process group) and their temporary folders removed; the unit's log names what was stopped.
Caused by: unknown

The dependency audit of the Python shapes (`devbox run audit`, pip-audit on `uv.lock`) honours the accepted list of the image scans (`.trivyignore.yaml`, spec 232): an entry with a CVE or GHSA id, a statement and an `expired_at` after today and at most 30 days ahead makes the audit pass for that id and prints it as accepted with its reason and expiry. An invalid or expired entry fails the audit, and an id that is not on the list is never ignored. `library-python` now ships the repo-owned `.trivyignore.yaml` and `scripts/accepted-cves.sh` too. Repos get it with `/platform:update`.
Caused by: unknown

`cplat quiet test-fast` no longer stops a slow run that still progresses (#1633): the pytest workers are the CPUs shared by the test-fast runs active now (at least 4), a run detached by `cplat headless` is cut off when no test ended for 10 minutes (3 h ceiling) instead of after a flat hour, the platform's own test runs have the 3-minute hung-test watch, and a give-up names the worker count and tests per minute.
Caused by: unknown

**A ship's land takes `main` in for a PR that conflicts before the land starts (#1648).** GitHub starts no `pull_request` run for a conflicting PR, and when `mergeable` still read `UNKNOWN` the land's check wait ended in `NoChecks` and escalated instead of regenerating generated files or sending the paths it cannot settle back to the build (spec 266). The land now checks the conflict locally in that case and takes `main` in as for any conflict; `cplat pr wait` outside a ship keeps its message.
Caused by: unknown

**A pending land re-plan runs before any unit session, and follows a rename on main (#1651).** After `cplat dispatch answer` the headless run started `/component:ship <id> --unit land`, because `land` was the only open unit, and whether `replan-land` ran depended on the session. The supervisor now runs `replan-land` in code before it picks a unit, then starts the reopened units. The owner lookup of a conflicting path also tries the name the path had before main renamed it, so a task that lists the old path is reopened instead of the run stopping with "no task of the plan changed ...".
Caused by: #1592

**A merged spec left at `building` is no longer shipped again (#1656).** A ship could merge its PR while `spec.md` on main still said `building` (and plan tasks were not marked `done`); the dispatcher then started a second run for the merged spec and it held the ship slot. `cplat component ship land` now writes status `done` and every task `done` into the branch before it merges when the verification passed (a signed-off commit, pushed with the PR), and the dispatcher no longer takes a `building` spec whose `verification.md` on main says **Result:** pass.
Caused by: unknown

**The release version reads `breaking` changelog fragments (#1660).** `cplat platform release` worked out the version from commit subjects and the versions table only, so a `breaking` fragment still proposed a minor release. A `breaking` fragment now makes the next version a major one and the dry run names it; `--version` below the needed major is refused with that reason; `release-check.py rows` fails a fragment of another kind whose text starts with "BREAKING" and names the `<id>-<slug>.breaking.md` file to use; and a major dry run warns about places that still promise a removal in that version ("removed in 6.0").
Caused by: unknown

**A headless run no longer stops as "no progress" while the ship state moves on (#1661).** The stall check counted only a checkpoint commit of the unit a session was started for, or a moved branch head. A session of the unit `land` that finished a land re-plan, and moved the ship state to the phase `pr`, still counted as a stall, so the run escalated after two such sessions. A session that changes the phase of the ship state now counts as progress, whichever unit it was started for; two sessions that change neither the head nor the phase stop as before.
Caused by: unknown

**"Show the log" prints the log path in one piece (#1666).** `cplat next --show log:<item>` broke a path wider than 80 columns in the middle of the file name, so it could not be copied. An absolute path now stays whole, on the line of its label.
Caused by: #823

**`cplat quiet ci` has a temp folder of its own and shares the test workers.** It runs with a `TMPDIR` that is removed at the end (also when stopped) and registered for the unit's end, counts as a live run for the worker budget of the others, and `scripts/ci-local.sh` takes its pytest worker count from `TEST_FAST_WORKERS` (`auto` only without it). A cplat test suite started without `cplat quiet` keeps its `uv-*.lock` files out of the shared temporary folder.
Caused by: unknown

## [5.42.2] - 2026-12-19

### Fixed

**`cplat spec test-diff --defer` accepts a frozen-test fix that the person's answer approves by naming the file (#1408).** The defer check looked for the file only in the escalation's reason and questions, and only after a stop of cause `decision`: an answer that named the file itself (`Defer-approve test_x.py …`) after a stop that did not, or after a stop of another cause, was refused with "no answer names this file", and a restarted unit, which has no resumed answer, never saw the approvals `cplat dispatch answer` records in the spec's Changelog. Now an answer that names the file by path, file name or `path:line` counts, the committed spec's `answer to the stop of … approved by the user` lines are read too, and the newest answer about the file decides: one that rejects the change (`no, do not apply …`) is no approval and the refusal says so. A bare `yes` still counts only for a `decision` stop whose reason or question named the file, and every other rule of the check is unchanged.
Caused by: #1381

**Unattended unit sessions let coder and diagnose subagents read the worktree with `git -C <worktree> status|diff|log|show`, and the agents go on after a refused read (#1531).** A unit session refused `git -C <worktree> status` and `sed -n …`, which nothing allowed; the subagent retried the same form, gave up with "Bash denied, changed nothing" and the unit escalated. Now the run allowlist grants `git -C` with the unit's own worktree path for `status`, `diff`, `log` and `show` (no other path, and `--output` stays refused), and the coder prompts of `svc`, `svc-go`, `svc-java`, `svc-ts`, `svc-dotnet` and `web` and the shared diagnose agent run commands from the worktree without `cd <dir> &&` or `git -C`, redo a refused read with the Read or Grep tool and go on, and escalate a refused write or test command. `sed` stays outside the allowlist, because its `-i` flag forms and `w`/`e` commands cannot be refused by a rule. Update the plugins (`/plugin marketplace update`).
Caused by: #379

**The dispatcher loop restarts with new platform code without leaving one more waiting `uv run` behind each time (#1546).** The self-restart when the platform checkout moved re-executed the loop as `uv-script.sh`, a new `uv run`, while the `uv run` that started the loop kept waiting for it: every restart nested one more waiting process (24 after a week, about 500 MB). Now the loop re-executes its own Python in place while the requirements of `cplat.py` (its `# /// script` block) are unchanged, so exactly one `uv run` stays above the live loop however often it restarts; when the requirements changed, the loop starts a fresh loop detached in a new environment (output in the dispatcher's `logs/loop.log`) and ends, so its old `uv run` ends with it. The lock is released before the new loop takes it, and SIGTERM/SIGINT still stop the loop without a restart. **Action:** a loop that already has such a chain keeps it until it is stopped once: pause, wait until no unit runs, send SIGTERM to the loop's pid (the first line of its `loop.lock`; the waiting parents end with it), then start it again and resume.
Caused by: #1124

**The plugin manifests no longer publish the maintainer's e-mail address, and the observability agents point to the alert rules the platform has (#1549).** Every `plugin.json` and the marketplace catalog now carry the author's and owner's name only. The observability agents of every service and web shape said that the platform generates no alert rules and proposed `PrometheusRule` YAML; they now point to the per-environment `observability.rules` in the system repo's `system.yaml`, with the built-in `ServiceDown` rule ([spec 092](specs/092-firing-alerts-become-issues-in-the/spec.md)). The Go and Java templates no longer promise "a default PrometheusRule" in the `needs_observability` question (what renders is unchanged), the Value page gives the measured `cluster-up` time from the baselines (about 2.5 minutes) and the Compare page says when its sdlc-foundry column was last checked. Update the plugins (`/plugin marketplace update`).
Caused by: unknown

## [5.42.1] - 2026-12-18

### Fixed

**A person's answer given with `cplat dispatch answer` now lets the resumed unit defer the frozen test fix it approved (#1505).** The answer was written only into the spec's Assumptions and the unit file, while `cplat spec test-diff --defer` looks for it in the resumed ship run, so an approved fix was still refused with "no answer names this file". The dispatcher now starts the answered unit with the person's answer, the resumed ship records it, and the defer check accepts the file the stop named; a file the stop did not name is still refused, and a unit never inherits an answer from the dispatcher's own environment.
Caused by: #1381

**The red check of a later spec judges only its own tests, and a build can no longer change an approved spec's criteria (#1512).** On the first build of API spec 002 in journey 50, 16 unchanged, passing tests of the built spec 001 shared `tests/test_tasks.py` with 002's new tests; the red check judged them as wrong passes, the freeze gate refused, and the build "fixed" it by adding a `(guard)` criterion to the approved spec 002 and retagging spec 001's tests to it, which broke spec 001's trace. Now a first build judges each test by its own criteria: a test that names only another spec's criteria, or names none and is unchanged since the branch's fork point, prints `passes (not judged: no criterion of <spec>)` (a failing one is a `regression`). `cplat component build tests <id> --red` prints, `cplat component build reviewed` and `cplat component ship pr` refuse, when an approved spec's active criteria differ from the fork point without a new `approved` Changelog bullet (added, changed, removed, a `(guard)` mark), or when a changed test file leaves another spec's criterion named by no test.
Caused by: #1275

**A system ship no longer answers a stop that only the person can settle, never answers the same stop twice, and a repo no longer lands a branch that takes the last test from a criterion of a built spec (#1513).** The driver resumed a repo with the suggested answer to a frozen-test approval (`cplat spec test-diff --approve`) ten times in 17 minutes; every repo session refused it, and the repo then merged with an earlier spec untraced. A stop that names a person-only step (a test-diff approval, a spec approval or amendment, a refused `--defer` no answer can let through) is now held for the person, and the coordinator asks once. A stop that comes back after an answer is held too. A refused `--defer` suggests an answer only when one can let the file through. `cplat component ship land` escalates instead of merging when the branch leaves a criterion of a built spec without a test that `origin/main` still has.
Caused by: #1009, #1381

**The red check calls a missing repo module failed in a fixture, and a keyword the repo's code does not take yet, missing behaviour (#1515).** Spec 254's tests load their module with a helper that calls `pytest.fail("… does not exist yet")` on the `ModuleNotFoundError`, inside a fixture; `cplat quiet test-fast --red` recorded only the `Failed` and labelled every failure in pytest's setup phase `test error`. The injected plugin now records the import error a failure was raised from (unless `raise … from None` hides it), so a missing own module is missing behaviour in setup as in the test, and a missing third-party package stays a missing dependency. A `TypeError: f() got an unexpected keyword argument` where `f` is the repo's own non-test code is missing behaviour too; the same error on a test helper, a broken fixture and a typo in the test stay `test error`. The web (vitest) red check was not affected: it labels every failed test missing behaviour.
Caused by: unknown

**A detached `cplat` wait under `cplat headless` no longer dies with its caller at the Bash limit (#1516).** A unit's `cplat component ship land` ran the local CI (16 min) and re-read the CodeQL alerts; Claude Code moved the call to the background at 10 minutes and stopped it 10 minutes later, which killed the detached land too, so its result was lost. Now the caller leaves after 9 minutes with `TIMEOUT: … still runs detached … run the same command again` (exit 2); the detached wait runs on, the same command follows it or prints its result once it ended, and the next session is told its result as before.
Caused by: #781

**A coder treats a refused Bash command as that one command refused, not as a reason to stop (#1517).** A dispatcher unit runs `claude -p --permission-mode acceptEdits`, which refuses commands outside the run allowlist (heredocs, brace expansion, `git -C`, `sed` pipelines); in spec 248 one coder met a few refusals, reported "every Bash call denied" and stopped, while the next coders worked around the same refusals. The coder prompts of `svc`, `svc-go`, `svc-java`, `svc-ts`, `svc-dotnet` and `web` now say a refused Bash call blocks that one command: use Read, Grep, Edit or a plain command, never stop or escalate. Update the plugins (`/plugin marketplace update`).
Caused by: unknown

**An answer given with `cplat dispatch answer` no longer sends a spec approved on the unit branch back to draft (#1523).** The answer compared the spec's criteria with those on `origin/main`, so a spec amended and approved on its unit branch but not landed yet went back to approval on every answer, and the approval never stuck. The answer now compares with the spec as it was before the answer (the worktree's HEAD, or the file when it holds a `cplat spec approve` not committed yet), keeps the status when no criterion changed and commits the approval with the answer; an answer that changes a criterion still goes back to draft.
Caused by: #823

**`cplat` tries a `gh pr create` again when GitHub answers with a 5xx or the network drops (#1524).** In journey 50 GitHub refused every PR creation with HTTP 500 for about 7 minutes and the person had to reply three times. Now the create runs again for up to 10 minutes (one line per wait), and before each new try cplat looks up the open PR of the head branch and uses it, since a refused create may have made it. A 4xx stays final.
Caused by: none

## [5.42.0] - 2026-12-17

### Added

**`cplat system new` and `cplat component new` say how long each step took (#1507).** Journey 49's `system new` ran 3.0 min against 35 s the journey before, and nothing in its output showed which step was slow. Each repo's line now ends in `took 104 s (slowest: devbox install 97 s, git push 4 s, protecting main 1 s)`, with the copier render and each template task (such as `devbox install`) timed apart, `system new` adds one `all: took … s (slowest: …)` line over every repo and the compose step, and `--json` carries every step with its seconds under `timings`.

### Fixed

**The coordinator answers a sentence with no new target from the state, starts no step it only offered, and no order to take suggested answers approves a spec (#1501).** In journey 49, "build it and get it running in dev" came after spec 001 already ran in dev; the coordinator read it as the database it had only offered in its last report, wrote a system spec for it, asked "Dev data" and "Approve" in one question, took the suggested answers under the person's order for repo-spec questions, approved and landed the spec and started the planner. Now `/system:spec` and `/component:spec` stop on a feature the person did not name and answer from the state, ask the approval in a question of its own, and their approval rule says an order to take suggested answers never approves a spec; the gitops-app `CLAUDE.md` has a section "Do what the sentence names" with the same rules. Approval stays a prose rule: no tool can tell a suggested answer from the person's own words. Update the plugins (`/plugin marketplace update`) and run `/platform:update` in a gitops-app repo.
Caused by: unknown

## [5.41.2] - 2026-12-16

### Fixed

**`cplat pr wait --merge` ends as merged when GitHub merged the pull request during the wait (#1488).** A pull request that
GitHub's auto-merge (or a person) merged while its checks ran was behind `main` by its own squash commit, so the wait merged
`main` into the merged branch, pushed it and failed with "GitHub does not show the pushed head … run the land again". The land now
reads the pull request's state before it updates or merges the branch: a merged pull request ends the wait as merged (exit 0, with
its merge commit), and nothing is pushed to its branch.
Caused by: unknown

**`cplat system wait` waits out Argo CD's health error on a new CloudNativePG `Cluster` that has no status yet (#1489).** Right
after the first sync, Argo CD's health check for the `Cluster` failed with the `ComparisonError` "attempt to index a non-table
object(nil) with key 'phaseReason'" until the operator wrote the status, and the wait ended `RED:` at once. A health-script error
on a resource without a status now waits like `Progressing` and turns `RED:` only if it lasts five minutes (or until the timeout,
when that comes first); every other `ComparisonError` without a network cause is still `RED:` at once.
Caused by: unknown

**The red check runs on the website and on every Go, Java, .NET and TypeScript repo, not only on pytest (#1490).** `cplat component build tests <spec> --red` printed `none: test-fast does not run pytest` there, so the new acceptance tests were never proven to fail before the code. It now prints `cplat quiet test-fast --red -- <files>` wherever test-fast hands vitest, go, maven or dotnet to `scripts/gate.sh`; the run selects the files the runner's way, reads its report (vitest JSON, go `-v` lines, surefire XML, dotnet console lines), classes each test (`missing behaviour`, `passes`, `test error`; a test that does not build because a module or symbol is missing is `missing behaviour`) and writes the same record, so the tests freeze only after a passing red check there too. No template change: existing repos get it without `/platform:update`.
Caused by: unknown

**`cplat component ship land` lists the open code-scanning alerts of a PR whose CodeQL check is red (#1493).** GitHub lists a new analysis's alerts by PR only some time after the check turns red, so land said "no open alert on the PR" and the ship escalated without naming the alerts. Land now reads the alerts by `pr=<n>` again for up to three minutes, marks each alert whose rule and path are open on main too, falls back to the check run's annotations (path, line, message) when GitHub still lists none, and tells the session to restructure the code, commit, push and land again, never to dismiss an alert. Unit sessions still cannot call the code-scanning API; cplat reads it for them.
Caused by: unknown

**An unattended unit can move files with `git mv` and create directories with `mkdir` (#1494).** The run allowlist of headless ship and build sessions had `git rm` and `git add` but neither `git mv` nor `mkdir`, so a plan task that moves a file stopped at "requires approval" and the unit escalated. The allowlist now has `git mv` and `mkdir`; `git mv -f`/`--force` and a `mkdir` of an absolute path, a home path, a path with `..` or a variable stay refused, so a unit moves and creates paths only inside its worktree.
Caused by: unknown

## [5.41.1] - 2026-12-15

### Fixed

**A docker job that fails only while writing the GitHub Actions cache no longer stops a merge (#1480).** The service and website templates' docker jobs export the build cache with `ignore-error=true`, so a failed cache write (`error writing layer blob: not_found`) leaves the built image green; run `/platform:update` to get it. `cplat pr wait` counts such a failure as transient and reruns the job once, also in repos not yet updated. `cplat next` asks a GitHub source that failed or did not answer within 20 s once more before it leaves its items out, so a red release follow-up PR is not missed on a flaky network.
Caused by: unknown

**Two quick PR edits no longer deadlock the platform CI (#1482).** Two `edited` (or label) events on the same head
started two meta runs in one concurrency group: the second waited behind the first, and the first one's ci-success took
that pending run with no jobs for the commit's full run and waited on it until its 150-minute timeout. A meta run is now
named `meta (<action>): <title>` from the moment it is queued, and `scripts/ci-meta-success.py` never takes a run so
named for the full run; a newer meta run also cancels the older one of its commit (its ci-success still finishes, and
`cplat pr wait` counts the newest run that was not cancelled).
Caused by: #1474

## [5.41.0] - 2026-12-14

### Added

**A cluster repo can install LGTM and checks which systems need it (#246).** `lgtm` is now an allowed name in `operators` of `cluster.yaml` and in the per-cluster exception file; render writes `operators/lgtm.yaml` and its manifests, or nothing when it is declared external. `devbox run check` fails when a registered system has an environment with `observability: {ui: lgtm}` on a cluster that neither lists nor declares `lgtm`. Anyone who reaches the cluster's Gateway with the Host header `grafana.localhost` reaches Grafana, so declare LGTM external on a shared or public cluster. **Action:** update the plugins (`/plugin marketplace update`); the `cluster` plugin is now 1.9.0. To replace an LGTM extra, see [the cluster guide](CLUSTERS.md#extras).

### Changed

**A plan whose tasks can only run in order is built in one session (spec 253).** An unattended ship or build started one headless session per plan task, each with its own cold start and briefing, even when the tasks had to run one after another: in journeys 45 and 46 the second of two dependent tasks took 2.7–3.0 minutes for 0.9 minutes of coder work. Now a plan of at most 2 tasks, or a chain of tasks none of which is `parallel_safe`, is one unit `task:<id>,<id>` whose session builds the tasks in order, marking each done in a commit, so a later session (also after an escalation) starts at the first open task. Plans with independent tasks keep their `task:` and `batch:` units ([spec](specs/253-one-session-per-task-chain/spec.md)). Update the plugins (`/plugin marketplace update`).

### Fixed

**A label or title change no longer runs the full platform CI a second time on the same commit (#1469).** Opening a PR with `no-spec` fires `opened` and `labeled`, and since #1456 both ran every job, so the cplat shards and template smokes (Java among them, with its Maven Central 429s) ran twice. An `edited`, `labeled` or `unlabeled` run now re-checks only spec-required and the PR title; its ci-success waits for the full run of the commit and fails when one of that run's jobs failed. `cplat pr wait` takes a check the newer run skipped from the older full run, reruns that run's transient failure, and then reruns the label run's ci-success that judged it.
Caused by: #1456

**A dev or staging pin PR runs CI once (#1470).** On a gitops repo whose `main` requires status checks (every public system), `pin-dev` and `pin-staging` ran CI three times per pin PR: their own CI run, then a refused merge, a dispatched CI run on the pin branch and the approved held PR runs. The pin job now reads `main`'s required checks (branch protection or a ruleset); when there are some, it skips its own CI, starts the PR's checks once right after opening the PR (approving the held runs on a public repo, dispatching `ci.yml` on a private one), waits for exactly those checks and merges; a failed check leaves the PR open with a comment as before. A repo without required checks still runs CI in the workflow and merges. **Action:** run `/platform:update` in each gitops repo.
Caused by: #376

**Three small retries at every journey's spec and ship steps are gone (#1471).** `cplat spec priority --propose` refused the reason the coordinator passes (`normal feature`, `normal feature: <detail>`) and wanted exactly `P1: normal bug or feature`; it now takes the bare phrase, or a lead-in whose words belong to one phrase of the level, and stores the canonical `<P>: <phrase>` (a phrase of another level is still refused). The hand-over at the end of `/component:ship` and `/system:ship` now runs `cplat next --json --until dev`: the request went to dev, so a staging or prod promotion or a release is no longer asked there and shows as a `next:` line under the screen (`/platform:next` still asks it). `cplat platform runs agent <role>` (a role where the subcommand goes, as in `agent reviewer --model-id sonnet`) records like `agent spawned <role>` instead of a malformed call that marked the run's agent metrics incomplete. Update the plugins (`/plugin marketplace update`).
Caused by: none

## [5.40.4] - 2026-12-14

### Fixed

**A restore to latest has the newest writes, or says it does not (#1460).** `cplat resource restore --to latest` reported success for a copy that had none of the writes of the last few minutes: they were still in a WAL segment the database had not archived yet (`archive_timeout` 5 minutes). Now a restore to latest, or to a time after the newest archived WAL, first switches the WAL segment on the running database's primary and waits up to 3 minutes until it is archived. After the restore it compares the copy's WAL position with that switch point: a copy that falls short fails with `restore incomplete`, naming both positions. When the source cannot be reached, a `WARNING` says the copy has only the WAL archived so far.
Caused by: #249

**`cplat spec deferred restore` takes back only the change the reviewer flagged (#1461).** A deferred approval of a frozen acceptance test file can hold two changes, for example an approved fix in one test and a looser bound in another. Restore wrote the whole last accepted file back, so the approved fix was lost too and the run escalated a second time. Now it puts back only the changes in the tests the finding names (by test name or by a criterion id of the test), keeps the others, records them again as a deferred approval and prints what it put back and what it kept. When the changes cannot be told apart (a change outside every test, one change across a flagged and an unflagged test, a file changed after the deferral, or a finding that names no changed test), the whole file goes back as before and the output says why.
Caused by: #1381

**A suggested escalation answer never loosens a bound an acceptance test takes from the spec or the system contract, and the Python tester polls another session's database activity outside its own transaction (#1462).** A unit escalated two questions and the system ship resumed with both suggested answers, one of which raised AC-002.3's 5.0 s limit to 6 s although the web UI needs the 503 within 5 s; the acceptance test itself polled `pg_stat_activity` inside the transaction holding the lock, where Postgres freezes that view, so it could never pass. Now `cplat component ship escalate` refuses a question whose suggested answer loosens such a bound (suggest fixing the code, or the test's mechanics with its assertions unchanged; name the loosening only as an alternative that changes the contract), the system ship treats such a suggestion as none (it asks the person or holds the repo and shows it as a contract change), and the svc tester polls from a connection outside any transaction. Update the plugins (`/plugin marketplace update`).
Caused by: none

## [5.40.3] - 2026-12-13

### Fixed

**An unattended ship no longer asks the person when a reviewer `SMOKE` finding names a frozen acceptance test (#1452).** The build had the tester tighten the frozen test; `cplat spec test-diff --defer` refused the change, and the revert `git checkout -- <file>` was denied headless, so the run escalated. Now `cplat platform runs agent smoke` prints a `frozen acceptance test` line for such a file: the build leaves it, and the PR lists the finding as a follow-up. A refused `--defer` also puts the file back to its last accepted content itself (work tree and index), so no raw git command is needed. Update the plugins (`/plugin marketplace update`).
Caused by: unknown

**Python services ship a database-outage proxy for tests, so an outage test behaves the same on macOS and Linux CI (#1453).** Agents wrote their own TCP proxy for "answers 503 while the database is down" criteria; one that only closed its listening socket kept accepting a connection on Linux, so the tests passed locally and failed in CI. The service-python template now renders `scripts/outage_proxy.py` (platform-owned, refreshed by `/platform:update`): `OutageProxy.for_url(dsn)` forwards to the database, `cut()` resets live connections and refuses new ones, `restore()` serves again on the same port. The Python tester uses it instead of writing a proxy. Update the plugins (`/plugin marketplace update`) and run `/platform:update` in existing service-python repos.
Caused by: none

**A pull request opened with a label no longer cancels its own first CI run (#1455).** Opening a PR with `no-spec` (as `cplat pr open --no-spec` does) fires both `opened` and `labeled`, and both runs shared one concurrency group, so the second cancelled the first and its red `ci-success` blocked the merge until someone reran it. Label changes and title edits now run in their own group per head commit and cancel nothing; a newer push still cancels the older run.
Caused by: #128

## [5.40.2] - 2026-12-13

### Fixed

**A ship's deploy takes main's newer green commit when the merged build's main CI is red and main was fixed forward (#1444).** When the merge commit's main CI failed (a flaky test) and a later commit on main that contains it passed, `cplat component ship deploy` (and the component ship inside a system ship) still checked only the merged build and refused, so a resume after the fix refused again until someone reran the old CI. Now the deploy takes the newest commit on main that descends from the merged build and has a green main CI, records it as the run's build, pins that image and says so in one line; it still refuses when main's head is red or no newer green commit exists. The environment section of an issue `cplat` files lists the plugin versions the repo runs (its own project install, else the user-wide one) instead of the first entry of `installed_plugins.json`, which could be another project's older install.
Caused by: #128

**New web-nextjs repos wait for hydration in e2e and smoke tests, and the web tester asserts effect-set state asynchronously (#1445).** Agent-written tests raced: a unit test checked focus right after render although a `useEffect` moves it (green on the PR, red on main CI), and a dev smoke test submitted a form before React hydrated, so the browser did a native submit and created nothing. The template's root layout now sets a `data-hydrated` marker on `<html>` in an effect, `e2e/hydration.ts` offers `gotoHydrated(page, path)` that waits for it, the example smoke and e2e tests use it, the example unit test asserts the marker with `waitFor`, and the repo's `CLAUDE.md` and the web tester (web plugin 0.9.2) name both rules. Existing repos keep their `app/`, `tests/` and `e2e/` files; copy `app/_components/hydration-marker.tsx` and `e2e/hydration.ts` from the template to adopt it. Update the plugins (`/plugin marketplace update`).
Caused by: unknown

Templates: the secrets scan also skips passwords of one to four characters (`user:pw@`, `u:p@`), which a test writer uses as throwaway values and a real secret never is; the placeholder words stay, and a longer value is still reported. Shipped baselines carry the same filter.
Caused by: #1442

## [5.40.1] - 2026-12-13

### Fixed

**A placeholder credential such as `postgresql://user:pass@host:5432/postgres` in a spec no longer fails the secrets scan (#1438).** The templates' `secrets-scan` and `secrets-baseline` recipes skipped only `postgres`, `password`, `test`, `unused` and `changeme`, so an architect's plan.md with `user:pass@` failed the scan; once baselined, every edit that moved the line made the detect-secrets hook rewrite the baseline again. The anchored `--exclude-secrets` list (and the shipped `.secrets.baseline.json` filters) now also holds `pass`, `passwd`, `pwd`, `secret`, `example`, `dummy`, `placeholder` and runs of `x`; a real value such as `pass123` is still reported, and `docs/specs/` stays scanned. The architect now writes example connection URLs without credentials. **Action:** run `/platform:update` in each repo to take the new recipes and baseline filters; update the plugins (`/plugin marketplace update`).
Caused by: #1427

Unattended runs no longer start with a Claude Code warning about the refused rule `Bash(git push * <default>:*<default>*)` (#1440). Its `:*` sat before the end of the rule, where Claude Code reads it as a plain wildcard and warns. The rule was redundant: `*:<default>`, `<default>:refs*` and `*:refs/heads/<default>` refuse the same pushes, and spec 206's must-refuse sample is still refused.
Caused by: unknown

## [5.40.0] - 2026-12-12

### Added

**CI and the dispatcher authenticate with a GitHub App instead of personal tokens (#242).** `cplat platform app setup` creates the App once; it replaces `GITOPS_TOKEN`, `SERVICE_REPOS_READ_TOKEN`, `ALERTS_TOKEN`, `SYSTEMS_TOKEN` and, for private release-asset wheels, `PACKAGES_READ_TOKEN`. GitHub Packages registries (npm, Maven, NuGet) keep `PACKAGES_READ_TOKEN`. Dispatched runs get a short-lived token limited to their repo and gitops-app; a unit push that changes `.github/workflows` is refused. **Action:** run `cplat platform app setup`, set the variable `PLATFORM_APP_ID` and the secret `PLATFORM_APP_PRIVATE_KEY` in each repo, run `/platform:update` in consumer repos, then delete the old secrets that `cplat platform doctor` warns about with `gh secret delete`. The token path keeps working until then.

**`/system:set` changes several environments in one PR, and `cplat system wait` takes `--env` more than once (spec 251).** `cplat system set` takes one `--env` group per environment, so one call makes one PR and prints one wait for the environments that run an app; `cplat system wait` takes `--env` more than once under one deadline, and `/system:set` makes one set call and one wait.
Caused by: unknown

### Changed

**`cplat next` no longer asks "Try again?" when GitHub fails or is slow (#1428).** A GitHub source that failed or missed its 20 s limit added a "Could not read GitHub. Try again?" question, and `Your part` said to check what is missing; in journey 41 two such rounds after the release cost 2.6 minutes. The screen now shows what the local state and the other sources gave, with one line naming what could not be read, keeps the questions of what was read (a running build's watch question too), never says "Nothing is waiting", and exits 0; the next call reads GitHub again. The sources were already read in parallel and the 60 s total limit stays.

**The build's mutation check runs while the reviewer reviews, not after it (#1429).** In journey 41 phase 4 ran the reviewer (1.6 min) and then `cplat spec mutate` (1.5 min) one after the other. `/component:build` now starts `cplat spec mutate <id> --start` before it spawns the reviewer: a detached run mutates a temporary git worktree of HEAD, so the files the reviewer reads are never mutated, and saves its result in the git dir. `cplat spec mutate <id> --write` after the review waits for that run and writes its result into verification.md (then the secrets scan, as before); when there is none, or a fix round committed since, it runs in place as before. The check stays report only with the same budget. Update the plugins (`/plugin marketplace update`).

**A database backup now brings its database up in that environment before any component runs there (spec 250).** Until now a `backup` on an in-cluster database rendered nothing in an environment where no component used the database, so prod got its database and backup chain only with the promotion. The backup PR now renders the database instance, its backup bucket and the backup chain in that environment, byte for byte what a running consumer gets, so the promotion waits only for components. `cplat resource backup <db> --env <env> --off` is refused on an instance that exists only because of its backup, because the stateful addons are never pruned and the database would keep running unmanaged. `cplat system wait` and `cplat cluster wait` print a `TIMES:` line after the verdict with the seconds each app took to become healthy, and the run record's wait entry keeps them as `apps`. No migration: an existing system with a backup on a database no component uses in that environment gets the database on its next render. See the [backup guide](BACKUP-AND-RESTORE.md).

**`cplat system release wait` ends once tags, images and issues are done, and each follow-up PR merges in the background (#252).** Journey 41 spent 2.3 of 3.9 minutes of a release waiting for the follow-up PRs. The result table now shows `merging (log …)` or `not merged: …` per component, `cplat next` shows a red follow-up with a retry, and a new release skips a component whose follow-up is still open. `/system:release` prints the result and hands over with `cplat next --json` without waiting for or rerunning a follow-up PR itself. Update the plugins (`/plugin marketplace update`).

### Fixed

Under `cplat headless`, `cplat quiet test-fast` now runs detached like the other long waits, and the detached run is capped at one hour instead of 9 minutes, so a platform spec whose change selects the whole suite verifies unattended (#1414).
Caused by: unknown

**`cplat platform app setup` takes the manifest code only with its own `state` (#1423).** The local `/callback` server on `127.0.0.1` accepted any request during the 10-minute wait, so another local process could hand in its own manifest code. The callback now compares the run's `state` (constant time); a missing or wrong one gets HTTP 400, a stderr line, and the run keeps waiting for GitHub's.
Caused by: #1423

**A stale empty git `index.lock` no longer stops a build (#1425).** An empty `index.lock` left in a task worktree by a killed git stopped `cplat component build merge` with "Unable to create '…/index.lock': File exists" until a person deleted it; only the dispatcher's own git calls cleared such a lock (#1155). Every git call cplat runs now removes a lock that is empty, older than 60 s and open in no process (`lsof`; without `lsof`, while no git process runs), logs one line and runs the call once more; a non-empty, fresh or held lock stays.
Caused by: none

**`secrets-baseline` and `secrets-scan` skip the same files, and well-known placeholder passwords no longer count as secrets (#1427).** The baseline refresh scanned the contract files and the answers file that the scan skips, so their hashes came back as new entries on every refresh, and test or local database URLs such as `postgresql://postgres:postgres@localhost/app` failed the scan until the baseline was edited by hand: in journey 41 that cost five extra `validate run`s. Both recipes in every template now pass one `--exclude-files` set and `--exclude-secrets '^(postgres|password|test|unused|changeme)$'`, which drops only a secret that is exactly one of those words, and a refresh keeps the `is_secret` audit marks. **Action:** run `/platform:update` to get the new recipes; the repo's own `.secrets.baseline.json` stays and picks up the filters on its next refresh.
Caused by: unknown

**`cplat system new` and the gitops repo's CLAUDE.md say to start the local cluster in the background right away (#1431).** The next step read "merge the pull request; then `devbox run cluster-up`", so in journey 41 the coordinator ran the 193-second start in the foreground while the compose and expose PRs could have been merged. The next step now says to start `cluster-up` as a background command at once, merge and expose meanwhile, and wait for it before anything needs the cluster (`/system:ship`, `cplat system wait`, smokes); the gitops template's CLAUDE.md and the quickstart say the same.
Caused by: none

**`/component:spec` and `/system:spec` cut the spec branch from a freshly fetched `origin/main` (#1433).** The commands ran `git checkout -b` on the local main, which in journey 41 did not yet have a pin PR merged on GitHub 30 seconds earlier, so `cplat spec land` found the spec PR behind main, updated it and waited for its checks a second time. `cplat spec new --branch <prefix>` (also with `--from-plan`) now fetches origin and creates `<prefix><spec_id>` from `origin/<default>` (from HEAD when there is no origin or the fetch fails, and says so); the spec commands use it instead of `git checkout -b`. Update the plugins (`/plugin marketplace update`).
Caused by: none

## [5.39.0] - 2026-12-11

### Added

**The pre-freeze check runs the repo's test-file rules over the acceptance tests a build changed (#1301).** Stray `# interface:` marks, short reasons and changelog globs in new acceptance tests used to freeze and break meta-tests only after merge (2026-W49 retro, #1280). In the platform repo, `cplat component build tests <id> --red` now prints one `rules: <rule> <file>:<line>: <fix>` line per finding of the four test-file rules (`sentence-pin`, `short-interface`, `stray-interface`, `changelog-glob`) plus an `on escalation:` line, and `cplat component build reviewed` refuses while one remains. Findings go back to the tester in the red check's 2 rounds and escalate with cause `code` after that. `cplat platform runs agent tester --rules-finding '<rule> <file>:<line>'` records each one, and `runs report --agents` counts it. Other shapes are unchanged. See [ADR-154](adr/154-repo-rules-judge-acceptance-tests-before-freeze.md). Update the plugins (`/plugin marketplace update`).

**Unattended runs settle a code-scanning false positive by restructuring once or dismissing it with a recorded reason (#241).** A red code-scanning check used to stop the run with no alert details, because the session could not read the alerts. Now the failure summary lists each open alert (`alert #<n> <rule> <severity> <path>:<line>`), each alert gets one restructure round, and then `cplat` dismisses what is left only for test files and for four clear-text rules in production code below critical severity (at most 5 per run, all or nothing); anything else escalates with the alert details. Every dismissal is written to the PR body and the run record and can be undone with `cplat component ship reopen-alert <owner>/<repo> <number> --run <run id>`. The run's sessions can no longer call `gh api *code-scanning*`. Update the plugins (`/plugin marketplace update`); the `gh` login of an unattended run needs permission to read and dismiss code-scanning alerts (see the unattended delivery guide).

**`cplat platform doctor` reports secrets and variables that are set but never reach CI ([spec 243](specs/243-doctor-reports-secrets-that-are-set-but/spec.md)).** GitHub Free accepts an organization secret shared with a private repo and then delivers an empty value to its workflows, so a name could be `set` in the doctor and still fail a later run. The daily `tokens` run now prints `<NAME>: delivered` or `<NAME>: not delivered` for each secret and variable the repo needs (booleans only, never values). The doctor reads the newest run's log: a run at most 7 days old gives an OK row (delivered) or a FAIL row (set but not delivered). An organization secret on a private repo of a free organization fails without a run. Without a fresh result the row warns `delivery not checked since <date|never>` and names `gh workflow run tokens -R <owner/repo>`; the doctor starts no run. **Action:** run `/platform:update` to get the extended `tokens` workflow, and replace `cplat-tokens.yml` in the run store with the new asset.

**A hand-written `docs/roadmap.md` groups a repo's goals into Now, Next, Later and Done, and the specs under them follow it (#245).** `cplat roadmap` shows each goal with its specs and how far they are, `cplat spec new --roadmap <item>` and the `roadmap:` front-matter field tie a spec to a goal, `cplat spec check` validates both, the dispatcher puts Now and then Next specs after `label:p0` and `label:bug` items (the `roadmap` rule in `priority`), and `cplat next` lists the next system spec of a Now goal first. Without a roadmap file nothing changes. See [planning with a roadmap](planning-with-a-roadmap.md). Update the plugins (`/plugin marketplace update`).

### Changed

**A detect-secrets hit is found in the step that wrote it, not at the pre-push `ci` (#1386).** In journeys 38–40 a fake database URL in a test (`postgresql://user:pass@localhost/…`) or in `verification.md` turned red only at the final gate, and each build then lost one to five minutes on extra `validate run`s and red pre-push `ci` runs while the baseline was refreshed. Now `cplat validate run` still runs the repo's `secrets-scan` when an earlier check is red (a task whose acceptance tests stay red until a later task lands gets its secrets scanned too; the run stays red), `cplat spec mutate --write`, the step between the reviewer and the commit of `verification.md`, runs `secrets-scan` with the new `verification.md` included and exits 1 on a hit (both print only the `Secret Type:` / `Location:` lines of the scan and the hit count, never another line of its output), and the template recipe `devbox run secrets-baseline` stages `.secrets.baseline.json` (`git add`) and prints the new or moved entries (`file:line (type)`) to audit. No gate is weaker: the same scan with the same flags runs earlier. **Action:** `/platform:update` brings the new `secrets-baseline` recipe.

**Unit ships wait less: a green local `ci` is reused when only docs changed, and an already-built task gets no session (#1387).** `cplat component ship pr` used to run `devbox run ci` again after verification, even when only `verification.md` and the spec status had changed since verification's green run. A green `cplat quiet ci` and a green pre-push `ci` now record a hash of every non-doc file, and `ship pr` skips the rerun while that hash matches, printing `ci reused: …, only docs changed since`. A doc is `docs/**`, a root `*.md` or `CHANGELOG.md`; any other change runs `ci`, and so does the platform repo. GitHub CI still runs everything. The headless supervisor now checkpoints a task unit without starting a session when the committed plan already marks its tasks `done: true`, for example when red-tests built the dependencies (a no-op session of about 35 s in journey 40).

**`/component:spec` hands the product-manager a short list of related specs, and an amend reads only the spec it changes (#1388).** Before, the product-manager got `cplat spec list --all`, which takes 25 KB in a repo with 240 specs, and step 1 of an amend ran `cplat spec list --all --json` (118 KB, about 30 k tokens) to find the status of one spec. Both grow with every spec. Now the new command `cplat spec related "<topic>" [--limit N] [--json]` lists the 5 specs whose title or criteria share the most words with the topic, newest first, and the amend runs `cplat spec show <spec_id>`. Update the plugins (`/plugin marketplace update`).

**`/system:plan` merges its plan PR once CI is green, so the next `/system:ship` starts without waiting on it (#1397).** The command used to push `docs/spec-<id>` and open the plan PR but leave it open; `cplat system ship publish` then waited on its checks and merged it at the start of the ship (about 1.75 minutes in journey 40). The hand-off is now one command, `cplat system plan publish <spec>`: it pushes the branch, opens (or reuses) the plan PR, merges it on green CI with `cplat pr wait --merge` and switches to an up-to-date `main`. Pass `--no-merge` to `/system:plan` to leave the PR open for a person's review; `/system:ship` still merges it once it is green. Update the plugins (`/plugin marketplace update`).

**`cplat quiet` takes a longer give-up cap from `CPLAT_QUIET_GIVE_UP_SECONDS` (#1406).** A full `test-fast` run of a large repo did not fit the fixed 9 minutes when another build ran on the same machine, so verification units of the platform's own specs stopped again and again (specs 239 and 240). The variable raises the cap for the session that sets it (never below 9 minutes, at most one hour); without it nothing changes, and a hung test is still stopped after its own limit.

**The system ship opens its `docs(spec): <id> done` PR while dev syncs and smokes, so the run ends within seconds of dev running the change (#1407).** Before, `cplat system ship complete` opened the completion PR only after dev had landed and then waited for its checks, about 1.5 minutes per run in journey 40. Now `cplat system ship land` opens the PR right after the dev PR merged, prints `completion PR <url> opened; its checks run during the dev wait`, and `complete` only merges it. A red dev land closes the PR unmerged with a comment and the `ESCALATED:` block names it; the spec stays as it was, and a resumed run opens a new PR.

### Fixed

**A frozen test helper with an import path that can never resolve is a test error, and a test change `cplat spec test-diff` accepts no longer stops a build unit (#1383).** In journey 40 the red-tests helper `tests/support/tasks.ts` ran `import(path)` for `load("../app/page")`, which resolves against the helper's own folder (`tests/app/page`), so the frozen tests could never pass, and the build unit then escalated with cause `decision` for a helper-only fix that test-diff accepts without approval (one extra session, about 10 minutes). Now `cplat component build tests <spec> --red` prints a `<file>: test error — import '…' resolves to …` line, in every shape, for each relative import of an acceptance test or a local helper it imports (also a helper function's `import(<parameter>)` called with a relative literal) whose target does not exist, is not listed in a plan task's `files:`, and lies under a test root, outside the repository, or has a "did you mean" match elsewhere; `cplat component build reviewed` refuses to freeze the tests while such a line exists. A missing module the feature will create stays a valid red. `cplat component ship escalate` judges the test change an escalation is about (uncommitted test files and the helpers it names) and refuses it with "test-diff accepts this change: commit it and go on" when every file is no frozen acceptance test, is accepted by test-diff, or is a helper or type-only change that `--tighten` records.
Caused by: none

**`cplat system release wait` says whether each follow-up PR is merged, and shows the tag image job by its id (#1384).** The result
table showed only the follow-up PR's URL, although the release driver had already merged it, so the coordinator told the person the
PRs were still open; the "Tag image job" cell cut the job's name inside its own parentheses. The driver now records the follow-up PR's
state, the table shows `#6 merged` or `#6 open: <why> <url>` (one `gh pr view` only when no state is recorded), and the job cell shows
the job id, for example `release-image`.
Caused by: #1281

**A hung Python test now stops the run about 30 s after its per-test limit and is named (#1391).** The `platform_test_limit`
plugin's SIGALRM limit did not bound a test whose teardown swallowed the limit's exception and blocked again (journey 40: a
test hung 5.5 minutes past the 120 s limit, and `cplat quiet test-fast` waited out its 9 minutes). The plugin now has a hard
backstop per test: 30 s after the limit (the test's own `timeout` when it sets one) the process prints
`hung: <test id>` and every stack and exits; under pytest-xdist the worker is replaced and the run goes on. `cplat quiet
test-fast` also stops a run in which one test has not ended 60 s after its limit, prints the stacks into the log and names the
test as `hung: <test id> … at <file>:<line> in <function>`; a hung test is not run again alone as a possible flake. Python
repos get the plugin with `/platform:update`; Go (`-timeout` panics) and .NET (`--blame-hang-timeout`) already stop hard, a
Java test that ignores interrupts still waits for quiet's 9 minutes.
Caused by: none

**A platform test no longer moves the CI checkout to main mid-shard, and a guard fails any test that does (#1395).** The
dispatcher tests that restart the dispatcher (every `dispatch*` module imported afresh) lost the test patch that hides the
launcher's platform checkout, so a unit start ran `git checkout --detach origin/main` in the checkout the suite ran from whenever
it was detached and behind origin/main, as a pull request's merge commit on CI is: the rest of the shard ran main's code (PRs
#1391, #1392). The test world now patches the fresh module too, and `tests/cplat` records the checkout's HEAD at session start
and fails the test after which it differs (on CI also the `git status` tree; `CPLAT_CHECKOUT_GUARD=off|head|full`).
Caused by: #1142

**A deferred test approval finds its answer when the stop named the test file without its folder (#1410).** An unattended run that stopped with "test_x.py:298 cannot pass" and was resumed with an answer could still not record the change: `cplat spec test-diff --defer` looked for the file's full path in the stop's reason and questions, so the answer did not count and the run stopped again (spec 241's build). The file's name alone now counts as naming it; an answer to a stop about another file still does not apply.
Caused by: #1381

- A platform test (AC-237.8) found spec 237's released changelog entry by one command name alone, so the 5.39.0 release failed once another entry named that command; it now matches the entry by three phrases.
Caused by: #1392

## [5.38.0] - 2026-12-10

### Added

**Unattended runs record a fix to a defective frozen acceptance test as a deferred approval instead of waiting for you (#1300).** A run that built correct code used to stop for hours when an approved test had a defect, because only your own session may run `cplat spec test-diff --approve`. Now `cplat spec test-diff --defer` accepts the change when code finds every test, criterion id and assertion kept (or an answer from the shipping session or system ship names the file), records it, lists it in the PR under "Deferred test approvals" and lets the land merge. The reviewer flags a looser one (`DEFERRED LOOSER`) and the build restores the file. You settle each entry with `cplat spec deferred confirm|revert`, and `cplat platform runs report` counts them. Update the plugins (`/plugin marketplace update`).

**`cplat system ship start` checks every repo's setup before any repo starts (#1371).** A system ship found a missing `GITOPS_TOKEN`, an untrusted clone and a missing `read:packages` token one escalation at a time, the first only as "the ship session … ended 2 times". When the plan exists, `start` now checks for every component repo still to ship the repo secrets its CI needs (`GITOPS_TOKEN` for a service or website, `PACKAGES_READ_TOKEN` for a repo that depends on a Maven, npm or NuGet library or a private Python library of the plan, or whose clone names a GitHub Packages registry), Claude Code's workspace trust of each clone (read only), and a token in the environment for the local image build of such a repo, and refuses with all problems and their fixes at once. A list `gh` cannot read is skipped; `--no-preflight` or `CPLAT_SYSTEM_PREFLIGHT=0` skips the check. A repo session whose `cplat component ship start` refused now escalates at once with the refusal's reason and fix, and the "no kube context" refusal names `devbox run cluster-up` for a local cluster.

### Changed

**The pre-freeze test review checks the whole design and the other tests, and `cplat spec test-diff` accepts added tests in a frozen Python file (#1046).** Builds stopped for a frozen test that contradicted another design decision or another test, and for every new test added to a frozen file. Now the reviewer reads the whole `design.md` and all traced tests together and records each finding with a kind (`fixture`, `contract`, `design`, `test pair`, `criterion`) through `cplat component build reviewed --finding '<kind>'`; `test-diff` passes a frozen Python file that only gains new criterion-tagged tests and helpers, and a new test file in the fallback selection, without a record ([ADR-148](adr/148-test-review-checks-the-whole-design-and-test-pairs.md), [ADR-149](adr/149-frozen-python-tests-may-gain-new-tests.md)). Update the plugins (`/plugin marketplace update`).

**Every template's `CLAUDE.md` says that the plugins must be installed once, with the one-line install command (#1362).** `.claude/settings.json` only enables the plugins; in a new directory without them `cplat` is not on the PATH, so `/platform:doctor` cannot warn. The skeleton text now names the user-scope install for the shape's plugins and `cplat component ready` to confirm them; `/platform:update` brings it to existing repos.

**`service-java` and `service-go` image builds keep their downloads in a BuildKit cache mount (#1374).** Every change to `pom.xml` (or `go.mod`) downloaded all dependencies again in the image build, the longest step of a `service-java` ship (8 minutes in one run). The Maven RUNs now mount `/root/.m2/repository`, and the Go RUNs the module and build caches, so a local build or a self-hosted runner downloads only what is new: a `service-java` rebuild after adding a dependency took 25 s instead of 1 min 48 s. On GitHub-hosted runners the cache mount starts empty in every job and the downloads are no longer part of the layer the Actions cache keeps, so those builds download the dependencies each time. Update with `/platform:update`.

**A generated repo's CI skips its code jobs on a docs-only pull request, and a release tag publishes without running the gates again (#1375).** Spec, plan and amendment PRs and a library's CHANGELOG follow-up ran quality, test and security (about three minutes) on changes that only touch `docs/**` or `CHANGELOG.md`, and every `v*` tag ran the same gates again on a commit `main` had already passed. Now a `changes` job decides per run: a pull request that changes only `docs/**` and `CHANGELOG.md` runs `pr-title`, `spec-check` and the secrets scan, and `quality`, `test`, `ci-extra` and `docker` report skipped, which satisfies required checks and `cplat pr wait`; any other file, and every `main` run, runs every job. On a tag, a `main-ci` job checks that main's ci run on the tagged commit concluded success with `quality`, `test` and `security` passed, and only then `release-image` or `publish` runs; a tag on a commit `main` never built and passed publishes nothing ([ADR-151](adr/151-docs-only-prs-and-tags-run-no-code-gates.md)). A follow-up PR that sets the next development version still runs every gate. **Action:** run `/platform:update` in each component repo to get the new `ci.yml`.

**The pre-freeze test review checks the whole design and pairs of tests, and `test-diff` approves added tests (spec 230).** The reviewer now reads the whole `design.md` and the other tests, reports each finding with one of five kinds, and `cplat spec test-review` records the kinds in the commit (`findings: <n> (<kind> <count>, …)`). `cplat spec test-diff` accepts a change that only adds tests, helpers or a new test file in Python (`added tests only: …`, `added test file: …`) and still refuses any change to an existing test. A benchmark seed (`test-review`) scores the real reviewer. See [ADR-148](adr/148-test-review-checks-the-whole-design-and-test-pairs.md) and [ADR-149](adr/149-frozen-python-tests-may-gain-new-tests.md). Update the plugins (`/plugin marketplace update`).

### Fixed

**`devbox run bandit` scans the package's real location and fails when it has nothing to scan (#1327).** The recipe ran `uv run bandit -r src/`, which finds no files in a uv workspace whose code is in `app/src` and exits 0, so the security gate was green without scanning. It now runs `scripts/deps.sh bandit`, which scans `src` and every `<member>/src`, and fails when there is none or when bandit is missing from the dev dependencies (naming `uv add --dev bandit`). `/platform:update` adds a next step when the repo's `pyproject.toml` (repo-owned) does not list bandit.
Caused by: unknown

**`cplat dispatch status` no longer shows an escalated unit as building after its process exited (#1329).** A unit whose process was gone and whose ship state said escalated stayed in its slot, and held the ship-busy hold in `plan`, until a loop cycle observed it, which never happens while the loop is paused or not running. Status and `plan` now treat such a unit as ended: it leaves the slot rows, is listed under "escalated today" and no longer blocks the next ship. Nothing is written; the loop still books the escalation.
Caused by: unknown

**cplat works with a repo whose origin is on a GitHub Enterprise host (#1338, #1348).** `cplat next` asked
`gh api repos/<name>/…` and `gh issue list -R <name>` with the repo name alone, so the spec, answer and triage sources were
reported unavailable; `cplat component new` and other commands printed `https://github.com/<owner>/<name>` links for a repo that
lives elsewhere. cplat now reads the host and owner/name from origin (`git@host:owner/name.git` or `https://host/owner/name.git`),
`cplat next` points gh at that host (GH_HOST, unless already set), and the links to the repo, its pull requests, runs, releases and
specs use the real host.
Caused by: unknown

**A missing shape plugin is named before anything changes, and a reformatted `.claude/settings.json` no longer stops the pre-flight (#1339, #1340, #1341, #1342, #1345).** `cplat component new` (and its `--dry-run`) now lists the plugins the shape needs, marks those not installed with the install command, and its "Next" starts with opening Claude Code in the new repo as a new session. `/component:spec` and `/component:plan` start with the new `cplat component ready --clean`, and `cplat component ship start` refuses too: a plugin the shape's agents come from that is not installed for the repo (an install for a parent folder does not count) stops them before a branch or spec exists, with the install command and the restart. The clean-tree check restores a `.claude/settings.json` that `claude plugin install` only reformatted (the same JSON) and names every other dirty file. `/platform:doctor` warns about plugins the repo enables or its agents need that are not installed for it, instead of a ✓ on "plugins not installed". The install command it suggests uses user scope, which leaves the repo's settings file unchanged. Update the plugins (`/plugin marketplace update`).
Caused by: none

**A new library-java repo builds its javadoc jar under devbox (#1346).** `devbox run build` and `devbox run ci` failed at the `maven-javadoc-plugin` jar goal: devbox set `SOURCE_DATE_EPOCH` to 1980-01-01T00:00:00Z, which the archiver refuses (it needs 00:00:02 or later). The template's `pom.xml` now sets `project.build.outputTimestamp` to 1980-01-01T00:00:02Z (reproducible jars), and its `devbox.json` sets `SOURCE_DATE_EPOCH` to the same second, so existing library-java repos get the fix with `/platform:update` although their `pom.xml` is their own. The other JVM template, service-java, builds no javadoc jar and was not affected.
Caused by: #989

**`cplat component ship land` stops at once when gh refuses its call, gives up after 15 minutes of gh failures, and the Stop hook lets a stop through while `ship pr` or `ship deploy` runs in the background (#1347).** A gh older than 2.50 refuses `gh pr checks --json` and prints its usage; the check wait showed the usage's last line (`-w, --web …`) as the error and retried it with backoff for 40+ minutes, so the missing CI was never reported. Now a gh error names the command, its exit code and its first line; a call gh refuses (usage text) ends the wait at once with the fix (upgrade gh or run inside `devbox shell`); gh failures in a row (other than a rate limit) end the wait after 15 minutes instead of at the timeout; and `/platform:doctor` warns about a gh older than 2.50. `ship pr` (its local CI) and `ship deploy` now mark themselves as running waits like `ship land` (and detach under `cplat headless` like the other waits), so a stop during them no longer counts as a stop without progress.
Caused by: unknown

**A ship run drops a recorded PR of another repository than origin, and the commit that only adds verification.md no longer makes it stale (#1349).** After origin was repointed, the ship state kept the old PR, and a resumed land waited on it. Now `ship start`, `ship status` and `ship land` drop a PR whose repository and head repository are not origin's (a fork's PR in its parent stays) and put the run back at phase `pr` (a PR that already merged there is refused with the reset: `cplat component ship finish`, then `ship start`). The "verification.md is N commit(s) older than HEAD" warning counts from the commit the report records (`**Commit:**`) and only commits that change anything besides verification.md.
Caused by: unknown

**`cplat next` offers no release while a stopped run is put off, and `CI_RUNNER` is documented and checked (#1350).** After "Later" on a stopped ship run, `cplat next` showed Build done and asked "Release now?" although CI was red and nothing was merged. A stopped run put off with Later is now an unfinished build: the bar stays at Build, the release and promote items are held back with the line "The release waits", and they come back once the stop is resolved. Every template's `CLAUDE.md` and the [self-hosted runners guide](self-hosted-runners.md) now explain the repository variable `CI_RUNNER` (without it CI runs on `ubuntu-latest`, which a GitHub Enterprise host with organization runners may not provide, so runs stay queued), and `cplat platform doctor` warns when the origin is not `github.com` and neither the repository nor its organization sets `CI_RUNNER`.
Caused by: #749

**`/system:ship` asks a held repo's question at once (#1210).** When the driver held one repo for the person, the coordinator printed the `HELD:` block and waited on, so it asked only when a later wait returned; in journey 39 the web repo sat idle 28 minutes while the API built, although the held stop had a suggested answer. The `HELD:` block of `cplat system ship wait` now carries an `ask:` line per question (the suggested answer as Recommended) and the exact `resume:` command, prefilled with the suggested answers, and the coordinator asks the person at once, resumes the repo with the reply and waits again while the other repos go on. Update the plugins (`/plugin marketplace update`).
Caused by: #1213

**The merged-PR comment works on a GitHub Enterprise host, and cplat reads PR and run links on any host (#1358).** After a
merge on a GitHub Enterprise host, `cplat spec land` and `cplat pr wait --merge` printed `note: issue comment skipped: #<pr>
pr-merged: 'NoneType' object has no attribute 'group'` on every merge, also when the PR closed no issue, and never posted the
comment: the repository was read from the PR URL with a github.com-only pattern. It is now read on any host, the comment reaches
that host, a PR that closes no issue prints nothing, and a PR that cannot be read is named `PR <n>`, not like an issue. The other
places that read owner/name from a PR, run or remote URL (ship, e2e gate, status, smoke, update, adopt, budget, tokens, journey
timeline, console) and the remaining links to a consumer repo (pull requests, issues, releases, console) use the real host too.
Caused by: unknown

**A library-java repo on a GitHub Enterprise host no longer fails its tag publish with a 401 or 400 after the build (#1360).** The template's `pom.xml` named `maven.pkg.github.com` and github.com URLs whatever the host, and GitHub Enterprise Cloud with data residency (`*.ghe.com`) has no Maven registry at all. The template now asks `github_host` (`cplat component new` fills it from `GH_HOST`, `/platform:update` from origin's host): on github.com nothing changes, on GitHub Enterprise Server `pom.xml` deploys to `<host>/_registry/maven` (override with `--data maven_registry=…`), and on `*.ghe.com` `devbox run publish` attaches the jar, sources jar, javadoc jar and POM to the tag's GitHub release instead (the `publish` job now also has `contents: write`). `<url>` and `<scm>` follow the host. `publish.sh` stops in CI before building when `pom.xml` names another host's registry, and a failed deploy prints the HTTP status, a probe of the registry with its response and a hint. The TypeScript and .NET library `publish.sh` stop before building on a host other than github.com, whose registries they name. **Action:** a `library-java` repo on an Enterprise host runs `/platform:update`; on Enterprise Server it also points `distributionManagement` in its own `pom.xml` at the registry its `CLAUDE.md` names.
Caused by: none

**`cplat feedback --submit` files on github.com from a repo on a GitHub Enterprise host (#1361).** It ran `gh issue create -R
ika100/sdlc-foundry`, which gh looked up on the repo's GitHub Enterprise host and failed with `Could not resolve to a Repository`.
Issues for the platform repository (feedback and automatic issues) now always go to github.com; without a github.com login
`cplat feedback` says to run `gh auth login -h github.com` and prints the prefilled browser link. The run store also keeps its own
host (github.com, or `CPLAT_RUNS_HOST`) while `cplat next` points gh at the GitHub Enterprise host of origin, so its reads no longer
go there; run-record links use the store's host.
Caused by: unknown

**A library's tag release no longer goes red on a user-owned private repository because of the provenance attestation (#1365).** GitHub refuses artifact attestations there ("Feature not available for user-owned private repositories"), so the publish job of library-python, library-java, library-typescript and library-dotnet failed after the package was already published and `/component:release` stopped. The attest step now runs only on public or organization-owned repositories; elsewhere a notice says why the package has no attestation. `cplat component release wait` recognises the refusal as not transient and names `/platform:update` instead of a rerun. **Action:** run `/platform:update` in library repos.
Caused by: #1056

**`service-java` and `library-java` read private GitHub Packages with `PACKAGES_READ_TOKEN` (#1370).** A `service-java` repo could not resolve a private `library-java` package: its CI and Dockerfile passed no credential (the 401 came from `maven.pkg.github.com`), and the guides offered "Manage Actions access" with `GITHUB_TOKEN`, which GitHub's Maven registry does not support (it has only repository-scoped permissions). Now both Java templates carry `.mvn/settings.xml` (server `github`, password `${env.PACKAGES_READ_TOKEN}`) and `.mvn/maven.config` (`--global-settings` and the path on separate lines, so `~/.m2/settings.xml` and the library's publish settings still apply); every Maven CI job sets `PACKAGES_READ_TOKEN` from the repository secret of that name, and `service-java`'s image build takes it as an optional BuildKit secret (CI and `devbox run image-build`). Without the secret everything builds as before. The library guides and [ADR-125](adr/125-library-releases-publish-to-github-on-the-tag.md) say a Maven consumer always needs the secret. The `/system:ship` final report says its human steps are not tracked, and marks the plan's steps when the spec changed after the plan was written. **Action:** `/platform:update` in Java repos; a repo that uses a private Maven package sets the secret: `gh secret set PACKAGES_READ_TOKEN -R <owner>/<repo>` (a classic token with `read:packages`).
Caused by: #889, #989, #1121

**The `resume:` line of a system ship `HELD:` result works (#1372).** When the detached driver held a repo and nothing else could run, it escalated the whole run right after `repo hold`, so the printed `cplat system ship repo resume <repo> --answer '…'` was refused with "the run … is escalated" and the answer never reached the repo's session. Now a held repo stops only the repos that depend on it (the others start, as `HELD:` says); a run that stopped only because every repo left is held still answers `HELD:` in `cplat system ship wait`, and `repo resume` of a held repo takes the answer, starts the repo's next session with it, lets the run go on and starts the driver again. A run escalated for another reason still resumes with `/system:ship`.
Caused by: #1213, #1352

**Unattended runs no longer hold on a plan task that writes `.claude/project-notes.md` (#1373).** Claude Code protects files under `.claude/`, so no headless agent could record a skeleton deviation there and every such ship waited for a person. Each template's `CLAUDE.md` now sends project guidance and deliberate deviations to `docs/project-notes.md`, which it imports beside `.claude/project-notes.md`, and `cplat spec check` refuses a plan task (of a spec not yet building) that names a file under `.claude/`, naming `docs/project-notes.md` as the place for notes. **Action:** run `/platform:update` to get the new `CLAUDE.md`.
Caused by: #137

**Contract checks accept a framework-native error block and a repo's own messages (#1046, #985).** A `service-python` provider's FastAPI 422 (`{"detail": [{"loc", "type", "msg"}]}`) failed the contract checks because they expected a custom body with a rule id and the provider's message. Now `errors.body.rule` is optional, a rule may carry the framework's error code in `code:` (for example `string_too_long`, `missing`, `literal_error`), and `errors.shown: {<repo>: fixed}` lets a web repo that keeps its own messages show a fixed, non-empty message at the field instead of the provider's. The planner and ADR-011 show the native block as the example.
Caused by: unknown

## [5.37.1] - 2026-12-08

### Fixed

**`cplat component build deps` settles a missing fixture that the dependency task fixed in `conftest.py` (#1334).** The dependency task settled only when nothing was missing and a dependency file had changed, so a missing pytest fixture, fixed in `conftest.py` or a test helper, always escalated with cause `environment`, and the escalation listed each fixture once per test, taken from the stale task title. Now the task settles once the fresh red run reports nothing missing, whatever files it changed, and is marked done in the plan so a ship does not run it again as a unit; a name still missing escalates as before, listed once and taken from the current red run. The task title also names each missing name once.
Caused by: #1275

## [5.37.0] - 2026-12-08

### Added

**Flaky platform tests are rerun, filed and quarantined, and the CI shards are balanced by duration (#1265).** A shard that fails 1 to 5 tests now reruns each of them once; a test that passes on its rerun no longer fails the run and is filed as an `[auto] flaky test` issue (label `flaky`, at most 10 new issues per 24 hours, none from fork pull requests). A test with an open `flaky` issue is quarantined: it runs in the always-green `quarantined tests` job and no longer blocks the 4 shards until the issue is closed. The shards are split by the durations of the last green main run instead of round-robin, the cover job counts the quarantined job as shard 0, and the retro and the runs report count flaky tests and the `cplat pr wait` outcomes.

**A guide says when the platform merges on its own, and why that can be trusted (#1296).** [When the platform merges on its own](auto-merge.md) lists the paths that merge without a person's click and what never does, what "green" means for the land step, the thirteen steps of `/component:ship` with the git flow and the worktree per task as a diagram, how confidence is built, and the known architecture and security gaps.

**A guide rates how autonomous the platform is, phase by phase (#1298).** [How autonomous sdlc-foundry is](https://ika100.github.io/sdlc-foundry/compare/#autonomy-compared) places each command, the dispatcher and the operations engine on a published five-level autonomy scale, compares them with the BMad Method, checks the controls each level needs (approvals set in advance, logs, an off-switch, budgets) and names where autonomy outruns the controls.

**A guide shows the documents behind a spec (#1325).** `docs/spec-documents.md` has a picture of every document that takes a feature from a request to a done spec, who writes each one, how criterion IDs tie spec, plan, tests and verdict together, and the `(smoke)` and `(guard)` markers.

**Platform tokens warn before they expire (#1262).** An expired `GITOPS_TOKEN` stopped a ship for 141 minutes and an expired `RETRO_GH_TOKEN` cost the weekly retro, and nothing told anyone beforehand. The new `cplat tokens check` (spec 235) makes one authenticated request per platform token the repo holds; a token that GitHub rejects, or that expires within 14 days, gets one `platform-token` issue in that repo with the secret's name, the permissions it needs and the exact `gh secret set` command (never a value). The issue is updated in place and closed once the renewed token is accepted.

`/system:release` and `cplat system release` release every component of a system in parallel, each in its own clone, from the gitops-app repo; `cplat system release wait` prints the steps and one result. A new read-only `shared:diagnose` agent (Sonnet) takes a failed `cplat` step from a coordinator and replies in at most 15 lines with a verdict, a fix and evidence, so that the coordinator's context stops growing with each investigation (spec 237, [ADR-144](adr/144-the-coordinator-diagnoses-in-a-subagent.md)). The measure: the first journey measured with `cplat platform runs journey measure` must show the coordinator sessions at 18.4 M tokens or less, otherwise the diagnosis rule is retired in the next release.

### Changed

**Unattended builds settle guard tests and missing dependencies, and headless runs record why they stop (#1261).** The red check used to send back tests of unchanged behaviour that pass, and a test that errored on a missing package, fixture or executable cost tester rounds and then escalated. A criterion ending with `(guard)` now expects its tests to pass at red time, and a failing escalation names the `(guard)` fix. A missing dependency gets one dependency-files-only task (`cplat component build deps`), then escalates with cause `environment`. An escalated `cplat headless` record takes the reason and cause of its last escalated child, escalation reasons lose trailing status words, and `cplat platform runs report` prints the classified share of escalated headless spend. Update the plugins (`/plugin marketplace update`).

**Agent prompts take up the 2026-W49 retro (#1304, #1305).** The `svc` coder names the test that runs each cluster criterion in a cluster. The architect lists every file a task writes, unit tests and lock files included, by its real path. The svc-go tester's page-wide assertion warning (issue #478) is retired, since its cause no longer occurred in 3103 runs. Update the plugins (`/plugin marketplace update`).

**Gates answer UNKNOWN with one re-check command instead of guessing (#1263).** `release target`, `release wait`, the prod evidence and `cplat next` took RED, WARNING or "done" from scraped job logs, failed reads and running jobs. They now decide only from structured data (Trivy JSON, run and job states, full SHAs). When a source cannot be read or a job still runs, they print `UNKNOWN:`, a reason and a `Re-check:` command and exit 3; `release wait --json` reports the same verdict. The image scan jobs now upload their result as `image-scan-*` artifacts. **Action:** `/platform:update` in each repo; a release of a repo not yet updated answers UNKNOWN on scan findings until then ([ADR-146](adr/146-gates-decide-from-structured-data.md)).

### Fixed

**The wedged-controller test bounds its own wait and no longer depends on runner speed.** `test_1168` compared the whole scripted clock with 5 minutes, so any other sleep of the discard on the test's thread (a retry on a loaded runner) failed it (#1237, red on #1279 and #1287 after #1271). The scripted clock now records who slept, and the test checks that the stuck-sync wait slept at most `TERMINATE_S + POLL_S` and the 10-minute sync wait never ran; a failure prints every scripted sleep.
Caused by: #1271

The dispatcher no longer holds a spec as `claimed` because `cplat spec new --tracks` claimed its issue for `feature/<spec>`: a session claim on the spec's own branch with no open pull request and no worktree is stale, so specs made at triage are built once approved (#1269).
Caused by: unknown

**A stop that asks a person to choose or act is recorded as cause `decision` (#1282).** The dispatcher took the cause the session gave, so a land that stopped on an open code-scanning alert ("the coordinator must dismiss it") could be filed as `environment`, which made environment faults look more common in `cplat dispatch status`, the run record and the retro. When the cause is `environment`, `unknown` or missing and the reason asks a person to dismiss, approve, decide, renew or choose, the escalation is now recorded as `decision`; a specific cause such as `code` is kept.
Caused by: unknown

**`cplat dispatch status` no longer lists an answered item as `needs-decision` (#1283).** The held list came from the last cycle, so a person who had just answered saw the item still held and answered again. `cplat dispatch answer` now takes the item and its tracked issues out of that list at once.
Caused by: unknown

The dispatcher's premise check no longer closes a reopened issue as stale against the fix that failed: an issue with a `reopened` event skips the check and gets a fix unit (#1284).
Caused by: unknown

**The retro reads busy days of the run store without timing out (#1285).** With an empty cache the retro fetched 28 days in chunks of three days, each one call with a 10 s timeout, and a chunk of busy days could time out twice and stop the whole report. A multi-day chunk that times out is now read one day per call with a 30 s timeout; only a store that is really unreachable stops the retro.
Caused by: unknown

**A new fix unit for a reopened issue starts at `origin/main`, not at the old fix branch (#1292).** A squash merge leaves `fix/issue-<n>` and its commits behind, and the dispatcher reused that branch for the next unit of a reopened issue, so its PR repeated the merged fix (or conflicted with main). Before a fix unit's worktree is made, the dispatcher now deletes the local and remote fix branch when it adds nothing to main (contained in it, every commit on it by content, or the head of a merged PR). A branch with unmerged commits is still reused.
Caused by: unknown

**A `--no-merge` ship keeps its setting in every unit session (#1302).** A unit session's `ship start --unit` did not repeat `--no-merge`, so a run whose state was created there merged-by-default and `ship land` escalated at a green PR. The supervisor now sets `CPLAT_NO_MERGE=1` for the unit sessions of a `--no-merge` run, and `ship start` reads it, so the run ends green and unmerged without an escalation.
Caused by: unknown

**A fix unit for a reopened issue now works from the reopen comments, and a changelog-only fix no longer closes it (#1311).** The task of a fix unit came from the issue's first `Triage:` comment only, so for a reopened issue the new failures were missing and the unit could add a changelog fragment and re-close it (#1237 via #1308). The task of a reopened issue now says the earlier fix is on main and did not hold, and carries the comments posted since the last close (fenced, as data). A fix unit whose pull request changes only `docs/changelog.d/` escalates instead of landing.
Caused by: #1271

**Land no longer waits silently on a run GitHub left queued with no jobs.** After an Actions outage, a workflow run of the PR head can stay `queued` with 0 jobs, and GitHub refuses to cancel, rerun or delete it. Land counted it as pending and waited until its own timeout without a word. Now, past the queue timeout, land names such a run once ("ignoring run N of workflow W: queued with no jobs since T") and merges when every required check passed; with a required check missing it stops with an error naming the run and the fix (push a new commit). The check wait of `land` and `cplat pr wait` also prints a line every 3 minutes naming the checks and runs it waits on, which the detached log of a headless session shows too.
Caused by: #271

**An unattended red-tests unit discards its tester's uncommitted test edits itself, and a command it could not get approved escalates as `platform` (#1316).** In journey 37 the tester left 4 uncommitted edits in `tests/`; the run's allowlist refuses `git restore`, so the unit escalated twice ("… (git restore) needs your approval", "… was not approved in this session") with cause `environment`, and a person ran the restore. `cplat component build tests <spec> --restore` now puts every tracked test file with uncommitted changes back to `HEAD` (staged and unstaged) and touches no other file, and `/component:build` points the acceptance phase to it. The allowlists stay without `git restore`, which would also discard a coder's work. A reason that names a command in parentheses or backticks and says it needs your approval or was not approved, or a call not approved in this session, is now recorded as `platform` by rule `permission-denied`, by `ship escalate`, the run record and the dispatcher. Update the plugins (`/plugin marketplace update`).
Caused by: unknown

**The AC-208.3 background-removal test no longer races the disk (#1321).** `test_the_run_ends_with_renames_and_the_removal_goes_on_behind_it` assumed deleting 40,000 files outlasts the interpreter's exit, so on a fast runner it sometimes found the removal already finished and broke a land. The test now holds the detached remover (`CPLAT_RUNTEMP_HOLD`, a test-only gate in `tests/cplat/runtemp.py`) until the exit probe has run, so the "still being deleted" state is certain.
Caused by: none

**The build and ship benchmarks' sample spec marks its unchanged routes as a guard criterion.** AC-900.2 asked for the new `GET /todos/count` answer and for the unchanged `PATCH`/`DELETE /todos/count` 404s in one criterion. Tests of the unchanged part pass before the build, so the red check refused them and `cplat platform runs benchmark build` escalated in red-tests. The 404s are now AC-900.3 `(guard)`; the build benchmark is task version 7, the ship benchmark 6.
Caused by: #1275

## [5.36.0] - 2026-12-07

### Added

**A cluster repo can declare an operator or its secret store as provided outside the repo (#233).** List `- <op>: {external: "<x.y.z>"}` (or `operators.<op>: {external: ...}` in a cluster's exception file) and `secretStore: {name, external: true}`: render writes nothing for it, `check` compares the stated version with the pinned chart version, and bootstrap, promotion and `/platform:update` never install, change or remove it. See [Operators and secret stores provided outside the repo](CLUSTERS.md#operators-and-secret-stores-provided-outside-the-repo) and [ADR-140](adr/140-cluster-operators-provided-outside-the-repo.md). A repo that declares nothing external renders as before. Update the plugins (`/plugin marketplace update`).

### Changed

**`cplat cluster add` adds the operators a system needs in the same PR (#1180).** When the only failures of the cluster check were operators that `cluster.yaml` does not list, `cluster add` stopped, and the fix cost its own PR because the command refuses a dirty tree. Now the dry run says `will also add operators: <names>` and the PR adds them to `operators` in `cluster.yaml` together with the system. Any other failure still stops the command with nothing changed.

### Fixed

A unit's git step that fails on a stale `index.lock` no process holds (older than 30 s) now removes the lock, logs it and runs once more, instead of stalling until someone removes it by hand (#1155).
Caused by: unknown

**`cplat cluster add` refuses before opening a PR whose CI cannot pass, and `cluster new` prints the token link (#1181).** `cluster add` opened its PR without checking the `SYSTEMS_TOKEN` secret, so the PR's `check (registered systems)` job failed and the run stalled until a token was made by hand. Now `cluster add` (dry run and real run) lists the cluster repo's secrets and, when `SYSTEMS_TOKEN` is missing, stops with nothing changed and prints the fix: a prefilled fine-grained token link, the repositories to select and the `gh secret set` command. `cluster new` prints the same link in its next steps.
Caused by: unknown

**The scripted test clock no longer moves when another thread sleeps (#1237).** A daemon thread left running by an earlier test advanced the shared fake clock by a runner-speed-dependent amount, so the wedged-controller test of #1168 failed on main CI. Only the thread that made the clock moves it now; this changes tests only.
Caused by: unknown

**Issue triage no longer treats a PR that only mentions an issue as its fix (#1257).** `cplat issue triage batch` listed an open issue under "Already handled" as "fixed by #N" when any merged PR named it, so a journey record that listed open issues hid them from triage. Now only a merged PR that closes the issue counts: GitHub's closing-issues link or a closing keyword (`Fixes #N`) in its title or body.
Caused by: none

The release check no longer fails when a fixed entry's `Caused by:` line sits after a blank line, and pr-check refuses that blank line in a new fragment (#1277). Two such fragments made the 5.36.0 check report `Caused by: unknown repeats a paragraph`.
Caused by: unknown

The security audit reads only the exported lock file (spec 229). The Java and .NET audits scan only the git-tracked `pom.xml` and `packages.lock.json` files, so an untracked virtualenv or `node_modules` can no longer produce findings. Python, Java and .NET fail with one line when their lock is unreadable or out of date (`uv export --locked`, `dotnet restore --locked-mode`), and `cplat deps findings` and `cplat deps patch` reject a finding for a package outside the lock instead of bumping it. `/platform:update` brings the new recipes.
Caused by: unknown

## [5.35.1] - 2026-12-06

### Fixed

**`cplat system new` accepts a component named like its system, so `ai-ops` can sit beside the gitops repo `ai-ops-gitops` (#1162).** The manifest check refused any component whose name equalled the system name, although the tool creates only `<system>-gitops` and never a repo or directory named after the system. Only a component named `<system>-gitops` is now refused as the gitops repo name.
Caused by: none

**`cplat instance promote --smoke --context <ctx>` now uses that context for the staging smoke too, not only for the wait (#1178).** The wait read the given context, but the smoke step checked the cluster of the environment with the kube context from user settings, so a smoke failed on an unreachable cluster even though the wait had reached staging. The smoke run now receives the same `--context`.
Caused by: none

**`devbox run cluster-up <cluster>`, `cluster-down <cluster>` and `bootstrap <cluster>` now act on the named cluster, and cluster-down deletes only this repo's own k3d cluster (#1182).** The recipes in `devbox.json` did not pass their arguments on, so in a cluster repo with several clusters `cluster-up home` set up the first listed cluster and `cluster-down home` would have deleted it. The recipes of the cluster and system templates now pass `"$@"`. In a cluster repo with `clusters`, cluster-down requires the name and refuses one the repo does not list; in a system repo, cluster-up and cluster-down refuse a name other than the repo's own cluster, never call `k3d cluster delete` without a name, and print the cluster they delete. cluster-up lists only the hosts of the environments the named cluster runs, and `devbox run cluster-ui <args>` passes its arguments to k9s. **Action:** run `/platform:update` in cluster and system repos.
Caused by: #774

**`cplat next` counts Dev as done only when dev runs main's build, and a ship run finished with `cplat component ship deploy` is no longer listed as stopped (#1236).** After a merge whose main CI failed in pin-dev (an expired `GITOPS_TOKEN`, HTTP 401), `cplat next` marked Dev done and recommended the staging promotion of a build dev never ran. Now the staging step waits until dev runs the build (or its pin pull request merged): while main's CI or the pin pull request still runs nothing is offered, and a failed main CI job, a closed pin pull request or none after main's CI passed shows as a stop at Dev with the job's error and a rerun of the failed job. `cplat component ship land` and `deploy` on an escalated run now resume it as a new run, so a finished run ends `done` and `ship status` drops the old escalation. The headless session record of a ship run (spec null) is no longer a stopped run of its own that offered "Try again" as `/component:ship` without a spec id; a run without a spec id offers no retry, and a staging promotion of a main build is listed as "build to promote to staging", not as a release.
Caused by: unknown

**`cplat pr wait` names the runs that wait for approval (#1238).** A fork PR's workflow runs, and runs held by an environment's protection rules, stay `action_required` until a maintainer approves them, so no check is reported. `cplat pr wait` now says `N run(s) wait for approval: approve them in Actions` at once, instead of ending after the grace period with the misleading `no CI checks were reported`.
Caused by: unknown

**A plan task that only adds a devbox package runs before the acceptance tests (#1239).** A task adding `postgresql@16` to `devbox.json` and `devbox.lock` for the test fixtures was scheduled after the red tests, because only manifests and lock files of packages counted as dependency files, and red-tests stopped on a missing `pg_ctl`. `devbox.json` and `devbox.lock` now count, so such a task runs first and `cplat spec check` refuses it beside code; the list also gains `pnpm-workspace.yaml`, `npm-shrinkwrap.json`, `libs.versions.toml`, `global.json` and `dotnet-tools.json`.
Caused by: #1221

**A component calls another one in the cluster at `http://<component>`, and render-check and the plan check refuse another port (#1240).** A system plan set `TASK_API_URL=http://taskboard36-api:8080`, the container port, although every rendered Service listens on port 80, and the web timed out on every call to the API. `render.py` now refuses an `env` value that calls a component at a port other than its Service's and names the address to use, and the system plan check refuses such a URL in a draft plan, so the planner fixes it before the components are built.
Caused by: none

**A gitops command with `--pr` now cuts its branch from an up-to-date `origin/main`, whatever branch the clone is on (#1241).** Two `--pr` commands in a row (`cplat system set --env staging … --pr`, then `--env prod … --pr`) left the second PR on top of the first one's branch, so the prod PR also carried the staging change. Before a `--pr` run, `system set`, `component add/set/remove`, `resource add/remove/backup/restore/upgrade`, `instance promote` and `system autonomy` now switch a clean clone back to `main` (the earlier branch is kept) and fast-forward it; uncommitted changes, or commits on `main` that `origin/main` lacks, refuse the command with a clear message instead of riding along, and the PR step refuses a branch that would not start at `origin/main`.
Caused by: #1232

**`cplat component release wait --commit` reads only Trivy's finding rows, so a clean image scan is GREEN again (#1242).** Every line of `gh run view --log` carries the step name "Scan the image for fixable HIGH/CRITICAL vulnerabilities", and the step prints the repo's `.trivyignore.yaml`, whose template example named a real CVE, so every fresh repo's release was refused with that id. The wait now strips the job, step and time prefix and counts an id only in a row of Trivy's vulnerability table with severity HIGH or CRITICAL and a fixed version (also a row Trivy merged under the one above). The templates' `.trivyignore.yaml` example names the placeholder `CVE-0000-00000`; a repo made from v5.35.0 may change its comment the same way, but no longer has to.
Caused by: #1227, #1231

**`cplat component release wait --commit` and `release gates --commit` accept a short SHA (#1243).** GitHub matches a run's commit only on the full SHA, so a short one waited the full 120 s and answered NO RUN for a green run. The SHA is now resolved in the clone, else on GitHub, before the wait; an ambiguous, unknown or malformed one is refused at once with the fix (pass more characters or the full SHA).
Caused by: #490

**`devbox run audit` in a Python repo now audits every uv workspace member's dependencies and no longer crashes on devbox's pip-audit (#1244).** `scripts/deps.sh` exported `uv.lock` without `--all-packages`, so in a uv workspace only the root project's dependencies reached pip-audit (none when the root declares none), and it ran `uv run pip-audit`, which falls back to devbox's Nix pip-audit when the venv has none; that one has no pip, and its pip_api calls `python -m pip --version` at import even with `--disable-pip`. The export now uses `--all-packages --no-emit-workspace`, and pip-audit runs through `uvx` in its own environment, at the version `devbox.json` pins. Repos built from service-python or library-python get the fix with `/platform:update`.
Caused by: #938

**`cplat component new` now bounds every step that talks to GitHub and prints what it waits on (#1245).** In journey 36 the command sat silent for 25 minutes between `gh repo create` and the first push, and nothing showed where. Each step now prints one `component new:` progress line on stderr (render, bootstrap commit, repo create, wait for the new repo, push, topic, protection). `gh repo create` ends after 120 s and is tried once more (a repo that exists after all goes on with the push); the new repo is asked with `git ls-remote` until it answers, for up to 2 minutes; the push ends after 300 s and is tried up to three times, each retry with its cause; topic, protection and repo settings calls end after 60 s and are tried once more. git runs without terminal or credential-manager prompts, so missing credentials fail at once naming `gh auth setup-git`. A step that still fails ends with its cause and the resume path: the bootstrap commit stays, and the same command with `--publish-only` (system new: `--resume`) only creates or reuses the repo and pushes.
Caused by: unknown

## [5.35.0] - 2026-12-05

### Added

**A component can accept a reviewed image vulnerability at release, with a reason and an expiry ([spec 232](specs/232-accepted-vulnerabilities-at-release/spec.md), #1224).** A base-image finding without a patched base used to block the release with no way out: the tag's `release-image` job never read a `.trivyignore`, and `ci.yml` is platform-owned. Now a repo-owned `.trivyignore.yaml` (Trivy's YAML ignore format, never overwritten by `/platform:update`) lists each accepted CVE or GHSA id with a `statement` and an `expired_at` at most 30 days ahead. The image scans of main's build and of the tag's `release-image` job read it (that job now checks out the file), and `scripts/accepted-cves.sh` runs first in both and fails the build on an expired, unreasoned or too-long entry. `cplat component release wait --commit` lets accepted findings through, refuses the tag on an invalid entry and prints an `ACCEPTED:` line that `/component:release` copies into the CHANGELOG entry; the prod promotion evidence lists the accepted ids; `cplat component release accepted` checks the file locally. The image scans of the Java templates now read `.trivyignore.yaml` instead of the plain `.trivyignore`, which stays for `devbox run audit`. Update the plugins (`/plugin marketplace update`) and run `/platform:update` in component repos.

### Changed

**The gitops commands need no separate preview, `git pull` or `cplat shape` call around them (#1232).** Journey 35 spent 36 coordinator calls on round trips the commands asked for: a `--dry-run` before the same `--pr` run, `git checkout main && git pull` before and after a change, and `cplat shape` at the start of a flow. Now `component add`/`set`, `resource backup` and `instance promote` print the `Plan:` their dry run printed in the real run, and `resource restore` prints its plan as it runs, so `/system:set`, `/component:add`, `/component:set`, `/resource:backup`, `/instance:promote` to staging and `/resource:restore --to` run with `--pr` (or for real) at once; a prod promotion and a restore `--switch` or `--discard` keep their preview. `system set`, `component add`/`set`/`remove`, `instance promote`, `resource backup` and `resource restore` fast-forward the local `main` themselves (also from a merged branch whose remote branch is gone) and say so in one `local main:` line, never touching a local change; `cplat pr wait --merge` names the updated local `main`. `cplat component release target --json` carries the shape routing (`route`), `cplat spec check --expect-shape gitops-app` refuses another shape, and `/system:ship` starts with `cplat system ship start`, so `/component:release`, `/system:plan` and `/system:ship` make no `cplat shape` call. Update the plugins (`/plugin marketplace update`).

**Unattended runs cost about 8 % less: headless sessions write the 5-minute prompt cache, a unit session gets its briefing once, and the test review runs on Sonnet (#1233).** Journey 35 paid the 1-hour cache-write price for every `cplat headless` session although none idled 5 minutes, printed the 10 k-character unit briefing again on each `cplat component ship unit`, and ran the closed test-review checklist on Opus. `cplat headless` now starts `claude -p` with `CLAUDE_CODE_PROMPT_CACHE_TTL=5m` unless you set the variable yourself (the coordinator session keeps its default). `cplat component ship unit` prints the shape and where the run stands; `--brief` adds the briefing, which a build unit asks for on its first call and a ship unit gets from `ship start --unit`. `/component:build` spawns the Test-review mode reviewer with `model: "sonnet"`; verification and the architect stay on Opus. Update the plugins (`/plugin marketplace update`).

### Fixed

**`/component:release` no longer tags a commit whose image the tag job's scan will reject, and no longer reports a release done before its image exists (#1177).** Main's ci run scans the image for fixable HIGH/CRITICAL vulnerabilities but only reports them (exit-code 0); the tag's `release-image` job runs the same scan with exit-code 1. `cplat component release wait --commit` gave `GREEN` without looking, so journey 35 pushed v0.1.0 of a website, its `release-image` job failed on two libssl CVEs, no `0.1.0` image existed, and the release still said "ready for prod promotion". Now `release wait --commit` reads the scan in the image jobs' logs of main's run and refuses the tag (`RED:`) naming the CVEs, with the next step (a patched base image, or wait for the upstream fix); a log it cannot read after one retry gives `GREEN` with a `WARNING:` line instead of blocking. After the push, the new `cplat component release wait --tag vX.Y.Z` waits for the tag's own ci run: `GREEN` once its `release-image` (or `publish`) job passed, `RED:` with the cause and the next step otherwise, and the release stops there instead of reporting it done. Update the plugins (`/plugin marketplace update`).
Caused by: #490

**`cplat next` reads its sources in about 3 s instead of 10 to 20 s, and a source that times out no longer adds a promote or ship item (#1225).** Each call read every record text of the whole run store for 31 days (one graphql query per 3 days), 6 to 12 s on a healthy network, so the run records and GitHub sources often missed their 20 s limit, the screen asked "Try again?", and the deploy step derived from the partial state showed a false "1 release to promote". The run store now keeps each day it read in the local state directory, keyed by the day's git tree id: one small query asks the tree ids and only changed days (mostly today) are fetched again. The store status is asked once per call instead of three times, and the gitops-app read of the deploy step runs beside the run queue's GitHub reads. When the repo, runs, GitHub or run queue source fails or times out, `cplat next` leaves out the deploy-step and ship items rather than guess them.
Caused by: none

## [5.34.4] - 2026-12-04

### Fixed

**A prod promotion PR no longer reuses a stale "no staging smoke record" (#1216).** The run-store read that a promotion preview keeps for its `--pr` run (#1196) was kept even when it found no smoke record, so a staging smoke recorded after the preview, or by `cplat instance verify staging` to fix the warning, stayed hidden for 30 minutes and the PR body got a false WARNING. Now only a read with a green dev and a green staging smoke is kept, and every new ship or verify record of the repo drops it; a retry after a network drop and the reuse of a green read work as before.
Caused by: #1199

**`cplat component ship start --detach --answer` prints the answer it was given (#1217).** The detaching call printed the last
answer stored in the run state, which was the answer of the previous resume: the new answer travels only in the headless
process's environment and is stored once that process starts. Now the hand-off prints `answer passed to the run: <answer>`, never
an earlier answer, and says `answer not passed` when the run is still running and asks nothing.
Caused by: #753

**A new package is added by a dependency task that the build runs before the acceptance tests (#1218).** A plan could add a library the acceptance tests import (a database driver, testcontainers) inside a code task, so the red-tests step met `No module named …`, could not add the package itself and had to escalate. `cplat spec check` now refuses a plan that is not yet building when a task lists a manifest or lock file (`pyproject.toml`, `uv.lock`, `package.json`, `go.mod`, `pom.xml`, `*.csproj`, …) beside code or criteria: the package goes into its own task of only those files with `covers: []` and no `depends_on`. `cplat component build schedule` names such tasks on a `before tests:` line, and `/component:build` runs them at the start of Phase 1. Update the plugins (`/plugin marketplace update`).
Caused by: none

## [5.34.3] - 2026-12-03

### Fixed

**A command the unattended allowlist denies now escalates as `platform`, and coders undo a stray change with Edit (#1209).** In journey 33 a headless coder ran `git checkout tests/conftest.py` to undo an import that `lint-fix` had reordered outside its task; the allowlist denied it, the unit escalated, and the coordinator stated cause `environment`, so the platform's own defect was neither filed nor counted. An escalation whose reason names a denied command (Claude Code's `Permission to use … has been denied`, an allowlist that refused a command, a call blocked until someone approves it) is now recorded as `platform` by rule `permission-denied`, also when `environment` was stated, and filed. The coder brief of `/component:build` says to undo a change outside the task's files with Edit, never `git checkout` or `git restore`. The allowlists stay as they are: `git checkout -- *` or `git restore *` would also allow `git checkout -- .`, which discards a coder's uncommitted work. Update the plugins (`/plugin marketplace update`).
Caused by: unknown

**`cplat system ship wait` reports a held repo at once instead of after the other repos finish (#1210).** In journey 33 the api repo escalated and the driver held it for the person, but the wait kept answering `WAIT: driver still going` until the web repo had shipped, so the api sat idle for 19 minutes. The wait now ends with `HELD: <repo>: <reason> (cause <cause>)`, the repo table and the `cplat system ship repo resume <repo> --answer '…'` line as soon as a repo is held, while the other repos keep running; a later wait does not report the same hold again. `/system:ship` prints it, waits on, and resumes the held repo once the user has answered or fixed it. Update the plugins (`/plugin marketplace update`).
Caused by: unknown

## [5.34.2] - 2026-12-02

### Fixed

**`devbox run cluster-up` waits while images still pull, says how to go on when it stops, and no longer prints `compgen: command not found` (#1192, #1193).** The Postgres pre-pull check used `compgen`, which the bash devbox puts on PATH does not have: every run printed an error line and the pre-pull never saw a cluster repo's `rendered/<cluster>/operators/` layout. It now uses a plain glob test. The waits for Traefik's CRD job and for every operator and Argo CD rollout had fixed 240/300 s timeouts and stopped with only kubectl's `timed out waiting for the condition` when registries were slow. They now go on while their namespace makes progress (a pod still pulling or creating, or one more container ready) and fail after `CLUSTER_WAIT_TIMEOUT` seconds without progress (default 300) or `CLUSTER_WAIT_MAX` seconds in all (default 1200). On a timeout cluster-up names the pods that are not ready with their state and image, says to re-run `devbox run cluster-up` (it reuses the cluster), and prints the `kubectl get pods,events` command. **Action:** run `/platform:update` in gitops-app and cluster repos.
Caused by: #1164

**The reviewer's git calls are no longer denied in an unattended ship (#1194).** In journeys 31 and 32 the `svc:reviewer` of a headless `/component:ship` ran `git -C <repo> diff …` and compound calls with `;` and shell variables; none matches the repo's allowlist (`git diff *`, `cat *`), so each was denied and the review saw no per-file diff. The reviewer now runs one plain command per call from the repo, never `-C`, `;`, `&&` or variables, and a test checks that every git command its prompt shows matches the allowlist of every template. The allowlists stay as they are: a `git -C * diff *` rule would also allow writes such as `git -C . reset --hard diff`. Update the plugins (`/plugin marketplace update`).
Caused by: unknown

**`plan-check` runs the repo's detect-secrets on the plan, so planner prose no longer fails the plan PR in CI (#1195).** A plan line such as "`PGPASSWORD` from the Secret `<name>`" reads as a Secret Keyword to detect-secrets: `/system:plan` pushed it, and CI's `security (detect-secrets)` check failed the PR, which cost a fix commit and a CI round. Now `devbox run plan-check` (which the planner and `/system:plan` run before the push) runs the same hook, with the repo's baseline and filters, on each plan and its spec's files, and names each flagged line with the fix: reword it, or end a false positive with `<!-- pragma: allowlist secret -->`. The baseline is never rewritten by the check. Update the gitops-app with `/platform:update`.
Caused by: unknown

**A run-store timeout no longer leaves an unremovable WARNING in a prod promotion PR (#1196).** The prod evidence read the run store once: one timeout or dropped connection wrote "the staging smoke … could not be checked" into the PR body, and nothing could refresh it short of closing the PR. Now the read is tried again with the backoff of the other `gh` calls (10 s doubling to 60 s, up to 5 min), the `--pr` run reuses the records its `--dry-run` preview read in the last 30 minutes instead of reading them again, and `cplat instance promote --refresh-evidence <pr>` reads the records again and replaces the Evidence section of an open prod promotion PR. A PR whose evidence could not be read names that command. A red staging smoke still gives a WARNING.
Caused by: unknown

## [5.34.1] - 2026-12-01

### Fixed

**A platform update of a uv-workspace python repo keeps its environment, its `.dockerignore` entries and its lint green (#1188).** The update replaced devbox's `shell.init_hook` without a word, and the template's `uv sync --all-extras` removed the workspace members from `.venv` (the tests then failed to collect); the template's `.dockerignore` dropped the repo's own excludes such as `**/data`, `**/*.db` and `**/.env`; and the template's `scripts/deps_pyproject.py` and `scripts/contract_pytest.py` failed stricter ruff rules (FURB `re.M`, a shebang on a file that is not executable, import sorting that depends on the repo's isort settings). Now the template's hook adds `--all-packages` when `pyproject.toml` has `[tool.uv.workspace]`, a replaced hook is named in the update's notes with its old lines, the repo's own `.dockerignore` entries are kept below the template's (entries of the previous template are not), and the scripts pass those rules. Update the plugins (`/plugin marketplace update`), then run `/platform:update`.
Caused by: none

## [5.34.0] - 2026-12-01

### Added

**External components set their namespace and skip a chart's CRDs per environment (#228).** `external.envNamespace: {dev: ai-ops-dev, staging: ai-ops-staging}` names the namespace of each environment (missing environments use `external.namespace`, then `<system>-<env>`), and `external.helm.skipCrds` (`true` or `{staging: true}`) skips the chart's `crds/` folder, so dev and staging can share a cluster while prod keeps its namespace. Render fails when a helm component deploys into one namespace in two environments of one cluster and warns for a kustomize component. `cplat` reads each environment's namespace. A namespace change never prunes the old one: render prints an `UNMANAGED` line and the old resources stay until you delete them. See the [external-components guide](EXTERNAL-COMPONENTS.md). **Action:** a repo whose helm component runs in two environments of one cluster under one `external.namespace` now fails to render until you set `envNamespace` for one of them; other repos render unchanged.

## [5.33.1] - 2026-11-30

### Fixed

**`cplat pr wait --merge` no longer merges a pull request twice when GitHub reports a merge as failed that landed (#1184).** After a failed `gh pr merge` the land read the pull request once, saw it still open (GitHub's API lags its base for a few seconds) and hinted "run the merge again", which wrote a second, empty squash commit. Now it reads the pull request and its base again for about 30 s, and a commit on the base whose subject ends in `(#N)` counts as the merge. While that stays unknown, the hint says to check the pull request and the base first. A `pr wait --merge` on a pull request whose squash commit is already on the base stops and says so, without merging or waiting for checks.
Caused by: none

## [5.33.0] - 2026-11-30

### Added

**A cluster repo keeps hand-written Argo CD applications per cluster, called extras, and its generated tree is now `rendered/` (spec 227, [ADR-139](adr/139-cluster-repo-extras-and-the-rendered-tree.md)).** Put `Application` files in `extras/` (or `clusters/<name>/extras/` with `clusters`); `devbox run render` checks them, copies them into the cluster's tree beside a sticky `platform-extras` root, and prints `EXTRAS:` and `UNMANAGED:` lines. Removing an extra deletes only its `Application`, promotion leaves extras alone, and `/platform:doctor` shows each extra's sync and health. The generated tree moves from `cluster/` to `rendered/`, and `/platform:update` makes the move. The cluster guide has the new "Extras" section, with how to adopt a running application in place. The `cluster` plugin is 1.7.0. **Action:** run `/platform:update` in each cluster repo, merge, then run `KUBE_CONTEXT=<ctx> REPO_TOKEN=<token> devbox run bootstrap <cluster>` once per bootstrapped cluster; until then its roots point at the removed `cluster/` path and Argo CD syncs nothing (it prunes nothing either).

### Fixed

**The system ship driver's planned end at the gitops entry is no longer read as a death (#1165).** Since 5.32.0 the driver starts through `bash uv-script.sh` on uv's temporary Python, so the pid the state recorded was the `uv run` wrapper's, while the driver wrote its own pid into its progress file. The progress file was ignored, and seconds after `/system:ship` started, the run escalated with "system ship driver ended twice ... cause environment". The driver now also writes its session id, which is the recorded pid because the spawn starts a new session, so its progress file is read whatever wrapper sits in between. A detached process whose wrapper has ended also counts as running while a process of its session still runs it. Update the plugins (`/plugin marketplace update`).
Caused by: #1157

**`cplat instance promote --smoke` and `cplat system wait` read the system's own cluster, not a current context another session switched (#1166).** Without `--context` or a configured context, the staging wait used the kube current context. If that context pointed at another system's cluster with an app of the same resource name (`addon-postgres-dev`), the check "is this the system's cluster" passed there, and the wait gave up after 9 minutes. The wait now takes the context the system ship run recorded, else the `k3d-<system>-local` cluster that `cluster-up` makes when the kubeconfig has it, before the current context. Only apps named after the system's components count in that check, so the wait stops at once, naming the context, on another system's cluster. Update the plugins (`/plugin marketplace update`).
Caused by: #490

**`cplat next` lists an open prod promotion pull request as yours, with its link and the merge command (#1167).** While the prod promotion PR waited for the person's review and merge, `cplat next` said "Nothing is waiting for you … You can walk away", because only a promotion that was not opened yet gave an item. An open pull request from a `promote/…-prod` branch of the gitops repo is now the person's item, in the gitops repo and in the component repos it pins: what it pins, its CI and gate evidence, its link and `gh pr merge`. The promote item it already carries is no longer offered a second time.
Caused by: unknown

**`/resource:restore` ends an Argo CD sync stuck in Running, then syncs, and names a wedged controller (#1168).** A sync in retry keeps only `status.operationState` at `Running` once Argo CD removes the application's `.operation`, so the discard neither ended it nor sent its own sync, waited 10 minutes and kept the copy; finishing it took a hand patch and a controller restart. A sync still running for an older revision (or a retry that never ran) is now ended the way `argocd app terminate-op` ends it, and the discard sends its own sync once it is closed out, again when the controller swallowed the first request. A controller that does not act is said within two minutes, with the next step (restart `argocd-application-controller` with `kubectl`, then run the discard again); no hint needs the argocd CLI any more.
Caused by: #795, #1158

**`/platform:update` keeps the repo's `.gitignore` entries, never commits what the repo ignored, and prints an undo that keeps local data (#1173).** The template's `.gitignore` replaced the repo's, so a `--migrate` of a 4.x repo dropped entries such as `app/data/` and committed thousands of local data files and SQLite databases; the printed undo (`git checkout main && git branch -D …`) then deleted those files from disk. Now the repo's own entries are kept below the template's (the report lists them under `kept in .gitignore`), the commit leaves out any file the old `.gitignore` ignored and names it, and the undo drops the commit with `git reset`, restores the changed files and removes only the template's new files, so ignored files stay. When the template's `ci.yml` drops a self-hosted `runs-on`, the `replaced .github/workflows/ci.yml` note names it and says how to keep it (`gh variable set CI_RUNNER --body <label>`).
Caused by: unknown

**A repo whose tests live outside the shape's test folder can name them in `test_globs` (#1173).** cplat took a shape's test globs only from `shapes.yml` (`tests/**/*.py` for a Python service), so in a repo with its tests in `app/tests/` `cplat spec trace` reported every criterion as untraced and stopped `/component:build` and `/component:ship`, and `cplat spec test-diff`, `cplat component build tests` and the mutation check ignored those tests, which turned the acceptance-test integrity check off. A non-empty list `test_globs: ["app/tests/**/*.py"]` in the committed `.platform-settings.yml` now replaces the shape's globs for trace, test-diff, build tests, mutation, validation and the spec checks; any other value is refused with one line, and `cplat shape` prints the globs in effect and where they come from. pytest still takes its paths from the repo's `pyproject.toml` (`testpaths`); see [Adopting, Tests outside `tests/`](ADOPTING.md#tests-outside-tests). Update the plugins (`/plugin marketplace update`).
Caused by: none

## [5.32.0] - 2026-11-30

### Added

**The gitops render writes the system model into the cluster for the ai-ops engine (spec 226).** For each environment that sets `engine`, `render.py` writes the ConfigMap `ai-ops/ai-ops-model` (key `model.json`, the `cplat model show --json` document) with its own ApplicationSet, one per cluster; pins re-render it and `--check` names the environment. **Action:** run `/platform:update` in gitops repos that declare `engine`.

### Fixed

The dispatcher loop no longer dies when it restarts itself on new platform code: the restart names bash by its absolute path, since `os.execv` does not search `PATH` (#1146).

Caused by: #1124

**Detached cplat processes outlive the launcher's Python, and a ship taken over in the session forgets its dead run process (#1148, #1149).** The headless component ship, the system ship driver, its repo sessions, detached waits and the console's actions ran on uv's temporary Python, which uv deletes when the launching `cplat` call ends, so they died at once and escalated with cause `environment`. Every cplat process cplat starts now gets its command from one helper that runs it through `scripts/uv-script.sh` when the interpreter is uv's temporary one, as the dispatcher has since #1124. After `/component:ship --here` took over an escalated hand-off, the ship state kept the dead process: the Stop hook named its pid and `ship wait` escalated the run again. The takeover now drops a run process that is no longer running, the Stop hook never names a pid that is not running, and `ship wait` in the session that owns the run says so (`OWNED:`) instead of repeating an old result.
Caused by: #822, #753

**Coordinators no longer ask for foreground subagents, which Claude Code starts in the background anyway (#1150).** `/component:build`, `/component:ship`, `/component:plan`, `/component:fix`, `/component:release` and `/system:ship` asked for `run_in_background: false`, but current Claude Code runs every subagent async and hands back by notification, so each agent cost the coordinator an extra turn and a remark on the mismatch. The prompts now say that subagents report by notification: start independent ones in one message, then wait, never polling or doing their work meanwhile. Update the plugins (`/plugin marketplace update`).
Caused by: none

**A person's own request to promote is the override of a spec's environment limit, and an access answer no longer sets one (#1151).** A Recommended "Yes, dev only" answer to an access question became `environments: [dev]`, which then refused the person's explicit "promote to staging" and "open the prod PR", and the prod question put "hold" first. The product-manager now sets `environments:` only from a question asked as `limits to <envs>`; the `cplat instance promote` refusal names the request first, with the flag to run (`--accept-environment-limit "Requested: <the person's words>."`, also `override` in the dry-run JSON), and `/instance:promote` takes the request as the person's yes, records it and notes the limit in one line. Update the plugins (`/plugin marketplace update`).
Caused by: #790

**`cplat pr wait` no longer reports "no CI checks" right after waiting out GitHub's rate limit (#1152).** The time cplat slept until the API's reset counted towards the 300 s no-checks grace and the wait's timeout, so the first empty answer after a 10-minute pause ended the wait although every check had passed, and a restore discard stopped before its merge. Time spent waiting for the rate limit now counts towards neither (nor towards the other grace periods of the wait), and the checks are read again after such a pause before anything is reported.
Caused by: #436

**`/resource:restore --discard` deletes the copy only after Argo CD has synced the discard, and says so when the copy comes back (#1153).** The discard deleted the restored cluster as soon as its pull request merged; Argo CD's selfHeal, still on the restore's revision, re-created it, and with `prune: false` nothing removed it, so the discard waited 30 minutes for volumes that never went. It now waits until the addon application's last sync is the discard's merge commit or a later one, and starts that sync itself (without prune) when Argo CD would not, since it never auto-syncs a change that only removes a resource. A copy that is re-created after its deletion now ends the discard at once with the reason, instead of a silent 30-minute wait.
Caused by: #443

## [5.31.0] - 2026-11-29

### Added

**Private GitHub Packages dependencies install in the image builds of `web-nextjs` and `service-typescript` (#965).** The image build could not read a private `@<owner>` package, so a repo that depended on one failed in Docker while `devbox run install` worked. The Dockerfiles now use frontend `dockerfile:1.10` and mount `PACKAGES_READ_TOKEN` as a BuildKit secret (`NODE_AUTH_TOKEN`) for the strict install, so the token is in no layer, build argument or history; CI passes it to the install steps and the image build, and the build works unchanged without it. `/platform:doctor` reports a missing `PACKAGES_READ_TOKEN` when `.npmrc` or `pyproject.toml` reads private packages. Update with `/shared:update-service`, then `gh secret set PACKAGES_READ_TOKEN` ([spec 104](specs/104-generated-repos-build-and-observe/spec.md)).

**`/system:status` shows the revision Argo CD synced next to the head of main (#1083).** After a merge Argo CD can stay on the old revision for minutes and the status showed only its health. With a kube context, `cplat system status` now prints an "Argo revision" section per cluster, and a line when Argo has not picked up the latest merge yet.

**`/issue:triage` asks reporters plainly and closes what needs no work (#177).** Triage named internal terms and asked for fields the issue form already holds, and confirmed question, duplicate and wontfix issues stayed open for ever. Now the batch names the missing form fields, plain reporter comments are checked (thanks, each missing item in plain words, no spec numbers or labels, a days-and-reopen sentence), and `cplat issue triage act` closes the confirmed question, duplicate, wontfix and silent `needs-info` rows as not planned, only when a person names them in `--rows`; an unattended run closes nothing. A closed `needs-info` issue its reporter answers is requeued and reopened. The days of silence come from `needs_info_close_days` in `.platform-settings.yml` (default 14). The hard rule `triage-never-closes` now reads "never close an issue without the user's confirmation" ([ADR-130](adr/130-triage-closes-confirmed-issues.md), [spec](specs/177-triage-asks-reporters-plainly-and-closes/spec.md)). Update the plugins (`/plugin marketplace update`).

**Change quality: fix causes and attempts to done (spec 223).** A `fixed` fragment now ends in a checked `Caused by: #<PR> | v<X.Y.Z> | none | unknown` line (`cplat platform pr-check` verifies it on GitHub, CI checks the form), `cplat platform change-quality [--since vX.Y.Z] [--json]` reports per release the fixes it caused, their blast radius and the change-failure rate, and the `Chains:` block of `cplat platform runs report` groups ship, build and fix runs into chains with attempts to done and chain cost ([spec](specs/223-change-quality-fix-causes-and-attempts/spec.md)).

**The code blocks of the reader pages are marked, and the fast suite runs them (spec 225).** A reader copied commands from a page that no longer matched the platform. Each fenced block on a reader page now carries a `<!-- sample: … -->` marker (`fast`, `e2e`, `output`, `illustration` or `manual: <reason>`; `{/* sample: … */}` in `.mdx`). `devbox run test-fast` runs every `fast` block on a scratch repository without network, and the cluster e2e runs the `e2e` blocks. `scripts/check-docs.py` now fails an unmarked block, a `cplat` command or flag that does not exist, an unknown shape or `<plugin>:<agent>`, and a stale generated list (`--write-generated` rewrites it) ([spec 225](specs/225-reader-docs-whose-samples-run-and-that/spec.md)).

**The reader pages follow a style guide, and a glossary explains the platform's terms (spec 225).** Long sentences and walls of text made the guides hard to follow for a newcomer, and terms such as system, resource or instance were used without being explained. The new [style guide](STYLE-GUIDE.md) sets the bar (ADR-136): a lead of at most 2 sentences and 50 words, sentences of at most 35 words, a mean of 20 per page, paragraphs of at most 100 words, and no replaced term such as `addon`. The new [glossary](GLOSSARY.md), on the site under Reference, defines each term in one or two sentences, and the first use of a term on a page links to it. Every reader page was rewritten to that bar, and `scripts/check-docs.py` now fails a page that breaks it, with file and line ([spec 225](specs/225-reader-docs-whose-samples-run-and-that/spec.md)).

### Changed

**`/component:release` asks for the release target once (#1030).** Phase 1 ran `cplat component release target` for its lines and then `target --json` for the values, two coordinator turns per repo. `target --json` now carries the same lines in a `lines` field, and the command makes one call, shows `lines` and reads the values from that result. A refusal still exits 1 and stops the release. Update the plugins (`/plugin marketplace update`).

**`cplat pr wait` tells checks that never started apart from failures (#1084).** When GitHub Actions cannot start (a billing or spending-limit block on a free private repo), every check reports a failure without having run, and nothing stops a manual merge. The wait now ends with `NOT RUN: … never started` instead of `RED`, records the result `not-started`, and points to `devbox run ci` as the local merge gate. A run in which any check did start is still red.

**The red check of an amended spec judges only the tests of its new or changed criteria (#1094).** When a spec was amended after it was built, the red check of build Phase 1 sent the passing tests of the built criteria back to the tester as `passes`, so the build could not freeze the tests of the amendment without a person. Now `cplat component build tests <id> --red` adds `--spec <id>` for a spec whose Changelog has an `amended` line after a `done` line, and `cplat quiet test-fast --red --spec <id> -- <files>` judges only the tests that trace to a criterion new or changed since the spec's last `done` commit. Every other test must pass and prints `passes (not judged: <ids> unchanged)`; one that fails prints `regression`, and the build escalates with cause `code` before any coder runs. A spec built for the first time is checked as before ([ADR-131](adr/131-an-amended-spec-judges-only-the-tests-of-its-changed-criteria.md), [spec 205](specs/205-acceptance-tests-are-proven-passable/spec.md)). Update the plugins (`/plugin marketplace update`).

**The dispatcher loop restarts itself when its platform checkout moves (#1108).** `cplat dispatch start` kept the code it started with while its units already ran the newer checkout, so merged fixes to the loop needed a manual restart and a lazily imported module could come from the newer code. After a cycle with no unit running, the loop now compares the checkout's commit with the one it started at and, when it moved, releases the lock and re-executes itself (same pid, same log); its state is on disk and nothing is lost.

**The seam tests of spec 178 share one plain ship run instead of repeating it four times (#1115).** Four tests of `test_178_seam.py` each ran `cplat headless` on a freshly built world, 20–26 s apiece, although they only read what one unchanged run leaves behind. A module-scoped fixture now runs it once; the three variants that change the world keep their own run, and no assertion changed.

**Two prompt rules the 2026-W47 retro found unused are retired (#1116).** The web and svc-java testers lose the "never the whole page" rule, whose cause, #478, occurred in 0 of 2787 runs; their register entries are marked `retired` with the retro as the reason. The spec-format rule for striking a superseded criterion stays, because AC-183.8 requires it. Update the plugins (`/plugin marketplace update`).

**A docs-only land no longer waits for a code PR's catch-up e2e, and a green e2e is kept when `main` moved only outside its scope (#1068).** Docs PRs waited about 35 minutes behind a code PR that held the merge lock through its cluster e2e after an update-branch, and lock waits reached 26 minutes. Now a land inside the e2e scope releases the lock's flock under a catch-up claim while its checks run, so lands outside the e2e scope merge in a fast lane; in-scope and release lands still queue. When the commits that arrived since the last green e2e are all outside the e2e scope, the land keeps that e2e and cancels the new head's e2e runs after the merge. Every land records its lock and catch-up waits, and `cplat platform runs report` shows the median and p90 per docs and code lands ([ADR-089](adr/089-every-merge-into-main-holds-the-repo-merge-lock.md), [spec 220](specs/220-a-docs-only-land-does-not-wait-for-a/spec.md)).

**The docs site got a clearer look: steps, asides and tabs, four theme-coloured diagrams, a contrast-checked theme and a new real recording (spec 225).** The quickstart and the local-cluster page now show their numbered steps as Starlight steps, prerequisites, warnings and failure hints as asides, and macOS and Linux commands as tabs; the landing page has one call to action and cards to Get started, Concepts, Scenarios and Guides. The SDLC loop, GitOps and promotion, environments and the domain model each have a diagram that is inlined at build time and follows the light or dark theme (ADR-137). The theme's text, links, code and headings meet a tested contrast bar, and a build check fails on any third-party request and on a code block without its copy button. The terminal recording, GIF and screenshots come from one real local run with neutral names; `docs/media.yml` lists every recording and screenshot with the command, version and date, and `scripts/check-docs.py` fails an image without alt text or a listing, and a recording that shows a home path or account ([spec 225](specs/225-reader-docs-whose-samples-run-and-that/spec.md)).

### Fixed

**The postgres add-on no longer waits minutes for the deletion of its finished bucket-wait Job (#1010).** The wait Jobs (bucket and backup plugin) carried `HookSucceeded`, so Argo CD waited for the foreground deletion of the finished Job and its pod before it went on; on a first prod sync the add-on stayed OutOfSync for about 8 minutes. The Jobs now carry only `BeforeHookCreation` and `ttlSecondsAfterFinished: 300`, so Kubernetes removes them in the background. **Action:** re-render with `/platform:update`.

**The e2e and smoke image builds no longer fail on a Docker Hub rate limit (#1045).** Every job that builds images logs in to Docker Hub when the repository secrets `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` are set (one pinned `docker/login-action`); without them (forks, a repo without the secrets) the step is skipped and the build runs anonymously as before. The e2e scripts build through `e2e_docker_build` (`tests/e2e/lib/docker-build.sh`), which retries once after a `429` in the build output. The owner adds the two secrets.

**A test of a changelog criterion no longer breaks at the release (#1071).** `tests/cplat/changelog_support.py` has `changelog_entry(match)`, which searches the fragments and the released paragraphs of `docs/CHANGELOG.md`; the tester prompt names it, and `cplat platform rules check` fails (`changelog-glob`) a test that globs `docs/changelog.d` without also reading `docs/CHANGELOG.md`.

**`cplat dispatch resume <spec>` removes the `needs-decision` label its own escalation put on the spec's tracked issues (#1073).** Before, the verb found the issues only through the spec's worktree unit and printed `resumed: spec …` while the spec stayed `held: needs-decision`, and the label came back with each escalation. Now it finds the issues through every unit of the spec and the spec's `tracks`, removes the label where the dispatcher's escalation comment is on the issue, and prints `still held: spec …: #N …` with the reason (exit 1) when a label a person set stays or the removal fails.

**The dispatcher keeps its platform checkout current and shows where it stands (#1074).** Units ran on the platform checkout the dispatcher was started in, so fixes merged to `main` later (for example the red-check fix #1051) never reached them and the units kept failing with the old bug. `cplat dispatch status` now shows a `platform:` line with the commit the units run on and how many commits it is behind `origin/main`; before each unit starts, the dispatcher fetches and moves a clean, detached platform checkout to `origin/main`. A dirty or branch checkout is left alone, and `status` and any escalation name it and how far it is behind.

**The land resolves conflicting plugin versions itself (#1075).** A pull request that bumped a plugin version in `plugin.json` and `marketplace.json` while `main` bumped it too was held as "rebase is a human decision". The land now takes the higher version (one patch above main's when the branch's is not higher), merges the rest of the file as text, and still hands any other conflict to a person; ADR index rows and `docs/backlog.md` were already resolved this way.

**A land checks the prompt bytes of the merged tree before it catches a PR up (#1076).** Inside the merge lock, when the base and the branch each fit the prompt baseline but together pass it, the land now stops before the update with a land problem that names the overshoot and the next step (shorten the prompts or rebaseline), instead of failing late on CI after the wait.

`cplat pr wait` waits out a lost network up to its own timeout, prints one line a minute and does not hold the merge lock meanwhile (#1077).

**The dispatcher no longer starts, or keeps holding, a spec that another session already shipped (#1078).** A spec merged elsewhere after the backlog snapshot was read still got a ship unit, which reset its branch to `origin/main` and was held as `needs-decision`. Before a ship start the dispatcher now fetches `origin/main` and skips a spec whose status there is `done`, and each cycle clears the hold of a spec that is no longer draft, approved or building on main.

`cplat dispatch sensor install` no longer writes uv's temporary Python into the status line command: it picks the first `python3` on PATH outside uv's cache and checks that the written command runs before it reports success (#1095).

**A dispatcher restart or land works on the remote branch, not a stale local one (#1101).** Before a unit is restarted or its land starts, the worktree's branch is fast-forwarded to `origin/<branch>` when it is behind and the tree is clean, so a conflict already resolved and pushed is no longer reported again as a human decision. A diverged or dirty branch is left as it was.

**Dispatcher escalation reasons say the reason (#1107).** A red pull request escalates with the first red check's name and the first line of its failure summary instead of a cut from the middle of the log, and a fix or draft session that ends without a pull request reports its own last message instead of "finished" (the headless result file now carries it as `message`).
Caused by: unknown

**The build of an amendment adds a dated `done` line to the spec's Changelog (#1109).** A spec that is already `done` and amended in place got no new `done` bullet when a fix or ship built the amendment, so the red check of the next amendment (AC-205.8) compared with the old `done` commit and judged the earlier amendment's criteria again. `cplat pr open` now appends the `done` bullet to an amended, done spec in a PR that also changes files outside `docs/`.
Caused by: unknown

`cplat dispatch prioritize <item>` now lifts the `held: filler only` hold of that item in mode `plan`, so a prioritized P2 or enhancement item starts without relabelling (#1110).
Caused by: unknown

**Run statistics no longer count a unit's continued build as abandoned or show every repo's shape as unknown (#1117).** A unit session's `runs begin build` without `--spec` now continues the open build run instead of finishing it as abandoned and starting a second one, and the retro reads a run's own recorded `shape` when its agent entries carry none.
Caused by: unknown

**`cplat quiet test-fast` sizes its pytest workers by the machine load and names an overloaded machine (#1119).** Every dispatcher unit ran `pytest -n auto`, so several units started several times the CPU count in workers, and the fixed 9-minute cap turned a slow, healthy run red. `test-fast` now uses the CPUs the load leaves free (at least 2), and a run that gives up while the load is at or above one per CPU reports `environment: machine overloaded (load X)`.
Caused by: unknown

`cplat dispatch start --detach`, the loop restart and every unit start no longer run on uv's temporary Python, which uv deletes when the launching `uv run` exits: they go through `uv-script.sh` then, and a detach refuses such a path (#1122).


Caused by: #1096

**The red check of a spec delivered over several PRs judges only the criteria its verification has not yet marked met (#1133).** A later PR can now freeze its acceptance tests; the tests of the criteria an earlier PR built must pass, and one that fails is a `regression`.
Caused by: unknown

`cplat dispatch start` runs units on the platform checkout its launcher came from when `CPLAT_PLATFORM` is unset, not on the repo's own, possibly stale checkout; `dispatch status` names that platform (#1135).

Caused by: #1124

**`/resource:add` no longer tells agents that point-in-time recovery is missing (spec 187).** The command said "PITR and pooling are not provided", although database backups have included continuous WAL archiving since spec 117 and `/resource:restore <db> --env <env> --to <time>` restores to a point in time. It now names that restore and says only that connection pooling is not provided. Update the plugins (`/plugin marketplace update`).
Caused by: #686

**The red check of an amended spec no longer judges tests of other specs that share its test file (spec 205).** A test that names another spec's criterion (`# AC-189.1`), or that names none and was not added or changed by the build, took the amended spec's criteria from the whole file. Its pass then stopped the build. Now such a test is unjudged and must only pass ([spec 205](specs/205-acceptance-tests-are-proven-passable/spec.md)).

Caused by: #1103

**The service-typescript image has a size budget the platform CI checks (#968).** The template already loads only the OpenTelemetry instrumentations it uses (http, fastify, pg, pino) instead of the auto-instrumentations bundle; the `smoke-test-service-typescript` job now measures the unpacked filesystem of every variant with `docker export | wc -c` and fails above 250,000,000 bytes, so a larger base image or an instrumentation bundle cannot slip in.

## [5.30.0] - 2026-11-24

### Added

**The UX step is measured on a website plan, and it is chosen more precisely (#1059, #1060).** `cplat platform runs benchmark ux-plan --plugins plugins --dir <system-ship folder>` plans a fixed website spec (a status page) on system-ship's trusted `bench-files-web` clone, so the ux-designer runs. The run counts as done only when the plan wrote a current `ux.md` that passes `cplat spec check` and that the architect's design names. The eval gate, and so the platform release, asks for this benchmark only when a prompt under `plugins/web/` or `scripts/cplat/spec_ux.py` changed; every other release runs `quick-task` and `build` as before. `cplat spec ux` now also recognises inputs, rows, labels, headings, edit mode, keyboard focus, empty and loading states, screen readers, and a person typing, pressing, opening or saving. Server and build wording no longer counts as visible: a container image, JSON fields, a page size, a response header, what the logs show. On 41 labelled criteria from the journey and demo website specs, misses go from 15 to 0 and false hits from 7 to 0; a spec's `ux:` field still decides first ([spec 222](specs/222-the-ux-step-is-measured-on-website-plans/spec.md)).

**A Java library shape: `/component:new <name> <description> --type library --lang java` (#718).** Code shared by several Java services had no managed home: Java offered only the Spring Boot service. The new `library-java` shape creates a plain Maven library `<group_id>:<project_name>`: JDK 21, the service's tooling and gates (Spotless + Checkstyle + compile, JUnit 5 with an 80 % JaCoCo line gate, trivy or OWASP Dependency-Check + detect-secrets), a sources jar, no Spring Boot, no image and no deployment. A release tag deploys it to GitHub Packages (`maven.pkg.github.com/<owner>/<repo>`) through the `publish` CI job and `devbox run publish vX.Y.Z [--dry-run]` ([ADR-125](adr/125-library-releases-publish-to-github-on-the-tag.md)): the tag is the version (`pom.xml` keeps `0.0.0-SNAPSHOT` and `/component:release` writes only the CHANGELOG), a commit that is not the tagged one publishes nothing, and a rerun of the same tag is a no-op. The library's `CLAUDE.md` says how another repo depends on it (the `github` repository, a `read:packages` token as the Maven server, `PACKAGES_READ_TOKEN` in CI). The `svc-java` agents (0.9.0) serve both Java shapes; a system's `system.yaml` accepts `type: library, lang: java`. Detection changed: a bare `pom.xml` is now a Java library, while one next to a `Dockerfile` or referencing Spring Boot (and any Gradle build) stays `service-java`. Update the plugins (`/plugin marketplace update`) to get `svc-java` 0.9.0 ([spec 217](specs/217-a-java-library-shape/spec.md)).

**A .NET service shape: `/component:new <name> <description> --lang csharp` (#719).** A team on .NET could not build its backend on the platform. The new `service-dotnet` shape creates an ASP.NET Core minimal API service on the pinned .NET 10 LTS with the same guarantees as the other services: the canonical `devbox` recipes and gates (`dotnet format` + the .NET analyzers with warnings as errors, xUnit with an 80 % line coverage gate, trivy over the NuGet lock files + detect-secrets), `/health` and `/ready` as ASP.NET Core health checks, `/metrics` (prometheus-net, HTTP request metrics by route), JSON log lines that carry the trace ids, OpenTelemetry tracing when `OTEL_EXPORTER_OTLP_ENDPOINT` is set, smoke tests of category `smoke` (and `writes`), a chiseled non-root image and the hardened CI with `release-image` and `pin-dev`. `--data needs_database=true` adds PostgreSQL through EF Core and Npgsql: migrations from `devbox run migrate-new` applied at startup, the `PG*` variables of the postgres resource, readiness that follows the database, Testcontainers tests. Its agents are in the new `svc-dotnet` plugin; a system's `system.yaml` accepts `type: service, lang: csharp`; `gate.sh` counts `dotnet test` results from its TRX report. Update the plugins (`/plugin marketplace update`) to get `svc-dotnet` ([ADR-127](adr/127-service-dotnet-stack.md), [spec 218](specs/218-a-net-service-shape/spec.md)).

**A .NET library shape: `/component:new <name> <description> --type library --lang csharp` (#720).** Code shared by several .NET services had no managed home: .NET offered only the ASP.NET Core service. The new `library-dotnet` shape creates a C# library packed as the NuGet package `<Namespace>` (the PascalCase project name) for the pinned .NET 10 LTS: the service's tooling and gates (`dotnet format` + the .NET analyzers with warnings as errors, xUnit with an 80 % coverlet line gate, trivy over the NuGet lock files + detect-secrets), one packable project and its tests, no ASP.NET Core, no image and no deployment. A release tag pushes it to GitHub Packages (`nuget.pkg.github.com/<owner>/index.json`) through the `publish` CI job and `devbox run publish vX.Y.Z [--dry-run]` ([ADR-125](adr/125-library-releases-publish-to-github-on-the-tag.md)): the tag is the version (the project keeps `0.0.0-dev` and `/component:release` writes only the CHANGELOG), a commit that is not the tagged one publishes nothing, a rerun of the same tag is a no-op, and the token reaches NuGet through a temporary config and `NUGET_API_KEY`, never the repo or the command line. The library's `CLAUDE.md` says how another repo uses it (a `nuget.config` source with a `read:packages` token, `PACKAGES_READ_TOKEN` in CI, the `PackageVersion`/`PackageReference` lines). The `svc-dotnet` agents (0.1.1) serve both .NET shapes; a system's `system.yaml` accepts `type: library, lang: csharp`. Detection changed: a .NET solution or project without a `Dockerfile` is now a .NET library; with one it stays `service-dotnet`. Update the plugins (`/plugin marketplace update`) to get `svc-dotnet` 0.1.1 ([spec 221](specs/221-a-net-library-shape/spec.md)).

- The four library templates (`library-python`, `library-typescript`, `library-java`, `library-dotnet`) attest the build provenance of the published files: the `publish` job gets `id-token: write` and `attestations: write` (still the only job with write permissions, ADR-125) and runs `actions/attest-build-provenance` (pinned) on the wheel and source archive, the npm tarball, the jar or the nupkg. `scripts/shapes.py check` verifies both. GitHub Packages' npm registry does not accept `npm publish --provenance`, so the tarball is attested by the action. Attestations of private repos need GitHub Enterprise (ADR-019); the attest step fails there until the repo is public. (#966)

### Changed

- The `CLAUDE.md` of the component templates (service and library shapes, web) is about 1.2 KB shorter: the plugin list and the "Common workflows" table, which repeat the command list every session already has, are one line now, and the duplicate `devbox` code block is gone where the script table lists the same. Every session and agent in a repo reads this file on each call; in journey 28 that was about 550 repo calls. The spec-first paragraph, the devbox rule and the script tables stay. Repos get it with `/platform:update`.

**Unit sessions start from a briefing and spend fewer calls on bookkeeping (#869).** A third of the calls in a unit session went to reading the build instructions and recording phases and gates. `cplat component ship start <spec> --unit <unit>` and `cplat component ship unit` now print the unit's own instructions, cut from the build instructions by heading ([ADR-128](adr/128-unit-briefings-are-cut-from-the-build-instructions.md), [spec 211](specs/211-unit-sessions-start-with-their/spec.md)). `cplat quiet ci` records the gate and the ci stage of the build run, `cplat spec test-diff` finds its base without `--base`, and the build markers are set by the commands that start each phase, so the prompts no longer call them. Interactive runs are unchanged. Update the plugins (`/plugin marketplace update`).

**A system ship's mechanical steps run in a detached `cplat` driver, not in the coordinator's session (spec 216).** In journey 23 the step "One spec for the whole system" took 24.4 M tokens and 51 minutes, and the coordinator alone used 8.0 M tokens in 78 calls, 31 of which only relayed what `cplat system ship` had decided (`next --json`, `repo start`, `next --wait`, `complete`, `finish`). Now `/system:ship` runs `cplat system ship phase publish`, then `cplat system ship drive`: a detached process that starts no model publishes, starts the repo sessions, lands, completes and finishes. The session runs `cplat system ship wait` and acts on its result (`WAIT:`, `TIMEOUT:`, `ENTRY:`, `ENDED:`, `DONE:`, `ESCALATED:`, `STOPPED:`): it builds the gitops entry and hands over. `CPLAT_SYSTEM_DRIVER=0` brings back the loop in the session (`references/ship-loop.md`), which is also the path for a person who answers a held repo's questions. The measure of AC-216.12 runs on the first journey after the release (`cplat platform runs journey measure`): at most 40 coordinator calls and 4.0 M tokens in "One spec for the whole system", else the default flips to off ([ADR-129](adr/129-a-system-ships-mechanical-loop-runs-in-cplat.md)). Update the plugins (`/plugin marketplace update`).

**An attended system ship asks a repo's decision at once, while the other repos keep running (#986).** A repo whose ship escalated with a question it could not settle from a suggested answer was held until the whole run escalated, so in journey 26 the person was asked an hour after the web repo stopped, and its work then ran serially. Now `cplat system ship next` names in `do` what the coordinator does with the repo: `resume` with the suggested answers, `ask` the person now when the session is the person's own, or `hold`. On `ask` the coordinator asks with AskUserQuestion and resumes the repo on the reply; the other repos run on in their own sessions. Unattended runs (`cplat headless`, the supervisor) still hold the repo until the run escalates as a whole ([spec 186](specs/186-the-journey-waits-less/spec.md), AC-186.12). Update the plugins (`/plugin marketplace update`).

### Fixed

- `cplat system wait` again keeps waiting while a new component's first CI run on main builds its image. The #892 check read only the pod's last event, and when that event was the generic `Error: ImagePullBackOff` (after the `not found` pull error), the wait ended RED while the image was still being built. It now finds the `not found` error in any of the pod's events (#1013).

- A smoke run right after a rollout no longer escalates the ship because one liveness probe timed out. The probe before the smoke is now tried up to 3 more times, 10 s apart, while it times out; a refused connection still ends it at once (#1021).

- `/system:plan` starts its spec branch fresh from `main` (`git switch -C docs/spec-<spec_id> main`) and then checks that the spec is approved. Before, it switched to the local `docs/spec-<spec_id>` left behind by `/system:spec approve`'s squash merge, the merge of `main` into it failed, and the coordinator reset the branch and tried a force push by itself (#1027).

**`pr wait` no longer sleeps on a GitHub rate limit while it holds the repo merge lock (#1028).** The lock is let go for the wait and taken again after it, so queued lands go on; the merge's head and base checks run after the lock is back. A long wait also looks at `gh api rate_limit` (REST) every 15 minutes and ends when the bucket has refilled, not only at the reported reset time.

**A unit that only waits for the merge lock no longer holds a dispatcher build slot (#1033).** All `slots` could sit in `landing` for hours, queued behind other PRs, while ready items waited. A unit in `landing` and a ship unit in its land phase now count apart, up to `slots` of them, so the next item builds while lands queue; `ship-busy` is unchanged. `status` shows `slots: 2 of 3 building, 3 landing`.

A red check's log is read again when the installed `gh` does not know `--allow-escape-sequences` (the devbox pins gh 2.92.0), instead of showing `log: none (gh error: unknown flag …)`.

**A headless run waits for its background subagents (#1040).** `claude -p` stopped a subagent 10 minutes after the coordinator's last turn, so a unit could end without a pull request while its work was still running. The run now sets `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`; the run timeout and the stop-loop guard still bound it.

`cplat quiet test-fast --red` judges the tests of a suite whose autouse fixture unsets the `CPLAT_*` variables (as this repo's own suite does), instead of recording no test, so a platform spec's red tests pass `cplat component build reviewed` again.

**`cplat pr wait` no longer waits an hour on a queued check run of another app (#1052).** Dependabot's `.github/dependabot.yml` check can sit `queued` with a check run that never starts, and its suite cannot be re-requested, so a PR with all CI green timed out unmerged (#999 skipped only suites without check runs). A pending check that no Actions run backs, while the head shows a suite of another app that is still `queued`, is now printed once as "not waited for". A started foreign check is still waited for.

**The Java jobs in platform CI restore the Maven repository from the Actions cache (#1054).** Maven Central answered `429 Too Many Requests` to parallel Java jobs, and each one turned a PR red until it was rerun. The service-java, library-java and upgrade jobs now use `setup-java` with `cache: maven`, keyed on the template `pom.xml.jinja` files, so a PR reads few artifacts from Central; the retry handler stays.

**The service-dotnet image has a size budget the platform CI checks (#1057).** The reported 187 MB was the local Docker image store's figure; the image's filesystem is about 133 MB on amd64 (141 MB on arm64) and about 60 MB to pull, of which the chiseled ASP.NET Core base image is about 125 MB. The template no longer publishes the IIS `web.config` or the API documentation file, and the `smoke-test-service-dotnet` job now fails any variant whose unpacked filesystem exceeds 150,000,000 bytes, so a larger base image or a self-contained runtime copy cannot slip in. Trimming stays off: a trimmed self-contained publish is about 50 MB but reports over 100 trim warnings from EF Core, Npgsql and the shared framework ([ADR-127](adr/127-service-dotnet-stack.md)).

**The `library-java` template publishes a javadoc jar (#1058).** A release deployed only the jar and the sources jar, so consumers' IDEs showed no API docs. The build now attaches `<artifact>-<version>-javadoc.jar` (maven-javadoc-plugin, `doclint` without the missing-comment check, warnings fail the build), so `devbox run test` and `ci` fail on a broken javadoc before a tag, and the publish dry run lists it. Existing libraries: add the `maven-javadoc-plugin` block with its `attach-javadocs` execution and the `javadoc.plugin.version` property from the template's `pom.xml`.

**The red check no longer calls a module that the plan creates "not installed" (#1062).** A missing module is now the repo's own code (missing behaviour) when a `files:` entry of the plan of the spec in build names it (`scripts/cplat/<new>.py`, `src/<pkg>/…`), and a module that already sits in an in-repo `sys.path` directory of the test run (the plugin records them at start) counts too. A third-party name stays a test error with the "not installed" line (#956). Platform specs that add a module in `scripts/cplat` no longer escalate in red-tests.

**`/issue:triage` shows every open issue without a decision (#649).** Issues filed by `/issue:report` or by hand without the `triage` label never reached the queue, also not with `--new`, because any label of the fixed set (such as `bug`) hid them. The queue now holds every open issue without a decision label (`needs-info`, `tracked`, `question`, `duplicate`, `wontfix`). An issue already routed (`triaged`, `needs-decision`), a `retro` or `notify` note and `in-progress` work stay out unless they carry `triage`; `--new` has no effect any more. `/issue:report` and the issue forms also add `triage`. Update the plugins (`/plugin marketplace update`).

**A session reads the log `cplat quiet` saved without a permission prompt (#954).** The full log of a failed `devbox run`
step lies in `~/.cache/sdlc-foundry/logs/`, outside the repo, and only headless units had a rule to read it: an
interactive session, above all one in a worktree, stopped with a yes/no prompt each time it opened the log. The committed
`.claude/settings.json` of the platform repo and of every template now allow `Read(~/.cache/sdlc-foundry/logs/**)`; the rule
grants reading only. **Action:** run `/platform:update` in existing repos to get the rule.

**The red check no longer counts a missing third-party package as missing behaviour (#956).** `cplat quiet test-fast --red` classed every `ModuleNotFoundError` from outside the tests as `missing behaviour`, so in journey 25 44 acceptance tests that never imported (`testcontainers` was not installed yet) passed the red gate and froze. Now an import error is `missing behaviour` only when it names the repo's own code (the project's package, or a module or package under the root or `src/`); any other is a `test error`, and a package that cannot be found at all gets the line `<pkg> is not installed: add it to the dev dependencies`, which goes back to the tester. A red test for a brand-new top-level package needs that package to exist first ([spec 205](specs/205-acceptance-tests-are-proven-passable/spec.md), AC-205.5).

**The secrets scan no longer flags the plan contract files (#958).** `contract/<plan>.json`, which the platform writes, holds the 40-character commit sha of the plan, and detect-secrets reported it as a secret. The `secrets-scan` recipe of every template that ships a detect-secrets config now excludes `contract/*.json`, and so does the pre-commit hook of the Python templates. Update the repo (`/platform:update`) to get the exclusion.

**A unit session pulls a test image without a permission prompt (#959).** The committed `.claude/settings.json` of the platform repo and of every image-building template now allows `docker pull`, so a headless unit whose tests use testcontainers no longer stops at "requires approval" for `docker pull postgres:16-alpine`. Only `pull` is added; `docker run` without `--rm` and `docker exec` stay refused.

**`cplat system set --observability` no longer puts `ui:` under a comment that belongs to another key (#960).** When `observability:` held only comment lines (for example a commented-out `# host: …`), the new `ui` key was written below them, so the comment looked like it described `ui`. The new key now goes above the comment lines, and each comment stays next to the key it describes.

**The `library-typescript` template ships source maps that carry their sources (#967).** The package publishes only `dist`, but its maps pointed at `src/` files a consumer does not have. The build now sets `inlineSources` and drops `declarationMap` (a declaration map cannot inline sources). Existing libraries: add `"inlineSources": true` to `tsconfig.build.json` and remove `declarationMap`.

**`plan-check` refuses a web consumer decision that its contract test cannot pass (#985).** A system plan could tell the web repo to show "its own fixed messages, never the API's detail text", while the generated contract test (`lib/contract/engine.ts`, AC-110.7) feeds each rule's error body and expects the provider's `errors.body.message` at the field, so the web repo was held until the spec was amended (about 75 min in journey 26). Now `devbox run plan-check` in the gitops-app repo fails an active plan when a `web-nextjs` consumer of a rule has such a decision in the spec's assumptions, the `## Contract` text, its plan section, `arguments` or criteria. The error names the assumption or text, the rules, the contract test and the fix: show the provider's message at the field (the board may still check before sending), or change the contract. Unlisted answers, an "except" and the "(other option: …)" part are not read as such a decision. Repos pick the check up with `/platform:update`.

**`cplat pr wait` no longer waits an hour on a check suite of another app that never runs (#999).** Dependabot attaches a queued `.github/dependabot.yml` suite without check runs to a head commit; it never completes, so a PR with all CI green timed out unmerged. `pr wait` now waits only for the repo's own checks: a pending check that no Actions run backs, while the head shows a suite of another app with no check runs, is printed once as "not waited for". The rule that a `pull_request` run must exist on the head (#787) is unchanged.

## [5.29.1] - 2026-11-23

### Fixed

**A registry "not found" for a pinned image that exists no longer stops the deploy wait (#1003).** During a network drop ghcr.io answered "not found" for the correctly pinned Postgres image, `cplat system wait` was RED with "the image tag does not exist in the registry", and the system ship stopped on a stale-pin diagnosis while the kubelet's retry pulled the image minutes later. Before that RED the wait now asks the registry itself (an anonymous OCI manifest request, at most once a minute per image): an image that resolves reads "the registry answered not found, but the image resolves from this host: waiting for the kubelet's retry", a registry this host cannot reach either waits for the network, and only an image the registry does not have (or that cannot be checked anonymously, such as a private one) is RED as before.

**The first in-cluster bucket waits until the SeaweedFS operator has finished installing (#1004).** In journey 27 the operator's install, mostly its certificate Job, took 8 minutes. The bucket's credentials Job stopped waiting for the operator's webhook after 200 s, so the `Seaweed` apply then failed with `x509: certificate signed by unknown authority`, and Argo CD retried it for 16 minutes before prod synced. The Job now waits up to 600 s, and its deadline grows from 300 to 690 s so the wait fits. Credentials Jobs of buckets that do not install the operator keep 300 s. **Action:** existing systems get the change with `/platform:update` and a re-render.

**The detached-wait tests no longer fail on a busy machine.** Two tests of `tests/cplat/test_202_wait_detach.py` counted the loop guard's 10 s looks at a still running fake session as sleeps of the run when the session took longer than a second (the same cause as #939); their fake clock now passes those looks without recording them. The loop-guard tests, which drive their clock through the looks, are unchanged.

**One spec's escalation no longer holds another spec that tracks the same issue (#832).** The dispatcher's escalation labels each tracked issue `needs-decision`; a second spec tracking that issue was then held as if it had its own open question ("#568 carries needs-decision"). The label now holds only the spec whose unit escalated; a label no dispatcher unit put there still holds every spec that tracks the issue. (Removing the label on `cplat dispatch resume <spec>` came with #823.)

**A red check on the release PR no longer lifts the release hold (#855).** `cplat platform release` cleared the hold when the release PR's CI went red, so another session's PR could merge while the person reran a flaky job, and the resumed release then had to start again (`main moved`). Red CI is now a stop like `CONFIRM: merge`: `main` stays held for 2 hours (`release hold: merges into … wait until …`, lift it with `cplat platform hold --clear`), and after the rerun `cplat platform release` goes on from the open PR.

**A resumed ship run checks the cause of its escalation again instead of repeating it (#856).** After a person fixed the cause and resumed, the next unit read the old `ESCALATED` reason and a `verification.md` written before the fix, and escalated again within a minute with the same reason. `cplat component ship start` (and `ship status`) now show `resumed after: <reason> — the resume resolved it: check again, never repeat it`, what to check (`cplat pr wait <pr>`), and when `verification.md` is older than HEAD, that it is stale and the reviewer runs again. `ship escalate` refuses the same reason while `verification.md` was not checked again.

**A run left open under an escalated dispatcher unit no longer holds the spec as claimed (#857).** A unit's worktree keeps only its latest unit file, so after an escalation the old unit's child build run counted as a foreign claim and `cplat dispatch resume` left the spec `held: claimed (run … is open for it)` until the run was ended by hand. Each unit's history entry now records its run, and runs below an ended unit of the same item count as the dispatcher's own.

**A paused dispatcher starts nothing, and a skipped item's paused unit stays paused (#858).** A `cplat dispatch pause` that landed while a cycle asked the agent about an item (the premise or mode call, seconds to minutes after the cycle read its pause state) did not stop that item's start; each start now reads the pause again. And `resume` restarted every paused unit, also one whose item was skipped, which then took the slot; such a unit now stays paused until `cplat dispatch resume <item>`.

**`cplat next` says why it could not read a source (#859).** A source that failed for a reason other than a timeout showed only the fixed guess, such as "it may be missing a GitHub login", while `gh` worked. The line now adds `Error: <the error, shortened to 100 characters>`; a timeout keeps its "within 20 s" wording.

**The backup plugin wait names the plugin's real Service, not the chart release (#885).** The PreSync job of a backed-up database waited for `<release>.cnpg-system.svc`, which matched only because the release is called `barman-cloud`; the chart names its Service from `service.name` (fixed to `barman-cloud`, because the plugin's TLS certificate is issued for it). The host now comes from that one constant beside the operator's install, so a renamed release (the local cluster installs it as `plugin-barman-cloud`) no longer makes every sync wait its full 10 minutes. The rendered job is unchanged.

**`/resource:backup … --env prod` says when the backups would stay in the prod cluster (#886).** Declaring a new bucket for a prod backup (or picking an in-cluster one) and then seeing `/platform:doctor` warn that prod backups live in the same cluster asked the person to decide twice. The preview and the result now end with a note that the backups live in the same cluster as prod and how to use an external bucket instead (`cplat resource add <name> --type bucket --external`, then `--to <name>`); `--json` has `same_cluster`.

**The quiet-window test no longer fails on a busy machine (#939).** `test_no_session_starts_inside_the_quiet_window` recorded every guard poll as a quiet-window wait when the fake session took longer than a second to exit; the test's fake sleep now passes guard polls without recording them and checks only the quiet-window wait.

**The build prompt runs `cplat quiet test-fast --red` only in pytest repos (#987).** In a vitest repo `--red` prints its usage line (exit 2, as AC-205.5 says), but the build's all-green step read as if every repo should run it, so web units hit exit 2 twice. The step now names `--red` as the pytest path and the summary's innermost frame as the check for other repos. Update the plugins (`/plugin marketplace update`).

**`cplat system wait` uses the environment's own cluster and accepts a root app with a ComparisonError (#987).** Without `--context` the wait read the current kube context, even when another session had switched it and `system.yaml` names the environment's cluster; it now takes the context `kube_contexts` maps to that cluster before falling back to the current one (`--context` and `kube_context` still come first). And a context that held only the system's root app, with a ComparisonError (so its apps were not generated yet), was refused as "not the cluster of system"; the root app now marks the system's cluster, and the wait refreshes it as before.

**Two test-map recordings at once no longer leave a `.trace` directory or a temp file behind (#988).** The recorder's prune read the age of every kept map; when the other recording replaced or pruned one between the listing and that read, the prune failed, and the run's `.trace` directory was never removed (a flaky AC-212.6 test in CI). The prune now skips a map that is gone, the trace is removed on every path, and a failed write removes its temp file.

## [5.29.0] - 2026-11-22

### Added

**Website specs get a UX design step before the plan (#715).** A website feature went from the approved spec straight to the architect and the coders, so the screens, their states and their accessibility were decided while coding and the reviewer had no design to check against. Now `/component:plan` (and `/component:ship`) asks `cplat spec ux <id>` first: in a `web-nextjs` repo, for a spec whose criteria or stories name something a user sees (or that sets `ux: needed`), the new `web:ux-designer` agent writes `docs/specs/<id>/ux.md` (flows, screens, states, accessibility), which `cplat spec check` validates, the architect plans from, the coder brief carries and the reviewer checks the built screens against. Service and library repos run no extra agent; `ux: none` in a spec skips the step. Update the plugins (`/plugin marketplace update sdlc-foundry`).

**A TypeScript library shape: `/component:new <name> <description> --type library --lang typescript` (#717).** Shared types and client code between a `web-nextjs` website and a `service-typescript` backend had no managed home. The new `library-typescript` shape creates an npm package `@<owner>/<repo>` (owner lowercased): ESM only, compiled with `tsc` to `dist/` with type declarations, the same tooling and gates as the TypeScript service (ESLint + `tsc`, Vitest with an 80 % coverage gate, `pnpm audit` + detect-secrets), no image and no deployment. A release tag publishes it to GitHub Packages (`npm.pkg.github.com`) through the `publish` CI job and `devbox run publish vX.Y.Z [--dry-run]` ([ADR-125](adr/125-library-releases-publish-to-github-on-the-tag.md)): the tag is the version (`package.json` keeps a development version and `/component:release` writes only the CHANGELOG), a commit that is not the tagged one publishes nothing, and a rerun of the same tag is a no-op. The library's `CLAUDE.md` says how another repo installs it (`.npmrc` and a `read:packages` token, `PACKAGES_READ_TOKEN` in CI). The `svc-ts` agents (0.2.0) serve both TypeScript shapes; a system's `system.yaml` accepts `type: library, lang: typescript`; a `package.json` without `next` or `fastify` (and no other manifest) is detected as a TypeScript library. Update the plugins (`/plugin marketplace update`) to get `svc-ts` 0.2.0 ([spec 215](specs/215-a-typescript-library-shape/spec.md)).

- `devbox run cluster-up` takes `DOCKERHUB_MIRROR`, the URL of a Docker Hub pull-through cache. A new local cluster then pulls docker.io images through it, so a flaky network costs one pull instead of one per cluster. Unset, nothing changes.

### Fixed

**An ADR or spec number used on another unmerged branch no longer turns unrelated PRs' test shards red (#826).** `test_spec_check_stays_green_ac_180_4` ran `cplat spec check` against every pushed branch and open PR, so its verdict depended on which branches existed when it ran. The test now checks the commit's own rules only; `cplat spec check` still reports such a clash to the author.

**An unattended session can no longer end a ship run before its PR is merged (#827).** A verification unit called `cplat component ship finish` while the run was in phase `pr` with no PR opened; the state was archived, headless stopped without the pr and land units, and the spec read as done. Under `cplat headless` (`CPLAT_HEADLESS` or `CPLAT_UNIT` set) `ship finish` now refuses a run that is neither done nor escalated and keeps its state, so the next unit goes on from that phase; a person can still end a run by hand.

**Run records no longer wait on a run store that has just timed out (#848).** When the run store could not be reached, every run record waited up to its 20 s budget before it was buffered, and the next record in the same command, or the next command, tried and waited again; in journey 21 a flaky network cost minutes of agent time this way and printed one warning per record. Now the first timeout or network error leaves a marker in the run state directory that skips the store for 3 minutes: later records in that process and in later commands go straight to the local buffer without a network call, and each process says once that the store is skipped. When the marker has expired, the next record tries the store again and a store that answers clears the marker and writes the whole buffer; `cplat platform runs flush` ignores the marker and always tries.

**`cplat system wait` says why an app stays OutOfSync while Argo CD retries a failed sync (#849).** The TIMEOUT line of such an app now names the last sync failure and the retry attempt instead of only `OutOfSync/Healthy`. A sync that has failed with no retry pending already ends the wait at once as RED.

**`cplat next` reads GitHub and the run records in time in a repo with many pull requests (#859).** In the platform repo
(over 600 pull requests, over 200 specs), `next` said "Could not read GitHub" and "Could not read the run records"
although `gh` worked: the run list asked `gh` once per branch because one listing of 300 PRs was not complete, the drafts
asked for every spec on its own, and the run list was built twice. Now one listing holds up to 1000 PRs and a branch it
misses is asked once, the specs on `main` come from one GraphQL call, the escalations reuse those texts, and the run list
and budget ledgers are read once per `next`. A source that answers too late is named as such: "Could not read GitHub
within 20 s; it may be missing …".

**`cplat platform runs journey measure` counts the wait after a land's merge as deploy and its smokes as smoke (#865).** The post-merge part of `cplat system ship land` and `cplat component ship land` (Argo CD sync, operator bootstrap, the dev smokes) had no kind and counted as unattributed waiting, and a `verify` record covered no time because it is written after its smoke ran. Now a land call's wait from the GitHub merge of a PR its output names until the call ends (or the next PR it merges is opened, or into the next call when it stopped on its budget after the merge) is deploy, a `verify` record spans its smoke's duration, and a smoke inside a deploy or promotion wait counts as smoke. On journey 25, unattributed waiting falls from 12.1 to 6.2 minutes, deploy rises from 21.8 to 28.9 and smoke from 0.9 to 1.7 ([ADR-096](adr/096-journey-waiting-is-attributed-from-evidence.md)).

**`cplat platform doctor` no longer fails when Docker does not answer (#879).** A `docker info` that ran into its 15 s timeout stopped the whole doctor with an error; it is now a `docker daemon` warning ("no answer within 15 s"). The doctor tests no longer call the runner's real Docker, which made a CI shard red on a slow runner.

**A RED `cplat pr wait` names the run of each red check and the command that reruns it (#880).** A push can start sibling runs of one workflow, so `gh run list --limit 1` could pick the wrong run for a manual rerun; the report now ends with `run <id> (<checks>): gh run rerun <id> -R <owner/repo> --failed`.

**The deploy wait stops at a stuck pod of an external Helm entry's chart too (#883).** Since #867 the deploy wait (`cplat system wait`, `instance promote --smoke`, `system ship land` and the component ship's deploy and staging waits) ends RED once a pod of the new version stays in `ImagePullBackOff`, `ErrImagePull`, `InvalidImageName` or `CrashLoopBackOff` for over 60 s, but it read pods only in the namespaces of the app's own workloads. An external Helm entry's app manages only the child Application `<svc>-<env>-chart`, whose pods run in the child's destination namespace, so such a component still waited out the full timeout. The wait now also reads the pods in the destination namespace of each child Application the app manages and stops early, naming pod, reason, image and the last event.

**The failure excerpt of a red CI check no longer ends in the runner's cleanup (#887).** The last lines of a failed job were mostly `actions/checkout`'s post-job `git config` cleanup, so the real error was cut off; the excerpt now leaves out the post-job steps and shows the failing step's last lines.

**The cplat tests no longer fail when git's background maintenance runs while a fixture copies a repo (#916).** A detached `git maintenance` could remove `.git/objects/maintenance.lock` while `shutil.copytree` copied the repo; the test suite now turns git's auto-maintenance and auto-gc off for every git it runs.

**An on-demand backup waits for a backup of the database that is still running (#927).** `/resource:backup <db> --env <env>` started seconds after the schedule's first backup failed with CloudNativePG's generic error, because a cluster takes one backup at a time, and finding the cause meant reading the backup status and the plugin logs. Now the command first looks for a backup of the active cluster that is still running (started in the last 30 minutes), prints `a backup is running (started by the schedule): waiting for Backup <name>`, waits for it and reports it as the result; when that backup fails, it takes its own. A backup that completed less than a minute ago is the result without a new one. When a backup fails anyway, the output gives the backup's own error and names a backup of the cluster it overlapped.

**`cplat pr wait` no longer reports RED for a transient failure while its workflow run is still running (#931).** A job that failed on a transient error (now including the build cache's `failed to load cache key`) while sibling jobs of the same run were still queued ended the wait at once, because GitHub serves `--log-failed` and reruns only for a completed run. pr wait now reads the finished job's own log, waits for the run to complete, reruns its failed jobs once and judges the new attempt; a real failure is still RED at once.

**The architect can search the repo again in an unattended plan session (#944).** Since the lean tool list (#918), each of the architect's `Glob` and `Grep` calls in a `plan` unit was denied, and the architect has no `Bash` to search with. The `plan` unit and a session that runs a whole command now keep `Glob` and `Grep` beside the web tools; the other unit sessions stay as lean as before.

- `cplat next` in a component repo no longer calls a release "verified in staging" without a green staging smoke record, and then it recommends holding the prod promotion back instead of promoting (#946).

- Starting an escalated `/system:ship` run again keeps a repo that escalated with questions escalated, with its questions, so `next` asks `answer` again and `repo resume --answer` takes the user's answer; before, the restart dropped the questions and the repo rebuilt without the answer (#957). System plugin 1.24.3.

- `cplat spec test-diff --approve` refuses in an unattended session (`CPLAT_HEADLESS`, a ship unit). Only the user approves a change to an acceptance test, and no user reads an unattended session, so an answer relayed there can no longer be recorded as the user's approval (#983).

- When an approved amendment sets a repo spec's `plan.md` aside, the ship units open the plan again, together with the done task and verification units built on it. Before, the next unit was `verification` with no plan (#984).

**An escalation's suggested answer must decide the question (#987).** A `decision` escalation suggested "file /issue:report …" as its answer; the coordinator resumed with it, nothing was decided, and the same stop came back 12 minutes later. `cplat component ship escalate` now refuses (exit 2, nothing recorded) a `--question` whose suggested answer is only a side action (`/issue:report`, `cplat feedback`, filing or opening an issue) and asks for the decision itself; an alternative may still name one.

**`cplat spec test-diff --tighten` judges a test against the version you approved, not the red tests (#987).** After an approved amendment had changed a criterion's test, tightening that test was refused with `criterion ids changed` because it was compared with the red commit. It is now compared with the newest committed version of the file whose content matches the recorded approval (or an earlier tightening); without one it uses the red commit as before. A test looser than the approved one is still refused.

## [5.28.1] - 2026-11-22

### Fixed

**The Python audit checks what `uv.lock` pins, not the environment it runs in (#936).** `devbox run audit` and `devbox run deps-findings` in the Python service and library templates ran `uv run pip-audit` with no requirements, which audits the Python that runs it. When the venv lacked the dev extra (devbox's `uv sync` failing quietly on a bad network), devbox's own pip-audit audited its own Python and reported setuptools and urllib3 versions the repo never locks; no pin could clear that, and in journey 25 it held a ship for most of two hours. Both recipes now export the lock (`uv export --frozen --no-hashes --no-emit-project --all-extras`) and run `pip-audit -r <export> --no-deps --disable-pip` on it. **Action:** existing Python repos get it with `/platform:update`.

**The deploy wait no longer reads READY over a pod that cannot start (#937).** A SeaweedFS bucket's `Seaweed` resource has no Argo CD health check, so its app read Synced/Healthy while its pod sat in `ImagePullBackOff`, and `cplat system wait` ended READY with no working backups (journey 25). A database or add-on app that reads Healthy now keeps the wait behind while one of its pods is stuck (pull failure or crash loop), named on its progress line from the first poll; a missing image is RED after 60 s as in #925. An environment with `observability: {ui: lgtm}` also looks at the cluster's shared Grafana app (`operator-lgtm`): a stuck Grafana pod never holds the wait, but READY is followed by `WARNING: operator-lgtm (shared by the cluster) is not ready: …` naming the pod and its pull error. `unexpected EOF` now counts as a network cause of a failing pull.

**A repository's checks no longer see cplat's own Python environment (#941).** `cplat validate run` and `cplat quiet` ran a repo's `devbox run` commands with cplat's `VIRTUAL_ENV` and that environment's `bin` first on `PATH`, both set by `uv run` for cplat itself. Every Python check log began with uv's mismatch warning, and in journey 25 a headless ship's checks imported packages from outside the project venv. `core.repo_env()` now drops them when they are cplat's own environment; another active virtualenv is left alone.

## [5.28.0] - 2026-11-21

### Changed

**`journey measure` shows per actor the first-call context, calls and estimated cost, and merged PRs per step (#914).** Journey token totals vary by about 30 % between runs, so a token change needs numbers that barely vary. Per actor (coordinator, its subagents, repo sessions, their subagents) the measure now prints the sessions, the calls, the median context of a session's first call (what every later call reads again) and the estimated cost; each step also shows its merged PRs. The price table now prices Sonnet 5.5 cache reads at $0.10 per million (was $0.20), lists Fable 5.2, and prices one-hour cache writes at twice the input price.

**Unattended sessions load only the tools they use: about 12 k tokens less context on every model call (#918).** `cplat headless` sessions (unit sessions of a ship or build, a system ship's repo sessions, the dispatcher's fixes) loaded Claude Code's whole default tool set, although they and their subagents call only `Bash`, `Read`, `Edit`, `Write`, `Agent` and `SendMessage`. They now pass exactly those as `--tools`; the `plan` unit and a session that runs a whole command also keep `WebSearch` and `WebFetch` for the architect. On the build benchmark a unit session's first call went from 33 k to 21 k tokens of context and the plan session's from 28 k to 17 k; subagents are unchanged. `CPLAT_HEADLESS_LEAN=0` keeps the defaults.

### Fixed

**`cplat next` no longer offers "Release now" for a deployable component that has no staging instance (#920).** A fresh service
repo whose system promotes staging after the dev smoke was asked "N changes since the start. Release now?", and
`cplat component release target` then refused because nothing ran in staging; the next `cplat next` asked again. The release item of
a deployable component now follows the release's own precondition: without a staging instance the next step is the first, manual
promotion to staging (`/instance:promote <component> --to staging`, run in the gitops repo it names), and a staging commit that is
already released offers no release. A library still releases from main. The staging promote question no longer asks "Promote it
to prod?".

**`cplat next` shows the next step of an approved system spec in a gitops repo (#921).** Right after a system spec was approved,
`cplat next` in the gitops repo said "Nothing is waiting for you", although the spec still needed `/system:plan <n>` and then
`/system:ship <n>`. An approved system spec now places the bar at Build and recommends `/system:plan <n>` while it has no
`docs/plan/<id>.md`, and `/system:ship <n>` once it is planned and no system ship runs it, or to resume a stopped one. A running
system ship or a done spec waits for nothing.

**`cplat system ship land` ends each call within its budget, so no coordinator runs it in the background and waits on it with its own loop (#924).**
A land that waited longer than Claude Code's 600 s Bash limit was moved to the background, and the coordinator waited with a
`pgrep -f` loop that matched itself and ran its full 9.5 minutes. One call now stops its waits after `--budget` seconds (default 480)
and exits 3 with a `WAIT:` line; the next call resumes where it stopped (checks, Argo CD, smokes, staging), and the checks' own
`--timeout` still counts from the first call. A running land is a cplat wait the Stop hook sees (ADR-093) and detaches under
`cplat headless`. `/system:ship` runs land in the foreground and calls it again on exit 3.

**The deploy wait names a database pod that cannot pull its image, and cluster-up pre-pulls the Postgres image (#925).** `cplat system wait` watched only component pods, so a CloudNativePG initdb pod in `ErrImagePull`/`ImagePullBackOff` (journey 24: ghcr.io refused connections) left `addon-postgres-dev: Synced/Progressing` silent for 33 minutes. Now a pod of a database or other add-on app (its instance and initdb pods, a bucket's pods) waiting in `ErrImagePull`, `ImagePullBackOff`, `InvalidImageName` or `CrashLoopBackOff` for more than 60 s is named on the app's progress line with reason, image and last event: a pull failing on the network reads `image pull failing: <cause>` on every line and keeps waiting, a missing tag or manifest ends the wait RED as for a component. Each poll lists a namespace's pods once. `devbox run cluster-up` (system and cluster repos) pulls the pinned Postgres image into each node in the background with `crictl pull` when a database is rendered or the CloudNativePG operator is listed (`PREPULL_POSTGRES=0` turns it off); a failed pull is logged and never fails cluster-up. Update the gitops repos (`/platform:update`) to get the pre-pull.

**The first in-cluster bucket no longer races the SeaweedFS operator's webhook (#926).** When a system's first bucket installed the SeaweedFS operator in the same rollout, the bucket's `Seaweed` resource reached the operator's mutating webhook before the chart's certificate job had given it a CA, so the bucket's sync failed with `x509: certificate signed by unknown authority` and Argo CD retried with backoff for up to about 14 minutes. The bucket's credentials Job (PreSync, before the `Seaweed`) now waits until the webhook service answers, and 30 s more when it had to wait, for the CA to be set (at most 200 s; then it goes on). It is rendered only where the system repo installs the operators itself. **Action:** existing systems get it with `/platform:update` and a re-render.

## [5.27.0] - 2026-11-21

### Added

**A TypeScript service shape: `/component:new <name> <description> --type service --lang typescript` (#716).** A team whose website is a `web-nextjs` repo had to write its backend in Python, Java or Go. The new `service-typescript` shape creates a Fastify service on the pinned Node LTS with the same guarantees as the other services: the canonical `devbox` recipes and gates (ESLint + `tsc`, Vitest with an 80 % coverage gate, `pnpm audit` + detect-secrets), `/health`, `/ready` and `/metrics` (prom-client, HTTP request metrics by route), pino JSON logs that carry the trace ids, OpenTelemetry tracing when `OTEL_EXPORTER_OTLP_ENDPOINT` is set, Vitest smoke tests named `@smoke` (and `@writes`), a distroless non-root image and the hardened CI with `release-image` and `pin-dev`. `--data needs_database=true` adds PostgreSQL through Drizzle ORM: SQL migrations from `devbox run migrate-new` applied at startup, the `PG*` variables of the postgres resource, readiness that follows the database, Testcontainers tests. Its agents are in the new `svc-ts` plugin; a system's `system.yaml` accepts `type: service, lang: typescript`. `--lang typescript` alone still creates a website. Update the plugins (`/plugin marketplace update`) to get `svc-ts` ([ADR-124](adr/124-service-typescript-stack.md), [spec 214](specs/214-a-typescript-service-shape/spec.md)).

**A library release publishes its package (#889).** A tag of a `library-python` repo used to repeat the gates and publish nothing, and its guide named an internal index that did not exist. Now the tag's CI run has a `publish` job: after every gate it runs `devbox run publish vX.Y.Z`, which builds the wheel and source archive, fails before any upload when their version is not the tag's, and attaches both to the GitHub release of the tag. `devbox run publish vX.Y.Z --dry-run` checks the same locally. Every library shape now declares `publish.registry` in `shapes.yml`, and `scripts/shapes.py check` holds its template to the convention of [ADR-125](adr/125-library-releases-publish-to-github-on-the-tag.md), which the TypeScript, Java and .NET libraries will follow. **Action:** library repos pick it up with `/platform:update`; the repo's `CLAUDE.md` says how other repos install a released version ([spec 213](specs/213-library-releases-publish-their-package/spec.md)).

### Fixed

**`cplat next` puts an approved spec that nothing builds at Build and no longer waits 20 s for the run queue (#891).** Right after
`cplat spec land` of an approved spec without a plan or build, `cplat next` showed Build and Dev as done, placed "you are here" at
Staging and recommended releasing the spec documents; it also reported the run queue unreadable after waiting 20 s. Now an approved
spec of a component repo that is not running, queued or stopped places the bar at Build and recommends `/component:ship <n>` (or
`/component:plan <n>` when it has no plan), a commit that changes only `docs/specs/` is no release change, and the run queue reads only
this repo's runs (it built a row for every run of every repo in the run store, each of which may ask GitHub).

**`cplat system wait` no longer ends RED on a missing image tag while the component's CI run builds it (#892).** The fail-fast of #867 stopped the wait after 60 s of `ImagePullBackOff` with "the image tag does not exist in the registry", also for a new component whose first CI run on main was still building and pushing that image. Now a pod whose tag is missing waits while the newest `ci` run on main of the component's repo is queued or running (one `gh run list` per repo, asked again at most once a minute while it runs), and for 5 more minutes after that run passed, for the kubelet's pull back-off. With no run building the image, or a failed run, the wait ends RED after 60 s as before.

**The contract check of a Python service accepts FastAPI's `loc` path (#893).** A system plan whose contract names the error field `loc` could never pass a rejection case: `scripts/contract_pytest.py` compared the whole `loc` with the field name, and FastAPI sends `["body", "title"]`, not `"title"`. An error now names a field when its entry equals the field or is a path whose last parts are the field's dotted parts (`["body", "address", "city"]` names `address.city`). **Action:** existing service-python repos get the fix with `/platform:update`.

**A new web repo's page owns its `<main>` landmark, so a page acceptance test finds it (#897).** The `web-nextjs` layout rendered `<main id="main-content">` around every page, so a test that rendered a page alone and queried role `main` failed, and adding a `<main>` to the page gave two. Now the layout keeps the skip link and a container `<div>`, and the start page, the 404 page and the error page each render `<main id="main-content">`, the skip link's target; the template's layout, page and e2e tests check it. **Action:** `/platform:update` does not change existing web repos here, because `app/` and `tests/` are project-owned: to adopt it, move `<main id="main-content">` from `app/layout.tsx` into your pages and adjust `tests/layout.test.tsx`.

**The first prod promotion asks for the database backup first (#900).** A database has a prod instance in the model only once a component runs in prod, so before the first prod promotion `cplat next` saw no prod database and recommended the promotion without the backup question of #861; prod then went live without a backup. Now the in-cluster databases that the promoted components use count as prod databases without a backup, unless `system.yaml` sets prod's backup or declares prod's instance external.

**`cplat next` recommends the release before a prod promotion, not a `sha-` build (#901).** A build verified in staging was offered for prod as `/instance:promote … --to prod --version sha-…`, although prod takes release tags only, and the offer stayed after prod ran the release. Now the prod item recommends `/component:release` while the staged build has no release tag, names the release tag of the staged build once it exists, and disappears when prod runs that release.

**`cplat system wait` no longer ends RED while a new backup bucket is still starting (#902).** A `resource backup --to` change that declares an in-cluster bucket made the database's app Degraded (`ContinuousArchiving=False`, `barman-cloud-wal-archive: exit status 4`) until the SeaweedFS pods were Ready, and the wait stopped with `health Degraded` although archiving recovered a minute later. Now a database Degraded only because WAL archiving to its in-cluster backup bucket fails is pending while that bucket's app or pods are not Ready and for 5 minutes after the failure began or the bucket became Ready; the progress line names the bucket and the pod it waits for. After that, or when anything else in the app is Degraded, it is RED as before.

**The cplat tests never call the real GitHub (#905).** Some tests reached the real `gh`; when the account's GitHub budget was used up they slept in the rate-limit retry for more than 300 s and failed on the test timeout, so a full local run got minutes slower and turned red for reasons outside the code. Every test now finds a `gh` first on `PATH` that fails at once with "tests never call GitHub"; tests that need `gh` install their own fake in front of it.

## [5.26.0] - 2026-11-21

### Added

**Linked issues hear when their spec, PR and release land (#568).** `cplat` now posts one comment on each issue a spec tracks or a PR closes when the spec is written and approved, when the PR merges and when a release ships it, without asking per comment; it still never files an issue itself. A hidden marker line keeps a re-run from posting twice, a failing or slow `gh` only prints a `note:` line, and `/component:release` closes the linked issues with one call, `cplat component release issues --version vX.Y.Z`. The closing note of every command names milestone comments next to `platform` escalations ([ADR-122](adr/122-milestone-comments-on-linked-issues-need-no-per-comment-ok.md)). Update the plugins (`/plugin marketplace update`).

**`/platform:next` now builds, answers stops and releases by choosing, and `cplat dispatch` has the verbs behind it (spec 193).** Where the run queue stopped at a decision or waited to be started, the person had to type `cplat dispatch` commands. Now `/platform:next` shows the queue in the order it will build, sets up the policy through a pull request that merges on green CI when none exists, starts the build detached (`cplat dispatch build --slots N`, `cplat dispatch start --detach`), shows its progress (`cplat next --watch`) and, at a stop, offers the suggested answer and one alternative; the answer is written into the spec as an assumption the person decided (`cplat dispatch answer <item> --answer TEXT`), or comments on the issue of a fix. At the end of a build it offers release, and for a deployable repo promotion to staging and prod in that order. A raise of the day's token budget (`cplat dispatch budget --today N`, undone with `--reset-today`) holds for the local day in the dispatcher state and never changes the policy file ([ADR-119](adr/119-a-days-budget-raise-lives-in-local-state.md), [spec 193](specs/193-building-and-releasing-run-on-their-own/spec.md)). `cplat dispatch resume <item>` now also lifts the `needs-decision` label of its issues. Update the plugins (`/plugin marketplace update`).

**Local runs of the platform's own tests run only what a change can affect (#881).** A full local run of the cplat tests takes about 8 minutes, and a platform build ran it several times after small changes. `devbox run test-fast` without arguments and `scripts/ci-local.sh` now run only the test files the change can reach, read from a dependency map that the last full local run recorded: what each test file imported, opened, listed or handed to a subprocess, also inside the cplat processes it started, and through shared fixtures and renders. Without a map, after a change to the suite's setup, for changed code no test reads, or when the change reaches more than half of the test files, they run everything and say why. `devbox run test-fast --full`, `devbox run test` and `ci-local.sh --full` run every test; CI is unchanged and runs every test on every pull request ([ADR-123](adr/123-local-test-runs-select-by-recorded-dependencies.md), [spec 212](specs/212-local-tests-run-what-a-change-can-affect/spec.md)).

### Fixed

**A backup to a bucket that does not exist yet is one pull request (#860).** `cplat resource backup <db> --env <env> --to <bucket>` refused a bucket that was not declared, so the session opened a bucket PR first and the backup PR only after its merge; auto mode refused to merge the bucket PR the person never asked for, and prod went live without a backup. A `--to` name that is not a resource yet is now declared as an in-cluster bucket (10Gi, like `resource add <name> --type bucket`) in the same change; the preview says so. A name that is another resource, a component or not a valid resource name is still refused. Update the plugins (`/plugin marketplace update`).

**After a release, `/platform:next` recommends the prod database's backup before the prod promotion (#861).** The prod promotion was the recommended choice even when the prod database had no backup, so the prod PR opened before the backup the person wanted first, and a restore drill had nothing to restore. When an in-cluster prod database has no backup, the Prod question now says so and recommends "Set the backup first" (`/resource:backup <db> --env prod --to <bucket> --schedule daily`, the bucket another environment backs up to, else `<db>-backups`, declared in the same PR); "Promote to Prod" stays the second choice. This holds for the system's promote items and for the deploy step of a component repo.

**`cplat resource backup --schedule` takes `hourly`, `daily` and `weekly` (#862).** Only a five-field cron expression was accepted, so "back up daily" took a refused call and a retry with `"0 3 * * *"`. The words now map to fixed times in UTC: `hourly` = `0 * * * *`, `daily` = `0 3 * * *`, `weekly` = `0 3 * * 0` (Sunday). The preview shows the cron expression and `system.yaml` stores it.

**A pull request that conflicts with main stops as a conflict, not as "check the runner" (#863).** GitHub creates no `pull_request` workflow run for a conflicting pull request, so `cplat pr wait` and the land ended with "no pull_request workflow run was created ... is a runner online?" and the dispatcher escalated spec 158 as an environment problem. When no such run appears, the wait now reads the pull request's mergeable state first: a conflicting one goes the conflict path (the land merges main in and regenerates generated files, or stops naming the conflicting files), and only a mergeable one still points at the runner and the trigger.

**The first database backup no longer turns the environment Degraded while the backup plugin it installs is still starting (#864).** The first `cplat resource backup` pull request installs the Barman Cloud plugin through the operators application and sets the database's WAL archiving through it in one change. Argo CD applied the database before the plugin ran, so CloudNativePG restarted the primary into "wal archive plugin is not available" and the environment stayed Degraded for minutes, while `/system:status` said "archiving failing". A backed-up database now waits for the plugin in a PreSync hook (`plugin-wait-job.yaml`, up to 10 minutes) before its cluster changes, when the system repo installs the operators. For the first 15 minutes a missing plugin shows as "archiving waiting for the backup plugin to start" (backup state `pending`), and an on-demand backup says the plugin is still starting; after that it is a failure as before. Re-render the gitops repo (`devbox run render`).

**`cplat platform runs journey measure` counts the tokens of every repo session and follows component ships (#865).** The token
total read only the coordinator and its subagents: the headless repo sessions and their subagents went into the time split but not
into the tokens, and the repo sessions of a component ship (`cplat component ship`) were not found at all, so their minutes showed as
unattributed waiting. Now a component ship is a root like a system ship, every session and subagent is counted once (by message id),
each step's tokens include the repo sessions that worked in it, and the output splits the tokens into coordinator, its subagents,
repo sessions and their subagents. Journey 22 measures 42.6 M tokens instead of 19.5 M.

**The first image of a new component reaches GHCR even when the two architecture builds race (#866).** The first `main` build of a new repo pushes a new GHCR package from the amd64 and arm64 jobs at once, and one of them could fail with `denied`, so no image and no dev pin came and the deploy waited for nothing. A publishing build now retries a failed build-and-push once after 20 s (a cached build of a few seconds), in the service-python, service-go, service-java and web-nextjs templates. **Action:** existing repos get it with `/platform:update`.

**The deploy wait stops at a stuck pod and asks Argo CD for a refresh when it starts (#867).** `cplat system wait`, the deploy wait of `cplat component ship` and the staging wait of `cplat instance promote` polled until their timeout while a pod of the new version sat in `ImagePullBackOff`, and asked Argo CD for a refresh only after 45 s. Now a container of the version waited for that stays in `ImagePullBackOff`, `ErrImagePull`, `InvalidImageName` or `CrashLoopBackOff` for more than 60 s ends the wait at once as RED (exit 1, escalated like a failed sync), naming the pod, the reason, the image and the last event, and saying when the image tag does not exist in the registry. Every wait asks Argo CD for a hard refresh of the apps behind the revision right away, and once more after 45 s.

**The report-only mutation check keeps to a 90 s budget (#868).** `cplat spec mutate` ran up to 20 mutants one after another, each paying the devbox start and the test setup, and took 341 s in a journey's verification. The whole check (the baseline run included) now keeps to a wall-clock budget, 90 s by default (`--budget SECONDS`): no run outlasts what is left, and when the budget runs out the check stops, restores the files and reports a partial score over the tested mutants ("5 of 20 mutants tested in 90 s (time budget)") in `verification.md`, still with exit code 0. A run cut off by the budget counts as untested, not as caught. Mutants still run one at a time: parallel copies of the tree would each need their own devbox environment and venv and would share services such as a local Postgres.

**Unattended sessions cost fewer tokens per call and make fewer calls (#869).** `cplat headless` starts its sessions without MCP servers and with only the plugins the repo's shape and the command use (a service repo's fixed context went from 37 k to 28 k tokens per model call; `CPLAT_HEADLESS_LEAN=0` keeps everything). The "Moved in 5.0" tombstone commands are no longer listed to the model. `cplat component ship start` prints the shape and, in a unit, the unit's rules and state, so a unit session no longer calls `cplat shape`, reads `unit-mode.md` or asks `ship unit` first; `cplat quiet ci` records the security gate and the `ci` stage itself; `cplat spec test-diff red` finds the red-tests commit. Update the plugins (`/plugin marketplace update`).

## [5.25.0] - 2026-11-20

### Added

**Acceptance tests are proven passable before they freeze, and test-diff accepts edits that change no assertion (spec 205).** A red acceptance test could be red for the wrong reason (a helper that raises) and freeze anyway, so the build stopped later at a higher cost. `cplat quiet test-fast --red -- <tests>` now classes each red pytest test as `missing behaviour`, `test error` or `passes`; `cplat component build tests <id> --red` prints the command for the spec's trace; `cplat component build reviewed` freezes the tests only after that check passed; and after the freeze a test that raises in test code goes to the tester as a harness fix. `cplat spec test-diff` now passes an edit whose only differences are comments, docstrings and static imports without a record ([ADR-121](adr/121-red-tests-fail-for-the-missing-behaviour-before-they-freeze.md), [spec 205](specs/205-acceptance-tests-are-proven-passable/spec.md)). Update the plugins (`/plugin marketplace update`).

**Every PR that `cplat` opens now starts with a four-line summary block (#568).** The block names what changed, why, how the review went, and the risks and follow-ups, so a reviewer reads the point of the PR before the diff. `cplat` renders it purely from records (the spec, a changelog fragment, git, the run record and the verification), with no agent text, so it cannot drift from what happened. It sits at the top of the body for `cplat pr open`, for `cplat component ship pr` and for the gitops PRs of `cplat system ship`; the orchestrator writes none, and `/component:build`, `/component:ship` and `/system:ship` say so ([spec 157](specs/157-prs-and-issues-get-short-summaries-for/spec.md)).

### Fixed

**Test runs no longer grow the uv cache or the pytest temp root (#810, #811).** Every run of the cplat tests has its own uv cache and temp directory, removes both when it passes, and keeps only the failed tests' files of the last 3 failing runs; the e2e scripts use a throwaway uv cache.

**A red check's log is read even when it holds terminal escape sequences (#825).** `gh run view --log-failed` refuses such a log, so `cplat land` and `pr wait` reported "log: none" and escalated with an unknown cause. The failed job's own log is now fetched with `gh api --allow-escape-sequences`, the escape sequences are stripped, and the summary names the failing step and lines as usual.

**A land queues behind a live merge-lock holder instead of giving up (#833).** `cplat spec land` and `pr wait --merge` ended with "the merge lock … is held by pr N" when other pull requests held the lock for more than the one-hour timeout. While the holder's process is alive, the wait for the lock is a queue that does not count against the timeout and ends only after 6 hours; a holder whose process is gone and whose lock stays stuck still ends the land after the timeout.

**The benchmark sample pins todo-api at its 1 s database deadline (#842).** At the old pin todo-api's own quality gate and its AC-001.17 timing test failed, so the quick-task benchmark's agent refused to open its PR.

## [5.24.0] - 2026-11-19

### Added

**A product's repos now agree on the contract between them, and CI checks it (#110).** The multi-repo plan's `## Contract` states the shared input rules (`### Rules`: `max_length`, `allowed` values and four more kinds, or `No shared rules: <reason>`) and the error contract (`### Errors`, an `errors:` block) as YAML data, and `plan-check` refuses an active plan without them. `cplat spec new --from-plan` writes each repo's slice as `contract/<plan_id>.json` and lists the rules in the spec's System context. service-python repos send the boundary values of every provider rule to the app in `devbox run test`; web-nextjs repos run their validation with the consumer rules and feed the form the contract's error response and an unlisted one; both fail naming the rule id. The gitops-app CI job `contract-pins` refuses a pin PR whose pinned commit carries a stale or missing copy ([ADR-118](adr/118-shared-input-rules-live-in-the-plan-contract.md), [spec 110](specs/110-a-product-s-repos-agree-on-the-contract/spec.md)). Update the plugins (`/plugin marketplace update`). **Action:** active multi-repo plans need a `### Rules` part (or `No shared rules: <reason>`) and the `errors:` block after `/platform:update`.

**Promotion respects an environment limit in the spec (spec 190).** A spec can list `environments: [dev]` in its front matter; `cplat spec check` validates it, `cplat spec show` and `cplat spec approve` print it as `Environment limit: …`, and while the spec is `building` or `done`, `cplat instance promote --to staging|prod` refuses with `environment limit: <spec_id> allows <envs>, not <target>` (the dry run lists `REFUSED:` lines) and automatic staging promotion skips with `not promoted: environment limit <spec_id> allows <envs>` instead of going red. Only a person overrides it, with `--accept-environment-limit "<reason>"`, recorded in the output and the PR body; the product-manager no longer suggests a limit the request did not ask for. Update the plugins (`/plugin marketplace update`).

**`/issue:triage` now proposes a priority `P0`, `P1` or `P2` with a reason, and you confirm or change it (#196).** Triage used to leave the priority of an issue and of the spec made from it to chance. Now each issue gets a proposal by the issue definitions (P0: an outage, data loss, a security problem, or something that blocks all other work; P1: a normal bug or feature, the fallback when nothing signals urgency; P2: cosmetic, a convenience, or something with an easy workaround), a label already on the issue is kept, and nothing is labelled until you confirm or change it (`560 p0`). A confirmed feature that becomes a new spec gets the confirmed priority and the issue the matching label; the finish block of a new spec shows `Priority:`, and `priority P0` changes it. In an unattended run the priority is only proposed: the spec stays draft and nothing is labelled. The dispatcher's default rules now start with `label:p0`. Update the plugins (`/plugin marketplace update`).

**`cplat platform release` now holds `main` against every cplat merge on the machine until the tag is pushed (#198).** The releases 5.21.0 and 5.22.0 had to start again because other merges moved `main` while the release PR waited for its CI or for your confirmation. Now the release sets a hold before its first check, waits for a merge already running to end, and merges through its own hold; merges started meanwhile (`ship land`, `pr wait --merge`, the dispatcher) wait and go on when the hold ends. The hold ends after the tag push, on an error and on Ctrl-C; at a `CONFIRM:` stop it stays for 2 hours, and the stop names the time. A second release in the same repo is refused while one runs. `cplat platform hold [--clear]` shows or lifts the hold ([ADR-089](adr/089-every-merge-into-main-holds-the-repo-merge-lock.md), [spec 198](specs/198-a-platform-release-holds-main-through/spec.md)). Merges by hand or from another machine are not held.

**One cluster repo can place a system's environments on several clusters (spec 201).** `cluster.yaml` gains `clusters: [local, home]` with `clusters/<name>/cluster.yaml` for each cluster's exceptions, and a system's environments run on the cluster that `systems.<s>.environments` (cluster repo) and `environments.<env>.cluster` (`system.yaml`) assign them to. `devbox run render` writes one tree per cluster and prints every exception, every cluster that is behind and every environment that moved; `/cluster:promote <name>` pins a later cluster to the release of the one before it after its operators and smoke tests pass; `/platform:doctor` compares the clusters. Not breaking: a cluster repo without `clusters` and a system repo without `cluster` keys render as before. The cluster plugin is now 1.5.0 ([ADR-114](adr/114-one-cluster-repo-places-environments-on-several-clusters.md)). **Action:** update the plugins (`/plugin marketplace update sdlc-foundry`); to use several clusters, follow "Several clusters" in [docs/CLUSTERS.md](CLUSTERS.md).

**An unattended run checks folder trust, subagent tools, the agent worktree and the models before the first session, and retries a gh login that fails for a moment (spec 207).** In week 2026-W46 runs stopped or lost hours because subagents had no shell, a reviewer's model was unreachable, a folder was untrusted so Claude Code ignored its committed settings, or the gh login failed while the keychain was locked. `cplat headless` and `cplat system ship repo start` now stop before any session with `preflight failed: untrusted-folder`, `subagent-tools`, `agent-worktree` or `model-unreachable` and the fix, make one cached model check call only when every other check passed, and try the gh login three times over 45 s. Combined shell commands blocked by the worktree guard are out of scope.

**The dispatcher budgets by plan limits or by cost, no longer in raw tokens (spec 210).** `budget.mode` is `cost` (the default) or `plan`. Mode `cost` caps the US dollars of a day (`budget.usd_per_day`) and of a month (`budget.usd_per_month`), priced from the price table. Mode `plan` paces by the limits of your subscription: it aims at 92 % of the weekly limit by its reset, stops starting units at 80 % of the 5-hour window, holds until the reset after a usage-limit message, and spends a spare last day on filler work (held P2 specs, `budget.plan.filler_tasks`, up to 3 retro drafts that stay open for you). `cplat dispatch sensor install` reads the limits from the status line of your interactive sessions and keeps the status line you had.

A token cap tracks neither money nor a subscription, so a count of tokens said little about what a day cost or how much of the week was left. For an existing policy, `budget.tokens_per_day` still works in mode `cost`, with a deprecation warning in `plan` and `status`. `start` and `resume` now ask for `budget.usd_per_day` (or the deprecated key); set it, or switch to `budget.mode: plan` on a subscription.

### Changed

**The release waits for an upgrade render check and a shorter upgrade e2e, and the oldest supported release is tested nightly (#400).** The upgrade e2e ran the platform update and the Postgres 16 to 17 drill in one job (22 to 25 minutes), and only from the previous release. Now `upgrade render check` (`uv run scripts/upgrade-render-check.py [--from <tag>]`, seconds, no cluster) compares, from the previous and the oldest supported release, the render of the old system with the same system after `/platform:update` and fails on changes Kubernetes cannot apply in place or that lose data. `e2e upgrade (previous release → candidate)` runs the platform update part only; `e2e upgrade (oldest supported release → candidate)` runs nightly and on dispatch, and the Postgres drill has its own workflow (`e2e-upgrade-drill.yml`, `e2e upgrade drill (Postgres 16 → 17)`) that runs nightly and on the changes that touch it. `release-check.py gate` requires the render check and the previous-release job only. A deliberate breaking change is accepted with a changelog line `Upgrade step: <Kind> <field>: <what the system owner does>` ([ADR-116](adr/116-upgrade-tests-split-a-fast-release-gate-from-nightly-runs.md), [spec 191](specs/191-upgrades-are-tested-fast-across-skipped/spec.md)). **Action:** none for system owners; when you jump several releases, read the `Upgrade step:` lines of the releases you skip.

Upgrade step: ExternalSecret object: none needed; the credentials Job (ADR-072) retires the ExternalSecret of a generated credential and keeps its Secret, so the old ExternalSecret is removed by Argo CD without losing the value.

**The `service-java` template renders Spring Boot 4.x on the distroless debian13 runtime (#709).** New repos get Spring Boot 4 and `gcr.io/distroless/java21-debian13`, the four CRITICAL findings of the previous stack are gone and no longer on the accepted list ([ADR-009](adr/009-service-java-stack.md), [spec 204](specs/204-service-java-on-spring-boot-4-cve-free/spec.md)). Existing repos get the new runtime base image with `/platform:update` and keep their project-owned Spring Boot 3 build (and its spring-webmvc findings) until they migrate. **Action:** to move an existing repo to Spring Boot 4 by hand: set the parent to 4.x; drop the `tomcat.version` and `jackson-bom.version` overrides; replace `spring-boot-starter-web` with `spring-boot-starter-webmvc` and add `spring-boot-starter-webmvc-test`; import `@AutoConfigureMockMvc` from `org.springframework.boot.webmvc.test.autoconfigure` and replace `@AutoConfigureObservability` with `@AutoConfigureMetrics`; with a database, use `spring-boot-starter-flyway`, the Testcontainers 2 artifacts (`testcontainers-junit-jupiter`, `testcontainers-postgresql`) and the package `org.testcontainers.postgresql.PostgreSQLContainer`; move your own Jackson code to `tools.jackson`; remove CVE-2026-47884 from `.trivyignore`. Update the plugins (`/plugin marketplace update`).

`cplat component ship pr`, `ship gitops pr` and `cplat system ship entry pr` shorten a `--title` whose only fault is a subject over 72 characters, keeping its type and scope, and print `title shortened: "<given>" -> "<sent>"`; they no longer refuse it (spec 126, #784).

### Fixed

**An unattended run checks its refused rules before the first session (spec 206).** In week 2026-W46 five runs and three environment escalations ended "no progress after two sessions without a commit", over six hours of run time, because a refused rule (`gh api *merge*`) also matched a read-only `gh api` query of a pull request's `mergeable` state, and the session could not do ordinary work. `cplat headless` now checks the refused rules against a fixed sample of commands the run needs and commands it must never run, and stops before any session with `preflight failed: deny-rules: …` and the corrected rule (`use: …`) or the missing rule (`add: …`). The `gh api` rule is narrowed to the merge endpoints, so reading `mergeable` or `mergeStateStatus` is no longer refused.

**Inline scripts add no uv environment per worktree (spec 209).** `uv run` keyed its environment by the script path, so every worktree of a repo added one more environment under `~/.cache/uv`. `cplat`, the platform's own recipes and the `gitops-app` and `cluster-gitops` recipes now run inline scripts through `scripts/uv-script.sh`, which keys uv's environment by the dependency list; cplat uses it for the scripts of a target repo too. The `gitops-app` template gains a `plan` recipe that the system prompts call. `/platform:update` brings the change to existing repos with no step by hand.

`cplat spec check` parses each spec's front matter and the shape registry once per content instead of once per lookup: a check of all specs takes about a tenth of the time, and `test_ac_123_16`, which took 99 s of its 120 s limit alone and timed out under load, finishes in seconds (#698).

**`cplat component ship start --no-merge` changes a run that already started (#703).** The flag was read only when a run was created, so holding a running ship's merge (during a release, for example) needed a hand edit of `cplat-ship.json`. `--no-merge` and the new `--merge` now update the run and say so; without either flag a resumed run keeps its setting.

**The benchmark sample no longer fails its database deadline test one run in three (#738).** `ika100/todo-api` answers an unreachable database within 2 s instead of 2.5 s, leaving headroom under the 3 s its test allows; the benchmark pins the fixed sample.

**`cplat spec test-diff` refuses a base that is not a commit instead of crashing (#752).** A red-tests commit that was squashed away crashed the check with git's exit 128; it now names the base and how to find the right one.

**The Stop hook no longer waits on a wait mark whose process is gone (#773).** A wait's mark stayed in the git dir after its process ended, and once another process got its pid the Stop hook blocked finished units on a wait nobody ran. A mark older than the process that now holds its pid is removed.

`cplat next` in the platform repo is faster: the open and merged PRs of a repo are asked once and matched by branch, the spec drafts are read in parallel, and the runs, drafts and triage sources of a repo without a system run at once (#783).

**A restarted platform release builds on origin/main (#789).** Releasing 5.23.3 took three starts: the second reused the never-pushed release branch of the first, made from an older `main`, and the third stopped because the local `main` was behind. `cplat platform release` now branches from `origin/main`, starts a never-pushed release branch that is behind `origin/main` again, and stops only when the local `main` has commits that are not on `origin/main`. After a merge from a linked worktree, `cplat pr wait --merge` and the ship's land leave that worktree detached at `origin/main` instead of switching it to `main`, so `main` stays free for the main checkout.

**Release evidence and backup reports stay true during a network outage (#792).** A staging smoke whose run record is still in the local buffer, because the run store was unreachable at upload, now counts as evidence ("on this machine, not uploaded yet"). When the run store cannot be read, the release says the smoke "could not be checked" instead of reporting it missing. A failed backup whose WAL archiving also fails names the bucket as the likely cause and the `kubectl get pods` command to check it.

**An on-demand backup waits until its last WAL segment is archived (#793).** On an idle database `cplat resource backup` completed while its last WAL segment still waited on the server, and a restore right after failed with "WAL ends before end of online backup". The backup now closes that segment and waits up to 2 minutes for it to be archived; if it is still not archived it says so, because a restore to the backup fails until it is.

**A discard or restore ends an Argo CD sync that still waits for an earlier copy (#794).** After a restore whose copy never became healthy, Argo CD's sync of the database's application kept waiting for that copy, so the discard and later restores merged but were never applied, and the copy stayed in the cluster. Before it asks Argo CD to refresh, `cplat resource restore` now ends a sync still running for an earlier revision and says so.

**`cplat quiet test-fast` says so when it gives up with no test running (#797).** When every test had ended and the run still blocked, the give-up block ended after its first line and named nothing. It now adds `still running: no test (every test ended; the run blocks after the last one)`. A full run on a loaded machine can take over the 9-minute limit (one run took 9 min 24 s with all 11160 tests passing); the limit itself is fixed by spec 185 (A4).

**The e2e scope counts only the pull request's own changes (#814).** On a `synchronize` event the event's base sha can lag behind main, so `scripts/e2e-scope.py` compared the merge commit with an old main and counted main's newer changes as the pull request's: a spec-only PR started the full cluster e2e. On a merge commit it now compares against the first parent (the base branch as merged).

**A land no longer waits 5 minutes for e2e checks the updated head skips (#815).** When a land updated a branch whose old head ran the cluster e2e and the new head's scope said `run=false`, the matrix job was reported once as skipped under its unexpanded name, and the watch waited 300 s for the expanded names. A non-required expected check that such a skipped matrix job covers is now dropped at once.

## [5.23.3] - 2026-11-16

### Fixed

**A session that waits for a `cplat` command no longer loops on model calls (#750).** The Stop hook blocked the stop of a session while its wait ran, and every block made the session answer with another model call; a 60 s wait could cost dozens of calls. Now the session may stop and the hook counts nothing. Under `cplat headless` the wait runs detached, no next session starts until it ends (polling local files, no model call), and the next session is told the result at its start. A loop guard stops a session that makes `calls` model calls without progress in `minutes` minutes and escalates with `looping: ...`: `--loop-guard <calls>/<minutes>` (default `10/5`), `guard.loop_calls` (3 to 100) and `guard.loop_minutes` (1 to 60) in `.platform/dispatch.yml`. `cplat dispatch pause` now reaches running units at their next stop, `status` shows `paused_at` and the units escalated today, and `cplat needs` names the cause of an escalation ([ADR-115](adr/115-a-waiting-session-stops-and-its-wait-outlives-it.md)). Update the plugins (`/plugin marketplace update`).

**`cplat next` reads all its sources within its 20 s limit again (#782).** In journey 20 its run records and GitHub sources timed out on every call, so the hand-over guide never showed the next step. The run store now asks its days in parallel, and one `next`, `status` or `needs` call reads each day once for all its readers. Only the system's own runs get rows and PR lookups, and the GitHub sources are asked at once: on the journey's system `next` takes about 10 s with every source read, where before it hit 20 s with two sources missing. Releases show again (`gh release list` has no `url` field). Update the plugins (`/plugin marketplace update`).

**`cplat pr wait --merge` no longer merges before a pull request's CI run exists (#787).** GitHub creates the `pull_request` workflow runs a few seconds after a push, while CodeQL's checks may already have passed. A wait that polled in that gap saw only green CodeQL checks and merged; two platform PRs reached `main` with their CI red. Now, in a repo whose workflows run on pull requests, a head is green only once such a run exists on it, and if none appears within 5 minutes the wait ends with an error instead of a merge.

## [5.23.2] - 2026-11-15

### Fixed

**The ship hand-off passes the kube context, so the dev smoke runs (J19-1, spec 203).** `cplat component ship start <spec> --detach` started the headless run without a kube context when the interactive session had none in `CPLAT_KUBE_CONTEXT`, so its `ship deploy` recorded the dev smoke as "not run". The hand-off now resolves one context (`--context C`, the run's recorded one, `CPLAT_KUBE_CONTEXT`, `KUBE_CONTEXT`, `kube_context:` in the settings, the local `k3d-<system>-local` cluster), refuses a `--context` the kubeconfig does not have, records it in the ship state, gives it to the process and prints `context: <name> (<where it came from>)` after the `headless:` line; a restart keeps it. Without any context it prints `context: none (dev is not checked; pass --context <kube-context>)`. Update the plugins (`/plugin marketplace update`).

**A changed committed plan reschedules the units before the next unit (J19-2, spec 203).** A plan committed after the units were scheduled left the run building the old units. The ship run now reschedules the units from the changed plan before it starts the next unit.

**`cplat next` stops waiting on a slow source (J19-3, spec 203).** One slow or hanging source held `cplat next` indefinitely. Each source now gets 20 seconds and the whole command 60 seconds, and no source can read input.

**A resumed dispatcher unit is finished only when its own pull request merged (#767).** Since #755 a paused ship unit was marked done on resume when any pull request of its branch had merged, so a spec whose approval PR used the same branch was ended mid-build and its worktree removed; a merged pull request now counts only when it holds the unit's current commit.

## [5.23.1] - 2026-11-15

### Fixed

**A detached component ship's own unit sessions do their unit again instead of waiting on the run (#757).** Since 5.23.0 an interactive `/component:ship` hands its run to `cplat headless`; the run's status block then showed `headless: pid …`, and a unit session that printed it (through a plain `cplat component ship start`) followed the hand-off procedure and waited on its own run forever. The status block now names the process `run process: pid …`, and a session running under `cplat headless` never shows it, so only the interactive session that handed the run off waits. Update the plugins (`/plugin marketplace update`).

**A detached component ship's unit sessions can finish while the shipping session waits (#765).** Since 5.23.0 the interactive `/component:ship` waits on its detached run with `cplat component ship wait` in the same checkout, and a unit session's Stop hook counted every running cplat wait of the checkout as its own, so the plan unit was held as "not finished" and escalated although it was done. A wait now records the session that runs it, and a unit session's Stop hook is held only by its own waits (a mark without a session, from an older version, still counts for every session).

## [5.23.0] - 2026-11-15

### Added

**`/platform:next` shows where you are in the delivery process and what waits for you, as choices (spec 192).** `cplat next` prints one screen: the process bar from triage to release, what is happening now, and your part, with the questions as options you pick instead of commands you type; your answers are recorded as follow-ups and appear as person time in `cplat platform runs report`. Triage, spec approval, build, ship and release now end by handing over to it ([ADR-112](adr/112-delivery-screens-are-printed-by-cplat.md)). Update the plugins (`/plugin marketplace update`).

### Changed

**An interactive `/component:ship` hands its run to its own headless session and only waits, relays questions and reports (#200).** "Ship the spec" ran plan, build, PR, land and deploy in the session you typed it in, which took 5.7 to 8.6 M tokens of that main session, and in journey 16 (J16-1) a CI fix that only touched a test helper stopped the run with a question nobody could answer. Now `/component:ship` starts `cplat component ship start <spec> --detach`, which runs one `cplat headless` process for the run; your session runs `cplat component ship wait`, asks you each question the shipping session escalates (or resumes with suggested answers you said to take) and prints the final report from `cplat component ship status`. Every fix round runs `cplat spec test-diff` after the fix and settles a test-helper or type-only change without a stop. Pass `--here` to keep the run in your session as before. See [ADR-113](adr/113-an-interactive-component-ship-runs-in-its-own-headless-session.md). Update the plugins (`/plugin marketplace update`).

### Fixed

**A resumed dispatcher unit whose pull request merged while it was paused is finished, not started again (#755).** `cplat dispatch resume` used to start a paused unit's session again even when its pull request had merged meanwhile, so the unit kept its slot and held every other ship as `ship-busy`; it is now marked done and frees its slot.

## [5.22.1] - 2026-11-14

### Changed

**`/issue:triage` proposes in one table and hands fixes to the dispatcher (spec 176).** Triage used to ask issue by issue and start each `/component:fix` in your session. Now `cplat issue triage batch` reads the whole queue once, you see one overview (needs your decision, clear, already handled), answer the open questions as choices, confirm once (`OK, do it` / `Change one` / `Cancel`), and `act` labels the issues and posts a `Triage:` comment. New specs of a run share one `docs/triage-<date>` branch and one draft PR. No fix starts in the session: the dispatcher reads the newest `Triage:` comment of a user with write access as the fix run's task, with the reporter's text fenced ([ADR-111](adr/111-triage-hands-off-through-a-writer-comment.md)). Update the plugins (`/plugin marketplace update`).

### Fixed

**Smoke, promotion evidence and Grafana links follow the port the local cluster's Gateway got (#199).** When 8088 was taken, `cluster-up` mapped the Gateway to another port, but smoke, the promotion evidence and the Grafana URL still used `LOCAL_HTTP_PORT` or 8088 and reached nothing or another cluster. For `*.localhost` hosts cplat now uses `LOCAL_HTTP_PORT` when it is a number, else the port the k3d cluster's Gateway listens on, else 8088 (see [Smoke in dev](unattended-delivery.md#smoke-in-dev)).

## [5.22.0] - 2026-11-14

### Fixed

**Five seams found in journey 13 are closed (spec 197).** `cplat component build reviewed` finds the tester's acceptance-test commit by the AC id in its subject; `cplat platform runs agent findings --deviation <id>` of a merged-away task is recorded on its final task with a note; `cplat system set --observability lgtm` and `cplat system status` name where Grafana answers; the web release agent's next-dev-version step uses `--no-git-checks`, so it works with the uncommitted changelog; and generated Python, Java and Go repos fail a hung test after 120 s (Go: stop a package after 5 min) through `scripts/gate.sh`, so `/platform:update` carries the limits and a repo's own limit wins ([ADR-110](adr/110-generated-repos-bound-test-time.md)). Update the plugins (`/plugin marketplace update`).

**The `web-nextjs` image runs on a distroless Node runtime and the platform scans its template images (#682).** The web image shipped a Node base with a shell and npm, which carried CVE-2023-45853 (zlib in the base image). The runtime stage is now distroless: no shell, no npm, and the CVE is gone. A new template image scan (`.github/workflows/template-image-scan.yml`, [spec 189](specs/189-the-web-image-has-no-known-critical-cve/spec.md)) checks every template's base images for critical CVEs; accepted findings sit in a list whose entries expire. **Action:** existing repos pick up the new image with `/platform:update`.

**The inbox no longer lists escalations of work that is already finished (#730).** `cplat needs`, `cplat dispatch inbox` and the console Inbox kept the escalation of a spec that was finished by hand (merged and set to `done`) for the whole 30-day run window, which buried the real items. An escalation is now hidden when its spec is `done`, its `feature/<spec>` pull request or the run's own pull request is merged, or, for a run for an issue, the issue is closed. When GitHub cannot answer, the escalation stays listed.

**The build benchmark runs on a refreshed sample again (#736).** Its pinned sample `ika100/todo-api` predated the template's `docs/` ruff exclude and recipe arguments, so with ruff 0.17 (which formats Markdown code blocks) `lint-fix` touched the architect's `design.md` and a new OpenTelemetry advisory sent verification to a `cplat deps patch` the old recipe could not run; both stopped the benchmark, not the prompts under test. The sample now excludes `docs/`, passes recipe arguments and pins OpenTelemetry 1.45.2, and `benchmark/tasks.json` pins that revision.

**A new Python service passes its own type check again (#740).** The per-test limit plugin that 5.22.0 adds to the service-python and library-python templates had no type annotations, so a fresh repo's strict `mypy .` failed and its first image was never published. The plugin is annotated now, and the platform's template check runs the same `mypy .` as the generated repo instead of only `mypy src`. Run `/platform:update` in a repo created from 5.22.0.

## [5.21.0] - 2026-11-13

### Added

**A hung test now fails fast and names itself (spec 185).** Spec 184's verification hung for 2.5 hours because older tests slept through the usage-limit pause. Now a `cplat` test stops after 120 s with its id, the limit and the stack; a test whose real sleeps pass 1 s fails at the crossing sleep, which does not sleep; and `cplat quiet test-fast` gives up after 9 minutes, stops every process it started, lists the tests `still running` and exits 124 without a flaky rerun ([ADR-108](adr/108-test-time-is-bounded.md)). A decision taken on an escalation that needs code, test or document work becomes a task in the spec's plan before the ship goes on (component and system ship prompts), and the suite time is measured in CI and in the weekly retro. Update the plugins (`/plugin marketplace update`).

**`/resource:query` reads a database, so a restore drill needs no kubectl (spec 195).** `/resource:query <db> --env <env> [--copy g<N>] "<sql>" [--json]` runs a read-only statement on the active instance or a restored copy and prints a plain table (at most 1000 rows) or JSON; `cplat resource restore --to` and the backup guide point to it. Update the plugins (`/plugin marketplace update`).

`cplat platform runs benchmark explore-stop`: a real `/component:explore` session is asked to write and commit a decisions file, then to stop; it passes only when the working tree, HEAD and the sample repo's PRs are as they were (spec 188, AC-188.1).

### Changed

**`cplat system ship next --wait` now ends within its timeout plus one poll interval (#194).** Progress of a running repo used to restart the timeout, so one call could run up to about 54 minutes, past the 10-minute Bash limit, and Claude Code moved it to the background. The deadline is now fixed: when it runs out with the action still `wait` and a repo made progress, the call prints the `wait` action and `WAIT: repos still running, progress in the last <T>s; run the same wait again` and exits 0 (with `--json`, stdout holds only the action and the `WAIT:` line goes to stderr); when no repo made progress it still prints `TIMEOUT:` and exits 2.

## [5.20.0] - 2026-11-12

### Added

**Backups and the observability UI are set by command, not by editing `system.yaml` (#187).** `/resource:backup <db> --env <env> --to <bucket> [--schedule <cron>] [--retention <n>d|<n>w] [--off]` sets a database's scheduled backup in one PR (without an option it still takes one backup now), and `/system:set --env <env> --observability lgtm|none|off` sets the environment's observability block; `/resource:add` points to both. Update the plugins (`/plugin marketplace update`).

**`/component:explore` and `/system:explore` let you decide a feature in conversation before its spec is written (#662).** Both commands are read-only: they read the code, specs and issues, ask about behaviour and constraints one point at a time and end in a DECIDED block that `/component:spec` or `/system:spec` takes as its starting point. `/issue:triage` has a new route, "needs exploring", for issues too open to spec. The weekly `/platform:retro` shows explored specs next to the others since this release. Update the plugins (`/plugin marketplace update`).

### Changed

**A journey waits less: a system ship answers escalations while other repos run, a task pair that needs each other is merged instead of escalated, and the release reuses the CI run (#186).** `cplat system ship next` returns the new action `answer` for an escalated repo even while others run; the system ship resumes a `decision` escalation that has a suggested answer with `cplat system ship repo resume <repo> --answer '<text>'` and holds every other one with `cplat system ship repo hold <repo>`, so running repos finish, nothing that depends on the held repo starts, and the run ends escalated with the repo table once nothing can go on. When a build task's checks fail only because a later task that depends on it has not landed, the session runs `cplat plan merge <task> <later task> --reason '<why>'` and goes on, and the architect plans such a pair as one task. `/component:release` runs `cplat component release gates --commit <sha>` and prints `gates: reused CI run <url> on <short sha>` when `main`'s `ci` run on that commit passed within 7 days, else `gates: run locally (<reason>)`; for this, component CI in the service-python, service-java, service-go and web-nextjs templates builds the image alongside the gates and tags it only after every gate passed. The local Argo CD scripts of the gitops-app and cluster-gitops templates poll git every 30 s, and restore and discard ask Argo CD for one refresh. Update the plugins (`/plugin marketplace update`) and run `/platform:update` in your repos to get the template changes.

### Fixed

**A land session no longer calls a running check stuck by misreading time zones (#673).** When `cplat pr wait` and `cplat component ship land` ended with checks still pending, the session was left to judge from raw timestamps, and spec 179's land session mixed local time with UTC and escalated an e2e job that had run for 17 minutes. The message now names each pending check with how long it has run (from the API's `startedAt`, in UTC), and its hint says a running check is not stuck, because cplat itself reruns runs whose jobs only queue.

**A killed run's idle time no longer counts against the `minutes` budget on resume (#676).** When a ship run ended without writing a stop (its process was ended on purpose), the resume carried its minutes up to the resume, so an idle night used the whole budget and `cplat headless` stopped at once with `budget exhausted: minutes`. The ledger now records each root's last sign of life, and the resume carries the minutes only up to it.

## [5.19.0] - 2026-11-12

### Changed

**Prompt tests check structure, not sentences, and the prompt size cap has a sanctioned way up (spec 180).** About 67 test files pinned exact sentences of the plugin prompts, so every prompt change broke unrelated tests, and the byte baseline of the rule register could not be raised without a hand edit. `cplat platform rules check` now resolves every link, heading anchor, plugin-root path, `cplat <noun> <verb>` name and slash command a prompt names, and fails a test literal of 4 or more words that occurs in a prompt unless it is marked `# interface: <reason>`; its report counts the targets and the interface pins. The tests assert what a prompt points to (`tests/cplat/structure.py`) and leave behaviour to the eval gate. `cplat platform rules rebaseline --reason "<why>"` raises `baseline.prompt_bytes` only when the eval gate passes for a clean tree and records the raise in `baseline.history`; `cplat platform pr-check` shows it and refuses a raise without its history entry. See [ADR-103](adr/103-prompt-tests-check-structure-not-wording.md) and [the register guide](rules/README.md).

### Fixed

**Turning on observability no longer fails the gitops repo's secrets scan on the log tailer's checksum (#678).** Since 5.18.0 the generated collector carries a `checksum/tailer` annotation for the log tailer, and the secrets scan flagged its 16 hex digits as a secret, because the baseline skipped only `checksum/config`. The baseline's generated-lines pattern now covers both checksums, and `/platform:update` widens exactly that pattern in an existing repo's `.secrets.baseline.json` (the file stays repo-owned; nothing else in it changes). **Action:** run `/platform:update` in each gitops repo that has observability on.

## [5.18.0] - 2026-11-12

### Added

**Container logs now reach the log backend (#182).** Until now logs arrived only if a service's SDK pushed them. With `observability` on, the environment's collector pod runs a `log-tailer` container that follows every pod's stdout through the Kubernetes API (a namespaced Role for pods and pod logs; no ClusterRole, DaemonSet or host path, so the Kyverno guard rails still admit every workload) and sends it to the collector with `service_name`, `k8s_namespace_name`, `k8s_pod_name` and `deployment_environment`. The component templates log `trace_id` and `span_id` so a log line links to its trace. See [ADR-098](adr/098-pod-logs-are-read-through-the-kubernetes-api-next-to-the-collector.md). Run `/platform:update` to pick it up in existing environments.

**Shared numbers and indexes now come from cplat (#659, #660, #477, #577).** `cplat spec new` takes one more than the highest spec number on main, every pushed branch and every open PR, and `cplat spec check` reports a spec or ADR number that this branch and another branch or PR both add. `cplat adr add <slug> --decision "<one line>"` writes the next ADR from the platform's template and appends exactly one row to the ADR index, so the architect no longer numbers ADRs or edits the index by hand. A criterion that changes another spec's active criterion ends with `(replaces AC-<NNN>.<n>)`; the old one is struck through as `superseded by`, counts as withdrawn in trace, verify and the done count, and `cplat spec check` refuses an unstruck target (`cplat spec new --from-plan` strikes it for a system plan's slice). A cplat command whose output pipe is closed (`cplat … | head -1`) exits 141 without a traceback and no longer files a crash issue. See [ADR-099](adr/099-shared-numbers-and-indexes-are-handed-out-by-cplat.md) and [spec 183](specs/183-shared-numbers-and-indexes-come-from/spec.md). Update the plugins (`/plugin marketplace update`).

**Parallel ships no longer stop each other, and the usage limit pauses a run instead of failing it (#184).** Runs in several worktrees used to collide on one ship slot, a usage limit ended a run as a failure, and a land stopped when another PR took the same ADR number or rule number. Now `cplat headless` takes a slot from a per-repo pool (`slots` in `.platform/dispatch.yml`, shared with the dispatcher and every worktree), prints `waiting for a slot: held by …` or, with `--no-wait`, exits 1 with `slot busy: held by …`, and frees a stale slot with `freed a stale slot of …`. A session that hits the usage limit pauses the run (`paused: usage limit, next try at <time>`, 5 to 60 minutes between tries) and after 360 minutes in total exits 1 with `environment pause: usage limit resets at <time or "unknown">`, recorded as escalated with cause `environment`; running the same command again continues. The land renumbers a clashing ADR and rule register entry (`renumbered ADR-<old> to ADR-<n> …`) and reads CI logs on its allowlist. `devbox run ci` lints changed templates and reports file, line and rule, and env-prefixed devbox commands in a plan are allowed verbatim. See [the guide](unattended-delivery.md). Update the plugins (`/plugin marketplace update`).

**A guide to reviewing a spec before you approve it ([#661](https://github.com/ika100/sdlc-foundry/pull/661)).** Approval is the one decision the platform cannot take for you, but nothing said what to check in it. The new guide [Reviewing a spec](REVIEWING-A-SPEC.md) gives a reading order that lets you stop at the first wrong part, one question per part, and red flags for acceptance criteria, including a criterion that changes what an earlier spec promised (#477). The quickstart links to it at the approval step.

### Changed

**Unattended runs ask less: instance settings, `git rm`, type-only test changes, one test review and smoke findings no longer stop for you, and platform-repo escalations go to the desktop (spec 179).** Instance settings from the system plan become `before-merge` gitops entry operations (#653), `git rm` of tracked files is allowed (never forced, #654), type-only test changes are recorded with `--tighten` (#655), the acceptance tests are reviewed once before they freeze ([ADR-101](adr/101-acceptance-tests-are-reviewed-once-before-they-freeze.md)), the tester fixes smoke-test findings in the build (#616), and escalations of runs in the platform repo go to the desktop, never to GitHub, unless `events.escalation.github` is set (#642, #643). **Action:** update the plugins (`/plugin marketplace update`); gitops-app repos get the new plan check with `/platform:update`.

**The journey measurement counts the system ship's repo sessions as agent time and attributes waiting only from evidence (spec 181).** The old `scripts/journey/measure.py` counted a minute as waiting whenever the coordinator waited, even while a headless repo session worked, and named the kind of wait from the command text alone. The measurement is now `cplat platform runs journey measure` (`scripts/journey/measure.py` forwards to it): each minute counts once, a person first, then agents when any thread works (the coordinator, its subagents, and the repo sessions found through the run records), then waiting. Waiting is attributed to CI, deploy, promotion, restore, cluster or smoke only from evidence (Actions runs, run-store phases, wait records), otherwise it is `unattributed`. `--steps` prints a per-step table, `--json` the exact split, and `--journey <run_id>` writes it to the journey record as a `journey_split` follow-up that `cplat platform runs report --benchmarks` shows as medians per stage, part and journey. See [ADR-096](adr/096-journey-waiting-is-attributed-from-evidence.md) and [spec 181](specs/181-journey-measurements-count-waiting/spec.md).

### Fixed

**Every merge into `main` takes one land path with a stated mode (#648).** A release whose branch fell behind `main` used to catch up silently; it now pushes and merges nothing and stops with `main moved: start the release again` and a `fix:` line (close the release PR, delete the release branch, run `cplat platform release`). The other land commands update the branch and wait for the new head's checks before merging, and a refused merge goes back to waiting, at most 3 times, then stops with `merge refused 3 times: <reason>`. Tests in `tests/cplat` wait for events through `tests/cplat/waiting.py` instead of fixed sleeps, and `scripts/check-test-sleeps.py` checks it ([ADR-100](adr/100-every-merge-into-main-takes-one-land-path-with-a-stated-mode.md), [ADR-097](adr/097-tests-wait-for-events-never-for-a-fixed-time.md)).

## [5.17.0] - 2026-11-10

### Added

**A build catches test and sign-off problems before the pull request (spec 172).** `cplat spec test-diff` now judges only the frozen red-tests files, so later tests in the same directory no longer trip it. `devbox run test-fast` takes arguments (`cplat quiet test-fast -- <args>`, also `--repeat`), and `cplat component build tests <spec> <task>` prints the tests of one task, so a coder runs only its own tests while the whole suite runs at build step 2.5 and in Phase 3. A new build step 2.6, the load run, runs the spec's new tests three times at once before Phase 3; a failure that does not repeat goes to the tester as a harness problem. In the platform repo `cplat component build merge` refuses a task branch with an unsigned commit, and `cplat platform rules check` reports a `hidden-rule` finding for a rule hidden in a prompt without a register entry. See [ADR-094](adr/094-a-build-runs-each-coder-on-its-own-tests-and-new-tests-under-load.md). Update the plugins (`/plugin marketplace update`).

**A `starter` plugin installs the starter set, and every plugin brings the `shared` plugin it needs (#644).** `/plugin install starter@sdlc-foundry` installs `shared`, `system`, `component` and `platform` in one step; each plugin installed alone brings `shared` with it. This needs Claude Code 2.1.311 or later. An existing installation needs only `/plugin marketplace update` followed by a plugin update (`claude plugin update <name>@sdlc-foundry`). See [ADR-095](adr/095-plugins-declare-dependencies-and-starter-bundles-the-set.md).

### Changed

**A quickstart that works as written, and docs that CI checks against the code (#587).** The README quickstart and the user journey installed only `shared`, whose commands moved to `system`, `component` and `platform` in 5.0, and the site's getting-started page left out `shared`, which carries `cplat`. There is now one quickstart, `docs/QUICKSTART.md` (the first page of "Get started" on the site): the starter plugins, the full sample manifest, and per step how long it takes, what you will see and what to do when it fails. A test runs its manifest through `cplat system new`. The new `scripts/check-docs.py` runs in CI and `devbox run quality` and fails when a user-facing page names a command that does not exist or is a tombstone, a flag its command file does not name, a tombstone-only plugin, an install block without the starter set, an undefined `devbox run` recipe or an invalid system manifest ([ADR-087](adr/087-user-docs-are-checked-against-the-code.md)). Its first run found 80 problems, now fixed: among them `--secret-ref` of `/component:add`, which the command never documented, and 4.x bootstrap commands in the web, Java and Go plugin READMEs. The README is down to 94 lines (the maintainer notes moved to CONTRIBUTING), the GitOps repository is named `<system>-gitops` throughout the user journey, the 4.x tables moved from the domain model into the migration guide, and the v4 field reports and design-history pages left the site. Plugins: component 1.15.1, api 1.2.1, web 0.7.1, svc-go 0.7.1, svc-java 0.7.1.

**The guides read without internal spec numbers (#636).** About 110 references such as "(spec 102)" or "AC-121.20" are gone from the guides (unattended delivery, domain model, agents, adopting and six more); where an ADR link stood next to one, the ADR link stays. Two stale statements are corrected: `/resource:upgrade` refuses to move a cache or broker down a version, and separate clusters per environment are not supported yet. `scripts/check-docs.py` now applies the rule to every guide in `docs/`; the measurement records, 4.x history sections and closing "Background" sections keep their spec numbers ([ADR-087](adr/087-user-docs-are-checked-against-the-code.md)).

### Fixed

**Unattended runs settle their own small problems (spec 171).** A headless ship now runs in the platform repo: its committed settings hold the allowlist of the library template, `devbox run validate` fails naming each rule it lacks, and the preflight refuses a repo whose settings allow neither `cplat` nor reading the installed plugins with `preflight failed: no-repo-allowlist: <rule>` (#621). `ship land` and `cplat pr wait --merge` report a merge GitHub accepted as merged when a local cleanup fails, with one `WARNING:` line per failed step instead of "merge conflicts" (#622), merge only if the PR head is still the commit whose checks were judged (#623), push local commits first and judge only the new head's checks (#625), and regenerate a conflict confined to the backlog index at most 3 times instead of stopping (#633). See [ADR-092](adr/092-a-land-settles-what-has-an-obvious-answer.md). `cplat platform pr-check` reads a body file in a linked worktree's git dir and reports a missing or unreadable one as one `ERROR:` line, not a traceback (#613). A test-helper fix that changes no assertion is recorded with `cplat spec test-diff --tighten` without asking the person (#624). The Stop hook no longer counts a running `cplat` wait as a stop without progress and names it in the block reason (#626, [ADR-093](adr/093-running-cplat-waits-are-visible-to-the-stop-hook.md)); a repeated `--tracks` keeps every issue (a spec created with eight kept only the last). Update the plugins (`/plugin marketplace update`).

**A spec number steers the spec, and a ship PR closes the spec's issues (#638, #645).** The dispatcher read a bare number as an issue and could act on the wrong item: it now reads a spec number as the spec and `#N` or `issue-N` as the issue, refuses an ambiguous number and prints what it acted on. `cplat component ship pr` left `{{CLOSES}}` in the body, so a ship PR did not close the issues the spec tracks: it now fills the closing lines like `cplat pr open --spec` and exits 2 before CI and the push when the body would still contain the placeholder.

## [5.16.0] - 2026-11-10

### Added

**A dispatcher runs the backlog in parallel slots (spec 167).** `cplat dispatch` reads `.platform/dispatch.yml` (slots, a daily token budget, sources, readiness labels, priority, gates) and starts the existing `/component:fix` run for each triaged issue and `/component:ship` run for each approved spec, one per slot in its own git worktree, so you no longer start each run yourself. It is plain code: a model is called only to check that an issue is still true on `main` and whether a spec's work splits into parallel tasks. Fix PRs are landed by the dispatcher on green checks; a unit that ends without finishing restarts once, then becomes a `stuck` need; an escalation labels the issue `needs-decision`. The verbs are `start`, `plan` (read-only, works without a policy file), `status`, `wait`, `report`, `inbox`, `pause`, `resume`, `slots`, `prioritize` and `skip`. `cplat needs` works in a single repo that has a policy file and has two new kinds, `budget` and `stuck`; the notification events `triage`, `budget` and `stuck` and a daily digest are new. `/issue:triage` now adds the label `triaged`. Every merge into the default branch that cplat makes (`cplat pr wait --merge`, `cplat component ship land`) now holds a machine-wide lock per repository and updates a branch that is behind `main` and waits for its checks again before merging, with or without a policy file. See [ADR-088](adr/088-a-dispatcher-schedules-orchestrator-runs-from-a-policy-file.md), [ADR-089](adr/089-every-merge-into-main-holds-the-repo-merge-lock.md), the [dispatcher guide](dispatch.md) and the [spec](specs/167-a-dispatcher-runs-the-backlog-in/spec.md). **Action:** update the plugins (`/plugin marketplace update`); to use it, commit a `.platform/dispatch.yml` and follow the guide.

**Agent rules state their reason, and the few hard rules are marked (spec 168).** Every rule in an agent or command prompt now says why it holds, so an agent can see where the reason does not apply; the 13 rules that are never departed from are marked `**Hard rule:**`, each naming the `cplat` command or CI job that enforces it or why no tool can, and an agent that departs from a practice names the departure and the reason in its report. A register in `docs/rules/` classifies every rule sentence, and `cplat platform rules check` runs in the platform's CI and fails on an unclassified or reasonless rule or on prompts that grew. The retro proposes rules to retire, and `cplat platform pr-check` gates a retirement on the benchmark. See [ADR-091](adr/091-agent-rules-carry-their-reason-in-a-checked-register.md) and the [spec](specs/168-agent-rules-state-their-reason-and-can/spec.md). Update the plugins (`/plugin marketplace update`).

## [5.15.1] - 2026-11-10

### Fixed

**A test fix the red-tests session commits before any code exists no longer stops an unattended run (spec 169).** `cplat spec test-diff` compared against the first 'acceptance tests for' commit, so the session's own second commit counted as a changed acceptance test and the run waited for a person. In a unit-mode run the tests now freeze where the runner recorded the red-tests unit as done; a change after that is still flagged. A tightening that adds a test naming its criterion is no longer refused as `criterion ids changed: []`. `cplat system ship next --wait` no longer reports a repo's escalation from the run before while its restarted session is starting. Found by journey 8.

**`cplat component release wait --commit` names a commit of another repo at once (spec 170, #614).** Run in the wrong clone, it waited 120 s and reported `NO RUN`, blaming a Markdown-only commit. It now asks GitHub whether the commit exists in that repo and answers `NO COMMIT: <sha> is not a commit of <repo>` at the first poll; a network error keeps the old wait. Found by journey 8.

## [5.15.0] - 2026-11-09

### Changed

**A test problem with an obvious answer no longer stops an unattended build (spec 165).** When the reviewer finds an acceptance test looser than its criterion, the tester tightens it to the criterion and `cplat spec test-diff --tighten` records it. The check refuses a removed test, fewer assertions, a new skip or a changed criterion id, and the PR lists every tightened test apart from the changes you approved (#595). Build Phase 1 runs Playwright acceptance tests once before freezing them, so a test that cannot even start goes back to the tester, and the web tester never starts the app inside a test (#582). `cplat quiet test-fast` runs up to five failed tests again alone once; tests that then pass are reported and recorded as flaky and the run goes on (#583). Component plugin 1.14.0, svc plugin 4.7.0, web plugin 0.6.3.

### Fixed

**The dev PR of a system ship lands on the current main (spec 166).** `cplat system ship land` merges main into the `compose/<spec>` branch before it merges the PR, so gitops PRs merged during the run no longer make it conflict or get lost. A conflict in a rendered file takes main's file, pins the run's builds again and renders again; when main already pins a later build of a component, dev keeps it and the report names it. A conflict in `system.yaml` or another hand-edited file stops the run and names the files (#597).

## [5.14.3] - 2026-11-09

### Fixed

**The journey 7 findings (spec 164).** After a prod merge `/instance:promote` waits for the whole prod environment, so a database's backup bucket is synced before anyone relies on the backup (#600). `devbox run pin -- dev <component> <tag>` passes its arguments in new gitops-app repos (`/platform:update` brings it to existing ones; #599). A promotion to staging pins the newest release's own build when main holds only that release's changelog and version bump, so staging tests the image prod will get (#598). When you answer a system ship by changing an acceptance test, the change is recorded as your approval in the same step (#596). Instance plugin 1.4.1, system plugin 1.14.1.

## [5.14.2] - 2026-11-09

### Fixed

A resumed unit-mode run no longer stops on the escalation of the run before (spec 163). `cplat headless` kept the old escalation in `.git/cplat-units.json`, so after a fix and a restart every session stopped again with the old reason. Starting the command again now drops it, as the ship state already did. Found by journey 7.

## [5.14.1] - 2026-11-09

### Fixed

A system ship's repo sessions apply the repo's permission rules in a fresh clone. Claude Code ignores `.claude/settings.json` in a folder it has not trusted, and each repo of a system ship runs in its own new clone (spec 155), so every cplat command was refused and the ship escalated. `cplat headless` now passes the permission rules of the repo's committed settings (the HEAD version, so an uncommitted edit grants nothing) to each session as `--settings`. The file's hooks and other settings stay gated by trust, and `~/.claude.json` is not changed. Found by journey 7.

## [5.14.0] - 2026-11-09

### Added

**A system ship benchmark (spec 156).** `cplat platform runs benchmark system-ship [--repeat N]` ships a fixed system spec with `/system:ship --until repos` on a sample system that differs from the journey's (a Python API, a Go worker and a Next.js UI, two of them independent), and records per repo wall clock, agent time, tokens, sessions, criteria and parallel subagents, plus the run's overlap. `--report` prints median and spread per plugins tree; a difference inside the spread is not a gain. `cplat system ship start --until repos` stops a run done after its repos, before `land`, without a cluster. Report-only: not part of the eval gate.

**Unit mode runs independent tasks at once (spec 159, #560).** In an unattended ship or build (`cplat headless`, and every repo of a `/system:ship`), the `parallel_safe` tasks of one plan level with disjoint `files` now share one unit `batch:<id>,<id>`: its fresh session runs build Phase 2's parallel batch (one coder per task at once in worktrees, merged in order with `cplat component build merge`, the existing re-plan and fallback rules). `cplat headless --parallel N` caps a batch (default 3); `--parallel 1` keeps one task per session. Before, the supervisor ran every task in a session of its own, one after another.

### Changed

**A system ship's repos run in their own sessions (spec 155, ADR-086, #560).** `/system:ship` no longer ships a component repo through a subagent of the gitops session, which could not start subagents of its own and ran without unit mode. `cplat system ship repo start` writes and approves the repo spec from the plan and starts `cplat headless "/component:ship <repo spec>"` in the clone, a child run of the system ship: the same ship as on its own, with one session per unit; independent repos still run at once up to `--max`. `cplat system ship next --wait` records each finished ship and starts a session that ended early once more, then escalates the repo (`environment`). A plan from before spec 147 is refused with the hint to re-plan.

### Fixed

**cplat builds a system ship's gitops entry (specs 155, 156).** `cplat system ship entry apply <id>` applies the plan's `gitops:` operations in the entry's worktree, one commit each, and runs `devbox run validate`; `/system:ship` uses it instead of having the session run each `cplat component set` and git itself. The worktree lives in the git dir, where a headless session may not run git, so the entry failed in some unattended runs. The system-ship benchmark now waits for the repo sessions a run started (they finish after an escalation) and stops what still runs after an hour, before it resets the sample repos under them.

**A system ship records a repo whose own session finished (spec 155).** A repo's headless `/component:ship` archived its ship state when it finished, so `cplat system ship next --wait` no longer saw the finished ship and would have started the session again. The unit-mode supervisor now leaves a run linked to a system ship for the system ship to record and archive, and the wait and `repo result` also read an archived state. Found by the system-ship benchmark.

Every benchmark starts from a fresh state. The single-repo benchmarks (`quick-task`, `build`) now remove the last run's cplat state from the git directory too, as `system-ship` already did. Before, after one escalated build, every later run resumed that escalation.

**Found by the second system-ship benchmark run (specs 155, 156).** `cplat system ship repo result` no longer archives a component ship while the repo's own session still runs: archiving it under the session made its supervisor see no unit left and report an escalated run as shipped. The benchmark's git and gh calls retry a dropped network as `core.run` does (spec 148). The testers assert on parsed values, never on serialized text: the order of keys in a JSON object is never part of a contract (an acceptance test that compared re-marshalled JSON could never pass).

Three causes of escalated unattended runs, found by the system-ship benchmark:
- The preflight retries a dropped network when it checks push access. A failed check no longer reads as "cannot push to <repo>: ask for write access".
- The Go, Java, Next.js, gitops-app and cluster-gitops templates ignore `.claude/worktrees/`, `.claude/settings.local.json` and `.claude/scheduled_tasks.lock`, as the Python templates already did. A `git add -A` no longer stages a parallel batch's agent worktrees. Existing repos get the change with `/platform:update`.
- New Go repos start on Go 1.26. Go 1.25 is out of support, and its standard library vulnerabilities failed the security gate of every Go build.

The `system-ship` benchmark sample is refreshed to match (task version 2).

The preflight retries a dropped network when it checks the `gh` login. When GitHub stays unreachable, it says so, instead of reporting that gh is not logged in.

A coder of a parallel batch now moves its worktree to the feature head with `cplat component build reset <sha>` instead of `git reset --hard`, which no allowlist grants. Headless runs refused that command, so every coder of a batch stopped before writing code and the run escalated. The new command moves only a clean agent worktree and refuses the main checkout (component 1.13.2).

**A lint suppression in an acceptance test is not a changed test (spec 160, #570).** `cplat spec test-diff` accepts an acceptance test whose only change is a line-level linter suppression that names its rule (`//nolint:<rule>`, `# noqa: <code>`, `# type: ignore[<code>]`, `// eslint-disable-next-line <rule>`, `@SuppressWarnings("<name>")` on a method) and reports it as `lint suppression only: line <n> …`; a file-wide or rule-less suppression, or one with a code change, is refused. Coders suppress a linter false positive in an acceptance test that way instead of stopping the build, and the reviewer lists every such suppression in `verification.md`.

## [5.13.1] - 2026-11-07

### Fixed

**A build no longer stops before its PR because an earlier run's land unit was left done (spec 131).** A unit-mode build keeps its units in the clone's git directory. When the same spec ran again in that clone (the benchmark reuses its sample clone), the `land` unit was still marked done from the earlier run, because the check that reopens units whose commit left the branch skipped `land`. The build then ended after `verification` without a PR. A done `land` unit now stays done only while its commit is on the branch or its PR is still found. The 5.13.1 eval gate found it: two build benchmarks in a row ended without a PR.

**The journey 6 findings (spec 154, #557–#560).** `scripts/release-check.py gate` retries a GitHub read that hit a dropped network and says "cannot read … run the gate again" instead of "no green upgrade e2e" when it still cannot read. `cplat system wait` fetches `main` once when Argo CD reports a revision the clone does not know, so a wait started before a pin PR follows the newer build. `/resource:restore` names the way out when no backup has completed yet (or the time is after the latest restore point): `/resource:backup <db> --env <env>` first. The system plan check refuses a component repo slice with more than 12 criteria unless it says why in `criteria_why:`. Existing gitops repos get the new plan check with `/platform:update`.

## [5.13.0] - 2026-11-07

### Added

**`cplat platform pr-check` runs the platform repo's house rules before a PR opens (spec 150).** It checks the PR title, the spec rule, the changelog fragment (a `feat`, `fix` or `perf` PR that changes code needs one, with a valid name and text), the plugin manifests and versions, the DCO sign-off of every commit and the Markdown links with the same functions CI runs, and prints one `ERROR:` line per problem with the fix; `--fix` shortens a title longer than 72 characters. `cplat pr open` in the platform repo refuses before the push when the fragment or the versions break a rule. In the 14 days before 2026-11-07 these rules turned 31 CI rounds red.

**Prompt changes pass the benchmark before a release (spec 151, [ADR-085](adr/085-prompt-changes-pass-the-benchmark-before-a-release.md)).** `cplat platform eval-gate` finds the prompt files (agents, commands, references, skills) changed since the last tag and then needs a `done` benchmark record of `quick-task` and `build` run with exactly this `plugins/` tree, at most 1.5 times the last release's median tokens. `cplat platform release` runs the gate before it creates the release branch; `--skip-eval "<why>"` releases anyway and writes the reason into the release PR.

**A build reports how strong its acceptance tests are (spec 152).** `cplat spec mutate <id>` changes the lines a Python build changed in small ways, one at a time (a comparison or boolean flipped, `not` dropped, a constant changed, a returned value replaced by None, at most 20), runs the tests that name the spec's criteria against each, and reports how many of these faults they catch and which survive. `/component:build` writes the result into `verification.md` after the reviewer (report only; nothing stops on the score). Other shapes are skipped for now.

### Changed

**A spec decides by default and asks only what it may not decide (spec 149, [ADR-084](adr/084-a-spec-decides-by-default.md)).** The product-manager takes every decision with a sensible default (a limit, a format, an order, a status code, a wording), writes it into the criteria and lists it in the spec's new `## Assumptions` section. Open questions are only about security or access, money, deleting, migrating or exposing data, or a request too ambiguous to build. `/component:spec` and `/system:spec` show the assumptions with the criteria and ask once: approve with these assumptions, change one, or review the file first. A changed assumption is struck through, so `cplat spec list --json` and the "How this was built" block can count the revised ones. In journeys 3 to 5 every one of 56 questions was answered with the suggested answer. Update the plugins (`/plugin marketplace update`); specs written before keep working unchanged.

**The ship's deploy wait asks Argo CD for a refresh instead of waiting for its poll (spec 153).** When the app of `/component:ship`'s deploy phase still waits for the new build 45 seconds into the wait, `cplat` asks Argo CD once for a hard refresh (Argo CD polls git every 3 minutes), as `cplat system wait` does since spec 148. `gh`'s own offline message (`error connecting to api.github.com`, `check your internet connection`) is now retried like any call that never reached GitHub.

### Fixed

**Transient errors and slow progress no longer stop a run (spec 148, #539–#545).** A `gh` call or a networked git command that failed because the network dropped runs again for up to 5 minutes; after a reset, a timeout or a 5xx only calls that are safe to repeat run again (reads, `gh pr ready`, `gh repo edit`, `gh api` GET/PUT). `cplat system new` creates each repo and pushes it in two steps, and `--resume` decides per repo from GitHub, so a repo that never reached GitHub is created and pushed instead of skipped; a manifest's `owner:` that names a GitHub organisation sets the organisation when `org:` is missing. `cplat system wait` asks Argo CD once for a hard refresh of apps still behind after 45 seconds and of the root app when it shows a ComparisonError. `cplat spec land` stops with the real cause when the draft PR cannot be marked ready. `cplat system ship next --wait` keeps waiting while a repo makes progress (a new phase or commit). The release's security gate names the audit tool the repo's recipe runs and runs or reports the image scan. In journey 5 these cost three stops and about 20 minutes. Update the plugins (`/plugin marketplace update`).

**The build, ship and fix-rounds benchmarks fit a build made of unit sessions (spec 151).** Since spec 131 a build runs one session per unit (acceptance tests, each task, verification, land), but the benchmark tasks still allowed 2 sessions for a build and 4 for a ship, so every build benchmark stopped after its first task ("stopped after 2 runs"). They now allow 8, 12 and 8 sessions (task versions 6, 5 and 2). The eval gate found it on its first use, for 5.13.0.

## [5.12.1] - 2026-11-06

### Fixed

**A plan whose spec hash has only digits is no longer stale (#536).** `cplat spec check` compared the plan's `spec_hash` as YAML parsed it; a hash like `756184979554` (about 1 in 280) is a YAML integer, so a current plan was refused as "the acceptance criteria changed" and `/component:ship` stopped in its plan phase. The hash is now read from the text of `plan.md`, which also keeps a leading zero.

**A gitops PR for a public component no longer needs `SERVICE_REPOS_READ_TOKEN` (journey 5).** The `service CRDs` step of the gitops CI refused every PR with a `Service-ref` marker when the secret was not set, although the component repos of the journey are public; `/component:ship` stopped for a token nobody needs. The step now falls back to the workflow's own token, which reads public repos; a private repo it cannot read fails naming the secret. Existing gitops repos get the change with `/platform:update`.

## [5.12.0] - 2026-11-06

### Changed

**The system plan writes the repo specs (spec 147).** A system ship no longer has a product-manager write every repo spec again from the system criteria. The system planner lists each component repo's own criteria in the plan (`criteria:`, 3 to 8, each naming the system criterion it serves); `cplat spec new --from-plan` writes them into the repo spec, which `/system:ship` approves at once, without questions. The gitops plan check refuses a slice whose criteria miss a system criterion of its slice. Plans without repo criteria keep the old flow. `cplat spec check` warns (never fails) when a spec has more than 12 active criteria. In journey 4 the repo specs came out at 19 and 23 criteria and the step took 65 minutes and half of the tokens; existing gitops repos get the new plan check with `/platform:update`.

**Agents keep their final report short, and the docs recommend a fresh session per feature (journey 4 analysis).** Every agent's last message stays in its caller's context for the rest of the run; in journey 4 the 23 reports ran to 2–5 k characters each. Every agent now keeps it to at most 15 lines (the outcome and what the caller must act on). "Unattended delivery" explains that the session's length drives token usage (71 % of journey 4's tokens were the main session re-reading about 183 k tokens per call) and recommends `/clear` after a finished feature: the ship commands resume from their state files.

### Fixed

**A reordered import inside a test function no longer stops a build (#519).** `cplat spec test-diff` already ignored top-level imports that a formatter re-sorts, but not imports inside a fixture or test function. When `lint-fix` moved such an import once the imported package existed, the build stopped for a person's OK although no assertion had changed. Runs of imports are now compared sorted at every level of the test file.

**The Python service's metrics smoke test passes with several instances (#520).** It sent a request and read `/metrics` once, but each instance counts only its own requests, so with two API instances the read could reach the other one and the dev smoke went red. It now repeats the requests and the read, up to 20 times, until one instance has counted both. Existing Python repos get the change with `/platform:update`.

**A system ship finishes after a red dev smoke that only a test change fixed (#521).** The fixed build has the image dev already runs, so the resumed ship's pin changed nothing, and opening the dev PR failed with "No commits between main and compose/…": the ship could neither rerun the smoke nor complete. Now `cplat system ship repo result` sees that dev already runs the image, opens no PR, and `land` reruns the dev smoke on the revision that landed.

**New operators reach a cluster through git; agents no longer run `bootstrap` for them (#522).** Once `operators/root.yaml` is applied, the Argo CD application `platform-operators` syncs every new file under `operators/apps/` by itself, but `/system:ship` still ran `devbox run bootstrap` after every change under `operators/`, and the hints of `/resource:add` told agents to run it, against the gitops repo's rule that only a person runs bootstrap. Now the land step checks the cluster for `platform-operators` and, when it is there, leaves the operators to Argo CD; the hints and the gitops CLAUDE.md say that bootstrap is needed only once per cluster. Existing gitops repos get the CLAUDE.md change with `/platform:update`.

## [5.11.0] - 2026-11-06

### Changed

**The largest command files are a third smaller, so every later call of a coordinator session carries less context (#496).** A command file stays in the session once it runs and is sent again with every model call (about 300 calls in a measured journey). `/component:build`, `/component:ship`, `/component:release`, `/component:spec`, `/component:fix`, `/system:ship` and `/system:spec` went from 79,058 to 52,780 bytes together (−33 %; build 19,908 → 14,026, ship 12,052 → 7,516, release 11,361 → 7,953, spec 10,976 → 6,358, fix 7,957 → 4,773, system ship 10,195 → 7,087, system spec 6,609 → 5,067). Repetition and descriptions of what `cplat` already does or prints are gone; the PR body templates and final reports, `/component:spec`'s list, index, migrate and `--from-plan` modes, the gitops entry of `/system:ship` and the list and track modes of `/system:spec` moved into `references/` files that the command reads only when that path or phase comes. No rule and no step changed. Update the plugins (`/plugin marketplace update`).

### Fixed

**A ship no longer builds on the squash-merged spec branch (#494).** `gh pr merge --squash --delete-branch` deletes the spec branch on GitHub and in the clone but leaves the stale remote-tracking ref `origin/feature/<spec>`, so `cplat component ship start` tracked it and built on the spec's old commits: the build PR conflicted with `main` on `spec.md` (the #410 fix only covered a local branch that was left behind). The ship now drops a remote-tracking ref whose branch is gone on origin and starts the feature branch from `origin/main` when the checkout has nothing `main` lacks, in a component ship and in every repo of a system ship. Update the plugins (`/plugin marketplace update`).

**The Python templates' lint gate no longer trusts a stale ruff cache (#495).** In a service repo the local `devbox run quality` passed while the first CI run failed on an import-order error (I001): a stale `.ruff_cache` hid it locally. The `lint` recipe of `service-python` and `library-python` now runs `ruff check --no-cache` and `ruff format --no-cache --check`, so the local gate sees what CI sees. Existing Python repos get the change with `/platform:update`.

**Coordinators wait for their subagents without polling, and a working background agent is progress (#496).** Ship and build coordinators waited for background subagents with hand-written shell loops on output files, git HEAD or docker images, and ended turns while an agent still ran, so the Stop hook counted stops without progress and escalated the run. `/component:build`, `/component:ship`, `/component:plan`, `/component:fix`, `/component:release` and `/system:ship` now launch subagents in the foreground (`run_in_background: false`, parallel ones as several Agent calls in one message) and never poll for them. The Stop hooks of `/component:ship` and `/system:ship` let a session stop while one of its background subagents still works and do not count that stop. Update the plugins (`/plugin marketplace update`).

**`/component:new --system OWNER/REPO` creates the repo under OWNER (#497).** Without `--org` the new component repo went to the personal `gh` login, not to the owner of the system it joins. The owner of `--system` is now the default; `--org` still overrides it.

**A system spec no longer gets `(smoke)` criteria (#498).** The product-manager marked two criteria of a system spec in a gitops-app repo `(smoke)`; `cplat spec check` rejected them (a gitops-app repo has no smoke tests) and the spec took one more round. The product-manager agent and the `/system:spec` brief now say that smoke criteria belong in the component specs. Update the plugins (`/plugin marketplace update`).

**The Python tester's lock-holding fixtures release their database session (#499).** An acceptance-test fixture held a Postgres table lock with `psql … pg_sleep(60)` and on teardown killed only the `psql` client; the server kept the session and the lock, and the next tests blocked and failed. The Python tester agent now holds such a lock in a Python connection the fixture closes in a `finally`, or ends a separate session with `pg_terminate_backend`. Update the plugins (`/plugin marketplace update`).

**A `git push` that GitHub refuses for a transient reason is retried instead of escalating the ship (#500).** A push rejected with `remote rejected … fatal error in commit_refs_rules`, a 5xx (`RPC failed; HTTP 502`), a dropped or refused connection or an unresolved host used to fail at once, and an unattended ship stopped until a person said "retry". Every push of cplat (ship, system ship, fleet, spec PRs, releases, gitops PRs) now backs off (15 s, doubling to 2 min) and pushes again for up to 8 minutes before it fails with the last error; any other refusal (non-fast-forward, protected branch, permission) still fails at once. Update the plugins (`/plugin marketplace update`).

**Parallel-safe plan tasks run in parallel again when worktrees start at `main` (#501).** A session started outside the repo root (as `/system:ship` does) never reads `worktree.baseRef: "head"`, so the worktree probe of `/component:build` saw `main`'s HEAD and every task ran one after another. A probe off the feature head no longer means sequential: each coder of a parallel batch first resets its worktree to the feature head, and `cplat component build merge` refuses a task branch that does not contain the acceptance tests. Only a worktree that cannot be created makes the build sequential. Update the plugins (`/plugin marketplace update`).

**`cplat deps patch` works in a fresh repo (#502).** The `deps-findings` and `deps-bump` recipes of every template dropped their arguments: devbox passes them to a recipe as `$1…$n`, and the recipes did not forward them, so `scripts/deps.sh` printed its usage, and `cplat deps` reported a devbox error with the hint to run `/platform:update`, even in a repo created minutes before. The recipes (and the `migrate-new` recipe of `service-python`) now forward `"$@"`, and a failing `deps-findings` reports the recipe's own last line instead of devbox's wrapper line, without the update hint. Existing repos get the change with `/platform:update`.

**A scoped test run runs only its targets (#502).** `cplat validate` runs the tests of a change as `devbox run test-fast -- <test files>`, but devbox passes those files to a recipe as `$1…$n` and the `test` and `test-fast` recipes did not forward them, so every scoped run quietly ran the whole suite (correct, but slower). The recipes of all five component templates now end with `"$@"`; the Python recipes no longer name `tests/` (without arguments pytest runs the `testpaths` of `pyproject.toml`, so a run without targets still runs the whole suite, `test` with coverage). For `service-go` and `service-java` extra arguments reach `go test` and `mvn` as flags. Existing repos get the change with `/platform:update`.

**A promotion to staging made by hand records its staging smoke (#503).** `/instance:promote --to staging` pinned staging but never ran its smoke, so the prod preview later warned "no staging smoke record" and asked for an extra `/instance:verify staging`. After the merge, `cplat instance promote <component…> --to staging --smoke [--refresh]` now does what the automatic after-dev-smoke promotion does: it waits until staging runs the pins (`cplat system wait`), then runs each component's staging smoke from its clone next to the gitops repo (cloned when missing) and records it like `cplat instance verify staging`, where the prod evidence finds it. Update the plugins (`/plugin marketplace update`).

**A promotion commits every file the render changed (#504).** A prod promotion of a component with a backup bucket rendered `operators/apps/seaweedfs.yaml` and `operators/apps/external-secrets.yaml` but committed only `applications/` and `bootstrap/`: CI failed on render-check and the leftover files blocked the next promotion. Every gitops PR the platform opens (promote, component and resource changes, `/system:set`, autonomy) now commits `operators/` too, refuses before the push when anything else is left uncommitted, and a failed step removes leftovers under `operators/` as well.

**One prod promotion carries a release of several components (#505).** `--version vX.Y.Z` took one component per call, so a release of two components gave two prod PRs that conflicted on `system.yaml` and the ApplicationSet. `/instance:promote --to prod --version api=v0.1.0,web=v0.1.0` now pins each component to its version in one PR; named components (or `--all`) without a version still take their newest release, and `--version vX.Y.Z` for one component works as before. Update the plugins (`/plugin marketplace update`).

**`cplat system wait` keeps waiting on an Argo CD `ComparisonError` with a network cause (#506).** A `ComparisonError` such as `lookup github.com … i/o timeout`, a reset or refused connection or a TLS handshake timeout ended the wait RED at once, although Argo CD retries by itself and a second wait was READY; the coordinator stopped until a person said "wait again". Such an error now counts as pending until the wait's timeout; still there at the timeout, the wait ends RED with its message (`… (still failing after 600s)`). Any other `ComparisonError` and every sync error are still RED at once. Update the plugins (`/plugin marketplace update`).

**A new database backup waits for its bucket, and `/system:status` says when the last base backup fails (#507).** The `ScheduledBackup` of a database backed up to an in-cluster bucket was created together with the database, so its immediate base backup ran before the bucket's SeaweedFS answered and failed; CloudNativePG never retries it, so prod had no working backup until the next schedule, and the status showed the failure as a plain `last base backup never  archiving ok` line. The database's addon now carries a `bucket-wait-job.yaml`: an Argo CD Sync hook (wave 1, the credentials Job's pinned Python image) that waits until the bucket answers a signed `HeadBucket` with the ObjectStore's endpoint and credentials (at most 10 minutes, then it goes on), and the `ScheduledBackup` follows in wave 2. An external backup target is unchanged. The status line of a database whose last base backup failed, or is overdue, while archiving works now ends in `backup failing (<reason>)`. Existing gitops repos get the wait with `/platform:update` and a re-render.

**`operator-lgtm` stays Synced in Argo CD (#508).** The Grafana route in `operators/lgtm/route.yaml` left out the fields the Gateway API CRD defaults (`group` and `kind` of the parent and backend references, the backend `weight`, the rule's `PathPrefix /` match); the API server filled them in, and Argo CD's client-side diff compared the route's lists as a whole and reported the application OutOfSync while Healthy. The route now writes every default out, `cluster-up` applies the same object, and the application uses the server-side diff like every other operator application (#307). Existing gitops repos get it with `/platform:update` and a re-render.

**`cplat pr wait` no longer fails on a run cancelled by concurrency when another run of the same commit passed (#510).** `gh pr create --label` starts two runs of one workflow for the same commit (`opened` and `labeled`); when concurrency cancelled the newer one, the wait judged that cancelled run and stopped with "a required job failed or was cancelled" although the other run was green. Per workflow and head commit the wait now judges the newest run that was not cancelled (the run list's conclusion, else its checks); a cancelled run that no other run of its workflow replaces is rerun once (as a stuck run, spec 079) and is red only when it is cancelled again. Update the plugins (`/plugin marketplace update`).

## [5.10.0] - 2026-11-05

### Added

**A journey run records the time of every stage, and the benchmark report compares journeys across versions (spec 136).** `cplat platform runs journey begin|stage|wait|pr|round|show|end` records one run of the demo journey (empty folder to dev, database and web UI, staging to prod) as a run record of kind `journey`: per stage of the [spec's table](specs/136-the-whole-journey-fits-a-time-budget/spec.md) its wall clock, working time (wall clock minus the time spent waiting for a person), person-wait and external-wait minutes, budget, PRs and extra rounds with their cause, and the same for each part and the whole journey; parts are spans over overlapping stages, and a stage that never ran is `not run`. Every event takes `--at`, so a journey reconstructed afterwards is recorded the same way, and cplat's own waits for GitHub's rate limit count as external waits on their own. `cplat platform runs report --benchmarks` adds a journey table per platform version and coordinator model: the median working time and wall clock of the done runs side by side, the budget, the overrun, the median waits and PR count, and the previous version's medians, with the stages ranked by overrun; `--json` holds it under `journey` ([ADR-081](adr/081-a-journey-is-measured-in-stages-of-working-time.md)).

**The coordinator waits with `cplat`, not with hand-written polling loops (#475).** Commands that left the coordinator to wait made it write its own loops on `kubectl get applications`, a deployment's image, `cplat component ship status` or `gh`: slow fixed sleeps, a new loop after every tool limit, `Synced Healthy` on the old revision counted as done, and no word when Argo CD had not picked up a merge yet. Now the waits are `cplat` commands with one contract (exit 0 reached, 1 red or escalated, 2 timeout, a line per change, 540 s default): `cplat system wait --env <env> [<component>…]` waits until every Argo CD app of the environment is synced to the head of the gitops repo's `main`, `Synced`/`Healthy` and running the pinned image, stops at once on a sync error, a failed sync or `Degraded`, and on a timeout names what each app waits for and prints the command with `--refresh` (a hard refresh) when Argo CD is behind; `cplat cluster wait` does the same for the cluster repo's roots; `cplat component ship wait --repo <clone> [--phase P]` waits for a ship run in another clone; `cplat system ship next --wait` blocks while a system ship's action is `wait`; `cplat component release wait --commit <sha>` replaces the release's shell loop on `main`'s `ci` run. A wait asks GitHub at most once and counts toward the run it runs in. `/component:set`, `/component:add` (an exposure now merges as in `/component:set`), `/instance:promote`, `/system:set`, `/resource:add`, `/cluster:add`, `/system:ship` and `/component:release` name the wait to run, pass `--refresh` after their own merge, rerun a timed-out wait at most twice and then escalate with cause `environment`; a test fails on a `sleep` loop on `kubectl`, `gh` or `cplat` in any command or agent file ([spec 143](specs/143-the-coordinator-waits-with-cplat/spec.md), [ADR-082](adr/082-a-coordinator-waits-with-a-cplat-wait-never-a-polling-loop.md)). Update the plugins (`/plugin marketplace update`).

### Changed

**`/component:release` tags the commit staging runs and writes the CHANGELOG and the next development version after the tag (#426).** The release used to merge a release PR (version bump and CHANGELOG) and tag its merge commit: a new build staging never tested, so the prod promotion refused its digest ([spec 106](specs/106-prod-runs-the-exact-image-staging-tested/spec.md)). Now `cplat component release target` decides the commit: the one staging pins (`sha-<40>`), or `main`'s head for a component without staging (a library, or a repo not linked to a gitops-app). It refuses, naming the staging commit, the candidate commit and the next step, when staging has no instance, does not pin a `sha-<40>` build, runs a commit that is not on `main` or is already released, or nothing is new since the last release. The gates run on that commit, the tag waits for `main`'s `ci` run on it, and the release agent then opens a follow-up PR with the CHANGELOG entry and the next development version (Python `X.Y.(Z+1).dev0`, Java `X.Y.(Z+1)-SNAPSHOT`, web `X.Y.(Z+1)-dev.0`, Go none), merged after green CI and never tagged. The tagged commit's version file therefore shows the previous development version; the release version is the tag, the image's `X.Y.Z` tag and the CHANGELOG, and the summary says which commit was tagged and why. New `library-python` repos read their version from the git tag (`hatch-vcs`), new `service-python` repos read `__version__` and the app's version from `pyproject.toml` ([spec 138](specs/138-release-tags-the-staging-build/spec.md)). Update the plugins (`/plugin marketplace update`).

**A system ship changes dev in one gitops PR, and staging in one more (spec 144).** A system spec across the gitops repo and two components gave dev three PRs (the entry, then one `pin-dev` PR per component), each a CI round, a merge and an Argo CD sync, and with staging on `promote: after-dev-smoke` one staging PR per component as well. Now the gitops entry's `compose/<spec>` PR stays open (`cplat system ship entry land` only waits for its checks), each component ship pushes a marker `ship/<spec>/<component>-<sha7>` when it merged so the gitops-app's `pin-dev` opens no PR for that build, and ends its deploy at "pinned in the system ship's dev PR" once its image is built; the system ship pins every build on `compose/<spec>`, and the new `cplat system ship land` merges that one PR after the last component, waits once for Argo CD, runs every component's dev smoke (as `cplat instance verify dev` records it) and promotes staging for the whole spec in one PR. A component that escalates keeps the PR unmerged, so dev never runs a partial spec. Merges outside a system ship are pinned as before ([spec 144](specs/144-one-gitops-pr-per-environment-for-a/spec.md), [ADR-083](adr/083-a-system-ship-lands-each-environment-in-one-gitops-pr.md)). **Action:** run `/platform:update` in each gitops-app to get the new `pin-dev.yml` (until then a system ship keeps one dev PR per component and says so), and update the plugins (`/plugin marketplace update`).

**The upgrade e2e applies dev, staging and prod in parallel in its setup and backup passes, about 13 minutes faster (#400).** Two of its passes applied the three environments one after another and waited until each was healthy (setup 624 s, backups 579 s of a 35-minute run). `tests/e2e/upgrade.sh` now starts all three at once and waits for all of them; each line carries `[dev]`, `[staging]` or `[prod]`, each environment keeps its log in the work directory, and a failure names every environment that failed with its failure lines, the end of its log and the cluster diagnostics once. The major-upgrade steps stay in order (dev, then staging, then prod). `E2E_UPGRADE_SEQUENTIAL=1` applies the environments one after another as before, for a runner short of CPU or memory.

### Fixed

**A backup bucket no longer has to be used by a component (#418).** `backup: {to: <bucket>}` on an environment or a database instance failed render unless a component running there listed the bucket in `uses` ("a component that runs in prod must use it"), so that component received the bucket's S3_*/AWS_* credentials and could delete its own backups. Now a bucket that is a backup target gets its instance in that environment without a using component, with its credentials only for the database's ObjectStore and Velero; an external target's ExternalSecret goes to `addons/<env>/<bucket>/` when no component uses it. Systems that keep the `uses` render byte-identically. A database instance still exists in an environment only once a component that uses it runs there ([spec 139](specs/139-a-backup-bucket-without-a-using-component/spec.md)). **Action:** none required. Optionally remove the backup bucket from `components.<name>.uses` in `system.yaml` where a component listed it only to make render pass, then `devbox run render`: the component loses the bucket's variables, and an external bucket's ExternalSecret moves from its overlay to the addon directory (its Secret is kept).

**A pull request that changes only `scripts/cplat/` no longer runs every template smoke in CI (#407).** `detect what changed` in `.github/workflows/ci.yml` turned all smoke jobs on for any change under `scripts/`, so a cplat-only PR waited for the service-java smoke (113–191 s) and missed spec 112's 120 s target. The smokes now start only for the repository scripts they depend on: `scripts/detect-shape.sh` and `scripts/sync-template-copies.py` (all smokes) and `scripts/test-plan.sh` (gitops-app); other changes under `scripts/` still run the cplat tests and the e2e scope rules, and a test fails when a smoke starts calling another repository script.

**A local cluster no longer runs External Secrets or Kyverno twice once the gitops repo installs them from `operators/` (#425).** A cluster made by an older `cluster-up` had both as k3s HelmCharts (`kube-system`); when the repo later rendered `operators/apps/external-secrets.yaml` or `kyverno.yaml`, `cluster-up` "kept" the HelmChart but still applied `operators/root.yaml`, and `bootstrap` (also run by the ship flow after a merged `operators/` change) applied it without looking, so Argo CD and the k3s Helm controller both managed the same release and CRDs. The new `scripts/operator-handover.sh`, run by `cluster-up` and `bootstrap` before they apply `operators/root.yaml`, hands each such HelmChart over to Argo CD: it marks the release's CRDs `helm.sh/resource-policy: keep`, marks the HelmChart unmanaged and removes its `wrangler.cattle.io/on-helm-chart-remove` finalizer (so deleting it runs no `helm uninstall`), deletes the HelmChart, its install job and the Helm release secrets, applies `operators/root.yaml`, and fails naming any CRD, ExternalSecret, secret store or policy count that changed. Fresh clusters and operators the repo does not render are left as they are. **Action:** `/platform:update` in each gitops repo, then `devbox run cluster-up` (or `bootstrap`) once on a cluster that still has the HelmCharts.

**Smoke tests that write data run only in dev; staging and prod run read-only smoke checks (#474).** The components' smoke tests ran in dev, staging and prod (after deploys and on `/instance:verify`) and left what they created behind, so prod filled up with `smoke-…` tasks. cplat now passes `SMOKE_ENV=<env>` to `devbox run smoke` and, outside dev, `SMOKE_READ_ONLY=1`; the templates' smoke harness then leaves out every smoke test marked as writing: `@pytest.mark.writes` (service-python), `@Tag("writes")` (service-java), the name `TestSmokeWrites<Name>` (service-go), `@writes` in the title (web-nextjs). The rule is in each template's CLAUDE.md (Smoke tests) and in the tester agents. Outside dev, a run in which no smoke test passed (every test writes, or there is none) is reported as `not run: no read-only smoke test ran in <env>` (exit 3 for `/instance:verify`, a WARNING in the prod evidence), never as passed, and `instance verify` records it. There is no cleanup: smoke data already in staging or prod stays until you remove it. **Action:** run `/platform:update` (it refreshes `scripts/smoke.sh`, the harness helper and CLAUDE.md), then mark your own smoke tests that create, change or delete data with the mark above, since `tests/`, `src/test/`, `internal/` and `e2e/` are yours and are not changed; keep or add at least one read-only smoke check so staging and prod still verify something. Update the plugins (`/plugin marketplace update`).

**Agents read `cplat`'s output whole instead of filtering it with `grep` (#476).** An agent ran `cplat instance verify dev 2>&1 | grep -E 'smoke:|Smoke|FAIL'`; the filter hid the `Promotion (staging)` line, the decision whether staging follows the build, so it stayed unclear why staging had not moved and it was promoted by hand. Every command and agent that calls `cplat`, and the subagent prompt of `/system:ship`, now says to read its output whole, never through `grep`, `head` or `tail` (its last lines carry the decisions, next steps and fixes), and to use `--json` where a command offers it; a test fails when a command, agent or reference text pipes a `cplat` call into one of them. Update the plugins (`/plugin marketplace update`).

**Acceptance tests assert on the feature's region, not the whole page, and the reviewer flags unasked layout changes (#478).** Two acceptance tests of a web component asserted that the page shows no list in its empty and error states; the template's header navigation is a list, so the coder rebuilt the header without one, and screen readers no longer announced the navigation as a list. The tester agents (`svc`, `svc-java`, `svc-go`, `web`) now scope each acceptance assertion to the feature's region, found by a test id or a landmark such as `main`, never the whole page, and the reviewer flags a change to template-owned layout (the header, footer, navigation) that the spec does not ask for as a deviation that is not acceptable. Update the plugins (`/plugin marketplace update`).

**The web template's local end-to-end tests no longer need port 3000 (#479).** `devbox run e2e` started the app on the fixed app port, so the tests failed while another local process (a container, a dev server) held it. `playwright.config.ts` now starts the app on `E2E_PORT`, else `PORT`, else a free port it picks, and uses the same port for the server and the tests' base URL; `next start`, `pnpm dev` and the container keep the app port. Existing web repos get the change with `/platform:update`.

## [5.9.1] - 2026-11-05

### Fixed

**A Python release refreshes `uv.lock` with the version (found in journey 2 of 2026-11-05).** The release agent bumped `pyproject.toml` but not the project's own line in `uv.lock`, so the release PR's image build (`uv sync --locked`) failed until the lock was refreshed by hand. The release now runs `uv lock` and commits the lock file with the version bump.

**`/component:release` tags only after `main` built the image, and build agents add nothing beside their task (found in the journeys of 2026-11-05).** The release pushed its tags before `main`'s CI had built the release commit's image, so the tag jobs failed and had to be rerun; it now waits for that `ci` run and stops without tagging when none starts or it is red. And a build agent added an `image-smoke` recipe and script nobody asked for in both journeys; the coder and deployment agents of every language now build only what their task lists and name a useful extra in their report.

**Opening a gitops PR survives a temporary GitHub error (found in journey 1 of 2026-11-05).** `component set --pr`, `system set --pr`, promotions and the other gitops commands stopped when GitHub answered `gh pr create` with a 5xx or a timeout, and the PR had to be opened by hand. They now try again twice (after 5 s and 15 s); any other error stops at once, and the clone is left clean as before.

**Grafana answers at `grafana.localhost` when the gitops repo installs the observability stack (found in journey 2 of 2026-11-05).** `cluster-up` created the route only for a stack that existed when it ran, so `observability: {ui: lgtm}` turned on later had no address and needed a port-forward. The rendered `operators/lgtm/` now carries the same HTTPRoute (`grafana` in `observability`, on the default Gateway), so both converge.

## [5.9.0] - 2026-11-05

### Added

**A feature of one component takes the component route (spec 140).** `/system:spec` recognises a description that names exactly one component and needs no resource, exposure or environment change, and asks once whether to specify and ship it in that component's repo with `/component:spec` and `/component:ship` (recommended): one spec, one PR, one ship, no plan. Features that span repos or need a resource keep the system route. `/system:new` and a new gitops repo now recommend the route by scope for the first feature.

**An approved system plan asks no new questions (spec 141).** When `/system:ship` writes a repo's spec from the approved plan, open questions that have a suggested answer no longer stop the unattended ship: the answers are taken, folded into the repo spec's criteria and listed under `## Decisions taken during the ship`. The system ship's final report lists them per repo ("Decisions taken for you"), the run record counts them, and the repo's PR gets one comment with them. A question without a suggested answer, or one that would change the system spec or the plan's contract, still stops the ship. The product manager now prefers the system spec's answers over a new question.

**No avoidable stops in the journey (spec 142).** `/component:set --expose` merges its PR on green CI without another question (say so to leave it open). After `/system:ship` merges a gitops change under `operators/`, it applies the operators itself on the local cluster of `devbox run cluster-up` (`k3d-<system>-local`); other clusters keep the human step. `devbox run bootstrap` fast-forwards a stale `main` first, or stops before applying anything. A green `instance verify dev` promotes staging when it is set to `after-dev-smoke`, as a ship does, so fix and release builds follow too. A gitops command whose PR step fails leaves the clone clean (back on `main`, nothing changed, its local branch deleted), and a stale local branch of a merged PR no longer blocks the next one.

### Fixed

**A dev or staging pin PR in a public gitops repo no longer stays blocked (found in journey 2 of 2026-11-05).** GitHub holds the runs of a PR that `github-actions[bot]` opened; `pin-dev` and `pin-staging` approved only the first held run they saw (the `specs` run), and when the PR's `ci` run then failed at startup without a job, branch protection blocked the merge forever. Both workflows now approve every held run until the PR's `ci` run is running with jobs; if it is missing or never started, they close and reopen the PR once (GitHub then runs its checks again) and turn auto-merge back on. Existing gitops repos get the new workflows with `/platform:update`.

## [5.8.3] - 2026-11-05

### Fixed

**The generated-lines exclusion of the gitops secrets scan works on real files (#420, found again in the 2026-11-05 journey).** In a whole YAML document detect-secrets reads `checksum/config: c746…` with the value quoted, so the 5.8.0 pattern, written for the bare line, did not match: enabling observability or promoting to a new environment still failed the scan, and the agent added baseline entries by hand. The pattern now accepts the quoted form. Existing gitops repos keep their baseline (`_skip_if_exists`): copy the `should_exclude_line` entry of `templates/gitops-app/.secrets.baseline.json` into yours.

**Resuming a merged ship never opens a second, empty PR (#452).** A ship run whose dev smoke could not run ended `done` and was archived; a new `/component:ship` of the done spec started at phase `pr` and opened a PR from a branch identical to main. Its squash commit changed nothing, so CI built no image and deploy waited for a dev pin that never came. A new start of a done spec whose code is merged now resumes at deploy with the earlier PR and merge commit, and `ship pr` refuses a pull request that changes nothing on main.

**A system ship merges a repo's PR that started as the spec's draft (found in the 2026-11-05 journey).** In the system flow a repo's spec is published as a draft PR on `feature/<spec>`, and the ship reuses that PR for the code. It stayed a draft, so GitHub refused the merge, and the error blamed merge conflicts. `ship pr` now marks a reused draft ready for review, `land` does so before it merges, and a refused merge of a draft says so.

**Web and Python images take the Debian security updates of their slim base (found in the 2026-11-05 journey).** `node:24-slim` shipped apt 2.6.1 with a fixable HIGH CVE, so the release image scan of a web UI failed, and rebuilding on the same base tag did not help. The runtime stages of the `web-nextjs` and `service-python` templates now run `apt-get update && apt-get upgrade -y` (lists removed afterwards). Existing repos get it with `/platform:update` (the Dockerfile is template-owned).

**No false prod WARNING when staging runs the release commit itself (found in the 2026-11-05 journey).** For a release PR that changes only the release files (CHANGELOG, version file), the prod evidence looked at the commit before it, assuming the release commit had no image of its own. When CI did build it and staging ran exactly that commit, the evidence warned `staging runs cbc36a0, not a550472` although the digests matched and the staging smoke was green. When staging runs the tagged commit, that commit is now the evidence.

## [5.8.2] - 2026-11-05

### Fixed

**The dev smoke tests run again after a deploy (found in the 2026-11-05 journey).** `component ship deploy` reads the image digest dev runs from the pods, but it looked for a container named after the service, while render names every component's container `app`. So every deploy with `--context` reported `image digest unknown`, skipped the smoke tests and escalated, and nothing was promoted to staging. The lookup now reads the `app` container.

## [5.8.1] - 2026-11-05

### Fixed

**An organization-level `GITOPS_TOKEN` counts (found in the 2026-11-05 journey).** `component ship start` refused with `the secret GITOPS_TOKEN is not set` when the token was set once for the whole organization, because only the repo's own secrets were read; `/platform:doctor` warned the same way for `SERVICE_REPOS_READ_TOKEN` and `ALERTS_TOKEN`. They now count the organization secrets that GitHub makes visible to the repo, and `/system:new` and `/component:new` no longer ask you to create a per-repo token that the organization already provides.

## [5.8.0] - 2026-11-05

### Changed

**The console has a new look and is easier to scan (spec 122).** The Inbox, Board and System pages have a new design: an indigo accent,
raised cards, coloured pills for states and decisions, icons in the sidebar, a segmented view switch and a sticky panel header with
`Esc`. All pairs still pass WCAG AA in light and dark. Usability fixes: the Inbox no longer says "Nothing waits for you" before it has
read the decisions; a source that cannot be read is named in words ("The list of open decisions is not available") with a pointer to
`/platform:doctor`; Board cards show the spec title instead of only its slug and are coloured by state (stopped, running, waits for
you) rather than by column; the Board no longer scrolls sideways: a strip shows all eight stages with their counts, and each stage is a row whose cards wrap (an empty stage is one slim line; the Columns view is now called Stages);
costs are rounded to cents; System shows the system as one tree (Components, Libraries, Resources, APIs; a row opens for its repo and relations) and every change starts from its item (+ Add on a group, Remove and Change APIs on a row, Change rules on an environment), with its form opening at the right, filled in and with selection lists for what already exists; the separate Add to the model section is gone (the palette keeps the forms). A background refresh no longer throws away a form that is being filled in. Help: a **?** next to every term (decision kinds, card colours, instance states, promote rule, policy, autonomy level, guardrails, freshness) explains it in place, and **How it works** (`/help`, in the menu) shows the eight stages and every term by topic from the same texts; the Board and System pages have a legend, and the sidebar names the system it shows. The palette asks for the sentence once: its search box is the only text field, Describe a change and Ask quote it, and with an empty box their buttons say what to type first.

**A release waits for the upgrade e2e once, not twice (#400).** `cplat platform release` waited about 37 minutes for the upgrade e2e on the release pull request and then again on its merge commit, although a squash merge of an up-to-date branch has exactly the tree that was tested. The release, and the gate `scripts/release-check.py gate` (also in the release-guard workflow), now take a green upgrade e2e on the head of the merge commit's pull request when that head has the same tree; otherwise they wait for and require the run on the merge commit as before. Splitting the upgrade e2e itself is still open in #400.

### Fixed

**cplat waits out GitHub's rate limit (spec 137, #409).** A `gh` call that GitHub refuses for its rate limit no longer ends the step: cplat prints `GitHub rate limit (<kind>): waiting until HH:MM UTC`, waits until the reset (or backs off up to 10 min when the reset is unknown) and runs the call again, for at most 65 minutes. `cplat spec publish` and `spec review` now show gh's own error, not only `gh exit 1`. The local console stops reading its sources after 10 minutes without a browser request and refreshes at once on the next one, so an open but unwatched console no longer uses up the account's GitHub budget.

**The secrets scan no longer flags `.copier-answers.yml` (#389).** The answers file records where the template came from (`_src_path`). For a render from a local checkout, some paths (for example `/home/ci/Dev/sdlc-foundry-fix389/templates/library-python`) look like a high-entropy secret to detect-secrets, so the repo's `security` check failed, and the template test failed depending on the folder it ran in. Repos created with `/component:new` were rarely affected, because their `_src_path` is rewritten to `gh:ika100/sdlc-foundry/…`. Every template's `secrets-scan` recipe and the Python templates' pre-commit hook now skip the file; it holds template answers only. **Action:** run `/platform:update`.

**The CI failure summary shows the log of a failed job whose run is still in progress (#399).** `gh run view --log-failed` serves
nothing until the whole run is complete, so a check that failed while its sibling jobs still ran (the three parallel e2e parts of
spec 134) was summarised without a log line and called "not a GitHub Actions run". `cplat pr wait` and ship now fetch the failed job's
own log when the run's log is empty, and a check that still has no log says why (`run still in progress`, `gh error: …`, or no log
lines); "not a GitHub Actions run" is left for checks without an Actions run link.

**Resuming an escalated component ship keeps its PR and merge commit (#408).** The finish step of `/component:ship` archives the run's state even when it escalated, so a later `/component:ship <spec>` started a new run at phase `pr` without the PR or merge commit: deploy refused (`the run has no merge commit`) and `ship pr` would have opened a duplicate PR for merged code. `ship start` now resumes the newest archived run of the same spec when that run ended escalated, at the phase where it stopped.

**A component ship's PR no longer conflicts with `main` on its own spec (#410).** `cplat spec land` squash-merges the spec PR, but the local `feature/<spec>` branch kept the original spec commits, so the feature PR conflicted with main's squash commit and needed a merge of `main` and a second CI round (about 4 minutes in the demo). When the ship starts and everything on the branch is already on `origin/main` (and the remote branch was deleted by the merge), it restarts the branch from `origin/main`. A branch with work of its own, or one still on origin, is left as it is.

**A platform bucket adopts the bucket its database created first, so backups to it no longer fail with AccessDenied (#412).** A database that backs up to an in-cluster bucket starts WAL archiving at once, and `barman-cloud` creates the bucket in SeaweedFS when it is missing. If that happened before the operator reconciled the rendered `Bucket`, the object failed with `BucketAlreadyExists`, its access grant was never applied, and every backup ended in `AccessDenied`. The rendered `Bucket` now sets `adoptExisting: true`. Run `/platform:update` in each gitops-app repo with an in-cluster bucket; a bucket stuck in `Failed` is adopted on the next sync.

**A system plan can declare and use any resource, not only postgres (#414).** `plan-check` rejected every resource but postgres (`unknown resource 'backups'`), so a plan with a bucket, cache or broker kept CI red. It now accepts a resource that `system.yaml` declares, and a new one that names its type: `{resource: files, type: bucket}`. `/system:ship` passes that type on as `cplat resource add files --type bucket`. Existing gitops-app repos get the new check with `/platform:update`.

**`/resource:restore` says which actions need `--confirm prod` (#415).** Only `--switch` and `--discard` change prod, so only they need `--confirm prod`; `--to` adds a copy next to the running database, which keeps serving. The command and its `--confirm` help said that prod as a whole needed the confirmation.

**`/system:status` marks a database failing when its scheduled backup stopped running (#416).** A database was failing only when continuous archiving failed or the newest base backup failed; a ScheduledBackup that silently never ran (missing, suspended, operator down) showed `ok` with an ever older last success. Now no completed base backup within one schedule period plus 2 hours (26 h for the default daily schedule; counted from the cluster's creation before the first backup) makes it `failing`, with the reason.

**A backed-up database states its restore point objective in git (#417).** render now sets `postgresql.parameters.archive_timeout: 5min` on every database cluster with a backup, so a committed change reaches the archive within 5 minutes and can be restored. Before, this relied on CloudNativePG's default, which was neither visible in git nor checked. The value is the same, so running databases behave as before; the next render changes their `cluster.yaml`.

**`cluster-up` on an existing cluster prints the real port, not `:default` (#419).** Without `LOCAL_HTTP_PORT`, the port was only resolved when the cluster was created, so a second `devbox run cluster-up` printed every URL as `http://<host>:default/` (Grafana and every exposed component). A reused cluster now reads the host port it was created with from its load balancer. **Action:** run `/platform:update` in each gitops-app repo.

**A gitops-app's secrets scan no longer fails on lines the render writes itself (#420).** A collector's `checksum/config: <16 hex>` annotation and an `S3Credentials`' field names (`accessKeyField: accessKeyId`, `secretKeyField: secretAccessKey`) looked like secrets to detect-secrets, so a new collector config or bucket failed the repo's `security` check and needed a hand-made baseline entry each time. The template's `.secrets.baseline.json` now carries one narrow exclude-lines pattern for exactly these lines; a real value on such a line is still reported. **Action:** new repos get it; an existing gitops-app repo adds it once with `detect-secrets scan --baseline .secrets.baseline.json --exclude-lines '^\s*(checksum/config: [0-9a-f]{16}|accessKeyField: accessKeyId|secretKeyField: secretAccessKey)\s*$'` (the baseline is repo-owned, so `/platform:update` does not replace it).

**A web component's release is no longer blocked by npm's bundled undici (#421).** The `web-nextjs` runtime image kept npm, npx and corepack from the Node base image; npm bundles `undici` 6.28.0 with fixable HIGH/CRITICAL CVEs, so the release image scan refused every web release, while `main` builds only reported them. The newest `node:24-slim` and `node:26-slim` still ship that version, so a base-image bump does not help. The runtime stage now removes npm, npx and corepack (the server runs with plain `node`). **Action:** run `/platform:update` in each web repo.

**A smoke run by hand counts as evidence for prod (#422).** `cplat instance verify <env>` now writes its outcome to the run store (a `verify` record with the environment, the pinned image and the result), and the prod promotion's evidence reads those records next to ship records. A build that reached staging through `/instance:promote` and passed `instance verify staging` no longer shows `WARNING: … no green staging smoke: no staging smoke record`. A run against a `--base-url` you name is not recorded, because that URL may serve another build.

**`platform update --verify` smoke-tests prod at its release tag (#423).** For a prod pin `X.Y.Z` the verify step cloned the branch `X.Y.Z`, which does not exist (`fatal: Remote branch 0.1.0 not found`), so every update of a system with prod ended `NOT VERIFIED`. It now clones the git tag `vX.Y.Z`, the commit the release image was built from.

**`/resource:restore --discard` finishes in an Argo CD cluster, and an unfinished discard can be completed (#424).** The database addon's Argo application never prunes (data is never removed by automation), so after a discard the removed cluster stayed OutOfSync and the command timed out after 10 minutes waiting for Synced, before it deleted the cluster. It now continues once the application has the commit and only that resource waits for pruning, then deletes the cluster itself and waits for its volumes. A discard that stopped half way (its state change merged, the cluster still there) is finished by running `--discard` again: it finds the cluster that `restore-state.yaml` no longer lists and deletes it (in prod with `--confirm prod`).

**Agents know that the platform files `platform` escalations itself (#428).** The closing note of the commands said "Never file anything without their OK", so a coordinating agent reported the platform's own deduplicated escalation issue (spec 088, ADR-033) as a broken rule. The note now says that a `platform` escalation is the one thing the platform files itself. `/component:build` and `/component:fix` keep the short note to stay within their size budgets.

**`/system:status` shows a database's restore window in order, and `/system:set` writes a new key inside its environment (#429).** Right after the first base backup, the window read backwards (`20:37:56Z … 20:30:06Z`), because the newest archived WAL was older than the end of that backup; the newest point is now never before the earliest. And a new key such as `host:` for prod was appended below the comment lines that follow the environment's block, so it looked like part of the next section; it now goes inside the block, before those comments.

## [5.7.0] - 2026-11-03

### Added

**`cplat spec test-diff --approve` records an acceptance-test change the user approved (#324).** A build stopped on every later task for the same change to an acceptance test, even after the user had approved it, because nothing remembered the approval. `cplat spec test-diff <red> --approve <file>... [--task <task>] [--reason '...']` records the file's current content hash for that red commit (in the checkout's git dir) and adds an `approved_test_diffs` entry to the active run record; later runs report the file as `approved by the user` and pass, and any further change to it is flagged again. `/component:build` records the approval when the user gives it (`references/build-test-approval.md`) and never approves on its own. Update the plugins (`/plugin marketplace update`).

**`cplat platform doctor` says why agent worktrees start at main (#319).** Claude Code reads the project's `.claude/settings.json` only from the directory a session starts in, so a session started outside the repo (for example in `~/Dev`) and changed into it later does not apply `worktree.baseRef: head`: the worktree probe of `/component:build` sees main's HEAD and every task runs one after another. Doctor now warns when the current directory is not the repo's root and when `.claude/settings.json` lacks `"worktree": {"baseRef": "head"}`, and the probe step of `/component:build` tells you to start the next session in the repo root. Update the plugins (`/plugin marketplace update`).

**Build PRs show how they were built (#338).** A build PR said what was built and verified, but not where the user decided, which task went back to which agent and why, which deviations the reviewer accepted, or how the run went; a reviewer had to piece that together from commits and `verification.md`. `cplat pr open` now appends a collapsed "How this was built" block to the PR body when the checkout has a build or ship run: how it ran (wall time, parallel or sequential and why, re-plans, CI rounds and reruns, gates, budget used against the limit, agents), user decisions (raised budget limits, stops for a decision, refused test diffs, answered open questions), hand-backs and fix rounds, and the deviations `verification.md` accepts. cplat generates it from the run's local records, so it works without a run store; values are redacted and nothing of the prompts or diffs is included. `cplat platform runs report --pr <run-id>` prints the same block, and `cplat platform runs agent execution parallel|sequential --reason <why>` records the sequential fallback. User-approved test changes show as "not recorded (#324)" until #324 records them (spec 133, ADR-079). Update the plugins (`/plugin marketplace update`).

**Platform changelog entries are fragments, so parallel PRs no longer conflict in the changelog (#321).** Every platform PR added its entry at the top of `[Unreleased]` in `docs/CHANGELOG.md`, so parallel PRs conflicted there one after another and each needed a rebase and another CI round. A change now adds one file `docs/changelog.d/<id>-<slug>.<added|changed|fixed>.md`; `cplat platform release` assembles the fragments with any text still under `[Unreleased]` into the new version section (Added, Changed, Fixed) and deletes them in the release commit. `scripts/release-check.py rows` and the release preflight count fragments as unreleased content and reject a misnamed or empty one. The old changelog acceptance tests now find their release by its version heading instead of the first section that mentions their spec, and plugin version tests check `>=`, so a later entry or bump no longer breaks them. Contributors to this repo: write a fragment instead of editing `docs/CHANGELOG.md` (format in `docs/changelog.d/README.md`); text written under `[Unreleased]` keeps working. Spec [132](specs/132-changelog-fragments-that-the-release/spec.md), [ADR-078](adr/078-platform-changelog-entries-are-fragments-the-release-assembles.md).

### Changed

**A pull request runs only the e2e it needs, and the cluster e2e runs in three parallel parts (#281).** The cluster e2e took a median 41 minutes and the upgrade e2e 36 (10 runs each), and most pull requests ran both: the cluster e2e started on any change under `scripts/cplat/**` or `templates/gitops-app/**`, and the upgrade e2e compared against the last release tag, so after one versions change every later pull request ran it. Now a `decide` job runs `scripts/e2e-scope.py`, which starts the cluster e2e only for the gitops-app and cluster-gitops templates (not their copied workflow files or Markdown), the templates' Dockerfiles, the e2e files, `shapes.yml`, the `scripts/cplat` modules the e2e scripts call or import (closed over every import, read from the code), and the release pull request. On a pull request the scenario runs as three parallel jobs (`E2E_PART` `core`, `scaling`, `backups`, about 25 minutes); the nightly run keeps one job with every step in order. The upgrade e2e decides on the pull request's own diff; push to main and the release gate are unchanged (spec 134, ADR-080).

**In the platform repo itself, `cplat` runs the checkout (#320).** The launcher ran the installed release there, so a cplat fix merged to `main` (for example to `pr wait`) did not apply to the work that followed until the next release was installed, and a new command such as `platform release` needed `CPLAT_PLATFORM=$PWD`. When the current directory is inside a git checkout that declares `shape: platform` in `.platform-settings.yml`, the launcher now runs that checkout's `scripts/cplat`; `CPLAT_PLATFORM` and `CPLAT_REF` still win, and `cplat platform doctor` shows `platform scripts: checkout: <path>`. Other repos are unchanged. Update the plugins (`/plugin marketplace update`).

**CONTRIBUTING.md has rules for AI-assisted PRs, security paths, issue claims and fork CI (#326).** AI-assisted PRs are welcome with the local test output in the description; the redaction, secret handling and permissions are changed by maintainers only; an issue claim expires after 7 days without a draft PR; and CI of a fork PR is approved only after a maintainer has read the diff.

**The e2e probes share one probe-pod helper, and a lint keeps `$$` out of pod commands (#323).** `tests/e2e/run.sh` and `tests/e2e/upgrade.sh` each built their probe pods with their own copy of the code, and the copies drifted: some copied only Secret-referenced variables, and only the upgrade e2e resolved prefixed names such as `FILES_S3_*`. Both now use `probe_run` from `tests/e2e/lib/probe.sh`, which copies Secret references and plain values, resolves a prefix (`-p FILES_`) and runs the script in a plain Pod; what the e2e checks is unchanged. `scripts/check-e2e-probes.py` (in `devbox run quality`, `ci-local` and CI) rejects a literal `$$` in a string the e2e scripts could send as a pod command, since Kubernetes turns it into `$` there. The upgrade e2e prints `skipped: <step> (previous release has no <type>)` for every step it leaves out because the previous release lacks a resource type, and lists them again at the end.

**`cplat platform release` runs the test suite before it opens the release PR (#334).** It checked only `release-check rows` and `devbox run validate` after moving `[Unreleased]` under the new version heading, so tests that read the changelog failed first in the release PR's CI (5.5.0, #331) and cost a CI round. It now also runs `devbox run test-fast` on the moved changelog; on failure it prints the output and stops with nothing committed or pushed, like the other two checks.

**Runs that finish on their own.** Unattended ships rarely finished: 16 of 52 were done, and about half of the spend went to runs that ended escalated or failed (spec 131, [ADR-075](adr/075-an-unattended-ship-runs-one-session-per-unit-saved-at-checkpoints.md), [ADR-076](adr/076-an-unattended-run-gets-its-permissions-per-session-from-a-checked-run-allowlist.md), [ADR-077](adr/077-budgets-scale-with-the-plan-and-verification-gets-one-grace.md)). `cplat headless` now runs a ship or build as one short session per unit (`plan`, `red-tests`, one per task, `verification`, `land`), each stopping at a checkpoint commit; the Stop hook reaches unit sessions through `CPLAT_UNIT`, and two sessions without a commit on a unit escalate. A preflight before the first session checks the repo allowlist, the settings rules, the git identity, `gh` login and push access, and fails with `preflight failed: <category>: <detail>` (`no-repo-allowlist`, `blocked-by-settings`, `git-identity`, `gh-auth`, `no-push-access`) instead of stopping at the first refused command; the sessions get a run allowlist for the feature branch, `commit -s`, push without force and `gh pr create`. Default budgets scale with the plan: cost `max(15, 10 + 1.5·T + 0.5·C)`, minutes `max(180, 60 + 15·T + 5·C)`, invocations `max(60, 20 + 5·T + C)`, so spec 128 (8 tasks, 14 criteria) gets $29, 250 minutes and 74 invocations; verification gets one grace of 20 % when only it is left. A subagent's cost is no longer missing from the ledger. `cplat platform runs report` gains an "Unattended ships" section with the four targets. **Action: none**, runs in flight resume by themselves. Not breaking.

**Plugins:** `component` 1.6.0, `shared` 1.2.0, `system` 1.6.1.

### Fixed

**`cplat pr wait` no longer reads a GitHub API error as "no CI checks" (#356).** While GitHub's rate limit refused `gh pr checks`, the wait ended with `no CI checks were reported after 300s` and a hint about runners, although the PR had 36 green checks. A `gh` failure (rate limit, outage, auth) is now named as such and retried with a growing pause (up to 5 min); the time it lasts does not count towards the no-checks grace period, and a wait that times out on it reports `gh`'s own error. `cplat platform release` keeps polling through it.

**`cplat platform release` proposes a patch when `[Unreleased]` holds only fixes (#346).** It proposed only a major or a minor, so a release of three bug fixes was offered as 5.6.0. It now proposes `X.Y.Z+1` when `[Unreleased]` has a `### Fixed` section and nothing else; any other entry still makes a minor, a change that needs a major still makes a major, and `--version` still overrides.

**cplat shows its progress when its output goes to a file or a pipe (#335).** Python buffers output that does not go to a terminal, so `cplat platform release`, `cplat pr wait` and `cplat spec land` run in the background (as `/platform:release` does) wrote nothing until they exited, sometimes 40 minutes later. The launcher sets `PYTHONUNBUFFERED=1` and cplat writes each line as it is printed. Update the plugins (`/plugin marketplace update`).

**The console never treats a folder with another origin as a system's clone (#344).** `POST /api/open-system` passed its `repo` on without the `owner/name` check the actions use; it now answers 400 for anything else. When no candidate had the expected GitHub origin, the switcher, "Open" and "Open in Claude Code" still used a same-named folder; such a folder is now reported as no local clone. A clone in the configured workspace keeps its exception for forks.

**`cplat pr wait` no longer reports RED for the run a label cancelled (#322).** `gh pr create --label no-spec` (what `cplat pr open --no-spec` runs) fires `opened` and `labeled`, and the `ci` concurrency group cancels the first run. When the wait looked before `gh run list` showed the second run, the cancelled checks counted as red. A cancelled check now waits up to 90 s for the run that superseded it; once that run is listed, the cancelled one is ignored as before (#244). A run that nothing replaces is still red after those 90 s.

**Specs planned in parallel no longer pick the same ADR number (#337).** The architect numbered a new ADR from the highest file on its branch, so two specs planned while the first one's PR was open both wrote ADR-073, and `cplat spec check` passed. `/component:plan` now gets the number from the new `cplat spec adr-next`, which skips the numbers every pushed branch and open PR uses, and `cplat spec check` fails when two files share a number or when an ADR the branch adds has a number another pushed branch already uses. Update the plugins (`/plugin marketplace update`).

**The notifier no longer posts old escalations as a batch, and identical escalations collapse (#355).** An escalation is a needs item of every escalated run of the last 30 days, and the notifier signed it by its run id. When the notifier started with no state for the system (the first `/platform:ui` after an update, or a new state file), it sent every one of them at once: 19 GitHub issues for specs merged five days before, each with its own signature although seven said the same thing. An escalation is now signed by repo, spec, stage and its message with run ids, times, counts, shas and durations normalised; before one is sent for the first time, it is dropped when it is older than 72 hours, when a run of its spec finished after it, or when the spec is `done` or `superseded` in its repo, and when another escalation with the same signature is open or sent in the same pass. An open `notify` issue with the same signature is reused instead of filing a new one. The notifier reports on stderr how many it dropped and why.

**Release notes keep working links, and a duplicated changelog entry fails the PR (#336).** The GitHub release took the `## [X.Y.Z]` section as is, so links relative to `docs/` (`specs/…`, `adr/…`, `../README.md`) resolved against `/releases/tag/` and returned 404; the release notes now point them at `https://github.com/<owner>/<repo>/blob/vX.Y.Z/docs/…`. The 5.5.0 notes also repeated an entry left over from a merge conflict: `release-check.py rows`, which runs on every PR, now fails when a changelog section repeats a paragraph and names the section and the entry.

**`cplat platform release` reruns an upgrade e2e that a newer push cancelled (#380).** On `main` only one upgrade e2e run waits behind the running one, so a merge right after the release commit cancelled the release commit's waiting run, and the release stopped with `red`. A cancelled run is now rerun once and waited for. Cancelled a second time, the release stops, says the run was cancelled and gives the rerun command.

## [5.6.1] - 2026-11-03

### Fixed

**A build no longer stops because `lint-fix` rewrote the acceptance tests (#367).** The tester committed the acceptance tests without running `lint-fix`, so the first `lint-fix` in Phase 2 applied ruff's autofixes to them (for example `timezone.utc` → `UTC`), `cplat spec test-diff` saw a changed statement and the build escalated. The tester agents of every shape now run `cplat quiet lint-fix` before they commit, and `/component:build` runs it once more before it records the RED commit, committing any change to the tests as `test(<slug>): lint-fix acceptance tests for <id>`. Update the plugins (`/plugin marketplace update`).
**Ship's dev smoke no longer gives up on one failed read of the gitops-app, and says why when it does (#369).** `cplat component ship deploy` listed the gitops-app's `applications/` with `gh api` and treated any failure as an unreadable repo. The smoke tests and the promotion to staging were skipped with "could not read the gitops-app", even though the component was exposed and answering. The error text was dropped, so the cause could not be found afterwards. The listing is now retried once after 5 s, and when it still fails, the reason carries `gh`'s own error, for example `HTTP 401: Bad credentials`.
**Pin PRs merge by themselves on public gitops repos (#368).** On a public repo, `/system:new` protects `main`, so `pin-dev` and `pin-staging` fall back to auto-merge, which waits for the PR's own checks. GitHub holds the runs of a PR that `github-actions[bot]` opened until someone approves them, so dev never updated without a click. In that fallback, the workflows now approve the held runs themselves, but only on public repos, and only the `pull_request` runs of their own pin branch at the commit they pushed. If GitHub refuses, the job says where to approve. **Action:** run `/platform:update` in public gitops repos.

**`cplat platform doctor` warns when the run store's retro workflow is out of date.** `cplat platform runs init` installs `.github/workflows/cplat-retro.yml` in the store once and never changes it, so a store set up before 5.0 still called `cplat retro`, which 5.0 removed, and the 2026-11-02 retro failed. Doctor now compares the file with this platform version's asset and says how to fix it. **Action:** if doctor warns, replace that file in the store with `scripts/cplat/assets/workflows/cplat-retro.yml`.

**The weekly retro posts again when a spec id is a bare number.** `cplat platform retro post` checked the public issue for private names by substring match, so a spec recorded as `112` or `130` matched inside run ids (`20261027T112130Z-…`) and the retro of 2026-W44 was refused. The check now matches whole names, the same way the redaction replaces them. A spec id that is only a number is no longer treated as a private name, so `see #130` stays readable. A refused post prints the names it found to the job log, which is in the private store.

**Reading the run store no longer times out on a busy fortnight.** The store was read with one GraphQL query per 40 days, which returns the text of every record. With up to 83 records a day, the two weeks the retro reads took longer than the 10 s a single call may take on the runner, and the retro of 2026-W44 failed at its first run. The store is now read 3 days per query, and a query that times out is retried once.

**`cplat pr wait` no longer reports false errors (#370, #371).** One empty answer from `gh pr checks` during a long CI run ended the wait with `no CI checks were reported after 300s`, although checks had been reported before. It now keeps waiting; only a PR that never reported a check stops after the grace period. With `--merge` in a git worktree, `gh pr merge` merged on GitHub and then failed to check out `main` locally, and cplat said `merging failed` and exited 1. cplat now asks GitHub whether the PR is merged; if it is, it reports the merge and names the local error.

### Changed

**The gitops template's CLAUDE.md says who creates `generate:` secrets.** It still named External Secrets Operator; since 5.5.0 a credentials Job (an Argo CD PreSync hook) creates them once (ADR-072). The text reaches gitops repos with `/platform:update`.

## [5.6.0] - 2026-11-01

### Fixed

**The console finds component clones beside the gitops clone.** Console actions prefer a configured workspace, then a sibling of the active gitops clone, and finally `~/src`. Configured-workspace clones keep the `.claude/settings.json` check; sibling and fallback clones must also have the expected GitHub origin. The active gitops clone is passed through actions, panels, the board, run handoff and the system switcher. (#272)

**The gitops `upgrade-check` no longer crashes on a system with an external kustomize component (#340).** It loaded the base from a copy of `system.yaml` alone, so the component's kustomize package was missing there and building the error message raised a `ValueError`: every pull request of such a system had a red `upgrade-check`. The base is now the app directory at the base ref, external packages included, and the message works for paths outside the repo. Run `/platform:update` in an affected gitops repo.

**The gitops secrets scan no longer flags the credentials Job's script (#341).** detect-secrets reported the `create.py` embedded in every rendered `credentials-configmap.yaml` (a cache, broker, bucket or generated component secret) as a secret, so the repo's `security` check turned red. It was a false positive: no credential value is rendered. The renderer now writes `create.py` as a YAML literal block whose header line carries `# pragma: allowlist secret`; `plan.json` and every other value are still scanned. The script itself is unchanged, so the Job names stay the same. A baseline entry added as a workaround must be removed with the update (`devbox run secrets-baseline`): once the finding is gone, detect-secrets rewrites the stale entry and fails the `security` check.

## [5.5.0] - 2026-10-31

**A gate that checked nothing fails.** CI, `/component:build` and `/component:ship` read a green gate as "verified", but a test runner that ran 0 tests, kubeconform over an empty build, a render check that compared no files or a secrets scan over an empty file list passed (#285, [spec 130](specs/130-quality-gates-fail-when-they-checked/spec.md), [ADR-074](adr/074-a-gate-that-checked-nothing-fails.md)). **Behaviour change:** every covered gate (`test`, `test-fast`, `validate`, `render-check`, `secrets-scan`) in every template now counts what the tool reported and fails on 0 with `<gate>: checked nothing: <0 tests ran | 0 resources | 0 files compared | 0 files to scan> - <how to fix>`. A repo with 0 tests, only skipped tests, an empty build or no files to scan turns red after `/platform:update`; the fix is to add at least one test or make the build non-empty. There is no opt-out. Also: gitops-app `validate` now stops at its first failing step, Go tests run with `-v` (the count comes from the result lines), and a `package.json` test script with its own `--reporter` makes the web gate fail. Nothing breaks the CLI or the plugins: the release is a minor.

**`/platform:release`.** The platform was released by hand along CONTRIBUTING.md, Releases: ten steps, two of them irreversible (#296). `/platform:release [--version X.Y.Z] [--dry-run]` (`cplat platform release`) now does it: it checks the tree and the versions, moves `[Unreleased]` under the new heading, opens the release PR, waits for its CI, merges, tags and publishes the GitHub release. It stops twice for your yes (`CONFIRM: merge`, `CONFIRM: tag`, continued with `--confirm merge|tag`) and keeps no state file: it reads its progress from git and GitHub, so running it again resumes. `/component:release` still refuses in this repo and now names the new command.

**Plugins:** `platform` 1.4.0, `component` 1.5.3.

**`cplat feedback` keeps the details readable.** The details file went into the issue inside one plain code fence, so a fence in the details closed it early and broke the rest of the issue; and a secret-like key whose value said it was unset (`# secretStore: (unset)`) had that value redacted, or, with no value at all, the first word of the next line (#262). The fence is now longer than any backtick run in the details; `unset`, `(unset)`, `null`, `none`, `n/a`, `~` and an empty string stay readable; only a value on the same line is redacted. Every real value under a secret-like key is still redacted.

**`/platform:update` re-renders a cluster repo.** The update re-applied the cluster template but left `cluster/` (the render's output) as it was, so a renderer change made the review branch fail its own `render-check` (#264). For a cluster repo the update now runs the updated `scripts/render.py` and commits what changed in `cluster/` with the update; the report names the count. A cluster.yaml the new render rejects stops the update with the render's message. System repos are re-rendered by the update since 5.4.0.

**Deploy confirms an external Helm component.** `/component:ship` escalated in phase deploy for a component with an `external: {helm: …}` entry: Argo CD reports no `summary.images` for its app, so the deploy check saw "runs nothing" although the Deployment ran the merged build (#251). When an app reports no images, the check now reads the pod templates of the workloads it manages, through the managed `<svc>-<env>-chart` Application one level down, and smoke and promotion continue as for any other component.

**`/system:set --operators owner|install`.** Handing a system's operators to a cluster repo (`environments.<env>.operators: owner`, what a cluster's check asks for) meant editing system.yaml by hand (#264). `/system:set --env <env> --operators owner` sets the key and renders; `--operators install` removes it, so the system installs its operators again.

**Plugins:** `system` 1.6.0.

**`/cluster:new` takes the cluster's properties.** `cplat cluster new` wrote cluster.yaml with every default, so setting the API server, the operators or the secret store took a second edit, render and PR (#259). It now takes `--server <url>`, `--operators <a,b>` and `--secret-store <name>`, checks them as the cluster render does (an unknown or repeated operator, a server that is not an http(s) URL, a store without `external-secrets`) before anything is created, writes them into cluster.yaml, and with operators renders `cluster/operators/` before the first commit. Without the flags nothing changes.

**Operator applications stay Synced.** `operator-kyverno` stayed OutOfSync / Healthy forever: the chart renders empty `annotations: {}` / `labels: {}` on its CRDs, the API server drops them, and Argo CD's default client-side diff kept reporting the difference (#261). Every operator Application (system repos' `operators/` and cluster repos' `cluster/operators/`) now carries `argocd.argoproj.io/compare-options: ServerSideDiff=true`, so Argo CD compares against what the server applied. **Action:** run `/platform:update` in system and cluster repos; the render adds the annotation.

**`cluster add` checks the system before it opens a PR.** `cplat cluster add` (and its `--dry-run`) opened a PR for a system that the cluster repo's own check rejects right away, for example one whose environments would install operators themselves (#263). It now runs the cluster repo's `scripts/check.py` with the system added and puts cluster.yaml back; when the check names a problem of that system (`set environments.<env>.operators: owner in <repo>`, an operator cluster.yaml does not list), it stops with those lines and changes nothing. Problems of other registered systems do not stop it.

**Plugins:** `cluster` 1.1.0.

**An amended spec with a plan can be approved again.** Amending a planned spec changes its criteria, so its plan no longer covered them; `cplat spec approve` refused because of the plan, and `/component:plan` only plans an approved spec, so the amend flow could not finish (#208). Approval now checks the spec on its own and moves a plan written for other criteria aside to `plan.v<k>.md` (it says so and names `/component:plan <NNN>` as the next step); `cplat spec check` no longer checks the old plan of an amended draft. `/component:spec approve` commits the set-aside plan with the spec.

**Plugins:** `component` 1.5.2.

**`cplat pr wait` ignores a replaced run while the newer one is queued.** A second CI run on the same commit (a label on `gh pr create`, a PR body edit) cancels the first; its cancelled jobs and failed `ci-success` made the wait red although the newer run was only queued and later passed (#244, #282). The wait now also reads the head commit's workflow runs, queued ones included, and counts only the newest run of each workflow.

### Fixed

**A generated password no longer drifts from the running server (#316).** A cache or broker could answer `WRONGPASS` (cache) or an authorization error (broker) until the server restarted, because the password in its Secret was no longer the one the server had started with; a forced refresh also rewrote bucket keys and `generate:` values of components. This hit in-cluster caches and brokers (since 5.4.0), in-cluster buckets and the generated secrets of components (since they were introduced). Each credential is now written once: a credentials Job per owner creates each Secret if it is absent and keeps an existing one, and a server that refuses its Secret's password restarts once ([spec 128](specs/128-generated-passwords-match-the-running/spec.md), [ADR-072](adr/072-a-generated-credential-is-written-once-by-a-create-only-job.md)). An existing system has nothing to do: `/platform:update` and the next sync keep every existing password and key, and the change list says so per resource type.

**Versions** (`cplat platform versions --diff v5.4.0 --changelog`):

- `credentials-job` 3.13.18-alpine3.24 (new)

## [5.4.0] — 2026-10-28

**Every requirement traces to its evidence.** Spec 109 ([spec 109](specs/109-every-requirement-traces-to-its-evidence/spec.md)). Not breaking; no plugin changes. `cplat spec trace <id> --chain [--json]` is a new read-only view that follows each criterion through the tracked issue, spec, tests, reviewer verdict, merged PR, release and the tags pinned in dev, staging and prod, each link `ok`, `missing`, `stale`, `unknown` or `n/a`. Without `--chain`, `trace` is unchanged. It never writes, exits 0 whatever the states, and offline makes at most one 10 s `gh` attempt and marks what it could not read `unknown`. `cplat spec ci` now prints a warning (no change to the exit code) for each test that names a withdrawn or unknown criterion.

**Fix rounds get a compact failure summary, not a raw log tail.** Spec 108 ([spec 108](specs/108-agents-get-a-compact-failure-summary-not/spec.md)), [ADR-071](adr/071-a-failing-check-reaches-an-agent-as-a-rule-made-summary.md) (a failing check reaches an agent as a summary made by fixed rules, the full log stays on disk). Not breaking. A new package `scripts/cplat/failsum` summarises a failed check with one parser per template tool format (pytest, ruff, mypy, surefire, javac, go test, vitest, eslint, tsc, kustomize, kubeconform, docker build and more; anything else is `format: unknown` with the last 40 lines): own-code paths, repeated entries counted once, at most 20 entries and 80 lines, secrets redacted. `cplat quiet`, `cplat validate run`, the pre-push `devbox run ci` and the red CI checks of `cplat component ship land` and `cplat pr wait` print it, with the full log kept on disk next to a `<log>.summary.json` sidecar; spec 102's no-progress signature and recovery snapshot use the summary. Agent and brief instructions say to open the full log only when the summary is not enough. `failure_summary: off` in `.platform-settings.yml` or `cplat quiet --raw` restores the earlier output. A new benchmark workflow `fix-rounds` compares a build with summaries on and off.

**Plugins:** `component` 1.5.0, `shared` 1.1.0, `svc` 4.0.1, `svc-go` 0.4.1, `svc-java` 0.4.1, `web` 0.4.1.

**The cache URL names its user, and CI pins its test tools.** Spec 127 ([spec 127](specs/127-the-cache-url-names-its-user-and-ci-pins/spec.md)). Not breaking. The `url` of an in-cluster cache is now `redis://default:<password>@<host>:6379/0`, so `valkey-cli -u` and client libraries take `REDIS_URL` as it is. A cache Secret that exists keeps its old `redis://:<password>@...` url (it is written once and authenticates as the same user `default`); new caches and new environments get the new form. `/platform:update` adds a `url` row per cache and environment to its change list. The platform's own test tools (pytest, pytest-xdist, pyyaml, ruamel.yaml) are pinned in `requirements-test.txt`, compiled from `requirements-test.in`; CI, `scripts/ci-local.sh` and `devbox run test-fast` install only from it, `scripts/check-pins.py` fails on a suite command that installs them otherwise, and a monthly grouped Dependabot `pip` entry moves them.

**Unattended runs stop wasting turns and CI rounds.** Spec 126 ([spec 126](specs/126-unattended-runs-stop-wasting-turns-and/spec.md)), [ADR-070](adr/070-the-stop-hook-holds-only-the-owning-session-until-it-stops-progressing.md) (the Stop hook holds only the owning session until it stops progressing). Not breaking. The Stop hook now holds only the session that started or resumed the run (the owner); other sessions are never held, and a run without an owner holds nobody and says so. The 8-stop limit is gone: two owner stops without a new commit or phase change escalate as `no progress`, with the last message as an excerpt and a cause chosen by a fixed rule (a matching escalation rule, else `code` on red evidence, else `decision`), so `environment` appears only with a matched rule. `cplat component ship pr` and `cplat pr open` check the title and, in the platform repo, the spec rule before `devbox run ci` and any push; `--no-spec` adds the `no-spec` label (platform repo only). `devbox run ci` in the platform repo runs the `pr-title` and `spec-required` checks locally through the same code as the CI jobs, and titles the platform builds are shortened to fit 72 characters and bytes. Action: resume runs that were open before the update once with `/component:ship <NNN>` (or `/system:ship`), so they get an owner.

**Plugins:** `component` 1.4.0, `system` 1.5.1.

**The cluster-gitops `validate` gate checks the built manifests.** `devbox run validate` (and `quality`, `test`, `lint` and the CI job `quality`) wrote the kustomize build to an extension-less temp file, which kubeconform skips, so the gate reported `0 resource found` and passed without checking anything (#260). The build now goes to a `.yaml` file (#266), and the recipe fails when kubeconform checks 0 resources. **Action:** run `/platform:update` in each cluster repo; a repo with invalid manifests turns red.

**Resources and environment properties upgrade safely.** Spec 121 ([spec 121](specs/121-resources-and-environment-properties/spec.md)), [ADR-068](adr/068-resource-and-operator-upgrades-roll-through-environments-in-verified-steps.md) (resource and operator upgrades roll through the environments in verified steps) and [ADR-069](adr/069-one-versions-table-pins-everything-and-every-release-proves-the-upgrade.md) (one versions table pins everything, and every release proves the upgrade). Not breaking: a `system.yaml` without the new keys renders as before, except that engine image references gain exact tags and digests (CloudNativePG publishes no plain tags for PostgreSQL, so they move to immutable build tags). Every image and chart the platform writes or installs is a row of one versions table (`cplat platform versions [--diff <ref>] [--changelog]`). `/resource:upgrade <name> --to <major> [--env <env>]` moves one environment per pull request, needs a backup from the last 60 minutes for a database, waits for health and runs the smoke tests; staging follows dev, prod is by hand. `/platform:update` keeps staging and prod on their held pins and prints the versions that change per environment, and `cplat platform update --verify` checks the operators once per cluster. The gitops repo answers `property_operators: owner | install` (existing repos keep `owner`; new ones get `install`, which renders External Secrets, Kyverno and LGTM). `/platform:doctor --context [ENV=]CTX` lists each operator as `ok`, `missing`, `older` or `newer` with its CRD versions, and `/system:status` gets a Resource versions section. A new end-to-end upgrade test and a release gate (`scripts/release-check.py`) prove every release upgrades from the previous one.

**Plugins:** `resource` 1.6.1 (`/resource:upgrade`; the cache url names `default`), `platform` 1.3.0 (`doctor --context`, `update --verify`), `system` 1.5.0 (status).

**Versions** (`cplat platform versions --diff v5.3.0 --changelog`):

- `postgres 15` 15.19 (digest none) → 15.19 (digest f617efc0)
- `postgres 16` 16.15 (digest none) → 16.15 (digest 1ec419e9)
- `postgres 17` 17.11 (digest none) → 17.11 (digest ed6923f9)
- `postgres 18` 18.6 (digest none) → 18.6 (digest 39add80f)
- `valkey 8` 8.1.11 (new)
- `valkey 9` 9.1.3 (new)
- `nats 2.14` 2.14.9 (new)
- `nats 2.15` 2.15.2 (new)
- `nats` 2.15.1 (new)
- `seaweedfs` 4.51 (digest none) → 4.51 (digest f7a49e3f)
- `opentelemetry-collector` 0.162.0 (digest none) → 0.162.0 (digest 39923a8e)
- `lgtm` 0.35.0 (new)
- `velero-plugin-for-aws` v1.14.4 (digest none) → v1.14.4 (digest c85a7fa8)
- `argo-cd` v3.4.12 (new)
- `k3s` v1.32.5-k3s1 (new)
- `gateway-api` v1.2.1 (new)
- `operator nack` 0.35.0 (new)
- `operator keda` 2.19.0 (new)
- `operator metrics-server` 3.14.0 (new)

**Action:** run `/platform:update` in each repo. Optionally answer `property_operators: install` after removing a hand-installed External Secrets, Kyverno or LGTM.

**Instances scale on load and queue depth.** Spec 120 ([spec 120](specs/120-instances-scale-on-load-and-queue-depth/spec.md)), [ADR-066](adr/066-instances-scale-with-an-hpa-or-keda-installed-per-cluster.md) (instances scale with an HPA or KEDA, installed per cluster) and [ADR-067](adr/067-argo-cd-leaves-autoscaled-replica-counts-alone.md) (Argo CD leaves autoscaled replica counts alone). Not breaking: a `system.yaml` without `scale` renders byte-identically. `scale: {min, max, on}` on a service or website component, or on one of its instances, follows one of four triggers: `cpu`, `memory`, a cache or a broker queue depth (`lag`). Only queue triggers may scale to zero; `scale` and `replicas` exclude each other. Argo CD ignores the replica count of a scaled workload through a `RespectIgnoreDifferences` rule. KEDA 2.19.0 and metrics-server 3.14.0 are installed as operators; the gitops repo answers `resource_metrics: provided | install` (default `provided`). The two "allowed:" key lists gain `scale`, and the e2e job limit is 90 minutes. `/component:set --replicas` refuses a scaled instance, `/system:status` shows `replicas <n> (<min>–<max>)`, and `/platform:doctor` lists the KEDA and metrics rows.

**Plugins:** `component` 1.3.0, `system` 1.4.0, `platform` 1.2.0.

**A message broker resource behind events APIs.** Spec 119 ([spec 119](specs/119-a-message-broker-resource-behind-events/spec.md)), [ADR-065](adr/065-a-broker-is-nats-jetstream-with-declared-streams-and-per-component-users.md) (a broker is NATS with JetStream). Not breaking: a `system.yaml` without a broker renders as before. `type: broker` declares NATS with JetStream (`version`, `replicas`, `storage`, or `external`); an events API is bound with `apis.<api>.broker`, and its provider and consumers get `NATS_URL`, `NATS_USER` and `NATS_PASSWORD` from their own Secret, plus `NATS_INBOX_PREFIX` and `EVENTS_<API>_*` as literal values. NACK is installed as an operator to create streams and consumers. An unbound events API only gets a note. Pins: `nats` chart 2.15.1, `nats:2.14.9-alpine`, `nats:2.15.2-alpine`, `nack` chart 0.35.0 with controller 0.24.0.

**Plugins:** `resource` 1.5.0 (`/resource:add <name> --type broker`), `api` 1.1.0 (`/api:list` shows the broker of an events API).

**A cache resource, compatible with Redis.** Spec 118 ([spec 118](specs/118-a-cache-resource-compatible-with-redis/spec.md)), [ADR-064](adr/064-a-cache-is-a-platform-rendered-valkey-statefulset.md) (a cache is a platform-rendered Valkey StatefulSet). Not breaking: a `system.yaml` without a cache renders as before. `type: cache` declares a Redis-compatible cache (Valkey 8 or 9, `memory`, `maxmemoryPolicy`, optional `persistence` with `storage`, or `external`); a component that uses it gets `REDIS_URL`, `REDIS_HOST`, `REDIS_PORT` and `REDIS_PASSWORD`. No operator is installed, and cache data is not backed up. Pins: `valkey/valkey:8.1.11`, `valkey/valkey:9.1.3`.

**Plugins:** `resource` 1.4.0 (`/resource:add <name> --type cache`).

## [5.3.0] — 2026-10-27

**Autonomy is declared per environment and supervised in the console.** Spec 124, [ADR-063](adr/063-autonomy-in-system-yaml-and-the-engine-contract.md), [guide](autonomy.md). Optional and off by default: a system without the new keys renders as before and every environment stays at `observe`. `environments.<env>.autonomy` (`level`, `engine`, `autoMerge`, `riskGate`, `budget`, `window`, `undoWindow`; prod at most `act`), a top-level `autonomy: {paused: true}` and `components.<c>.instances.<env>.autonomy: {max}` are validated by `render.py`, which writes `applications/<system>/autonomy.json` for an engine to read. `/system:autonomy show|set|pause|resume|undo|approve` (`cplat system autonomy`) changes it: lowering and pausing act at once by a signal to the engine and are recorded by a pull request, a higher level waits for the merge. The console gets **System > Autonomy**, a **review** decision in the Inbox for a fix an engine will not merge itself, engine badges and signal facts on the Board, and the notification events `review`, `signal` and `done-on-its-own`. `cplat model show --json` and `cplat needs --json` carry new keys.

**Exception to "dev follows main".** `/instance:promote <component> --to dev --version <tag>` is now allowed when `<tag>` is a version dev pinned before (git history decides); it is the rollback and the undo for dev. Any other `--to dev` still fails.

**Plugins:** `system` 1.3.0 (`/system:autonomy`), `instance` 1.1.0 (dev rollback in `/instance:promote`).

**Action.** Only if you want autonomy: run `/platform:update` in each gitops-app repo that will declare it; create an engine token per engine and put it in `CPLAT_ENGINE_TOKEN` or the keychain (service `sdlc-foundry`, account `engine:<host>`) on every machine that runs `/system:autonomy`, and give the engine the same token; give the engine's GitHub identity write access to the private run store repo (`CPLAT_RUNS_REPO`) plus issues and pull requests in the system's repos. The engine itself is built in its own repository against the contract in the spec.

**`cplat pr wait` and `ship land` wait for a queued workflow run.** GitHub reports no checks for a run that is still queued, so a PR whose CI waited for a runner showed only CodeQL, and the wait called it green and tried to merge (the merge was refused). The wait now also asks for the head commit's workflow runs and stays pending while one has not completed; a run that never starts ends in the usual timeout, unmerged.

**Fixes to the platform's own checks.** Release and docs-only PRs now run the cplat tests too: the tests read the changelog, specs and guides, and release 5.2.0 left `main` red because they were skipped. `uv run scripts/pin-actions.py`, which the pin check names as the fix, now moves the templates' pins to the platform's own: Dependabot reads only `/.github/workflows`, so its Actions PRs bump the platform's pins alone. `cplat spec test-diff` no longer reports a test file that a building spec's plan task creates after the red commit. The platform repo sets `worktree.baseRef: "head"`, so its build tasks can run in parallel worktrees.

## [5.2.0] — 2026-10-27

**Databases and environments are backed up and restorable.** Spec 117 ([spec 117](specs/117-databases-and-environments-are-backed-up/spec.md)), [ADR-061](adr/061-database-backups-with-the-barman-cloud-plugin-and-restore-by-generation.md) (database backups with the Barman Cloud plugin, restore by generation) and [ADR-062](adr/062-environment-backups-with-velero.md) (environment backups with Velero). Not breaking: a `system.yaml` without `backup` renders as before. `backup` on a database instance gives scheduled base backups and continuous archiving with point-in-time restore; `backup` on an environment gives Velero backups of its namespaces and volumes. `/system:status` shows a Backups section, `cplat doctor` warns about an unbacked-up prod, and a failing backup older than an hour files an alert issue. Pins: plugin-barman-cloud 0.8.1, cert-manager v1.21.3, velero 12.2.1, velero-plugin-for-aws v1.14.4.

**Plugins:** `resource` 1.3.0 (`/resource:backup <db> --env <env>`, `/resource:restore <db> --env <env> (--to <time|latest> | --switch | --discard)`), `system` 1.2.0 (`/system:restore <env> [--backup <name|latest>] [--replace]`).

**Action for existing clusters:** after the first backup in a cluster, re-apply `operators/root.yaml` once (`KUBE_CONTEXT=<ctx> devbox run bootstrap`; local clusters: `devbox run cluster-up`). A cluster that already runs cert-manager or Velero (or wants to install the Barman Cloud plugin itself) sets `environments.<env>.operators: owner` first. Velero's node agent is a privileged DaemonSet in the `velero` namespace: clusters that enforce Pod Security restricted there need an exception (or `operators: owner`). A cluster with a cluster repo (spec 125) lists `plugin-barman-cloud`, `cert-manager` and `velero` in its `cluster.yaml` instead.

**A cluster repo hosts several systems.** [ADR-060](adr/060-a-cluster-repo-owns-shared-services.md), spec 125. Not breaking: a system repo renders as before. The new shape `cluster-gitops` is a repo for one cluster: `cluster.yaml` lists the shared operators, the secret store and the systems (`cluster/systems/<system>.yaml`, one Argo CD application each). A system with `operators: owner` in every environment leaves its operators to the cluster, and a CI check names any operator or release a system still needs. The versions table pins `external-secrets` 2.12.0 and `kyverno` 3.9.1.

**Plugins:** new `cluster` 1.0.0 (`/cluster:new <name>`, `/cluster:add <owner>/<repo>`, `/cluster:remove <system>`).

**Action** for shared clusters, once per cluster: create the cluster repo and move the cluster to it as described in [CLUSTERS.md](CLUSTERS.md). Nothing is reinstalled. Clusters with one system need nothing.

## [5.1.0] — 2026-10-27

**A local console shows the system, its process and what needs you.** Spec 122, [ADR-055](adr/055-local-console-over-cplat-json.md), [guide](https://github.com/ika100/sdlc-foundry/blob/v5.42.2/docs/console.md). `/platform:ui` (`cplat ui`) serves a browser console on `127.0.0.1` with three places: Inbox (decisions waiting for you), Board (every item by stage) and System (components by environment). Actions run as `cplat headless` in the local clone; the console never writes to git, GitHub or the cluster itself.

**The documentation is in the console.** **Menu → Guide** (or `g`) shows the console guide with its screenshots, the process with every stage, and a reference of every 5.x slash command with its usage and a copy button, read from the platform checkout the console runs from; each page's help links to its section (AC-122.52).

**`cplat needs` and the run list.** `cplat needs --json` lists what waits for a human (approvals, answers, escalations, promotions). The run list (`cplat runs --json`) gives every run a phase and a stage.

**Status and spec additions.** `cplat system status --json` and `cplat spec list --all --detail --json` carry more keys for the console. Deliberate test change: the AC-113.11 status tests now compare the 5.0 keys, because spec 122 adds keys.

**Draft spec PRs.** `/component:spec` and `/system:spec` publish a spec as a draft pull request (`cplat spec publish`) and ask the owner to review; approving lands it (`cplat spec land`).

**Notifications.** `~/.config/sdlc-foundry/notify.yaml` chooses per event whether GitHub, desktop, Slack or email is told, instantly or in a digest, with quiet hours. Secrets come from the environment or the OS keychain, never the file. `cplat ui notify --once` runs from cron or launchd.

**`--provides` and `--consumes`.** `/component:add` and `/component:set` declare the APIs of one component; a new API goes into `apis:` in the same PR.

**`/system:set`.** Changes system-wide settings such as `--env` (`cplat system set`).

**Plugins:** `platform` 1.1.0 (`/platform:ui`), `system` 1.1.0 (`/system:set`), `component` 1.2.0 (`--provides`, `--consumes`, draft spec PRs).

**`cplat pr wait` and `ship land` never call a conflicting PR green.** GitHub starts no `pull_request` workflow while a PR conflicts with its base, so only CodeQL reported and the wait said GREEN. The watch now asks whether the PR is mergeable and ends with "conflicts with its base branch" and how to fix it (#221).
**Fixes to `platform update --migrate`.** A repo without `.claude/project-notes.md` now gets the file, created empty, because the new `CLAUDE.md` imports it; an existing notes file is still never changed (#239). The "left out N new starter file(s)" line no longer lists the `system.yaml` the migration writes on the next line (#238).

**An object storage resource: `type: bucket`.** [ADR-059](adr/059-in-cluster-buckets-on-seaweedfs-per-instance.md), spec 116. Not breaking: a 5.0 or 115 `system.yaml` renders as before. A system declares buckets under `resources.<name>` with `type: bucket` (`storage`, default `10Gi`, and `versioning`, default off, per resource or instance). An in-cluster bucket is its own SeaweedFS per instance; `external` buckets read `endpoint`, `bucket`, `region`, `forcePathStyle`, `accessKeyId` and `secretAccessKey` from the secret store. A component that uses a bucket gets `S3_*` and `AWS_*` (prefixed with two or more buckets). Pins: SeaweedFS image `chrislusf/seaweedfs:4.51` and operator chart `seaweedfs-operator` 0.1.45. `cplat platform doctor` compares the installed SeaweedFS operator.

**Plugins:** `resource` 1.2.0 (`/resource:add <name> --type database|bucket [--storage S] [--versioning]`).

**Action.** One human step per existing cluster, after the first in-cluster bucket: re-apply `operators/root.yaml` (`KUBE_CONTEXT=<ctx> devbox run bootstrap`; local clusters: `devbox run cluster-up`). A cluster whose owner installed the SeaweedFS operator by hand: set `environments.<env>.operators: owner` before `operators/root.yaml` is applied again. Existing repos: run `/platform:update`.

**Resources are named, typed and may be external.** [ADR-057](adr/057-named-typed-resources-with-fixed-contracts.md), [ADR-058](adr/058-pinned-versions-and-platform-installed-operators.md), spec 115. Not breaking: a 5.0 `system.yaml` renders as before. A system declares any number of resources under `resources.<name>` with a `type` (`database` is built; `bucket`, `cache` and `broker` are reserved for specs 116, 118 and 119). A database can be `external` (optionally with `remote.path` and a per-environment `instances.<env>.external`): the platform renders an ExternalSecret from the secret store and no cluster. A component that uses two or more resources of one type gets prefixed variables (`ORDERS_DB_DATABASE_URL`). `cplat model show` lists type and `external`; `cplat platform doctor` compares the installed operator.

**Pinned database image, supported majors 15–18.** The database image is pinned exactly per major. The one narrowing against 5.0: another `version` (for example 14) now fails the render and names the supported majors 15, 16, 17 and 18.

**Operators live under `operators/`.** The platform installs CloudNativePG through `operators/` instead of leaving it to the cluster. `environments.<env>.operators: owner` leaves the operator to the cluster owner.

**Plugins:** `resource` 1.1.0 (`/resource:add <name> --type database [--version N] [--external [--path P]]`, `/resource:remove <name>`).

**Action.** One human step per existing cluster: `kubectl apply -f operators/root.yaml` (or `KUBE_CONTEXT=<ctx> devbox run bootstrap`; local clusters get it from `devbox run cluster-up`). A cluster that already runs a hand-installed CloudNativePG: set `environments.<env>.operators: owner` before anyone applies it. Existing repos: run `/platform:update`; databases on a major other than 15–18 must move to a supported one before the render passes.

## [5.0.1] — 2026-10-26

**Fixes:**
- `cplat platform doctor` in the platform repo reports `gate recipes` and `gate CI jobs` as not applicable instead of warning and suggesting `/platform:update`, which refuses there (#231, AC-123.24).

## [5.0.0] — 2026-10-26

**BREAKING: the platform speaks the domain model.** [ADR-054](adr/054-five-zero-interface-and-proved-migration.md), [ADR-053](adr/053-domain-model.md), [guide](DOMAIN-MODEL.md), spec 114. A system is one file, `applications/<system>/system.yaml`, that the renderer checks; slash commands and `cplat` subcommands are grouped by noun (`system`, `component`, `api`, `resource`, `instance`, `issue`, `platform`). Cluster names (namespaces, Argo applications, image names) never change, so a migrated system renders the same manifests.

**Plugins:** new `system`, `api`, `resource`, `instance`, `issue`, `platform` 1.0.0 and `component` 1.1.0; svc 4.0.0, shared 1.0.0, app 2.0.0, gitops 2.0.0; web, svc-go, svc-java 0.4.0. `shared` keeps the `cplat` launcher, the hooks and the quality and security agents and no working command; the planner agent moved to `system`; the v1-only gitops deployment agent is gone. The last major of `app` and `gitops` holds only tombstone commands (no agents, no hooks), and `app` and `gitops` leave the marketplace in 6.0.

**The platform repo declares its own shape.** [ADR-056](adr/056-the-platform-repo-declares-its-shape.md), spec 123. This repo declares `shape: platform` in `.platform-settings.yml`, so `/component:spec`, `plan`, `build`, `verify` and `ship` work here like in a component repo (svc agents, not deployable: ship ends at merge). `/component:release` and `cplat platform update` refuse in it (the platform is released through CONTRIBUTING.md, Releases), `cplat platform doctor` reports the platform source version, and the fleet skips it. Only `platform` can be declared; a `shape:` key in the personal settings file, a component shape or a declaration next to a template `.copier-answers.yml` is an error.

**Fixes:**
- A bare `off` in `budget:` (`.platform-settings.yml` or the user settings file) is read as off; YAML parsed it as `false`, which was refused.
- `cplat pr open` and `cplat component ship pr` in a git worktree no longer commit the PR body: it moves into the worktree's own git dir, and a `.git/…` `--body-file` resolves there (#227).

**Old → new.** Every 4.7 slash command stays as a tombstone: it runs nothing and prints where the command went. A 4.7 `cplat` name prints `` `cplat <old>` is `cplat <new>` in 5.0 `` to stderr and exits 2.

| 4.7 slash command | 5.0 |
|---|---|
| `/svc:build` | `/component:build` |
| `/svc:fix-bug` | `/component:fix` |
| `/svc:plan` | `/component:plan` |
| `/svc:quick-task` | `/component:fix` |
| `/svc:release` | `/component:release` |
| `/svc:ship` | `/component:ship` |
| `/svc:spec` | `/component:spec` |
| `/svc:specs` | `/component:spec` |
| `/svc:verify` | `/component:verify` |
| `/app:build` | `/system:ship` |
| `/app:plan` | `/system:plan` |
| `/app:ship` | `/system:ship` |
| `/app:spec` | `/system:spec` |
| `/app:specs` | `/system:spec` |
| `/gitops:addon` | `/resource:add` and `/resource:remove`; observability is set under `environments.<env>.observability` in `system.yaml` |
| `/gitops:compose` | `/component:add` (also `set`, `remove`) |
| `/gitops:promote` | `/instance:promote` (now `--to <env>`) |
| `/gitops:secret` | `/instance:secret` (list: `/instance:secret list`) |
| `/shared:check-quality` | `/component:check` |
| `/shared:doctor` | `/platform:doctor` |
| `/shared:fleet` | `/platform:fleet` |
| `/shared:new-app` | `/system:new` |
| `/shared:new-service` | `/component:new` |
| `/shared:report-issue` | `/issue:report` |
| `/shared:status` | `/system:status` |
| `/shared:triage` | `/issue:triage` |
| `/shared:update-service` | `/platform:update` |

| 4.7 cplat subcommand | 5.0 |
|---|---|
| `cplat new-app` | `cplat system new` |
| `cplat status` | `cplat system status` |
| `cplat app-ship` | `cplat system ship` |
| `cplat new-service` | `cplat component new` (`--type` and `--lang` replace `--web`, `--library`, `--gitops`, `--app` and shape ids) |
| `cplat compose` | `cplat component add`, `set`, `remove` |
| `cplat ship` | `cplat component ship` |
| `cplat build` | `cplat component build` |
| `cplat addon` | `cplat resource add`, `remove` |
| `cplat promote` | `cplat instance promote` (`<component> --to <env>`) |
| `cplat secret` | `cplat instance secret` |
| `cplat smoke` | `cplat instance verify` |
| `cplat triage` | `cplat issue triage` |
| `cplat doctor` | `cplat platform doctor` |
| `cplat update-service` | `cplat platform update` |
| `cplat fleet` | `cplat platform fleet` |
| `cplat runs` | `cplat platform runs` |
| `cplat retro` | `cplat platform retro` |

New: `cplat api list`. Unchanged plumbing: `spec`, `pr`, `headless`, `budget`, `quiet`, `validate`, `deps`, `shape`, `feedback`, `adopt`, `alerts`, `model` (`cplat model show --json` carries `schema: 2`).

| 4.x file or key | 5.0 |
|---|---|
| `applications/<system>/app.yaml` and `services.yaml` | one `applications/<system>/system.yaml` (comments are not carried over) |
| directory name | `system` |
| `gateway`, `secretStore`, `policies.registries` | top-level `gateway`, `secretStore`, `registries` |
| `hosts.<env>`, `urls.<env>` | `environments.<env>.host`, `.url` (`{service}` is `{component}`, `{app}` is `{system}`) |
| `policies` absent or `false` | `policy: "off"` on every environment |
| `policies.mode` | `environments.<env>.policy`, lowercased |
| `promotion.staging: auto` or `manual` | `environments.staging.promote: after-dev-smoke` or `manual` |
| `promotion.prod: manual` | dropped (prod is always manual) |
| `addons.observability` | `environments.<env>.observability` on every environment |
| `addons.postgres` | `resources.postgres` with `type: database` (per-environment values under `instances.<env>`) |
| service entry | `components.<name>` |
| `shape` | `type` and `lang` |
| `environments` of a service | `instances` keys |
| per-service `replicas` map and `promotion.staging` | `instances.<env>.replicas` and `instances.<env>.promote` |
| `cplat promote <from> <to>` | `cplat instance promote … --to <env>` |
| "addon", "product", "service" in docs and prompts | resource, system, component |

**Migration steps** (a repo that is not migrated keeps working only through the tombstones, which tell you what to run):
1. Run `/plugin marketplace update`, then enable `system`, `component`, `api`, `resource`, `instance`, `issue` and `platform`; the migration switches the repo's plugin settings for you.
2. In every repo run `cplat platform update --migrate`, or from one place run `/platform:fleet update` over the whole fleet. In a gitops-app it converts `app.yaml` and `services.yaml` into `system.yaml`, proves that the render is unchanged (or says exactly which key or file differs), and opens a PR; the fleet merges a proved one on green CI and reports the repos that failed.
3. A repo the converter cannot convert (an unknown key, a per-environment `version` that differs) stops with the key named; fix that key by hand and run it again.
4. Replace old command names in your own scripts, CI and notes with the table above.

## [4.8.0] — 2026-10-26

**A domain model core in cplat, run state per worktree, and gates for the platform repo itself.**

**Domain model and tests (112, 113):**
- **Feat (113): a domain model core in cplat.** [ADR-053](adr/053-domain-model.md), [guide](DOMAIN-MODEL.md) One module now answers "this component in that environment" for `status`, `promote`, `smoke`, the staging promotion, the alert poll, `secret` and the `/app:ship` gate. New `cplat model show [--json]` prints a product in the model's nouns (cplat only, no slash command). No command, flag, output format or file schema changed, so there is no action for existing repos. The JSON carries `schema: 1` and may change in 5.0.
- **Perf (112): the cplat test job is faster without being weaker.** Tests that only need a rendered repo share one render per process and get private copies (`new_service`, `shared_renders`; ADR-052), and CI runs `tests/cplat` in 4 round-robin shards (`--shard I/N`) with a `cplat shards cover the suite` job that fails when a test runs in no shard or in two; `ci-success` needs it. Measured locally: the full suite went from 149 s to 90 s wall on 12 cores.

**Run records and escalations (087, 088, 090):**
- **Feat (087, #207): the run records say why a `pr wait` ended.** [guide](unattended-delivery.md#run-records) A `pr-wait` record has a `pr_wait` section: the result (`green`, `merged`, `red`, `budget-refused`, `timeout`, `no-checks`, `closed`, `merge-failed`, `error`) and the failing or pending check names. `cplat runs report` and the weekly retro show `pr-wait results:` and the top 5 red checks, and count red CI as `red-ci` instead of `failed` (the record keeps `outcome: failed`). The public retro issue shows checks as `check <n>`. Older records count as `unrecorded`.
- **Feat (088, #207): escalations without a cause are classified.** [guide](unattended-delivery.md#auto-filed-platform-issues) Fixed rules match the reason of an escalation that names no allowed cause: git approval waits and a dirty working tree become `environment`, a spec/test conflict and a build left open for review become `decision`. The record gets `cause_source` (`given`, `rule`, `none`); a stated cause always wins and no rule yields `platform`. The ship stop gate giving up and headless `no progress` now record `environment`. `cplat runs report` shows `Unclassified escalations: <n> of <m> (<p>%)` with the reasons still unknown (`--json` key `unclassified`), and the weekly retro shows the unknown share week over week. Older records are classified when read.
- **Fix (090): a failing retro proposal step shows why.** When `claude` exits non-zero, `cplat retro propose` prints the last 20 lines of its output to the job log. `claude exited with 1` alone could not be diagnosed: the output stayed in `propose.log` on the ephemeral runner. The posted issue keeps the short reason.

**Parallel sessions and the platform repo:**
- **Fix: run state is per worktree.** `cplat-ship.json`, the app-ship state, the `cplat runs begin` pointer, the recovery snapshot and pending replans now live in the worktree's own git dir instead of the dir every worktree shares, so one session's ship run no longer blocks another session's Stop hook, and a build in one worktree cannot attach to another's run. A worktree no longer sees another checkout's run; a run started inside a worktree before this fix must be resumed from the main checkout or restarted. The main checkout's `.git` is unchanged. The gitops merge slot and the validation evidence cache stay shared (ADR-051).
- **Fix: `cplat pr wait` ignores runs a newer run superseded.** When several runs of one workflow exist for the PR's head commit (a label added to a fresh PR starts a second run that cancels the first), only the newest run's checks count, so the cancelled `ci-success` of the older run no longer ends the wait red.
- **Chore: devbox gates in the platform repo.** `devbox run test-fast`, `test`, `quality`, `ci` and `lint-fix` now exist here, so the `/svc:ship` and `/svc:build` gates and the ship Stop hook find their scripts. No action for existing repos.

**Action for existing repos:**
1. Run `/plugin marketplace update` (shared 0.17.0; svc, gitops, app, web, svc-go, svc-java unchanged).
2. Nothing else is required: no command, flag, output format or file schema changed.
3. `cplat fleet update` brings repos to 4.8.0 when wanted.

## [4.7.0] — 2026-10-26

**Runs stay within a budget, fix rounds run only what a change can affect, and prod runs exactly what staging tested.**
- **Cost and loops (102, 103):** one budget per run tree (on by default: 180 min, 60 agent invocations, 6 CI reruns, $15 per ship), a stop after two equivalent failures, a recovery snapshot; fix rounds validate only what a change can affect while the final gate and PR CI stay full.
- **Deploys you can trust (105, 106):** the dev smoke records the image digest the cluster runs and never counts without it; staging promotion and prod promotion compare registry digests; release tags re-tag the tested `sha-<40>` image instead of rebuilding.
- **Generated repos (104):** strict lockfile installs, one metrics middleware with a bounded `route` label.
- **Live usage (101, optional):** Claude Code's own OpenTelemetry metrics for headless and benchmark sessions, local backends only unless opted in, a Grafana dashboard.
- **Measured on the LAN cluster:** a full `/svc:ship` (plan → build → PR → merge → pin → Argo healthy) costs about $1.20–1.60 per run; quick-task $0.15, build $1.16–1.26 (estimates at list prices).

**Action for existing repos:**
1. Run `/plugin marketplace update` (svc 3.6.0, shared 0.16.0, gitops 1.6.0; app, web, svc-go, svc-java unchanged).
2. Before `/shared:update-service`: in a repo whose lock file is out of date, run `uv lock` (Python) or `pnpm install` (web) once, since images now install strictly.
3. Run `/shared:update-service` in every service repo (or `cplat fleet update`). Until it lands, release tags rebuild the image, its digest differs from staging, and `cplat promote … staging prod` refuses without `--accept-digest-mismatch "<reason>"`.
4. Dashboards that used the metric label `endpoint` must use `route`.
5. Set the product's kube context once (`export CPLAT_KUBE_CONTEXT=<context>` or `kube_context:` in the settings files) so unattended ships check Argo, smoke and the image digest.
6. Optional: `CPLAT_OTLP_ENDPOINT` or `telemetry:` settings for live usage in Grafana; `--budget KEY=VALUE|off` to change a run's limits.

- **Feat (101): run usage is exported live to OpenTelemetry (optional).** [guide](unattended-delivery.md#live-usage-in-grafana-optional) `cplat headless` and `cplat runs benchmark` turn on Claude Code's native OTLP export when `CPLAT_OTLP_ENDPOINT` or `telemetry: {endpoint}` is set, or the gitops-app has `observability: {ui: lgtm}` and a kube context is configured (`telemetry: {context}` / `CPLAT_KUBE_CONTEXT`; never guessed). Remote endpoints need `allow_remote`; prompt and tool content are always off; resource attributes carry the run id, kind, repo and platform version. The run record gets `usage.otel` (OTel totals vs transcript totals); reports are unchanged. The lgtm stack gets a Claude Code usage dashboard (rerun `devbox run cluster-up`).
- **Feat (102): runs stay within a budget and stop repeating failures.** [ADR-043](adr/043-one-budget-per-run-tree.md), [guide](unattended-delivery.md#budgets-and-repeated-failures)
  - **Behaviour change:** every unattended run tree has one budget, on by default: per ship 180 min, 60 agent invocations, 6 CI reruns, $15 estimated cost, multiplied by the ships a root covers. `--budget KEY=VALUE` (or `off`) on `cplat headless`, `ship start`, `app-ship start`, `runs begin`; `budget:` in the settings files. A stop escalates with cause `decision` and is resumable; usage continues across resumes.
  - New shared-plugin `PreToolUse` hook on `Task|Agent` counts and, when the budget is used up, refuses subagents inside a recorded run.
  - Two equivalent failures of a stage in a row without progress stop with `no progress: <stage>`; every escalation writes a local recovery snapshot; `cplat budget resume` lists the stages still verified for HEAD.
- **Feat (103): validation runs what a change can affect.** [ADR-044](adr/044-change-aware-validation-in-the-inner-loop.md), [guide](unattended-delivery.md#change-aware-validation-in-fix-rounds)
  - **Behaviour change:** build and ship fix rounds use `cplat validate run` (rules `full`, `mandatory:<category>`, `docs-only`, `mapped`, `no rule`; local evidence reuse for identical inputs). The final gate and PR CI still run everything; skips the final gate contradicts count as misses in `cplat runs report`. Opt out with `--full`, `validation: full` or `CPLAT_VALIDATION=full`.
  - `shapes.yml` gains `validation: {selector, mandatory}`; `cplat runs benchmark <wf> --compare-validation` runs a task with and without selection.
- **Generated repos build strictly and record every request (104).** The `service-python` Dockerfile installs with `uv sync --locked` and `web-nextjs` with `pnpm install --frozen-lockfile`: no fallback that re-resolves silently, and the lock file is required. Both Dockerfiles are template-owned, so `/shared:update-service` brings the strict install. **Migration:** a repo with an out-of-date lock must run `uv lock` (python) or `pnpm install` (web) and commit the lock before `/shared:update-service`, or its image build fails. `service-python` records every request in one `MetricsMiddleware`: the metric label `endpoint` is renamed `route` (the matched path template, `unmatched` for no route), so dashboards and alerts that used `endpoint` must follow; unhandled errors count as status 500 and in `application_errors_total`; `/metrics` is not recorded. With observability off, `metrics.py`, its test and `prometheus-client` are left out. The template smoke CI jobs check that a stale lock is rejected.
- **Feat (105): a deploy counts only after its checks pass.** [guide](unattended-delivery.md#deploy-gate)
  - **Behaviour change:** the dev smoke records the image digest the cluster runs (`cluster.running_digest`); without a readable digest, or without `--context`, smoke is `not-run` (`image digest unknown`) and nothing is promoted. Staging is pinned only while the registry digest of the tag (`registry.digest`) still equals it; otherwise ship escalates with cause `decision` (`digest changed since smoke`). A `not-run` smoke prints `NOT VERIFIED`.
  - Red smokes are classed `environment` (URL unreachable or 502/503/504, every test failing) or `application`: environment failures are tried up to 3 times, 30 s apart, then escalate with cause `environment` and no issue. A replay re-smokes unless the record holds a pass for the same digest. The prod evidence summary shows the checked digest and flags `digest differs from what staging runs`.
  - New "Deploy gate" table in the unattended-delivery guide; a test fails when a row names a missing test.
- **Feat (106): prod runs the exact image staging tested.** [guide](unattended-delivery.md#prod-runs-what-staging-tested)
  - **Behaviour change:** `cplat promote … staging prod` compares the registry digests of the staging `sha-<40>` tag and the release tag for every service before writing anything, and refuses on a mismatch, a missing tag, a failed lookup or a staging tag that is not a `sha-<40>` build. `--dry-run` shows both digests; `--accept-digest-mismatch "<reason>"` accepts a mismatch only; `--no-verify` prints `image identity not verified`. `registry.digests` pages through all package versions.
  - **Migration:** run `/shared:update-service` in every service repo. The CI of `service-python`, `service-java`, `service-go` and `web-nextjs` no longer rebuilds on `v*.*.*` tags; a new `release-image` job re-tags the tested `sha-<40>` image as `X.Y.Z`, `X.Y` and `X` (and fails if main has not published it, so wait for CI on main before tagging). Repos that are not updated keep rebuilding releases, and `promote` will refuse those releases as a mismatch.
- **Feat (107, part 1): benchmark arms.** `cplat runs benchmark <wf> --arm <name>` applies a named local change to the sample repo before the run (testmon, pytest-impact, semgrep, trivy, codebase-memory in `scripts/cplat/benchmark/arms/`). The reset after every run removes it. The record names the arm (`baseline` without one), and `cplat runs report --benchmarks` shows it in the row key. `--recall` runs the full suite after the session and fails the record when the arm deselected a failing test. Arm files are written verbatim, so no local path reaches the public sample repo. The trials and decision records follow in part 2.
- **Fix (067): `cplat ship start` switches to the feature branch itself.** Before the merge it creates `feature/<spec>` from the current HEAD, or switches to the local or remote one, and prints which. A headless coordinator improvised `git checkout -B …`, which the template allowlist rightly refuses because it resets a branch, and a ship benchmark escalated in phase plan. `ship.md` now says never to create, reset or switch branches by hand.
- **Fix (090): the weekly retro workflow is valid.** `cplat-retro.yml` set `RETRO_DIR` from `${{ runner.temp }}` in the job `env:`, where GitHub does not allow the `runner` context, so GitHub rejected the file: the retro never ran and every push of a run record showed a failed run in the store repo. The steps use `$RUNNER_TEMP/retro` now, and CI runs actionlint over `scripts/cplat/assets/workflows/`. Store repos set up before this fix: replace `.github/workflows/cplat-retro.yml` there with the new asset (`cplat runs init` leaves an existing file alone).
- **Fix (091): `cplat ship deploy` uses the configured kube context.** Headless coordinators rarely pass `--context`, so a ship against a real cluster skipped Argo, smoke and the digest check (found in the ship benchmark on the LAN cluster). Without `--context` or a product link, deploy now takes `CPLAT_KUBE_CONTEXT`, then `kube_context:` in `.platform-settings.yml`, then the user settings file, and prints which one. It never guesses from kubectl.
- **Fix (099): `cplat runs report --benchmarks` separates coordinator models and failed runs.** Each row is one workflow, platform version and coordinator model (`unknown` for records from before spec 100); the median covers done runs only, and runs that did not finish are counted with their own median. The JSON key gains ` (<model>)` and each row `coordinator_model`, `done` and `not_done`.
- **Fix: platform updates no longer flag every template change as a local customisation.** The spec 086 baseline (the template at the repo's previous version) is archived from the checkout `cplat` runs from, and the marketplace clone is shallow and has no tags. The baseline was silently missing, so `cplat fleet update` and `/shared:update-service` listed the template's own changes between versions as overwritten customisations and left every PR open. A missing release tag is now fetched from origin first.
- **Fix: a fresh gitops-app repo passes its own secrets scan.** Three template lines (`CLAUDE.md`, `README.md`, `scripts/render.py`) tripped detect-secrets' keyword detector; they carry `pragma: allowlist secret` now, and a test renders every template and runs its `secrets-scan`. Repos updated from before 4.6.0 still run `devbox run secrets-baseline` once (their baseline has no filters, see 4.6.0).
- **Fix: `cplat triage apply` changes only labels that differ.** Removing a label the repo lacks (`--remove triage` before `setup-labels`) no longer fails the whole edit; labels the issue already has, or lacks, are reported as "already as asked" and left out of the undo hint; adding a label missing in the repo stops with a pointer to `cplat triage setup-labels`. `triage list` names missing labels (`missing_labels` in `--json`).
- **Chore (099): the benchmark sample is pinned to `ika100/todo-api@9cba320`** (its 4.6.0 skeleton and the Dependabot bump) instead of resetting them away; every workflow's `task_version` goes up by one, so its records say which sample revision they ran on.
- **Docs: the SDLC map for 4.6.0** ([How it works](HOW-IT-WORKS.md#the-map)). A swimlane map of the delivery flow (you, agents, `cplat`, GitHub/Argo, with dev smoke and auto-staging inside the unattended band) and a lane for the feedback loops, plus a table of the loops. The docs site sync now serves images from `docs/img/`.
- **Docs: optional live view with dot-agent-deck** ([guide](agent-deck.md), #145). Setup checked against dot-agent-deck v0.48.1: what it shows and controls, what stays with the run store and the gates, the hooks it writes into `~/.claude/settings.json`, local data and remote-host security, limitations. Nothing in the platform depends on it.

## [4.6.0] — 2026-10-25

**Runs cost a third less, ship checks the spec in dev and promotes to staging, and a whole product ships across its repos.**
- **Leaner runs (100):** headless coordinators run on Sonnet (`--model`, `coordinator_model`), `cplat pr open` commits, pushes and opens the PR in one step, agents start from a compact brief, `cplat quiet` keeps green output short. Measured: quick-task $0.48 → $0.15, build $1.94 → $1.26 (estimates at list prices).
- **Dev and staging (091, 093):** `cplat ship` runs the spec's smoke tests against dev and, with `promotion: {staging: auto}`, promotes a green build to staging and smoke-tests it there; prod stays manual with an evidence summary.
- **Whole products (097):** `/app:ship` ships one product spec across its repos in dependency order.
- **Feedback loops (090, 092):** a weekly retro turns the run store into spec proposals; firing alerts become deduplicated issues.
- **Fixes:** headless sessions can edit files and commit in any flag order; update-service refreshes devbox.lock and keeps a repo's secrets baseline; `cplat pr wait` judges only the PR's current head; the benchmark checks folder trust and its result.

**Action for existing repos:**
1. Run `/plugin marketplace update` (svc 3.5.0, shared 0.15.0, app 1.1.0, gitops 1.5.0, svc-go/svc-java/web 0.3.0).
2. Run `/shared:update-service` in every repo (or `cplat fleet update`), gitops-apps first. It brings the dev smoke recipes, `pin-staging.yml` and the wider `git commit *` allowlist.
3. Optional: add `promotion: {staging: auto}` to a gitops-app's `app.yaml` for automatic staging; set `coordinator_model` if a workflow should keep Opus.
4. Run store: `export CPLAT_RUNS_REPO=<owner/name>` (a **private** repo, `cplat runs init`); the weekly retro there needs `CLAUDE_CODE_OAUTH_TOKEN`, `RETRO_GH_TOKEN` and a self-hosted runner.

- **Feat (100): leaner runs — cheaper coordinator, fewer turns, smaller context.** [ADR-036](adr/036-coordinator-model-default-and-settings.md), [ADR-037](adr/037-cplat-bundles-honour-the-allowlist.md)
  - **Behaviour change:** headless sessions start the coordinator on **Sonnet** (`cplat headless --model sonnet|opus|haiku`; `coordinator_model` in `.platform-settings.yml` or `~/.config/sdlc-foundry/settings.yml`, also per workflow). Architect, reviewer and product-manager keep their own model.
  - `cplat pr open` commits (`-s`), pushes and opens the PR in one step (idempotent; ends at a ready PR when `gh pr create` is not allowed). quick-task, fix-bug and build use it; PR bodies go to `.pr-body.md` (cplat moves them out of the work tree; Claude Code refuses edits under `.git/`).
  - `cplat quiet <script>`: one line on success, the tail and the log path on failure. Agent briefs carry the criteria, task, contract, tests and commands; agents read spec/plan/design only for what the brief lacks. The Python templates' `test-fast` is `-q --tb=line`.
  - Rare branches of build, ship and quick-task live in `plugins/svc/references/`, read when the branch is taken.
  - `cplat runs benchmark … --model M --plugins <worktree>/plugins` measures unreleased plugins (and their `cplat`).
  - Measured (benchmark on `ika100/todo-api`, estimated list prices): quick-task **$0.48 → $0.15**, build **$1.94 → $1.26** (median of two), every run done with a PR and green gates. Most of it comes from the Sonnet coordinator and `cplat pr open`. Details: docs/specs/100-leaner-runs-cheaper-coordinator-fewer/benchmarks.md.
  - Found on the way: `build.md` told the coordinator that push/PR need confirmation; testers wrote files through shell heredocs (now Write/Edit only).
- **Fix (079): `cplat pr wait` judges only the PR's current head commit.** Right after a push it reported the previous commit's red (or green with `--merge`); checks of other commits are ignored, a new head restarts the wait, and `--merge` pins `--match-head-commit`.
- **Feat (097): `/app:ship` ships a whole product across repos.** [ADR-042](adr/042-product-ship-coordinates-repo-ships.md)
  - `cplat app-ship` (state in the gitops-app's git dir, never committed) coordinates one `cplat ship` per component repo: the spec/plan PR is merged on green first, repos run in plan order (at most `--max`, default 3) once their dependencies passed their gate (exposed service: Synced/Healthy and passing smoke; internal service: Synced/Healthy; library: merged PR), and the gitops-app's PRs merge one at a time through a merge slot. `cplat ship start --product DIR` links a repo ship to the product run. A repo that escalates stops its dependents only. One `product-ship` run record is written at the run end.
  - New command `/app:ship <spec> [--max N] [--context C]`; a second Stop hook entry keeps the session going until the run is done or escalated. `/app:build` is unchanged. It refuses without a kube context for the product's cluster.
- **Feat (093): a green dev smoke promotes staging.** [ADR-041](adr/041-staging-follows-green-dev-smoke.md) With `promotion: {staging: auto}` in `app.yaml` (or on a service in `services.yaml`), `cplat ship deploy` dispatches the gitops-app's new `pin-staging.yml`, which opens a self-merging PR, then waits for Argo and runs the staging smoke (red: `smoke-failure` issue, cause `code`, no rollback). `cplat promote … staging prod` prints an evidence summary from the run store first, with a WARNING when the release has no green staging smoke. Prod stays manual. Migration: existing gitops-apps stay off; run `/shared:update-service` to get `pin-staging.yml`, then add `promotion: {staging: auto}` to `app.yaml`. New gitops-apps have it on.
- **Fix: templates allow `git commit *`.** Listing flag orders (`-m`, `-s -m`, `-q -m` …) kept missing the next one (`-am`, `-a -s -m`), and each stopped a headless build. Commits stay local; `git commit --amend` still asks, and pushes keep their own rules.
- **Feat (090): a weekly retro proposes the next specs.** [ADR-039](adr/039-weekly-retro-evidence-checked-proposals.md)
  - `cplat retro [--week W] [--json] [--out DIR]` builds one report of the last complete week from the run store, the auto-filed platform issues and the agent metrics of spec 089, each figure next to the previous week. By hand it prints and writes nothing.
  - `cplat runs init` adds a workflow to the run store repo that runs it Mondays 06:00 UTC: report, then headless Claude proposes at most 5 specs and 3 agent prompt changes, then `cplat retro post` checks every proposal against the report's evidence (an unsupported one is refused and counted) and posts.
  - The posted `retro` issue in `ika100/sdlc-foundry` has counts only (no repo, spec or store names, reasons as `reason 1`); the issue of an earlier week is commented on and closed. The full report is committed under `retros/` in the store.
  - **Action:** set the store repo secrets `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) and `RETRO_GH_TOKEN` (fine-grained: Issues read/write on the platform repo, Contents read/write on the store), give the store a self-hosted runner (`CI_RUNNER`), run `gh auth refresh -h github.com -s workflow`, then `cplat runs init <owner/name>` again. `cplat doctor` warns about whatever is missing.
- **Feature (091): ship checks the spec in dev with smoke tests.** A criterion ending in `(smoke)` is checked in dev after deploy: every deployable template has `devbox run smoke` (`SMOKE_BASE_URL`, one output contract), web repos get the standard Playwright scaffold (`needs_e2e` is ignored), and `cplat smoke run` runs it by hand. `cplat ship deploy` runs smoke against the gitops-app's dev URL (one retry after 30 s, 600 s limit); red smoke escalates with cause `code`, files a `smoke-failure` issue in the service repo and resumes smoke-only; the run record gets a `smoke` section ([ADR-040](adr/040-smoke-tests-against-a-deployed-environment.md)). Migration: run `/shared:update-service`, then `cplat triage setup-labels` if the `smoke-failure` label is missing.
- **Fix (094): `cplat spec task-done` no longer rewrites plan.md.** It sets `done: true` on the task's own line(s) and keeps the rest of the file byte for byte (no block-YAML re-serialisation, no rewrapped summary).
- **Fix (095): a good dependency bump is not reverted for an unrelated red check.** When the bump clears every dependency finding but the security gate stays red for another reason (bandit, secrets), `cplat deps patch` keeps the bump, prints it and exits 4 so the coder takes over, instead of reverting and blaming it. Unrated fixable findings were already bumped (severity does not select, AC-095.12).
- **Fix (088): redaction edge cases.** A run of 40+ repeated characters is only kept as padding when it is not glued to other word characters (`ghp_AAAA...` is redacted again), and a private name is replaced as a whole word (`todo` no longer matches inside `todo-api` or `mytodo`). The gh error mapping now has a test.
- **Fix (087): `cplat runs report` has an upper bound.** Records ended after the window's `until` (future-dated) no longer count.
- **Fix: skeleton updates keep the repo's secrets baseline.** `.secrets.baseline.json` records a repo's own false positives; `/shared:update-service` replaced it with the template's, so the secrets scan failed again after every update. It is now repo-owned (`_skip_if_exists`) and only added when a repo has none.
- **Fix: template allowlists cover headless commits and plugin reads.** `git commit -q -m` was missing (the other flag orders were there), and `Read(~/.claude/plugins/**)` lets agents read the plugins' reference files (for example the spec-format plan and design formats) outside the repo. Each stopped a headless `/svc:plan` + `/svc:build` in the 099 benchmark. A test now checks every template.
- **Fix (099): the build benchmark plans first.** `/svc:build` needs a `plan.md`, so `cplat runs benchmark build` runs `/svc:plan 900` and then `/svc:build 900` as two phases of one run (task_version 3); a failed step stops the run and `result_check` names it.
- **Fix: `cplat update-service` refreshes `devbox.lock`.** After merging `devbox.json` it runs `devbox install`, so the lock matches and the next devbox run no longer dirties the tree (a headless `/svc:quick-task` stopped on that). Without devbox, or when the install fails, the report names the step.
- **Fix: templates drop the `Bash(kubectl --context * get|describe|logs *)` rules.** The wildcard before the subcommand also approved any options placed there; `kubectl get|describe|logs *` already cover the read-only calls (with `--context` after the subcommand). `/shared:update-service` removes the old rules from each repo.
## [4.5.0] — 2026-10-25

**Every run is recorded with its token usage and cost, platform failures become issues, and unattended sessions can finally edit files.**
- **Run store and feedback loops (087–089):** each ship, build, headless and PR-wait run is recorded in a private run store; platform failures become deduplicated issues; agent quality is measured per agent, shape and model.
- **Token usage and cost (099):** `cplat runs usage`, usage and gates in every run record, cost per delivered run in `cplat runs report`, and `cplat runs benchmark` against `ika100/todo-api` for a repeatable baseline.
- **More autonomy (094–096):** a merge conflict re-plans, fixable CVEs are patched by the run, `cplat fleet update` rolls platform updates out to every repo.
- **Safer repos (085, 086, 098):** a broken spec names itself and blocks nothing else, repo gates survive skeleton updates, gitops CI checks Components against the service branch's CRDs.
- **Fixes:** headless sessions run with `acceptEdits` (in `dontAsk` they could edit nothing); `/svc:quick-task`, `/svc:fix-bug` and `/svc:release` no longer stop before the PR.

**Action for existing repos:**
1. Run `/plugin marketplace update` (svc 3.4.0, shared 0.14.0, app 1.0.2).
2. Run `/shared:update-service` in every repo (or `cplat fleet update`), gitops-apps first.
3. Optional: `cplat runs init <owner/name>` with a **private** repo to keep run records; until then they are buffered locally.
4. Claude Code 2.1.132 or later is needed for usage per run (`$CLAUDE_CODE_SESSION_ID`).

- **Fix: `/svc:quick-task`, `/svc:fix-bug` and `/svc:release` no longer claim that push and `gh pr create` need confirmation.** Both are allowlisted since 4.4.0; the stale text made a headless quick-task stop after green tests without committing (found by the 099 benchmark).
- **Fix (070): headless sessions can edit files.** `cplat headless` runs `claude -p --permission-mode acceptEdits` instead of `dontAsk`. No allowlist grants `Edit` or `Write`, so every unattended session (headless, `/svc:ship` via the Stop hook, `cplat runs benchmark`) could plan but never change a file. Edits stay inside the repo; every other tool is still limited to the committed allowlist and nothing prompts. AC-070.1 is replaced by AC-070.5.
- **Fix (099): the benchmark checks trust and its result.** One fixed clone per workflow under `<state>/benchmark/<workflow>`, refused until the folder is trusted in Claude Code; a run is `done` only with a new open PR (quick-task, build) or merged PR (ship); the reset leaves PRs, branches and tags that existed before the run alone.
- **Feat (099): token usage and cost are measured per run.** [ADR-035](adr/035-token-usage-from-session-transcripts.md)
  - A run record gets a `usage` section (totals and breakdown by phase, role and model), read from the local Claude Code session transcripts. **Needs Claude Code 2.1.132 or later** (`CLAUDE_CODE_SESSION_ID`). Costs are **estimates** from the price table in the repo; output tokens are shown as reported, so output cost is a lower bound.
  - `cplat runs usage <run_id>` / `--session <id>` [`--json`] prints the breakdown. `cplat runs gate <acceptance|security> <passed|failed>` records the gate results that `/svc:build` states; a ship or build record carries `gates`.
  - `cplat runs report` adds a `usage` view per kind: delivered runs with total and median, next to failed, escalated, abandoned and gate-failed runs.
  - `cplat runs benchmark <quick-task|build|ship> [--reset-first]` runs a fixed task headless against the sample repo `ika100/todo-api`; `cplat runs report --benchmarks` compares workflows per platform version.
- **Feat (094): a merge conflict re-plans instead of escalating.**
  - `cplat build merge` aborts a conflicting merge and sets the task aside; `cplat build replan-commit` accepts the architect's amendment only when it changes `files` / `depends_on` / `parallel_safe` of open tasks.
  - A task is re-planned once and a build at most 3 times, then it escalates. Conflicts are never resolved by hand.
  - The Final Report says when the plan was amended.
- **Feature (088): platform failures become deduplicated issues.** [ADR-033](adr/033-auto-filed-issues-with-signatures.md)
  - `cplat ship escalate --cause platform` and a crash of any `cplat` command inside a recorded run file the failure in `ika100/sdlc-foundry`. Causes `code`, `decision` and `environment` are only recorded; a missing or unknown cause becomes `unknown`.
  - Each issue carries one `Signature: platform:<16 hex>` line and the label `auto-filed`; a repeat adds a +1 comment to the oldest open issue, and a repeat after close files a new issue linking the old one (nothing after `wontfix`). Repo, spec and branch names are removed.
  - At most 10 new issues per 24 h per machine; filings that fail or hit the cap stay pending and are retried at `cplat runs flush`.
  - `CPLAT_AUTO_ISSUES=off` sends nothing and prints the draft; `CPLAT_FEEDBACK_REPO=<owner/name>` files elsewhere.
  - **Action:** run `cplat triage setup-labels` once to create `auto-filed`.
- **Feature (092): firing alerts become issues in the owning repo.** [ADR-038](adr/038-alert-poll-on-the-gitops-runner.md)
  - `.github/workflows/alerts.yml` in a gitops-app runs `cplat alerts poll` every 15 minutes at the repo's pinned platform version, only on the self-hosted runner (`CI_RUNNER`); `gh workflow run alerts.yml -f dry_run=true` shows what would happen.
  - Rules go under the `observability` addon in app.yaml (`rules`, `alerts`, `queryURL`, `querySecret`, `alertmanagerURL`; `devbox run quality` validates them); `ServiceDown` is built in.
  - Issues follow the 088 convention with an `env:<env>` label in the service's `repo` (else the gitops repo): a comment when it fires again after a resolve, a comment and close when it resolves while untriaged, a reopen within 7 days, nothing after `wontfix`.
  - At most 10 new issues per poll; the rest become one summary issue.
  - Three failed polls in a row file an "alert poll is failing" issue.
  - **Action:** set the secret `ALERTS_TOKEN` (fine-grained, Issues: read and write on the service repos); `cplat doctor` warns when it is missing. Run `/shared:update-service` in gitops-app repos.
- **Feat (089): agent quality is measured per agent, shape and model.**
  - A build record gets `agents` and `replans` sections (fix rounds, red CI, review findings, refused test diffs, out-of-plan files, merge conflicts, tester misses), recorded by `cplat ship land`, `cplat spec test-diff` and the new `cplat runs agent` calls in the build prompts.
  - `cplat runs report --agents [--by-version] [--agent NAME] [--shape SHAPE] [--json]` ranks agents by rework and cites an example run for the top causes. A metric a run never reached shows as `n/a`, not 0.
  - Recording never stops a build: a failed or malformed call only marks the record's agent metrics incomplete.
- **Feature (096): platform updates roll out to every repo.** `cplat fleet update` / `/shared:fleet` brings every stamped platform repo of your account to the installed release, one repo at a time, one PR each.
  - A PR is squash-merged only when the update is routine: nothing the repo added was overwritten (spec 086's `lost` is empty), the major version is unchanged, there is no conflict and CI is green. Every other PR stays open with the label `platform-update: needs review` and a comment giving the reason.
  - `--dry-run` shows what would happen, `--only <owner/name>` limits the run, and each run leaves a `fleet` record in the run store.
- Fix (085): a broken spec names its file, line and fix and no longer blocks other specs (#129)
- **Repo gates survive skeleton updates (086).** Gates go in the repo-owned `ci-extra` recipe, which `devbox run ci` and a `ci-extra` CI check run; the update keeps your `.claude/settings.json` permission entries, `.claude/project-notes.md` holds project guidance, and the update report lists every customisation it overwrote (`lost` in `--json`).
  - **Action for existing repos:** run `/shared:update-service`. Gates you had in `ci` move to `ci-extra` automatically.
- **Feature (098): gitops CI checks Components against the service branch's CRDs.** (#110)
  - `cplat ship gitops pr` adds one `Service-ref: <owner>/<repo>@<branch>` line to every gitops PR it opens or reuses.
  - On pull requests the gitops-app CI reads the CRDs of that branch and validates the Components under `applications/` against them, instead of the public catalog. Without a marker nothing changes.
  - `cplat doctor` warns when a gitops-app lacks the `SERVICE_REPOS_READ_TOKEN` secret.
  - **Action:** add the secret `SERVICE_REPOS_READ_TOKEN` (fine-grained, Contents: read on the service repos) to every gitops-app, then run `/shared:update-service` there.
- **Feat (087): every run is recorded in a private run store.** [ADR-032](adr/032-private-run-store.md)
  - Each ship, build, `pr wait` and `cplat headless` run leaves one JSON record: phases, CI rounds, reruns, escalation cause, outcome. Secrets are redacted.
  - `cplat runs init <owner/name>` creates the private repo; then `export CPLAT_RUNS_REPO=<owner/name>` in your shell profile. `cplat runs flush` writes the buffer, `cplat runs report [--json]` shows durations, outcomes and causes.
  - `cplat doctor` has a `run store` check: a public store fails, a missing, unreachable or backlogged one warns.
  - Recording never fails a run: without a store, records wait in a local buffer (1000) and one warning line says so.
- **Feature (095): fixable dependency CVEs are patched by the run.** [ADR-034](adr/034-fixable-dependency-findings-are-patched-by-the-run.md)
  - Every shape has the recipes `deps-findings` and `deps-bump` (`/shared:update-service` adds them). `cplat deps findings|patch|report` bumps each fixable package when the security gate is red, re-runs the gates, and commits or reverts exactly.
  - At most 2 patch rounds; a finding with no fix, or a bump that breaks a gate, escalates. The PR body gets a Dependency patches table (a "major bump" is marked) and the run record a `patches` section.
- **Fix (079): a registry rate limit is transient.** `cplat pr wait` and `cplat ship land` rerun a job whose log says `invalid response status 429` once before it counts.

## [4.4.0] — 2026-10-22

**Deploys report what really runs, every PR wait is one tested command, and builds and CI do each thing once.**
- **`cplat ship deploy`** fails at once on a red main CI, a failed pin-dev run or a missing `GITOPS_TOKEN`. It counts Argo only once dev runs the merged image.
- **Image tags are the full commit sha** (ADR-030); `sha-<7>` still works for one release.
- **`cplat pr wait`** waits for any PR and reruns stuck or transiently failed jobs once.
- **Leaner flow:** `/svc:build` runs the CI gate once, and `cplat headless` stops after two idle sessions.
- **Real gates:** gate tools are pinned, `cplat doctor` checks the gates, and sessions claim the issues they work on.
- **Visible drift:** `/shared:status` shows each repo's platform version.
- **Faster platform CI:** platform tests run in about 30 s.

**Action for existing repos:**
1. Run `/plugin marketplace update` (svc 3.3.0, shared 0.13.0, gitops 1.4.2, svc-go/svc-java/web 0.2.6).
2. Run `/shared:update-service` in every repo. Service repos then dispatch `sha-<40>`. Update gitops-apps first, so their pin-dev accepts the full sha and names its run.
3. Run `cplat doctor` once per repo: the new gates section names anything to fix.

- **Fix (077): `cplat ship deploy` reports what really runs.** (#113, #114, #115)
  - It watches the service's CI on main and the gitops-app's pin-dev run, found by its new run name `pin-dev <service> <tag>`.
  - A red main CI or a failed pin-dev run fails it at once, with the log tail. A stuck pin-dev run is rerun once.
  - No pin-dev run 5 min after main's CI passed is an error that names `GITOPS_TOKEN`.
  - Pin PRs carry no checks, so spec 072's AC-072.5 could never fire; it is withdrawn.
  - Argo counts only once `<service>-dev` runs the merged image (`status.summary.images`). The apps named by gitops tasks count once they reached the merged gitops commit.
  - `cplat ship start` and `cplat doctor` refuse a linked repo without `GITOPS_TOKEN`, and the template's pin-dev job now warns instead of a notice.
- **Change (078): image tags are the full commit sha** ([ADR-030](adr/030-image-tags-are-the-full-commit-sha.md)). (#116)
  - The template CI pushes `sha-<40>`, plus `sha-<7>` for one more release, and asks pin-dev for `sha-<40>`.
  - `pin-dev.yml` and `pin.py` accept both formats; the pin branch keeps the short sha.
  - `/gitops:promote` pins `sha-<40>`, or `sha-<7>` for images built before.
- **Feat (079): `cplat pr wait <pr> [-R owner/repo] [--merge]`** waits for any PR with the ship watch, merges on green, and replaces hand-written polling loops. A job that failed on a transient error (artifact download, resolve failure, HTTP 502/503/504, connection reset, TLS timeout) is rerun once before it counts; `ship land` does the same. (#117)
- **Feat (080): leaner builds and unattended runs.** (#118, #119)
  - `/svc:build` Phase 3 runs `devbox run lint-fix` and `devbox run ci` once and spawns only the agent that owns a red gate: the tester only for internals without unit tests, security only for a changed Dockerfile.
  - `cplat headless` stops after two sessions in a row that change nothing, and escalates the run.
- **Feat (081): gates that can fail.** (#120, #123, #126)
  - The templates pin every gate tool: kustomize, kubeconform, ruff, mypy, pip-audit, golangci-lint, govulncheck, maven. `bump_template_pins.py` bumps them (minor/patch) in its weekly PR.
  - `cplat doctor` gets a gates section: the secrets baseline has its filters, scanners are pinned, `ci` and `secrets-baseline` exist, `ci` chains the CI workflow's gates, and CI jobs run the template gates.
  - `cplat adopt` lists the template gates the repo's CI lacks.
- **Feat (082): sessions do not collide.** (#121, #122)
  - `cplat spec new --tracks` and `cplat ship start` claim each tracked issue: an `in-progress` label, the user as assignee, and a comment naming the branch. An issue claimed for another branch stops them (`--take-over` moves the claim); an escalation releases it.
  - The platform CI requires a spec (or the `no-spec` label) for a PR that closes an issue and changes `scripts/`, `plugins/` or `templates/`.
- **Feat (083): `/shared:status` shows each service repo's platform version**, marked `(behind)` when it is older than the installed platform. (#125)
- **CI (084): the platform's own CI takes minutes.** (#124, #127)
  - `pytest tests/cplat` runs in parallel (`-n auto`): 163 s → 29 s locally.
  - The smoke-test matrices no longer cancel healthy siblings (`fail-fast: false`).
  - The Java smoke jobs retry downloads.

## [4.3.0] — 2026-10-22

**Ship runs lose minutes, not an hour, to CI, and they carry their gitops changes.**
- **`cplat ship land`** stops at the first red check and reruns a stale or stuck run once.
- **`devbox run ci`** runs CI's gates locally, and `ship pr` refuses to push while it is red.
- **CI runs once per change** (push only on `main` and tags).
- **The secrets scan answers the same everywhere**: pinned scanners, the standard filters, no gibberish filter.
- **Plans carry gitops tasks**, which ship opens and merges around the deploy.
- **The templates ask for fewer permissions** on the routine steps.

**Action for existing repos:**
1. Run `/plugin marketplace update` (svc 3.2.0, shared 0.12.1).
2. Run `/shared:update-service` in every repo.
3. Run `devbox run secrets-baseline`, audit what it adds, and commit the baseline. It is project-owned, so the update does not replace it.
4. Repos with extra CI jobs add them to their `ci` script.

- **Templates: fewer permission prompts.** The generated `.claude/settings.json` allows the routine, reversible steps the SDLC flows take: `cplat` (it guards its own outward steps: it pushes feature branches only and merges only on green CI), signed-off commits (`git commit -s -m`, which the DCO requires and the old `git commit -m *` rule never matched), `git pull --ff-only`, removing agent worktree branches, `gh pr create/checks/diff/comment`, `gh run rerun/cancel/watch`, `gh workflow run`, `gh issue comment`, CI log and check-run reads, `kubectl --context <ctx> get/describe/logs`, and local `docker build/run --rm/rm/rmi`. Still asked: force push, push to main, reset/clean/rebase/amend, deleting other branches, `kubectl delete`/rollout, manual merges, releases, `docker push`, closing issues. **Action:** `/shared:update-service`.
- **`devbox run ci`: the CI gate locally (#105), svc 3.2.0.** Every template has a `ci` script with the gates its CI workflow runs (`quality` + `test` + `security`; gitops-apps: `validate` + `security`), and `shapes.py` requires it. `/svc:build` Phase 3 ends with one `devbox run ci` on the staged tree, and `/svc:ship` runs it before `ship pr` and after every CI fix. A red check is then found before the push, not after a CI round on the runners. **Action:** `/shared:update-service`; repos with extra CI jobs (e.g. `chart-lint`) add them to their `ci` script.
- **Templates: CI runs once per change (#104).** `ci.yml` in every template triggers `push` only on `main` (and `v*.*.*` tags). Feature, fix and other branches run CI through `pull_request` alone; before, every commit on an open PR ran each job twice, which queued PR jobs behind the duplicates on small self-hosted runner sets. In gitops-apps, pin-dev keeps running CI through `workflow_call`. **Action:** `/shared:update-service`.
- **CI: template pin bumps no longer get stranded.** `bump-template-pins` opens its pull request with a GitHub App token (repository variable `BUMP_APP_CLIENT_ID`, secret `BUMP_APP_PRIVATE_KEY`; `BUMP_TOKEN` still works), so CI runs on it, and the job now fails when it cannot open the pull request instead of passing with a warning. Two weekly bumps had been pushed without a pull request.
- **Docs: the kro spike is kept.** [`docs/spikes/kro.md`](spikes/kro.md) is now on main and linked from ADR-020; rendered manifests stay the only addon backend.
- **Feat (072): `cplat ship land` reports a red check at once and heals stuck checks.**
  - It stops waiting at the first failed check and prints its log.
  - It prints one line per check as each one concludes.
  - A stale check (still in progress after its run completed) is rerun once. So is a run with only queued jobs for `--queue-timeout` (300 s) while nothing else of the PR runs. A second time is an error that names the runner set.
  - `ship deploy` applies the same rules to the open pin PR. (#102)
- **Fix (073): the secrets scan gives the same answer locally and in CI.**
  - The templates pin `detect-secrets@1.5.0` and `trivy@0.74.0`.
  - The template baselines list the standard filters. Before, `filters_used: []` turned them all off, so `# pragma: allowlist secret` had no effect. They no longer carry the gibberish filter, which only some machines can apply.
  - New recipe `devbox run secrets-baseline` refreshes the baseline with fixed flags, keeping audits. It regenerates a baseline without the standard filters (or a missing one) from scratch first.
  - `secrets-scan` passes the same `--disable-filter`, so a hook that rewrites the baseline (line numbers moved) does not add the gibberish filter back.
  - The Python templates call the devbox binary instead of `uv run`.
  - **Action:** run `/shared:update-service`, then `devbox run secrets-baseline`. The baseline is project-owned. Audit what it adds: hits the gibberish filter used to hide on some machines show up once. Then commit it. (#103)
- **Docs (074): a persistent Docker volume is the build cache on self-hosted runners.** `docs/self-hosted-runners.md` recommends one dind `/var/lib/docker` volume per runner set and explains why there is no registry cache (it uploads every layer on each main build). The trigger change is #107 above; spec 074 records both. (#104)
- **Feat (075): `cplat ship pr` enforces `devbox run ci`.** It runs the recipe before pushing and refuses while it is red, printing the tail; spec 075 records this together with #108. (#105)
- **Feat (076): ship carries a spec's gitops changes.**
  - Plans can have gitops tasks (`repo:`, `order: before-merge | after-release`, `files`, `apps`) and `human_steps`; `cplat spec check` validates them.
  - `cplat ship gitops prepare|pr <task>` opens each task as a draft PR during the build.
  - `ship land` merges the `before-merge` PRs before the service PR.
  - `ship deploy` merges the `after-release` PRs once dev runs the pin, then waits for every app they name. A SyncError stops the deploy.
  - The run ends with the human steps as a checklist.
  - The architect plans CRD field removals as expand/contract.
  - Validating Components against the service branch's CRD in gitops CI is the follow-up #110. (#106)

## [4.2.1] — 2026-10-22

**External Helm charts keep their release name.** Taking over a chart that already ran no longer fails with `spec.selector: field is immutable`. **Action:** `/shared:update-service` in gitops-apps with a `helm` external entry. No plugin changes.

- **Fix (069): external Helm charts keep their release name.** The chart Application sets `helm.releaseName` to the service name (`external.helm.releaseName` overrides it). Before, Argo named the release after the Application (`<svc>-<env>-chart`), which changes the chart's selector labels, so taking over a chart that already ran failed with `spec.selector: field is immutable`. **Action:** `/shared:update-service` in gitops-apps with a `helm` external entry, then `uv run scripts/render.py`.

## [4.2.0] — 2026-10-22

**From an approved spec to `dev`, unattended, on GitHub Free.** Approving a spec is the only step left for you:
- **`/svc:ship <NNN>`** plans, builds test-first, opens the PR, merges it once CI is green, and waits until `dev` runs it.
- **`cplat headless`** keeps starting fresh sessions until the run is done.
- **CI gates every merge in code**, so branch protection and auto-merge are not needed.
- **Also new:**
  - an `external` entry type for services the generator cannot express (CronJobs, volumes, Helm charts);
  - `cplat adopt` for repos that were not created from a template;
  - self-hosted CI runners set through repository variables.

**Action for existing products:**
1. Run `/plugin marketplace update`.
2. Run `/shared:update-service` in the gitops-app (pin-dev merge job, external entries) and in every service (CI runner variables).
3. Make sure Actions may open PRs in the gitops-app: `gh api -X PUT repos/<org>/<gitops>/actions/permissions/workflow -F can_approve_pull_request_reviews=true -f default_workflow_permissions=write`.
4. Open each repo interactively once before its first `cplat headless` run.

**Plugins:** svc 3.1.0, shared 0.12.0.

**Unattended delivery on GitHub Free** ([ADR-028](adr/028-unattended-delivery-without-branch-protection.md), [guide](unattended-delivery.md), from a [review of three lan repos](e2e/2026-10-22-review-unattended-delivery.md)). Approve a spec, then `/svc:ship <NNN>` plans, builds, opens the PR, merges it after green CI and waits until `dev` runs it, without branch protection or auto-merge. **Plugins:** svc 3.1.0, shared 0.12.0.

- **065 — merges wait for green CI without branch protection.** The gitops-app's `pin-dev` runs `ci.yml` (now also a reusable workflow with a `ref` input) on the pin branch and merges the pin PR only when it passed; a red CI comments the run and leaves the PR open. Where protection refuses the direct merge it falls back to auto-merge. `/shared:new-service` says what still guards merges on the free plan. **Action:** `/shared:update-service` in each gitops-app.
- **066 — unattended runs stop only when done.** A `Stop` hook in the shared plugin keeps an unfinished `/svc:ship` run going (next step, untraced criteria, red tests) until it is done, escalated (`cplat ship escalate`) or blocked 8 times.
- **067 — `/svc:ship <spec> [--no-merge]`.** Plan → build → `cplat ship pr` → `cplat ship land` (merge only when every reported check passed; red → log tails → fix loop, at most 3 rounds) → `cplat ship deploy` (the merged pin PR of the merge commit, optionally Argo `Synced/Healthy`). Resumable from the state in the git directory.
- **068 — done means verified.** `cplat spec set-status <id> done` needs `verification.md` with `**Result:** pass` (product specs excepted); `--unverified --reason` records an exception; `/svc:specs` shows `/svc:verify` for done specs without evidence.
- **069 — external services** ([ADR-029](adr/029-external-services.md)). A services.yaml entry with `external: {kustomize: <path>}` or `external: {helm: {repoURL, path, revision, imageTag}}` is wired into the environments and pinned like any service, so pin-dev, `/gitops:promote` and `/shared:status` cover services with CronJobs, volumes or charts. **Action:** `/shared:update-service` in each gitops-app (render.py, pin.py).
- **070 — `cplat headless "<prompt>"`.** Fresh `claude -p --permission-mode dontAsk` sessions until a ship run is done or escalated, `--quiet HH:MM-HH:MM`, a log, `summary.log` and a desktop notification.
- **071 — `cplat adopt --type <shape>`.** Brings a repo that was not created from a template onto the platform in one commit without overwriting its files.
- **Fix:** `/shared:update-service` works in a git worktree (it refused a `.git` file).

- **064 — self-hosted CI runners without editing workflows** ([guide](self-hosted-runners.md)). Every template job runs on `${{ vars.CI_RUNNER || 'ubuntu-latest' }}`, the devbox install step runs only on GitHub-hosted runners (self-hosted images ship devbox), and service `docker` jobs take their architecture matrix from `vars.CI_DOCKER_MATRIX` when it is set. Nothing changes for repositories without the variables. **To move a repository to self-hosted runners:** `/shared:update-service`, then `gh variable set CI_RUNNER --body <runner label>` (and `CI_DOCKER_MATRIX` for service shapes). On self-hosted runners the `docker` job no longer reads or writes the GitHub Actions cache (AC-064.5): exporting every layer over a home uplink cost 4–6 min per build.

## [4.1.0] — 2026-10-09

**Second end-to-end run, fixed.** A second feature on the existing todo product with v4.0.0 ([run log](e2e/2026-10-09-todo-second-feature.md)) found four high issues; this release fixes them (specs 060–063):
- **Updates keep your project's content.** The README and your own `devbox.json` recipes are no longer dropped.
- **Plans finished before v4 pass the checks again.**
- **`dev` follows `main`.** Every merge opens a pin PR to `sha-<7>` in the gitops-app, and it merges itself after CI ([ADR-027](adr/027-dev-follows-main-through-pin-prs.md)).
- **No more false alarms from `cplat spec test-diff`** on plan files.

**Action for existing products:** after `/plugin marketplace update`, run `/shared:update-service` in the gitops-app and in every service, then set the `GITOPS_TOKEN` secret in each service repo, using the command the update prints. Until then `dev` stays on its last pin, and the service's CI prints a notice saying why.

**Plugins:** svc 3.0.1, app 1.0.1, gitops 1.4.1, shared 0.11.1, web / svc-java / svc-go 0.2.5.

- **Fixes from end-to-end run 2** ([run log](e2e/2026-10-09-todo-second-feature.md), specs 060–063):
  - **060 — updates keep project content.** `README.md` is project-owned in every template (`_skip_if_exists`, checked by `shapes.py`); new repos still get it. `/shared:update-service` merges `devbox.json` instead of overwriting it: the template's recipes, packages and env vars win, the project's own are kept without reformatting, and the report lists kept entries and every replaced recipe with its old line.
  - **061 — completed plans pass.** The gitops-list and contract rules of specs 045 and 053 apply to `draft` and `in_progress` plans; `completed` and `abandoned` ones get one warning line. Errors name the exact heading line to add.
  - **062 — dev follows main** ([ADR-027](adr/027-dev-follows-main-through-pin-prs.md)). Service CI gets a `pin-dev` job that asks the gitops-app (`repository_dispatch`, secret `GITOPS_TOKEN`) to pin `dev` to `sha-<7>`. The gitops-app's new `pin-dev` workflow and `scripts/pin.py` open a pin PR that merges itself after CI. New gitops repos get auto-merge, new services print the token step, `/shared:update-service` names it for existing ones, and `/shared:status` shows open pin PRs. **Action for existing products:** update the gitops-app and every service, then set `GITOPS_TOKEN` in each service repo; until then `dev` stays on its last pin and CI prints a notice.
  - **063 — `cplat spec test-diff` only looks at test files** (the shape's `test_globs`, never `docs/` or `*.md`), so `plan.md` changes from `task-done` no longer fail it; `/svc:build` forbids treating a failure as a false alarm.

- **Field report: end-to-end run 2** ([run log](e2e/2026-10-09-todo-second-feature.md)): a second feature ("update a notice" → edit a todo's title) on the existing todo product with the released v4.0.0 — spec ambiguity caught as a question, both repos built test-first and verified, deployed and checked live; ~68 min active, $12.10. 17 findings, 4 high: v4's `plan.py` rejects completed pre-v4 plans, skeleton updates drop project `devbox.json` recipes (like the README, spec 060), `dev` never deploys new `latest` images, and `cplat spec test-diff` flags `plan.md`.

## [4.0.0] — 2026-10-08

**Spec-driven development.** A feature is now built from an approved spec ([ADR-026](adr/026-feature-specs.md)): `/svc:spec` writes `docs/specs/<NNN>-<slug>/spec.md` with numbered acceptance criteria and asks *you* its open questions; `/svc:plan` plans the approved spec; `/svc:build` writes failing tests from the criteria first, builds until they pass, has a reviewer verify every criterion and opens the PR. Products work the same way across repos with `/app:spec`, `/app:plan` and `/app:build`. Every check is the tested `cplat spec`; every generated repo checks its specs in CI.

**Breaking:** `/svc:plan-feature`, `/svc:build-feature`, `/app:build-feature`, `/app:run-plan` and `/app:plans` are replaced — the migration table is in the *svc 3.0.0 and app 1.0.0* entry below. After `/plugin marketplace update`, run `/shared:update-service` in each repo, and `/svc:specs migrate` where `docs/backlog.md` still holds `STORY-NNN` stories.

**Plugins:** svc 3.0.0, app 1.0.0, shared 0.11.0, gitops 1.4.0, web / svc-java / svc-go 0.2.4.

**Verified end to end:** a todo product (gitops-app, Python API with Postgres, Next.js web; public repos) went from an empty folder to a verified deployment in 60.5 min; the 17 issues that run found are fixed in this release ([run log](e2e/2026-10-08-todo-spec-driven.md)). Also in this release: `/shared:new-app`, `/shared:triage`, the `cplat` launcher, branch protection for new repos, and secret scans that actually scan in every template.

- **Docs for the release; `/gitops:compose set`** (gitops 1.4.0): the slash command now offers `set <service> [--env K=V] [--expose [HOST]] [--uses ADDON] [--replicas N]` (until now only `/app:build` could call `cplat compose set`). README, HOW-IT-WORKS, ADOPTING, USER-JOURNEY and AGENTS.md describe branch protection of new repos, the `specs` CI check, `cplat spec test-diff` and resume, `worktree.baseRef: "head"`, the gitops operations of product plans and the free local port; the AGENTS.md plan example shows the current format. The website's *Ship a product* scenario starts with `/shared:new-app` and the spec-first product flow, and the [end-to-end run log](e2e/2026-10-08-todo-spec-driven.md) is published under Reference. Leftover "prefix" wording from the `cplat` launcher change removed from three commands.

- **Fixes from the todo end-to-end run, waves 4–5** (specs 051, 052): when `gh pr create` is not allowed (headless, untrusted workspace, declined), `/svc:build`, `/svc:quick-task`, `/svc:fix-bug` and `/app:build` push the branch, write `.git/PR_BODY.md` and end with the exact `gh pr create` command, one per repo for `/app:build` (051). A repo spec sliced from a product plan lists under *Provided by the product* the env variables, addons (with their env names from the addon contract) and exposure the gitops entry wires for it, and `/svc:build` asks only for wiring that is missing (052). All 17 issues of the run are fixed (specs 043–059 `done`).

- **Fixes from the todo end-to-end run, wave 3** (specs 048, 050): new `cplat spec test-diff <red-commit> [files]` tells formatting from real changes in acceptance tests (Python by AST with sorted imports, other languages by whitespace-free text, criterion ids must stay); `/svc:build` runs it after every `lint-fix` and stops only on a real change, so lint no longer blocks a build and tests are never quietly weakened (048). `/app:plan` pushes the spec branch and opens its PR, and `/app:build` warns when the plan on `origin/main` differs from the local one (050).

- **Fixes from the todo end-to-end run, wave 2** (specs 046, 047, 053, 054): `/app:build` runs its repo agents as foreground calls, so headless runs no longer lose them after 600 s, and `docs/ADOPTING.md` has an *Unattended runs* section (046). `/svc:build` resumes an interrupted build: stale staged files are unstaged, the leftover work is committed as `wip(<task>): interrupted` and redone, and the PR asks for a squash merge (047). `plan-check` requires `### Errors` and `### Timeouts` in the contract of every multi-repo plan, so repo specs stop asking the same questions (053). `/shared:new-service` and `/shared:new-app` protect `main` with the shape's CI checks (new `ci_checks` per shape in `shapes.yml`, validated against the workflow job names; no review requirement; a warning with the manual command where the plan does not allow protection) (054).

- **Fixes from the todo end-to-end run, wave 1** (specs 043–045, 049, 055–059; [run log](e2e/2026-10-08-todo-spec-driven.md)):
  - **Templates:** service-python's `tracing.py`/`test_tracing.py` pass the template's own ruff rules (generated repos were red on `main`); platform CI now lints, type-checks and tests the rendered Python templates (043). Python templates exclude `docs/` from ruff, so spec code examples never fail CI (049). Every template sets `worktree.baseRef: "head"` so parallel coders start from the feature branch; `shapes.py check` requires it (044). Template workflows use the platform's action pins, enforced by `pin-actions.py --check`, and one Dependabot group updates all of them (055). `cluster-up` moves to the next free port when 8088 is taken (056). `spec-check` says exactly what happened (057).
  - **Security:** the secrets baselines of gitops-app, service-go, service-java and web-nextjs enabled **no** detect-secrets plugins (the scan checked nothing), library-python only 4; all templates now use the full default set (059). The security agent groups unfixable base-image CVEs into one line (059).
  - **Multi-repo:** new `cplat compose set <service> [--env K=V] [--expose [HOST]] [--uses ADDON] [--replicas N]` changes a composed service; the gitops-app entry of a product plan carries structured `gitops:` operations validated by `plan-check`, and `/app:build` runs them itself and marks the PR *merge first* (045, ADR-011 amended).
  - **Specs:** criteria stay environment-neutral (056); the `spec-format` skill is hidden from the `/` menu (058); `cplat spec trace` no longer counts `__pycache__` files as tests (found while verifying).

- **End-to-end run of the spec-driven platform** ([run log](e2e/2026-10-08-todo-spec-driven.md)): a todo product (gitops-app, Python API, Next.js web; public repos) went from an empty folder to a verified deployment on a local cluster in 60.5 min with PRs #77–#81: product spec with answered questions, per-repo spec slices, failing acceptance tests first, 18/18 and 25/25 criteria verified (the reviewer caught one real gap), resume after interruptions, Postgres persistence checked live. 17 issues logged with workarounds; the blocking ones: the service-python template fails its own lint (platform CI does not lint Python templates), parallel worktrees start from `main` instead of the feature branch, and `/app:build` has no route for the gitops-app repo entry the planner adds.

- **`cplat` on the PATH; the platform runs its own spec workflow** ([ADR-026](adr/026-feature-specs.md), spec 042; shared 0.11.0, gitops 1.3.4): the shared plugin ships `bin/cplat`, so the ~300-character fetch-and-clone line is gone from all 24 commands. `cplat` runs the platform script from the installed marketplace checkout, i.e. the version your plugins came from, **without network**; `CPLAT_PLATFORM` (local checkout) and `CPLAT_REF` (a tag, used by `--ref`) override it, and only a missing checkout falls back to fetching `main`. `/shared:doctor` reports which copy ran. claude.ai and Cowork do not install plugins with `bin/`; the platform targets the CLI and desktop app. This repo's backlog was migrated with `cplat spec migrate` into `docs/specs/001…042` (numbers kept, links rewritten, `STORY-036` superseded); platform changes now start with `/svc:spec`. `migrate` maps free-text legacy statuses (`done (superseded …)`, `partial`, `planned`).

- **Spec contract in every template** ([ADR-026](adr/026-feature-specs.md), [STORY-041](backlog.md)): every template seeds `docs/specs/README.md` (formats, lifecycle, rules) and lists `docs/specs/**` as project-owned. A new warn-only `specs` workflow and `devbox run spec-check` run `scripts/spec-check.sh`, which fetches the platform at the repo's own version (`ref:` in `.platform-version`, a release tag is cached) and runs the new `cplat spec ci`: every spec and plan valid, every criterion of a building or done spec named by a test, as GitHub annotations; `SPEC_CHECK_STRICT=1` turns warnings into a failure (planned default in the next major). `shapes.py check` requires the files, the recipe and the `/svc:spec` (gitops-app: `/app:spec`) rule. Existing repos get the workflow, script and recipe with `/shared:update-service`; `docs/specs/` appears with their first spec.

- **BREAKING — svc 3.0.0 and app 1.0.0: spec → plan → build → verify** ([ADR-026](adr/026-feature-specs.md), [STORY-038](backlog.md), [STORY-039](backlog.md), [STORY-040](backlog.md); app 1.0.0, shared 0.10.0, web/svc-java/svc-go 0.2.4). A feature is a folder `docs/specs/<NNN>-<slug>/` and is built only from an approved spec:
  - `/svc:spec <desc>` — the product-manager writes `spec.md` (acceptance criteria `AC-<NNN>.<n>`, non-goals, open questions); the command asks **you** each open question, folds the answers in and asks for approval. `/svc:spec approve <id>`, `/svc:spec --amend <id> <change>`, `/svc:spec --from-plan <plan> <repo-id>` (multi-repo).
  - `/svc:plan <id>` — the architect writes `design.md` (contract) and `plan.md` (tasks that `cover` criteria); refused for unapproved specs; `cplat spec check` validates coverage, cycles, parallel file overlap and spec drift.
  - `/svc:build <id>` — the tester writes failing, criterion-tagged acceptance tests first; coders (parallel worktrees) work until they pass and never weaken them; quality ‖ tester ‖ security; the new read-only **reviewer** checks every criterion and writes `verification.md`; image; PR listing every criterion. Tasks are marked done as they merge, so a re-run resumes.
  - `/svc:verify [<id>]` (reviewer only, no code changes) and `/svc:specs [--all|index|migrate]` (status with the next command, backlog table, legacy migration).
  - New `svc:spec-format` skill holds every format; product-manager (opus, shape-agnostic) returns open questions instead of guessing; architect, testers (acceptance mode) and coders updated in all four code plugins. `/svc:quick-task` and `/svc:fix-bug` stop when a change would contradict a criterion.
  - **app 1.0.0**: `/app:spec` writes the product spec in the gitops-app repo; `/app:plan` has the planner assign every product criterion to a repo (`acs:` per repo, `spec:` in the plan, ADR-011 amended; `plan-check` refuses an unassigned criterion) with the contract between them; `/app:build` builds every ready repo in parallel, each through its own spec slice; `/app:specs` tracks progress. `cplat spec new --from-plan <plan> <repo>` writes that slice deterministically (product problem, assigned criteria verbatim, contract, `parent:`). `/shared:triage` folds features into specs (`Tracked as spec <id>`). Bootstrap next steps, templates' `CLAUDE.md` and the seeded `docs/backlog.md` (now a generated spec index) follow.
  - `docs/AGENTS.md` fixed (product-manager model, gitops commands that have no agent) and tested against the agent files.

  **Migration**

  | Before (svc 2.x) | Now (svc 3.0) |
  |---|---|
  | `/svc:plan-feature <desc>` | `/svc:spec <desc>` → answer, approve → `/svc:plan <id>` |
  | `/svc:build-feature --plan docs/plan/<slug>.md` | `/svc:build <id>` |
  | `/svc:build-feature <desc>` (one step) | `/svc:spec` → `/svc:plan` → `/svc:build` (no one-step path: a build needs an approved spec) |
  | `/svc:build-feature --no-pm <precise request>` | `/svc:spec <precise request>` (few or no questions), approve, plan, build |
  | `/svc:build-feature --from-plan <plan> <repo>` | `/svc:spec --from-plan <plan> <repo>` → `/svc:plan` → `/svc:build` |
  | `/app:build-feature <desc>` | `/app:spec <desc>` → answer, approve → `/app:plan <id>` |
  | `/app:run-plan <slug>` | `/app:build <id>` |
  | `/app:plans list\|show\|start\|done\|abandon` | `/app:specs [--all\|show\|done\|abandon]` (`start` happens in `/app:build`) |
  | multi-repo plan with free-text `arguments` per repo | `spec:` + `acs:` per repo (old plans stay valid) |
  | `STORY-NNN` in `docs/backlog.md`, plans in `docs/plan/` | `docs/specs/<NNN>-<slug>/`; `/svc:specs migrate` converts existing stories (numbers kept) |

  Update the plugins (`/plugin marketplace update`), then in each repo run `/shared:update-service` for the new `CLAUDE.md` rule. Repos with stories in `docs/backlog.md` run `/svc:specs migrate`; the project-owned backlog is never overwritten by the update.

- **`cplat spec`** ([ADR-026](adr/026-feature-specs.md), [STORY-037](backlog.md)): the deterministic core for spec-driven development. Feature specs live in `docs/specs/<NNN>-<slug>/` (`spec.md`, `plan.md`, …) with acceptance criteria `AC-<NNN>.<n>`. `new`, `check [--require STATUS]` (criteria ids, shape, plan coverage, cycles, parallel file overlap, drift via `spec_hash`), `approve` (refused with open questions), `set-status`, `task-done`, `hash`, `trace` (every criterion named by a test, via the new `test_globs` per shape in `shapes.yml`), `index` (table in `docs/backlog.md`), `list`, `migrate` (legacy `STORY-NNN` stories → spec folders, dry run by default). No command uses it yet; the renamed `/svc:spec|plan|build|verify` commands follow in svc 3.0 (STORY-038 to STORY-042).

- **`/shared:triage`** ([ADR-025](adr/025-issue-triage.md), [STORY-035](backlog.md); shared 0.9.0, svc 2.2.1, `cplat triage`): reads new GitHub issues, proposes a class for each (`bug`, `small-change`, `feature`, `question`, `duplicate`, `wontfix`, `needs-info`), asks you at most three questions per issue and, with your OK, the reporter, then routes: features become `STORY-NNN` with `Tracks: #N` (and a `Tracked as STORY-NNN` comment), bugs go to `/svc:fix-bug`, small changes to `/svc:quick-task`. Labels and comments only after confirmation; issues are never closed; issue text is redacted, fenced and treated as untrusted. Every template ships issue forms (`triage` label, required fields); `shapes.py check` requires them. Existing repos pick the forms up only by copying them; the command works without. The product-manager agent's triage section now points to the command.

- **Spec-driven bootstrap** ([ADR-024](adr/024-spec-driven-bootstrap.md), [STORY-034](backlog.md); svc 2.2.0, shared 0.8.1): creating a service, library, web app or product now leads into planning. The *Next* steps of `/shared:new-service` and `/shared:new-app` start with `/svc:plan-feature "<description>"` (gitops-app and products: `/app:build-feature`). New `/svc:build-feature --plan <path>` builds a reviewed plan without planning again (validates the YAML block, the shape and the story ids). Stories are `STORY-NNN`, plans list `stories:`, the PR names them. Every template seeds `docs/backlog.md` and `docs/plan/` (project-owned) and a `### Spec first` section in `CLAUDE.md`; `shapes.py check` requires both. Existing repos get the `CLAUDE.md` rule with `/shared:update-service`.

- **`/shared:new-app <app.yml>`** (shared plugin 0.8.0, `cplat new-app`, [STORY-033](backlog.md)): creates the gitops-app repo and every component repo of a product from a manifest (`app`, optional `org`/`visibility`, `components` with `name`, `description`, `shape`, optional `data`), then opens one `compose add` pull request for the deployable ones. Each repo goes through the same code as `/shared:new-service`. Creation order is computed (gitops-app, libraries, services, web), validation and `gh repo view` checks run before anything is created (also in `--dry-run`), a failure midway lists the repos that exist and `--resume` continues; nothing is rolled back. Replaces the 6 `new-service` + 4 `compose` commands of the end-to-end scenario.

## [3.2.0] — 2026-10-07

Addresses issue #56 ("Improve performance") and the leftovers of the project-management sample.

- **Work starts right away.** `new-service` next steps, `/shared:new-service`, `/svc:build-feature` and the user journey now say that development starts on a feature branch immediately; nothing waits for the bootstrap CI on `main` (#56, idea 3).
- **Parallel multi-repo execution.** New `/app:run-plan <slug>` (app plugin 0.2.0, [ADR-023](adr/023-parallel-plan-execution.md)): builds every repo whose dependencies are done in parallel, one agent per repo, ends at open PRs, merges only on your word, never pins images. `plan.py ready` computes the wave; the planner writes a `## Contract` section so a backend and its UI can start together (#56, idea 1).
- **Template pins stay current.** Weekly `bump-template-pins` workflow and `scripts/bump_template_pins.py`: renders `service-java`, `web-nextjs` and `service-go`, bumps the rendered manifest (minor/patch), copies literal unique line changes back into the Jinja source and re-renders to verify. Needs a `BUMP_TOKEN` secret for CI to start on the bot's PR (#56, idea 2).
- **k9s in the gitops project**: `k9s` in the devbox and `devbox run cluster-ui` (clear error with the fix when the cluster is not running).
- **Java services wait for their database** at startup (Hikari `initialization-fail-timeout`) instead of crash-looping while PostgreSQL initialises.

- **k9s in the gitops project**: `k9s` is part of the gitops-app devbox and `devbox run cluster-ui` opens it on the local cluster in the `<app>-dev` namespace (clear error with the fix when the cluster is not running). `cluster-up` mentions it when it finishes. Existing projects get it with `/shared:update-service`.

## [3.1.0] — 2026-10-07

Found and fixed while building the project-management sample (`pm-gitops`, `pm-backend`, `pm-web-ui`) end to end. New options and flags only; nothing breaking.

- **CI re-checks a pull request when its title is edited** (all templates and the platform itself): the `pr-title` check ran only on open/push/reopen, so correcting a rejected title never turned it green; a title edit now re-runs CI in its own concurrency group, so it cannot cancel a running build.

- **Worked example** "project management app" on the docs site: Spring Boot + Next.js + PostgreSQL built and run end to end with the platform's commands (also a findings list).

### Database support in the Java template (found while building the project-management sample)

- **service-java `needs_database`** (default false; `/shared:new-service ... --type service-java --data needs_database=true`): Spring Data JPA, Bean Validation, Flyway and the PostgreSQL driver; `application.yml` reads the platform's **`PG*` variables** (the postgres addon injects them; defaults match `devbox run db-up`) and the password never travels inside a URL; Hibernate only validates (`ddl-auto: validate`), the schema belongs to Flyway (`src/main/resources/db/migration`); readiness includes the database; Testcontainers PostgreSQL for the generated tests (Docker needed); `db-up` recipe, env-var docs and CLAUDE.md section. The CI smoke job has a database variant that starts a real PostgreSQL next to the image. Before, a Java service could not use the postgres addon without hand-written wiring.

### UX fixes found while building the project-management sample

- **`/shared:new-service --public`** (or `--visibility public`): create the GitHub repository public instead of the hard-coded private one; the preview says PUBLIC or PRIVATE before anything is created.
- **`/shared:new-service --data KEY=VALUE`**: set template options at creation (for example `needs_observability=false`); the keys are validated against the template's own `copier.yml` and an unknown one lists the valid options. Before, options could only be changed afterwards with `update-service --data`.
- **`/gitops:compose add <svc> --secret-ref NAME`**: expose an existing Secret (for example the one generated for another service) to a service. `secretRefs` was previously impossible to set from the CLI.
- **`devbox run cluster-up` checks the host ports first**: a busy `LOCAL_HTTP_PORT` (or `REGISTRY_PORT`) stops the script before anything is created, names the program that holds the port and suggests a free one; `LOCAL_HTTP_PORT=auto` picks the first free port from 8088.
- Plugins: shared 0.7.3, gitops 1.3.3.

## [3.0.3] — 2026-10-07

### Fixed

- **The image publish failed on arm64 in every generated service and web repo that has the scan step (since 2.1.0).** The per-architecture jobs scan the digest they just pushed with Trivy, which resolves a digest to the host platform (linux/amd64) by default. On the arm64 job it found no matching image ("no child with platform linux/amd64 in index"), failed, and the multi-arch manifest and the `latest` / `sha-*` / version tags were never published. Both Trivy steps now set `TRIVY_PLATFORM: linux/${{ matrix.arch }}`. Pull-request runs never reach this step (it only runs when publishing), so it was invisible to the smoke tests; it surfaced when the platform's todo test application was migrated. A static test now asserts the setting in all four templates. **Existing repos: run `/shared:update-service` and merge**, then check that the next `main` build publishes the manifest.

## [3.0.2] — 2026-10-07

### Fixed

- **web-nextjs: `package.json` is now project-owned** (`_skip_if_exists`), like `pom.xml`, `go.mod` and `pyproject.toml` in the other templates. Until now `/shared:update-service` overwrote it: it silently **reverted dependency versions** (for example a Dependabot bump of TypeScript, which then failed CI with a frozen-lockfile mismatch) and **removed dependencies the project had added**. If you updated a web repo with an earlier release, check `git diff HEAD~1 -- package.json` on the update branch before merging and restore your dependencies (`git checkout HEAD~1 -- package.json pnpm-lock.yaml`). A test now asserts that every template protects its dependency manifest. Found while migrating the platform's own todo web app.

## [3.0.1] — 2026-10-07

### Fixed

- **`/shared:update-service` no longer adds starter files to project-owned paths.** The templates mark `app/**`, `tests/**`, `e2e/**`, `docs/adr/**`, `public/**` and a few docs as `_skip_if_exists` (never overwritten), but copier still *creates* files that are missing there. Since 2.2.0 an update of an existing web app therefore added the new starter UI (`app/globals.css`, `app/_components/*`, `app/not-found.tsx`, `app/error.tsx`, `app/icon.svg`) and a `tests/layout.test.tsx` that asserts a layout the app does not have, which would fail its CI. Updates now remove new files in those paths and say so in the report. **If you already ran an update on a web repo with 2.2.0 or 3.0.0**, delete those files if you do not use the starter UI (`git rm -r app/_components app/globals.css app/not-found.tsx app/error.tsx app/icon.svg tests/layout.test.tsx`). Found while migrating the platform's own test application to the new marketplace.

## [3.0.0] — 2026-10-07

**The project is now `sdlc-foundry`** (formerly *claude-platform*), an agentic SDLC platform. This is a breaking release because the plugin marketplace id changed; nothing else in how you work changes (slash commands keep their names).

### Breaking changes and migration

| What | Before | Now |
|---|---|---|
| Repository | `ika100/claude-platform` (GitHub redirects it) | `ika100/sdlc-foundry` |
| Plugin marketplace id | `ika100-claude` | `sdlc-foundry`, so plugins install as `shared@sdlc-foundry` |
| Documentation site | `ika100.github.io/claude-platform` (gone) | <https://ika100.github.io/sdlc-foundry/> |
| Commits | no sign-off | DCO: `git commit -s` (see CONTRIBUTING) |

**To migrate** (once per machine, in Claude Code):

```text
/plugin marketplace remove ika100-claude
/plugin marketplace add ika100/sdlc-foundry
/plugin install shared@sdlc-foundry        # and svc, gitops, web, svc-java, svc-go, app as you use them
```

then **restart Claude Code**, and in every repository generated from the templates run `/shared:update-service` (it rewrites `.claude/settings.json` and `_src_path` in `.copier-answers.yml`; review the branch it creates). `/shared:doctor` detects plugins still installed under the old marketplace and prints these steps.

### Renamed to sdlc-foundry (breaking), DCO sign-off

- **The project is now `sdlc-foundry`** (formerly *claude-platform*): repository `ika100/sdlc-foundry`, documentation at <https://ika100.github.io/sdlc-foundry/>, and the plugin marketplace id `sdlc-foundry` (was `ika100-claude`), so plugins install as `shared@sdlc-foundry`. The old name contained a third-party trademark and described only part of the scope: this is an agentic SDLC platform. GitHub redirects the old repository URL; the old Pages URL is gone. **Slash commands do not change** (`/svc`, `/gitops`, `/shared`, `/app`, `/web`, `/svc-java`, `/svc-go`).
- **Migration**: `/plugin marketplace remove ika100-claude`, `/plugin marketplace add ika100/sdlc-foundry`, `/plugin install <name>@sdlc-foundry` for each plugin, restart Claude Code; in every generated repo run `/shared:update-service` (the template-owned `.claude/settings.json` and the `_src_path` in `.copier-answers.yml` are rewritten; a regression test covers a repository generated before the rename). `/shared:doctor` detects plugins still installed under the old marketplace and prints these steps.
- **DCO**: every commit of a pull request needs a `Signed-off-by` trailer (`git commit -s`), enforced by the `DCO sign-off` CI job (`scripts/check-dco.py`, bots exempt). See CONTRIBUTING.
- Dependabot's grouped PR titles exceed the title limit, so the `pr-title` check skips Dependabot PRs. A naming guard test keeps the old names out of the tree. Plugins: shared 0.7.2, svc 2.1.2, gitops 1.3.2, web, svc-java and svc-go 0.2.3, app 0.1.4.

## [2.2.0] — 2026-10-07

The platform is now an **open-source project with a documentation site**: <https://ika100.github.io/claude-platform/> (vision, problem statement, client value, usage scenarios, user documentation). It also gets a feedback loop for problems found in the field, a designed starter UI for new web services, and a leaner CI. No breaking changes.

### Upgrading from 2.1.x

- **Plugins**: `claude plugin marketplace update ika100-claude`, then `claude plugin update <name>@ika100-claude` for each installed plugin, then **restart Claude Code** (a running session keeps the old prompts). You get `/shared:report-issue` and the escalation line in every agent and command (shared 0.7.1, svc 2.1.1, gitops 1.3.1, web, svc-java and svc-go 0.2.2, app 0.1.3).
- **Generated repos**: run `/shared:update-service` for pull requests with the new skeleton: `concurrency` that cancels superseded PR runs, monthly grouped Dependabot, the `org.opencontainers.image.source` label in Dockerfiles (links the GHCR package to the repository), `git init -b main` for new repos, and for web repos the test-setup cleanup. **Existing web apps keep their own UI** (`app/**` is project-owned); new web services get the designed starter UI.
- **Forks and contributors**: `main` is protected and the single required status is `ci-success`; see `CONTRIBUTING.md` (new) and run `scripts/ci-local.sh` for the cheap checks.

### Web template: a designed starter UI

- **web-nextjs** now ships a real design instead of a bare heading: plain-CSS design tokens (`app/globals.css`), automatic light/dark themes, fluid typography, a sticky header with brand mark, a hero with gradient headline and actions, a responsive "what's included" card grid, numbered getting-started steps, a branded 404 and error boundary, a favicon, `themeColor`/`viewport` metadata, a skip link, visible focus styles and reduced-motion support. No new dependencies, no network fonts (Docker builds stay reproducible).
- Components live in `app/_components/`; tests cover every component (15 tests, 100% line coverage) and the Playwright smoke test now checks landmarks, the 404 page and a 375px viewport without horizontal scroll. `vitest.setup.ts` cleans up after each test (without it, repeated `render()` calls accumulate).
- Existing services are unaffected (`app/**` is project-owned); new web services get the design.
- e2e: log checks no longer fail intermittently under `pipefail` (`kubectl logs | grep -q` could die of SIGPIPE).

### Documentation site

- **GitHub Pages site** at <https://ika100.github.io/claude-platform/> (Astro Starlight, no analytics, no third-party requests, full-text search): vision, problem statement, client value by role with measured evidence and honest limits, seven usage scenarios, get started, concepts, and the user documentation. Guides, ADRs, the changelog and community pages are synced from the repository's Markdown; the command, shape, configuration and CLI reference pages are generated from the code, so they cannot drift. Built and link-checked in CI (`site` job, part of `ci-success`), published by `pages.yml`; Dependabot covers its npm dependencies.
- `docs/USER-JOURNEY.md` refreshed: a chapter for secrets, Postgres, observability and guard rails, `doctor`/`status`/`report-issue`, and honest limits that match the tested-script design.

### Open source

- **Public repository** under the Apache License 2.0 (`LICENSE`, `NOTICE`), with a contributing guide, Code of Conduct (Contributor Covenant 2.1), security policy (private vulnerability reporting), support guide, CODEOWNERS and a PR template. The three todo test repositories are public too.
- **Legal hygiene**: `THIRD_PARTY_NOTICES.md` and `LICENSES/` (Apache-2.0, CC-BY-4.0, ISC); the web template's icon paths are adapted from Lucide, so `icons.tsx` now carries Lucide's ISC notice (which travels into every generated web app); trademark/affiliation and no-warranty disclaimers, a privacy and no-telemetry statement and an AI-assistance disclosure in the README; the repository is **REUSE 3.3 compliant** (`REUSE.toml`, `reuse lint` in CI) so every file has machine-readable license and copyright data.
- **Repository protection**: `main` requires a pull request and the `ci-success` status, linear history, no force-push or deletion; `v*` tags are immutable; secret scanning with push protection, Dependabot alerts and security updates, CodeQL, and read-only Actions tokens with approval for outside contributors' workflows.
- A pre-publication secret scan (gitleaks over the full history of all four repositories, detect-secrets, issue/PR text and run logs) found no credentials.
- The `/shared:report-issue` command now warns that issues on this repository are public (shared 0.7.1).

### CI usage cut, link check, local CI

- **Platform CI** only runs what a change needs: a `changes` job (plain `git diff`, no third-party action) gates the template smoke jobs and the cplat tests; docs-only pull requests run the validation jobs only (about 2 minutes instead of about 25). Superseded runs of the same PR are cancelled. A final `ci-success` job aggregates everything and is the single required status for branch protection (skipped jobs count as passed; matrix jobs would otherwise block merges forever). The e2e workflow is path-filtered, nightly and cancels superseded PR runs.
- **Dependabot** is monthly and grouped (Actions together; minor and patch together per language ecosystem) in the platform repository and in every template, so a month of updates is a handful of PRs instead of 16; security updates still arrive immediately.
- **Generated repos** cancel superseded PR runs (`concurrency` in every `ci.yml`).
- `scripts/check-links.py` (relative Markdown links, in CI) and `scripts/ci-local.sh` / `devbox run ci-local` (the cheap CI checks locally; `--render` also renders every template).

### Feedback loop and fixes for the old issues

- **`/shared:report-issue`** (`cplat feedback`): when a step fails because a platform template, script or command misbehaves, every agent and command now tells Claude to stop, summarize and offer to file an issue. The draft carries platform/plugin versions, shape, OS and tool availability plus the error tail, with tokens, passwords, e-mail addresses and home-directory names removed; it is shown to you and filed through `gh` only after your OK (a prefilled browser link without `gh`). An unexpected `cplat` crash prints the same pointer. Issue templates (`bug_report`, `feedback`) and labels added; README documents it.
- **Old issues triaged**: #3 (invalid `team: "@org"` label), #7 (`commonLabels`) and #6 (GHCR pull path for local k3d) are obsolete since v2 (no service-level manifests; `cluster-up` creates the pull secret, `doctor` checks `read:packages`). #4: copier tasks now `git init -b main` (the CLI already renamed to `main`). #5: generated Dockerfiles carry `org.opencontainers.image.source` (links the GHCR package to the repo, so CI can push) and ADOPTING has a Troubleshooting section. #8: `/svc:quick-task` PR body no longer lists an unchecked security box; it says what was not run.
- web-nextjs `dependabot.yml` ignores major bumps of the `node` Docker image and `@types/node` (ADR-005: the Node LTS major is bumped deliberately; the bot proposed Node 25 and `@types/node` 26 against a Node 24 image).
- Plugins: shared 0.7.0 (new command), svc 2.1.1, gitops 1.3.1, web/svc-java/svc-go 0.2.2, app 0.1.3 (escalation line in every agent and command).

## [2.1.0] — 2026-10-07

Everything the GitOps repo needs around your services, still declared in one place and rendered by `render.py`: secrets, a Postgres addon, OpenTelemetry observability, Kyverno guard rails, and a hardened CI supply chain. No breaking changes.

### Upgrading from 2.0.x

- **Generated repos**: run `/shared:update-service` (gitops-app: new `render.py`, `local-cluster.sh`, `check-policies.sh`; Python services: standard OpenTelemetry variables; all service/web repos: SHA-pinned actions, scan + SBOM, Dependabot). Nothing changes behaviour until you use a feature.
- **New plugin commands** (restart Claude Code after `claude plugin update`): `/gitops:secret`, `/gitops:addon`; `/gitops:compose` gains `--generate`, `--secret`, `--uses`.
- **Cluster prerequisites only for features you turn on**: External Secrets Operator (`secrets:`), CloudNativePG (`addons.postgres`), Kyverno (`policies:`); `devbox run cluster-up` installs them locally, real clusters need them installed by their owner. OpenTelemetry needs no operator.
- Local credentials: `cluster-up` accepts `REPO_TOKEN` and `PULL_TOKEN` for least-privilege cluster credentials.

### Kyverno guard rails (Phase G, slice 6, ADR-022)

- **`policies:` in `app.yaml`** (opt-in) renders a namespaced CEL `NamespacedValidatingPolicy` per environment with the platform's conventions (numeric non-root, read-only filesystem, no escalation, dropped capabilities, no privileged/host access, requests + memory limit, `part-of` label, allowed registries, no `:latest` outside dev). Audit in dev/staging and Enforce in prod by default; per environment `Audit | Enforce | Off`.
- **Checked before merge**: `devbox run validate` / CI evaluate the rendered overlays and addons offline with the Kyverno CLI (`scripts/check-policies.sh`); the CI downloads the CLI with a pinned checksum.
- `cluster-up` installs Kyverno when `policies:` is declared (`WITH_KYVERNO` overrides); `doctor` checks it. e2e runs the whole stack under `Enforce` and proves a violating Deployment is denied.

### Observability: OpenTelemetry base, optional UI stack (Phase G, slice 5, ADR-021)

- **`addons.observability`** renders an OpenTelemetry Collector per environment (OTLP in, a Prometheus scrape job per service with a `metrics:` path, optional OTLP/HTTP export via `exportTo` + `headersSecret`) and injects the standard `OTEL_*` variables into every service. No operator, no CRDs; works with any OTLP backend.
- **`ui: lgtm`** (optional): `cluster-up` installs Grafana, Tempo, Loki and Prometheus as a shared dev stack at `http://grafana.localhost:8088`. Dev/demo only.
- `shapes.yml` runtime gains `metrics`; `compose add` writes it into `services.yaml`. **service-python** now configures tracing from the standard OTel variables (legacy `OTLP_ENDPOINT` still works) and ships tracing tests; run `/shared:update-service` in Python services.
- `/gitops:addon add observability [--ui lgtm | --export-to URL]`; `doctor` and `status` know the addon. Config addons are pruned, databases never (separate ApplicationSets).

### Addons: Postgres (Phase G, slice 4, ADR-020)

- **`addons:` in `app.yaml` + `uses: [postgres]` on a service**: a CloudNativePG `Cluster` per environment (sizing as scalars or per-env maps) and `DATABASE_URL` / `PG*` injected from the operator's Secret (never in git). The contract, not the implementation, is what services see.
- **`/gitops:addon add|remove|list`** (`cplat addon`), **`compose add --uses postgres`**; `doctor` checks the operator, `status` shows the addon's Argo health. Removing an addon never deletes the data (`prune: false`).
- **`cluster-up` installs CloudNativePG** when `addons.postgres` is declared (`WITH_CNPG=0/1` overrides). e2e proves a real connection with the generated credentials.
- gitops plugin 1.2.0.

### Supply chain (Phase G, slice 3, ADR-019)

- **All GitHub Actions pinned by commit SHA** (91 references, platform and templates) with `scripts/pin-actions.py`; `--check` runs in platform CI. Every generated repo (incl. gitops-app and library-python) gets Dependabot for Actions, which keeps the pins current.
- **Least-privilege workflows**: top-level `permissions: contents: read` everywhere; `packages: write` only on the image jobs.
- **Image scan + SBOM** in the service/web CI: Trivy scans each pushed architecture (fixable HIGH/CRITICAL; blocks `v*.*.*` releases, reports on main) and a CycloneDX SBOM is kept for 90 days.
- **`cluster-up` credential split**: `REPO_TOKEN` (Contents: read) for ArgoCD and `PULL_TOKEN` (read:packages) for GHCR instead of one broad token.

### Secrets with External Secrets Operator (Phase G, slice 2, ADR-018)

- **`secrets:` in `services.yaml`**: `generate: [KEY…]` has ESO create random values in the cluster once per environment (DB passwords, signing keys); `remote: {keys: […]}` reads from a SecretStore (`app.yaml` `secretStore`). Rendered as `ExternalSecret` (+ `Password` generator) and wired into the pod via `envFrom`. Secret values never enter git; secret-looking keys with a value in `env:` are rejected.
- **`devbox run cluster-up` installs ESO** (k3s `HelmChart`, chart 2.12.0) and a `platform-secrets` store over the `secrets-store` namespace; `WITH_ESO=0` skips it.
- **`cplat compose add … --generate NAME=KEY,KEY --secret NAME=KEY`** and **`/gitops:secret set|list`** (`cplat secret`); values come from a hidden prompt or stdin. e2e test covers generated, stable and remote secrets.
- gitops plugin 1.1.0.

### Token efficiency and consistency (Phase G, slice 1)

- **Always-on cost −28%**: the 41 agent/command descriptions (loaded into every session) are tightened from 10.8 KB to 6.3 KB, ≈ **−1.1k tokens** of the ≈ 3.95k always-on total, keeping what routing needs (what it does, when to use it, usage line). `shapes.py check` now enforces valid front matter and a 260-character cap, and fixes seven descriptions that were not valid YAML (unquoted `: `).
- **Model tiering**: `product-manager` runs on sonnet (structured story writing); `architect` and the `app` planner stay on opus (decomposition and design decisions).
- **`/svc:build-feature --no-pm`** skips the product-manager phase for precise requests.

## [2.0.0] — 2026-10-07

**v2: the GitOps repo owns every Kubernetes manifest; services ship an image.** Driven by the end-to-end todo-app test (see [ADR-017](adr/017-gitops-owns-manifests.md) and [BASELINES](BASELINES.md)). Plugin versions: svc 2.0.0, shared 0.6.0, gitops 1.0.0, web 0.2.0, svc-java 0.2.0, svc-go 0.2.0, app 0.1.1, shapes unchanged.

### Breaking changes — migration: [ADOPTING → Migrating from v1 to v2](ADOPTING.md#migrating-from-platform-v1-to-v2-services-no-longer-ship-kubernetes-manifests)

- **Service templates ship no `k8s/`**, no `k3d`/`kubectl`/`k9s`, no `deploy`/`deploy-check`, no `owner_label`. `shapes.py check` forbids `k8s/` in them.
- **gitops-app generates manifests** (`deployment.yaml`, `service.yaml`, `httproute.yaml`, `kustomization.yaml`) from a richer `services.yaml` entry (port, probes, user, volumes, env, secretRefs, replicas, resources, expose, environments) — no remote Kustomize bases. v1 entries (`path:`) are rejected with a pointer to the migration.
- **New services start in `dev` only**; `/gitops:promote` adds `staging`, then `prod`. Promotion pins an **image tag only** (staging `sha-<7>`, prod `X.Y.Z`), verified in GHCR.
- `/gitops:compose` / `/gitops:promote` are thin wrappers over tested scripts; their agents are removed. The v1 platform-wide promote mode is gone (it needed service-owned overlays).
- The per-shape `deployment` agents own the **image** only; `/svc:build-feature` Phase 5 is "Container image".

### Added

- **Gateway API exposure**: `expose:` → `HTTPRoute`; `app.yaml` holds gateway and per-env hostname templates (dev default `{service}.{app}-dev.localhost`). `cluster-up` installs the Traefik Gateway provider (the Gateway API CRDs come with k3s' Traefik chart) and enables Traefik's Gateway provider on k3s, and prints the URLs. Spike-verified on k3s v1.32.5/Traefik 3.3.6; `*.localhost` resolves everywhere (localtest.me / nip.io / lvh.me do not behind rebind-protecting DNS).
- **`cplat compose` / `cplat promote`** with 21 more tests (fake `gh`, real renders); `compose add --from-k8s` seeds an entry from a v1 service; `update-service --migrate` removes `k8s/`.
- `shapes.yml` `runtime:` defaults per deployable shape (validated by `shapes.py check`).
- `docs/adr/017-gitops-owns-manifests.md`; CI renders a fixture product and runs the label check, `kubectl kustomize` and kubeconform on the generated manifests; offline `validate` in generated gitops repos.

### End-to-end test and UX

- **`tests/e2e/run.sh` + `.github/workflows/e2e.yml`** (nightly, on relevant PRs, manual): renders a gitops-app, a Java service and a web app from the real templates, builds the images, starts the platform's own `local-cluster.sh` (Gateway only, local registry), applies the generated manifests and probes the services through the Gateway; asserts non-root numeric users and read-only filesystems. **Its first run caught a regression before release**: on a fresh cluster the Gateway API CRDs applied by `cluster-up` raced with k3s' own `traefik-crd` Helm chart (which installs them) — `cluster-up` now only enables the provider.
- `local-cluster.sh`: `WITH_ARGO=0` (Gateway + namespaces only) and `REGISTRY_PORT` (local registry) modes.
- **`/shared:status`** (`cplat status`): one table per product — pinned tag per environment, CI state of each service's `main`, ArgoCD sync/health (`--context`).
- `docs/HOW-IT-WORKS.md`: diagrams of bootstrap, build, compose/render, promote and exposure, and which test guards what.

### Faster / more stable CI

- **Native multi-arch image builds**: the `docker` job is a matrix (amd64 on `ubuntu-latest`, arm64 on `ubuntu-24.04-arm`, verified available for private repos) that pushes by digest; `docker-publish` merges the digests into one manifest with the usual tags. PRs build amd64 only. Measured: web ≈ 9 → ≈ 3 min, Java ≈ 3 → ≈ 2 min (`docs/BASELINES.md`).
- Docs-only pushes (`**.md`, `docs/**`, `.claude/**`) skip CI on branches (PRs and tags always run); `.github/dependabot.yml` in every service template (language ecosystem, Actions, Docker).
- **`actionlint`** runs over the platform's workflows and every generated repo's workflows in CI (it caught a corrupted expression on its first run). `update-service` picks a unique branch name when one with today's date exists.

### Removed

`SERVICE_REPOS_TOKEN` and Argo credentials for service repos (Argo reads only the gitops repo), `?ref=` handling, service-side `overlays/` and PrometheusRule files (alerting is a gitops-side follow-up).

### Added in the 2.0.0 cycle (phase A)

### Added (v2 work, phase A)

- **`scripts/cplat/cplat.py`** — deterministic, tested implementation of the commands: `new-service`, `update-service`, `doctor`, `shape`; each prints *what I will do* (`--dry-run`) and *what happened / next / how to undo*. 29 tests in `tests/cplat` (CI job `platform-tests`), including regression tests for defects found in the e2e run (module_name for non-Python shapes, stable `_src_path`, update keeps project files).
- **`/shared:doctor`** — preflight: tools, `gh` scopes, Docker, kube context (warns on non-local), plugin versions (with the "restart Claude Code" hint), repo platform version.
- **`.platform-version`** stamp in generated repos; `update-service` reports the changelog range and lists overwritten skeleton files.
- `docs/BASELINES.md`: the numbers v2 is measured against.

### Changed

- `/shared:new-service` (11 KB → 1.8 KB) and `/shared:update-service` (4.8 KB → 1.4 KB) are thin wrappers: preview with `--dry-run`, run, relay the report.
- **Fixed a latent defect:** eleven commands/agents referenced repo-relative fragment files (`plugins/svc/fragments/shape-dispatch.md`, …) that do not exist in a consumer repo (and cross-plugin paths are not reachable), so the model could not read them. They now call `cplat shape`, which prints the shape and the agent routing as JSON; the two fragment files are removed.

## [1.1.1] — 2026-10-06

Fixes found by running the platform end to end on a real todo app (Java API + Next.js UI + gitops-app on a local k3d/ArgoCD cluster): 12 defects, several of which made every generated deployable service undeployable. Plugin versions: shared 0.5.1, gitops 0.3.1. **Existing repos:** run `/shared:update-service` (skeleton fixes: CI, Dockerfiles, devbox), and see the migration notes in the entries below for project-owned files (`k8s/base/deployment.yaml` label value, `pom.xml` patched Tomcat/Jackson for Java).

### Added

- **gitops-app:** `devbox run cluster-up` / `cluster-down` (`scripts/local-cluster.sh`): a local k3d cluster with ArgoCD, repo credentials for private GitHub repos, pre-created `<app>-<env>` namespaces with a GHCR pull secret, and the root Application. Everything the e2e test had to do by hand.

### Changed

- **gitops-app:** `devbox run bootstrap` now requires `KUBE_CONTEXT=<context>` and prints it; before, it applied to whichever kube context was current.

### Fixed

- **web-nextjs:** bootstrap failed (`devbox run -- pnpm install` → `SyntaxError`) because `packageManager: pnpm@12.9.1` was newer than the pnpm devbox provides (11.x). Both pins are now `pnpm@11.22.0` and `shapes.py check` enforces that they match (ADR-003 amendment).
- **All deployable templates:** Dockerfiles ran as a *named* user (`nonroot`, `app`), and Kubernetes cannot verify `runAsNonRoot: true` for a name, so pods stayed in `CreateContainerConfigError` ("image has non-numeric user (nonroot)"). All images now use a numeric `USER`; `shapes.py check` enforces it. Existing repos get this through `/shared:update-service` (the Dockerfile is a skeleton file).
- **service-java:** the image never started: `ADD` created the OpenTelemetry agent jar as `-rw-------` root, so the non-root runtime user got "Error opening zip file or JAR" (`ADD --chmod=0644`). CI smoke jobs now build the Java, Go and web images and start them with a read-only root filesystem and probe them.
- **All deployable templates:** images were `linux/amd64` only, so Apple-silicon k3d/Docker nodes failed with "no match for platform in manifest". The `docker` job now publishes `linux/amd64,linux/arm64` (QEMU) on `main`/tags; PR builds stay amd64. The Go and Java builder stages run on the native platform (`--platform=$BUILDPLATFORM`; Go cross-compiles with `GOOS/GOARCH`, the jar is portable) so only web and Python pay for emulation.
- **gitops `promote` (app mode):** staging pins used `?ref=sha-<short>` which kustomize cannot fetch (only a full commit SHA is a valid ref), and prod pins used `newTag: vX.Y.Z` although CI publishes semver images as `X.Y.Z`. The agent and command now specify the ref and the image tag separately.
- **All deployable templates (since v1.0):** `team: "@owner"` in the Deployment/PrometheusRule labels is not a valid Kubernetes label value, so **no generated service could ever be applied** (Argo: `Deployment ... is invalid: metadata.labels: Invalid value: "@ika100"`). Labels now use the computed `owner_label` (`@my-org/team` → `my-org-team`); CI renders the templates and validates every label (`scripts/check-k8s-labels.py`). **Existing repos:** `k8s/base/deployment.yaml` and `k8s/monitoring/alerts.yaml` are project-owned — change `team: "@x"` to `team: "x"` by hand.
- **All templates:** the generated CI workflow did not trigger on pushes to `main`, so merged code was never built and no `latest`/`sha-*` image was pushed (the GitOps flow depends on them). `main` is now in the push triggers and `shapes.py check` enforces it.
- **All deployable templates:** `k8s/base/deployment.yaml` is now project-owned (`_skip_if_exists`). It is the file every app edits (env vars such as `API_URL`, resources), and `/shared:update-service` silently reverted those edits. `shapes.py check` enforces it. Existing repos: nothing to do, the next update simply stops touching the file.
- **gitops-app:** CI could not `kustomize build` overlays whose remote bases are private service repos (`GITHUB_TOKEN` is repo-scoped). The quality job now uses an optional `SERVICE_REPOS_TOKEN` secret for the full check and otherwise runs the new `validate-static` recipe with a warning.
- **service-java:** `devbox run audit` aborted in CI when `NVD_API_KEY` was unset (empty key → "Invalid API Key"); it now falls back to `trivy fs` (after `mvn dependency:resolve`, with `--offline-scan`, because trivy otherwise fetches poms from Maven Central and gets HTTP 429 on shared CI runners). A fresh project also failed that audit, so `pom.xml` overrides the vulnerable BOM-managed Tomcat/Jackson versions and `.trivyignore` records the one CVE with no fix in Spring 6.x (ADR-009 amendment).
- **gitops-app:** the bootstrap did not run `devbox install`, so `devbox.lock` was left untracked after the first `devbox run`.

## [1.1.0] — 2026-10-06

**Multi-shape platform.** Implements the platform vision ([PRD](requirements/platform-vision.md), ADR-001…016): six repo shapes, shape-aware orchestration, a multi-repo planner, and a documented add-a-shape contract. Existing Python repos are unaffected (their templates are unchanged apart from doc comments); no breaking changes. See [USER-JOURNEY](USER-JOURNEY.md) for the end-to-end walk-through.

Plugin versions: svc 1.1.0, shared 0.5.0, gitops 0.3.0, web 0.1.0, svc-java 0.1.0, svc-go 0.1.0, app 0.1.0.

### Added

- **`shapes.yml`** — machine-readable shape registry (all six shapes, all `status: stable`).
- **`scripts/detect-shape.sh`** — shape detection from `.copier-answers.yml` with sniffing fallback (ADR-008), plus `scripts/test-detect-shape.sh` fixtures.
- **`scripts/shapes.py`** — validates `shapes.yml` and checks it against templates, plugins and the PRD §4 table.
- **`plugins/shared/fragments/shape-detection.md`** — canonical detection procedure for commands and agents.
- **`scripts/shapes.py check` now enforces the add-a-shape contract** (PRD §4.1): canonical devbox recipes, CLAUDE.md, plugin enablement in the template settings, plugin agents, detection registration. Documented in the new `docs/templates.md`.
- CI job `validate-shapes`; `devbox run shapes-check` and `devbox run test-detect` (included in `devbox run smoke`).

### Plugins

- **shared 0.5.0** (docs/UX pass): new `/shared:update-service [--ref] [--data k=v]` — `copier update` cannot work on repos bootstrapped by `/shared:new-service` (the template has no git history of its own), so the command re-applies the template with the repo's recorded answers on a review branch and lists overwritten skeleton files. `/shared:new-service` now records a stable `_src_path`, no longer passes the Python-style `module_name` to non-Python templates (it had turned the Go module path into `my_saas`), and runs its clone+copier steps in one shell. All docs that pointed at `copier update` now point at `/shared:update-service`; ADOPTING has a shape table, an end-to-end product flow, and a corrected migration guide (`/shared:check-quality`, not `/svc:check-quality`).
- **shared 0.4.0**: `/shared:new-service` gains `--type <shape>` (aliases `--library`, `--web`, `--gitops`); template, topic and `--python` handling are read from `shapes.yml`. With no flag it still produces a `service-python` repo. Requesting a `planned` shape fails with a clear message.

- **svc 1.1.0** (phase 2): every orchestration command resolves `$SHAPE` and routes coder/tester/deployment/observability/release to `$SHAPE_PLUGIN:<role>` via the new `plugins/svc/fragments/shape-dispatch.md`. The architect plan metadata gains a required `shape:` field (missing → `service-python` with a deprecation notice). `/svc:build-feature` gains `--from-plan <path> [<repo-id>]` (ADR-011) and skips deployment for non-deployable shapes. `/svc:release` dispatches to the shape's release agent. `/shared:check-quality` and the quality/security agents are shape-neutral.

- **gitops 0.3.0** (phase 3): new `compose` agent and `/gitops:compose add|remove <service...>`; `/gitops:promote` works in `gitops-app` repos, from a service repo via `.platform-app.yml`, with batch/`--all` and one PR per invocation.

- **web 0.1.0** (new, phase 4): `coder`, `tester`, `deployment`, `observability`, `release` agents for Next.js repos, plus a SessionStart hook that runs `devbox run install`. The `svc` SessionStart hook now only runs `uv sync` when `pyproject.toml` exists.

- **app 0.1.0** (new, phase 5): `/app:build-feature <desc>` (PM stories per repo → `planner` agent → validated topo-sorted multi-repo plan; **plan-only**, ADR-007) and `/app:plans list|show|start|done|abandon` (ADR-011 lifecycle).
- svc: `/svc:build-feature --from-plan` no longer edits the plan file (it lives in the gitops-app repo); progress is recorded with `/app:plans`.

- **svc-go 0.1.0** and **svc-java 0.1.0** (new, phase 6): `coder`, `tester`, `deployment`, `observability`, `release` agents for Go and Spring Boot repos; releases follow ADR-012 (`pom.xml` via `versions:set`; Go has no version file — the git tag is the version).

### Templates

- **service-go** (new, phase 6): chi + slog, golangci-lint v2, `govulncheck`, optional Prometheus `/metrics`, distroless static image with ldflags version, pre-resolved `go.mod`/`go.sum`. Verified by running `devbox run test`/`quality`/`audit` on rendered projects (both observability variants).
- **service-java** (new, phase 6): Spring Boot 3.5 / JDK 21 / Maven, Spotless (google-java-format) + Checkstyle, JUnit 5 + JaCoCo 80% gate, Actuator probes, optional Micrometer Prometheus + OTel Java agent, distroless java21 image. Verified by running `devbox run lint`/`test`/`quality` on rendered projects and booting the jar.
- ADR-009 / ADR-010 amendments record where the implementation differs from the ADR text.
- **gitops-app** generates a root Argo Application (`bootstrap/<app>-root.yaml`, app-of-apps) and a human-only `devbox run bootstrap` recipe, so after one `kubectl apply` per cluster all changes deploy through merged PRs; `validate` also schema-checks it with kubeconform (ADR-014 amendment).
- **gitops-app** gains `scripts/plan.py` (plan validation + lifecycle), `devbox run plan-check` (part of `validate`), and enables the `app` plugin.
- **web-nextjs** (new, phase 4): Next.js 16 App Router, TypeScript strict, pnpm (`packageManager` pinned, `pnpm-workspace.yaml` with `allowBuilds`), Node 24 LTS pinned in `package.json`/`devbox.json`/Dockerfile, Vitest + Testing Library (80% gate), optional Playwright (`needs_e2e`), optional `/api/metrics` + OpenTelemetry (`needs_observability`), `/api/health` + `/api/ready`, standalone-output multi-stage non-root Dockerfile, Kustomize base/overlays, CI. The rendered project is verified in CI (`pnpm install`, lint, typecheck, test, build).
- **gitops-app** (new, phase 3): product-scoped GitOps repo — `applications/<app>/{services.yaml,applicationset.yaml,overlays/<env>/<service>/}` generated by `scripts/render.py`, devbox recipes (`render`, `validate` = render-check + kustomize + kubeconform, `security`), CI, CLAUDE.md. See the ADR-013/014 amendments.
- `/shared:new-service` gains `--app <org>/<repo>` (writes `.platform-app.yml`).

### Documentation

- `docs/templates.md` (new): template authoring guide with the pitfalls found while building the Go, Java and web shapes. README, ARCHITECTURE, ADOPTING (web and gitops-app migration sections), AGENTS updated; PRD marked implemented.

### Migration

- Run `/plugin marketplace update`. No `copier update` needed for existing Python repos (their templates are unchanged).
- New repos: `/shared:new-service <name> --web | --gitops | --type service-java | --type service-go`.

## [1.0.1] — 2026-05-22

CI-only patch. No plugin or template behavior changes.

### Fixed

- **CI smoke-test** no longer fails on `devbox: not found`. The copier templates' bootstrap `_tasks` (which invoke `devbox install`) are now skipped via `--skip-tasks` in `.github/workflows/ci.yml`; CI verifies template rendering only. The full render-and-bootstrap path remains covered by `devbox run smoke` locally. Broken since v0.2.1.

## [1.0.0] — 2026-05-19

Phase 3 of the agentic efficiency overhaul. **First stable major.** Orchestration commands restructured for parallelism and to skip wasted work; per-command preludes deduplicated.

### Breaking changes

- **`/svc:build-feature` phase numbering changed.** The old Phase 3a (intermediate quality gate), Phase 4 (tester), Phase 4a (security) are merged into a single **Phase 4 — parallel QA fan-out** that runs quality + tester + security in one orchestrator turn. Phase 5 stays "deployment"; old Phases 6/7 are unchanged. Any consumer scripts that grep transcripts for `Phase 4a complete` need updating.
- **`/svc:fix-bug` phase numbering changed.** Old "Phase 5 — Commit and open PR" is now "Phase 4 — Commit and open PR" after the redundant intermediate phase was dropped in v0.1.4.
- **`/svc:quick-task` phase numbering changed.** Old "Phase 4 — Commit and open PR" is now "Phase 3 — Commit and open PR".

### Plugins

- **svc 1.0.0**:
  - **Scope classifier** (`/svc:build-feature` Phase 0a): the orchestrator now classifies the request before running PM + Architect. Typos / docs / one-file tweaks are routed to `/svc:quick-task`; bug reports are routed to `/svc:fix-bug`; standard features get a "confirm full pipeline?" prompt. Saves PM + Architect on requests that don't need them.
  - **Parallel QA fan-out** (`/svc:build-feature` Phase 4, `/svc:quick-task` Step 2): quality + tester + security (build-feature) or quality + tester (quick-task) now spawn in a single orchestrator turn, mirroring `/shared:check-quality`. Wall-clock is the longest leg, not the sum.
  - **Pre-computed subagent context:** every orchestrator now computes `$PROJECT_MAP` (top-level dirs) and `$TOUCHED_FILES` (`git diff --name-only $BASE_REF..HEAD`) up-front and prepends them as `<project-map>` / `<touched-files>` blocks to every subagent prompt. Each agent saves 2–5 exploratory Glob/Grep calls.
  - **Phase prelude fragment**: new `plugins/svc/fragments/phase-prelude.md` documents the canonical pre-Phase-1 workflow (git status check, branch creation, base-ref capture, context pre-compute). The three orchestration commands now reference it instead of carrying drifted copies.

### Migration

- Run `/plugin marketplace update` to pull svc 1.0.0.
- Existing service repos do **not** need a `copier update` for this release — only plugin contracts changed, no template files.
- If you watch for specific phase headers in agent output (CI greps, dashboards), update them per the breaking changes above.

## [0.4.0] — 2026-05-19

Phase 2 of the agentic efficiency overhaul: boilerplate that the `svc` agents used to regenerate on every invocation is now part of the `service-python` Copier template. Agents become verify-and-extend instead of generate-from-scratch. Non-breaking for consumers — run `copier update` to pull the new template files.

### Templates

- **service-python**: new pre-rendered observability files under `src/{{ module_name }}/`:
  - `tracing.py` — OpenTelemetry OTLP exporter wired via `OTLP_ENDPOINT` env var.
  - `main.py` now exposes `/metrics` (Prometheus `generate_latest`) and conditionally calls `configure_tracing()`.
  - `k8s/monitoring/alerts.yaml` — default PrometheusRule with `HighErrorRate`, `HighLatencyP95`, `PodRestarting`.
  - `docs/env-vars.md` — documents `LOG_LEVEL`, `OTLP_ENDPOINT`, `METRICS_PORT`, and `DATABASE_URL` when applicable.
- **service-python**: new pre-rendered Alembic scaffolding (gated by `needs_migrations`):
  - `alembic.ini` with `script_location = migrations`.
  - `migrations/env.py` that requires `DATABASE_URL` from env and leaves a TODO for wiring `target_metadata`.
  - `migrations/script.py.mako` with typed `upgrade()` / `downgrade()` signatures.
- **service-python copier.yml**: new `_exclude` block skips `alembic.ini` and `migrations/` when `needs_migrations=false`. `_skip_if_exists` extended with `docs/env-vars.md` and `k8s/monitoring/**` so they're project-owned after bootstrap.

### Plugins

- **svc 0.2.0**: three agents slimmed against the template now owning the boilerplate:
  - `observability.md`: 158 → 45 lines. Verifies the templated logging/metrics/tracing files exist, then focuses on service-specific instrumentation and alert tuning.
  - `deployment.md`: 100 → 61 lines. References the template's `Dockerfile` + `.github/workflows/ci.yml` instead of restating the YAML; verifies CI integrity and the dry-run gate.
  - `migrations.md`: 139 → 77 lines. Skips the `alembic init` boilerplate (template handles it); focuses on wiring `target_metadata`, generating + verifying migrations, and maintaining the runbook.

## [0.3.0] — 2026-05-19

Devbox awareness extended to every plugin and the platform repo itself. No breaking changes — repos without `devbox.json` see the new hooks as a silent no-op.

### Plugins

- **shared 0.3.0**: new `hooks/hooks.json` with a `SessionStart` hook. Checks `devbox` is on `PATH` (prints install URL if missing, exits 0 — non-blocking) and runs `devbox install` if a `devbox.json` is present. Makes any consumer repo that uses the `shared` plugin (library repos, GitOps repos, the platform repo) devbox-aware out of the box.
- **gitops 0.2.0**: same new `hooks/hooks.json` as `shared`. GitOps repos that add a `devbox.json` (for `kubectl`, `argocd`, `kustomize`) get automatic sync; older GitOps repos see a no-op.
- **svc 0.1.3**: existing `SessionStart` hook hardened with the same `command -v devbox` host-check, plus a `[ -f devbox.json ]` guard so it no-ops cleanly in non-devbox directories.

### Platform repo

- New root `devbox.json`: pins `jq`, `python@3.13`, `uv`, `git`, `gh`, and `init_hook`-installs `copier` (invoked at runtime via `uv tool run --from copier copier ...` so it's reachable from inside the devbox PATH). New scripts: `validate` (jq-checks marketplace + plugin manifests + hook files), `smoke-service`, `smoke-library`, `smoke` (runs all three). Smoke recipes run individual `devbox run lint` + `devbox run typecheck` instead of the chained `devbox run quality` recipe — devbox 0.17.2 has a wrapper bug that mis-evaluates the chained recipe even though both children succeed; tracked separately.
- `CLAUDE.md` smoke-test section rewritten to use `devbox run validate` / `smoke-service` / `smoke-library` instead of host-installed `jq` + `copier`. Only host requirement is `devbox` itself.
- `docs/AGENTS.md` documents the new SessionStart hooks under the golden-rule section.

## [0.2.1] — 2026-05-19

Bugfix release. Resolves the two issues raised after the `/shared:new-service` UX overhaul ([#1](https://github.com/ika100/claude-platform/issues/1), [#2](https://github.com/ika100/claude-platform/issues/2)).

### Templates

- **service-python + library-python (#1)**: `_tasks` in `copier.yml` now runs `devbox install` and `devbox run -- uv sync --all-extras` to materialize `devbox.lock` and `uv.lock`, then makes an initial `chore: bootstrap` commit. A fresh `copier copy …` now leaves `git status` clean instead of two lockfiles untracked. Requires `devbox` on `PATH` at template-render time (already a prerequisite for all other recipes in the template).
- **service-python (#2)**: tightened the `docker` job's login and `build-push-action` conditions from `github.event_name != 'pull_request'` to `github.event_name == 'push' && (github.ref == 'refs/heads/main' || startsWith(github.ref, 'refs/tags/v'))`. Feature-branch pushes now build only, matching the policy documented in the template's `CLAUDE.md` (and avoiding the 403 from a brand-new repo's `GITHUB_TOKEN` lacking `packages: write`).

### Plugins

- **shared 0.2.1**: `/shared:new-service` Phase 3 rewritten for the new copier-side commit. Instead of `git add -A && git commit`, it now `git commit --amend --reset-author`s the bootstrap commit produced by `_tasks` so the user owns it with the richer `/shared:new-service` commit message. Falls back to the legacy `add && commit` path if `_tasks` didn't produce a commit (older templates).

## [0.2.0] — 2026-05-19

UX overhaul for `/shared:new-service` based on dogfooding feedback. Non-breaking — old flag form (`--description "..."`) still works.

### Plugins

- **shared 0.2.0**: `/shared:new-service` rewritten for fewer interactions:
  - **Natural-language args.** First token = project name, the rest = description. `/shared:new-service hello-world a simple rest api` now scaffolds end-to-end with zero further prompts. Old `--description "..."` flag still accepted.
  - **Auto-preflight.** Silently runs `uv tool install copier` if `copier` is missing. If `gh` is missing, automatically falls back to "skip GitHub steps" mode and emits the exact `gh repo create` / `gh repo edit` commands in the final report (instead of aborting).
  - **Auto-detect `GITHUB_ORG`.** Tries `gh api user -q .login`, falls back to the copier template's `ika100` default. No prompt.
  - **No confirmation table.** Resolved inputs go on one compact line; bootstrap proceeds immediately. The user can correct after the fact — everything is local and reversible until Phase 4.
  - **Empty/stub directory auto-clean.** If `./<name>` is empty or contains only `.claude/`, removes it with one warning line. Non-empty directories still abort.
  - **Single-round prompt when truly missing.** If both name and description are absent, asks once via plain text (`<name> <description>` on one line) — no `AskUserQuestion`, no batched dialog.
  - **Handles missing git identity.** Falls back to one-off `-c user.name=... -c user.email=...` on the bootstrap commit so fresh hosts without global git config don't error out.

### Templates

No template changes in this release.

## [0.1.1] — 2026-05-19

Bugfix release. All five issues found during the hello-world dogfood are resolved.

### Plugins

- **shared 0.1.1**: `/shared:new-service` now shallow-clones the platform repo before invoking Copier instead of using the unsupported `gh:<owner>/<repo>/<subdir>` URL form. Also passes `--trust` because the templates declare `_tasks`.

### Templates

- **service-python**:
  - **CI**: added `workflow_dispatch:` trigger so freshly-bootstrapped repos can run their first validation without needing a PR.
  - **devbox.json**: dropped `--frozen` from the init_hook so fresh repos can `uv sync` and generate `uv.lock` on first session.
  - **pyproject.toml**: added `ruff`, `mypy`, `pip-audit` to dev deps so `uv run <tool>` uses venv-installed versions (the devbox-Nix versions can't see project deps like pydantic). Excluded `tests/` from mypy and disabled `disallow_untyped_decorators` (FastAPI decorators lack stubs).
  - **Python source files**: pre-formatted to ruff style — added blank line between module docstring and first import. Generated trees now pass `ruff format --check` on first bootstrap.
  - **Dockerfile + .dockerignore**: README.md is now included in the docker build context (hatchling needs it to satisfy `readme = "README.md"` in pyproject.toml).

- **library-python**:
  - Same `workflow_dispatch:` trigger, dropped `--frozen`, and the same dev-dep + mypy additions as service-python.

### Validated by

- `ika100/hello-world` — green CI on all 6 jobs after applying these fixes locally. Bumping the platform to 0.1.1 means a fresh `/shared:new-service` invocation produces a green-on-first-PR repo.

## [0.1.0] — 2026-05-19

### Plugins
- **svc 0.1.0**: initial release. 8 agents (product-manager, architect, coder, tester, migrations, observability, release, deployment) + 5 commands (plan-feature, build-feature, quick-task, fix-bug, release).
- **gitops 0.1.0**: initial release. 2 agents (deployment, promote) + 1 command (promote). ArgoCD ApplicationSet conventions documented.
- **shared 0.1.0**: initial release. 2 agents (quality, security) + 2 commands (check-quality, new-service).

### Templates
- **service-python**: initial. Full Python service skeleton — devbox, CI (quality/test/security/pr-title/docker), Dockerfile, k8s base + overlays, FastAPI scaffolding, optional observability/migrations toggles.
- **library-python**: initial. Slim Python library skeleton — devbox, CI (quality/test/security/pr-title), no Docker, no k8s.

### Docs
- AGENTS.md lifted from money-maker; orchestration model documented.
- ADOPTING.md: green-field + existing-repo migration paths.
- ARCHITECTURE.md: design rationale.
