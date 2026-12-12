"""Spec 243: the doctor's delivery rows. For each secret and variable the platform needs and the API lists as set, say whether
the newest `tokens` run (at most 7 days old) saw it. The doctor reads the run's log and never starts a run.

The seams below (`now`, `last_run`, `run_log`, `listed`, `is_private`, `org_plan`, `store_workflow`) read GitHub through `gh`,
never raise and answer `None` when they cannot tell; tests replace them."""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import subprocess
from pathlib import Path
from urllib.parse import quote

import delivery
import secret_needs

OK, WARN, FAIL = "ok", "warn", "fail"
FRESH_DAYS = 7
TIMEOUT = 10
_LEVELS = ("repo", "environment", "organization")
STORE_WORKFLOW = "cplat-tokens.yml"
STORE_ASSET = "scripts/cplat/assets/workflows/cplat-tokens.yml"


# ---------------- seams ----------------

def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _gh(host: str | None, args: list[str]) -> str | None:
    """stdout of `gh <args>` (on `host`), None on any failure."""
    env = dict(os.environ)
    if host:
        env["GH_HOST"] = host
    try:
        res = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return res.stdout if res.returncode == 0 else None


def _api(host: str | None, path: str, jq: str) -> str | None:
    args = ["api"] + (["--hostname", host] if host else []) + [path, "--jq", jq]
    return _gh(host, args)


def _names(host: str | None, path: str, jq: str) -> list[str] | None:
    out = _api(host, path, jq)
    try:
        found = json.loads(out) if out is not None else None
    except ValueError:
        return None
    return [str(x) for x in found] if isinstance(found, list) else None


def last_run(host: str | None, slug: str, workflow: str) -> dict | None:
    """{"id", "created_at"} of the newest completed run of `workflow`, None when there is none or gh cannot tell."""
    out = _gh(host, ["run", "list", "-R", slug, "--workflow", workflow, "--status", "completed", "--limit", "1",
                     "--json", "databaseId,createdAt"])
    try:
        runs = json.loads(out) if out else []
        return {"id": int(runs[0]["databaseId"]), "created_at": str(runs[0]["createdAt"])} if runs else None
    except (ValueError, KeyError, IndexError, TypeError):
        return None


def run_log(host: str | None, slug: str, run_id: int) -> str | None:
    return _gh(host, ["run", "view", str(run_id), "-R", slug, "--log"])


def listed(host: str | None, slug: str, kind: str) -> dict[str, set[str]] | None:
    """NAME -> where the API lists it (repo, environment, organization). None when the repo-level list cannot be read;
    organization and environment lists that fail count as empty."""
    plural = "secrets" if kind == "secret" else "variables"
    jq = f"[.{plural}[].name]"
    base = _names(host, f"repos/{slug}/actions/{plural}?per_page=100", jq)
    if base is None:
        return None
    found: dict[str, set[str]] = {}
    for n in base:
        found.setdefault(n, set()).add("repo")
    for n in _names(host, f"repos/{slug}/actions/organization-{plural}?per_page=100", jq) or []:
        found.setdefault(n, set()).add("organization")
    for env in _names(host, f"repos/{slug}/environments?per_page=100", "[.environments[].name]") or []:
        for n in _names(host, f"repos/{slug}/environments/{quote(env, safe='')}/{plural}?per_page=100", jq) or []:
            found.setdefault(n, set()).add("environment")
    return found


def is_private(host: str | None, slug: str) -> bool | None:
    out = _api(host, f"repos/{slug}", ".private")
    return None if out is None or out.strip() not in ("true", "false") else out.strip() == "true"


def org_plan(host: str | None, owner: str) -> str | None:
    out = _api(host, f"orgs/{owner}", ".plan.name")
    out = (out or "").strip().lower()
    return out if out and out != "null" else None


def store_workflow(slug: str) -> str | None:
    out = _gh(None, ["api", f"repos/{slug}/contents/.github/workflows/{STORE_WORKFLOW}", "--jq", ".content"])
    try:
        return base64.b64decode(out or "").decode("utf-8") if out and out.strip() else None
    except (ValueError, UnicodeDecodeError):
        return None


# ---------------- rows ----------------

def _fix(kind: str, name: str, slug: str) -> str:
    if kind == "variable":
        return (f"set it as a repo variable (gh variable set {name} -R {slug} --body <value>) or an environment variable, or move "
                "the organization to a paid plan when it is an organization variable on a private repo")
    return (f"set it as a repo secret (gh secret set {name} -R {slug}) or an environment secret, or move the organization to a "
            "paid plan when it is an organization secret on a private repo")


