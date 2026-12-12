# How autonomous sdlc-foundry is

This page is for anyone who wants to know how much sdlc-foundry does without a person, phase by phase. It rates each part on a published five-level scale, compares it with the BMad Method, and names the weak spots.

**Reading time:** 3 minutes for [At a glance](#at-a-glance) and [the rating](#the-rating); 15 minutes for everything.

The scale comes from K. J. Kevin Feng, David W. McDonald and Amy X. Zhang: [*Levels of Autonomy for AI Agents*](https://knightcolumbia.org/research/levels-of-autonomy-for-ai-agents) (Knight First Amendment Institute, 2025; [arXiv 2506.12469](https://arxiv.org/abs/2506.12469)). The classifications are read from the source and the documentation, not measured in runs. Each one names the facts it rests on.

## At a glance

**Where each part sits** (L1 = the person drives, L5 = the agent runs alone):

| | **L1** Operator | **L2** Collaborator | **L3** Consultant | **L4** Approver | **L5** Observer |
|---|---|---|---|---|---|
| **sdlc-foundry** | `/platform:next` · prod promotion · engine at `observe` / `advise` | `explore` | `spec` · `plan` (L3 → L4) | **`build` · `ship`** · `fix` · `release` · `fleet` · dispatcher · engine at `propose` | Auto-filed issues · engine at `act` (inside guardrails) |
| **BMad Method** | the `bmad` agent's "what's next" · push and PR | Analyst (Clarify) | PM and PRD · architecture · story breakdown · `bmad-build` full route · interactive code review | `bmad-build` one-shot route · `bmad-build-auto` · batch runs of ready stories · BMad Loop (beta) | — |

**Four takeaways:**

1. **Both deliver code at L4, but stop in different places.** Core BMad commits locally and leaves push and PR to a person. Its beta companion tool BMad Loop can merge locally, without a PR. sdlc-foundry merges a PR on green CI and waits for the dev deploy.
2. **The person signs off in different places.** In core BMad, a person decides at several checkpoints and opens the PR. In sdlc-foundry, a person decides at the **start** (approving the [spec](GLOSSARY.md#spec)) and before **prod**.
3. **Only sdlc-foundry covers release, deploy and operations**, and only it has L5 parts: auto-filed issues and the operations engine at `act`. Both are narrow and declared, with logs and an off-switch.
4. **Only sdlc-foundry declares its levels** in a policy per [environment](GLOSSARY.md#environment), with caps and a pause. In BMad, the level is a property of each skill and its options.

## By SDLC phase

![Autonomy levels by SDLC phase for sdlc-foundry and the BMad Method: both start at L2 to L3; sdlc-foundry runs at L4 through the merge and up to L5 in operations, while core BMad stops before the push, its beta BMad Loop merges locally, and release and operations are not covered](img/autonomy-levels.svg)

**How to read it:** each mark is a level at which at least one part of that phase runs. The line between marks doesn't mean the levels in between occur. A higher level isn't better: it says how little the person is involved, not how good the result is.

| Phase | sdlc-foundry | BMad Method |
|---|---|---|
| Requirements | **L2** `explore` · **L3** `spec` | **L2** Analyst · **L3** PM writes the PRD; in an organization, its validation gates the next phase |
| Planning | **L3** `plan`, borderline L4: the person may review it, but isn't asked | **L3** architecture review and story breakdown approval |
| Build | **L4** `build`, `fix` | **L3** `bmad-build` full route (plan checkpoint) · **L4** one-shot route, `bmad-build-auto` |
| Review and QA | **L4** verification and fix rounds inside `build` and `ship` | **L3** `bmad-code-review`, interactive by default · **L4** non-interactive, opt-in |
| Merge | **L4** `ship` merges on green CI (`--no-merge` stops at the PR) | **L1** a person pushes and opens the PR · **L4** BMad Loop (beta) fast-forwards the target branch locally, without a PR |
| Release and deploy | **L1** prod promotion · **L4** `/component:release`, `/system:release`, the dev deploy, staging if configured | Not covered |
| Operations | **L1** engine at `observe` / `advise` · **L4** `propose` · **L5** `act`, auto-filed issues | Not covered |
| Choosing the next work | **L1** `/platform:next` · **L4** dispatcher, close to L5 with `approve_specs: self` | **L1** the `bmad` agent advises · **L4** a batch run over the ready stories; BMad Loop (beta) works through a sprint |

Not shown: the platform's own upkeep (`/platform:fleet`, `/platform:release`, `/issue:report`), all at L4.

## The scale

The paper defines autonomy as *"the extent to which an AI agent is designed to operate without user involvement"*. That is a design decision, separate from capability. The five levels are named after the user's role:

| Level | The user… | The agent… | Controls the user needs |
|---|---|---|---|
| **L1** Operator | drives planning and decisions | supports on demand; doesn't act without approval | Full control of the workflow |
| **L2** Collaborator | plans and works alongside the agent | executes delegated parts in parallel | Take over or edit at any time |
| **L3** Consultant | gives feedback and preferences | leads planning and execution | Pause, request changes, resume |
| **L4** Approver | is asked only for blockers and sign-off | works alone; shows its plan for transparency only | Specify in advance what needs approval |
| **L5** Observer | watches | runs fully alone and works around blockers | Activity logs and an emergency off-switch |

**Caveats:**

- **Per part, not per method.** The paper recommends mixing levels where several agents work together, so both are classified part by part.
- **Read, not measured.** The paper calls code inspection a *preliminary* step that misses the interaction with the user. Its fuller method measures how much involvement an agent asks for; see [How to measure instead of read](#how-to-measure-instead-of-read).
- **Naming clash.** The engine level `observe` means the *engine* only watches: low autonomy. The paper's L5 "user as **observer**" means the *user* only watches: the highest autonomy. Engine levels are always in code font here; the paper's are L1–L5.

## sdlc-foundry in detail

The operations engine named below is a separate project, not part of this repo. sdlc-foundry declares its levels, guardrails and contract ([autonomy](autonomy.md)), so the engine's behaviour is read from that contract.

### L1: the person operates

- **`/platform:next`** shows where you are and offers choices.
- **`/instance:promote` to prod** is always a person's action; no engine promotes.
- **The engine at `observe` / `advise`** records, triages and notifies; the person does any fix.

### L2: the person collaborates

- **`/component:explore`, `/system:explore`**: a read-only dialogue that ends in a DECIDED block.

### L3: the person is consulted

- **`/component:spec`, `/system:spec`**: the `product-manager` agent drafts; the person answers open questions and approves. Approval is refused while open questions remain.
- **`/component:plan`, `/system:plan`**: the architect or planner writes the plan and `cplat` checks it. The person can review it, but isn't asked to (L3 → L4).

### L4: the person approves

- **`/component:build`**: after spec approval, red tests, coders, QA and verification run on their own. It escalates with a cause, a decision with suggested answers, and stops at the PR.
- **`/component:ship`, `/system:ship`**: after spec approval, plan, build, PR, **merge on green CI** and wait for dev. Approval is set in advance (spec approval, `--no-merge`). `/system:ship` answers a repo's `decision` escalations itself with the suggested answer.
- **`/component:fix`**: a small change through coder, quality and tester, without a spec.
- **`/component:release`, `/system:release`**: once started, they tag, merge the follow-up PR and close linked issues on their own. `/system:release` tags and closes linked issues. Its follow-up PRs merge in the background (`cplat next` names one that does not). They stop only when a gate fails.
- **`/platform:release`, `/issue:report`**: ask before the consequential step (merge and tag; sending the issue).
- **`/platform:fleet`**: after a dry-run preview and the person's go-ahead, it opens one update PR per repo and merges the routine ones on green CI.
- **The dispatcher** (`cplat dispatch`, [the dispatcher](dispatch.md)) picks work, starts runs and merges within a committed policy. People triage issues, approve specs and answer decisions in an inbox. A triaged fix needs no further approval, so the triage is the approval in advance. With `gates.approve_specs: self`, triage is the only human step left, which comes close to L5.
- **The engine at `propose`** opens fix PRs; a person signs off each merge.

### L5: the person observes

Both parts are narrow, with logs and an off-switch:

- **Auto-filed issues** ([ADR-033](adr/033-auto-filed-issues-with-signatures.md)): platform-defect escalations, smoke failures and alerts are filed redacted and deduplicated. By default at most 10 new issues per 24 hours per repo and machine; the rest wait. Off-switch: `CPLAT_AUTO_ISSUES=off`.
- **The engine at `act`**: inside the guardrails, it merges fixes and rolls back without asking. Every action is logged with the policy that allowed it; a pause acts at once, and one undo is possible. **Outside the guardrails it falls back to L4**, and prod is capped at `act`.

## BMad Method in detail

The [BMad Method](https://docs.bmad-method.org/) is an open-source method of named agents and skills for planning and building with AI. This section reads its official documentation at v7.2.1 (7 December 2026). The person starts each step by skill name or a plain request; the docs say *"the activities are not a sequence"* ([how BMad works](https://docs.bmad-method.org/start/how-bmad-works/)).

- **L1:** the `bmad` agent answers "what's next" and the person picks. After a build, the person pushes: *"push the branch, open your PR"* ([build a change](https://docs.bmad-method.org/build/build-a-change/)). Only a person, or a session they direct, marks a story done.
- **L2:** the Analyst runs brainstorming and research with the person (Clarify).
- **L3:** the PM writes and validates the PRD. In an organization, PRD validation gates UX and architecture, the architecture review gates the epics, and the story breakdown approval gates the build ([plan inside an organization](https://docs.bmad-method.org/plan/plan-inside-an-organization/)). Small work needs no PRD. `bmad-build` on the full route stops at a plan checkpoint, and `bmad-code-review` is interactive by default.
- **L4:** `bmad-build` picks the one-shot route for small changes, which has no plan gate. `bmad-build-auto` runs one story unattended and *"commits locally on success, never pushing to a remote automatically"*. The dev agent can run the ready stories as a batch, one worker per story ([autonomous loops](https://docs.bmad-method.org/build/autonomous-development-loops/)). An intent gap or a review loop that doesn't converge stops a run as `blocked`.

**BMad Loop**, an companion tool in early open beta ([bmad-loop](https://github.com/bmad-code-org/bmad-loop)), goes further. It works through a sprint, one fresh session per story, and squashes each story into one commit. With worktree isolation, it fast-forwards the target branch to the finished story, without a PR. Gates per epic or per approved story spec are optional; a critical escalation pauses the run, and token budgets can warn or enforce.

Tests come with the feature (`bmad-build` writes unit tests alongside it) or after it (`bmad-qa-generate-e2e-tests`). Failing acceptance tests before the code come from an optional module, Test Architect Enterprise (TEA). No release, deploy or operations phase was found. The plan files, review blocks and commits form the audit trail.

**BMad's highest level is L4.** Core BMad ends before the push; BMad Loop ends at a local merge. sdlc-foundry continues through a PR and CI to dev, staging and operations.

## Controls compared with the paper's must-haves

| Level: control | sdlc-foundry | BMad Method |
|---|---|---|
| **L2:** take over and edit | ✓ explore and spec are dialogues | ✓ every planning step is a dialogue |
| **L3:** pause, request changes, resume | ✓ spec amend and approve; unit sessions resume from checkpoints | ✓ checkpoints with approve and continue, approve and stop, or review the plan |
| **L4:** approvals specified in advance | ✓ declared: spec approval, `--no-merge`, `gates.approve_specs` | ◐ per skill and route (`plan_checkpoint`, `done_checkpoint` in unattended runs); BMad Loop's gate mode |
| **L4:** blockers escalated | ✓ cause plus suggested answer; inbox | ✓ `blocked` with a reason |
| **L5:** activity logs | ✓ run store, engine audit log, daily digest | — (no L5 part); plan files and commits as a trail |
| **L5:** off-switch | ✓ engine pause, `cplat dispatch pause`, `CPLAT_AUTO_ISSUES=off` | — (BMad Loop pauses on a critical escalation) |
| **Stated maximum level** (like the paper's *autonomy certificate*) | ◐ self-declared per environment and [component](GLOSSARY.md#component); raising needs a merged PR, lowering acts at once | ✗ |
| **Budget** | ✓ dispatcher budgets in USD or plan usage; run and time limits for headless runs; engine caps per day | ◐ only in BMad Loop: token budgets that warn or enforce |

✓ present · ◐ partly · ✗ missing · — not applicable

## The rating

| Question | Rating | Why |
|---|---|---|
| How autonomous is code delivery? | **L4, high end** | After one approval, `ship` runs to the merge and the dev deploy alone. Self-approval of specs brings the dispatcher close to L5. |
| Are the levels declared and controllable? | **Strong** | A policy per environment, caps per component, a pause, budgets, and changes that loosen only through a merged PR. |
| Do the controls match the level? | **Mostly** | Every L5 part has a log and an off-switch; every L4 part escalates with a cause. The L4 gate itself is a single, early approval. |
| Is the trust behind the merge earned? | **Good for well-specified changes** | Frozen, traced tests and two CI runs back it ([When the platform merges on its own](auto-merge.md)). Test strength and a model as reviewer are the weak links. |
| Is the level measured? | **Not yet** | The levels are read from the design. Run records count escalations, but no assisted evaluation has been run. |

**Where autonomy outruns the controls:**

- **One simple approval.** The paper notes that when one simple approval lets an L4 agent reach the same outcome as an L5 agent, their risks are similar. The spec approval is such an approval, so its review deserves care ([reviewing a spec](REVIEWING-A-SPEC.md)).
- **Self-reported guardrail facts.** The engine reports its own regression result and second review. Facts from CI or an independent reviewer would be stronger.
- **Size stands in for risk.** File and line limits measure size, not danger, and a wrong criticality class opens the gate.
- **Delivery switches are coarse.** Delivery uses `gates.approve_specs` and `--no-merge`; `gates.merge` allows only `green-ci` so far. The per-action policy of the engine doesn't reach delivery yet.

**Compared with BMad:** core BMad keeps a person in the loop at the phase boundaries and at the push, which caps its risk and its throughput. BMad Loop removes those stops but merges locally without a PR, so no PR checks gate its merge. sdlc-foundry trades those checkpoints for code gates and declared policy. That pays off where specs are good and CI is strong, and it costs most where either is weak.

## Rules as a general autonomy control

For its operations engine, sdlc-foundry controls autonomy with declared rules instead of fixing it in each part ([autonomy](autonomy.md), [autonomy.py](../scripts/cplat/autonomy.py)):

| Part | How it works |
|---|---|
| **Level per scope** | A level per environment (`observe` … `act`). A component can only *lower* it (`max`). Fixed limits: prod at most `act`, the engine never merges a spec (only fixes), and it never promotes. |
| **Guardrails** | Each fix is checked against its route, criticality, files and lines, a regression test, a second review, the daily budget and a time window. Inside all of them, the engine merges alone; outside any, a person decides. **A missing fact counts as outside.** |
| **Loosen slowly, tighten at once** | `compare()` rates each field as tighter, looser or unchanged. Loosening takes effect only after a merged PR; tightening and pausing act at once. |
| **Audit trail and undo** | Every action is logged with the level and policy commit that allowed it; one undo within `undoWindow`. |

The guardrails are code (`outside()`), not model judgement. They are the L4 control *"specify in advance what needs approval"*, made exact. An action inside every guardrail runs at L5 for that kind of action; outside, it falls back to L4.

**A second layer: rules in prompts.** Agent and command prompts mark each rule as a **Hard rule**, never departed from, or a practice. The agent may depart from a practice where its purpose doesn't apply, naming the departure and its reason. The [rule register](rules/README.md) records every rule with its class and reason, and CI checks it. The policy decides *what* an agent may do alone; the register decides *how freely* it works while doing it.

**Limits:** rules decide between L4 and L5 or deny an action. How often an agent asks *during* the work (L2–L3) stays a matter of each command's design.

## How to measure instead of read

The paper's *assisted evaluation* would turn these readings into measured levels:

1. Run a pipeline on a fixed set of tasks, with a standby person who answers when asked.
2. Log every request for involvement: approval, feedback or takeover.
3. Start with no help (L5) and add involvement round by round, approvals first, until the pipeline reaches the success threshold. To save runs, start at the expected level: L4 for code delivery.

The run store already records escalations and their causes per run (`cplat platform runs report`), which is the raw data for step 2.
