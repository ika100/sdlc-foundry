# Design — 245 A roadmap of Now, Next and Later groups specs under goals and orders the work

## Decisions

- One new module `scripts/cplat/roadmap.py` holds the parser, the spec-field and file checks, the git reads (default branch, tags), the view document and its text. `spec.py`, the dispatcher modules and `nextstate.py` import it and never parse the file themselves, so the check, the view, the dispatcher and `cplat next` cannot disagree about what an item is.
- The file is hand-written and owned by the person. Specs point to its items and nothing generates it, because a roadmap someone else rewrites stops being the person's plan. This outlives the feature, so it gets an ADR: `cplat adr add roadmap-is-a-hand-written-file --decision "A repo's goals live in a hand-written docs/roadmap.md (Now, Next, Later, Done); specs name an item in their roadmap field; nothing generates or rewrites the file"`.
- The guide page is `docs/planning-with-a-roadmap.md`, not `docs/roadmap.md` and not `docs/ROADMAP.md`. In the platform repo `docs/roadmap.md` is the platform's own roadmap file (AC-245.1 reads exactly that path), and on macOS `ROADMAP.md` and `roadmap.md` are the same file.
- **Departs from note "Dispatcher" in one point:** `dispatch_policy.DEFAULTS["priority"]` keeps `[label:p0, label:bug, label:p1, spec-order, oldest]`. A new constant `ROADMAP_PRIORITY = [label:p0, label:bug, roadmap, label:p1, spec-order, oldest]` is the default only when the repo's default branch has a `docs/roadmap.md`. Without one, `cplat dispatch plan` and `--json` print the same `priority` value as before (AC-245.9, "no roadmap text"), and the AC-196.9 tests stay valid without edits. With a roadmap, the default is the list of AC-245.7.
- `roadmap` is a fixed rule name (`FIXED_PRIORITY` gets it), so a policy file may place it anywhere in its own list.
- The `next:` line of the view and the roadmap tag in `cplat next` come from one function, `roadmap.pick_next(ship_items, doc, specs)`, applied to the output of `nextstate.system_items(...)`, which is today's `_system_items` made public. The view passes no `taken` set: it reads no GitHub and no run store (AC-245.5). So in rare cases the view names a spec that `cplat next` already shows as running or waiting in another group. In that case `cplat next` tags nothing, and its own ship group never names a different spec.
- Candidates for `next:` are the specs `system_items` yields: approved, or building with a stopped system ship (a resume). Each must name a Now item. Ordering is priority `P0` < `P1` < `P2` < missing, then spec number.
- "Default branch" means the local ref `origin/<name>`, where `<name>` comes from `refs/remotes/origin/HEAD`, else `main`. If no such ref exists, the local branch `<name>` is used. If neither exists, nothing counts as merged. The dispatcher keeps reading `origin/main`, as its whole snapshot does.
- The spec-field check runs only for a spec whose folder is an absolute path (a real repo). The dispatcher rebuilds draft specs from its snapshot with a relative folder for its self-approval trial (`dispatch_ready._approval`). There, the field check is skipped rather than resolved against the process's working directory, which may be another repo. `cplat spec check` in CI still catches a wrong value.
- `cplat roadmap` with errors in the file prints only the `ERROR:` lines, also with `--json` (exit 1, no document), as AC-245.1 says "no view".
- The slash commands `/component:spec` and `/system:spec` are not changed (A3, A14). The field is written by `cplat spec new --roadmap` or by hand, and passing the flag through the prompts would grow them past the baseline.
- `docs/backlog.md` and `cplat spec index` are not touched (A15).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/roadmap.py` | `parse(text)`, `load(root)`, `file_errors(root)`, `field_errors(meta, root)`, `default_ref(root)`, `default_text(root)`, `view(root)`, `pick_next(...)`, `render(doc)`, `main(argv)` | new |
| `scripts/cplat/cplat.py` | `"roadmap": "roadmap"` in `PLUMBING`, one usage line in the docstring | changed |
| `scripts/cplat/nextstate.py` | `_system_items` becomes public `system_items(repo_dir, slug, local, taken=frozenset(), titles=None)` (t1); roadmap tag and group order (t4) | changed |
| `scripts/cplat/spec.py` | `check()` adds `roadmap.field_errors`; `check` command adds `roadmap.file_errors` under `docs/roadmap.md`; `new --roadmap` | changed |
| `scripts/cplat/dispatch_policy.py` | rule `roadmap`, `ROADMAP_PRIORITY`, repo-aware default, note text | changed |
| `scripts/cplat/dispatch_backlog.py` | `Snapshot.roadmap` (text at `origin/main`), `roadmap` in the spec record, `Candidate.roadmap` | changed |
| `scripts/cplat/dispatch_ready.py` | `_sort` rule `roadmap` | changed |
| `scripts/cplat/dispatch_cycle.py` | `roadmap` in candidate, queue and held rows; passes the snapshot's roadmap to `plan_doc` | changed |
| `scripts/cplat/dispatch_view.py` | roadmap tags in plan/status text; `roadmap` block and note in `plan_doc` / `render_plan` | changed |
| `scripts/cplat/nextscreen.py`, `scripts/cplat/nextcmd.py` | the tag on the ship line and in `--json` | changed |
| `docs/planning-with-a-roadmap.md` | the guide (AC-245.8) | new |

## Contract

### The file (AC-245.1)

Path: `docs/roadmap.md` at the repo root. It is read line by line:

- Heading: a line matching `^## +(.+?)\s*$`. If the text, compared case-insensitively, is `Now`, `Next`, `Later` or `Done`, a section starts. Any other `## ` or `# ` heading ends the current section, and everything after it is ignored until the next section heading.
- Item line, inside a section: `^- \*\*(?P<id>[^*]+)\*\*:\s+(?P<goal>\S.*)$`.
- Continuation: a line that starts with whitespace and directly follows an item line, its `Open:` line or another continuation.
  - If it starts with `Open:` after stripping, the rest (stripped) is the open question.
  - Otherwise it is appended to the goal (or to the open question once one has started), joined by one space. This covers a goal an editor wrapped onto indented lines.
