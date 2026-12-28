---
spec_id: 245-a-roadmap-of-now-next-and-later-groups
title: A roadmap of Now, Next and Later groups specs under goals and orders the work
status: done
priority: P1
shape: platform
---

# 245 — A roadmap of Now, Next and Later groups specs under goals and orders the work

## Problem

Someone who builds a system with the platform plans spec by spec. A spec has a priority (`P0` to `P2`) and a status, and `docs/backlog.md` is the generated index of the specs (spec, priority, status, criteria, tracked issues). Nothing groups several specs under one goal, and nothing says which goal comes next: `tracks` links a spec to issues, `parent` links a component spec to one system spec, and the "milestones" in `cplat` (`scripts/cplat/milestones.py`, spec 158) are comments on linked issues, not a plan. So a goal that takes four specs in two repos exists only in the person's head. The dispatcher orders ready work by label and spec number and may build a spec of a later goal before the specs that finish the current one. The question "how far is this goal?" has no answer without opening every spec. The platform repo has the same gap: its index is one flat table of more than 240 specs.

## Stories

As someone who builds a system, I want one short file that names my goals under Now, Next and Later, so that I and every agent read the same answer to "what is this system heading for, and what comes first".

As that person, I want to see for each goal which specs belong to it and how far each one is, so that I know what is left without opening the specs.

As someone who lets the dispatcher work on a repo, I want it to build the specs of my Now goals before the others, so that a started goal is finished before a new one begins.

As the owner of a library, of a component several systems share, or of the platform itself, I want the same roadmap in my own repo, so that a repo with its own goals plans the same way as a system.

As the person who decides, I want the roadmap to stay mine: an agent changes it only when I say what I want, in a pull request I merge, so that no goal appears or moves without my consent.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every repo through `cplat`, the dispatcher and `cplat next`). The file itself lives in the repo that has the goals: by default a system's gitops repo; also a standalone component (a library), a component several systems share, and the platform repo. A component that belongs to exactly one system normally has none.

## Acceptance criteria

The file.

- **AC-245.1** Given a repo whose `docs/roadmap.md` has the headings `## Now`, `## Next`, `## Later` and `## Done` (each may be missing or empty) and under them items written as one line `- **<item-id>**: <goal>`, optionally followed by an indented line `Open: <question>`, when `cplat roadmap` or `cplat spec check` reads the file, then every item is read with its id, goal, section and open question, and everything else in the file (a title, a paragraph, text under any other heading) is ignored. Each of these is an error, printed as `ERROR: docs/roadmap.md: <problem>` by `cplat spec check` (exit 1) and by `cplat roadmap` (exit 1, no view): an item id that is not kebab-case (lowercase letters, digits and hyphens, starting with a letter); an id used twice (`item '<id>' appears twice (Now, Later)`); a bullet under one of the four headings that is not an item line; one of the four headings used twice.

The link.

- **AC-245.2** Given a spec whose front matter has the optional field `roadmap: <value>` (written by `cplat spec new <title> --roadmap <item-id>` or edited in the front matter), when `cplat spec check` runs, then the spec passes when `<value>` is the id of an item in any section of the repo's `docs/roadmap.md`, and otherwise the check reports for that spec, with exit 1, the first that applies: `roadmap must be one item id` (the value is not one kebab-case word), `roadmap '<value>' but this repo has no docs/roadmap.md`, `roadmap '<value>' names no item of docs/roadmap.md (items: <ids>)`. `cplat spec new --roadmap <item-id>` with an id that is no item exits 1 with the same text and creates no spec. A superseded spec is not checked. Adding, changing or removing the field changes neither the spec's status nor its criteria hash, so an approved spec stays approved and its plan stays valid. A component spec created with `--from-plan` gets no `roadmap` field: its `parent` names the system spec that carries the item, `--roadmap` together with `--from-plan` exits 2, and the spec passes the check in a repo without a roadmap.

The view.

