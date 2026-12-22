# When the platform merges on its own

This guide is for anyone who wants to know when sdlc-foundry merges a pull request without a person's click, and why that can be trusted. It shows the gates from an approved [spec](GLOSSARY.md#spec) to prod, and the gaps that remain.

**Reading time:** 3 minutes for [In short](#in-short) and [the flow](#2-the-main-flow); 15 minutes for everything.

| If you want to know… | Read |
|---|---|
| When a PR merges with no person clicking | [1. When the platform merges on its own](#1-when-the-platform-merges-on-its-own) |
| The whole path from spec to prod | [2. The main flow](#2-the-main-flow) and [3. Each step](#3-each-step-explained) |
| What happens in git, including the worktree per task | [The git lane](#the-git-lane) and [worktrees per task](#worktrees-per-task) |
| Why the result can be trusted to match the spec | [4. How confidence is built](#4-how-confidence-is-built) |
| How autonomous the platform is overall, phase by phase | [How autonomous sdlc-foundry is](autonomy-levels.md) |
| How architecture and security rules are kept | [5. Architecture](#5-architecture-constraints) and [6. Security](#6-security-constraints) |

## In short

- **No person approves the PR itself.** The platform merges a pull request when every CI check is green. GitHub's review approval is never asked for. [ADR-028](adr/028-unattended-delivery-without-branch-protection.md) states the idea: *"The spec, the acceptance tests written before the code, and the reviewer's verification are the review."*
- **The person decides earlier.** For a feature, a person approves the spec, unless a dispatcher policy approves specs with no open question. For a dispatched fix, a person labels the issue `triaged`.
- **Confidence comes from a chain of gates**, most of them code. Numbered criteria lead to a plan that covers each one. Failing tests come first and stay frozen while the code is written. Then: all green three times, full CI, a reviewer per criterion, CI again on the PR.
- **Architecture** is held mainly by a binding contract in `design.md`, the plan's file lists and the templates. Most of the conformance check is the reviewer's judgement. There is no layering check and no general [API](GLOSSARY.md#api) contract check.
- **Security** is held by the CI security job, which must be green to merge. Around it: dependency patching, narrow permissions for unattended sessions and runtime policies. Weaker spots: no image scan before the merge, and no CodeQL or similar code analysis in the Python template.
- **Prod never merges on its own.**

## 1. When the platform merges on its own

Several paths merge without a person's click. All of them require green checks, none needs a review approval, and prod is never one of them.

### The main paths

| Path | What merges | Conditions | Where the person is |
|---|---|---|---|
| **`/component:ship`** | The feature PR into `main` | Approved spec; the build's gates passed; every PR check green ([ship.md](../plugins/component/commands/ship.md), [ship.py](../scripts/cplat/ship.py)) | Approves the spec; can add `--no-merge` to stop at a green PR |
| **Dispatcher, fix units** | A `/component:fix` PR into `main` | Issue labelled `triaged`; the fix pipeline passed; every PR check green ([the dispatcher](dispatch.md)) | Triages the issue |
| **Dispatcher, ship units** | As `/component:ship` | With `gates.approve_specs: self`, the dispatcher approves a draft spec that has no open question and passes `cplat spec check` ([dispatch_ready.py](../scripts/cplat/dispatch_ready.py)) | Triage only, if self-approval is on |
| **Operations engine at `act`** | A fix PR | Inside every guardrail: route `fix`, criticality, at most 5 files and 200 lines by default, a regression test, a second review, daily caps, a time window ([autonomy](autonomy.md)). The platform holds the rules; the engine, a separate project, enforces them | Sets the policy; can pause or undo |
| **Gitops pins** | The image pin for dev, then staging | `pin-dev` merges when CI is green ([pin-dev.yml](../templates/system/.github/workflows/pin-dev.yml)); `pin-staging` only after a green dev smoke and with `promote: after-dev-smoke` ([ADR-041](adr/041-staging-follows-green-dev-smoke.md)) | — |
| **Platform upkeep** | `/platform:fleet` update PRs; `/system:ship`'s gitops PR | Fleet: *"only when the update is routine"* ([fleet.py](../scripts/cplat/fleet.py)). System ship: all components landed ([ADR-083](adr/083-a-system-ship-lands-each-environment-in-one-gitops-pr.md)) | Starts the run |

Smaller paths use the same land code. Among them are the PR of an approved spec (`cplat spec land`) and gitops PRs that must merge before a feature. The dispatcher's setup PR, `/component:set --expose` and the platform's own release use it too ([ADR-100](adr/100-every-merge-into-main-takes-one-land-path-with-a-stated-mode.md)).

**Never merged on its own:**

- **Prod.** `promote` may only be `manual` on prod ([domain model](DOMAIN-MODEL.md)). *"No workflow or command pins or merges prod"* ([ADR-041](adr/041-staging-follows-green-dev-smoke.md)).
- **Anything from an unattended session directly.** Those sessions may not run `gh pr merge` or push to the default branch. Only the land step of `cplat` merges ([ADR-076](adr/076-an-unattended-run-gets-its-permissions-per-session-from-a-checked-run-allowlist.md)).
- Non-routine fleet updates, specs the dispatcher drafted itself, and any engine promotion.

### What "green" means exactly

The land step (`cplat component ship land`, the same code for dispatched fixes) merges only when all of these hold ([ship.py](../scripts/cplat/ship.py), [land_merge.py](../scripts/cplat/land_merge.py), [ADR-100](adr/100-every-merge-into-main-takes-one-land-path-with-a-stated-mode.md)):

1. **At least one check was reported**, and none is pending, failed, cancelled or missing. A PR with no checks is never green. Runs that wait for a maintainer's approval (a fork PR, an [environment](GLOSSARY.md#environment)'s protection rules) are named as such, and nothing merges until they ran.
2. **No conflict with `main`.** A conflict outside a generated file goes to a person: *"rebase is a human decision"*. A ship's land is the exception: it goes back to the build, which re-plans the tasks that touch the paths (one land re-plan per run, [ADR-166](adr/166-land-conflict-goes-back-to-build.md)); `cplat pr wait --merge` still stops.
3. **The repo's merge lock is held**, so parallel runs land one after another. A branch behind `main` is updated and its checks run again. The lock covers one machine; a second machine merging the same repo is not covered ([ADR-089](adr/089-every-merge-into-main-holds-the-repo-merge-lock.md)).
4. **The head commit is unchanged** since the checks ran (`--match-head-commit`). Then it squash-merges.

If CI is red, a coder gets the logs and pushes a fix, for at most 3 rounds. That limit is a rule in the prompt ([ship-land-red.md](../plugins/component/references/ship-land-red.md)). Code escalates earlier when the same failure repeats without progress ([budget.py](../scripts/cplat/budget.py)).

An unknown failure goes to a separate diagnose agent first ([ADR-144](adr/144-the-coordinator-diagnoses-in-a-subagent.md)). Its verdict can guide the next fix round. A verdict of *false alarm* never passes a gate that `cplat` refused; only a person overrules that.

## 2. The main flow

Thirteen steps in four phases, with the git flow alongside. A person acts in steps 1–2 and before prod; steps 3 to 11 run unattended, and the merge happens in step 11.

![The thirteen steps of /component:ship in four phases (define, prove, merge, deploy), each with who acts, its gate, what happens when it fails, and what happens in git](img/auto-merge-flow.svg)

[Open the flow full size](img/auto-merge-flow.svg)

The flow is `/component:ship` for a feature. A person returns only if a gate escalates. A dispatched **fix** takes a shorter path: see [Fixes without a spec](#fixes-without-a-spec).

### The git lane

The lane on the right shows what happens in git at each step ([spec_pr.py](../scripts/cplat/spec_pr.py), [build.md](../plugins/component/commands/build.md), [land_merge.py](../scripts/cplat/land_merge.py)):

- **The spec** travels alone: a draft PR on `feature/<id>` holding only `docs/specs/<id>/`. On approval, `cplat spec land` squash-merges it into `main`, and the branch is deleted.
- **Plan and build** run on `feature/<id>`, created again from `main` before the plan (step 3). The tester's *red commit* holds only test files. Once the test review is committed, the tests are frozen, and `test-diff` checks every later change to them.
- **Parallel tasks** run on their own branches in worktrees. They merge into `feature/<id>` with `--no-ff`, one task after another, each followed by the gates.
- **The feature PR** is pushed without force and squash-merged into `main`. The land step then deletes the branch itself, remote and local ([ADR-092](adr/092-a-land-settles-what-has-an-obvious-answer.md)).
- **Deployment** happens in the separate gitops repo. The CI of `main` asks it to open a pin-dev PR, which merges itself after CI. The staging pin PR can do the same; a person merges the prod PR.
- *Not drawn:* before the feature PR, `ship land` first merges any gitops PRs the spec needs to land beforehand.

### Worktrees per task

The grey fork at step 6 stands for a short-lived cycle. It runs once per task in a parallel batch of two or more ([build.md](../plugins/component/commands/build.md), [the agent model](AGENTS.md)). Each worktree lives only as long as its task, and nothing from it reaches `main` directly.

| # | Step | What happens |
|---|---|---|
| 1 | **Probe** | Before the first parallel batch, a probe agent reports the worktree's `HEAD`. If no worktree can be created, the build runs the tasks one after another. |
| 2 | **Create** | One coder per task starts in a single message, each in its own worktree on its own branch. The templates set `worktree.baseRef: "head"`, so worktrees usually start from the feature branch; the reset in row 3 makes sure of it. |
| 3 | **Align** | The coder first runs `cplat component build reset <FEATURE_HEAD>`. It moves the clean worktree to the head of `feature/<id>`, where the spec, the plan and the frozen tests are. |
| 4 | **Work** | The coder changes its task's files, runs only its own tests and commits locally with sign-off (`git commit -s`). |
| 5 | **Merge back** | One branch at a time, `cplat component build merge` merges it into `feature/<id>` with `--no-ff`. It refuses a branch without the acceptance tests (and, in the platform repo, unsigned commits). After each merge: `lint-fix`, `test-diff`, `quality`, `validate run`. A lint, type or test failure goes back to that task's coder; a changed acceptance test stops the run. |
| 6 | **Clean up** | `git worktree remove <path>`, then `git branch -d <branch>`, which works only because the branch is fully merged. |
| 7 | **Record** | The task is marked `done` in `plan.md` and committed on its own, so the next merge starts from a clean tree. |

- **A merge conflict** aborts the merge and sets the task aside. The architect corrects the plan's `files`, `depends_on` or `parallel_safe`. The task then runs again on top of the merged work; a conflict is never resolved by hand. Each task gets one re-plan, a build at most 3; after that the run escalates.
- **Tasks in sequence** get no worktree: the coder works directly on `feature/<id>`.

## 3. Each step explained

Every step ends in a gate. Most gates are code that checks what an agent produced. Two are a reviewer's judgement, and the person decides at the start and before prod.

**Define**

1. **Write the spec.** The `product-manager` agent drafts stories, acceptance criteria with IDs (`AC-<spec>.<n>`), non-goals and open questions; the person answers. A criterion that keeps existing behaviour is marked `(guard)` ([ADR-141](adr/141-guard-criteria-pass-at-red-time.md)).
2. **Approve the spec.** `cplat spec check` refuses approval while open questions remain or no criterion exists ([spec.py](../scripts/cplat/spec.py)). Only an approved spec is built or shipped.
3. **Plan.** The `architect` writes `design.md` (decisions and the binding contract) and `plan.md` (tasks with `files`, `covers`, `depends_on`). `cplat spec check` refuses a plan in which a criterion is covered by no task, or parallel tasks share files. It also refuses one written before the criteria last changed (`spec_hash`). A new package must sit in a dependency task of its own ([ADR-142](adr/142-red-missing-dependency-gets-one-dependency-task.md)). Errors go back to the architect twice, then the run stops.

**Prove**

4. **Write failing tests.** Dependency tasks run first, because the tests import their packages. Then the `tester` writes tests tagged with the criterion IDs, *before* any code, and commits only test files. Code checks that every criterion has a test (`cplat spec trace`). It also checks that each test fails *because the behaviour is missing*, not because of a test error; a guard's tests must pass instead. A missing test goes back to the tester once, a wrong failure twice; then the run escalates.
5. **Review the tests (once).** The reviewer checks the new tests once before they're frozen. Findings go back to the tester once; unresolved ones don't block but are listed in the PR ([build.md](../plugins/component/commands/build.md)).
6. **Implement.** Coders work in parallel worktrees where tasks are independent, otherwise one after another. Each is done when the acceptance tests of its criteria pass. After each task merge, `cplat spec test-diff` compares the acceptance tests with their frozen state.
7. **All green, three times.** Every acceptance test must pass. Then the spec's acceptance tests and every changed test file run three times at once (not for Java and .NET). A test that fails only sometimes goes to the tester as flaky.
8. **Full local CI.** `devbox run ci` runs lint, types, tests and security scans. Only the agent that owns a red gate is called (2 rounds). A vulnerable dependency is bumped by `cplat deps patch`, the only thing allowed to bump, with 2 rounds of its own ([ADR-034](adr/034-fixable-dependency-findings-are-patched-by-the-run.md)).
9. **Verify against the spec.** The `reviewer` checks for each criterion that its tests *"assert the outcome it states"* ([reviewer.md](../plugins/svc/agents/reviewer.md)). It looks for code the non-goals exclude, files outside the plan and contract differences. It writes `verification.md`; every criterion must be `met`, else the coder gets two more cycles.

The test-diff of step 6 refuses any change except formatting, rule-named lint suppressions and type-only lines. A test an agent made stricter passes only if no test is removed or skipped, no criterion dropped and no assertion lost. Such a test is listed for the reviewer, and any other change stops the run.

In step 9, `cplat spec mutate` reports how many injected faults the tests catch. It never fails the build.

**Merge**

10. **Open the PR.** `cplat component ship pr` runs the full CI once more and pushes only if it's green.
11. **Land.** GitHub CI runs on the PR; `cplat` merges when the conditions in [section 1](#what-green-means-exactly) hold.

**Deploy**

12. **Deploy to dev.** The gitops repo's `pin-dev` PR merges on green CI, Argo CD deploys, and smoke tests run against dev. A red smoke escalates and files an issue. The platform itself doesn't roll back ([ADR-040](adr/040-smoke-tests-against-a-deployed-environment.md)), though an engine at `act` may roll dev back ([autonomy](autonomy.md)).
13. **Staging, then prod.** Staging follows a green dev smoke automatically only if `promote: after-dev-smoke` is set. Prod is always a person's reviewed PR ([ADR-041](adr/041-staging-follows-green-dev-smoke.md)).

While a ship run is unfinished, a `Stop` hook keeps the session from ending. In the build phase it names the untraced criteria and red tests ([hooks.json](../plugins/shared/hooks/hooks.json)). Two stops without progress escalate the run.

## 4. How confidence is built

Five layers: every criterion is traceable, and the frozen tests are guarded against weakening. A separate reviewer judges the result, CI runs twice, and smoke tests check the deployed result. The tests' strength and the reviewer's judgement are the weakest links.

### The layers

| Layer | What it does | Steps | Checked by |
|---|---|---|---|
| **Traceability** | Every criterion has an ID, a task that covers it, tests that name it and a verdict in `verification.md` | 1, 3, 4, 9 | Code (spec check, trace); model (verdict) |
| **Test integrity** | Tests come first, fail for the right reason, are frozen while code is written, and must pass three times | 4, 6, 7 | Code (`--red`, test-diff, repeat run) |
| **Independent judgement** | A separate reviewer checks the tests once and the result against each criterion | 5, 9 | Model |
| **CI, twice** | The full CI runs locally before the push and again on the PR | 8, 10, 11 | Code |
| **Runtime evidence** | Smoke tests against the deployed dev environment | 12 | Code |

### Where confidence is weakest

- **`cplat spec trace` is textual.** It finds tests that *mention* a criterion. Whether they pass comes from the test run, and whether they test the right thing comes from the reviewer.
- **A "stricter" test is judged by simple counts** (tests, criteria, assertions). The code says so itself: *"Not a proof of strictness"* ([spec.py](../scripts/cplat/spec.py)).
- **`cplat spec trace` and `test-diff` run inside the build**, because the build instructions call them. PR CI doesn't repeat them; the template's spec check there only warns.
- **The test review runs once and doesn't block.** The mutation check only reports and works only for Python.
- **The reviewer is a model.** Its read-only role is a prompt rule; it has the tools to write ([reviewer.md](../plugins/svc/agents/reviewer.md)).
- **No coverage threshold** is set in the Python template, so the fix PR's "coverage ≥ 80%" box isn't enforced there. The TypeScript and .NET templates set 80%.

### Fixes without a spec

A dispatched `/component:fix` has a shorter chain ([fix.md](../plugins/component/commands/fix.md)):

- one coder makes the change; then quality and the tester run, with at most 2 cycles each;
- the tester adds *"any missing tests for the changed code paths"*;
- **no regression test is required**; only the operations engine's guardrails demand one;
- `devbox run security` isn't run by the fix pipeline itself, only by the PR's CI ([fix-pr.md](../plugins/component/references/fix-pr.md)).

So a dispatched fix rests mostly on CI and the triage decision. The engine's fixes are held to a higher bar: regression test, second review, size limits.

## 5. Architecture constraints

Architecture is set up front (templates, the contract, the plan) and checked at the end by the reviewer. Little of it is checked by code.

| Constraint | How it's kept | Checked by |
|---|---|---|
| **Golden-path structure** | Each repo starts from a template for its [shape](GLOSSARY.md#shape): service, library, web or gitops ([shapes.yml](../shapes.yml)) | Set up front |
| **The contract** | The contract in `design.md` is *"binding"* and is given verbatim to the tester and coders ([design format](../plugins/svc/skills/spec-format/references/design.md)); the reviewer flags differences | Model |
| **Files per task** | Parallel tasks may not share files; a merge conflict means the plan was wrong and is re-planned, never resolved by hand | Code |
| **Files outside the plan** | The reviewer lists them as deviations | Model; no code check |
| **Contracts across repos** | For multi-repo plans, a provider contract check turns the provider's PR red. It exists in the Python service template and covers six kinds of input rule ([contract_pytest.py](../templates/service-python/scripts/contract_pytest.py)) | Code |
| **Manifests live in the gitops repo** | `shapes.py check` keeps them out of the templates ([ADR-017](adr/017-gitops-owns-manifests.md)); in component repos it's a prompt rule only ([rule register](rules/register.yml)) | Code (templates); prose (repos) |
| **Cluster policies** | Kyverno, opt-in: audit in dev and staging, enforce in prod; an offline check fails the gitops PR ([ADR-022](adr/022-kyverno-policies.md)) | Code |

**Known gaps:**

- *"The contract check of an API is not built yet"* ([domain model](DOMAIN-MODEL.md)), outside the cross-repo case above.
- No layering or dependency-rule tool (import-linter, ArchUnit, dependency-cruiser and similar) in the templates.
- No step checks the code against the ADRs; the reviewer reads the spec, the contract and the plan.

## 6. Security constraints

The CI security job is a hard gate for every merge. Around it: dependency patching, narrow permissions for unattended sessions, supply-chain rules and runtime policies.

| Layer | What it does | Blocks the merge? |
|---|---|---|
| **CI security job** | `pip-audit` (fails on any vulnerability), `detect-secrets` (new secrets) and `bandit` in the Python template ([ci.yml](../templates/service-python/.github/workflows/ci.yml), [ADR-034](adr/034-fixable-dependency-findings-are-patched-by-the-run.md)) | **Yes:** land needs every check green |
| **During the build** | A red security gate goes to `cplat deps patch` (2 rounds); no fix released → escalate. A critical secrets or `bandit` finding escalates at once ([build-security-red.md](../plugins/component/references/build-security-red.md)) | Yes, by escalation |
| **`security` agent** | Reports only. CRITICAL findings *"block release"*; HIGH ones are *"documented"* and the pipeline continues ([security.md](../plugins/shared/agents/security.md)) | CRITICAL only |
| **Supply chain** | Actions pinned by SHA, least-privilege permissions, Dependabot. Trivy and an SBOM run only when an image is published, not on PRs: release tags fail on findings, `main` only reports. Accepted findings need a reason and an expiry in `.trivyignore.yaml`. Image signing is deliberately left out ([ADR-019](adr/019-supply-chain-hardening.md)) | At release only |
| **Unattended sessions** | Allowed: the feature branch, `commit -s`, push without force, `gh pr create`. Refused: force push, pushing to the default branch, merging. A preflight checks this before the first session ([ADR-076](adr/076-an-unattended-run-gets-its-permissions-per-session-from-a-checked-run-allowlist.md)) | Prevents bypassing the land step |
| **Runtime** | Non-root images; Kyverno policies (opt-in); secrets only through External Secrets, and the render refuses secret-looking values ([ADR-022](adr/022-kyverno-policies.md), [ADR-018](adr/018-secrets-with-external-secrets-operator.md)) | At deploy |
| **Hard rules** | Enforced by code: acceptance tests fixed (test-diff, inside the build), only approved specs built, no secrets in git (CI) ([rule register](rules/register.yml)) | Yes; test-diff isn't repeated in PR CI |

**Known gaps:**

- *"GitHub Free offers no branch protection"*: a person with write access can still push to `main` ([ADR-028](adr/028-unattended-delivery-without-branch-protection.md)).
- No image-signature verification in Kyverno ([ADR-022](adr/022-kyverno-policies.md)).
- The `security` agent lets HIGH findings through. Trivy doesn't scan before the merge and only reports on `main` ([ADR-019](adr/019-supply-chain-hardening.md)).
- No CodeQL, gitleaks or similar code analysis in the Python template.
