"""`spec related`: the specs whose title or criteria share the most words with a topic (spec 188, kept by spec 299)."""
from __future__ import annotations

import re
from pathlib import Path

import spec

STOP = {"the", "and", "for", "with", "from", "into", "that", "this"}
LIMIT = 10


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) >= 3 and w not in STOP}


def rank(items: list[tuple[int, set[str], dict]], topic: set[str]) -> list[dict]:
    """Items whose words meet the topic, most matched words first, then the higher number."""
    hits = [(len(topic & text), n, item) for n, text, item in items if topic & text]
    return [item for _, _, item in sorted(hits, key=lambda h: (-h[0], -h[1]))[:LIMIT]]


def _number(text: str) -> int:
    m = re.match(r"\d+", text)
    return int(m.group()) if m else 0


def spec_text(s: spec.Spec) -> str:
    lines = [ln for ln in spec.sections(s.body).get("acceptance criteria", "").splitlines()
             if (m := spec.AC_LINE.match(ln)) and not m.group(1)]
    return " ".join([str(s.meta.get("title", "")), *lines])


def find_specs(root: Path, topic: set[str], tracked: set[str]) -> list[dict]:
    items = []
    for s in spec.scan(root)[0]:
        text = words(spec_text(s))
        if tracked & {d for t in s.meta.get("tracks") or [] for d in re.findall(r"\d+", str(t))}:
            text |= topic
        items.append((_number(s.number), text, {"id": s.id, "title": str(s.meta.get("title", "")), "status": s.status}))
    return rank(items, topic)