- **AC-245.3** Given a roadmap and specs that name its items, when `cplat roadmap` runs, then it prints the sections in the order Now, Next, Later, Done, under each section its items in file order with id and goal (and `Open: <question>` when the item has one), and under each item its specs that are not superseded, by spec number, each with id, title and one state: `draft`, `approved`, `building`, `merged` (its status is `done` on the default branch), `released in <version>` (the earliest release tag `v<major>.<minor>.<patch>` that contains the spec with status `done`), or `done, not merged` (its status is `done` only on the branch that is checked out). Each item line ends with `<n> of <m> merged`, where `<m>` counts the item's specs and `<n>` those that are merged or released, or with `no specs` when no spec names the item.
- **AC-245.4** Given the same roadmap, when `cplat roadmap` runs, then an item with at least one spec whose specs are all released is marked `done`, and while its line is not under `## Done` the view adds `all specs released: move the line to ## Done`; an item under `## Done` that has a spec that is not released is marked `not done: <spec ids>`; and every spec whose `roadmap` value is no item of the file is listed at the end under `Specs with an unknown item`, with that value. In a gitops repo, which has no releases of its own, a merged spec counts as released for these rules. None of these cases changes the exit code 0 of the view.
- **AC-245.5** Given any repo, when `cplat roadmap` runs, then it changes no file, no git ref and nothing on GitHub, and it needs no network: it reads the working tree, the local copy of the default branch and the local tags. In a repo without `docs/roadmap.md` it prints `no docs/roadmap.md in this repo`, the lines that start one (the four headings and one item line) and the path of the guide of AC-245.8, and exits 0. `cplat roadmap --json` prints one object with `file` (`null` when the file is missing), `sections` (each with `name` and `items`; an item has `id`, `goal`, `open`, `state`, `merged`, `total` and `specs`; a spec has `id`, `title`, `state`, `version` and `repos`), `unknown` and `next`.

The system's roadmap.

- **AC-245.6** Given a gitops repo with a roadmap and a system spec that names an item and has a plan (`docs/plan/<spec-id>.md`), when `cplat roadmap` runs, then the spec's line also shows the repos of its plan with their status (`repos: api done, web building`), so that a component spec planned from the system spec counts under the item through it. When at least one approved system spec of a Now item is not being shipped by a system ship, the view ends with `next: <spec-id> (<item-id>): <command>` for the first of them by priority, then by spec number, where `<command>` is the command `cplat next` gives for that spec (`/system:plan <n>` while it has no plan, else `/system:ship <n>`). `cplat next` in that repo lists the `ship` item of that spec first in its group, and the item's line and its `--json` entry name the item (`roadmap: <item-id>, now`).

The order of work.

- **AC-245.7** Given a repo with a roadmap on its default branch, the default dispatcher policy and several ready candidates, when the dispatcher orders them (`cplat dispatch plan`, and each cycle of a running dispatcher), then the order is: the items pinned with `cplat dispatch prioritize`, as today; then the items that match `label:p0`, as today; then the items that match `label:bug`, as today; then the ready specs of Now items; then the ready specs of Next items; then every other ready item (issues without those labels, specs of Later and Done items, specs without the field or with an unknown item). The default `priority` list is `[label:p0, label:bug, roadmap, label:p1, spec-order, oldest]`, and each rule only breaks the ties of the rules before it, as today: among the `label:p0` items and among the `label:bug` items a spec of a Now item goes before a spec of a Next item, which goes before the rest, and inside the Now, the Next and the remaining group `label:p1`, `spec-order` and `oldest` decide. In `cplat dispatch plan` and `cplat dispatch status`, text and `--json`, each spec candidate of a Now or Next item carries `roadmap: now (<item-id>)` or `roadmap: next (<item-id>)`. A policy file that sets its own `priority` list orders by the roadmap where that list names the rule `roadmap`; when it does not and the repo has a roadmap, `cplat dispatch plan` prints `note: docs/roadmap.md is not used: priority has no roadmap rule`.

Guidance.

