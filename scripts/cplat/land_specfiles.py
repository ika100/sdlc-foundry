"""Settlement of the shipped spec's own `spec.md` and `plan.md` in a land conflict (spec 266, AC-266.8).

Text only, like `land_resolve`: every function takes the base, ours and theirs texts (the three merge stages) and returns
text; no git, no file I/O. It settles regions, never hunks or markers: the approved text is one region, the status line,
the Changelog lines and the plan's `done` marks are others. A `Differs` means both sides changed the approved text (or
the plan), or the plan no longer matches the criteria: that is a person's decision, never a re-plan.

  land_specfiles.owns(spec_rel, path)               is `path` the spec.md or plan.md of the spec folder
  land_specfiles.merge_spec(base, ours, theirs)     main's approved text, ours' status, both Changelog lines once
  land_specfiles.merge_plan(base, ours, theirs)     main's plan, ours' `done` marks
  land_specfiles.check_hash(ours, spec, plan)       the plan's spec_hash must match the settled criteria
"""
from __future__ import annotations

import hashlib
import re

import yaml

import spec as specmod

CHANGELOG = re.compile(r"^## +Changelog[ \t]*$", re.M)
HEADING = re.compile(r"^## ", re.M)
STATUS = re.compile(r"^status:.*$", re.M)
DATED = re.compile(r"^- (\d{4}-\d{2}-\d{2})")


class Differs(Exception):
    """Both sides changed what a person must decide; `criteria` are the AC ids, `what` the regions that differ."""

    def __init__(self, message: str, criteria: tuple[str, ...] = (), what: tuple[str, ...] = ()):
        super().__init__(message)
        self.criteria = tuple(criteria)
        self.what = tuple(what)


def owns(spec_rel: str, path: str) -> bool:
    return bool(spec_rel) and path in (f"{spec_rel}/spec.md", f"{spec_rel}/plan.md")


def _split(text: str, name: str) -> tuple[str, str]:
    m = specmod.FRONT.match(text) if text else None
    if not m:
        raise Differs(f"{name} is missing or has no front matter on one side", what=(name,))
    return m.group(1), m.group(2)


def _changelog(body: str) -> tuple[str, str, str]:
    """(text up to and including the heading line, the section's content, the text from the next heading on)."""
    m = CHANGELOG.search(body)
    if not m:
        return body, "", ""
    nxt = HEADING.search(body, m.end())
    end = nxt.start() if nxt else len(body)
    return body[:m.end()], body[m.end():end], body[end:]


def _mask_body(body: str) -> str:
    head, _, tail = _changelog(body)
    return head + tail


