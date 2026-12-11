"""The roadmap of a repo (spec 245): the hand-written `docs/roadmap.md` with the goals under Now, Next, Later and Done.

  cplat roadmap [--json] [--repo-dir DIR]   the goals, their specs and how far each spec is

One module holds what `cplat spec check`, `cplat roadmap`, the dispatcher and `cplat next` share, so that they cannot
disagree about what an item is: the pure parser (`parse`), the checks (`file_errors`, `field_errors`), the git reads of
the default branch and the release tags, the view document (`view`), its text (`render`) and `pick_next`. The view reads
the working tree, the local default branch and the local tags: it writes nothing and needs no network.
"""
from __future__ import annotations

import argparse
import functools
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

import core
import spec as specmod

FILE = "docs/roadmap.md"
GUIDE = "docs/planning-with-a-roadmap.md"
SECTIONS = ("Now", "Next", "Later", "Done")
ITEM_ID = re.compile(r"^[a-z][a-z0-9-]*$")
HINT = "all specs released: move the line to ## Done"

_HEADING = re.compile(r"^## +(.+?)\s*$")
_ITEM = re.compile(r"^- \*\*(?P<id>[^*]+)\*\*:\s+(?P<goal>\S.*)$")
_BULLET = re.compile(r"^[-*+] ")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_RELEASE_TAG = re.compile(r"^v\d+\.\d+\.\d+$")
_PRIORITY = {"P0": 0, "P1": 1, "P2": 2}
_CUT = 80


@dataclass
class Item:
    id: str
    goal: str
    open: str | None
    section: str
    line: int


@dataclass
class Roadmap:
    sections: dict[str, list[Item]] = field(default_factory=lambda: {n: [] for n in SECTIONS})
    errors: list[str] = field(default_factory=list)

    def items(self) -> list[Item]:
        return [i for n in SECTIONS for i in self.sections[n]]


# ---------------- the parser ----------------

def parse(text: str) -> Roadmap:
    """The file as `Roadmap` (design.md, Contract): items, and the problems in file order. Pure."""
    text = _COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    doc = Roadmap()
    first: dict[str, str] = {}
    headings: set[str] = set()
    section: str | None = None
    last: Item | None = None
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            last = None
            continue
        head = _HEADING.match(line)
        if head or line.startswith("# "):
            last = None
            name = next((s for s in SECTIONS if head and s.lower() == head.group(1).lower()), None)
            section = name
            if name and name in headings:
                doc.errors.append(f"heading '## {name}' appears twice")
            if name:
                headings.add(name)
            continue
        if section is None:
            continue
        found = _ITEM.match(line)
        if found:
            last = None
            item_id, goal = found.group("id"), found.group("goal").rstrip()
            if not ITEM_ID.match(item_id):
                doc.errors.append(f"item id '{item_id}' is not kebab-case "
                                  "(lowercase letters, digits and hyphens, starting with a letter)")
            elif item_id in first:
                doc.errors.append(f"item '{item_id}' appears twice ({first[item_id]}, {section})")
            else:
                first[item_id] = section
                last = Item(item_id, goal, None, section, n)
                doc.sections[section].append(last)
        elif line[0] in " \t":
            if last is None:
                continue
            piece = line.strip()
            if piece.startswith("Open:"):
                last.open = piece[len("Open:"):].strip()
            elif last.open is not None:
                last.open = f"{last.open} {piece}"
            else:
                last.goal = f"{last.goal} {piece}"
        else:
            last = None
            if _BULLET.match(line):
                doc.errors.append(f"line {n}: '{line.strip()[:_CUT]}' under ## {section} is not an item line "
                                  "(- **<item-id>**: <goal>)")
    return doc


@functools.lru_cache(maxsize=16)
def _parse_cached(text: str) -> Roadmap:
    return parse(text)


