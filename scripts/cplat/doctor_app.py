"""Spec 242 (AC-242.7): doctor's `github app` row, the secrets the App replaces, and the second line for a repo without it.

App mode of a repo = the API lists PLATFORM_APP_ID (variable) or PLATFORM_APP_PRIVATE_KEY (secret), or this host holds the
owner's App. Outside it, `github app` doesn't appear and the token rows stay as they were, plus an `alt` line.
"""
from __future__ import annotations

from pathlib import Path

import ghapp

CREDS = ("PLATFORM_APP_ID", "PLATFORM_APP_PRIVATE_KEY")
ALWAYS_REPLACED = ("GITOPS_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", "SYSTEMS_TOKEN")
ALT_NAMES = ("GITOPS_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN")
_MODE: dict[str, bool] = {}


def _origin(repo: Path) -> tuple[str | None, str] | None:
    import doctor
    return doctor.origin_of(repo)


def _listed(host: str | None, slug: str, kind: str) -> dict[str, set[str]] | None:
    """None when the list cannot be read (a limited session), apart from an empty one."""
    import doctor_delivery
    try:
        return doctor_delivery.listed(host, slug, kind)
    except Exception:  # noqa: BLE001 - an unreadable list is "unknown", never a doctor failure
        return None


def _unwarned(host: str | None, app: str) -> dict[str, str]:
    """The permissions `gh api apps/<app>` shows that limited access needs but the App lacks; {} when unreadable."""
    import json

    import doctor_delivery
    try:
        out = doctor_delivery._api(host, f"apps/{app}", ".permissions")  # noqa: SLF001 - the one gh seam of doctor
        granted = json.loads(out) if out else None
    except Exception:  # noqa: BLE001 - extra information, never a doctor failure
        return {}
    return ghapp.missing_permissions(granted, ghapp.NEW_PERMISSIONS) if isinstance(granted, dict) else {}


def _warn_row(app: str, lacking: dict[str, str], fix: str) -> dict:
    from doctor import WARN
    names = ", ".join(f"{k}={v}" for k, v in lacking.items())
    return _row(WARN, f"{app} lacks {names}, which limited GitHub access needs", fix)


def app_mode(repo: Path) -> bool:
    key = str(Path(repo).resolve())
    if key not in _MODE:
        found = _origin(repo)
        if not found:
            _MODE[key] = False
        else:
            host, slug = found
            _MODE[key] = ("PLATFORM_APP_ID" in (_listed(host, slug, "variable") or {}) or "PLATFORM_APP_PRIVATE_KEY" in (_listed(host, slug, "secret") or {})
                          or ghapp.stored(slug.split("/")[0]) is not None)
    return _MODE[key]


def setup_slug(repo: Path, slug: str) -> str:
    import ship
    apps = ship.gitops_apps(repo)
    return apps[0] if apps else slug


def _permissions(repo: Path) -> dict[str, str]:
    union: dict[str, str] = {}
    for p in ghapp.purposes_for(repo):
        for k, v in ghapp.PURPOSES[p].permissions.items():
            if union.get(k) != "write":
                union[k] = v
    return union


def _perm_text(repo: Path) -> str:
    return ", ".join(f"{k}={v}" for k, v in _permissions(repo).items())


def _row(status: str, detail: str, fix: str | None = None) -> dict:
    import doctor
    return doctor.check(status, "github app", detail, fix)


def _failure(reason: str, repo: str, owner: str, app: str, perms: str) -> str:
    if reason == "App uninstalled":
        return f"{app} is not installed on {owner}"
    if reason == "repo not selected":
        return f"{repo} is not selected by {app}"
    if reason == "key rejected":
        return f"{app} rejected the key"
    if reason == "permission missing":
        return f"{app} lacks a permission: {perms}"
    return f"{app}: {reason}"


_ISSUE_ORDER = ("repo not selected", "App uninstalled", "key rejected", "permission missing")


def check_app(repo: Path) -> list[dict]:
    from doctor import FAIL, OK
    found = _origin(repo)
    if not found or not app_mode(repo):
        return []
    host, slug = found
    owner = slug.split("/")[0]
    fix = f"cplat platform app setup in {setup_slug(repo, slug)}"
    lists = [_listed(host, slug, "variable"), _listed(host, slug, "secret")]
    if any(x is not None for x in lists):   # both unreadable (a limited session): the live mint decides
        have = set().union(*(x for x in lists if x is not None))
        missing = [n for n in CREDS if n not in have]
        if missing:
            return [_row(FAIL, f"credentials missing in this repo: {', '.join(missing)}", fix)]
    stored = ghapp.stored(owner)
    app = stored.slug if stored else ghapp.app_name(owner)
    perms = _perm_text(repo)
    if stored:
        targets = [t for p in ghapp.purposes_for(repo) for t in ghapp.repos_for(p, repo)]
        try:
            token = ghapp.mint(stored.app_id, stored.pem, list(dict.fromkeys([slug, *targets])), _permissions(repo), holder=slug)
        except ghapp.AppError as e:
            return [_row(FAIL, _failure(e.reason, e.repo or slug, owner, app, perms), fix)]
        lacking = ghapp.missing_permissions(token.granted, ghapp.NEW_PERMISSIONS)
        return [_warn_row(app, lacking, fix) if lacking else _row(OK, f"{app} is installed and selects {slug}")]
    import tokens
    try:
        issues = [i for i in tokens.open_app_issues(slug) if i.holder == slug]
    except Exception:  # noqa: BLE001 - the tracker is extra information
        issues = []
    for reason in _ISSUE_ORDER:
        if any(i.reason == reason for i in issues):
            return [_row(FAIL, _failure(reason, slug, owner, app, perms), fix)]
    lacking = _unwarned(host, app)
    if lacking:
        return [_warn_row(app, lacking, fix)]
    return [_row(OK, f"{app} is installed and selects {slug} (daily token check)")]


def _replaced(repo: Path, owner: str) -> list[str]:
    import doctor_packages
    return [*ALWAYS_REPLACED, *(["PACKAGES_READ_TOKEN"] if doctor_packages.wheels_only(repo, owner) else [])]


def apply(rows: list[dict], repo: Path) -> list[dict]:
    found = _origin(repo)
    if not found:
        return rows
    host, slug = found
    owner = slug.split("/")[0]
    try:
        app = app_mode(repo)
        replaced = _replaced(repo, owner)
        setup = setup_slug(repo, slug)
    except Exception:  # noqa: BLE001 - extra information, never a doctor failure
        return rows
    if not app:
        alt = f"cplat platform app setup in {setup}: a GitHub App replaces this token"
        names = {f"secret {n}" for n in ALT_NAMES} | ({"secret PACKAGES_READ_TOKEN"} if "PACKAGES_READ_TOKEN" in replaced else set())
        return [dict(r, alt=alt) if r["name"] in names and r["status"] != "ok" and str(r["detail"]).startswith("not set") else r
                for r in rows]
    gone = {f"secret {n}" for n in replaced}
    out = [r for r in rows if r["name"] not in gone]
    still_set = _listed(host, slug, "secret") or {}
    for n in replaced:
        if n in still_set:
            cmd = f"gh secret delete {n} -R {slug}"
            out.append({"status": "warn", "name": f"secret {n}", "detail": f"{n} is replaced by the GitHub App: {cmd}", "fix": cmd})
    return out