def _ac_lines(body: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for ln in body.splitlines():
        m = specmod.AC_LINE.match(ln)
        if m:
            out[m.group(2)] = ln.strip()
    return out


def _differing_ac(a: str, b: str) -> tuple[str, ...]:
    la, lb = _ac_lines(a), _ac_lines(b)
    return tuple(sorted(i for i in la.keys() | lb.keys() if la.get(i) != lb.get(i)))


def _pick(base: str, ours: str, theirs: str) -> str | None:
    """The three-way rule on whole regions; None when both sides changed it."""
    if ours == base:
        return "theirs"
    if theirs == base or theirs == ours:
        return "ours"
    return None


def _lines(content: str) -> list[str]:
    return [ln for ln in content.splitlines() if ln.strip()]


def _merged_changelog(ours: str, theirs: str) -> str:
    mine = _lines(ours)
    extra = [ln for ln in _lines(theirs) if ln not in mine]
    merged: list[str] = []
    for ln in mine + extra:
        if ln not in merged:
            merged.append(ln)
    merged.sort(key=lambda ln: (m.group(1) if (m := DATED.match(ln)) else "9999-99-99"))
    lead = "\n" if ours.startswith("\n") or not ours else ""
    return lead + "".join(f"{ln}\n" for ln in merged) + ("\n" if ours.endswith("\n\n") else "")


def _section_names(a: str, b: str) -> tuple[str, ...]:
    sa, sb = specmod.sections(a), specmod.sections(b)
    return tuple(sorted(k for k in sa.keys() | sb.keys() if sa.get(k) != sb.get(k))) or ("body",)


def merge_spec(base: str, ours: str, theirs: str) -> str:
    if not (base and ours and theirs):
        raise Differs("spec.md deleted on one side", what=("spec.md deleted on one side",))
    fb, bb = _split(base, "spec.md")
    fo, bo = _split(ours, "spec.md")
    ft, bt = _split(theirs, "spec.md")
    mfb, mfo, mft = (STATUS.sub("status:", f) for f in (fb, fo, ft))
    mbb, mbo, mbt = _mask_body(bb), _mask_body(bo), _mask_body(bt)
    pick_front = _pick(mfb, mfo, mft)
    pick_body = _pick(mbb, mbo, mbt)
    if pick_front is None or pick_body is None:
        what = (("front matter",) if pick_front is None else ()) + (_section_names(mbo, mbt) if pick_body is None else ())
        crit = _differing_ac(mbo, mbt)
        raise Differs("both sides changed the approved text of spec.md: " + ", ".join(crit or what),
                      criteria=crit, what=what)
    front = fo if pick_front == "ours" else ft
    status = STATUS.search(fo)
    if status:
        front = STATUS.sub(lambda _m: status.group(0), front, count=1)
    body = bo if pick_body == "ours" else bt
    head, _, tail = _changelog(body)
    _, co, _ = _changelog(bo)
    _, ct, _ = _changelog(bt)
    return f"---\n{front}\n---\n" + head + _merged_changelog(co, ct) + tail


def _tasks(meta: object) -> list[dict]:
    tasks = meta.get("tasks") if isinstance(meta, dict) else None
    return [t for t in tasks if isinstance(t, dict)] if isinstance(tasks, list) else []


def _plan_key(text: str) -> tuple[object, str]:
    front, prose = _split(text, "plan.md")
    try:
        meta = yaml.safe_load(front)
    except yaml.YAMLError as e:
        raise Differs(f"plan.md front matter is not YAML: {e}", what=("plan.md",)) from e
    if isinstance(meta, dict) and isinstance(meta.get("tasks"), list):
        meta = {**meta, "tasks": [{k: v for k, v in t.items() if k != "done"} if isinstance(t, dict) else t
                                  for t in meta["tasks"]]}
    return meta, prose


def merge_plan(base: str, ours: str, theirs: str) -> str:
    if not (base and ours and theirs):
        raise Differs("plan.md deleted on one side", what=("plan.md",))
    kb, ko, kt = _plan_key(base), _plan_key(ours), _plan_key(theirs)
    pick = _pick(kb, ko, kt)
    if pick is None:
        raise Differs("both sides changed plan.md beyond its done marks", what=("plan.md",))
    if pick == "ours":
        return ours
    import land_replan                   # imported here: land_replan imports land_merge, which imports this module
    meta = specmod.FRONT.match(ours)
    text = theirs
    for t in _tasks(yaml.safe_load(meta.group(1)) if meta else None):
        tid = str(t.get("id"))
        text_new = (specmod._set_done_in_text(text, tid) if t.get("done") is True
                    else land_replan._clear_done_in_text(text, tid))
        if text_new is None:
            raise Differs(f"plan.md: the layout of task {tid} is not recognised", what=("plan.md",))
        text = text_new
    return text


def _criteria_hash(spec_text: str) -> str:
    import spec_replace
    m = specmod.FRONT.match(spec_text)
    body = m.group(2) if m else spec_text
    text = spec_replace.hash_text(specmod.sections(body).get("acceptance criteria", ""))
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:12]


def check_hash(ours_spec: str, merged_spec: str, merged_plan: str) -> None:
    m = re.search(r"^spec_hash:\s*[\"']?([0-9a-fA-F]+)", merged_plan, re.M)
    if m and m.group(1) == _criteria_hash(merged_spec):
        return
    mo, mm = specmod.FRONT.match(ours_spec), specmod.FRONT.match(merged_spec)
    crit = _differing_ac(mo.group(2) if mo else ours_spec, mm.group(2) if mm else merged_spec)
    raise Differs("the plan's spec_hash does not match the settled criteria: " + ", ".join(crit),
                  criteria=crit, what=("acceptance criteria hash",))
