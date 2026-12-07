---
spec_id: 236-gates-answer-from-structured-data-and
title: Gates answer from structured data and say UNKNOWN instead of guessing
status: building
priority: P1
shape: platform
tracks: [1263]
---

# 236 — Gates answer from structured data and say UNKNOWN instead of guessing

## Problem

The platform's gates (the release target and wait, the prod promotion evidence, the environment state of `cplat next`) keep giving false verdicts, because they read log text, cached state or partial data and still answer RED, WARNING or ready (#1263). Journeys 32 to 36 had six of them: a run-store timeout baked a WARNING into the prod PR (#1196), a 30-minute evidence cache hid the staging smoke (#1216), the release called a component ready for prod before the tag's image job failed (#1177), `release wait` read a CVE id from the `.trivyignore.yaml` example printed in the scan log (#1242), a short SHA gave NO RUN for a green run (#1243), and `cplat next` marked Dev done after main's pin-dev job failed (#1236). Each was fixed on its own (#1199, #1222, #1227, #1255, #1253), but the class remains: the next gate repeats it. Each false verdict costs a person stop or a long diagnosis; in journey 36 the release step alone took 16.5 M tokens, about 38 % of the journey.

## Stories

- As the person who releases and promotes, I want a gate to say UNKNOWN with the reason and the one command that checks again when it cannot see its data, so that I never act on a RED, WARNING or ready that the data does not support.
- As a coordinator session, I want a gate's verdict to come from structured data, so that text in a log or a cached read never sends me into a diagnosis of a problem that does not exist.
- As a platform maintainer, I want every gate reader tested against output of a real repo made from the current templates, so that a template change that alters the output breaks a test and not a journey.

## Acceptance criteria

- **AC-236.1** Given `cplat component release target` or `cplat component release wait`, when a source it needs cannot be read after its retries (a GitHub API call or run-store read that times out, answers 5xx, or is refused), then it prints `UNKNOWN: <what could not be read>: <reason>` and one line `Re-check: <command>` that repeats the same check, exits 3, carries `"verdict": "unknown"`, `reason` and `recheck` in its `--json` output, and prints no GREEN, RED, NO RUN, ready or published verdict derived from that source.
- **AC-236.2** Given main's `ci` run or the tag's `release-image` run whose image scan uploaded its machine-readable result (Trivy JSON), when `cplat component release wait --commit <sha>` decides on scan findings, then it counts only findings in that result with severity HIGH or CRITICAL, a fixed version, and an id not accepted in `.trivyignore.yaml` at that commit (AC-232.5); a CVE id that appears only in the run's log text (a step name, the printed `.trivyignore.yaml`, an example comment) never changes the verdict.
- **AC-236.3** Given a run whose image scan left no readable result (a repo from a template older than this change, an expired or failed artifact download), when `cplat component release wait` decides on scan findings, then it answers UNKNOWN as in AC-236.1 naming the run and the missing result, with `Re-check:` naming the re-run of the scan job, and never RED or GREEN from the log; for a repo whose template predates the result, the reason also names `/platform:update`.
- **AC-236.4** Given a commit passed as a short SHA, a branch or a tag, when `release target`, `release wait` or `cplat next` reads its runs, then the runs are read by the commit's full 40-character SHA, which the output names; given a job of that run that is queued or in progress (including the tag's `release-image` job), then the gate prints no GREEN, ready or published verdict for it, and `release wait` that reaches its time limit with the job still running answers UNKNOWN naming the job and its run link, never ready for prod.
- **AC-236.5** Given a prod promotion with `cplat instance promote … --to prod`, when a run-store or GitHub read the evidence needs fails after its retries, then that component's evidence shows `UNKNOWN: <what could not be read>: <reason>` and `Re-check: cplat instance promote … --refresh-evidence`, no `WARNING:` line comes from that failed read, its JSON lists the item under `unknown`, and the PR is still opened; a `WARNING:` line keeps coming only from data that was read (red, not run, no record found, a different commit or digest in staging, as AC-093.12 and AC-105.3 say).
- **AC-236.6** Given `cplat next`, when the source for a component's dev state (main's CI run, the pin pull request, the dev pin) cannot be read or its job is still running, then Dev is not shown as done and no staging promotion is offered for that build; an unreadable source shows Dev as `unknown: <reason>` with `cplat next` as the re-check, and `--json` lists it under `unavailable` (AC-203.5).
- **AC-236.7** Given the platform's test suite, when it runs, then each gate reader (scan result, workflow and check runs, run-store records, prod evidence, the `cplat next` dev state) has at least one test whose input is output captured from a GitHub repo rendered from the current templates, and one test of its UNKNOWN path; each captured sample names the platform version and the hash of the template workflow it came from, and a test fails, naming the sample to recapture, when that template workflow has changed since the capture.
- **AC-236.8** Given this change, when it is released, then a new ADR, listed in the ADR index, states the rule that a gate decides only from structured sources and answers UNKNOWN with a reason and one re-check command instead of RED, WARNING or ready on missing or running data, and a changelog fragment describes the change, including that image scan jobs now upload their result and that releases of a repo not yet updated answer UNKNOWN on scan findings.

## Non-goals

