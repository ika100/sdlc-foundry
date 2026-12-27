---
spec_id: 261-generated-repos-get-a-docs-step
title: Generated repos get a docs step
status: done
priority: P1
shape: platform
---

# 261 — Generated repos get a docs step

## Problem

A generated repo's user docs never move past the day it was created. Its README is a template skeleton (dev commands,
conventions, a deploy line) that becomes project-owned at creation and is never touched again by any command or agent.
The agents keep only operator files current: the coders list new environment variables, the Python migrations agent
keeps a runbook and the release agent writes the CHANGELOG. After `/component:ship` nothing tells an API consumer or an
end user what the new capability is or how to call it, the system's gitops repo README lists neither its components nor
their URLs, and an API contract written at planning time never reaches the consumers. The reviewer checks criteria
against tests and code only, so missing docs never show up. The UX designer step (spec 219) shows the pattern: a
conditional step that only the specs needing it pay for.

## Stories

- As a consumer of a service, I want its README to say what it does and how to call each feature, and its API described
  in the repo, so that I can use it without reading the code.
- As a website owner, I want each shipped feature described for users in the README, so that the repo shows what the
  site offers.
- As the owner of a system, I want the gitops repo README to list the components, environments and URLs, so that I see
  the system at a glance.
- As the owner of a repo whose spec changes nothing a consumer sees, I want no docs step in my run, so that it costs me
  no time and no tokens.
- As the maintainer, I want the step measured and dropped if it costs more than it gives, so that it does not erode the
  journey goals.

## Acceptance criteria

Trigger.

- **AC-261.1** Given a spec whose front matter sets `docs: needed` or `docs: none`, when `cplat spec docs <id> --json`
  runs, then that value decides and the reason says it came from the spec; any other value fails `cplat spec check`
  with an error naming the allowed values.
- **AC-261.2** Given a spec without a `docs` field, when `cplat spec docs` runs, then it answers `needed` when an active
  criterion adds or changes an endpoint, a command-line flag, a configuration key or environment variable, or behaviour
  a user or consumer sees, naming the matched words in its reason, and `none` otherwise.
- **AC-261.3** Given a spec with a `docs` field whose value disagrees with the detector, when `cplat spec check` runs,
  then it passes and prints a warning naming the field, the detector's answer and the matched words.
- **AC-261.4** Given a repo whose shape does not declare the docs step in the shape registry (or no shape), when `cplat
  spec docs` runs, then it answers `none` with a reason naming the shape, whatever the spec says.

The step.

- **AC-261.5** Given the shape registry, when it is read, then a shape may declare `docs_writer: true` only when its
  plugin has a `docs-writer` agent, `scripts/shapes.py check` fails a declaration without the agent, and only the
  service shapes and `web-nextjs` declare it; `cplat shape` routes `docs-writer` for those shapes and has no such key
  for any other.
- **AC-261.6** Given `/component:build` (and `/component:ship` through it) on a spec for which `cplat spec docs` answers
  `needed`, when verification has passed, then the command runs the `docs-writer` agent once, on Sonnet, in the same
  branch and PR, before the PR is opened, with a brief of the active criteria, the design contract and the diff
  summary; an answer `none` reaches the PR with no docs step.
- **AC-261.7** Given the `docs-writer` agent, when it writes, then it changes only text inside delimited blocks (a
  Features and a Usage block in `README.md`, the whole of `docs/api.md`), creating a missing block at the end of the
  README; `cplat` fails the step, naming the file, when the diff touches README text outside the blocks or any other
  file.
- **AC-261.8** Given a service shape whose framework serves an OpenAPI document, when the docs step runs, then `cplat`
  exports it to `docs/openapi.json` before the agent runs and `docs/api.md` links to it; the agent never writes the
  export.
- **AC-261.9** Given a docs step that ran, when the reviewer writes `verification.md`, then it holds one line "Docs
  updated" naming the criteria the docs cover, and a criterion the detector matched that the docs blocks do not name
  is a deviation, not a `not met` criterion.

System repo.

- **AC-261.10** Given a gitops-app repo, when `cplat` renders `system.yaml` changes (component add, set, remove,
  promote), then the README holds a generated block listing each component with its repo, each environment and each
  exposed URL, rewritten from `system.yaml` without an agent; README text outside the block is unchanged.

