---
spec_id: 260-client-facing-docs-site-structure
title: Client-facing docs site structure
status: done
priority: P1
shape: platform
---

# 260 — Client-facing docs site structure

## Problem

The site is organised by how the platform was built, not by what a prospective client asks. A docs audit on 2026-12-19
(212 built pages) found: the landing page runs to 1,131 words with ten differentiators and one call to action, and its
proof numbers are typed by hand and went stale (it still shows 104 minutes per run; the latest recorded journey took 84). Nothing answers "is it
for me?", "is it safe?" or "what does a run cost?" in one place; the answers are spread over the value page, the README
and a 60,000-word performance record. Guides are one flat list of mixed audiences; `unattended-delivery.md` (9,067
words) and `ADOPTING.md` (3,512 words) mix setup, reference and troubleshooting; the reference pages for `system.yaml`
and `cplat` cite spec numbers (about 150) that mean nothing to a reader; shapes are described on two pages, the domain
model on two, and two walkthroughs overlap. A separate docs PR (phase A) fixes the facts, puts the scenarios in the
sidebar, moves maintainer pages to their own group, extends the glossary and fixes the code of conduct contact. This
spec is the structure that follows it (phases B and C of the audit).

## Stories

- As a prospective client, I want the landing page to tell me in 30 seconds what I get, what I need and where to go
  next, so that I can decide to try it without reading the whole site.
- As a prospective client, I want one page each on fit and limits, security and trust, and measured runs, so that I can
  answer my team's first questions with a link.
- As a user of the platform, I want guides grouped by task (build, run, automate, adopt, tools) and pages short enough
  to read in one go, so that I find the page for my task quickly.
- As a user, I want reference pages with one heading per `system.yaml` key and per `cplat` command, without spec
  numbers, so that I can link to and search for one entry.
- As the maintainer, I want the proof numbers generated from the performance record and the structure checked in CI, so
  that the site cannot go stale or drift back into its old shape.

## Acceptance criteria

Navigation.

- **AC-260.1** Given the built site, when the sidebar is read, then its top-level groups are, in this order: Overview,
  Why sdlc-foundry, Get started, Concepts, Scenarios, Guides, Reference, For maintainers; Why holds The problem, What you
  get, Is it for you?, Security and trust, Proof: measured runs, Compared with others, Vision and roadmap; Concepts
  holds a page The delivery flow; Guides holds the subgroups Build, Run, Automate, Adopt and Tools.
- **AC-260.2** Given the site's content pages, when `check-docs.py` runs, then it fails, naming the page, when a page
  is in no sidebar group or in more than one (the landing page, generated ADR pages under their own collapsed group and
  pages marked as redirect targets excepted).
- **AC-260.3** Given every URL the published site served before this change (the list recorded from the last build
  before it), when the new site is built, then each one either still serves its page or redirects to the page that
  replaced it; a build test fails on a recorded URL that returns not found, and the site's link validator passes.

Landing.

- **AC-260.4** Given the landing page, when it is read, then it holds at most 600 words of prose, a hero tagline that
  names both halves (agents build the feature; it runs on Kubernetes through GitOps), at most three differentiators
  with a link to Compared with others, one "You need" line naming the prerequisites, and exactly three calls to action:
  Quickstart, See a full run (Proof: measured runs) and Is it for you?
- **AC-260.5** Given the landing page and Proof: measured runs, when the site is built, then every number on them about
  runs (time, person minutes, tokens, cost, criteria, defects) and the test count comes from a generated source (the
  tables of `docs/PERFORMANCE.md`, the test collection count) through a build-time include; `check-docs.py` fails, with
  file and line, on a digit-bearing run figure typed by hand on these pages.

New pages.

- **AC-260.6** Given Proof: measured runs, when the site is built, then it shows a table of the recorded journeys
  (time, person minutes, tokens, cost, defects) and the latest journey in detail, generated from `docs/PERFORMANCE.md`,
  plus the method in at most five sentences and a link to the full record; it names no demo repository, organisation or
  account, only journey numbers.