- Blocking a prod promotion on UNKNOWN evidence: the prod PR still opens and the decision stays with the person (AC-093.12, spec 093 non-goals).
- Gates outside the four named here (the ship's deploy and smoke checks, `cplat system ship wait`, `cplat pr wait`, the platform release); a follow-up can apply the ADR to them.
- Changing what counts as a blocking finding, or the accepted-vulnerability rules of spec 232.
- Caching between calls of `cplat next` (it stays stateless, AC-192.1) or the journey driver's own prod gate.

## Assumptions

- **A1** UNKNOWN exits 3, distinct from 0 (GREEN) and 1 (RED, refusal), so that a caller can tell "do not tag" from "fix something" (other option: exit 1 with the UNKNOWN line; affects AC-236.1).
- **A2** The scan's machine-readable result is Trivy's JSON report, uploaded as a workflow artifact by the `docker` job and the tag's `release-image` job with GitHub's default retention (other option: SARIF; affects AC-236.2, AC-236.3).
- **A3** A run without a scan result answers UNKNOWN and so blocks the tag until the scan is re-run or the repo updated, instead of falling back to reading log rows (other option: fall back to the #1255 log reader for runs from older templates; affects AC-236.3, AC-236.8).
- **A4** A failed read is not "no record": AC-093.12's warning for "no record" stays for a read that succeeded and found none, so this spec adds the UNKNOWN case beside it and replaces no criterion of spec 093 (other option: amend AC-093.12; affects AC-236.5).
- **A5** The prod PR opens with an UNKNOWN line rather than waiting, so the person refreshes it with `--refresh-evidence` as today (other option: refuse to open the PR while evidence is unknown; affects AC-236.5).
- **A6** Captured samples are tied to the template workflow by a content hash, so a template change forces a recapture (other option: a fixed age limit; affects AC-236.7).
- Decided by the user (2026-12-07, stop of spec-236.1): Fix the helper regex in test_236_scan_result.py (require the lookahead at the start of the expression, e.g. \{\{(?!\s*(?:github|matrix|...)\b)) so matrix.arch stays intact? Only the helper changes, no assertion line. Answer: "Approved: fix the test helper's regex, not the assertions. In tests/cplat/test_236_scan_result.py scan_steps(), change the lookahead to skip whitespace first: r'\{\{\s*(?!\s*(?:github|matrix|steps|secrets|env|runner|inputs|needs|vars|format|always|contains|startsWith|fromJSON|hashFiles)).*?\}\}' so ${{ matrix.arch }} survives. The AC-236.2 assertions stay."
- Decided by the user (2026-12-07, stop of spec-236.3): t9 needs a real capture: create a private scratch GitHub repo from the service-python template, push it, run main CI and a v0.1.0 tag run on the self-hosted runners, then run scripts/gate-samples.py capture. This session cannot create the repo (gh was refused approval) and samples must not be fabricated. Resume t9 in a session that may use gh repo create and push to a scratch repo. Answer: "t9 capture setup is done by the user session (user chose a PUBLIC scratch repo: private repos have no runner here). Repo: ika100/gate-samples-scratch, rendered from this branch's templates/service-python. Commit: ff17fefc9fa5d2485ab7420f8227360c62001857 (main ci run 47878470341, success; artifacts image-scan-amd64, image-scan-arm64, sbom-*, digests-*). Tag: v0.1.0 (tag ci run 47879100956, success; artifact image-scan-release). The in-progress run view (captured while the run was in_progress, gh run view --json with all fields) is at tests/cplat/fixtures/gates/main-run-view-in-progress.raw.json: capture must rewrite owner/repo to acme/svc in it, write it as main-run-view-in-progress.json and delete the .raw.json file. Everything else is read with gh now (the repo stays for recaptures). Run store: ika100/sdlc-runs (set CPLAT_RUNS_REPO). Write scripts/gate-samples.py and tests/cplat/gate_samples.py per the plan, run capture --repo ika100/gate-samples-scratch --commit ff17fefc9fa5d2485ab7420f8227360c62001857 --tag v0.1.0, and check that no committed sample names ika100 or gate-samples-scratch."

## Open questions

None open.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-06 created
- 2026-12-06 priority P1 given by you
- 2026-12-06 approved
- 2026-12-07 building
- 2026-12-07 answer to the stop of spec-236.1 approved by the user: "Approved: fix the test helper's regex, not the assertions. In tests/cplat/test_236_scan_result.py scan_steps(), change the lookahead to skip whitespace first: r'\{\{\s*(?!\s*(?:github|matrix|steps|secrets|env|runner|inputs|needs|vars|format|always|contains|startsWith|fromJSON|hashFiles)).*?\}\}' so ${{ matrix.arch }} survives. The AC-236.2 assertions stay."
- 2026-12-07 answer to the stop of spec-236.3 approved by the user: "t9 capture setup is done by the user session (user chose a PUBLIC scratch repo: private repos have no runner here). Repo: ika100/gate-samples-scratch, rendered from this branch's templates/service-python. Commit: ff17fefc9fa5d2485ab7420f8227360c62001857 (main ci run 47878470341, success; artifacts image-scan-amd64, image-scan-arm64, sbom-*, digests-*). Tag: v0.1.0 (tag ci run 47879100956, success; artifact image-scan-release). The in-progress run view (captured while the run was in_progress, gh run view --json with all fields) is at tests/cplat/fixtures/gates/main-run-view-in-progress.raw.json: capture must rewrite owner/repo to acme/svc in it, write it as main-run-view-in-progress.json and delete the .raw.json file. Everything else is read with gh now (the repo stays for recaptures). Run store: ika100/sdlc-runs (set CPLAT_RUNS_REPO). Write scripts/gate-samples.py and tests/cplat/gate_samples.py per the plan, run capture --repo ika100/gate-samples-scratch --commit ff17fefc9fa5d2485ab7420f8227360c62001857 --tag v0.1.0, and check that no committed sample names ika100 or gate-samples-scratch."
