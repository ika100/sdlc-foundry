# The documents behind a spec

This guide is for anyone who wants to know which documents take a feature from a request to a done [spec](GLOSSARY.md#spec), who writes each one, and how they connect.

**Reading time:** 3 minutes.

A feature is described, planned, built and verified from one folder: `docs/specs/<NNN>-<slug>/` ([ADR-026](adr/026-feature-specs.md), [spec format](../plugins/svc/skills/spec-format/SKILL.md)). The picture shows the documents in that folder and around it.

![The documents sdlc-foundry uses to take a feature from a request to a done spec: inputs, the spec, approval, then design, plan, acceptance tests and verification, tied together by criterion IDs](img/spec-documents.svg)

[Open the picture full size](img/spec-documents.svg)

## How to read it

1. **Inputs.** A person describes the feature with `/component:spec`. The spec can track GitHub issues (`tracks:`). It can also start from an exploration that ends in a `DECIDED` block, or come from a [system](GLOSSARY.md#system) plan that writes one spec per repo (`parent:`). See the [spec command](../plugins/component/commands/spec.md), [explore](../plugins/component/commands/explore.md) and [specs from a plan](../plugins/component/references/spec-from-plan.md).
2. **The spec.** The product-manager agent writes `spec.md`: the *what*, in the user's language, with numbered acceptance criteria, assumptions and open questions ([spec.md format](../plugins/svc/skills/spec-format/references/spec.md)).
3. **Approval.** A person answers the open questions and approves the assumptions together with the spec. `cplat spec approve` refuses while a question is open or no criterion exists. Only an approved spec can be planned and built. The [dispatcher](dispatch.md) can approve a spec with no open question when `gates.approve_specs: self` is set; the default is `human`.
4. **After approval.** The architect writes `design.md` (optional), ADRs for decisions that outlive the feature, and `plan.md`. Website specs also get `ux.md`. The tester writes acceptance tests before the code, and the reviewer writes `verification.md`. See the [architect](../plugins/svc/agents/architect.md) and [testing](../plugins/svc/skills/spec-format/references/testing.md).
5. **The thread.** Every criterion has an ID such as `AC-007.1`. The plan names the criteria each task covers, each test names the criterion it proves, and the reviewer gives a verdict per criterion. `cplat spec trace` checks that every active criterion has a test.
6. **Status.** A spec moves `draft → approved → building → done`, changed only by `cplat`. Amending the spec sends it back to `draft`, which needs a new approval. A spec withdrawn at any status becomes `superseded`.

What happens after `verification.md` (the pull request, CI and the merge) is in [When the platform merges on its own](auto-merge.md#2-the-main-flow). What to check before you approve a spec is in [Reviewing a spec](REVIEWING-A-SPEC.md).

## The documents

| Document | Where | Written by | Holds |
|---|---|---|---|
| GitHub issue | GitHub | anyone | A bug or a wish; linked with `tracks:`, and `cplat` comments on it at each milestone |
| `spec.md` | spec folder | product-manager agent | Problem, stories, acceptance criteria, non-goals, assumptions, notes for the architect, open questions, changelog |
| `design.md` | spec folder | architect agent (optional) | Decisions, module boundaries, the contract (API, events, errors), data changes |
| ADR | `docs/adr/` | architect agent, via `cplat adr add` | A decision that outlives the feature |
| `ux.md` | spec folder | ux-designer agent (website specs) | Screens, flows, states, accessibility |
| `plan.md` | spec folder | architect agent | Tasks: files, dependencies, parallel safety, criteria covered; `spec_hash` pins the spec |
| Acceptance tests | the repo's test folders | tester agent | One or more tests per criterion, each naming its ID |
| `verification.md` | spec folder | reviewer agent | Per criterion: met or not met, with tests and code |

## Markers on a criterion

Two markers at the end of a criterion change how it is tested:

- **`(smoke)`**: the behaviour is observable through the service's public URL, so after deploy `devbox run smoke` checks it in dev.
- **`(guard)`**: the criterion keeps existing behaviour, so its tests already pass before the code is written ([ADR-141](adr/141-guard-criteria-pass-at-red-time.md)).
