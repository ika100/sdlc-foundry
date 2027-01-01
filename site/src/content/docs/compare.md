---
title: "AI SDLC tools and frameworks compared"
description: "A platform team for a small team: what sdlc-foundry does that the spec-driven frameworks, coding agents and DevOps agents we compared do not, ranked by value, with the method and the sources."
sidebar:
  label: Compared with others
  order: 5
---

AI coding tools in 2026 fall into three groups, and each covers one part of the way from an idea to running software:

- **[Spec](/sdlc-foundry/reference/glossary/#spec)-driven frameworks** ([GitHub Spec Kit](https://github.com/github/spec-kit), [Kiro](https://kiro.dev/docs/specs/), [BMAD-METHOD](https://github.com/bmad-code-org/BMAD-METHOD), [OpenSpec](https://github.com/Fission-AI/OpenSpec), Claude Code plugin sets such as [ClosedLoop](https://github.com/closedloop-ai/claude-plugins)) turn a request into a spec, a plan and code. They stop at the code or the pull request.
- **Coding agents** (GitHub Copilot's coding agent, Devin, the cloud agents of Grok Build, formerly Cursor) take an issue and return a pull request. Merging, deploying and checking the result stay with you.
- **DevOps and GitOps agents** (GitLab Duo Agent Platform, Harness, kagent, Akuity) work on pipelines and [clusters](/sdlc-foundry/reference/glossary/#cluster). They do not build a feature from a spec.

sdlc-foundry is both halves: **a platform team for a small team**. Agents build the feature, the platform runs it, and you decide only what matters. A spec you approve becomes tested code that is merged, deployed through GitOps and checked in a running [environment](/sdlc-foundry/reference/glossary/#environment). What happens there comes back as the next issue.

The platform half is included: one `system.yaml` renders every Kubernetes manifest, with secrets created in the cluster (no value in git), Postgres, cache, broker and buckets, OpenTelemetry, Kyverno policies, autoscaling and backups. Coding frameworks render no infrastructure, and developer platforms (Backstage, Port, Humanitec) do not build features with agents.

That combination shows in ten things none of the compared tools does.

## Ten things none of them does, ranked by value

Ranked by what each saves a small team: the work it takes off people, and the risk it removes.

| # | What sdlc-foundry does | Why it matters | What the others do |
|---|---|---|---|
| 1 | **From an approved spec to a feature running in dev, unattended.** `/component:ship` plans, writes failing acceptance tests, builds, reviews, opens the PR, merges on green CI, deploys through GitOps and runs the spec's smoke tests in dev. Your one decision is the spec. | The work after "the PR is open" (CI rounds, merge, pin, sync, smoke) is where features wait for days. | Spec Kit, Kiro, BMAD and OpenSpec stop at code; Copilot, Grok Build and Devin stop at a pull request (Devin can auto-merge after review, none deploys). |
| 2 | **Acceptance tests are written first and locked.** `cplat spec test-diff` refuses a change to them unless a fixed rule or an independent review accepts it; a correction waits for your approval before the merge. | An agent that may edit the tests can make any build green. | Spec Kit asks for tests first; nothing we found stops an agent from weakening them later. Standalone lock tools exist ([agent-referee](https://github.com/vanovri/agent-referee)) but are not part of a delivery flow. |
| 3 | **Every criterion traces to production.** `cplat spec trace --chain` shows, per acceptance criterion: issue, spec, tests, reviewer verdict, merged PR, release and the version running in dev, staging and prod. | An audit or a "is this live?" question has one answer instead of an afternoon of digging. | Spec Kit links design choices to requirements; none links a criterion to what is deployed. |
| 4 | **Everything that can be code is tested code.** Checks, pushes, CI waits, merges, pins, smoke tests and promotions are `cplat` commands with more than 11,000 tests; agents do only the judgement work. | A prompt-only gate is skipped or misread on a bad day; a script answers the same every time. | Spec Kit's and BMAD's gates are checklists the model applies to itself; Kiro hooks run your own shell commands. |
| 5 | **Running systems file their own issues.** Red smoke tests, firing alerts (polled every 15 minutes), platform failures (one issue per signature) and a weekly retro with evidence-checked spec proposals all end as deduplicated issues you route in one triage. | Problems reach the backlog without someone watching dashboards. | Grok Build's Rollouts opens an issue when a deployed change regresses, and Akuity opens an incident when an application degrades. BMad Loop runs a retro per epic. We found none that also files red smoke tests, platform failures and a retro into the same deduplicated backlog. |
| 6 | **Prod runs the exact image staging tested.** Promotion compares registry digests and pins a release tag through a reviewed pull request that shows the evidence. | "It worked in staging" stays true in prod. | Not covered by the spec-driven frameworks or coding agents; DevOps platforms leave it to your pipeline design. |
| 7 | **One spec across several repos.** A system spec is split into one slice per repo with a validated, dependency-ordered plan and the contract between them; `/system:ship` ships them in that order to a running system. | Cross-service features are where hand-coordinated agents drift apart. | OpenSpec's Stores (beta) plan one change across repos; none ships them in order to a running system. |
| 8 | **Every generated repo stays current.** `/platform:fleet update` brings each repo built from the templates to the current release, one reviewed PR per repo, keeping the files the project owns. | Templates usually rot the day after scaffolding. | Spec Kit, BMAD and OpenSpec update one project at a time when you run their update inside it. |
| 9 | **Runs have a budget and stop on repeated failure.** One budget per run tree (default 180 minutes, 60 agent calls, 6 CI reruns, $15), a stop after two equivalent failures without progress, and the cost of every delivered feature in the run records. | Unattended runs cannot loop silently or burn money. | BMad Loop caps the attempts and review rounds of a story and ends a silent session as stalled. Hosted agents meter usage per seat or credit. We found no framework with one budget of time, agent calls, CI reruns and cost for a whole run. |
| 10 | **Autonomy is declared per environment, in git.** `system.yaml` sets per environment how far an always-on engine may fix a running system (observe, advise, propose, act), with limits: changed files and lines, a regression test, a second review, merges per day, a time window. Every action can be undone within a window, a pause acts at once, and an engine never promotes forward. | Letting automation fix production is safe only when the limits are reviewed like code and can be taken back. | kagent pauses an agent until a person approves or rejects a single tool call. Akuity sets tool policies (auto-approve, approval needed, deny) per cluster, namespace or application in its portal. We found none that declares levels and limits per environment in git, with an undo window and a pause. |

## Where others are ahead

- **Watching each change after it deploys.** Grok Build's Rollouts writes a plan of signals for each pull request. It checks them against logs, metrics and traces when the change deploys and again up to three days later. On a regression it opens an issue that names the suspected change. sdlc-foundry runs smoke tests and polls alerts, but does not watch each change.
- **Portability.** Spec Kit works with more than 30 coding agents; sdlc-foundry runs on Claude Code only.
- **An IDE experience.** Kiro builds specs into its editor; sdlc-foundry works in the terminal.
- **Any stack, any host.** The frameworks above work in any repository. sdlc-foundry generates Python, Java, Go, TypeScript, .NET and Next.js [components](/sdlc-foundry/reference/glossary/#component), needs GitHub (github.com or GitHub Enterprise), and deploys to Kubernetes.
- **Maturity.** It is a young, single-maintainer project; see the [honest limits](/sdlc-foundry/fit/#honest-limits).

## Autonomy compared

How much does each tool do without a person? The scale comes from Feng, McDonald and Zhang: [*Levels of Autonomy for AI Agents*](https://knightcolumbia.org/research/levels-of-autonomy-for-ai-agents) (Knight First Amendment Institute, 2025). It names five levels after the role of the user. A higher level is not better. It says how little the person is involved, not how good the result is.

| Level | The user… | The agent… |
|---|---|---|
| **L1** Operator | drives planning and decisions | supports on demand |
| **L2** Collaborator | plans and works alongside the agent | executes delegated parts |
| **L3** Consultant | gives feedback and preferences | leads planning and execution |
| **L4** Approver | is asked only for blockers and sign-off | works alone |
| **L5** Observer | watches | runs fully alone and works around blockers |

The levels below are read from the documentation and the source, not measured in runs. Each part gets its own level, as the paper recommends.

![Autonomy levels by phase of the software lifecycle for sdlc-foundry and the BMad Method: both start at L2 to L3, sdlc-foundry runs at L4 through the merge and up to L5 in operations, while core BMad stops before the push and does not cover release and operations](/sdlc-foundry/img/autonomy-levels.svg)

| Phase | sdlc-foundry | BMad Method |
|---|---|---|
| Requirements | **L2** `explore`, **L3** `spec` | **L2** Analyst, **L3** PM writes the PRD |
| Planning | **L3** `plan`, close to L4 | **L3** architecture review and story breakdown |
| Build | **L4** `build`, `fix` | **L3** full route, **L4** one-shot route and `bmad-build-auto` |
| Review and QA | **L4** verification rounds inside `build` and `ship` | **L3** interactive code review, **L4** opt-in non-interactive |
| Merge | **L4** `ship` merges on green CI | **L1** a person pushes and opens the PR, **L4** BMad Loop (beta) merges locally without a PR |
| Release and deploy | **L1** prod promotion, **L4** release and the dev deploy | Not covered |
| Operations | **L1** to **L4** by [policy](/sdlc-foundry/guides/autonomy/), **L5** at `act` and for auto-filed issues | Not covered |

Four things stand out:

1. **Both deliver code at L4, but stop in different places.** Core BMad commits locally and leaves the push and the PR to a person. sdlc-foundry merges a PR on green CI and waits for the dev deploy.
2. **The person signs off in different places.** In sdlc-foundry you decide at the start, when you approve the spec, and before prod. See [The delivery flow](/sdlc-foundry/concepts/delivery-flow/).
3. **Only sdlc-foundry covers release, deploy and operations.** Its L5 parts are narrow and declared, with logs and an off-switch.
4. **Only sdlc-foundry declares its levels** in a policy per [environment](/sdlc-foundry/reference/glossary/#environment), with caps and a pause. In BMad, the level belongs to each skill.

The controls the paper asks for at each level:

| Level: control | sdlc-foundry | BMad Method |
|---|---|---|
| **L2:** take over and edit | Yes: explore and spec are dialogues | Yes: every planning step is a dialogue |
| **L3:** pause, change, resume | Yes: amend and approve a spec; runs resume from checkpoints | Yes: checkpoints with approve and continue |
| **L4:** approvals set in advance | Yes: spec approval, `--no-merge`, `gates.approve_specs` | Partly: per skill and route |
| **L4:** blockers escalated | Yes: a cause and a suggested answer | Yes: `blocked` with a reason |
| **L5:** activity logs | Yes: run records, engine audit log | Not applicable: no L5 part |
| **L5:** off-switch | Yes: engine pause, `cplat dispatch pause`, `CPLAT_AUTO_ISSUES=off` | Not applicable |
| **Budget** | Yes: dispatcher budgets, run limits, engine caps | Partly: only in BMad Loop |

Our own rating is **L4 at the high end** for code delivery. One approval, the spec, takes a feature to the merge and the dev deploy. The levels are declared and can be controlled. They are not yet measured. The paper's fuller method would run a fixed set of tasks with a person on standby and log each request for help. The run records already count escalations, which is the raw data for it.

One weak spot: a single early approval carries a lot of weight. Review the spec with care, as [Reviewing a spec](/sdlc-foundry/guides/reviewing-a-spec/) describes.

## How we compared

The other tools were compared on 2026-11-04 from their own documentation (README, docs pages) and, where none covered a point, recent independent write-ups. The sdlc-foundry column was checked again on 2026-12-19 against release 5.42.1: every claim in it still holds. A tool counts as "not doing" something when its documentation does not describe it; tell us in an [issue](https://github.com/ika100/sdlc-foundry/issues/new/choose) when that is out of date and we will correct the page.

Rows 5, 9 and 10 and the first point of "Where others are ahead" were read again on 2026-12-27 from the tools' own documentation. Cursor has been named Grok Build since 2026-11-30.

Sources:

- [Spec Kit](https://github.com/github/spec-kit) and its [method](https://github.com/github/spec-kit/blob/main/spec-driven.md)
- [Kiro specs](https://kiro.dev/docs/specs/) and [hooks](https://kiro.dev/docs/hooks/)
- [BMAD-METHOD](https://github.com/bmad-code-org/BMAD-METHOD)
- [OpenSpec](https://github.com/Fission-AI/OpenSpec)
- [ClosedLoop plugins](https://github.com/closedloop-ai/claude-plugins)
- [BMad Loop features](https://github.com/bmad-code-org/bmad-loop/blob/main/docs/FEATURES.md)
- [Grok Build Rollouts](https://docs.grok.com/build/agents-window/rollouts)
- [Copilot coding agent limits (Microsoft Learn)](https://learn.microsoft.com/en-us/training/modules/github-copilot-code-agent/2-security-risks-limitations-copilot-code-agent)
- [Cursor and Windsurf background agents and deployment](https://bex.co/blog/2026/07/18/ai-ide-background-agents-deploy-gap)
- [Devin and its deployment flow](https://www.deployhq.com/guides/devin)
- [GitLab Duo issue to merge request flow](https://docs.gitlab.com/user/duo_agent_platform/flows/issue_to_mr/)
- [GitLab Duo deployment agent](https://about.gitlab.com/blog/automate-deployment-with-duo-agent-platform/)
- [Harness AI agents](https://www.harness.io/press-and-news/harness-adds-autonomous-ai-agents-to-automate-devops-workflows)
- [kagent](https://kagent.dev/) and its [approval of tool calls](https://github.com/kagent-dev/kagent/blob/main/docs/architecture/human-in-the-loop.md)
- [Akuity agents](https://akuity.io/blog/beyond-dashboards-ai-agents-for-gitops-operations), their [tool policies](https://docs.akuity.io/ai-agents/capabilities/) and the [On-Call Agent](https://docs.akuity.io/intelligence/akuity-agents/on-call-agent)
- [autonomy per environment](/sdlc-foundry/guides/autonomy/)
- [developer portals in 2026](https://northflank.com/blog/top-internal-developer-portals)
- [agent-referee](https://github.com/vanovri/agent-referee)
