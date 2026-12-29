---
spec_id: 206-headless-deny-rules-are-checked-before-a
shape: platform
spec_hash: aa971a5215c4
summary: Unattended runs refuse raw kubectl and helm writes; the deny-rules samples gain cluster reads and writes; earlier refused rules stay an unchanged prefix
tasks:
  - id: t1
    title: Append the kubectl and helm write rules and extend both samples
    files: [scripts/cplat/denyrules.py, tests/cplat/test_184_allowlist.py, docs/specs/184-parallel-ships-do-not-stop-each-other/spec.md]
    covers: [AC-206.8, AC-206.9, AC-206.10, AC-206.1, AC-206.2, AC-206.3, AC-206.4, AC-206.5, AC-206.6, AC-206.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Document the refused cluster writes and add the changelog fragment
    files: [docs/run-gates.md, docs/changelog.d/1769-unattended-runs-refuse-raw-cluster-writes.changed.md]
    covers: [AC-206.8, AC-206.9]
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 206 Headless deny rules are checked before a session starts (amendment: raw cluster writes)

This plan covers the amendment of 2026-12-28 (AC-206.8 to AC-206.10, A8 to A11). AC-206.1 to AC-206.7 are already built
([plan.v1.md](plan.v1.md)). t1 also lists them, because it extends the samples of AC-206.1 and AC-206.2, the check of
AC-206.4, AC-206.5 and AC-206.7 now runs on those larger samples, and the matcher of AC-206.3 and the `gh api` rules of
AC-206.6 must stay green with the longer list. Their code does not change.

The contract (rule forms, order, exact sample texts) is in [design.md](design.md): "Amendment" and Contract. The
amendment changes no prompt, plugin or template, so it needs no plugin version bump and no rules-register entry. The
testers update the acceptance file `tests/cplat/test_206_deny_rules.py` (design.md, "Acceptance tests"). It is in no task.

## t1 — Append the kubectl and helm write rules and extend both samples

**Files:** scripts/cplat/denyrules.py, tests/cplat/test_184_allowlist.py, docs/specs/184-parallel-ships-do-not-stop-each-other/spec.md
**Covers:** AC-206.8, AC-206.9, AC-206.10 (new); AC-206.1 to AC-206.7 (samples extended, rest kept green)
**Goal:** every session of an unattended run gets refused rules that block the raw `kubectl` and `helm` writes of
AC-206.8 (plain, with flags before the verb, in a pipe) and leave the cluster reads and platform commands of AC-206.9
open. The startup check proves both on every run, and the list from before the amendment stays an unchanged prefix.

**Implementation notes:**
- `denyrules.py`: add the module constants `KUBECTL_WRITES` and `HELM_WRITES` and the function `cluster_rules()`, exactly
  as in the design (two rules per verb: `Bash(<tool> <verb> *)` then `Bash(<tool> -* <verb> *)`; kubectl verbs first,
  then helm). Return `[...existing list...] + cluster_rules()` from `refused_rules`. Do not reorder or touch any earlier
  rule. A comment names spec 206 / #1769 as the source.
- `must_allow` and `must_refuse`: append the commands of the design's lists at the end, in exactly that text and order.
  Leave every existing entry alone.
- Leave the matcher, `problem` and `correction` unchanged. The plain rule refuses the `kustomize … | kubectl apply -f -`
  pipe through the existing compound split.
- `tests/cplat/test_184_allowlist.py`: this test compares the whole list (`== REFUSED_BEFORE`), so it must change in this
  task. Add a hand-written `CLUSTER` list built from literal verb tuples in the test. Do not import `KUBECTL_WRITES`,
  so that a change to the generator cannot hide a fault. Compare `refused_rules("main") == REFUSED_BEFORE + CLUSTER`.
  Add a comment: "AC-206.8 (spec 206) appends the kubectl and helm write rules; AC-184.4's 'stay as before' is about
  spec 184's own change."
- `docs/specs/184-parallel-ships-do-not-stop-each-other/spec.md`, `## Changelog`: append
  `- 2026-12-29 AC-206.8 (spec 206) appends the kubectl and helm write rules to the refused rules; "stay as before" in AC-184.4 is about spec 184's own change`.
  Change nothing else in that spec.
- `preflight._self_check` runs at import and must stay green. No run-allowlist sample starts with `kubectl` or `helm`,
  so it should pass, but confirm it.

**Done when:** the acceptance tests for AC-206.8, AC-206.9 and AC-206.10 in `test_206_deny_rules.py` pass, and so do
the existing AC-206.1 to AC-206.7 tests. `problem(refused_rules(d), d, [component branch, "feature/x"])` is None for
`main`, `master`, `trunk` and `develop`. These stay green under `devbox run test-fast`: `test_184_allowlist.py`,
`test_preflight_131.py`, `test_179_allowlist.py`, `test_156_system_benchmark.py`, `test_186_plan_merge.py`,
`test_1494_unit_git_mv.py`, `test_1531_unit_read_shapes.py`, `test_241_codescan_read.py`, `test_207_*.py`,
`test_headless_131.py` and `test_285_*.py`.

## t2 — Document the refused cluster writes and add the changelog fragment

**Files:** docs/run-gates.md, docs/changelog.d/1769-unattended-runs-refuse-raw-cluster-writes.changed.md
**Covers:** AC-206.8, AC-206.9
**Goal:** users learn that an unattended session cannot change a cluster with raw `kubectl` or `helm`, and how a run
changes one instead.

**Implementation notes:**
- `docs/run-gates.md`, in the deny-rules paragraph after "…a push to the default branch, a force push, a merge.": the
  refused rules also block raw cluster writes in every unattended session. List them: `kubectl apply`, `delete`,
  `patch`, `exec`, `rollout restart` and the other write verbs, and `helm install`, `upgrade`, `uninstall`, `delete`,
  `rollback`. They are refused written plainly, with flags before the verb, in a pipe, and with `--dry-run`. Reads stay
  open: `get`, `describe`, `logs`, `top`, `config`, `rollout status`, `wait`, `auth can-i`, `port-forward`, `helm list`,
  `helm template`. A run changes a cluster through `cplat` or a `devbox` script. The rules hold for every cluster,
  the local one included. Use no spec numbers in the guide.
- Fragment in the style of `285-secret-read-blocks-publishing.added.md`: a bold one-sentence summary ending in `(#1769).`,
  then three points. Unattended sessions now refuse raw `kubectl` and `helm` writes (name the verbs briefly). Reads and
  the `cplat` and `devbox` cluster commands still run. The startup check of the refused rules covers them. The section
  is `changed`, so the fragment needs no `Caused by:` line.

**Done when:** `devbox run ci` passes the docs checks: the link check, `check-docs.py`, and `release-check.py rows` for
the fragment.