Prompts and cost.

- **AC-261.11** Given the new agent and the build command change, when `cplat platform rules check` runs, then it passes
  with a register entry and a reason for each new rule, and the prompt-size baseline is raised only with `cplat platform
  rules rebaseline --reason` after the benchmark of AC-261.12.
- **AC-261.12** Given the build benchmark with a spec that triggers the step, when it is measured with `cplat platform
  runs benchmark build`, then the record shows the step's tokens and time separately and its share of the run; the
  verification record names both numbers.
- **AC-261.13** Given the next journey after release, when its record is written, then it states the docs step's token
  share and whether the docs blocks were correct; a share above the kill threshold (A5) without correct docs opens an
  issue to remove the step.

Compatibility.

- **AC-261.14** Given an existing generated repo, when it updates with `/platform:update` and runs a build, then its
  README is not changed unless a spec triggers the step, and then only by adding or rewriting the delimited blocks; a
  repo opts out of the step entirely with `docs: none` in `.platform-settings.yml`.

## Non-goals

- Rewriting a README's project-owned text or changing `_skip_if_exists`.
- Docs in `/component:fix`, unless a later spec adds it for public interface changes.
- Library shapes in the first version.
- A docs site, hosted API portal or published package docs for generated repos.
- End-user help screens inside a website.
- Translations.

## Assumptions

Proposed, awaiting the user.

- **A1** A new small agent `docs-writer` on Sonnet, one per plugin that has a service or website shape (other option:
  extend the coder or the reviewer; affects AC-261.5, AC-261.6).
- **A2** The trigger is the spec field, set by the product-manager, with the detector as a check (other option: the
  detector alone, like `ux`; affects AC-261.1, AC-261.2, AC-261.3).
- **A3** Services and the website first, libraries later (other option: all shapes at once; affects AC-261.5).
- **A4** The system README table is generated by `cplat`, with no agent (other option: no table; affects AC-261.10).
- **A5** The kill threshold is 5 % of the run's tokens (other option: 10 %; affects AC-261.13).
- **A6** The blocks are delimited by HTML comments (`<!-- docs:features -->` … `<!-- /docs:features -->`), so the README
  renders unchanged on GitHub (other option: headings owned by the step; affects AC-261.7).
- **A7** The step runs after verification so that it documents what was built, and the reviewer checks it in a second
  short pass (other option: before verification; affects AC-261.6, AC-261.9).
