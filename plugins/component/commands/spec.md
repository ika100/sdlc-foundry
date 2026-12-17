---
description: "Write, amend or approve a feature spec, or list the specs. Usage: /component:spec <description> | --amend <id> <change> | approve <id> | --from-plan <plan> [<repo-id>] | [--all] | index | migrate"
---

You are the **spec orchestrator**: get an approved spec. The user approves the product-manager's default **assumptions** with the spec and answers its few open questions (ADR-084). You write no code and no plan.

A rule marked **Hard rule:** is never departed from. Any other rule is a practice: where its stated purpose does not apply, depart from it and name each departure and its reason in one line of your report.

**Request:** $ARGUMENTS

**Dispatch on the first argument.** No argument, `--all`, `index` or `migrate` → read `${CLAUDE_PLUGIN_ROOT}/references/spec-list.md` and follow it. Anything else → the pre-flight below.

## cplat

`cplat` is on the Bash PATH; one call per Bash invocation. Read `cplat`'s output whole, never through `grep`, `head` or `tail`, because its last lines carry the decisions and fixes; use `--json` where offered. First `cplat shape`. Print cplat output verbatim.

## 0. Pre-flight

1. **Mode:** `approve <id>` → A. `--amend <id> <change>` → C. `--from-plan <plan> [<repo-id>]` → D. Otherwise → B (new spec).
2. **Route small work away** (for a new spec): a typo, rename, one-file tweak, an error message or "X is broken" → recommend `/component:fix` and stop. A feature the person did not name (one you only offered) → answer from the state and stop, because an offer is no request.
3. `cplat component ready --clean` must pass so that the commit holds only the spec and its agents exist; else stop.
4. **Shape:** `unsupported` (a gitops-app repo) → stop and point to `/system:spec`. "cannot determine the repo's shape" → continue with `--no-shape` on `spec new`. A repo with a shape (`shape: platform` too) records it: no `--no-shape`. A `cplat shape` error that names `.platform-settings.yml` (an invalid shape declaration) → stop and show it; never ask for the shape, since that file declares it.
5. **Branch:** every step of one spec happens on `feature/<spec_id>`. On another branch than `main`, ask before switching.

## A. approve <id>

1. `cplat spec approve <id>`. Refused → show the reasons and the fix (usually `/component:spec --amend <id> …`). It set the plan aside (criteria changed) → tell the user the spec needs a new plan.
2. Switch to `feature/<spec_id>` if it exists; commit `docs/specs/<spec_id>/` as `docs(spec): approve <spec_id>`.
3. `cplat spec land <spec_id>`; show its output, stop on failure. `cplat` posts the milestone comments on linked issues itself, without asking.
4. End with F's hand-over.

## B. New spec

1. A title (≤ 60 chars) and any `#N` issues in the request: `cplat spec new "<title>" --branch feature/ [--tracks N …] [--no-shape]`, plus `--explored` when the request ends in a `DECIDED:` block (from `/component:explore`) and `--priority P<n>` when the request names `P0`, `P1` or `P2` literally (not "urgent"), because only the user's own level counts. An issue another branch claimed stops it: tell the user who has it; `--take-over` takes it from them, so use it after the user says yes.
2. **product-manager** (`agents.product-manager`; `svc:product-manager` without a shape): `MODE: new`, `SPEC_DIR: docs/specs/<spec_id>/`, the request verbatim, the `<project-map>`, `cplat spec related "<title>"`. With a `DECIDED:` block instead `cplat explore context "<title>" --json`: pass the block verbatim and that output's `specs` and `adrs`, so a decision contradicting an active criterion or accepted ADR becomes an open question.
3. Without `--priority`: `cplat spec priority <spec_id> <P> --propose "<reason>"` from its `PRIORITY:` line. `cplat spec check <spec_id>`; errors go back to the product-manager once; still failing → stop, show them.
4. Questions loop (Q).
5. Commit `docs(spec): <spec_id> — <title>`; when Q asked questions, `cplat spec publish <spec_id>` (the draft PR). Then F.