- **AC-260.7** Given Is it for you?, when it is read, then it lists who the platform fits and who it does not fit, the
  prerequisites, the honest limits (moved from the value page, which keeps a link) and the project's maturity, and the
  value page no longer carries a limits section.
- **AC-260.8** Given Security and trust, when it is read, then it names what needs a person's approval, what the
  platform never does (applies to a cluster outside GitOps, stores a secret in git, sends telemetry), and the guard
  rails a reviewer asks about (locked tests, budgets, digest-pinned production images, pinned Actions, image scans,
  SBOMs, scrubbed issue reports), each with a link to the concept, guide or ADR that shows it.
- **AC-260.9** Given The delivery flow, when it is read, then it shows the flow from spec to production as one diagram
  under the rules of AC-225.10 and states the decisions that stay with a person; the merging guide keeps its setup and
  links here instead of repeating the summary.

Reference.

- **AC-260.10** Given the generated reference pages for `system.yaml` and `cplat`, when they are built, then each key
  and each command has its own heading and anchor, and the Reference group is in `check-docs.py`'s plain-language
  scope, so that a spec number on a Reference page fails with file and line.
- **AC-260.11** Given the Reference group, when it is read, then it holds one Shapes table (generated from the shape
  registry; the concept page links to it instead of a second table), Domain model in depth (moved from Concepts, which
  keeps the short page) and Run records and budgets (split from `unattended-delivery.md`).

Splits and merges.

- **AC-260.12** Given the split pages, when the change lands, then `unattended-delivery.md` is a setup guide with run
  records, budgets and the Grafana view moved out to their own pages, `ADOPTING.md` is split into adopting an existing
  repo, migrating from 4.x and troubleshooting, and no reader page holds more than 2,500 words of prose (generated
  Reference pages and records excepted), checked by `check-docs.py` with the page and its count.
- **AC-260.13** Given the pages the audit found duplicated (two walkthroughs, two shapes descriptions, two domain model
  descriptions, autonomy levels against Compared with others), when the change lands, then each topic has one
  canonical page, the other page is removed or reduced to a link, and its old URL redirects (AC-260.3).

Constraints.

- **AC-260.14** Given Watch a real run, when the change lands, then its content is byte-identical to before (AC-225.12
  stays); only its sidebar place may change.
- **AC-260.15** Given the changed and new pages, when `check-docs.py` runs, then they pass every rule of the style guide
  (lead, sentence, mean, paragraph, replaced terms, glossary first use, sample markers), name commands in prose as code
  (for example `cplat platform runs`), and a test fails on a new occurrence of the maintainer's account, organisation or
  home path on a reader page compared with the page list before the change.

## Non-goals

- Phase A of the audit (facts, scenarios in the sidebar, the maintainer group, glossary entries, the code of conduct
  contact): a separate docs PR does it.
- Content changes to Watch a real run, recordings or screenshots.
- A new docs framework, a search service or a client-side renderer.
- Web console screenshots or console features.
- Rewriting ADRs, specs, the changelog or the full performance record.
- Translating the docs.
- A platform release; another session releases.

## Assumptions

Proposed, awaiting the user.

- **A1** Phase A has merged before this is built; the maintainer group and the scenarios group it creates are reused
  (other option: build both together; affects AC-260.1).
- **A2** Redirects use the site framework's built-in redirects, with the pre-change URL list committed as test data
  (other option: stub pages with a link; affects AC-260.3).
- **A3** Generated numbers are build-time includes read from the tables of `docs/PERFORMANCE.md`, so a recorded journey
  updates the landing page and Proof without an edit (other option: a script that rewrites the pages and a CI check of
  drift; affects AC-260.5, AC-260.6).
- **A4** The page limit is 2,500 words of prose and the landing limit 600 (other option: 2,000 and 500; affects
  AC-260.4, AC-260.12).
- **A5** The work lands as two PRs, navigation and landing first, then the splits and the reference generator, each
  merged on green CI (other option: one PR; affects all criteria).
