---
spec_id: 279-a-ship-accepts-an-existing-pull-request
shape: platform
spec_hash: ae21dde58f39
summary: A component ship records a system repo PR that covers a gitops task (gitops use, or passed on by the system ship), merges it in plan order without touching it, leaves a joint run's dev PR to the system ship, and validates and commits its own gitops changes itself in a checkout outside the git dir
tasks:
  - id: t1
    title: gitops_cover — PR facts, the covers check, passed-on PRs, the record, the checkout root
    files: [scripts/cplat/gitops_cover.py, tests/cplat/test_gitops_cover_unit.py]
    covers: [AC-279.1, AC-279.2, AC-279.4, AC-279.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: The system ship passes PRs on with --gitops-pr on repo start and repo resume
    files: [scripts/cplat/appship.py, scripts/cplat/appship_sched.py, tests/cplat/test_appship_gitops_prs_unit.py]
    covers: [AC-279.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t6
    title: The gitops reference names the covered case, the slot wording, changelog and versions
    files: [plugins/component/references/ship-gitops.md, scripts/cplat/dispatch_build_claim.py, docs/changelog.d/279-a-ship-accepts-an-existing-pull-request.added.md, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json]
    covers: [AC-279.4, AC-279.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: ship gitops use, prepare's covered case, the new checkout root, gitops pr validates and commits
    files: [scripts/cplat/ship.py, tests/cplat/test_ship_gitops_use_unit.py]
    covers: [AC-279.1, AC-279.2, AC-279.4, AC-279.6, AC-279.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: cplat headless lets a component ship session edit its gitops checkout
    files: [scripts/cplat/headless.py, tests/cplat/test_headless_gitops_dir_unit.py]
    covers: [AC-279.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: merge_gitops merges a recorded PR in plan order and leaves a joint run's dev PR alone
    files: [scripts/cplat/ship.py, scripts/cplat/appship_merge.py, tests/cplat/test_merge_gitops_recorded_unit.py]
    covers: [AC-279.3, AC-279.5, AC-279.7]
    parallel_safe: false
    depends_on: [t2]
    done: true
---

# Plan — 279 A ship accepts an existing pull request for a gitops task

Levels: t1, t5 and t6 run in parallel. t2 and t4 follow, because both use t1's module. t3 comes last, because it shares `ship.py` with t2. The contract (outputs, errors, state keys, headless flags) is in [design.md](design.md) and is binding.

## t1 — gitops_cover — PR facts, the covers check, passed-on PRs, the record, the checkout root

**Files:** scripts/cplat/gitops_cover.py, tests/cplat/test_gitops_cover_unit.py
**Covers:** AC-279.1, AC-279.2, AC-279.4, AC-279.5
**Goal:** one module answers whether a PR covers a gitops task, which PRs a system ship passed on, how a recorded PR is written into the ship state, and where the gitops checkout lives. `ship.py`, `headless.py` and the tests build on it.

**Implementation notes:**
- Module docstring names spec 279 and the functions. Lazy `import ship` inside the functions that call GitHub, so it uses `ship.gh` and the existing fakes serve. Lazy `import appship_state` too, which imports `ship`.
- `PR_URL` regex and `parse(url) -> (host, slug, number)`. A bad URL raises `PlatformError` with the design's text.
- `@dataclass(frozen=True) PrFacts(url, host, slug, number, state, is_draft, base, default_branch, files)`. `facts(url, cwd) -> PrFacts` makes the three `gh` calls of the design. The file list is read with `--paginate` (note 2), and `--hostname` is passed for a host that is not `github.com`.
- `reasons(task, pr) -> list[str]`: exactly the order and texts of the design, with the folder rule of A1.
- `system_prs(pst) -> list[str]` (`joint_pr`, then the `pr` of `shape: system` repos). `passed_on(repo, st) -> list[tuple[url, opened_by]]` reads `appship_state.load_state(Path(st["product"]["dir"]))`. It returns `[]` without a link or a readable state. The repo id is `ship.service_name(repo)`.
- `record(st, task, pr, opened_by) -> dict` writes `st["gitops"][task["id"]]` with the keys of the design's State. It sets `with_system` when `st["product"].get("joint")` and the URL is in `system_prs`, and `merged: True` for a merged PR. It drops a `branch` key. The caller saves the state.
- `opened_by(st, url)`: `system-ship` when the URL is in `system_prs` of the linked system state, else `person`.
- `gitops_root(repo) -> Path`, exactly as the design gives it. It does not create the folder.
- Unit tests with a fake `ship.gh`: each reason, a renamed and a removed file, a folder entry, a second page of files, a GHE host, `passed_on` order and duplicates, `with_system`.

**Done when:** the unit tests pass, `devbox run test-fast` and `devbox run quality` are green.

## t5 — The system ship passes PRs on with --gitops-pr on repo start and repo resume

**Files:** scripts/cplat/appship.py, scripts/cplat/appship_sched.py, tests/cplat/test_appship_gitops_prs_unit.py
**Covers:** AC-279.4
**Goal:** a person or coordinator can hand a component ship the system repo PRs that hold its gitops change. The list survives every restart of the repo's session.

**Implementation notes:**
- `appship.py`: `--gitops-pr URL` (`action="append"`, default `[]`) on the `repo start` and `repo resume` parsers. Name both in the module docstring's usage lines.
- `appship_sched.pass_on(gitops_dir, repo_id, urls) -> list[str]`: it checks each URL with the PR URL form (inline regex, the same text as `gitops_cover.parse`, so that this task does not wait for t1). It appends new ones to `repos[<id>].gitops_prs` through `state.update` and returns the new ones.
- `start_repo(..., gitops_prs=())` and `resume_repo(..., gitops_prs=())` call `pass_on` before `launch`, and refuse a bad URL before anything starts. `check_session` and `launch` stay unchanged: the component ship reads the state (design, Decisions).
- `main` prints `<id>: gitops PR passed on: <url>` per new URL.
- The entry PR needs nothing here: `entry_pr` already writes `repos[<entry>].pr`, and `_entry_green` writes `joint_pr`.
- Unit tests: append without duplicates, refusal of a bad URL with no state change, kept after `resume_repo`.

**Done when:** the AC-279.4 acceptance tests for `repo start`/`repo resume` pass (they need t2 for the component side), plus `devbox run test-fast`.

## t6 — The gitops reference names the covered case, the slot wording, changelog and versions

**Files:** plugins/component/references/ship-gitops.md, scripts/cplat/dispatch_build_claim.py, docs/changelog.d/279-a-ship-accepts-an-existing-pull-request.added.md, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json
**Covers:** AC-279.4, AC-279.6
**Goal:** the session that ships a gitops task knows the covered case and only edits. The remote slot's escalation says what is true. The release notes and versions record the change.

**Implementation notes:**
- `ship-gitops.md`: `prepare` either says that the task is covered by a PR (nothing to do for that task) or prints a checkout. In the checkout the session only edits files, because `cplat component ship gitops pr` validates, commits and pushes. Name `cplat component ship gitops use <task> <pr-url>` for a PR the user or the system ship names. Keep `ship gitops prepare` and `ship gitops pr` (pinned by `test_lean_prompts.py`). The file must not grow: drop the "`devbox run validate` in that checkout" and "commit" steps. Each new instruction needs its reason clause (`docs/rules/README.md`), and `cplat platform rules check --only plugins/component/references/ship-gitops.md` must pass.
- `dispatch_build_claim.py`: only the reason text changes, to the design's wording. The rule stays (design, note 3).
- Changelog fragment (`added`, format in `docs/changelog.d/README.md`): `gitops use`, the covered case of `prepare`, `--gitops-pr`, `gitops pr` validating and committing, and the moved checkout folder.
- `component` 1.37.1 → 1.38.0 in its `plugin.json` and in `marketplace.json`.

**Done when:** `cplat platform rules check`, `devbox run validate`, `python3 scripts/check-plugin-deps.py` and `devbox run test-fast` pass.

## t2 — ship gitops use, prepare's covered case, the new checkout root, gitops pr validates and commits

**Files:** scripts/cplat/ship.py, tests/cplat/test_ship_gitops_use_unit.py
**Covers:** AC-279.1, AC-279.2, AC-279.4, AC-279.6, AC-279.7
**Goal:** a covering PR can be recorded by hand or is found among the passed-on ones. An uncovered task gets its own branch, as before, in a checkout an unattended session may edit, and `cplat` commits it.

**Implementation notes:**
- `gitops_checkout(repo, slug)` returns `gitops_cover.gitops_root(repo) / slug.replace("/", "__")`.
- `gitops_use(repo, task_id, url) -> dict`: `_gitops_task`, then the refusal when the ship already has its own PR, `facts`, `reasons` (raise with the design's message), `record`, `save_state`. Same URL is idempotent. A different, unmerged recorded URL is replaced.
- `gitops_prepare` returns either `("covered", info)` or `("checkout", dir, notes)`, or use an equivalent shape the CLI can print. In order: a recorded PR; then the passed-on PRs (only with `st["product"]` and no own PR), the first covering one recorded, a `note:` line for each other; then the old path. When the local branch is missing and `origin/<branch>` exists, the branch is created from it (a run started before this change).
- `gitops_pr`: a recorded PR is refused. With uncommitted changes, `devbox run validate` runs (timeout 900). Red: raise with the last 5 lines and touch nothing. Green: `git add -A` and `git *core.git_identity(d) commit -q -s -m <title>`. Then the existing "no commit" check and push/PR path, unchanged.
- CLI: `gitops use <task> <url>` parser and dispatch. The outputs of `use`, `prepare` and `pr` are exactly the design's lines. Update the module docstring usage, the hint at line ~197, and the `open_pr` "without a PR" hint, which also names `gitops use`.
- Do not touch `merge_gitops`, which is t3's.
- Unit tests: idempotent `use`, replacement, a validation failure leaves `git status` and the log unchanged, the commit carries `Signed-off-by`.

**Done when:** the acceptance tests of AC-279.1, AC-279.2, AC-279.4 (component side), AC-279.6 (the `gitops pr` part) and AC-279.7 (prepare, `gitops pr`, `ship pr`) pass, together with `tests/cplat/test_ship_checks.py`, `tests/cplat/test_service_ref.py` and `devbox run test-fast`.

## t4 — cplat headless lets a component ship session edit its gitops checkout

**Files:** scripts/cplat/headless.py, tests/cplat/test_headless_gitops_dir_unit.py
**Covers:** AC-279.6
**Goal:** an unattended `/component:ship` session may edit files in the gitops checkout the run made, and nowhere else outside its clone (A8).

**Implementation notes:**
- In `main`, for `command == "/component:ship"`: `root = gitops_cover.gitops_root(repo)` and `root.mkdir(parents=True, exist_ok=True)`. Pass `[str(root)]` as `add_dirs` to `claude_cmd` (also in `make_cmd` of unit mode) and to `RunContext(add_dirs=…)`. Add `Edit(/<root>/**)` and `Write(/<root>/**)` to `rules["allow"]` (the copy that goes to `--settings`). Keep `/system:ship` as it is.
- `--dry-run` prints the new flags like the others, so the test can read them from the command line.
- Unit test: the `--dry-run` command of `/component:ship` holds `--add-dir <root>` and the two rules. `/component:build` holds neither.

**Done when:** the AC-279.6 acceptance test for the session's permissions passes, plus `tests/cplat/test_156_system_benchmark.py` and `devbox run test-fast`.

## t3 — merge_gitops merges a recorded PR in plan order and leaves a joint run's dev PR alone

**Files:** scripts/cplat/ship.py, scripts/cplat/appship_merge.py, tests/cplat/test_merge_gitops_recorded_unit.py
**Covers:** AC-279.3, AC-279.5, AC-279.7
**Goal:** a recorded PR is waited for and merged like the ship's own PR, but never changed. A joint run's dev PR is left to `cplat system ship land`.

**Implementation notes:**
- `merge_gitops`, per task, before the existing view: `with_system`, then the same URL already merged by an earlier task (A9), with the design's lines.
- A draft recorded PR: `opened_by == "system-ship"` → `gh pr ready`. `person` → return `False` with the design's line. Nothing is merged and nothing is escalated here, because the session handles it like a red gitops PR.
- Merge a recorded PR with `["gh", "pr", "merge", pr, "--squash"]`, or with `appship_merge.merge(gitops_dir, pr, me, cwd=repo, delete_branch=False)` in a system ship. Own PRs keep `--delete-branch`.
- `appship_merge.merge(..., *, cwd, delete_branch: bool = True)`: leave out `--delete-branch` when false.
- `appship_joint.component_deploy` and `deploy` need no change: both call `merge_gitops`. `last_gitops_merge` already takes PRs that are merged and recorded.
- Unit tests: no `pr edit`, no push and no `--delete-branch` for a recorded PR. A person's draft stops the merge. The system ship's draft is readied. A `with_system` PR gets no `gh pr merge` while the component PR still merges (land path). One PR across two tasks is merged once.

**Done when:** the acceptance tests of AC-279.3, AC-279.5 and AC-279.7 (merging) pass, together with `tests/cplat/test_ship_checks.py`, `tests/cplat/test_158_wiring.py` and `devbox run test-fast`.