- Decided by the user (2026-12-21, stop of spec-261.1): Apply the proposed change to tests/cplat/test_261_registry_prompts.py line 125: the key "cplat component build docs" cannot resolve (promptrefs keys are noun and verb) and the literal is a sentence pin; new line: assert structure.points_to(BUILD_DOCS, "cplat component build") and "cplat component build docs <id> --start" in text(BUILD_DOCS)  # interface: the command line the step runs Answer: "yes: approved by the person 2026-12-21; apply the proposed line 125 change as a deferred approval"
- Decided by the user (2026-12-21, stop of spec-261.2): t8 blocked: build benchmark ran the installed component 1.36.0 (no docs step), so no docs_step in the record; fix is in scripts/cplat/runs_bench.py (outside t8 files), then rerun the benchmark, rebaseline and mark t8 done Answer: "You may fix scripts/cplat/runs_bench.py (outside t8's files) so the build benchmark runs the branch's component plugin instead of the installed 1.36.0. Then rerun the benchmark, rebaseline and mark t8 done."
- Decided by the user (2026-12-22, stop of spec-261.3): t8 blocked: cplat here runs the dispatch-main checkout (cplat platform doctor: platform scripts /Users/eike/Dev/sdlc-foundry-dispatch-main), so the runs_bench.py fix on this branch (7e8da56, 4873845f) never ran: both benchmarks used svc+shared --plugin-dir only, no component, and the build record has no build:docs phase / docs_step. Rerun needs CPLAT_PLATFORM pointing at this worktree, which the session may not set without approval; then rerun the build benchmark, rebaseline, mark t8 done. Also committed: AGENTS.md docs-writer rows and a fake-prelude fix in test_261_build_docs.py helper.
The platform checkout /Users/eike/Dev/sdlc-foundry-dispatch-main is at 1413d944, 2 commits behind origin/main: fixes merged since are not in this run. Answer: "Re-plan on current main (spec 266 is in): send this unit back to build, re-plan only the tasks whose files conflict with main, rebuild them on main merged in, verify again and land. No hand resolution (the person's decision 2026-12-21). Then, as decided before: rerun the build benchmark, rebaseline and mark t8 done."
- Decided by the user (2026-12-22, stop of spec-261.4): May the session set CPLAT_PLATFORM to the spec-261 worktree for the benchmark rerun and rebaseline? Answer: "Not needed: the runs_bench.py fix is on main (#1579) and in the platform checkout /Users/eike/Dev/sdlc-foundry-dispatch-main that cplat runs. Leave CPLAT_PLATFORM alone; rerun the build benchmark, rebaseline and mark t8 done, as the person decided."
- Decided by the user (2026-12-22, stop of spec-261.4): Main is 7 commits ahead and the schedule shows no pending re-plan; merge main at land and re-plan only on conflict? Answer: "yes: main is merged at land and a conflict goes back to a re-plan (spec 266). No hand resolution."
- Decided by the user (2026-12-23, stop of spec-261.5): Docker daemon is not running; the quick-task benchmark failed because todo-api test fixtures need the Docker socket (t8 benchmarks, rebaseline and t8 done wait on it). Start Docker (open -a Docker), then resume the ship. Answer: "Docker is running now (started with the person's OK, 2026-12-23). Rerun the quick-task and build benchmarks, rebaseline and mark t8 done, then continue. If main conflicts at land, it goes back to a re-plan (spec 266); no hand resolution."
- Decided by the user (2026-12-26, stop of spec-261.6): Is the missing docs step line in the build benchmark a defect (docs step did not run), or may t8 be marked done once the buffered record shows docs_step.ran? Answer: "Main is merged into the branch and t8 is done: the build benchmark records docs_step.ran true with 704186 tokens (16.8% of the run) and 49.0 s. The phase was lost because collecting the mutation check marked build:image first; that is fixed with a test. The merged prompts fit main's baseline (421552 of 425570 bytes), so no raise is needed, and the ui.md finding is gone with main. Go on with verification, naming both numbers for AC-261.12."
- Decided by the user (2026-12-26, stop of spec-261.6): The ui.md rules-check failure comes from main: fix it in this PR as a small task? Answer: "Done as described in the answer to question 1: no baseline raise is needed and the ui.md finding is gone after merging main."
- Decided by the user (2026-12-27, stop of spec-261.7): Apply the proposed change to tests/cplat/test_261_registry_prompts.py (commit on the branch, AC-261.11): accept "no rebaseline entry with new > old" when `cplat platform rules check` passes, because the merged prompts (421552) fit main baseline (425570) and your answer said no raise is needed; alternative: raise the baseline anyway through rebaseline with two benchmark runs. Answer: "Approved by the user on 2026-12-27 and done: tests/cplat/test_261_registry_prompts.py now checks that the prompts are within the baseline (no raise is needed) and looks for the full command 'cplat component build docs <id> --start' in the reference. The approval is recorded with cplat spec test-diff --approve. Go on with the verification."

## Notes for the architect

- Evidence: every template marks `README.md` project-owned in `copier.yml` (`_skip_if_exists`, spec 060), for example
  `templates/service-python/copier.yml:18` and `templates/web-nextjs/copier.yml:19`; the skeletons are
  `templates/web-nextjs/README.md.jinja` (59 words) and `templates/service-python/README.md` (146 words with its code
  block). No README mention exists in `plugins/component/commands/{build,ship,fix}.md`, the coder agents or
  `plugins/svc/agents/reviewer.md`; `plugins/svc/agents/product-manager.md:23` only reads it.
- Existing docs writers: the coders' `docs/env-vars.md` (`plugins/*/agents/coder.md`, item "Cloud-native
  conventions"), `plugins/svc/agents/migrations.md` section 6 (runbook, Python only), the release agent's CHANGELOG
  (`plugins/component/commands/release.md`, phase 6).
