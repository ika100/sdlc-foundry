---
spec_id: 289-feature-prs-state-their-docs-and-e2e-doc
title: Feature PRs state their docs and e2e doc samples run
status: done
priority: P1
shape: platform
docs: needed
---

# 289 — Feature PRs state their docs and e2e doc samples run

## Problem

Nothing asks a platform PR whether the guides still describe what it changes. Of the 57 `feat` PRs since 2026-11-27, 19 touched no guide or site page, and nobody can tell which of them were internal and which left a guide outdated. The second safety net is empty: the cluster e2e has a step that runs the doc samples marked `e2e`, but no page has one, so it runs 0 blocks and passes. A reader finds the gap first, by copying something that no longer works.

## Stories

As a reader of the guides, I want every new feature to update the guides or say why not, so that the pages describe what the platform does.

As the maintainer, I want a PR to state its docs decision without a person being asked, so that unattended work keeps moving and I can still see each decision.

As the maintainer, I want doc samples to run against the real e2e system, and an empty run to fail, so that a green e2e means the samples work.

## Acceptance criteria

Terms. *Platform code* is what the spec rule already counts (AC-126.9). A *reader page* is one of spec 225's reader pages. A *docs line* is a line of the PR description of the form `Docs: none, <reason>`. A PR is *in scope* when it changes platform code and its title type is `feat`, or it is breaking: a `!` in the title or an added `breaking` changelog fragment.

Docs gate.

- **AC-289.1** Given a PR in scope that adds or changes no reader page and has no docs line, when `cplat platform pr-check` runs, then it exits 1 with one `ERROR:` line that starts with `docs:` and names both ways out: change a reader page, or add `Docs: none, <reason>` to the description. This holds for a `feat` title, for a `fix(x)!:` title and for a `fix` title with an added `breaking` fragment.
- **AC-289.2** Given a PR in scope, when it adds or changes at least one reader page, or its description has a docs line with a reason, then the docs rule passes. A docs line with no reason, with the literal placeholder `<reason>`, or inside an HTML comment does not count, and the error of AC-289.1 is reported.
- **AC-289.3** Given a PR that is not in scope, when the docs rule runs, then it reports nothing, with or without a docs line. Not in scope are a non-breaking `fix`, `chore`, `refactor`, `perf`, `test`, `ci`, `build`, `style` or `docs` title, every `revert`, and a PR that changes no platform code, such as a spec-only PR.
- **AC-289.4** Given the same title, description and changed files, when the docs rule runs in CI and in `cplat platform pr-check`, then both give the same verdict and message. A red verdict makes `ci-success` red. When only the description is then corrected, CI judges the new description without a new commit, and `ci-success` can turn green.
- **AC-289.5** Given a PR in scope that misses both a reader page and a docs line, when `cplat pr open` or `cplat component ship pr` runs in the platform repo, then it refuses before anything is pushed, with the message of AC-289.1 and the option that supplies the reason. When it runs again with that option, the opened PR's description holds the docs line exactly once. The refusal records no escalation and asks no question, so an unattended run corrects it itself.

Doc samples.

- **AC-289.6** Given the reader pages, when the cluster e2e reaches its doc sample step, then at least 3 blocks marked `e2e`, on at least 2 pages, run against the e2e's system and pass. Each compares its result with output shown on the page that has at least one line other than `...`, so a sample that answers with an error page fails although its command exits 0.
- **AC-289.7** Given the doc sample step of the cluster e2e, when it ran 0 blocks, then the e2e fails with a message that says no `e2e` sample ran; the count line `doc blocks: 0 run, 0 failed` is still printed. A `fast` run over pages without `fast` blocks still passes.
- **AC-289.8** Given a change that leaves no shell or console block marked `e2e` on any reader page, when the docs check of an ordinary PR runs, then it fails and says that the cluster e2e would have nothing to run, so that a docs-only PR, which starts no cluster e2e, cannot empty the step.

## Non-goals

- Running the quickstart in the cluster e2e: its steps are slash commands or need real GitHub repositories; the recorded journeys cover that path.
- A docs gate for generated component and system repos; they have their own docs step (spec 261).
- A docs audit agent before a release; it is tried by hand first.
- Judging whether the changed page or the given reason is right; the gate asks for a decision, review judges it.
- Checking PRs that are already merged.

## Assumptions

- **A1** Any non-empty reason other than the placeholder counts, because a length rule only breeds filler (other option: a minimum number of words; affects AC-289.2).
- **A2** The docs line starts its own line and is read case-insensitively, with the comma after `none` (other option: accept it anywhere in a sentence; affects AC-289.2).
- **A3** Generated reference pages, the changelog and its fragments, specs, ADRs and the maintainer pages excluded by spec 225 are not reader pages, so changing only those does not satisfy the gate (other option: any file under the docs folder counts; affects AC-289.1, AC-289.2).
- **A4** There is no label that skips the gate; the `no-spec` label does not affect it, because the docs line is the one way out and carries the reason (other option: a `no-docs` label; affects AC-289.2).
- **A5** In an unattended run the building agent gives the reason, and it stays readable in the PR description; `cplat` never invents one (other option: a generated default reason; affects AC-289.5).
- **A6** The gate applies to every open PR from the merge of this change on; a PR opened earlier adds the line by editing its description (other option: exempt PRs opened before; affects AC-289.4).
- **A7** At least 3 samples on 2 pages are enough to prove the step; they only read from the system, so they cannot disturb the e2e (other option: mark every sample that can run; affects AC-289.6).
- **A8** Where no existing block fits, a guide gets a short block with the `cplat` command behind a slash command it already describes, with its output (other option: only re-mark existing blocks; affects AC-289.6).

## Notes for the architect

- The rule belongs beside the title and spec rules that CI and the local checks already share; CI loads those with the standard library only, while the list of reader pages currently needs a YAML package.
- The CI run after a description edit repeats only the jobs that read the title, description or labels; the docs rule must be one of them (AC-289.4).
- The sample runner skips YAML blocks in `e2e` mode without counting them, which is why AC-289.8 counts shell and console blocks only.
- Candidates for samples are read-only commands in the system repo, such as the system status, the autonomy levels or a database query. The step runs after the staging promotion, when the gitops tree has uncommitted changes.
- "A gate that checked nothing fails" is ADR-074; add the step to its coverage table.
- The PR description template and the contributing guide do not mention docs yet; both should show the docs line.

## Open questions

None.

## Changelog

- 2026-12-27 created
- 2026-12-27 priority P1 proposed: P1: normal bug or feature
- 2026-12-27 approved
- 2026-12-29 building
- 2026-12-29 done
- 2026-12-29 correction C1 approved by the user: tests/cplat/test_289_docs_gate.py (sha256 68a6ada04f6599b27f8b889167a705bac785ed1ed47c51d40cf9d9cdb0d6206d)
- 2026-12-29 correction C2 approved by the user: tests/cplat/test_225_doc_samples.py (sha256 32fd44577e37bf759f62b45ddc50153ee42c52d19ec2a85ef0b8201ca24b5235)