def load(root: Path | str) -> Roadmap | None:
    """The parsed `docs/roadmap.md` of the working tree, None when the repo has none. Cached by the file text."""
    path = Path(root) / FILE
    try:
        return _parse_cached(path.read_text())
    except (OSError, UnicodeDecodeError):
        return None


def file_errors(root: Path | str) -> list[str]:
    doc = load(root)
    return doc.errors if doc else []


def field_errors(meta: dict, root: Path | str) -> list[str]:
    """The first problem with a spec's `roadmap` key (the bare text), `[]` when it is absent or right."""
    if "roadmap" not in meta:
        return []
    value = meta["roadmap"]
    if not isinstance(value, str) or not ITEM_ID.match(value):
        return ["roadmap must be one item id"]
    doc = load(root)
    if doc is None:
        return [f"roadmap '{value}' but this repo has no {FILE}"]
    ids = [i.id for i in doc.items()]
    if value not in ids:
        return [f"roadmap '{value}' names no item of {FILE} (items: {', '.join(ids) or 'none'})"]
    return []


# ---------------- git reads (local only, never raise) ----------------

def _git(root: Path | str, *args: str, data: bytes | None = None) -> bytes | None:
    try:
        p = subprocess.run(["git", "-C", str(root), *args], input=data, capture_output=True, check=False)
    except OSError:
        return None
    return p.stdout if p.returncode == 0 else None