- `templates/gitops-app/README.md.jinja` lists no components, environments or URLs.
- Mirror spec 219: `scripts/cplat/spec_ux.py` for the detector and field, `ux_designer` in `shapes.yml` for the
  routing, the `ux` step in `plugins/component/commands/plan.md` for the conditional call.
- The API declarations in `system.yaml` (`apis`, type `openapi` by default, `scripts/cplat/compose.py`) can name the
  exported document later; not in scope here.
- Bump the changed plugins in both manifests.

## Open questions

- ~~Which agent writes the docs? (suggested: a new, small `docs-writer` agent on Sonnet; affects AC-261.5, AC-261.6)~~ Answered 2026-12-19: a new `docs-writer` agent on Sonnet.
- ~~What triggers the step? (suggested: the `docs` field set by the product-manager, with the detector as a check; affects AC-261.1, AC-261.2, AC-261.3)~~ Answered 2026-12-19: the `docs` field set by the product-manager, checked by the detector.
- ~~Which shapes get it first? (suggested: the service shapes and the website, libraries later; affects AC-261.5)~~ Answered 2026-12-19: services and the website first, libraries later.
- ~~Does the system repo README get a generated component and URL table? (suggested: yes, generated by `cplat`, with no agent; affects AC-261.10)~~ Answered 2026-12-19: yes, generated by `cplat`, no agent.

## Changelog

- 2026-12-19 created
- 2026-12-19 priority P1 proposed: P1: normal bug or feature
- 2026-12-19 amended: open questions answered by the user (docs-writer on Sonnet; PM field plus detector; services and website first; generated README table)
- 2026-12-19 approved
- 2026-12-20 building
- 2026-12-21 answer to the stop of spec-261.1 approved by the user: "yes: approved by the person 2026-12-21; apply the proposed line 125 change as a deferred approval"
- 2026-12-21 answer to the stop of spec-261.2 approved by the user: "You may fix scripts/cplat/runs_bench.py (outside t8's files) so the build benchmark runs the branch's component plugin instead of the installed 1.36.0. Then rerun the benchmark, rebaseline and mark t8 done."
- 2026-12-22 answer to the stop of spec-261.3 approved by the user: "Re-plan on current main (spec 266 is in): send this unit back to build, re-plan only the tasks whose files conflict with main, rebuild them on main merged in, verify again and land. No hand resolution (the person's decision 2026-12-21). Then, as decided before: rerun the build benchmark, rebaseline and mark t8 done."
- 2026-12-22 answer to the stop of spec-261.4 approved by the user: "Not needed: the runs_bench.py fix is on main (#1579) and in the platform checkout /Users/eike/Dev/sdlc-foundry-dispatch-main that cplat runs. Leave CPLAT_PLATFORM alone; rerun the build benchmark, rebaseline and mark t8 done, as the person decided."
- 2026-12-22 answer to the stop of spec-261.4 approved by the user: "yes: main is merged at land and a conflict goes back to a re-plan (spec 266). No hand resolution."
- 2026-12-23 answer to the stop of spec-261.5 approved by the user: "Docker is running now (started with the person's OK, 2026-12-23). Rerun the quick-task and build benchmarks, rebaseline and mark t8 done, then continue. If main conflicts at land, it goes back to a re-plan (spec 266); no hand resolution."
- 2026-12-26 answer to the stop of spec-261.6 approved by the user: "Main is merged into the branch and t8 is done: the build benchmark records docs_step.ran true with 704186 tokens (16.8% of the run) and 49.0 s. The phase was lost because collecting the mutation check marked build:image first; that is fixed with a test. The merged prompts fit main's baseline (421552 of 425570 bytes), so no raise is needed, and the ui.md finding is gone with main. Go on with verification, naming both numbers for AC-261.12."
- 2026-12-26 answer to the stop of spec-261.6 approved by the user: "Done as described in the answer to question 1: no baseline raise is needed and the ui.md finding is gone after merging main."
- 2026-12-27 answer to the stop of spec-261.7 approved by the user: "Approved by the user on 2026-12-27 and done: tests/cplat/test_261_registry_prompts.py now checks that the prompts are within the baseline (no raise is needed) and looks for the full command 'cplat component build docs <id> --start' in the reference. The approval is recorded with cplat spec test-diff --approve. Go on with the verification."
- 2026-12-27 done
