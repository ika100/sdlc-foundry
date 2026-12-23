"""Spec 264: a caller holds a dispatcher item and the owner is notified (design.md "Contract").

  validate(repo, item, reason)   (key, spec dir) or a one-line `PlatformError`; reason None checks a clear
  raise_hold(repo, item, reason) record the hold, notify, and return the output lines
  clear(repo, slug, key)         remove the hold, resolve its notifications, and return the output lines
  items(slug), items_for(slugs)  the `hold` need items built from the steering state (never written to `needs.json`)
  has_holds(slug)                whether the repo has a caller hold

The hold lives in `steering.caller_holds` (`dispatch_state`). No GitHub call is made here.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import dispatch_notify
import dispatch_state as ds
import notify
import notify_config
import shapecmd
from core import PlatformError

MAX_REASON = 500


def _spec_dir(repo: Path, number: int) -> str | None:
    found = sorted(p.name for p in (Path(repo) / "docs" / "specs").glob(f"{number:03d}-*") if p.is_dir())
    return found[0] if found else None


def validate(repo: Path, item: str, reason: str | None) -> tuple[str, str | None]:
    """The key and the spec directory (None for an issue, and for a clear of a spec). Checks in the contract's order."""
    repo = Path(repo)
    if shapecmd.resolve(repo) is None:
        raise PlatformError(f"{repo} is no platform repo (no shape declared or detected)")
    try:
        form, n = ds.parse_form(item)
    except ds.ItemRefused:
        raise PlatformError(f"'{item}' is not an item: write #<N> or issue-<N> for an issue, or spec-<N>, <NNN> or <NNN>-<slug> "
                            "for a spec") from None
    if form == "bare":
        raise PlatformError(f"{n} is a bare number: write spec-{n} or #{n}")
    key = f"issue-{n}" if form == "issue" else f"spec-{n:03d}"
    spec = None
    if reason is not None and form == "spec":
        spec = _spec_dir(repo, n)
        if spec is None:
            raise PlatformError(f"spec {n:03d} does not exist in {repo}")
    if reason is not None:
        if not reason.strip():
            raise PlatformError("the reason is empty")
        if "\n" in reason or "\r" in reason:
            raise PlatformError("the reason must be one line")
        if len(reason) > MAX_REASON:
            raise PlatformError(f"the reason is {len(reason)} characters long; at most {MAX_REASON} are allowed")
    return key, spec


def _names(channels: list[str]) -> str:
    return ", ".join(channels)


def _report(out: dict) -> list[str]:
    lines = []
    if out.get("sent"):
        lines.append(f"notified: {_names(out['sent'])}")
    if out.get("already"):
        lines.append(f"already notified: {_names(out['already'])}")
    if out.get("quiet"):
        lines.append(f"quiet hours: {_names(out['quiet'])} wait for the digest")
    lines += [f"failed: {channel}: {error}" for channel, error in (out.get("failed") or {}).items()]
    return lines or ["nothing sent: no channel is configured for hold"]


def raise_hold(repo: Path, item: str, reason: str) -> list[str]:
    """Record the hold (validated here), notify, and return the lines the command prints."""
    key, spec = validate(repo, item, reason)
    slug = ds.slug_of(repo)
    ds.set_caller_hold(slug, key, reason, spec)
    out = dispatch_notify.notify_hold(Path(repo), slug, key)
    return [f"held: {ds.item_of(key)} (reason: {reason})", *_report(out), f"Undo: cplat dispatch hold {key} --clear"]


def clear(repo: Path, slug: str, key: str) -> list[str]:
    """Remove the hold of `key`; the scoped pass resolves its notifications and sends nothing."""
    entry = ds.clear_caller_hold(slug, key)
    notify.process(notify_config.load(), {"needs": {"items": items(slug)}}, dispatch_notify.notify_path(slug),
                   kinds=("hold",), scope=f"hold:{slug}:{key}:")
    return [f"cleared: {ds.item_of(key)}" if entry else f"no caller hold on {ds.item_of(key)}"]


def _item(slug: str, key: str, entry: dict) -> dict:
    since = entry.get("since") or ""
    digest = hashlib.sha256(f"{entry.get('reason')}\n{since}".encode()).hexdigest()[:12]
    issue = int(key.split("-", 1)[1]) if key.startswith("issue-") else None
    spec = None if issue else entry.get("spec")
    return {"id": f"hold:{slug}:{key}:{digest}", "kind": "hold", "stage": "Build",
            "object": {"type": "issue" if issue else "spec", "repo": slug, "spec": spec, "run_id": None, "issue": issue,
                       "component": None, "version": None, "pr": None, "url": None},
            "since": since, "reason": entry.get("reason"), "command": f"cplat dispatch hold {key} --clear",
            "cwd_repo": slug, "consequence": None, "way_back": None}


def items(slug: str) -> list[dict]:
    holds = ds.load(slug)["steering"].get("caller_holds") or {}
    return sorted((_item(slug, key, e) for key, e in holds.items() if isinstance(e, dict)), key=lambda i: i["since"])


def items_for(slugs: list[str]) -> list[dict]:
    return [i for slug in slugs for i in items(slug)]


def has_holds(slug: str) -> bool:
    return bool(ds.load(slug)["steering"].get("caller_holds"))
