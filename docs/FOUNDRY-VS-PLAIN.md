# When the foundry pays off, and when plain Claude is enough

This page is for anyone who decides between sdlc-foundry and Claude Code on its own. It shows what we measured from 2026-12-29 to 2026-12-31, what follows for your choice, and how the foundry gets better and simpler because of it.

## Short answer

| Your task | Use | Why |
|---|---|---|
| A clearly described change in one existing repo | **Plain Claude Code**, with the repo's own checks in CI | Same result in every run, at about a quarter of the cost and time |
| The same, but you want each criterion of a [spec](GLOSSARY.md#spec) reviewed and recorded | **The foundry with `--one-session`** | Same hidden-test result as the full setup. On the harder task it cost [about two thirds](#more-time-for-the-fault-check) and its tests caught about as many faults |
| A new service | **The foundry's template**, then plain Claude Code | 20 of 23 production basics in one second and without tokens; a short prompt to plain Claude gave 14 and 16 |
| A new service, and you can list every production requirement yourself | Either one | With the full list, plain Claude met 23 of 23 |
| Kubernetes manifests for several environments | **Plain Claude Code** for the first version | It deployed without a fix and added protections that the foundry leaves out today |
| Backup, restore and other work on live data | **The foundry** | The restore instructions of plain Claude looked right and failed in use; the foundry's restore runs on a real cluster in CI |
| Many repos that must stay alike and up to date | **The foundry**, but this is not measured | Plain Claude has no counterpart to one template and one update for all repos |

In one sentence: the foundry's value is in its templates and tested commands, not in splitting one change among several agents.

## What we compared

| Setup | What the session had |
|---|---|
| **Plain** | Claude Code and the task. No plugins, no `CLAUDE.md`, no `cplat` |
| **Light** | The repo's `CLAUDE.md`, the hooks and `cplat`. No role agents and no slash commands |
| **Full** | `/component:plan` and `/component:build` with every agent |

All sessions ran unattended with the same list of allowed commands. The main model was Claude Opus 5.6. The full setup also uses Sonnet 5.5 for some of its agents, as it does by default. Tests that no session could see graded every result. We wrote them before the first run and checked them against a solution of our own and against the unchanged code.

## A change in an existing repo

Two tasks in the same Python service with a Postgres database. "Due dates" adds one field. "Safe edits" adds versions, conflict checks, undo, history, safe repeats, an all-or-nothing batch and an upgrade of existing data.

| Task | Setup | Runs | Hidden tests passed | Time per run | Cost per run |
|---|---|---|---|---|---|
| Due dates | Plain | 1 | 67 of 67 | 5 min | USD 1.36 |
| Due dates | Light | 1 | 67 of 67 | 6 min | USD 1.60 |
| Due dates | Full | 1 | 67 of 67 | 28 min | USD 5.75 |
| Safe edits | Plain | 3 | 80 of 80 each | 10, 12, 19 min | USD 2.70, 2.91, 3.39 |
| Safe edits | Light | 2 | 80 of 80 each | 11, 12 min | USD 2.52, 2.67 |
| Safe edits | Full | 2 | 80 of 80 each | 60, 57 min | USD 10.92, 10.69 |
| Safe edits | Plain, Sonnet 5.5 | 3 | 80 of 80 each, **but the repo's own tests were red** | 3, 4, 3 min | USD 0.50, 0.74, 0.58 |

A fresh plain session then made a second change on top of each plain "safe edits" result. All three passed: 33 of 33 new tests, and still 80 of 80 of the first.

**Where the money goes.** In the first full run, the sessions that only coordinate cost USD 5.33 of USD 10.92. The agents that wrote the code cost USD 0.75. Writing the tests before the code took 28 of the 57 working minutes.

**What the extra work buys.** On "due dates", only the full setup also updated a dependency with known security holes, which the repo's audit reports. The full setup wrote more tests: about 1,400 changed lines against about 540. To see whether they are better, we put small faults into each solution's new code, one at a time, and ran its own tests.

| Setup | Results tested | Faults its own tests caught | Without faults that change nothing |
|---|---|---|---|
| Full | 2 | 224 of 240 (93 %) | 223 of 228 (98 %) |
| Light | 2 | 222 of 240 (92 %) | 222 of 229 (97 %) |
| Plain | 3 | 315 of 360 (88 %) | 314 of 342 (92 %) |
| Plain, Sonnet 5.5, plus one more session that strengthens the tests | 3 | 335 of 360 (93 %) | 335 of 354 (95 %) |

Full is a little ahead of plain here, but not of light. So strong tests need the repo's `CLAUDE.md` and checks at most, not the role agents. With two or three results per row, the gap to plain may also be chance. The last column leaves out faults that nobody could observe, by one fixed rule for all setups.

The last row had one more session. It was asked to break the new code, see whether a test notices, and add what is missing. With it, Sonnet's results came with green tests, for USD 1.67 to 2.37 and 17 to 19 minutes in total. On a light Opus result, the same extra session cost USD 4.16 and gained 3 of 120 faults, so it is not worth it there.

## One session instead of many agents

Step S1 of the plan below is built as an option: [`--one-session`](unattended-delivery.md#build-in-one-session-try-it). One session writes code, tests and docs. Then `cplat` runs the checks, tries every small fault it can find within 30 minutes per round, and starts a fresh reviewer that can only read. On 2026-12-30 we compared it with the full setup, on the same two tasks and with the same hidden tests. The first full runs are the ones from the table above.

| | Due dates, one session | Due dates, full | Safe edits, one session | Safe edits, full |
|---|---|---|---|---|
| Runs | 3 | 3 | 3 | 3 |
| Hidden tests passed | 67 of 67 each | 67 of 67 each | 80 of 80 each | 80 of 80 each |
| Cost per run, USD | 2.62, 2.93, 2.44 | 5.75, 7.37, 5.09 | 4.50, 4.36, 3.40 | 10.92, 10.69, 10.74 |
| Minutes per run | 16, 27, 20 | 28, 34, 26 | 33, 39, 22 | 60, 57, 82 |
| Faults its own tests caught | 137 of 146 (94 %) | 186 of 197 (94 %) | 316 of 360 (88 %) | 335 of 360 (93 %) |
| Without faults that change nothing | 137 of 143 (96 %) | 186 of 190 (98 %) | 314 of 334 (94 %) | 333 of 341 (98 %) |
| Missed faults that a caller can notice | 0 | 0 | 8 | 3 |

We set four limits before the first result. The option meets three of them.

| Limit | Result | Met |
|---|---|---|
| Every run passes every hidden test | 6 of 6 runs | yes |
| At most half the cost of the full setup | 46 % and 41 %, comparing the middle runs | yes |
| The reviewer refuses results that we broke on purpose | All four: a deleted test, a weakened test, a lint rule turned off and a criterion that is not met | yes |
| Catches about as many faults as the full setup | Level on "due dates". On "safe edits", all three runs were below all three full runs | **no** |

**What the missed limit means.** The delivered code was right in every run, but on the harder task its tests protect it less well against a later mistake. For example, no test in one run checked the history of an entry that a batch created. We found the 8 and the 3 by sending 101 requests to each version with a missed fault. These numbers are small, so chance may explain part of the difference. The runs of 2026-12-30 tried 20 of about 150 possible faults. That maximum is lifted now; the next section shows the repeated runs.

**Compared with plain Claude Code.** On "safe edits", the one-session tests caught about as many faults as those of the plain runs above (88 % each), for more money: USD 3.40 to 4.50 against USD 2.70 to 3.39. What the option adds is a review against each criterion, a record of it and a stop when a test or a check was weakened.

**What the comparison repaired.** We found two defects in the option and fixed them after the six runs. A second submit after a passed review crashed. And turning off strict type checking was not on the list that the reviewer must judge; with the fix, it refuses that too. A harmless change passes.

### More time for the fault check

The fault check of `--one-session` no longer stops at 20 faults. It goes on until every possible fault is tried or 30 minutes are over, in each round. On 2026-12-31 we repeated the three "safe edits" runs once, with the same task, hidden tests, 120 planted faults per run and rule for faults that change nothing.

| Safe edits | One session, 2026-12-30 | One session, 2026-12-31 | Full, 2026-12-30 |
|---|---|---|---|
| Hidden tests passed | 80 of 80 each | 80 of 80 each | 80 of 80 each |
| Faults its own tests caught | 316 of 360 (88 %) | 335 of 360 (93 %) | 335 of 360 (93 %) |
| Without faults that change nothing | 314 of 334 (94 %) | 329 of 337 (98 %) | 333 of 341 (98 %) |
| Missed faults that a caller can notice | 8 | 2 | 3 |
| Cost per run, USD | 4.50, 4.36, 3.40 | 6.58, 11.37, 7.21 | 10.92, 10.69, 10.74 |
| Minutes per run | 33, 39, 22 | 51, 105, 73 | 60, 57, 82 |
| Rounds used to fix findings | 0, 0, 0 | 0, 2, 1 | – |
| Faults tried in the first check | about 20 of 150 | 59 of 113, 60 of 122, 55 of 120 | – |

The code was written by Opus 5.6 and reviewed by Opus 5.5, as on 2026-12-30. We had set four limits before the runs. Two are met and two are missed.

| Limit | Result | Met |
|---|---|---|
| Every run passes all 80 hidden tests | 3 of 3 runs | yes |
| The three runs together catch at least 97 % of the faults that change something | 97.6 % | yes |
| The middle run costs at most USD 5.37, half of the full setup | USD 7.21, 67 % of the full setup | **no** |
| The first check of each run tries at least 80 % of its possible faults | 52 %, 49 % and 46 % | **no** |

**What got better.** The tests now protect the harder task about as well as those of the full setup. The reviewer found three real gaps before the pull request, and the runs closed them. One was a defect in the code: a very long version number in `If-Match` could match another version. That one came from a fault that no test had caught; the other two came from the review of the criteria.

**What it costs.** Each round can wait 30 minutes for the fault check, and a finding starts another round. The run with two such rounds cost more than any full run and took longer. The check ran out of time after about half of the faults.

**What the reviewer said about the missed faults.** Of the 8 missed faults that our rule counts, it had seen 2 and called both `not observable`. That was right: the 101 requests got the same answers with them. It had not listed the 2 that a caller can notice. Both are in one run: the answer to a repeated create for a todo that has changed, and a batch with an unknown operation.

**What follows.** `--one-session` stays an option that you choose for each run, and a person merges every pull request. Use it for small and medium changes in one repo; on a hard task, expect about two thirds of the cost and no gain in time. Keep the full setup where a missing test would be expensive, such as moving data or security. The default changes only after the larger comparison in step S1.

## A new service

We checked 23 production basics in each result, such as a container without root rights, a health check, metrics, a clean stop and scans in CI.

| How the service was made | Basics met | Time | Cost |
|---|---|---|---|
| Foundry template | 20 of 23 | 1 s | none |
| Plain, short prompt, two runs | 14 and 16 of 23 | 1.5 and 2 min | USD 0.37 and 0.56 |
| Plain, prompt that lists the requirements | 23 of 23 | 7 min | USD 1.56 |

The template misses three basics: some log lines are not JSON, the base image is not pinned by digest, and CI enforces no coverage limit although the template's own documents promise one. In the two short runs, the image could be built only after we created the lock file, because those sessions were not allowed to run `uv`.

## Kubernetes manifests for three environments

The task was a GitOps repo with dev, staging and prod, a Postgres database in each, secrets from a store and daily backups in prod.

| | Foundry | Plain, three runs |
|---|---|---|
| Time and cost | 1 s, no tokens | 4 to 6 min, USD 0.97 to 1.54 |
| Valid against the Kubernetes schemas | yes | yes, all three |
| Dev and staging start, and the API writes to its database | yes | yes, all three |
| CPU and memory requests | **only if you set them** | yes, all three |
| Network policies | **no** | yes, all three |
| Stays up while a node is emptied (disruption budget, spread replicas) | **no** | yes, all three |
| Restore works as written | tested in CI on a real cluster | **no**, in both results we tried |

We tried two of the three prod restores for real, on a test [cluster](GLOSSARY.md#cluster), following each README. Both brought all rows back, but each needed help.

In the first, the [API](GLOSSARY.md#api) stayed down until we restarted it, because the new database has a new password. When the database was recreated at once, as Argo CD may do, the restore failed completely.

In the second, the cluster refused one of the changes, so prod would have had no scheduled backups from then on. Neither fault showed up in the offline checks, and the sessions had no cluster to try them on.

The foundry's restore has had faults too: the [latest measured run](PERFORMANCE.md) needed one reply from a person there.

## What our own run records say

The platform records its runs. These figures cover 45 days up to 2026-12-29.

- **Most stops come from the platform's own rules.** Of 367 stops in planning, building and shipping, about 100 were about acceptance tests that were written before the code and locked. They touched 58 of the 217 [specs](GLOSSARY.md#spec) we tried to ship. In the cases we read, the test was often the part that was wrong.
- **The platform mostly works on itself.** About 73 % of the cost went into its own development. Of 639 changes since 2026-11-14, 304 are fixes.
- **More languages cost little.** No recorded run built a Go, TypeScript or .NET service or library. But of 639 changes since 2026-11-14, only 2 were made for these languages alone; 48 more changed them together with other templates. Their main cost is CI time: about a quarter of the minutes in six recent runs on `main`.
- **The fault check tests too little.** `cplat spec mutate` stops after 90 seconds. In 8 of the 14 platform builds that had 20 faults to try, it tried three or fewer.

## What these tests do not show

- One service, one language and few runs. Small differences between setups mean nothing here.
- The tasks were described exactly. We did not test vague requests, where the foundry's spec step may help.
- We wrote the tasks, the hidden tests and the list of 23 basics ourselves, and we knew what the foundry offers.
- Folder and branch names contained words such as `plain` and `pilot`, so a session could have guessed that it was being tested.
- Plain Claude has never made the whole journey from an empty folder to prod, which takes the foundry 89 minutes and USD 14.69.
- On the test cluster we applied the manifests by hand, not with Argo CD. For the restore we used another S3 endpoint and smaller database pods.
- The runs of 2026-12-31 had to raise one dependency with new security findings, which those of 2026-12-30 did not. Our planted faults are partly of the same kinds as those the check tries, so the faults that a caller can notice are the more independent sign.
- In the comparison of 2026-12-30, the full setup ran on a slightly older version of the platform, and the reviewer of the one-session runs used Opus 5.5.
- We wrote the 101 requests after we had seen which faults were missed, but used the same ones for both setups.
- One full run stopped at once because our own setup used a spec number twice. We started it again; the table shows the second start.
- Other work ran on the same computer, so times are rough. Costs are list prices.

## Plan: improve

The measured comparison of the setups is `cplat platform runs compare` ([steps](../scripts/cplat/benchmark/README.md#compare)). This page does not publish its results.

Each step names its proof. A step that misses its proof is dropped.

| # | Step | Why | Proof that it worked |
|---|---|---|---|
| I1 | Render default CPU and memory requests, network policies, a disruption budget and spread replicas | Plain Claude does it in every run, the foundry in none | `kube-linter` finds nothing in the rendered sample; the e2e test stays green; an e2e step empties one of two nodes and the API keeps answering |
| I2 | Close the three gaps of the service template | It promises a coverage limit that does not exist | The 23 checks run in CI against the rendered template and all pass |
| I3 | Give the fault check enough time to try every fault, also with `--one-session`, which tries about half of them on "safe edits". Start a session to strengthen the tests only when it catches fewer than 90 % | Today it tries too few faults to say anything. The extra session helped Sonnet much and Opus hardly | Three builds in a row try all their faults and end at 90 % or more. **Status 2026-12-31:** [not met](#more-time-for-the-fault-check): without a maximum, the first check of `--one-session` tried 46 to 52 % in its 30 minutes, though the tests ended at 93 % of all faults |
| I4 | Benchmark what plain Claude gets wrong: restore, upgrade, moving data, a node failure | Every setup solves the coding tasks, so they cannot tell setups apart | Plain Claude fails the new task at least once in three runs |

## Plan: simplify

| # | Step | Why | Proof that it worked |
|---|---|---|---|
| S1 | One session plans, writes code and tests, and opens the PR. CI, the fault check and one review by a fresh agent follow. Role agents stay for changes across several repos | Same hidden-test result, a quarter of the cost; half of the full run's cost is coordination | Three tasks, three runs each: every hidden test passes, at least as many faults caught as today, at most half the cost. **Status 2026-12-30:** built as an option; [two tasks measured](#one-session-instead-of-many-agents), **Status 2026-12-31:** with [more faults tried](#more-time-for-the-fault-check), the fault limit is met on "safe edits", but the cost limit is missed (67 % instead of 50 %) |
| S2 | Stop locking tests that were written before the code. A reviewer checks changed tests instead | The largest single cause of stops | Stops per shipped spec fall by a quarter in 30 days, and no more bugs are found after the merge than before |
| S3 | A new platform feature needs a real system that asks for it | Most of the cost goes into the platform itself | The platform's share of the cost falls below half within 60 days |

**Keep as it is:** the templates in all languages, the GitOps generator, backup and restore, promotion by digest, the CI checks and `/platform:fleet`. They cost no tokens to run, and that is where the foundry was ahead.

**Order.** I2 and I1 first, because they are small and help every generated repo. Then I3, because S1 and S2 rely on it as their safety net. S1 is built as an option next to today's path and stays one until its proof is in; I3 is the next step for it. S3 is a decision for the maintainer and needs no code.

## Background

[Spec 291](specs/291-benchmark-runs-compare-plain-light-and/spec.md) turns the comparison into a command, `cplat platform runs compare`, so the runs on this page can be repeated from the repo alone.