- A blank line ends the continuation.
- Ignored: text outside the four sections, paragraphs and indented lines that follow no item, and HTML comments.

Errors, in file order, as `<problem>` strings:

| Case | `<problem>` |
|---|---|
| id not `^[a-z][a-z0-9-]*$` | `item id '<id>' is not kebab-case (lowercase letters, digits and hyphens, starting with a letter)` |
| id used twice | `item '<id>' appears twice (<Section of first>, <Section of second>)` (e.g. `(Now, Later)`; same section: `(Now, Now)`) |
| a line at column 0 starting with `- `, `* ` or `+ ` inside a section that is not an item line | `line <n>: '<line, stripped, cut at 80 chars>' under ## <Section> is not an item line (- **<item-id>**: <goal>)` |
| a section heading used twice | `heading '## <Section>' appears twice` |

An item with a bad id is not counted as an item. A duplicate keeps its first occurrence.

`parse(text) -> Roadmap`, where `Roadmap = {sections: {"Now": [Item], "Next": [...], "Later": [...], "Done": [...]}, errors: [str]}` and `Item = {id, goal, open: str|None, section, line}`. `load(root) -> Roadmap | None` returns None when the file is missing. It is cached by file text.

Printed by `cplat spec check` and `cplat roadmap` as `ERROR: docs/roadmap.md: <problem>` (exit 1).

### The spec field (AC-245.2)

The optional front-matter key is `roadmap: <item-id>`. `roadmap.field_errors(meta, root) -> list[str]` returns `[]` when the key is absent. Otherwise it returns the first case that applies:

1. The value is not a `str` matching `^[a-z][a-z0-9-]*$`: `roadmap must be one item id`
2. There is no file: `roadmap '<value>' but this repo has no docs/roadmap.md`
3. No item has that id: `roadmap '<value>' names no item of docs/roadmap.md (items: <id>, <id>, …)`. The ids are in file order over all sections, or `none` when the file has no item.

How each command reports it:

- `cplat spec check` prints `ERROR: <spec-id>: spec.md: <problem>` (exit 1).
- Superseded specs are not checked: the call sits after the early return of `check()`.
- `cplat spec new <title> --roadmap <item-id>` runs the same check first. On a problem it exits 1 with `ERROR: <problem>` and creates no folder. On success the front matter gets `roadmap: <item-id>` as its last key.
- `--roadmap` with `--from-plan` exits 2 (argparse error: `--roadmap cannot be combined with --from-plan`).
- `new_from_plan` never writes the key.