- **AC-245.8** Given the platform's docs, when a reader looks for the roadmap, then one guide page under `docs/` exists, is linked from the dispatcher guide (`docs/dispatch.md`) and named in the message of AC-245.5, passes `scripts/check-docs.py`, and covers: the file format; where a roadmap lives (a system's gitops repo by default; any repo with its own goals); who changes it (a person decides its content; an agent edits it only on the person's word, in a pull request the person merges; it is never generated from specs); the `roadmap` field; the view; the dispatcher's order; and how to slice an item: into specs that can each ship alone, with the visible entry point (the menu entry, route or command that lets users reach the feature) as the last spec, so that a release can leave at any time without a flag. The spec-format reference lists `roadmap` among the optional front-matter fields. No template creates the file: a repo made by `cplat component new` or `cplat system new` has no `docs/roadmap.md`.

Unchanged without a roadmap.

- **AC-245.9** Given a repo without `docs/roadmap.md` in which no spec has a `roadmap` field, when `cplat spec check`, `cplat spec index`, `cplat dispatch plan`, `cplat dispatch status` and `cplat next` run, then their results and their output are the same as before this spec: the same order of candidates and items, and no roadmap text. (guard)

## Non-goals

- Target dates or quarters for an item or a spec, and "at risk" warnings.
- Feature flags: no flag system, no `flags:` block, no flag promotion. Visibility is handled by the order of an item's specs (AC-245.8).
- Environment values per environment (`cplat component set --instance <env> --env K=V`): a possible later spec.
- The dispatcher running system ships. Today the dispatcher ships component specs in one repo; ordering system ships by the roadmap without a person is a follow-up spec. Here the person starts the system ship the view names (AC-245.6).
- Roadmap grouping in release notes or in the weekly retro.
- One file per roadmap item.
- Synchronising the roadmap with GitHub Milestones or Projects.
- Release branches: everything lands on the default branch and releases leave as today.
- Generating the roadmap, or any line of it, from specs; and a template that seeds the file.

## Assumptions

- **A1** A `roadmap` value is resolved only against the roadmap of the spec's own repo. A component-only spec in a repo without its own roadmap can therefore not name an item of its system's roadmap; `cplat spec check` reports it (other option: resolve the value against the system's roadmap through the repos in `system.yaml`; affects AC-245.2, AC-245.3).
- **A2** A component spec planned from a system spec carries no `roadmap` field of its own. It belongs to the item through `parent`, and the system's view counts it through the system spec's plan (other option: copy the field into the component spec when it is written from the plan; affects AC-245.2, AC-245.6).
- **A3** There is no command that sets the field on an existing spec. It is written by `cplat spec new --roadmap` or edited in the front matter, in a pull request, and that edit is no amendment (other option: `cplat spec roadmap <spec> <item-id>`; affects AC-245.2).
- **A4** A spec may not name an item that the file no longer has, so a roadmap change that deletes an item still named by a spec fails `cplat spec check`; a finished item moves to `## Done` and stays there (other option: a warning only; affects AC-245.1, AC-245.2).
- **A5** An item counts as done when all its specs are released. The view shows that and says to move the line; a person, or an agent on the person's word, moves it to `## Done` in a pull request (other option: `cplat roadmap` offers the move as a pull request; affects AC-245.4).
- **A6** In a gitops repo a merged system spec counts as released, because that repo has no releases of its own and the spec reads `done` there only after the system ship landed it (other option: an item is done only when every component release that holds a part of it runs in prod; affects AC-245.4).
- **A7** "Released in" is read from the release tags alone: the earliest tag that contains the spec as `done`. The changelog is not parsed (other option: read the version from the changelog; affects AC-245.3).
- **A8** The view reads the specs of the working tree. A draft spec that exists only in an open pull request appears once its branch is checked out or merged (other option: also read open spec pull requests from GitHub, as the dispatcher does; affects AC-245.3, AC-245.5).
- **A9** The order of the lines inside a section has no meaning for the order of work: inside Now, priority and then spec number decide, as today (other option: the top item of a section goes first; affects AC-245.6, AC-245.7).
- **A10** Bugs go before roadmap work, following the standing rule "bugs first, then improvements": a ready item that matches `label:bug` (a bug issue, or a spec that tracks one) goes before the ready specs of Now and Next items, and so does every item that matches `label:p0`. Issues with neither label belong to "every other ready item" and wait behind the ready specs of Now and Next items. Decided by the user on 2026-12-10 (other option: the earlier draft's order, with the roadmap right after `label:p0`, so that a bug issue without `p0` waits behind the ready specs of Now and Next items; affects AC-245.7).
- **A11** The dispatcher's roadmap order is a rule named `roadmap` in the policy's `priority` list, in the default list right after `label:bug`: `[label:p0, label:bug, roadmap, label:p1, spec-order, oldest]`. A repo whose policy file sets its own list gets the order by adding the rule, and `cplat dispatch plan` says so (other option: a fixed order no policy can change; affects AC-245.7).
- **A12** `cplat roadmap` names a next spec and its command only for a system's roadmap. In a component repo or the platform repo with its own roadmap the dispatcher orders the work and `cplat next` lists the approved specs as today (other option: name `/component:ship <n>` there too; affects AC-245.6).
- **A13** There is no new slash command. The person asks an agent for the roadmap or runs `cplat roadmap`, and `/platform:next` leads to the next step (other option: a thin `/platform:roadmap` command; affects AC-245.5).
- **A14** The slicing guidance is a docs page plus one line for the field in the spec-format reference; the product-manager prompt is not changed (other option: a rule in the product-manager prompt, with its register entry and, if the prompts grow, a new baseline; affects AC-245.8).
- **A15** `docs/backlog.md` keeps its columns; the roadmap view is where items show (other option: an item column in the generated index; affects AC-245.9).

## Notes for the architect

- **Front matter and check.** `spec.check()` in `scripts/cplat/spec.py` is where field errors are collected (`envlimit.field_errors` and `spec_ux.field_errors` are the pattern), `spec.new()` writes the front matter, and the `check` command in `spec.main()` adds repo-level results (`adr.clashes`, `specnumbers.clashes`): the file's own errors fit there under the key `docs/roadmap.md`. `ac_hash()` covers the criteria section only, so the field does not move `spec_hash`. `check()` returns early for a superseded spec.
- **A new module** (`scripts/cplat/roadmap.py`, registered in the command table of `cplat.py` next to `next` and `dispatch`): one pure parser of the file that the check, the view, the dispatcher and `cplat next` share; the view document; text and `--json` rendering. Accept a goal that an editor wrapped onto indented continuation lines.
- **Merged and released.** `done` is set on the feature branch before the merge ("built, verified, PR opened"), so `merged` must be read from the default branch, not from the working tree. For `released in`, look up only the specs that carry the field (this repo has more than 240 specs and more than 90 tags). `spec._slices()` already reads a system spec's repos and their status from `docs/plan/<id>.md`.
- **Dispatcher.** `dispatch_ready.order()` and `_sort()` apply the rules of `policy.values["priority"]`; each rule partitions and the rest of the list sorts inside each part, so a rule `roadmap` placed before `spec-order` keeps the spec numbers inside each group. `dispatch_policy.DEFAULTS["priority"]`, `FIXED_PRIORITY` and `_priority()` hold and validate the rule names. `dispatch_backlog._spec_record()` keeps only named front-matter keys, so the record needs `roadmap`, and the `Snapshot` needs the roadmap text of `origin/main` (read where `_read_specs` reads the specs). `judge()` and `order()` are pure functions over the snapshot: keep them so. `dispatch_filler.split()` runs after the order. `dispatch_view.plan_doc()`, `render_plan()` and `render_status()` print the candidate, queue and held lines. `docs/dispatch.md` documents the `priority` key and the order.
- **`cplat next`.** `nextstate._system_items()` builds the `ship` item of an approved system spec with its command (`/system:plan` or `/system:ship`, #921), `nextstate.groups()` sorts the shown group by `since`, and `nextscreen` renders the group. The view's `next:` line should come from the same function, so the two never disagree.
- **Rule register (spec 168).** `plugins/svc/skills/spec-format/references/spec.md` counts toward `baseline.prompt_bytes` (`docs/rules/plugins/svc/skills/spec-format`). The line for the field has to be paid for by a cut in the same file, or the baseline is raised with `cplat platform rules rebaseline --reason` after the benchmarks. A plain list entry needs no register entry. If the slicing guidance goes into the product-manager prompt after all (A14), it is a `practice` entry with its reason. The usage lines of `/system:spec` and `/component:spec` are prompts too: passing `--roadmap` through them grows them.
- **An ADR** is worth writing for what outlives this change: the roadmap is a hand-written file that a person decides, specs point to it, and nothing generates it.
- **Illustration of the view** in a system's gitops repo (invented items, not a contract). In a repo with releases, `merged` reads `released in v1.4.0`.

      Now
        offline-mode: tasks can be edited without a connection   2 of 4 merged
          057-task-versions    merged     repos: api done
          058-local-store      merged     repos: web done
          059-sync-queue       building   repos: api done, web building
          060-offline-banner   approved
      Next
        reminders: an e-mail the morning a task is due   0 of 1 merged
          062-reminder-schedule   draft
      Later
        shared-boards: several users work on one board   no specs
          Open: invite by e-mail or by link
      Done
        postgres-storage: tasks survive restarts   done, 3 of 3 merged
      next: 060-offline-banner (offline-mode): /system:plan 060

## Open questions

- ~~Does a ready item labelled `p0` (an outage, data loss, a security problem) still go before the specs of Now items?~~ Answered by the user on 2026-12-10: yes. `label:p0` stays the first rule, `label:bug` the second, and the roadmap comes after both (AC-245.7, A10, A11).

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-10 created
- 2026-12-10 priority P1 given by you
- 2026-12-10 decided by the user: a ready item labelled `p0` goes before the specs of Now items; the open question is closed
- 2026-12-10 decided by the user: bug issues go before roadmap specs ("bugs first, then improvements"); the order is pins, `label:p0`, `label:bug`, specs of Now items, specs of Next items, everything else; AC-245.7, A10 and A11 rewritten
- 2026-12-10 approved
- 2026-12-11 building
- 2026-12-11 done
