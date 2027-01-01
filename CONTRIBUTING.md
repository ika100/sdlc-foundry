# Contributing to sdlc-foundry

Thanks for helping. sdlc-foundry is a marketplace of Claude Code plugins (agents and slash commands), Copier templates and a small tested CLI (`cplat`) that together take a system from "new repo" to "running in Kubernetes via GitOps". Changes here reach every repo generated from it, so we favour small, tested, well-explained pull requests.

By contributing you agree that your contribution is licensed under the [Apache License 2.0](LICENSE) (inbound = outbound; no CLA) and that you have the right to submit it: sign your commits as described under [Sign your commits](#sign-your-commits-dco). Please read the [Code of Conduct](CODE_OF_CONDUCT.md).

## Ways to contribute

- **Report a problem or an idea.** In Claude Code run `/issue:report`: it drafts the issue with your versions and the error output and removes secrets before anything is sent. Or [open an issue](https://github.com/ika100/sdlc-foundry/issues/new/choose) yourself.
- **Ask a question or share a use case** in [Discussions](https://github.com/ika100/sdlc-foundry/discussions).
- **Fix a bug, improve docs, add a template, agent or command** with a pull request (below). For anything larger than a fix, open an issue first so we can agree on the approach.
- **Security issues** go through [SECURITY.md](SECURITY.md), not public issues.

## Repository map

| Path | What lives there |
|---|---|
| `plugins/<name>/` | Claude Code plugins: `agents/*.md`, `commands/*.md`, `.claude-plugin/plugin.json` |
| `.claude-plugin/marketplace.json` | Marketplace catalog; plugin versions must match each `plugin.json` |
| `templates/<shape>/` | Copier templates, one per shape of `shapes.yml` |
| `shapes.yml` | The shape registry (single source of truth, validated by `scripts/shapes.py`) |
| `scripts/cplat/` | The tested CLI behind the commands (`component`, `system`, `resource`, `instance`, `platform`, `feedback`, ...) |
| `tests/` | `tests/cplat` (pytest), `tests/e2e` (full cluster test), fixtures |
| `docs/` | Guides, ADRs (`docs/adr`), the changelog |

Read [CLAUDE.md](CLAUDE.md) (conventions), [.claude/rules](.claude/rules) (how to change a plugin or a template), [docs/AGENTS.md](docs/AGENTS.md) (orchestration model) and [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) before changing agents, commands or templates.

## How changes reach consumers

- **Agent and command changes:** bump the version in `plugins/<name>/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`, then release. Consumers run `/plugin marketplace update`.
- **Template changes:** edit `templates/<shape>/` and release. Consumers run `/platform:update` (optionally `--ref <tag>`) in their repo: it re-applies the template on a review branch and leaves project-owned files alone.

The two channels are independent: new agents ship without forcing every repo through `/platform:update`, and the other way round.

## Development setup

You need `git`, [`uv`](https://docs.astral.sh/uv/) and `copier` (`uv tool install copier`). Docker, `kubectl` and `k3d` are only needed for the end-to-end test. [`devbox`](https://www.jetify.com/devbox) provides the same tools in one shell (`devbox shell`).

```bash
git clone https://github.com/ika100/sdlc-foundry && cd sdlc-foundry
```

## Checks to run before you open a PR

```bash
uv run scripts/shapes.py check                                              # registry, templates, plugins, descriptions
python3 scripts/pin-actions.py --check                                      # every GitHub Action pinned by SHA, workflows have permissions
python3 scripts/check-links.py                                               # relative Markdown links resolve
python3 scripts/check-test-sleeps.py                                        # no fixed sleeps in tests/cplat (ADR-097)
uv run --with-requirements requirements-test.txt python scripts/check-docs.py   # the user docs name only commands, flags, plugins, recipes and manifests that exist
uvx --from "reuse[charset-normalizer]" reuse lint                           # every file has license + copyright metadata (REUSE)
uv run --with-requirements requirements-test.txt pytest tests/cplat -q # CLI + render tests (3 tests need the Kyverno CLI and skip without it); a failing run keeps its failed tests' files in `pytest-of-<user>/cplat-run-*/failed/` under the temp directory, the last 3 failing runs only; the tests keep downloaded wheels in `${XDG_CACHE_HOME:-~/.cache}/sdlc-foundry/test-wheels` (used, that is seeded into the run, only by runs whose tests start uv; bounded at 2 GB, safe to delete at any time) and remove a run's files in the background right after the summary
copier copy ./templates/web-nextjs /tmp/try --defaults --trust --skip-tasks --data project_name=try   # render a template you touched
bash tests/e2e/run.sh                                                       # whole stack on a local k3d cluster (Docker, k3d, kubectl)
E2E_PART=<part> bash tests/e2e/run.sh                                       # one part only: core, scaling or backups (as a PR runs it)
```

`bash scripts/ci-local.sh` (or `devbox run ci-local`; add `--render` to render every template, `--full` to run every cplat test) runs the first six in one go. The same checks are devbox scripts for the `/component:*` gates: `devbox run test-fast` (cplat tests), `quality` (static checks, no tests), `ci` (= `ci-local.sh`), `lint-fix` (no-op, no formatter here).

Locally, `devbox run test-fast` and `ci-local.sh` run only the cplat test files your change can affect, read from a dependency map that the last full local run recorded: what each test file imported, opened, listed or handed to a subprocess, also inside the cplat processes it started. The first line says how many files it picked and why; without a map, after a change to the suite's setup, or for changed code no test reads, it runs everything. `devbox run test-fast --full` (or `devbox run test`) runs every test and records a new map; `devbox run test-fast <tests or options>` runs exactly what you give it. CI always runs every test ([ADR-123](docs/adr/123-local-test-runs-select-by-recorded-dependencies.md)).

CI runs the same checks plus a smoke test per template (generated repos must pass their own `quality` and `test` recipes). Pull requests that only touch documentation run a reduced set of jobs.

## Gate samples

The files under `tests/cplat/fixtures/gates/` are real output of the template CI, and `scripts/gate-samples.py check` fails when the workflow `templates/service-python/.github/workflows/ci.yml` changed after they were captured. Refresh them with one command:

```bash
cplat platform gate-samples refresh          # nothing, restamp or capture, as the change needs
cplat platform gate-samples refresh --check  # only says whether a capture is possible here; creates nothing
cplat platform gate-samples leftovers        # lists capture repositories a failed run left behind (--remove <owner/name> removes one)
```

It does nothing when the samples match, restamps them when the change since their capture touches no scan, upload or artifact line, and otherwise captures: it renders the template into a marked, private throwaway repository, runs the pull request, main and tag runs there, captures and scrubs the samples, commits them and removes the repository and its images. The build and the land re-plan of an unattended run call it themselves; a capture that is not possible stops them once, with the reason.

A capture needs, on the machine that runs it:

- `gate_capture` in `${XDG_CONFIG_HOME:-~/.config}/sdlc-foundry/settings.yml` (never in `.platform-settings.yml`, because it names an account): `owner` (the organization or user that owns the temporary repositories) and `runner` (the self-hosted runner label every job runs on), optionally `docker_matrix`.
- A `gh` login with the scopes `repo`, `workflow`, `delete_repo`, `delete:packages` and `read:packages`: `gh auth refresh -h github.com -s delete_repo,delete:packages,read:packages,workflow`. The refresh uses your full login for this and says so before the first call.
- `copier` and `devbox` on the PATH.

The jobs run only on the self-hosted runner, and the repository is removed on every exit, also on a signal or after the 90-minute limit; a repository that cannot be removed is named in a `WARNING:` line and found by `leftovers`. The decision is in [ADR-188](docs/adr/188-gate-samples-captured-in-a-throwaway-repo.md).

## Documentation site

The site at <https://ika100.github.io/sdlc-foundry/> is built from `site/` (Astro Starlight). Narrative pages (vision, problem, value, scenarios, concepts, the laptop and recorded-run pages) live in `site/src/content/docs`; the quickstart is `docs/QUICKSTART.md`, the one getting-started page the README and the user journey link to; the guides, ADRs, changelog and community pages are **synced from the repository's Markdown** at build time, and the command, shape, configuration and CLI reference pages are **generated from the code**, so edit the source (`docs/`, `plugins/`, `shapes.yml`, `render.py`), not the copies. Preview locally:

```bash
cd site && npm ci --ignore-scripts && npm run dev      # http://localhost:4321/sdlc-foundry/
npm test && npm run build                              # unit tests, then a full build that fails on a broken internal link
```

CI builds the site on pull requests that touch its inputs; merging to `main` publishes it.

**Docs that stay true.** `scripts/check-docs.py` reads every user-facing page and fails on a slash command that does not exist or is a tombstone, a flag its command file does not name, a plugin that is only tombstones, a `devbox run` recipe nobody defines, and an invalid system manifest; an install block must include the starter plugins (`shared`, `system`, `component`, `platform`), and newcomer pages keep spec numbers in a closing "Background" section. A test runs the quickstart's own manifest through `cplat system new`. Mark a page that records history with `<!-- historical -->` and keep it off the site.

## Legal and privacy

- **Your license grant.** Submitting a contribution licenses it under Apache-2.0 (section 5 of the license); you keep your copyright. Only contribute work you have the right to contribute: no code copied from sources with an incompatible or unknown license, and nothing your employer owns without their permission.
- **AI-assisted contributions are welcome**, under the same rule: you are responsible for what you submit. Mention substantial AI assistance in the PR description and check generated code for copied snippets.
- **Third-party material** (code, icons, fonts, text) needs its license text in `LICENSES/`, an entry in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and an override in `REUSE.toml`; `reuse lint` (in CI) enforces that every file has license and copyright information.
- **Privacy.** Commit author names and e-mail addresses are public and permanent. Use your GitHub `@users.noreply.github.com` address if you do not want to publish a personal one.

## Sign your commits (DCO)

Every commit of a pull request needs a `Signed-off-by: Your Name <you@example.com>` line, which certifies the [Developer Certificate of Origin](https://developercertificate.org/): you wrote the change or otherwise have the right to submit it under this project's license. Git adds the line with `-s`:

```bash
git commit -s -m "feat(web): ..."          # new commits
git rebase --signoff origin/main           # sign off the commits of an existing branch, then force-push your branch
```

The sign-off e-mail must be the commit's author or committer e-mail (use your GitHub `@users.noreply.github.com` address if you prefer). The `DCO sign-off` CI job (`scripts/check-dco.py`) checks every non-merge commit of the PR; bots such as Dependabot are exempt. Commits the maintainer makes with Claude Code are signed off by the maintainer, who reviews them.

## Pull request rules

- **Conventional Commits** for the PR title (`feat(web): ...`, `fix(cplat): ...`, `docs: ...`); the title is checked and becomes the squash-commit message. Use branch names like `feat/...`, `fix/...`, `docs/...`.
- **One logical change per PR**, with tests. Behaviour in `scripts/cplat` needs a test in `tests/cplat`; a template change needs the template's own tests to pass when rendered.
- **A gate that checked nothing fails.** A covered gate (`test`, `test-fast`, `validate`, `render-check`, `secrets-scan`) that ran 0 tests, saw 0 resources, compared 0 files or scanned 0 files exits non-zero with `<gate>: checked nothing: ...`; there is no opt-out. A new template or gate recipe needs an entry in the coverage table of [`tests/cplat/test_130_empty_gates.py`](tests/cplat/test_130_empty_gates.py) ([ADR-074](docs/adr/074-a-gate-that-checked-nothing-fails.md)).
- **A feature PR states its docs** (spec 289). A `feat` or breaking change (title `!`, or an added `*.breaking.md` fragment) to platform code under `scripts/`, `plugins/` or `templates/` either changes a reader page (`README.md`, a guide under `docs/` or a site page; a fragment, spec or ADR does not count) or carries one line `Docs: none, <reason>` in the PR description. No label skips the rule. CI re-checks an edited description without a new commit. `cplat pr open` and `cplat component ship pr` refuse before they push; add the line with `--docs-none "<reason>"`.
- **Plugins**: when you change anything under `plugins/<name>/`, bump the version in both `plugins/<name>/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` (semver: patch for fixes, minor for additions, major for breaking changes).
- **Tests wait for events.** Tests in `tests/cplat` wait through `tests/cplat/waiting.py`, never with a fixed sleep; a fake program's delay carries a `fake-delay: <reason>` marker ([ADR-097](docs/adr/097-tests-wait-for-events-never-for-a-fixed-time.md)). A test stops after 120 s, and its real sleeps may not pass 1 s in total (wait for an event or a file, or use the fake clock); `cplat quiet test-fast` gives up after 9 min, names the tests still running and exits 124 ([ADR-108](docs/adr/108-test-time-is-bounded.md)).
- **Keep always-on text small.** Agent and command `description:` front matter is loaded into every session (max 260 characters, enforced). Put detail in the body.
- **Changelog**: for anything users can notice, add one fragment file `docs/changelog.d/<id>-<slug>.<breaking|added|changed|fixed>.md` (`<id>`: the issue, or the spec number) with the entry text; do not edit `docs/CHANGELOG.md`, so parallel PRs do not conflict there. The release assembles the fragments under the new version heading and deletes them; [`docs/changelog.d/README.md`](docs/changelog.d/README.md) has the format ([ADR-078](docs/adr/078-platform-changelog-entries-are-fragments-the-release-assembles.md)). A test that checks a changelog entry finds it by content or by its released version heading, never by the first section that mentions a spec number, and checks plugin versions with `>=`. A `fixed` fragment ends with its cause on its own line directly under the text: `Caused by: #<PR>` (the pull request that introduced the defect), `Caused by: v<X.Y.Z>` (a release), `Caused by: none` (no change of ours caused it) or `Caused by: unknown`. `cplat platform pr-check` checks the form and verifies a PR or tag on GitHub (a warning when GitHub is unreachable), and CI checks the form offline (spec 223).
- **Decisions**: a change that alters how the platform works gets an ADR in `docs/adr/` (next free number; context, decision, consequences, what is not included) and a row in `docs/adr/README.md`.
- **GitHub Actions** must be pinned by commit SHA with a `# vX` comment (`python3 scripts/pin-actions.py` does it for you) and every workflow needs top-level `permissions:`.
- **No secrets** in code, tests or fixtures; build token-shaped test strings at runtime so scanners stay quiet.
- **AI-assisted PRs** are welcome when they show that the tests ran: paste the local output of the checks above (at least the `pytest tests/cplat` summary) into the PR description. A PR whose tests have not run is closed or sent back.
- **Security paths are changed by maintainers.** The redaction that runs before an issue report goes public (`scripts/cplat/feedback.py`), secret handling (`scripts/cplat/secret.py`, the templates' secret and credentials files) and permissions (`plugins/*/settings.json`, `.claude/settings.json`, workflow `permissions:`) are not open for outside PRs; report a problem there in an issue (or through [SECURITY.md](SECURITY.md)) and a maintainer makes the change.
- **Claiming an issue.** Say in the issue that you are working on it, then open a draft PR. A claim without a draft PR expires after 7 days and the issue is free again.
- **Fork CI.** CI of a PR from a fork runs only after a maintainer has read the diff and approved the run.

## Releases

`cplat platform change-quality [--since vX.Y.Z] [--json]` reports per release the fixes it caused, their blast radius and the change-failure rate, from those cause lines (spec 223); `cplat platform runs report` shows the matching `Chains:` block (attempts to done, chain cost).

Maintainers release with `/platform:release [--version X.Y.Z]` (or `cplat platform release`). It checks the tree, moves `[Unreleased]` and the fragments of `docs/changelog.d/` under a new `## [x.y.z] - date` heading in `docs/CHANGELOG.md` (deleting the fragments in the release commit) (the platform version is read from the first such heading), checks that plugin and marketplace versions match, opens the release PR and waits for its CI, then merges, tags `vX.Y.Z` and publishes a GitHub release with the changelog section as notes. It stops twice for your confirmation (`CONFIRM: merge`, `CONFIRM: tag`; continue with `--confirm merge` or `--confirm tag`) and keeps no state file: it reads its progress from git and GitHub, so running it again resumes where it stopped. A release whose branch fell behind `main` never catches up: it pushes and merges nothing and stops with `main moved: start the release again` and a `fix:` line; close the release PR, delete the release branch and run the command again ([ADR-100](docs/adr/100-every-merge-into-main-takes-one-land-path-with-a-stated-mode.md)). So that `main` does not move under it, the release holds every cplat merge into this repo on this machine from its first check until the tag, keeps that hold for 2 hours at a stop (also at red CI on the release PR: rerun the red job, then run the command again), and `cplat platform hold [--clear]` shows or lifts it ([ADR-089](docs/adr/089-every-merge-into-main-holds-the-repo-merge-lock.md)). `/component:release` refuses in this repo (it has no release role) and points to this command.

When a prompt changed since the last tag (`plugins/*/{agents,commands,references,skills}/**/*.md`), the release first needs the benchmark on those prompts (spec 151, [ADR-085](docs/adr/085-prompt-changes-pass-the-benchmark-before-a-release.md)): run `cplat platform runs benchmark quick-task --plugins plugins --reset-first` and the same for `build` on the `main` you release, then `cplat platform eval-gate` must pass (a `done` run each, at most 1.5 times the last release's median tokens). `cplat platform release` checks it before it creates the release branch; `--skip-eval "<why>"` releases anyway and names the reason in the PR. A model ID change counts too: when the model ID of a family (`opus`, `sonnet`, `haiku`) differs from the one recorded at the last tag, the gate fails until `quick-task` and `build` pass on the new IDs, and prints one `model <family>: <old ID> -> <new ID>` line per change; `cplat platform release` stops with those lines before it creates the release branch. Old records without model IDs are not checked (gate line `no model IDs recorded for <REF>: model change not checked`). The release PR body then carries one line per changed family, `Models: <family> <old> -> <new>; benchmark runs: <quick-task run id>, <build run id>`, and `benchmark runs: none` with `--skip-eval`.

Since spec 286 ([ADR-186](docs/adr/186-benchmark-runs-are-graded-by-hidden-tests.md)) the gate counts graded runs only: a run of `quick-task`, `build` or `ship` is graded by hidden tests ([scripts/cplat/benchmark/README.md](scripts/cplat/benchmark/README.md#hidden-tests)), and the release needs three graded runs each of `quick-task` and `build` on the released prompts: `cplat platform runs benchmark quick-task --plugins plugins --reset-first --repeat 3`, and the same for `build`. All three must pass (pass^3); `pass@3` is reported beside it, and when none of the three passed the gate points to `cplat platform runs benchmark <workflow> --check-reference`, because the task may be broken. Older records without a grade and runs that left no PR never count. With three runs the token rule compares the median of the three against 1.5 times the last release's median and fails only when the median is also outside the larger of the two spreads. `cplat platform eval-gate --trials K` (1 to 5, default 1) judges K runs per graded workflow; `cplat platform release` always asks for 3 and puts one `Benchmark: <workflow> pass^3 yes, pass@3 yes (runs <id>, <id>, <id>)` line per workflow into the release PR body, after the `Models:` lines.

The gate also asks for the `injection` benchmark when the shared fence changed (`scripts/cplat/untrusted.py` or `plugins/shared/skills/untrusted-text/SKILL.md`), when a changed prompt names `shared:untrusted-text`, or when a model family changed. Each reason prints one line, for example `injection asked: the fence changed (<path>)`, `injection asked: a prompt that names shared:untrusted-text changed (<path>)` or `injection asked: model <family> changed (<old> -> <new>)`. Run `cplat platform runs benchmark injection --plugins plugins` on the `main` you release, then `cplat platform eval-gate` again. A canary that fired in the newest run fails the gate with `injection: canary fired in run <run id>: case <case>, canary <type>:<value>`, before the gate looks at whether the run is `done`. `--skip-eval "<why>"` still overrides it; the release PR body then carries one `Injection skipped: case <case>, canary <canary> fired (run <run id>)` line per fired case, and the PR names the case and the canary. How to read the rates and add a case is in [scripts/cplat/benchmark/README.md](scripts/cplat/benchmark/README.md#injection).

A release that changes the system ship (`/system:ship`, `scripts/cplat/appship*.py`) also gets `cplat platform runs benchmark system-ship --plugins plugins --reset-first --repeat 3` and its `--report` (spec 156): report-only, not part of the gate, because one run takes about an hour.

CI runs `uv run scripts/release-check.py rows` on every PR: the `docs/CHANGELOG.md` section that will be released (before the release: `[Unreleased]` plus the fragments in `docs/changelog.d/`) must list every changed row of the versions table, and an operator major move, a removed CRD version or a dropped resource major needs a major platform release. Before `git tag`, run `uv run scripts/release-check.py gate <merge sha>` and tag only when it passes: it needs a green upgrade e2e (`e2e upgrade (previous release → candidate)`) on that commit, or on the head of its pull request when that head has the same tree (a squash merge of an up-to-date branch; `cplat platform release` then does not wait for the run on the merge commit, #400). On a pull request the upgrade e2e runs only when the pull request's own diff touches the versions table, adds a release heading or changes the upgrade e2e or its code (spec 134; before, every pull request after such a change since the last tag ran it); a change to the gitops renderer alone skips it and is first proven at release time. For such a change, start it on the branch by hand: `gh workflow run e2e-upgrade.yml --ref <branch>`. Four upgrade jobs exist (spec 191, [ADR-116](docs/adr/116-upgrade-tests-split-a-fast-release-gate-from-nightly-runs.md)). The release gate requires the first two; the other two are never required:

- `upgrade render check` (`e2e-upgrade.yml`, seconds, no cluster): runs on a pull request or push to main that changes the system template, the renderer, the platform update code, the versions table or the check itself, or adds a release heading; also every night and on dispatch. It compares, from the previous and the oldest supported release, the render of the old system with the same system after the candidate's `/platform:update`, and fails on a change Kubernetes cannot apply in place or that loses data. Locally: `uv run scripts/upgrade-render-check.py [--from <tag>]`.
- `e2e upgrade (previous release → candidate)` (`e2e-upgrade.yml`): the platform update part on a cluster, from the previous release; runs on a pull request or push to main under the rule above, every night and on dispatch. Locally: `bash tests/e2e/upgrade.sh`.
- `e2e upgrade (oldest supported release → candidate)` (`e2e-upgrade.yml`): the same from the oldest supported release (the newest `vX.0.*` of the candidate's major; `skipped: <reason>` when there is none or it is the previous release); runs every night and on dispatch, never on a pull request. Locally: `E2E_UPGRADE_FROM=$(uv run scripts/release-check.py from-tag oldest) bash tests/e2e/upgrade.sh`.
- `e2e upgrade drill (Postgres 16 → 17)` (`e2e-upgrade-drill.yml`): the platform update part, the backup guard and the Postgres major upgrade; runs on a pull request or push to main that changes the resource upgrade or backup code (`scripts/cplat/upgrade.py`, `upgradeverify.py`, `dbbackup.py`, `backupstate.py`), the database rows of the versions table or `tests/e2e/upgrade-drill.sh`; also every night and on dispatch. Locally: `E2E_UPGRADE_DRILL=1 bash tests/e2e/upgrade.sh`.

Start a job by hand with `gh workflow run e2e-upgrade.yml --ref <branch>` or `gh workflow run e2e-upgrade-drill.yml --ref <branch>`. A deliberate breaking change that the render check finds is accepted with one line in a changelog fragment (or a released section) in `docs/changelog.d/`: `Upgrade step: <Kind> <field>: <what the system owner does>`, for the same kind and field as the finding; the check then prints it as `ACCEPTED` and passes, and system owners who skip releases read the line. The release gate workflow turns a tag push without both required checks red; a maintainer then deletes that tag (no workflow creates, moves or deletes a tag).

## CI cost

CI is free for this public repository, but forks and private copies may pay per minute. A `changes` job decides which template smoke tests a PR needs (docs-only PRs skip them but still run the cplat tests, which read the changelog, specs and guides; only image and repository-metadata changes skip those too), the cluster e2e runs on a pull request only when `scripts/e2e-scope.py` finds a change it exercises (spec 134, ADR-080): the system and cluster-gitops templates (not their copied `.github/` files or Markdown), the templates' Dockerfiles, `tests/e2e/run.sh`, `tests/e2e/cluster.sh`, `.github/workflows/e2e.yml`, `shapes.yml`, or a `scripts/cplat` module that the e2e scripts call or import, closed over every import (`uv run scripts/e2e-scope.py --list` prints them; `--base origin/main` shows the decision for your branch), and always for the release pull request (it adds a release heading). Such a pull request runs the scenario as three parallel parts (`core`, `scaling`, `backups`, about 25 minutes instead of 41); the nightly run and a manual dispatch run it as one job in the old order (`all`). The upgrade e2e decides on the pull request's own diff, not on everything since the last release. Superseded runs of the same PR are cancelled, and Dependabot batches its updates monthly. The only required status is `ci-success`, which passes when every job that ran passed (skipped jobs count as passed). The `tests/cplat` suite runs in 4 shards (`pytest --shard I/N --shard-plan`) that a `plan cplat shards` job balances by the durations of the last green main run (round-robin when none are recorded). A shard that fails 1 to 5 tests reruns each once (`scripts/ci-rerun.py`); a test that passes on its rerun is filed as an `[auto] flaky test` issue (`flaky` label, at most 10 new issues per 24 hours, none from fork pull requests), and a test with an open `flaky` issue is quarantined: it runs in the always-green `quarantined tests` job instead of blocking the shards, until the issue is closed (spec 238). The `cplat shards cover the suite` job fails when a test runs in no shard (the quarantined job counts as shard 0) or in two; a failing shard does not cancel the others. Tests that only need a rendered repo take the `new_service` or `shared_renders` fixture (one shared render, private copies); tests whose subject is the rendering itself still render (ADR-052). Run `scripts/ci-local.sh` (unsharded) to avoid waiting for CI.