Neither `ac_hash` nor the status changes when the key changes.

### `cplat roadmap [--json] [--repo-dir DIR]` (AC-245.3 to AC-245.6)

The command is read-only: no file, no ref, no network. It reads:

- the working-tree `docs/roadmap.md` and specs;
- spec status on the default branch: one `git ls-tree` plus one `git cat-file --batch` of `<ref>:docs/specs/<id>/spec.md`, only for specs with a `roadmap` key;
- local tags matching `^v\d+\.\d+\.\d+$`, sorted by version. One `git cat-file --batch` of `<tag>:docs/specs/<id>/spec.md` per merged spec, the earliest tag whose copy has `status: done`. Tags are skipped in a `gitops-app` or `cluster-gitops` repo.

Spec state, the first that applies (superseded specs are left out):

| State | When |
|---|---|
| `released in <tag>` | done on the default branch and in a release tag (repos with releases) |
| `merged` | done on the default branch |
| `done, not merged` | working-tree status `done`, not done on the default branch |
| `draft` / `approved` / `building` | the working-tree status |

`merged` count: specs that are `merged` or `released in …`. "Released" for the done rules means `released in …`. In a `gitops-app` or `cluster-gitops` repo it means `merged`.

Item state:
- Under `## Done`: `not done` if any spec is not released, else `done`.
- Elsewhere: `done` if it has at least one spec and all are released, else `open`.

Text, with two spaces between parts and no column alignment:

```text
Now
  offline-mode: tasks can be edited without a connection  2 of 4 merged
    Open: invite by e-mail or by link
    057-task-versions  merged  Task versions  repos: api done
    060-offline-banner  approved  Offline banner
  reminders: an e-mail the morning a task is due  done, 1 of 1 merged
    all specs released: move the line to ## Done
    062-reminder-schedule  released in v1.4.0  Reminder schedule
Next
  no items
Later
  shared-boards: several users work on one board  no specs
Done
  postgres-storage: tasks survive restarts  not done: 070-pg-index; 2 of 3 merged
Specs with an unknown item
  071-dark-mode  roadmap: theming  draft  Dark mode
next: 060-offline-banner (offline-mode): /system:plan 060
```

- The four section headings are always printed, in this order. An empty section prints `  no items`.
- Item line: `  <id>: <goal>  <prefix><count>`.
  - `<prefix>` is `done, ` when the item state is `done`, `not done: <spec-id>, <spec-id>; ` when it is `not done`, else empty.
  - `<count>` is `<n> of <m> merged`, or `no specs`.
- `    Open: <q>` comes right after the item line.
- `    all specs released: move the line to ## Done` comes after it when the state is `done` and the section is not Done.
- Spec line: `    <spec-id>  <state>  <title>`. In a `gitops-app` repo, when `spec._slices` returns repos, it also gets `  repos: <repo> <status>, …` (an empty status prints `-`).
- `Specs with an unknown item` and its lines (`  <spec-id>  roadmap: <value>  <state>  <title>`) appear only when there are such specs.
- The `next:` line appears only in a `gitops-app` repo when `pick_next` finds a spec. `<n>` in the command is the spec number without leading zeros, as `nextstate` writes it.
- Exit 0 in every case without file errors.

Without the file (exit 0):

```text
no docs/roadmap.md in this repo
start one with these lines in docs/roadmap.md:
## Now
- **<item-id>**: <goal>
## Next
## Later
## Done
guide: docs/planning-with-a-roadmap.md in the sdlc-foundry repo
```

Specs that carry a `roadmap` key are then listed under `Specs with an unknown item`.

`--json` (exit 0) prints one object:

```json
{
  "file": "docs/roadmap.md",
  "sections": [
    {"name": "Now", "items": [
      {"id": "offline-mode", "goal": "tasks can be edited without a connection", "open": null,
       "state": "open", "merged": 2, "total": 4, "hint": null,
       "specs": [{"id": "057-task-versions", "title": "Task versions", "state": "merged", "version": null,
                  "repos": [{"repo": "api", "status": "done"}]}]}]},
    {"name": "Next", "items": []}, {"name": "Later", "items": []}, {"name": "Done", "items": []}
  ],
  "unknown": [{"id": "071-dark-mode", "title": "Dark mode", "state": "draft", "version": null, "repos": [],
               "roadmap": "theming"}],
  "next": {"spec": "060-offline-banner", "item": "offline-mode", "command": "/system:plan 060"}
}
```

- `file` is `null` and `sections` is `[]` without the file.
- `state` is one of the spec states above. For released specs it is `"released in v1.4.0"`, and `version` is then `"v1.4.0"`, else `null`.
- Item `state` is `open`, `done` or `not done`. Item `hint` is `"all specs released: move the line to ## Done"` or `null`.
- `next` is `null` when there is none.

`roadmap.pick_next(ship_items, doc, specs) -> dict | None`:
- `ship_items` are `nextstate.system_items` entries.
- `doc` is the parsed roadmap.
- `specs` maps id to `spec.Spec`.

It returns `{"spec", "item", "command", "id"}` (where `id` is the ship item's id) for the first ship item whose spec's `roadmap` names a Now item, ordered by priority, then spec number. Otherwise it returns None.

### Dispatcher (AC-245.7, AC-245.9)

Policy:
- `FIXED_PRIORITY = ("roadmap", "spec-order", "oldest")`. The `_priority` allowed text becomes `label:<name>, roadmap, spec-order, oldest`.
- `load(repo)`: when `priority` is defaulted and `roadmap.default_text(repo)` is not None, `values["priority"] = list(ROADMAP_PRIORITY)`. `defaulted` still names `priority`.

Snapshot:
- `Snapshot.roadmap: str | None` is the text of `origin/main:docs/roadmap.md`, read with `git cat-file -e` then `git show`. A missing file is `None` and is not listed in `unavailable`; other git failures are named `roadmap` in `unavailable`. It is kept in `to_dict` / `from_dict`.
- `_spec_record` adds `"roadmap": meta.get("roadmap")` if it is a str, else None. `_spec_candidate` carries it in `spec`.

Candidates:
- `Candidate.roadmap: dict | None = None`, set in `candidates()` for ship candidates whose `roadmap` names an item of `roadmap.parse(snap.roadmap)` in Now or Next: `{"section": "now"|"next", "item": "<id>"}`.
- Specs of Later and Done items, unknown ids and fix candidates get `None`.

Order: `_sort` rule `roadmap` partitions the items into Now, then Next, then the rest, and sorts each with the remaining rules. Pins stay first (`order()` unchanged).

Rows:
- Candidate rows (`_candidate_doc`), queue rows and held rows get `"roadmap": "now (<item-id>)"` or `"next (<item-id>)"`, only when `cand.roadmap` is set. Without it the key is absent.
- Text: the `plan` candidate line and the `status` queue and held lines append `  roadmap: now (<item-id>)` (or `next`).

`plan --json` gets a key `roadmap` only when `snap.roadmap` is not None:

```json
{"roadmap": {"file": "docs/roadmap.md", "used": true, "note": null}}
```

`used` is `"roadmap" in policy.values["priority"]`. `note` is `"docs/roadmap.md is not used: priority has no roadmap rule"` when `used` is false. The text prints `note: docs/roadmap.md is not used: priority has no roadmap rule` after the policy lines.

### `cplat next` (AC-245.6, AC-245.9)

- In a `gitops-app` repo with a working-tree roadmap, `_collect` calls `roadmap.pick_next` on its `ship` items after `_ship_items`. The chosen item gets `item["roadmap"] = "<item-id>, now"`. No other item is tagged.
- `groups()` sorts the shown group by `(0 if i.get("roadmap") else 1, since)`.
- The ship line in `nextscreen` becomes `  <what>: <reason> (roadmap: <item-id>, now)`.
- The `--json` document's `waiting` gets `"roadmap": {"<ship item id>": "<item-id>, now"}`, only when an item is tagged.

## Data

No new store. The roadmap is `docs/roadmap.md` (hand-written), and the link is the optional spec front-matter key `roadmap`.