- **A6** The full performance record stays published under For maintainers; Proof links to it (other option: unpublish
  the record; affects AC-260.6).
- Decided by the user (2026-12-21, stop of spec-260.1): How should DOMAIN-MODEL.md meet the page-length rule: split resource-type and scaling sections into a new page and repoint the pinned tests, exempt DOMAIN-MODEL.md in docprose.py, or cut unpinned prose? Answer: "approved by the person 2026-12-21: split. Move the resource-type and scaling sections of docs/DOMAIN-MODEL.md to a new reference page (e.g. docs/RESOURCES.md, linked from DOMAIN-MODEL and the site sidebar) and repoint the pinned tests (test_cache_118_cmds, test_broker_119_cmds, test_bucket_116_cmds, test_scale_120_cmds, test_upgrade_121_ops, test_backup_117_cmds) to the new page: location only, the checked content stays. Record those test changes with the person's approval. CLUSTERS.md via the planned split."
- Decided by the user (2026-12-21, stop of spec-260.2): Apply the proposed change to tests/cplat/test_260_docs_structure.py: fake programs written through waiting.with_prelude (AC-178.5) and the dist fixture deletes guides/user-journey so the missing-URL test can fail; +8/-3 lines, tests: test_check_dist_fails_a_recorded_url_that_is_missing_ac_260_3, test_measure_components_and_the_data_file_are_wired_ac_260_5, test_plain_text_removes_spec_numbers_ac_260_10 Answer: "In tests/cplat/test_260_docs_structure.py you may change the test harness only: add the two fake_prelude stubs and give the dist fixture guides/user-journey. Do not change any assertion line. If an assertion itself is wrong, stop again and name the line and why."
- Decided by the user (2026-12-21, stop of spec-260.3): Apply the harness-only change to tests/cplat/test_260_docs_structure.py: with_prelude on the two uv stubs (measured_json, generated_reference) and in test_check_dist_fails_a_recorded_url_that_is_missing_ac_260_3 unlink guides/user-journey/index.html from the dist fixture before check_dist; no assert line touched or added; the checker still counts 1 assertion line changed Answer: "Yes, approve and apply the change to tests/cplat/test_260_docs_structure.py: import with_prelude from waiting and wrap the two uv stubs with it, and in test_check_dist_fails_a_recorded_url_that_is_missing_ac_260_3 delete guides/user-journey/index.html from the dist fixture before calling check_dist. No assert statement changes. Approved by the user on 2026-12-21; record it as a deferred approval."
- Decided by the user (2026-12-22, stop of spec-260.4): CI red after 4 fix rounds on PR 1586: 'documentation site builds' fails in check-docs.py --generated: reference/cplat.md:1378 'Spec 180' and :2041 'Spec 102' on a reader page (cplat help text carries spec numbers that plainText in site/scripts/generate-reference.mjs does not strip). Fix: strip or move those to a Background section; earlier rounds fixed dispatch.md word cap and the generate-measured test count. Answer: "Yes, go ahead and fix it: strip spec numbers from the cplat help text on reader pages. Make plainText in site/scripts/generate-reference.mjs drop 'Spec NNN' references (or move them to a Background section) so check-docs.py --generated passes on reference/cplat.md, then regenerate and continue."
- Decided by the user (2026-12-22, stop of spec-260.5): ship pr red: test_180_repo_rules timeout (>120s) in changelogpins._problems; reruns replay the same 20261222-183624 log, so a fresh ci run is needed on an idle machine; the fix (plainText, commit 7992cee7) is unpushed and PR 1586 is still red on Spec 180/102 in reference/cplat.md
The platform checkout /Users/eike/Dev/sdlc-foundry-dispatch-main is at 6ce0093b, 1 commits behind origin/main: fixes merged since are not in this run. Answer: "Yes, go ahead: verify with the tests that name this spec's criteria and the tests of the files you changed only (cplat spec trace for the list; run them directly with a timeout), plus cplat quiet quality, and do not wait on a full local cplat quiet test-fast. The full local runs hang on random tests on this machine (being diagnosed separately; not caused by this spec), and CI runs the full suite on the PR before anything merges. Then continue to the PR and land."

