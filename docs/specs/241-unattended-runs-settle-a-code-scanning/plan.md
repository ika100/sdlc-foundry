---
spec_id: 241-unattended-runs-settle-a-code-scanning
shape: platform
spec_hash: 9e4dcb05cce1
summary: A red code-scanning check reaches the land as alert lines read by cplat; each alert key gets one restructure round, then cplat dismisses the fixed false-positive classes (recorded in the PR body and the run record, reopenable) or escalates with the alert details; sessions cannot call the code-scanning API
tasks:
  - id: t1
    title: failsum renders a verbatim CI check whole with its own signature
    files: [scripts/cplat/failsum/core.py]
    covers: [AC-241.1]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: codescan reads, orders, dismisses and reopens code-scanning alerts
    files: [scripts/cplat/codescan.py]
    covers: [AC-241.1, AC-241.2, AC-241.5, AC-241.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: The run's refused rules refuse gh api code-scanning calls
    files: [scripts/cplat/denyrules.py, tests/cplat/test_184_allowlist.py]
    covers: [AC-241.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t8
    title: Ship prompt branch, hard-rule register, guide, versions and changelog
    files: [plugins/component/references/ship-land-red.md, docs/rules/plugins/component/references/ship-land-red.yml, docs/rules/register.yml, docs/unattended-delivery.md, .claude-plugin/marketplace.json, plugins/component/.claude-plugin/plugin.json, docs/changelog.d/241-code-scanning-false-positives.added.md]
    covers: [AC-241.3, AC-241.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: The pure code-scanning decision and the shared frozen-test set
    files: [scripts/cplat/codescan_decide.py, scripts/cplat/testdiff_select.py, scripts/cplat/escalate_testdiff.py]
    covers: [AC-241.3, AC-241.4, AC-241.5, AC-241.7, AC-241.8]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t5
    title: Ship-land handling of code-scanning alerts, PR block, run record and reopen
    files: [scripts/cplat/codescan_land.py, scripts/cplat/codescan_pr.py, scripts/cplat/runs.py]
    covers: [AC-241.2, AC-241.3, AC-241.4, AC-241.5, AC-241.6, AC-241.7, AC-241.8]
    parallel_safe: true
    depends_on: [t2, t3]
    done: true
  - id: t7
    title: A red dispatcher fix-unit land with code-scanning alerts escalates
    files: [scripts/cplat/dispatch_units.py]
    covers: [AC-241.2, AC-241.7]
    parallel_safe: true
    depends_on: [t2, t3]
    done: true
  - id: t6
    title: Wire the alert summary, the land handling, the PR block and reopen-alert into ship
    files: [scripts/cplat/ship.py]
    covers: [AC-241.1, AC-241.2, AC-241.3, AC-241.4, AC-241.5, AC-241.6, AC-241.7, AC-241.8]
    parallel_safe: true
    depends_on: [t1, t2, t5]
    done: true
human_steps:
  - "Check once on a test repo whether dismissing every alert of a PR turns its code-scanning check green without a new analysis; the land handles both outcomes (it pushes an empty commit when the check stays red), the answer only tells whether that fallback is ever used"
  - "Make sure the gh login that runs unattended ships can read and dismiss code-scanning alerts: a classic or OAuth token with `repo` (it includes `security_events`), or a fine-grained token with Code scanning alerts: read and write"
---

# Plan — 241 Unattended runs settle a code-scanning false positive by restructuring once or dismissing with a recorded reason

Levels: t1, t2, t4, t8 (parallel) → t3 → t5, t7 (parallel; disjoint files) → t6. The contract is `design.md`, section
Contract; each task copies the parts it touches. Every GitHub call goes through `ship.gh(args, cwd=repo, check=False)`
with exactly the `args` of the contract's table, because the acceptance tests replace `ship.gh` and match on them.

## t1 — failsum renders a verbatim CI check whole with its own signature

**Files:** scripts/cplat/failsum/core.py
**Covers:** AC-241.1
**Goal:** a `CiCheck` with `verbatim` lines becomes a `Check` whose format is `fmt`, whose tail is exactly those lines,
which renders whole at every step of the 80-line schedule, and whose `normalized()` lines are `<name>|<fmt>|<key>` per
entry of `keys` (or the unknown-format line when `keys` is empty). Every existing check renders byte for byte as before.

**Implementation notes:**
- `CiCheck`: add `verbatim: tuple[str, ...] | None = None`, `fmt: str | None = None`, `keys: tuple[str, ...] = ()` (defaults keep every caller valid).
- `Check`: add `keep: bool = False`, `keys: tuple[str, ...] = ()` after the existing fields.
- `ci_check`: a verbatim check skips the parsers: `Check(c.name, c.name, "?", log, (c.fmt,) if c.fmt else (), (), None, tuple(c.verbatim), 0, keep=True, keys=tuple(c.keys))`; `log` as today (a path when `c.log` is set).
- `Summary._lines`: a `keep` check without entries emits its whole tail, not `tail[-tl:]`; `normalized`: a check with `keys` emits one line per key with its format.
- `failsum/__init__.py` re-exports nothing new (the names stay in `CiCheck`/`Check`); the package still imports neither `budget`, `ship` nor `runs`.

**Done when:** the AC-241.1 acceptance tests that build a summary from a verbatim check pass, and the existing failsum and
summary tests pass (`cplat quiet test-fast -- tests/cplat/test_108_ship.py` and the failsum tests).

## t2 — codescan reads, orders, dismisses and reopens code-scanning alerts

**Files:** scripts/cplat/codescan.py
**Covers:** AC-241.1, AC-241.2, AC-241.5, AC-241.6
**Goal:** the module of design.md, section "GitHub calls": `Alert`, `Denied`, `tool_of`, `open_alerts`, `dismiss`,
`reopen`, `ordered`, `lines`, `denied_reason`, with the alert line, order, 20-line cap and the AC-241.2 reason exactly as
the contract states.

**Implementation notes:**
- `tool_of(repo, check)`: `None` for an Actions check (`ship.run_of(check)`); a link containing `/security/code-scanning` → the check name; a link `…/runs/<id>` → `gh api repos/<slug>/check-runs/<id>`, tool when `app.slug == "github-advanced-security"`; strip a leading `Code scanning results / `. Slug from `core.url_slug(link)`.
- `open_alerts`: the `--paginate --jq .[]` call; parse one JSON object per non-empty line; `severity` = `rule.security_severity_level` or `rule.severity` (lower-case); `message` = first line of `most_recent_instance.message.text`; `classes` from `most_recent_instance.classifications`.
- Denial detection: after a call with empty output, stderr `ship.GH_ERRORS[" ".join(args[:2])]` containing `HTTP 403` or `HTTP 404` → `Denied(verb, slug)`; other errors → `PlatformError` with the hint "a GitHub API error, not a statement about the alerts; run the land again".
- `dismiss` refuses any reason other than `false positive` / `used in tests` with a `ValueError` (never `won't fix`) and cuts the comment to 280 characters.
- `reopen` returns `None` or gh's first error line (`ship.first_line`).
- Import `ship` inside the functions (ship imports this module via t6), so tests that replace `ship.gh` reach every call.

**Done when:** the acceptance tests of the alert line, order and cap (AC-241.1), the denial reason (AC-241.2), and the
dismiss/reopen call shapes (AC-241.5, AC-241.6) that test this module directly pass.

## t4 — The run's refused rules refuse gh api code-scanning calls

**Files:** scripts/cplat/denyrules.py, tests/cplat/test_184_allowlist.py
**Covers:** AC-241.9
**Goal:** `refused_rules()` ends with `Bash(gh api *code-scanning*)`; `must_refuse` gains the two samples of the contract,
so `denyrules.problem` keeps the rule in place, and `cplat headless --dry-run` prints it in its `refused:` line.

**Implementation notes:**
- Append the rule after the existing `gh api` rules; check that no `must_allow` sample and no run-allowlist rule matches it (`preflight._self_check` runs at import).
- `tests/cplat/test_184_allowlist.py`: `REFUSED_BEFORE` gains the new rule at the same position, with a comment `# AC-241.9 adds the code-scanning rule`; nothing else in that file changes.

**Done when:** the AC-241.9 acceptance tests pass and `cplat quiet test-fast -- tests/cplat/test_184_allowlist.py
tests/cplat/test_206_deny_rules.py tests/cplat/test_179_allowlist.py tests/cplat/test_preflight_131.py
tests/cplat/test_headless_131.py` passes.

## t8 — Ship prompt branch, hard-rule register, guide, versions and changelog

**Files:** plugins/component/references/ship-land-red.md, docs/rules/plugins/component/references/ship-land-red.yml, docs/rules/register.yml, docs/unattended-delivery.md, .claude-plugin/marketplace.json, plugins/component/.claude-plugin/plugin.json, docs/changelog.d/241-code-scanning-false-positives.added.md
**Covers:** AC-241.3, AC-241.9
**Goal:** the coordinator hands a code-scanning red to the coder with the `restructure:` lines and the `restructure brief:`
line the land prints, and never touches alerts itself; the register records the new hard rule; users read how the run
settles code-scanning alerts.

**Implementation notes:**
- `ship-land-red.md`: in the RED bullet, hand over "its failure summaries, `restructure:` lines with the `restructure brief:` line, and log paths"; add a branch next to the security check: a code-scanning red is settled by `cplat component ship land` itself (it dismisses or escalates; a printed escalation ends the round), and `**Hard rule:** never read, dismiss or reopen a code-scanning alert yourself, because only cplat applies the conditions the user approved`. The file must not grow (register rule 6): tighten the existing wording to pay for it. Do not raise the baseline.
- `ship-land-red.yml`: entry R3 for the hard sentence (`class: hard`, `hard: code-scanning-dismissed-only-by-cplat`), and practice entries for any new rule sentence, `source: spec 241`.
- `register.yml` `hard:`: `code-scanning-dismissed-only-by-cplat: {enforced_by: cplat headless, source: spec 241}` (15 of at most 20).
- `docs/unattended-delivery.md`: a paragraph after the dependency-patch paragraph: alert lines in the summary, one restructure per alert, what cplat dismisses (test files; the four clear-text rules in production code below critical), at most 5 per run, the PR section and `cplat component ship reopen-alert`, everything else stops the run; the gh permission it needs. No spec numbers in the guide.
- Component plugin minor bump in both `plugin.json` and `marketplace.json`; changelog fragment per `docs/changelog.d/README.md`.

**Done when:** `cplat platform rules check` passes, `cplat platform pr-check` reports no version or fragment problem, and
`devbox run validate` passes.

## t3 — The pure code-scanning decision and the shared frozen-test set

**Files:** scripts/cplat/codescan_decide.py, scripts/cplat/testdiff_select.py, scripts/cplat/escalate_testdiff.py
**Covers:** AC-241.3, AC-241.4, AC-241.5, AC-241.7, AC-241.8
**Goal:** `decide()` returns restructure / dismiss / escalate exactly by the five steps, the cap and the all-or-nothing
rule of design.md, section Decision; the reason, condition and comment texts come from this module; the frozen acceptance
test files come from one function shared with `escalate_testdiff`.

**Implementation notes:**
- `FALSE_POSITIVE_RULES`, `MAX_DISMISSALS = 5`, `Dismissal`, `Decision`, `is_test` (`budget._TESTFILE` or `"test" in a.classes`), `decide(alerts, restructured, dismissed, frozen, kind)`; kind `fix-unit` escalates every alert.
- Text helpers: `condition_text(d: Dismissal, a: Alert) -> str`, `comment(run_id, pr_url, text) -> str` (≤ 280), `decision_reason(alerts, restructured_once: bool) -> str` (`no progress: ci: code scanning: <n> alert(s) need a decision: …`, AC-241.1 order and cap, `; restructured once`), `evidence(alerts) -> str` (one line per alert with its `url`).
- `testdiff_select.frozen_set(root) -> set[str]`: move lines 52–64 of `escalate_testdiff._judge` (base resolution, `frozen_base`, `frozen_files`, fallback) into it; `escalate_testdiff` calls it and behaves exactly as before; any exception → empty set.
- No GitHub, git or file writes in `codescan_decide.py`.

**Done when:** the acceptance tests of AC-241.3, AC-241.4, AC-241.5, AC-241.7 and AC-241.8 that call `decide` directly
pass, and the #1383 escalation tests still pass (`cplat quiet test-fast -- tests/cplat/` files that import `escalate_testdiff`).

## t5 — Ship-land handling of code-scanning alerts, PR block, run record and reopen

**Files:** scripts/cplat/codescan_land.py, scripts/cplat/codescan_pr.py, scripts/cplat/runs.py
**Covers:** AC-241.2, AC-241.3, AC-241.4, AC-241.5, AC-241.6, AC-241.7, AC-241.8
**Goal:** `codescan_land.handle(repo, st, pr, failed) -> Outcome` implements the flow of design.md, section "Ship land
output" (STOP / RED / REWAIT / NONE, the printed lines, dismissals, state, run record, PR body update, escalations), and
`reopen_command(slug, number, run_id) -> int` implements the reopen command contract.

**Implementation notes:**
- `Outcome(kind, lines, exclude)`: `exclude` names the code-scanning checks whose alerts were all dismissed, so t6 leaves their keys out of `normalized`.
- Alerts come from `c["_code_scanning"]` (a `list[Alert]` or a `Denied`), set by `ship._ci_checks` (t6); frozen set from `testdiff_select.frozen_set(repo)`.
- Escalations through `ship.escalate(repo, reason, cause, evidence=…, stage="ci")` after `ship.save_state(repo, st)`, so the escalation's own state load sees the dismissals.
- Dismissed entries exactly as the contract; `reopen` command string `cplat component ship reopen-alert <slug> <n> --run <run id>`; record via `runs.mutate(st["run_id"], …)` setting `code_scanning.restructured` and `.dismissed` key by key (keep `reopened`).
- PR body: `codescan_pr.section(entries)` / `apply(body, block)` with the `<!-- cplat:code-scanning -->` markers; write `core.PR_BODY` in the repo when it exists, then `gh pr edit <pr> --body-file <it>`; a failed edit is a printed note, never a failure.
- `runs.code_scanning_followup(run_id, slug, number, at)`: one follow-up line `code-scanning-reopened`, signature `code-scanning-reopened:<slug>#<n>`, like `deferred_followup`.
- `reopen_command`: `codescan.reopen`; success → active record (`runs.mutate` appends to `code_scanning.reopened`) or else the follow-up; prints and exit codes as the contract.

**Done when:** the acceptance tests of AC-241.2 to AC-241.8 that drive `codescan_land` with a fake `ship.gh` pass, and the
reopen tests of AC-241.6 pass.

## t7 — A red dispatcher fix-unit land with code-scanning alerts escalates

**Files:** scripts/cplat/dispatch_units.py
**Covers:** AC-241.2, AC-241.7
**Goal:** a fix unit whose land ends red with a red code-scanning check escalates with cause `decision` and the AC-241.7
reason when any alert is open, with cause `environment` and the AC-241.2 reason when GitHub refuses the read, and as
today otherwise; nothing is dismissed.

**Implementation notes:**
- `codescan_verdict(wt, pr) -> tuple[str, str, str] | None` in `dispatch_units`: `ship.checks`, red checks with `codescan.tool_of`, `codescan.open_alerts`, `codescan_decide.decision_reason(alerts, False)` / `codescan.denied_reason`.
- `land()`: on `landed == "red"` call it; when it returns, `update_unit(..., landed="red", landed_cause=cause, landed_summary=reason, landed_evidence=evidence)`; the reason is not cut to `EXCERPT`.
- `_observe_land`: `cause=unit.get("landed_cause") or "code"`; the reason is the whole `landed_summary` for a code-scanning cause.
- Clear `landed_cause` in `_start_land` together with `landed` and `landed_summary`.

**Done when:** the fix-unit acceptance tests of AC-241.2 and AC-241.7 pass and `cplat quiet test-fast --
tests/cplat/test_dispatch_units.py` passes.

## t6 — Wire the alert summary, the land handling, the PR block and reopen-alert into ship

**Files:** scripts/cplat/ship.py
**Covers:** AC-241.1, AC-241.2, AC-241.3, AC-241.4, AC-241.5, AC-241.6, AC-241.7, AC-241.8
**Goal:** every land's failure summary shows the code-scanning check as alert lines (AC-241.1), the ship land settles it
through `codescan_land` (restructure, dismiss and re-wait in the same land, escalate), `ship pr` keeps the dismissed block
in the PR body, and `cplat component ship reopen-alert` exists.

**Implementation notes:**
- `_ci_checks`: before the Actions branch, `tool = codescan.tool_of(repo, c)`; when set, read the alerts (the PR number from `pr`), store them or the `Denied` in `c["_code_scanning"]`, write the lines to the quiet log `ci-<name>` and append `failsum.CiCheck(name, link, log, text, verbatim=…, fmt="code-scanning", keys=…)` (keys `"<rule>|<path>"` for all alerts; none for the no-alert and denied lines). `_ci_checks` needs `pr`: pass it from `red_summary`.
- `red_summary` with summaries off: append the same verbatim lines after the title.
- `_land`: after a red `wait_green`, build the summary, then `codescan_land.handle`; STOP → return `(False, lines + its lines)`; REWAIT → settle as design.md says (poll `SETTLE = 300` s with `checks`; still red → `git commit -s --allow-empty -m "ci: run code scanning again after dismissing alerts #…"`, `push_ahead`), then wait again with a fresh `CheckWatch`, at most 2 re-waits per land, no `fix_rounds` increment and no `budget.attempt`; RED → `fix_rounds += 1` as today and `budget.attempt` with `normalized` excluding `Outcome.exclude`, plus the handler's lines. Move the `fix_rounds` increment after the handler.
- `_merge_locked`'s red after `settle`: the same handler; a REWAIT there returns a sentinel that `_land` turns into another pass of its wait loop.
- `open_pr`: `_codescan_block(repo, st, body, body_file)` after `_deferred_block`, from `st["code_scanning"]["dismissed"]`, a failure is a note.
- `main`: subparser `reopen-alert` (`slug`, `number: int`, `--run` required) → `codescan_land.reopen_command`; add it to the module docstring's command list.
- Reset `st["code_scanning"]["rewaits"] = 0` at the start of each `land`.

**Done when:** all AC-241 acceptance tests pass, and the land and summary tests still pass (`cplat quiet test-fast --
tests/cplat/test_108_ship.py tests/cplat/test_dispatch_units.py` and the ship-land tests `devbox run test-fast` selects).