def default_ref(root: Path | str) -> str | None:
    """The local copy of the default branch: `refs/remotes/origin/<name>` (name from origin/HEAD, else main), else the
    local branch of that name, else None."""
    head = _git(root, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")
    name = head.decode().strip().rsplit("/", 1)[-1] if head and head.strip() else "main"
    for ref in (f"refs/remotes/origin/{name}", f"refs/heads/{name}"):
        if _git(root, "rev-parse", "--verify", "-q", ref) is not None:
            return ref
    return None


def default_text(root: Path | str) -> str | None:
    """`docs/roadmap.md` as the default branch has it, None when the branch or the file is missing."""
    ref = default_ref(root)
    out = _git(root, "show", f"{ref}:{FILE}") if ref else None
    return out.decode(errors="replace") if out is not None else None


def _batch(root: Path | str, names: list[str]) -> list[str | None]:
    """The text of each `<ref>:<path>` through one `git cat-file --batch`, None for a missing one."""
    if not names:
        return []
    out = _git(root, "cat-file", "--batch", data=("\n".join(names) + "\n").encode())
    texts: list[str | None] = []
    pos = 0
    try:
        for _ in names:
            nl = out.index(b"\n", pos)  # type: ignore[union-attr]
            header = out[pos:nl].split()  # type: ignore[index]
            pos = nl + 1
            if header[-1] == b"missing":
                texts.append(None)
                continue
            size = int(header[2])
            texts.append(out[pos:pos + size].decode(errors="replace"))  # type: ignore[index]
            pos += size + 1
    except (ValueError, IndexError, AttributeError):
        return [None] * len(names)
    return texts


def _status_of(text: str | None) -> str | None:
    m = re.match(r"---\n(.*?)\n---", text or "", re.S)
    try:
        meta = yaml.safe_load(m.group(1)) if m else None
    except yaml.YAMLError:
        return None
    return str(meta["status"]) if isinstance(meta, dict) and meta.get("status") else None


def _default_status(root: Path | str, ids: list[str]) -> dict[str, str | None]:
    """The status of each given spec on the default branch (absent: not there)."""
    ref = default_ref(root)
    if not ref or not ids:
        return {}
    listing = _git(root, "ls-tree", "-r", "--name-only", ref, "--", "docs/specs")
    have = set((listing or b"").decode(errors="replace").splitlines())
    present = [i for i in ids if f"docs/specs/{i}/spec.md" in have]
    texts = _batch(root, [f"{ref}:docs/specs/{i}/spec.md" for i in present])
    return {i: _status_of(t) for i, t in zip(present, texts)}


def _release_tags(root: Path | str) -> list[str]:
    out = _git(root, "tag", "--list", "v*")
    tags = [t for t in (out or b"").decode(errors="replace").split() if _RELEASE_TAG.match(t)]
    return sorted(tags, key=lambda t: tuple(int(p) for p in t[1:].split(".")))


def _versions(root: Path | str, ids: list[str]) -> dict[str, str]:
    """The earliest release tag whose copy of each spec has status `done`."""
    tags = _release_tags(root)
    if not tags or not ids:
        return {}
    pairs = [(t, i) for i in ids for t in tags]
    texts = _batch(root, [f"{t}:docs/specs/{i}/spec.md" for t, i in pairs])
    found: dict[str, str] = {}
    for (tag, sid), text in zip(pairs, texts):    # tags are in version order
        if sid not in found and _status_of(text) == "done":
            found[sid] = tag
    return found


# ---------------- the view ----------------

def _num(sid: str) -> tuple[int, str]:
    head = sid.split("-", 1)[0]
    return (int(head) if head.isdigit() else 0, sid)


def _spec_doc(root: Path, s: specmod.Spec, state: str, version: str | None, repos: bool) -> dict:
    slices = specmod._slices(root, s) if repos else []
    return {"id": s.id, "title": str(s.meta.get("title") or ""), "state": state, "version": version,
            "repos": [{"repo": r["repo"], "status": r["status"]} for r in slices]}


def _document(root: Path) -> tuple[dict, dict[str, list[str]]]:
    """(the view document, {item id: ids of its specs that are not released})."""
    shape = specmod.repo_shape(root)
    unreleased_shape = shape in ("gitops-app", "cluster-gitops")     # no release of its own: merged counts as released
    road = load(root)
    carrying = sorted((s for s in specmod.all_specs(root)
                       if isinstance(s.meta.get("roadmap"), str) and s.status != "superseded"), key=lambda s: _num(s.id))
    on_default = _default_status(root, [s.id for s in carrying])
    merged_ids = [s.id for s in carrying if on_default.get(s.id) == "done"]
    versions = {} if unreleased_shape else _versions(root, merged_ids)
    docs: dict[str, dict] = {}
    for s in carrying:
        if s.id in merged_ids:
            version = versions.get(s.id)
            state = f"released in {version}" if version else "merged"
        else:
            version = None
            state = "done, not merged" if s.status == "done" else s.status
        docs[s.id] = _spec_doc(root, s, state, version, shape == "gitops-app")
    by_item: dict[str, list[dict]] = {}
    for s in carrying:
        by_item.setdefault(s.meta["roadmap"], []).append(docs[s.id])
    known = {i.id for i in road.items()} if road else set()

    def released(d: dict) -> bool:
        return d["state"].startswith("released in") or (unreleased_shape and d["state"] == "merged")

    not_done: dict[str, list[str]] = {}
    sections = []
    for name in SECTIONS if road else ():
        entries = []
        for it in road.sections[name]:
            specs = by_item.get(it.id, [])
            unreleased = [d["id"] for d in specs if not released(d)]
            if name == "Done":
                state = "not done" if unreleased else "done"
            else:
                state = "done" if specs and not unreleased else "open"
            if state == "not done":
                not_done[it.id] = unreleased
            entries.append({"id": it.id, "goal": it.goal, "open": it.open, "state": state,
                            "merged": sum(d["state"] == "merged" or d["state"].startswith("released in") for d in specs),
                            "total": len(specs), "hint": HINT if state == "done" and name != "Done" else None,
                            "specs": specs})
        sections.append({"name": name, "items": entries})
    unknown = [{**docs[s.id], "roadmap": s.meta["roadmap"]} for s in carrying if s.meta["roadmap"] not in known]
    pick = None
    if road and shape == "gitops-app":
        import dispatch_state
        import nextstate
        local = {s.id: s for s in specmod.all_specs(root)}
        pick = pick_next(nextstate.system_items(root, dispatch_state.slug_of(root), local), road, local)
    doc = {"file": FILE if road else None, "sections": sections, "unknown": unknown,
           "next": {k: v for k, v in pick.items() if k != "id"} if pick else None}
    return doc, not_done


def view(root: Path | str) -> dict:
    """The view document of `cplat roadmap --json` (design.md, Contract)."""
    return _document(Path(root))[0]


def pick_next(ship_items: list[dict], doc: Roadmap | None, specs: dict) -> dict | None:
    """The first `nextstate.system_items` entry whose spec names a Now item, by priority, then spec number."""
    if doc is None:
        return None
    now = {i.id for i in doc.sections["Now"]}
    found = []
    for it in ship_items:
        sid = (it.get("object") or {}).get("spec")
        s = specs.get(sid)
        item = s.meta.get("roadmap") if s is not None else None
        if item in now:
            found.append((_PRIORITY.get(str(s.meta.get("priority")), 3), _num(sid), sid, item, it))
    if not found:
        return None
    _, _, sid, item, it = min(found, key=lambda f: f[:2])
    return {"spec": sid, "item": item, "command": it["command"], "id": it["id"]}


def _spec_line(d: dict, indent: str, value: str | None = None) -> str:
    parts = [d["id"]] + ([f"roadmap: {value}"] if value is not None else []) + [d["state"], d["title"]]
    line = indent + "  ".join(parts)
    if d["repos"]:
        line += "  repos: " + ", ".join(f"{r['repo']} {r['status'] or '-'}" for r in d["repos"])
    return line


def render(doc: dict, not_done: dict[str, list[str]] | None = None) -> str:
    """The text of the view. `not_done` names the unreleased specs of an item under Done; without it, every spec that is
    not `released in …` counts as unreleased."""
    lines: list[str] = []
    if doc["file"] is None:
        lines += [f"no {FILE} in this repo", f"start one with these lines in {FILE}:", "## Now", "- **<item-id>**: <goal>",
                  "## Next", "## Later", "## Done", f"guide: {GUIDE} in the sdlc-foundry repo"]
    for sec in doc["sections"]:
        lines.append(sec["name"])
        if not sec["items"]:
            lines.append("  no items")
        for it in sec["items"]:
            count = f"{it['merged']} of {it['total']} merged" if it["total"] else "no specs"
            prefix = ""
            if it["state"] == "done":
                prefix = "done, "
            elif it["state"] == "not done":
                ids = (not_done or {}).get(it["id"]) or [s["id"] for s in it["specs"] if not s["state"].startswith("released in")]
                prefix = f"not done: {', '.join(ids)}; "
            lines.append(f"  {it['id']}: {it['goal']}  {prefix}{count}")
            if it["open"]:
                lines.append(f"    Open: {it['open']}")
            if it["hint"]:
                lines.append(f"    {it['hint']}")
            lines += [_spec_line(s, "    ") for s in it["specs"]]
    if doc["unknown"]:
        lines.append("Specs with an unknown item")
        lines += [_spec_line(u, "  ", u["roadmap"]) for u in doc["unknown"]]
    nxt = doc["next"]
    if nxt:
        lines.append(f"next: {nxt['spec']} ({nxt['item']}): {nxt['command']}")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat roadmap", description="The repo's goals (docs/roadmap.md) and how far their specs are.")
    ap.add_argument("--json", action="store_true", dest="as_json")
    ap.add_argument("--repo-dir", default=".")
    args = ap.parse_args(argv)
    root = Path(args.repo_dir)
    problems = file_errors(root)
    if problems:
        for p in problems:
            print(f"ERROR: {FILE}: {p}")
        return 1
    doc, not_done = _document(root)
    print(json.dumps(doc, indent=2) if args.as_json else render(doc, not_done))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