def _date(created: str | None) -> dt.datetime | None:
    try:
        d = dt.datetime.fromisoformat((created or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


class _Holder:
    """One repo that runs a tokens workflow: the repo itself or the run store."""

    def __init__(self, host: str | None, slug: str, workflow: str, needs: list[secret_needs.Need], run_fix: str) -> None:
        self.host, self.slug, self.workflow, self.needs, self.run_fix = host, slug, workflow, needs, run_fix
        self._log_read = False
        self._verdicts: dict[str, str] = {}
        self._when: dt.datetime | None = None
        self._private: bool | None | str = "?"
        self._plan: str | None | str = "?"

    def _read(self) -> None:
        """The newest completed run and its log, once."""
        if self._log_read:
            return
        self._log_read = True
        run = last_run(self.host, self.slug, self.workflow)
        when = _date(run["created_at"]) if run else None
        if not run or when is None:
            return
        text = run_log(self.host, self.slug, int(run["id"]))
        if text is None:
            return
        self._when, self._verdicts = when, delivery.parse_log(text)

    def _free_private(self) -> bool:
        if self._private == "?":
            self._private = is_private(self.host, self.slug)
        if self._private is not True:
            return False
        if self._plan == "?":
            self._plan = org_plan(self.host, self.slug.split("/", 1)[0])
        return self._plan == "free"

    def row(self, need: secret_needs.Need, where: set[str]) -> dict:
        self._read()
        name, kind = need.name, need.kind
        set_in = [w for w in _LEVELS if w in where]
        verdict = self._verdicts.get(name)
        day = self._when.astimezone(dt.timezone.utc).date().isoformat() if self._when else None
        fresh = verdict is not None and self._when is not None and now() - self._when <= dt.timedelta(days=FRESH_DAYS)

        def make(status: str, state: str, detail: str, fix: str | None, checked: str | None) -> dict:
            return {"status": status, "name": f"{kind} {name}", "detail": detail, "fix": fix,
                    "delivery": {"kind": kind, "name": name, "repo": self.slug, "state": state, "checked": checked,
                                 "set_in": set_in}}

        if fresh and verdict == "not delivered":
            return make(FAIL, "not_delivered", f"set but not delivered to workflows (checked {day})", _fix(kind, name, self.slug), day)
        if fresh:
            return make(OK, "delivered", f"delivered to workflows (checked {day})", None, day)
        if kind == "secret" and set_in == ["organization"] and self._free_private():
            return make(FAIL, "org_dropped", "organization secret on a private repo; GitHub Free does not deliver it",
                        _fix(kind, name, self.slug), None)
        since = day if verdict is not None and day else "never"
        return make(WARN, "unchecked", f"set; delivery not checked since {since}", self.run_fix, None if since == "never" else day)


def _repo_run_fix(repo: Path, slug: str) -> str:
    try:
        text = (repo / ".github" / "workflows" / "tokens.yml").read_text()
    except OSError:
        text = ""
    return f"gh workflow run tokens -R {slug}" if delivery.PREFIX in text else "/platform:update"


def _store_run_fix(slug: str) -> str:
    text = store_workflow(slug)
    if text is None:
        return f"cplat runs init {slug}"
    if delivery.PREFIX in text:
        return f"gh workflow run tokens -R {slug}"
    return (f"replace .github/workflows/{STORE_WORKFLOW} in {slug} with the platform's {STORE_ASSET} "
            "(cplat runs init leaves an existing file alone)")


def _holders(repo: Path) -> list[_Holder]:
    import doctor
    import runs
    out: list[_Holder] = []
    found = doctor.origin_of(repo)
    if found:
        host, slug = found
        has_file = (repo / ".github" / "workflows" / "tokens.yml").is_file()
        if has_file or secret_needs.tokens_workflow_shipped(secret_needs.shape(repo)):
            needs = secret_needs.needed(repo, host, slug, app=True)
            if needs:
                out.append(_Holder(host, slug, "tokens.yml", needs, _repo_run_fix(repo, slug)))
    store = runs.configured_repo()
    if store:
        out.append(_Holder(None, store, STORE_WORKFLOW, secret_needs.run_store_needs(), ""))
    return out


def apply(rows: list[dict], repo: Path) -> list[dict]:
    """`rows` with a delivery row for every needed name the API lists. It replaces the row of the same name, else it is appended."""
    try:
        holders = _holders(repo)
    except Exception:  # noqa: BLE001 - a delivery row is extra information, never a doctor failure
        return rows
    result = list(rows)
    for h in holders:
        lists = {k: listed(h.host, h.slug, k) for k in sorted({n.kind for n in h.needs})}
        found = [(n, lists[n.kind][n.name]) for n in h.needs if lists.get(n.kind) and n.name in lists[n.kind]]
        if found and not h.run_fix:
            h.run_fix = _store_run_fix(h.slug)
        for need, where in found:
            new = h.row(need, where)
            at = next((i for i, r in enumerate(result) if r["name"] == new["name"]), None)
            if at is None:
                result.append(new)
            else:
                result[at] = new
    return result
