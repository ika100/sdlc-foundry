"""Escalation reasons without noise (spec 234, AC-234.7): a bare status word or a JSON fragment says nothing about why a run stopped.

Pure: no I/O. `clean` drops a trailing noise part after the last ": " and replaces a reason that is noise in full by a fallback
(the child run's reason) or "no message"; `last_escalated` picks the escalated child that ended last (AC-234.6).
"""
from __future__ import annotations

NOISE_WORDS = {"done", "finished", "complete", "completed", "ok", "success", "escalated", "failed", "error", "stopped"}
NO_MESSAGE = "no message"


def noise(text: str) -> bool:
    """True for a bare status word (punctuation and quotes ignored, any case) or a JSON fragment."""
    s = text.strip()
    word = s.strip(" \t.,;:!?'\"`()").lower()
    return word in NOISE_WORDS or s.startswith(("{", "[", '"')) or s.endswith(("}", "]"))


def clean(reason: str, fallback: str | None = None) -> str:
    """The reason without a trailing noise part; `fallback` (or "no message") when the whole reason is noise."""
    r = reason
    while True:
        head, sep, tail = r.rpartition(": ")
        if sep and noise(tail):        # first: "tests red: {...}" loses its tail, though the whole text ends with "}"
            r = head.rstrip()
            continue
        if noise(r):
            return clean(fallback) if fallback and not noise(fallback) else NO_MESSAGE
        return r


def last_escalated(children: list[dict] | None) -> dict | None:
    """The entry with the greatest `ended_at`, or None."""
    entries = [c for c in children or [] if isinstance(c, dict)]
    return max(entries, key=lambda c: str(c.get("ended_at") or "")) if entries else None
