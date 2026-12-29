# Design — 279 A ship accepts an existing pull request for a gitops task

## Decisions

- **One new module, `scripts/cplat/gitops_cover.py`, decides whether a PR covers a task and records it.** `ship.py` stays the place that runs the ship (prepare, pr, merge) and calls it. The module reads GitHub through `ship.gh` (imported lazily, as `appship_done` does), so the existing `ship.gh` fakes serve its tests too.
- **The system ship passes PRs on through its own state, not through an environment variable.** The component ship already knows the system clone (`st["product"]["dir"]`, spec 097) and reads the system ship state when `gitops prepare` runs. That state holds the entry PR (`repos[<entry>].pr`, `joint_pr`) and the PRs given with `--gitops-pr` (`repos[<id>].gitops_prs`). A restarted session (AC-155.5, `repo resume`) reads the same state, so nothing has to be passed on again (AC-279.4).
- **The gitops checkout moves out of the clone's git dir**, to `${XDG_STATE_HOME:-~/.local/state}/sdlc-foundry/gitops/<clone name>-<key>/<owner>__<repo>`. Here `<key>` is the first 10 hex characters of the sha1 of the clone's absolute git dir, so each worktree gets its own folder. Claude Code treats writes below `.git` as protected beyond the permission rules, so an unattended session cannot edit files there whatever it is allowed (#1680). Outside `.git`, `cplat headless` gives a `/component:ship` session that folder as `--add-dir` and allows `Edit` and `Write` in it, and nowhere else outside the clone (A8). A checkout left in the old place is ignored. `prepare` clones afresh and switches to the task branch from `origin` when it was pushed before.
- **`cplat` commits in the gitops checkout, the session only edits** (A8, note 1). `gitops pr` with uncommitted changes runs `devbox run validate`, then commits with sign-off and the title as message, then pushes. This is the pattern `system ship entry apply` already uses. With a clean tree and commits ahead, `gitops pr` does what it did before (AC-279.7), and runs no validation.
- **The recorded PR keeps who opened it.** The value is `system-ship` when it is a PR the system ship opened (its entry PR or `joint_pr`), and `person` otherwise. A person and the ship usually share one `gh` login, so the PR's author cannot tell them apart. Only a `system-ship` draft is marked ready (A3).
- **A recorded PR is merged without `--delete-branch` and its title and body are never edited** (A4, A5). `appship_merge.merge` gets a `delete_branch` keyword (default `True`) for the merge slot of a system ship.
- **A PR that covers several tasks is merged at the first task in plan order.** Each later task with the same URL counts as merged (A9).
- **The remote build slot keeps escalating a ship that has gitops state** (note 3). A recorded PR still has to be merged in plan order by a ship that can reach the system repo, which a remote slot cannot do. Only the wording changes, because the ship did not open that PR: `the ship has gitops pull requests to merge (opened or recorded): ship it on the dispatcher's machine`.
- **The covered case goes into `ship-gitops.md`** (note 4). The reference gets shorter, because the session no longer validates and commits.
- No ADR: each decision extends a pattern that exists already (cplat runs git where a session may not, ADR-051 state per checkout).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/gitops_cover.py` | PR facts from GitHub (paginated file list), the covers check, the passed-on PRs, the record, the checkout root | new |
| `scripts/cplat/ship.py` | `gitops use`, `prepare` with the covered case, the new checkout root, `gitops pr` validating and committing, `merge_gitops` for recorded PRs | changed |
| `scripts/cplat/appship_merge.py` | `merge(..., delete_branch=True)` | changed |
| `scripts/cplat/appship.py`, `scripts/cplat/appship_sched.py` | `--gitops-pr` on `repo start` and `repo resume`, kept in `repos[<id>].gitops_prs` | changed |
| `scripts/cplat/headless.py` | `/component:ship`: `--add-dir <checkout root>`, `Edit`/`Write` allowed there | changed |
| `scripts/cplat/dispatch_build_claim.py` | the escalation wording | changed |
| `plugins/component/references/ship-gitops.md` | the covered case, and cplat validating and committing | changed |

## Contract

### "Covers" (AC-279.1, AC-279.2, A1)

`gitops_cover.reasons(task, pr) -> list[str]`. An empty list means the PR covers the task. The checks run in this order:

1. The PR's `<owner>/<repo>` from its URL differs from `task["repo"]` (case-insensitive). Then the list is only `it is in <pr slug>, not in the task's repo <task repo>`.
2. The base differs from the repo's default branch: `it targets <base>, not <default branch>`.
3. The state is `CLOSED`: `it was closed without merging`.
4. For each path `p` of `task["files"]` in plan order, after removing a leading `./` and a trailing `/`, when no changed path `f` satisfies `f == p` or `f.startswith(p + "/")`: `it does not change <p>`.

The changed paths are every `filename` plus every `previous_filename` (renames) of `gh api [--hostname <host>] --paginate repos/<slug>/pulls/<n>/files --jq '.[] | .filename, (.previous_filename // empty)'`. `--hostname` is passed when the host is not `github.com`. The state, draft flag and base come from `gh pr view <url> --json state,isDraft,baseRefName`. The default branch comes from `gh repo view <slug> --json defaultBranchRef --jq .defaultBranchRef.name`.

A PR URL is `https://<host>/<owner>/<repo>/pull/<n>`, with an optional trailing `/`. Any other argument exits 1: `<arg> is not a pull request URL (https://<host>/<owner>/<repo>/pull/<number>)`.

### `cplat component ship gitops use <task> <pr-url>` (AC-279.1, AC-279.2)

- Covered: exit 0. The command records the PR (see State) and prints one line: `gitops task <task> uses <url> (open)` or `… (merged)`. With `with_system` it appends `; it lands with the system ship (spec 144)`.
- Not covered: exit 1, nothing recorded. The message is `ERROR: <url> does not cover gitops task <task>: <reason>; <reason>…`, with the reasons above.
- The ship already opened its own PR for the task (`gitops[<task>].pr` set and `recorded` not true): exit 1, `ERROR: gitops task <task> already has its own PR <own url>`.
- An unknown task gives the existing `'<task>' is not a gitops task of <spec> …` error, exit 1.
- The same URL used again: exit 0, the same line. A different URL replaces an earlier recorded one while that one is not merged.

### `cplat component ship gitops prepare <task>` (AC-279.4, AC-279.7, A7)

1. A task with a recorded PR prints `gitops task <task> is covered by <url> (<open|merged>); nothing to commit` and exits 0. No checkout is made.
2. Otherwise, in a ship linked to a system ship (`st["product"]`) whose task has no PR of its own yet, each passed-on PR (`gitops_cover.passed_on`, in its order) is checked. The first one that covers the task is recorded as `use` does, and the command prints the line of step 1 and exits 0. No branch is created and nothing is cloned.
3. For each passed-on PR that does not cover the task, one line is printed: `note: <url> does not cover gitops task <task>: <reasons>; the task gets its own branch`. Then the command goes on as before.
4. As before: the checkout lies under the new root. The command prints `gitops checkout for <task>: <dir>`, then `edit the task's files there; then cplat component ship gitops pr <task> --title <title> --body-file <file> validates, commits and opens the draft PR`. The branch is `spec/<spec_id>-<task>`. When the local branch is missing and `origin/<branch>` exists, it is created from there.

`passed_on(repo, st) -> list[tuple[str, str]]` returns `(url, opened_by)` pairs, without duplicates, in this order: `joint_pr`, then `pr` of each system state repo with `shape: system`, all `system-ship`; then `repos[<service_name(repo)>].gitops_prs`, as `person`. It returns `[]` without a product link or a readable system state.

### `cplat component ship gitops pr <task> --title T --body-file F` (AC-279.6, AC-279.7)

- A task with a recorded PR: exit 1, `ERROR: gitops task <task> is covered by <url>: nothing to push`.
- Uncommitted changes in the checkout (`git status --porcelain` not empty): `devbox run validate` runs in the checkout (timeout 900 s). When it is red, the command exits 1 with `` ERROR: `devbox run validate` is red in <dir>: <last 5 lines joined by " / "> ``, and nothing is staged, committed or pushed. When it is green, `git add -A` and `git <identity> commit -q -s -m <title>` (the title after `caller_title`) run, and the command goes on below.
- No commit ahead of `origin/main` and no change: the existing error `<dir> has no commit on <branch>` (exit 1).
- Then, as before: push, open or reuse the draft PR with the `Service-ref` line, and print `gitops PR (<order>): <url>`.

### `cplat system ship repo start <id> [--gitops-pr URL]…` and `repo resume <id> --answer T [--gitops-pr URL]…` (AC-279.4)

Each URL is checked against the PR URL form (otherwise exit 1, the message above). The command appends the URL to `repos[<id>].gitops_prs` in the system ship state, without duplicates, before the session starts. It prints one more line per new URL: `<id>: gitops PR passed on: <url>`. The list stays in the state across `check_session` restarts and resumes. Coverage is checked later by the component ship, not here.

### Merging (AC-279.3, AC-279.5, AC-279.7, A2, A4, A5, A9)

In `merge_gitops(repo, st, order, …)` (signature unchanged), the following applies to each task of the order, in plan order:

- `with_system` true: print `gitops task <id> (<order>): <url> lands with the system ship (spec 144)`. The PR is neither waited for nor merged, and `merged` stays unset. The ship goes on with its own PR.
- An earlier task of this run already merged the same URL: set `merged`, print `gitops task <id> (<order>): <url> merged with <earlier id>`.
- `merged` already set (an already merged PR at recording time): skip, as today.
- A recorded PR that is a draft: with `opened_by: system-ship` → `gh pr ready`, as for the ship's own PR. With `person` → return `(False, lines + ["gitops PR <url> (<id>) is a draft: ask its author to mark it ready for review, then run the ship again; nothing more was merged"])`.
- Checks, red report, closed-without-merge error and the merge slot of a system ship work as for the ship's own PR. A recorded PR is merged with `gh pr merge <url> --squash` (no `--delete-branch`), or `appship_merge.merge(..., delete_branch=False)`. No `gh pr edit` call and no push are made for a recorded PR.
- The ship's own PRs are handled as before.

### State (`<git dir>/cplat-ship.json`, `gitops.<task>`)

The recorded case:

```json
{"repo": "acme/shop-gitops", "order": "before-merge", "pr": "https://github.com/acme/shop-gitops/pull/12",
 "recorded": true, "opened_by": "system-ship" | "person", "with_system": false, "merged": true /* only when merged at recording */}
```

`with_system` is true when the ship's `product.joint` is set and the URL is the system ship's `joint_pr` or the `pr` of one of its `shape: system` repos. A recorded entry has no `branch`. The ship's own entries are unchanged (`repo`, `order`, `branch`, `pr`, `merged`).

The system ship state gets `repos.<id>.gitops_prs: [url, …]`.

### Headless (AC-279.6)

For the prompt command `/component:ship`, `cplat headless` creates `gitops_cover.gitops_root(repo)`. It passes the folder as `--add-dir <root>` (also in `RunContext.add_dirs`) and adds `Edit(/<root>/**)` and `Write(/<root>/**)` to the `--settings` allow rules. `<root>` is absolute, so each rule starts with `//`, as the plugin `Read` rules already do. Other commands are unchanged.

`gitops_cover.gitops_root(repo: Path) -> Path` returns `Path(os.environ.get("XDG_STATE_HOME") or ~/.local/state) / "sdlc-foundry" / "gitops" / f"{repo.resolve().name}-{sha1(str(core.git_dir(repo)))[:10]}"`. `ship.gitops_checkout(repo, slug)` returns `gitops_root(repo) / slug.replace("/", "__")`.
