---
spec_id: 245-a-roadmap-of-now-next-and-later-groups
shape: platform
spec_hash: a6447dfd60d2
summary: A hand-written docs/roadmap.md (Now, Next, Later, Done) that specs name through a roadmap field; cplat roadmap shows each item's specs and how far they are, cplat spec check validates file and field, the dispatcher orders Now and Next specs after p0 and bug items, cplat next tags the next system spec; a guide page
tasks:
  - id: t1
    title: roadmap module, the cplat roadmap view and nextstate.system_items
    files: [scripts/cplat/roadmap.py, scripts/cplat/cplat.py, scripts/cplat/nextstate.py, tests/cplat/test_roadmap_parse.py]
    covers: [AC-245.1, AC-245.3, AC-245.4, AC-245.5, AC-245.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: spec check and spec new --roadmap
    files: [scripts/cplat/spec.py]
    covers: [AC-245.1, AC-245.2, AC-245.9]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: Dispatcher orders Now and Next specs after p0 and bug items
    files: [scripts/cplat/dispatch_policy.py, scripts/cplat/dispatch_backlog.py, scripts/cplat/dispatch_ready.py, scripts/cplat/dispatch_cycle.py, scripts/cplat/dispatch_view.py]
    covers: [AC-245.7, AC-245.9]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: cplat next tags and lists the next system spec of a Now item first
    files: [scripts/cplat/nextstate.py, scripts/cplat/nextscreen.py, scripts/cplat/nextcmd.py]
    covers: [AC-245.6, AC-245.9]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: Roadmap guide, dispatcher docs, spec-format field, versions and changelog
    files: [docs/planning-with-a-roadmap.md, docs/dispatch.md, site/scripts/sync-docs.mjs, plugins/svc/skills/spec-format/references/spec.md, plugins/svc/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/changelog.d/245-roadmap.added.md]
    covers: [AC-245.8]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
---

# Plan — 245 A roadmap of Now, Next and Later groups specs under goals and orders the work

Levels:
- t1
- t2, t3, t4 run in parallel (their files do not overlap)
- t5

`design.md`, section Contract, is binding for every output line, error text and JSON key. Each task implements the parts it touches. The ADR `roadmap-is-a-hand-written-file` is created by the orchestrator with `cplat adr add` (see design.md, Decisions) and is not part of a task.

## t1 — roadmap module, the cplat roadmap view and nextstate.system_items

**Files:** scripts/cplat/roadmap.py, scripts/cplat/cplat.py, scripts/cplat/nextstate.py, tests/cplat/test_roadmap_parse.py
**Covers:** AC-245.1, AC-245.3, AC-245.4, AC-245.5, AC-245.6
**Goal:** a new module holds what the check, the view, the dispatcher and `cplat next` share:
- the pure parser of `docs/roadmap.md` with the four error texts;
- the field check and the file check of AC-245.2 (wired into `spec.py` by t2);
- the default-branch and tag reads;
- the view document, its text and `--json`;
- `pick_next`.

`cplat roadmap` behaves as the design's contract: sections, item counts, spec states, `done` / `not done` marks and the hint, unknown specs, the missing-file message, the `repos:` part and the `next:` line in a gitops repo. It writes nothing and needs no network.

**Implementation notes:**
- `roadmap.py`: `FILE = "docs/roadmap.md"`, `GUIDE = "docs/planning-with-a-roadmap.md"`, `SECTIONS = ("Now", "Next", "Later", "Done")`, `ITEM_ID = re.compile(r"^[a-z][a-z0-9-]*$")`.
- Imports: at module level only the standard library, `yaml`, `core` and `spec`. Import `nextstate` and `dispatch_state` inside `view()`, because `nextstate` (t4), `dispatch_policy` and `dispatch_backlog` (t3) import `roadmap`, and a top-level import back would be circular.
- `parse(text) -> Roadmap` is pure. It handles continuation lines (a wrapped goal, `Open:`) and the four errors in file order. `load(root)` is cached by file text through `functools.lru_cache` on a text-keyed helper.
- `field_errors(meta, root) -> list[str]` returns the bare problem texts (no `spec.md:` prefix) in the order of the contract. `file_errors(root) -> list[str]` is `[]` without a file.
- `default_ref(root)`: `origin/<origin HEAD or main>`, else the local branch, else None. Use `subprocess.run(..., check=False)` and never raise. `default_text(root)` is the file at that ref, or None.
- Spec status on the default branch: one `git ls-tree -r <ref> -- docs/specs` and one `git cat-file --batch` for the specs that carry the field. Tags: `git tag --list 'v*'`, filtered by `^v\d+\.\d+\.\d+$` and sorted by version tuple. One `git cat-file --batch` of `<tag>:docs/specs/<id>/spec.md` for all pairs, parsed in input order (`<name> missing` lines). The earliest tag with `status: done` wins. Skip tags when `spec.repo_shape(root)` is `gitops-app` or `cluster-gitops` (the values of `nextstate.NOT_RELEASED_HERE`).
- `view(root) -> dict` is the JSON document. In a `gitops-app` repo it uses `spec._slices(root, s)` for `repos`, and for `next` it calls `pick_next(nextstate.system_items(root, dispatch_state.slug_of(root), local), doc, local)`.
- `render(doc) -> str` gives the text exactly as in the contract: two-space separators, `no items`, `no specs`, the prefixes.
- `main(argv)`: `--json`, `--repo-dir` (default `.`). On file errors it prints `ERROR: docs/roadmap.md: <problem>` lines to stdout, exits 1 and prints no view, also with `--json`.
- `cplat.py`: `"roadmap": "roadmap"` in `PLUMBING`, and the usage line `cplat roadmap [--json] [--repo-dir DIR]   the repo's goals (docs/roadmap.md) and how far their specs are` in the plumbing block of the docstring.
- `nextstate.py`: rename `_system_items` to `system_items(repo_dir, slug, local, taken=frozenset(), titles=None)`. Move the local `number()` helper of `_ship_items` to a module-level `_spec_no(text)`, and update the one caller. The behaviour of `cplat next` is unchanged; t4 adds the roadmap tag.
- `tests/cplat/test_roadmap_parse.py`: unit tests of `parse` edge cases (wrapped goal, `Open:` continuation, other headings ignored, case of headings, bullets outside sections, cut of a long bad line).

**Done when:** the acceptance tests of AC-245.1 (the `cplat roadmap` path), AC-245.3, AC-245.4, AC-245.5 and the view part of AC-245.6 pass, along with the existing `cplat next` tests (`cplat quiet test-fast -- tests/cplat -k "next or nextstate"`) and `test_roadmap_parse.py`.

## t2 — spec check and spec new --roadmap

**Files:** scripts/cplat/spec.py
**Covers:** AC-245.1, AC-245.2, AC-245.9
**Goal:**
- `cplat spec check` reports the file's errors under `docs/roadmap.md`, and each spec's wrong `roadmap` value under the spec.
- `cplat spec new --roadmap <item-id>` writes the field, or refuses with the same text and creates nothing.
- `--roadmap` with `--from-plan` exits 2.
- A repo without a roadmap and without the field sees no change.

**Implementation notes:**
- `check()`: after the `superseded` early return, `if spec.dir.is_absolute(): errs += [f"spec.md: {e}" for e in roadmap.field_errors(meta, spec.dir.parents[2])]`. A relative folder (the dispatcher's snapshot rebuild) is skipped, per design.md, Decisions. Import `roadmap` inside the function, as `check()` already does for `spec_ux`.
- `main` `check`: after the `specnumbers` block, `if errs := roadmap.file_errors(root): results[roadmap.FILE] = errs`. This runs with and without ids, as the ADR clashes do.
- `new` parser: `p.add_argument("--roadmap", metavar="ITEM_ID")`. With `ns.from_plan`: `ap.error("--roadmap cannot be combined with --from-plan")`, next to the `--explored` guard.
- `new` route: before any folder is made, `roadmap.field_errors({"roadmap": ns.roadmap}, root)`; on a problem raise `PlatformError(problem)` (exit 1 via `cplat.py`). Pass `roadmap=` to `new()`, which sets `meta["roadmap"]` as the last key.
- Do not touch `ac_hash`, `index_table` or `new_from_plan`.

**Done when:** the acceptance tests of AC-245.2, the `cplat spec check` part of AC-245.1 and the `spec check` / `spec index` part of AC-245.9 pass, along with the existing spec tests (`cplat quiet test-fast -- tests/cplat -k "spec and (check or new)"`).

## t3 — Dispatcher orders Now and Next specs after p0 and bug items

**Files:** scripts/cplat/dispatch_policy.py, scripts/cplat/dispatch_backlog.py, scripts/cplat/dispatch_ready.py, scripts/cplat/dispatch_cycle.py, scripts/cplat/dispatch_view.py
**Covers:** AC-245.7, AC-245.9
**Goal:** with a roadmap on `origin/main` and the default policy, the dispatcher orders ready candidates in this sequence:
1. pins;
2. `label:p0`;
3. `label:bug`;
4. Now specs;
5. Next specs;
6. the rest.

Inside each group, `label:p1`, `spec-order` and `oldest` decide. `plan` and `status` (text and `--json`) tag Now and Next spec candidates. A policy with its own list uses the `roadmap` rule where it names it, and otherwise prints the note. Without a roadmap, every output stays byte-for-byte as before.

**Implementation notes:**
- `dispatch_policy.py`:
  - `FIXED_PRIORITY = ("roadmap", "spec-order", "oldest")` and `ROADMAP_PRIORITY = ["label:p0", "label:bug", "roadmap", "label:p1", "spec-order", "oldest"]`. `DEFAULTS["priority"]` stays unchanged.
  - The `_priority` allowed text becomes `label:<name>, roadmap, spec-order, oldest`.
  - In `load`, when `priority` is defaulted and `roadmap.default_text(repo)` is not None, use `ROADMAP_PRIORITY`. Wrap the call so a git failure counts as no roadmap; `serialize` must never raise.
  - Add `ROADMAP_NOTE = "docs/roadmap.md is not used: priority has no roadmap rule"`.
- `dispatch_backlog.py`:
  - `Snapshot.roadmap: str | None = None`, added to `from_dict` keys. In `snapshot()`, `snap.roadmap = read("roadmap", lambda: _read_roadmap(repo), old.roadmap)`, where `_read_roadmap` returns None for a missing file (`git cat-file -e origin/main:docs/roadmap.md` fails) and the text otherwise.
  - `_spec_record` gets `roadmap`, `_spec_candidate` carries it, and `Candidate.roadmap: dict | None = None` is set in `candidates()` from `roadmap.parse(snap.roadmap)` for Now and Next items only.
- `dispatch_ready._sort`: rule `roadmap` gives `_sort(now, rest) + _sort(next, rest) + _sort(others, rest)`, with sections from `_cand(x).roadmap`. `judge` and `order` stay pure.
- `dispatch_cycle.py`: `_candidate_doc`, `out.queue` and `out.held` add `"roadmap": f"{section} ({item})"` only when `cand.roadmap` is set. `evaluate` passes `roadmap_text=snap.roadmap` to `plan_doc`.
- `dispatch_view.py`:
  - `plan_doc(..., roadmap_text=None)` adds the `roadmap` block of the contract only when the text is not None.
  - `render_plan` prints `note: <ROADMAP_NOTE>` after the policy lines when `note` is set, and appends `  roadmap: <value>` to candidate lines that carry it.
  - `render_status` appends the same to queue and held lines.
- Keep the existing dispatcher tests green unchanged: `tests/cplat/test_196_dispatch_order.py` and `tests/cplat/test_167_policy_plan.py` see no roadmap.

**Done when:** the acceptance tests of AC-245.7 and the dispatcher part of AC-245.9 pass, along with the existing dispatcher tests (`cplat quiet test-fast -- tests/cplat -k dispatch`).

## t4 — cplat next tags and lists the next system spec of a Now item first

**Files:** scripts/cplat/nextstate.py, scripts/cplat/nextscreen.py, scripts/cplat/nextcmd.py
**Covers:** AC-245.6, AC-245.9
**Goal:** in a gitops repo with a roadmap, `cplat next` lists the `ship` item of the spec that `cplat roadmap` names in its `next:` line first in its group. The item's line shows `(roadmap: <item-id>, now)`, and the `--json` document names it. Without a roadmap, the screen and `--json` are unchanged.

**Implementation notes:**
- `nextstate._collect`, after `_ship_items` and only when `shape == "gitops-app"` and `roadmap.load(repo_dir)` is not None (import `roadmap` inside the function, see t1): `pick = roadmap.pick_next([i for i in items if i["kind"] == "ship"], doc, local)`. Then tag the item whose `id == pick["id"]` with `item["roadmap"] = f"{pick['item']}, now"`. Any exception leaves the items untagged (a broken roadmap never breaks `cplat next`).
- `nextstate.groups`: sort the shown group by `(0 if i.get("roadmap") else 1, i.get("since") or "")`. The docstring says so.
- `nextscreen._group_lines`, group `ship`: append ` (roadmap: <value>)` to the item line when it carries `roadmap`.
- `nextcmd._print`: `doc["waiting"]["roadmap"] = {i["id"]: i["roadmap"] for i in shown if i.get("roadmap")}`, set only when non-empty, so the key is absent without a tag.
- Do not change `system_items` (t1) or the ship question texts.

**Done when:** the `cplat next` part of AC-245.6 and AC-245.9 passes, along with the existing next tests (`cplat quiet test-fast -- tests/cplat -k "next or nextscreen or nextquestions"`).

## t5 — Roadmap guide, dispatcher docs, spec-format field, versions and changelog

**Files:** docs/planning-with-a-roadmap.md, docs/dispatch.md, site/scripts/sync-docs.mjs, plugins/svc/skills/spec-format/references/spec.md, plugins/svc/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/changelog.d/245-roadmap.added.md
**Covers:** AC-245.8
**Goal:**
- One guide page, linked from `docs/dispatch.md` and synced to the site. It covers the file format, where a roadmap lives, who changes it, the `roadmap` field, the view, the dispatcher's order and how to slice an item.
- The spec-format reference lists the `roadmap` field.
- svc ships as 4.19.0, with a changelog fragment.
- No template creates `docs/roadmap.md`.

**Implementation notes:**
- `docs/planning-with-a-roadmap.md` (reader page, plain: no spec or criterion numbers outside a closing `## Background` section; samples carry `<!-- sample: illustration -->` markers). Sections:
  - the file, with an example;
  - where it lives: a system's gitops repo by default, and any repo with its own goals (library, shared component, platform); a component of one system has none;
  - who changes it: the person decides, an agent edits only on the person's word in a PR the person merges, and nothing generates it;
  - the `roadmap` field (`cplat spec new --roadmap`, or edit the front matter; no amendment; component specs from a system plan carry none);
  - the view (`cplat roadmap`, `--json`, the states, the `next:` line);
  - the order of work (pins, `label:p0`, `label:bug`, Now, Next, rest; the `roadmap` rule in an own `priority` list);
  - slicing an item: specs that each ship alone, with the visible entry point (menu entry, route, command) as the last spec, so a release can leave at any time without a flag.
- `docs/dispatch.md`:
  - The `priority` row: allowed rules gain `roadmap`. The default stays `[label:p0, label:bug, label:p1, spec-order, oldest]` (the AC-196.8 test pins this literal) and adds ", with a `docs/roadmap.md` on `main`: `[label:p0, label:bug, roadmap, label:p1, spec-order, oldest]`".
  - **Order.** paragraph: one sentence on the roadmap rule, the `roadmap: now (<item>)` tag and the `note:` line, linking `planning-with-a-roadmap.md`.
- `site/scripts/sync-docs.mjs`: add `{ src: 'docs/planning-with-a-roadmap.md', slug: 'guides/roadmap', title: 'Planning with a roadmap', order: 6 }` next to the dispatcher entry, so the link from `dispatch.md` resolves on the site.
- `spec.md` reference: add `roadmap: offline-mode   # optional: an item of the repo's docs/roadmap.md` after `ux:`. The prompt may not grow (rule register, docs/rules/README.md, rule 6), so cut at least as many bytes in the same file, e.g. the `(spec 219)` reference and the second clause of the `explored:` comment. Only if that cannot hold, run the two benchmarks and `cplat platform rules rebaseline --reason "<why>"` (and then list `docs/rules/register.yml`). A plain list entry needs no register entry.
- Versions: svc 4.18.0 → 4.19.0 in `plugins/svc/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` (take the next minor if main moved).
- Fragment per `docs/changelog.d/README.md`.
- Check that no `templates/**/docs/roadmap.md*` exists (nothing to write).

**Done when:**
- `scripts/check-docs.py` passes. It resolves `cplat roadmap --json` from t1 and `cplat spec new --roadmap` from t2.
- `cplat platform rules check` passes.
- `cplat platform pr-check` reports no version, fragment or rules-baseline error.
- `tests/cplat/test_196_dispatch_order.py` passes.
- The acceptance tests of AC-245.8 pass.