## Notes for the architect

- Sidebar: `site/astro.config.mjs`; synced pages: `site/scripts/sync-docs.mjs`; reference generator:
  `site/scripts/generate-reference.mjs`; plain-language scope: `PLAIN` in `scripts/check-docs.py`.
- Extend `check-docs.py` and `site/scripts/check-dist.mjs`; do not add a second checker.
- The site lock file change must stay additive (A13 of spec 225).

## Open questions

- ~~Moving Watch a real run within the sidebar is a navigation change, not a content change; is that allowed under its freeze? (suggested: yes, its content stays byte-identical and only its sidebar place changes; affects AC-260.14)~~ Answered 2026-12-19: yes, only its sidebar place changes, its content stays byte-identical.
- ~~The published performance record links to the demo organisation many times; does it stay as it is when it moves under For maintainers? (suggested: yes, it is an existing record and out of scope; Proof itself names no demo organisation; affects AC-260.6, AC-260.15)~~ Answered 2026-12-19: yes, the record and its links stay as they are.
- ~~Should Security and trust state that the project is a single-maintainer, non-commercial project, as the README does? (suggested: yes, on Is it for you? under maturity, with a link from Security and trust; affects AC-260.7, AC-260.8)~~ Answered 2026-12-19: yes, on Is it for you? under maturity, linked from Security and trust.

## Changelog

- 2026-12-19 created
- 2026-12-19 priority P1 proposed: P1: normal bug or feature
- 2026-12-19 amended: open questions answered by the user (Watch a real run may move in the sidebar; performance record links stay; single-maintainer, non-commercial stated)
- 2026-12-19 approved
- 2026-12-20 building
- 2026-12-21 answer to the stop of spec-260.1 approved by the user: "approved by the person 2026-12-21: split. Move the resource-type and scaling sections of docs/DOMAIN-MODEL.md to a new reference page (e.g. docs/RESOURCES.md, linked from DOMAIN-MODEL and the site sidebar) and repoint the pinned tests (test_cache_118_cmds, test_broker_119_cmds, test_bucket_116_cmds, test_scale_120_cmds, test_upgrade_121_ops, test_backup_117_cmds) to the new page: location only, the checked content stays. Record those test changes with the person's approval. CLUSTERS.md via the planned split."
- 2026-12-21 answer to the stop of spec-260.2 approved by the user: "In tests/cplat/test_260_docs_structure.py you may change the test harness only: add the two fake_prelude stubs and give the dist fixture guides/user-journey. Do not change any assertion line. If an assertion itself is wrong, stop again and name the line and why."
- 2026-12-21 answer to the stop of spec-260.3 approved by the user: "Yes, approve and apply the change to tests/cplat/test_260_docs_structure.py: import with_prelude from waiting and wrap the two uv stubs with it, and in test_check_dist_fails_a_recorded_url_that_is_missing_ac_260_3 delete guides/user-journey/index.html from the dist fixture before calling check_dist. No assert statement changes. Approved by the user on 2026-12-21; record it as a deferred approval."
- 2026-12-21 done
- 2026-12-22 answer to the stop of spec-260.4 approved by the user: "Yes, go ahead and fix it: strip spec numbers from the cplat help text on reader pages. Make plainText in site/scripts/generate-reference.mjs drop 'Spec NNN' references (or move them to a Background section) so check-docs.py --generated passes on reference/cplat.md, then regenerate and continue."
- 2026-12-22 answer to the stop of spec-260.5 approved by the user: "Yes, go ahead: verify with the tests that name this spec's criteria and the tests of the files you changed only (cplat spec trace for the list; run them directly with a timeout), plus cplat quiet quality, and do not wait on a full local cplat quiet test-fast. The full local runs hang on random tests on this machine (being diagnosed separately; not caused by this spec), and CI runs the full suite on the PR before anything merges. Then continue to the PR and land."
- 2026-12-22 back to building: re-plan after a land conflict (spec 266)
- 2026-12-22 done