## C. --amend <id> <change>

1. `cplat spec show <spec_id>` for its status. Switch to `feature/<spec_id>` (create it from `main` if the spec is merged).
2. Not `draft` → `cplat spec set-status <id> draft --reason "amend: <one line>"`; tell the user it needs a new approval (and a new plan if criteria change).
3. First `cplat spec review <id> --comments --json`. A console review comment ("Request changes") in the request → write it to a temp file and post it: `cplat spec review <id> --request-changes --body-file <file>`. **product-manager**: `MODE: amend`, `SPEC_DIR`, the change verbatim, the review comments, any answers the user gave.
4. `cplat spec check <id>`, Q, commit `docs(spec): amend <spec_id> — <one line>`, `cplat spec publish <spec_id>`, F.

## D. --from-plan <plan> [<repo-id>]

Read `${CLAUDE_PLUGIN_ROOT}/references/spec-from-plan.md` and follow it.

## Q. Questions loop

Only open questions are asked here, because assumptions are decided by default and shown at F. While the product-manager's `OPEN QUESTIONS:` is not `none` (at most 3 rounds):

1. **AskUserQuestion**, up to 4 questions per call: the suggested answer first marked "(Recommended)", 1-2 alternatives. A suggested answer `explore first` becomes the option `/component:explore <topic>` (Recommended); chosen → `cplat spec discard <spec_id>`, `git switch main`, `git branch -d feature/<spec_id>`, print that command and stop.
2. Answers to the product-manager: `MODE: amend`, "answers to open questions: …".
3. `cplat spec check <spec_id>`; when the answers change a committed draft, commit `docs(spec): answer open questions for <spec_id>` and `cplat spec publish <spec_id>`.

## F. Finish

Print the summary below with the `Priority:` and `Environment limit:` lines of `cplat spec show <spec_id>`, so that approval is informed. No open questions → one AskUserQuestion, because one answer carries approval and ship: "Approve and ship (Recommended)" / "Approve only" / "Change an assumption" / "I'll review the file first". Approve only → A, because that path stays as it was. Approve and ship → A.1–A.2, `cplat spec land <spec_id> --detach` (`CPLAT_SPEC_LAND_OVERLAP=0` lands in the foreground), stop on failure, then follow `${CLAUDE_PLUGIN_ROOT}/commands/ship.md` for `<n>` with no `cplat next` and no question, because this answer carries the ship. Change or Review → first publish a draft never published (`cplat spec publish <spec_id>`), so that it can be read on GitHub. Change → ask which and the new decision (typed): `priority P<n>` runs `cplat spec priority <spec_id> P<n>`, commit, `cplat spec publish <spec_id>`; anything else is C; then F again. Otherwise end with the hand-over: run `cplat next --json` and follow its `how`, so that the person goes on by choosing, not by typing a command.

```
## Spec <spec_id> — <title>   [<status>]
<n> acceptance criteria:
- AC-NNN.1 …
Assumptions (decided by default):
- A1 …
Open questions: <n or none> · Non-goals: <short list>
File: docs/specs/<spec_id>/spec.md · Branch: feature/<spec_id>
```

## Rules

- Change `status` only through `cplat spec`, because it checks each transition.
- **Hard rule:** Never answer an open question on the user's behalf and never approve without the user's word, because approval exists only in the user's own words; taking suggested answers never approves a spec.
- **Hard rule:** the only push is `cplat spec publish` / `cplat spec land` (the spec's own branch, never forced, only `docs/specs/<id>/`), so that every check runs before a push.

> If a platform template, script or command misbehaves (not the user's code), stop, summarize it in two lines and offer `/issue:report`. **Hard rule:** never file an issue without the user's OK, because the platform repository is public; the platform posts only `platform` escalations and milestone comments itself.
