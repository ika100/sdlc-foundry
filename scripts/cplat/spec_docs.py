"""`spec docs`: whether a spec gets the docs step of `/component:build` (spec 261).

Only a shape that declares `docs_writer` in shapes.yml has the step. There the repo may opt out (`docs: none` in
`.platform-settings.yml`), a spec's `docs: needed|none` decides, and without it an active criterion that changes an
endpoint, flag, configuration key or visible behaviour makes it `needed`. The detector works per criterion, because the
docs check and the reviewer need to know which criteria a consumer or user sees (design.md, Contract).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import core
import settings
import spec as specmod
import spec_ux

VALUES = ("needed", "none")
NONE_REASON = "no active criterion changes an endpoint, flag, configuration key or visible behaviour"
# Word groups in the order the reason names them: the most specific first (endpoint, flag, configuration, then what is seen).
WORDS = (
    re.compile(r"`?\b(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS) /[^\s`]*`?|\bendpoints?\b|\broutes?\b|\bAPI\b|\bstatus code\b|"
               r"\bresponds?\b|\bresponse\b|\brequest body\b|\bquery parameters?\b|\bproblem\+json\b|\breturns? \d{3}\b", re.I),
    re.compile(r"`--[a-z][\w-]*`|\bcommand-line flags?\b|\bflags?\b|\bsubcommands?\b", re.I),
    re.compile(r"\bconfiguration keys?\b|\bconfig keys?\b|\bsettings? keys?\b|\benvironment variables?\b|\benv vars?\b", re.I),
    re.compile(r"`[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+`"),      # a backticked UPPER_SNAKE name: case-sensitive
)


def field_errors(meta: dict) -> list[str]:
    """The `docs:` field of spec.md, when present, is one of VALUES."""
    if "docs" not in meta or meta["docs"] in VALUES:
        return []
    return [f"spec.md: docs must be one of {', '.join(VALUES)} (got {meta['docs']})"]


def _active_criteria(spec: specmod.Spec) -> list[tuple[str, str]]:
    text = specmod.sections(spec.body).get("acceptance criteria", "")
    return [(m.group(2), ln) for ln in text.splitlines() if (m := specmod.AC_LINE.match(ln)) and not m.group(1)]


def _words(text: str) -> list[str]:
    found = []
    for i, pattern in enumerate(WORDS):
        if m := pattern.search(text):
            found.append(m.group(0).strip("`").lower() if i != 3 else m.group(0).strip("`"))
    if word := spec_ux.visible_word(text):
        found.append(word)
    return found


def matched(spec: specmod.Spec) -> dict[str, list[str]]:
    """{AC id: [matched words]} over the active criteria; a criterion with no match is left out."""
    return {ac: words for ac, line in _active_criteria(spec) if (words := _words(line))}


def _named(hits: dict[str, list[str]]) -> str:
    return ", ".join(f"{words[0]} ({ac})" for ac, words in hits.items())


def _detector(spec: specmod.Spec) -> tuple[str, str, dict[str, list[str]]]:
    hits = matched(spec)
    if not hits:
        return "none", NONE_REASON, {}
    return "needed", f"a criterion changes what a consumer or user sees: {_named(hits)}", hits


def disagreement(spec: specmod.Spec) -> str | None:
    """The `cplat spec check` warning when the spec's `docs:` field contradicts the detector, else None."""
    field = spec.meta.get("docs")
    if field not in VALUES:
        return None
    answer, _, hits = _detector(spec)
    if answer == field:
        return None
    tail = f" (matched: {_named(hits)})" if hits else " (no criterion matched)"
    return f"{spec.id}: docs: {field} is set in spec.md, but the detector answers {answer}{tail}"


def decide(root: Path, spec: specmod.Spec) -> dict:
    """{"spec", "docs": needed|none, "source", "reason", "matched"} for `spec` in the repo at `root`."""
    out = {"spec": spec.id, "docs": "none", "source": "shape", "reason": "", "matched": {}}
    shape = specmod.repo_shape(root)
    entry = core.registry.get(shape) if shape else None
    if not (entry or {}).get("docs_writer"):
        return {**out, "reason": f"{shape or 'no shape'} has no docs step"}
    if settings.docs_opt_out(root):
        return {**out, "source": "settings", "reason": f"docs: none is set in {settings.PROJECT_FILE}"}
    answer, reason, hits = _detector(spec)
    value = spec.meta.get("docs")
    if value in VALUES:
        return {**out, "docs": value, "source": "spec", "reason": f"docs: {value} is set in spec.md", "matched": hits}
    return {**out, "docs": answer, "source": "detector", "reason": reason, "matched": hits}


def add_parser(sub) -> None:
    p = sub.add_parser("docs", help="does the spec get the docs step of /component:build: needed or none (spec 261)",
                       description="The shape must declare docs_writer; then `docs: none` in .platform-settings.yml, the spec's "
                                   "`docs:` field and last the detector over the active criteria decide.")
    p.add_argument("id")
    p.add_argument("--json", action="store_true")


def run(root: Path, ref: str, as_json: bool) -> int:
    out = decide(root, specmod.find(root, ref))
    print(json.dumps(out, indent=2) if as_json else f"{out['spec']}: {out['docs']} — {out['reason']}")
    return 0
