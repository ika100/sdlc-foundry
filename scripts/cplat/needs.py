"""`cplat needs [--json] [--repo-dir DIR] [--system NAME]`: every open decision point of a system (spec 122, AC-122.4).

Kinds: a draft spec is `answer` (open questions) or `approve`, an escalated run is `escalation`, a release verified in
staging and not in prod is `promote` (an open prod promotion pull request is `review`, #1167), an unrouted alert or smoke issue is `triage`, a dispatcher that reached its daily token
budget is `budget`, a unit it could not finish is `stuck` (spec 167), an item a caller holds is `hold` (spec 264). In a repo with `.platform/dispatch.yml` and no
system the document is that of the repo. Each item carries the consequence and the
way back of its decision (AC-122.34, AC-122.35). A source that fails is listed under `unavailable` with the kinds it hides;
the exit stays 0. GitHub goes through the replaceable `gh`.
"""
from __future__ import annotations

import argparse
import base64
import datetime
import json
import re
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import autonomy
import dispatch_policy
import dispatch_state
import engine_issue
import frozen_need
import gitops
import model
import releases
import runlist
import runs
import spec as specmod
import stages
import status
import core
from core import PlatformError, run

SCHEMA = 1
MARKER = re.compile(r"<!--\s*cplat:spec\s+(\S+)\s*-->")
CREATED = re.compile(r"^\s*[-*]\s+(\d{4}-\d{2}-\d{2})\b", re.MULTILINE)
UNATTENDED = ["Plan", "Build", "Land", "Dev", "Staging"]
TRIAGE_LABELS = {"alert", "smoke-failure", "signal"}
MIN_COMPARABLE = 3
NEEDS_DECISION = "needs-decision"      # the label a stopped dispatcher unit puts on its issue; removing it answers the stop
_PARSED: dict[tuple[str, str], specmod.Spec] = {}   # the drafts `_drafts` parsed, read through `draft_spec`
_MAIN_TEXTS: dict[str, dict[str, str | None]] = {}  # repo -> spec directory -> its spec.md on main; `collect_repo` takes it (#859)


def gh(args: list[str]) -> str:
    """`gh` wrapper (tests replace this)."""
    return run(["gh", *args]).stdout


class _Sources:
    """Collects the failures of the sources, one entry per source and error, with the kinds each hides."""

    def __init__(self) -> None:
        self.failed: dict[tuple[str, str], list[str]] = {}

    def fail(self, source: str, error: object, kinds: list[str]) -> None:
        text = str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__
        known = self.failed.setdefault((source, text), [])
        known.extend(k for k in kinds if k not in known)

    def listing(self) -> list[dict]:
        return [{"source": s, "error": e, "kinds": k} for (s, e), k in self.failed.items()]


def find_system(repo_dir: Path, system: str | None) -> Path:
    """The `applications/<system>` directory; without a system.yaml the error names the file and the directory searched."""
    try:
        return gitops.find_app(repo_dir, system)
    except PlatformError as e:
        if str(e).startswith("no applications/*/system.yaml"):
            raise PlatformError(f"no applications/<system>/system.yaml in {repo_dir}",
                                hint="run this inside a system repo, or pass --repo-dir") from None
        raise


def _slug_of(url: str | None) -> str | None:
    found = core.parse_remote(url)    # any GitHub host (#1348)
    return found[1] if found else None


def _repos(repo_dir: Path, m: model.Model) -> tuple[str | None, list[str]]:
    """(gitops repo slug or None, every repo of the system with the gitops repo first)."""
    gitops_slug = _slug_of(status.sh(["git", "-C", str(repo_dir), "remote", "get-url", "origin"]))
    repos = [gitops_slug] if gitops_slug else []
    repos.extend(c.repo for c in m.components if c.repo and c.repo not in repos)
    return gitops_slug, repos


def _json(call: list[str]):
    return json.loads(gh(call) or "null")


def _spec_text(slug: str, spec_id: str, ref: str | None = None) -> str | None:
    path = f"repos/{slug}/contents/docs/specs/{spec_id}/spec.md" + (f"?ref={ref}" if ref else "")
    try:
        out = gh(["api", path, "-H", "Accept: application/vnd.github.raw"])
    except Exception:  # noqa: BLE001 - a spec without spec.md is skipped
        return None
    if out and not out.lstrip().startswith(("---", "#")):
        try:
            return base64.b64decode(json.loads(out).get("content", "")).decode("utf-8", "replace")
        except (ValueError, AttributeError):
            return None
    return out or None


def _main_spec_texts(slug: str, names: list[str]) -> list[str | None] | None:
    """The `spec.md` of each spec directory on the default branch from one GraphQL call (#859: one REST call per spec
    took 15 s for 200 specs); None when the call fails or answers something else (the caller then asks per spec)."""
    owner, _, name = slug.partition("/")
    if not names or not owner or not name:
        return None
    fields = " ".join(f"s{i}: object(expression: {json.dumps(f'HEAD:docs/specs/{n}/spec.md')}) {{ ... on Blob {{ text }} }}"
                      for i, n in enumerate(names))
    query = f"query {{ repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ {fields} }} }}"
    try:
        doc = _json(["api", "graphql", "-f", f"query={query}"])
        repo = doc["data"]["repository"]
        return [(repo.get(f"s{i}") or {}).get("text") or None for i in range(len(names))]
    except Exception:  # noqa: BLE001 - asked per spec instead
        return None


def _parse(spec_id: str, text: str) -> specmod.Spec | None:
    m = specmod.FRONT.match(text)
    if not m:
        return None
    try:
        meta = specmod.yaml.safe_load(m.group(1))
    except specmod.yaml.YAMLError:
        return None
    return specmod.Spec(Path(spec_id), meta, m.group(2)) if isinstance(meta, dict) else None


def _created(spec: specmod.Spec) -> str:
    m = CREATED.search(specmod.sections(spec.body).get("changelog", ""))
    return f"{m.group(1)}T00:00:00Z" if m else ""


def _drafts(slug: str) -> list[dict]:
    """Draft specs of one repo: from `main` and from open draft PRs (the PR wins): `{spec, repo, since, pr, url}`."""
    found: dict[str, dict] = {}
    names = [e["name"] for e in _json(["api", f"repos/{slug}/contents/docs/specs"]) or [] if e.get("type") == "dir"]
    prs = _json(["pr", "list", "-R", slug, "--state", "open", "--draft", "--json", "number,body,createdAt,url,headRefName"]) or []
    marked = [MARKER.search(pr.get("body") or "") for pr in prs]
    main_texts = _main_spec_texts(slug, names)
    # one `gh` call per spec: asked at once, not one after the other
    with ThreadPoolExecutor(max_workers=8) as pool:
        if main_texts is None:
            main_texts = list(pool.map(lambda n: _spec_text(slug, n), names))
        pr_texts = list(pool.map(lambda pm: _spec_text(slug, pm[1].group(1), pm[0].get("headRefName")) if pm[1] else None,
                                 zip(prs, marked)))
    _MAIN_TEXTS[slug] = dict(zip(names, main_texts))
    for name, text in zip(names, main_texts):
        parsed = _parse(name, text) if text else None
        if parsed and parsed.status == "draft":
            found[name] = {"spec": parsed, "repo": slug, "since": _created(parsed), "pr": None, "url": None}
    for pr, m, text in zip(prs, marked, pr_texts):
        parsed = _parse(m.group(1), text) if m and text else None
        if parsed and parsed.status == "draft":
            found[m.group(1)] = {"spec": parsed, "repo": slug, "since": pr.get("createdAt") or _created(parsed),
                                 "pr": pr.get("number"), "url": pr.get("url")}
    for sid, d in found.items():
        _PARSED[(slug, sid)] = d["spec"]
    return list(found.values())


def draft_spec(slug: str, spec_id: str) -> specmod.Spec | None:
    """The parse of a draft `_drafts` found (the pull request wins, as in the list); None when it was not listed."""
    return _PARSED.get((slug, spec_id))


def _obj(type_: str, repo: str | None = None, **kw) -> dict:
    base = {"type": type_, "repo": repo, "spec": None, "run_id": None, "issue": None, "component": None, "version": None,
            "pr": None, "url": None}
    return {**base, **kw}


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 2) if values else None


def _estimate(done: list[dict], kind: str | None, level: str) -> dict | None:
    """The median of the comparable done runs of the same kind and level, None below three."""
    same = [r for r in done if r.get("kind") == kind and r.get("level") == level]
    if len(same) < MIN_COMPARABLE:
        return None
    used = [(r.get("budget") or {}).get("used") or {} for r in same]
    cost = [u["cost"] for u in used if isinstance(u.get("cost"), (int, float))]
    minutes = [u["minutes"] for u in used if isinstance(u.get("minutes"), (int, float))]
    return {"cost_usd": _median(cost), "minutes": _median(minutes), "runs": int(statistics.median(1 + len(r.get("children") or []) for r in same))}


def _draft_item(d: dict, gitops_slug: str | None, done: list[dict]) -> dict:
    spec, slug = d["spec"], d["repo"]
    sid, number = spec.id, spec.number
    level = "system" if slug == gitops_slug else "component"
    questions = spec.open_questions()
    item = {"id": f"{'answer' if questions else 'approve'}:{slug}:{sid}", "kind": "answer" if questions else "approve",
            "stage": "Spec", "object": _obj("spec", slug, spec=sid, pr=d["pr"], url=d["url"]), "since": d["since"],
            "cwd_repo": slug}
    if questions:
        item.update(reason=f"draft with {len(questions)} open question{'s' if len(questions) != 1 else ''}",
                    command=f"/{level}:spec --amend {number} <answers>", consequence={"questions": len(questions)}, way_back=None)
    else:
        item.update(reason="draft without open questions", command=f"/{level}:spec approve {number}",
                    consequence={"repos": [slug], "unattended": list(UNATTENDED), "estimate": _estimate(done, "ship" if level == "component" else "product-ship", level)},
                    way_back={"text": "The run can be paused at any stage; nothing reaches prod without you."})
    return item


def _issue_of(r: dict) -> dict | None:
    """The `issue` section of an engine or dispatcher run row (`{repo, number, url}`), else None."""
    issue = r.get("issue")
    return issue if isinstance(issue, dict) and (r.get("engine") or r.get("kind") == "dispatch") and issue.get("number") else None


def _main_text(repo: str, spec_id: str, texts: dict[str, dict[str, str | None]] | None) -> str | None:
    """The spec.md of a spec on main: from `texts` (repo -> directory -> text, what `_drafts` read; a bare number matches
    its one directory), else asked on its own."""
    known = (texts or {}).get(repo)
    if known is None:
        return _spec_text(repo, spec_id)
    if spec_id in known:
        return known[spec_id]
    named = [n for n in known if n.split("-", 1)[0] == spec_id]
    return known[named[0]] if len(named) == 1 else None


def _finished(r: dict, issue: dict | None, cache: dict, texts: dict | None = None) -> bool:
    """True when the work of an escalated run is already finished: its issue is closed, its spec is `done`, or its
    `feature/<spec>` pull request or the run's own is merged. A GitHub failure counts as not finished (the item stays)."""
    repo, spec_id, pr = r.get("repo"), r.get("spec"), r.get("pr") or {}
    if not repo:
        return False

    def ask(key: tuple, check) -> bool:
        if key not in cache:
            try:
                cache[key] = bool(check())
            except Exception:  # noqa: BLE001
                cache[key] = False
        return cache[key]

    def merged(call: list[str]) -> bool:
        found = _json(call) or []
        return any(str(p.get("state") or "").upper() == "MERGED" for p in (found if isinstance(found, list) else [found]))

    if issue:
        slug = issue.get("repo") or repo
        dispatched = r.get("kind") == "dispatch"

        def issue_done() -> bool:
            data = _json(["issue", "view", str(issue["number"]), "-R", slug, "--json", "state,labels" if dispatched else "state"]) or {}
            if data.get("state") == "CLOSED":
                return True
            # #1922: `cplat dispatch answer` (or the person) took `needs-decision` off the issue: the stop is answered
            return dispatched and isinstance(data.get("labels"), list) and not any(
                (lb.get("name") if isinstance(lb, dict) else lb) == NEEDS_DECISION for lb in data["labels"])

        return ask(("issue", slug, issue["number"], dispatched), issue_done)
    if spec_id and ask(("spec", repo, spec_id), lambda: getattr(_parse(spec_id, _main_text(repo, spec_id, texts) or ""), "status", None) == "done"):
        return True
    if spec_id and ask(("branch", repo, spec_id), lambda: merged(["pr", "list", "-R", repo, "--head", f"feature/{spec_id}", "--state", "merged",
                                                                 "--json", "state", "--limit", "1"])):
        return True
    return bool(pr.get("number")) and ask(("pr", repo, pr["number"]), lambda: merged(["pr", "view", str(pr["number"]), "-R", repo, "--json", "state"]))


def _held_by_skip(r: dict, issue: dict | None, cache: dict[str, set]) -> bool:
    """#1852: the item of the run is skipped in its dispatcher (`cplat dispatch skip`): it is held, so not a need until
    `resume`. The skip key is `issue-<N>` for an issue, else `spec-<NNN>`; an unreadable state holds nothing."""
    repo = r.get("repo")
    if not repo:
        return False
    if repo not in cache:
        try:
            cache[repo] = set((dispatch_state.load(repo).get("steering") or {}).get("skipped") or {})
        except (PlatformError, OSError, ValueError, AttributeError):
            cache[repo] = set()
    if not cache[repo]:
        return False
    number = (r.get("spec") or "").split("-", 1)[0]
    keys = ([f"issue-{issue['number']}"] if issue else []) + ([f"spec-{int(number):03d}"] if number.isdigit() else [])
    return any(k in cache[repo] for k in keys)


def _escalations(rows: list[dict], texts: dict | None = None) -> list[dict]:
    """Escalated runs with no newer active or done run of the same repo and spec (of a run for an issue: the same issue)
    and whose work is not already finished (`_finished`); a dispatcher unit whose `escalation.run` names another
    escalated run is left to that run's item, and so is a headless session record or any run whose parent run is listed
    (#1236). A run without a spec id or issue gets no command (nothing to try again)."""
    items = []
    escalated = {r["run_id"] for r in rows if r.get("phase") == "escalated"}
    ids = {r.get("run_id") for r in rows}
    # #1922: the escalated run a dispatcher unit names owns the item of the unit, however deep its parent chain
    # (dispatch -> headless -> ship); the two skips below must not drop each other's item
    named = {(r.get("escalation") or {}).get("run") for r in rows if r.get("kind") == "dispatch" and r.get("phase") == "escalated"
             and (r.get("escalation") or {}).get("run") in escalated - {r["run_id"]}}
    cache: dict = {}
    skipped_by_repo: dict[str, set] = {}
    for r in rows:
        if r.get("phase") != "escalated":
            continue
        issue = _issue_of(r)
        if r.get("kind") == "dispatch" and (r.get("escalation") or {}).get("run") in escalated - {r["run_id"]}:
            continue
        if r.get("parent") and (r.get("kind") == "headless" or (r["parent"] in ids and r["run_id"] not in named)):
            continue        # #1236: the session of a run (headless) or a child run stops with its parent run, whose item it is
        started = str(r.get("ended_at") or r.get("started_at") or "")
        # a newer active or done run takes the stop over; so does a newer escalated attempt of the same issue or spec (#1922)
        newer = [o for o in rows if o is not r and o.get("repo") == r.get("repo") and o.get("spec") == r.get("spec")
                 and (not issue or (_issue_of(o) or {}).get("number") == issue["number"])
                 and (o.get("active") or o.get("phase") == "done"
                      or (o.get("phase") == "escalated" and o.get("kind") != "headless" and issue
                          and str(o.get("run_id")) > str(r["run_id"])      # run ids sort by start: two attempts never replace each other
                          and o.get("run_id") != r.get("parent") and r["run_id"] != o.get("parent")
                          and (o.get("escalation") or {}).get("run") != r["run_id"]))
                 and str(o.get("started_at") or "") >= started]
        if newer or _held_by_skip(r, issue, skipped_by_repo) or _finished(r, issue, cache, texts):
            continue
        spec_id, pr = r.get("spec"), r.get("pr") or {}
        number = (spec_id or "").split("-", 1)[0]
        ref = f" pull request #{pr['number']}" if pr.get("number") else " any pull request"
        reason = (r.get("escalation") or {}).get("reason") or "run escalated"
        if r.get("kind") == "dispatch":
            command = f"gh issue edit {issue['number']} --remove-label needs-decision" if issue else f"cplat dispatch resume {spec_id}"
        elif issue:
            command = f"/component:fix #{issue['number']}"
        elif number:
            command = f"/{r.get('level') or 'component'}:ship {number}"
        else:
            command = None      # #1236: a ship run with no spec id has nothing to try again
        items.append({
            "id": f"escalation:{r['run_id']}", "kind": "escalation", "stage": r.get("stage") or "Build",
            "object": _obj("run", r.get("repo"), spec=spec_id, run_id=r["run_id"], pr=pr.get("number"), url=pr.get("url"),
                           **({"issue": issue["number"]} if issue else {}),
                           **({"shape": r["shape"]} if r.get("shape") else {})),
            "since": r.get("ended_at") or r.get("started_at") or "", "reason": reason,
            **({"cause": cause} if (cause := (r.get("escalation") or {}).get("cause")) is not None else {}),
            "command": command, "cwd_repo": (issue.get("repo") if issue else None) or r.get("repo"),
            "consequence": {"branch": f"feature/{spec_id}" if spec_id else None, "pr": pr.get("number"), "deployed": False},
            "way_back": {"text": f"Stopping keeps the branch and{ref}; nothing was deployed."}})
    return items


_GUARD_TEXT = {
    "autoMerge.routes": lambda f, p: f"route {f.get('route')}, auto-merge only for {', '.join(p['autoMerge']['routes'])}",
    "autoMerge.maxCriticality": lambda f, p: f"criticality {f.get('criticality')}, at most {p['autoMerge']['maxCriticality']}",
    "riskGate.maxFiles": lambda f, p: f"{(f.get('change') or {}).get('files')} files, at most {p['riskGate']['maxFiles']}",
    "riskGate.maxLines": lambda f, p: f"{(f.get('change') or {}).get('lines')} lines, at most {p['riskGate']['maxLines']}",
    "riskGate.regressionTest": lambda f, p: "no regression test that failed before the fix and passes after it",
    "riskGate.secondReview": lambda f, p: f"second review {(f.get('second_review') or {}).get('result') or 'missing'}",
    "window": lambda f, p: f"outside the window ({p['window']['from']} to {p['window']['to']} {p['window']['timezone']})",
}


def _why(guardrail: str, fix: dict, policy: dict, merges: int, runs_today: int) -> dict:
    if guardrail == "budget.mergesPerDay":
        text = f"{merges} merges today, at most {policy['budget']['mergesPerDay']}"
    elif guardrail == "budget.runsPerDay":
        text = f"{runs_today} runs today, at most {policy['budget']['runsPerDay']}"
    else:
        text = _GUARD_TEXT[guardrail](fix, policy)
    return {"guardrail": guardrail, "text": text}


def _ci(slug: str, number: int) -> tuple[str, bool]:
    """(`passed|failed|pending|unknown`, pull request still open); GitHub failing counts as unknown and open."""
    try:
        data = _json(["pr", "view", str(number), "-R", slug, "--json", "statusCheckRollup,state"]) or {}
    except Exception:  # noqa: BLE001
        return "unknown", True
    if str(data.get("state") or "OPEN").upper() != "OPEN":
        return "unknown", False
    checks = data.get("statusCheckRollup") or []
    bad = {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"}
    if any(str(c.get("conclusion") or c.get("state") or "").upper() in bad for c in checks):
        return "failed", True
    if any(str(c.get("status") or "COMPLETED").upper() != "COMPLETED" or c.get("state") == "PENDING" for c in checks):
        return "pending", True
    return ("passed" if checks else "unknown"), True


def _reviews(rows: list[dict], m: model.Model, gitops_slug: str | None) -> list[dict]:
    """A `review` item per engine fix whose pull request is open and waits for a person: at `propose`, or at `act`
    when the fix is outside a guardrail (AC-124.14, AC-124.17)."""
    now = runs.utcnow()
    today = runs._iso(now)[:10]
    items = []
    for r in rows:
        pr = r.get("pr") or {}
        if not r.get("engine") or r.get("kind") != "fix" or r.get("stopped") or r.get("outcome") or not pr.get("number"):
            continue
        env = next((e for e in m.environments if e.name == r.get("environment")), None)
        inst = m.instance(r.get("component") or "", r.get("environment") or "")
        if env is None or not env.autonomy:
            continue
        level = (inst.autonomy.get("effective") if inst and inst.autonomy else None) or env.autonomy["effective"]
        fix = r.get("fix") or {}
        if level not in ("propose", "act") or (fix.get("decision") or {}).get("action") == "stop":
            continue
        same = [o for o in rows if o.get("engine") and o.get("environment") == r.get("environment") and str(o.get("started_at") or "").startswith(today)]
        merges = sum(1 for o in same if o is not r and ((o.get("fix") or {}).get("decision") or {}).get("action") == "merge")
        if level == "propose":
            why = [{"guardrail": "level", "text": "level propose: a person merges every fix"}]
        else:
            names = autonomy.outside(env.autonomy, {**fix, "route": fix.get("route")}, merges_today=merges, runs_today=len(same), now=now)
            why = [_why(g, fix, env.autonomy, merges, len(same)) for g in names]
        if not why:
            continue
        ci, is_open = _ci(pr.get("repo") or (r.get("repo") or ""), pr["number"])
        if not is_open:
            continue
        repo = r.get("repo")
        reason = "; ".join(f"outside {w['guardrail']} ({w['text']})" for w in why) if level == "act" else why[0]["text"]
        items.append({
            "id": f"review:{repo}#{pr['number']}", "kind": "review", "stage": "Land",
            "object": _obj("run", repo, run_id=r["run_id"], issue=(r.get("issue") or {}).get("number"), component=r.get("component"),
                           pr=pr["number"], url=pr.get("url"), engine=r.get("engine"), environment=r.get("environment")),
            "since": r.get("started_at") or "", "reason": reason, "command": f"/system:autonomy approve {repo}#{pr['number']}",
            "cwd_repo": gitops_slug,
            "consequence": {"why": why, "level": level, "regression": fix.get("regression"), "ci": ci,
                            "second_review": fix.get("second_review"), "summary": fix.get("summary"), "merges_to": "dev"},
            "way_back": {"text": "After the merge, Undo or a revert pull request takes the change back; the issue stays linked."}})
    return items


def _prod_promotion(m: model.Model) -> str:
    """The `promote` rule of prod; a missing rule is `manual` (the default of spec 114)."""
    prod = next((e for e in m.environments if e.name == "prod"), None)
    return (prod.promotion if prod else None) or "manual"


def _staging_smoke(slug: str | None, stg: dict) -> dict:
    """The run-store record of the staging smoke that verified this cell (`{at, digest}`); {} when it cannot be read."""
    tag = stg.get("release") or stg.get("tag") or stg.get("version")
    if not slug or not tag:
        return {}
    try:
        return status._smoke(slug, tag, "staging") or {}
    except Exception:  # noqa: BLE001
        return {}


def _commit_time(slug: str | None, ref: str | None) -> str:
    """When the commit (or tag) was committed, "" when GitHub cannot say."""
    if not slug or not ref:
        return ""
    try:
        data = _json(["api", f"repos/{slug}/commits/{ref}"]) or {}
        return str(((data.get("commit") or {}).get("committer") or {}).get("date") or "")
    except Exception:  # noqa: BLE001
        return ""


def missing_prod_backups(m: model.Model, components: list[str] | None = None) -> list[dict]:
    """#861: the in-cluster databases of prod without a backup, as {resource, to}: `to` is the bucket another environment of the
    database backs up to, else `<db>-backups` (`resource backup --to` declares a bucket that does not exist yet, #860).
    #900: a database exists in prod only once a consumer runs there; the databases that the promoted `components` use count
    as prod databases too, unless system.yaml declares prod's instance external or with a backup."""
    out, instances = [], list(getattr(m, "resource_instances", None) or [])
    resources = {r.name: r for r in getattr(m, "resources", None) or []}

    def to_of(name: str) -> str:
        declared = (getattr(resources.get(name), "declared", None) or {}).values()
        other = next((o.backup["to"] for o in instances if o.resource == name and o.backup), None) \
            or next((d["backup"]["to"] for d in declared if d.get("backup")), None)
        return other or f"{name}-backups"
    for ri in instances:
        if ri.environment != "prod" or ri.type != "database" or ri.external or ri.backup:
            continue
        out.append({"resource": ri.resource, "to": to_of(ri.resource)})
    in_prod = {ri.resource for ri in instances if ri.environment == "prod"}
    uses = [u for c in getattr(m, "components", None) or [] if c.name in (components or []) for u in c.uses]
    for name in dict.fromkeys(uses):
        r = resources.get(name)
        prod = (getattr(r, "declared", None) or {}).get("prod") or {}
        if r is None or r.type != "database" or name in in_prod or prod.get("external", r.external) or prod.get("backup"):
            continue
        out.append({"resource": name, "to": to_of(name)})
    return out


_SHA = re.compile(r"sha-([0-9a-f]{7,40})")


def _release_first(name: str, slug: str | None, stg: dict, row: dict, since: str) -> dict:
    """#901: the staged build has no release tag and prod takes release tags only: the item recommends the release."""
    last = None
    if slug:
        out, _ = releases._call(["release", "view", "-R", slug, "--json", "tagName", "-q", ".tagName"])
        last = (out or "").strip() or None
    cand = row.get("release_candidate") or {}
    return {"id": f"release:{slug}:{last or 'first'}", "kind": "release", "stage": "Release",
            "object": _obj("release", slug, component=name, version=last), "since": since,
            "reason": f"{name} {stg['version']} is verified in staging; prod takes release tags only",
            "command": "/component:release", "cwd_repo": slug,
            "consequence": {"changes": cand.get("subjects") or [f"the staged build {stg['version']} of {name}"], "since_tag": last, "next_version": cand.get("version"), "env": "prod"},
            "way_back": None}


def _promotions(rows: list[dict], repo_of: dict[str, str], prod_promotion: str = "manual",
                missing_backups: list[dict] | dict[str, list[dict]] | None = None) -> list[dict]:
    """A promote item exists only where prod waits for a person (`manual`); otherwise the rule promotes by itself.
    `missing_backups` is one list for every component or a list per component name (#900).
    #901: prod takes release tags only: the item names the release tag of the staged build, or recommends the release."""
    if prod_promotion != "manual":
        return []
    items = []
    for row in rows:
        cells = row.get("cells") or {}
        stg, prod = cells.get("staging"), cells.get("prod")
        if not stg or stg.get("state") != "verified" or not stg.get("version"):
            continue
        if prod and prod.get("version") == stg["version"]:
            continue
        name, slug, to = row["component"], repo_of.get(row["component"]), stg["version"]
        missing = (missing_backups.get(name) or [] if isinstance(missing_backups, dict) else missing_backups) or []
        verified = _staging_smoke(slug, stg)
        since = verified.get("at") or _commit_time(slug, stg.get("release") or stg.get("tag")) or runs._iso(runs.utcnow())
        if not stg.get("release"):
            sha = _SHA.fullmatch(str(stg.get("tag") or to))
            tag = releases.tag_of(slug, sha.group(1)) if slug and sha else None
            if tag is None:
                items.append(_release_first(name, slug, stg, row, since))
                continue
            to = tag
        if prod and str(prod.get("version") or "").lstrip("v") == to.lstrip("v"):
            continue
        frm = (prod or {}).get("version") or (releases.previous_release(slug, to) if slug else None)
        between = releases.between(slug, frm, to) if slug and frm else {}
        migrations = between.get("migrations") or []
        digest = stg.get("digest")
        verified_digest = verified.get("digest") or digest   # the cell is `verified`: without a readable record, its own digest was
        bad = [Path(m["file"]).name for m in migrations if not m.get("additive")]
        items.append({
            "id": f"promote:{name}:{to}", "kind": "promote", "stage": "Prod",
            "object": _obj("release", slug, component=name, version=to), "since": since,
            "reason": f"{to} is verified in staging; prod runs {frm or 'nothing'}",
            "command": f"/instance:promote {name} --to prod --version {to}", "cwd_repo": slug,
            "consequence": {"from": frm, "to": to, "specs": between.get("specs") or [], "criteria": between.get("criteria"),
                            "commits": between.get("commits"), "migrations": migrations, "digest": digest,
                            "verified_digest": verified_digest, "digest_matches": digest is not None and digest == verified_digest,
                            "env": "prod", "missing_backups": list(missing)},
            "way_back": {"command": f"/instance:promote {name} --to prod --version {frm}" if frm else None,
                         "warning": (f"migration {', '.join(bad)} is not additive" if bad else None)}})
    return items


def _section_text(body: str, heading: str) -> str:
    m = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\n_Filed automatically|\Z)", body, re.M | re.S)
    return m.group(1).strip() if m else ""


def _fact(text: str, key: str) -> str:
    m = re.search(rf"^- {re.escape(key)}: *(.*)$", text, re.M)
    return m.group(1).strip() if m else ""


def _last_error(evidence: str) -> str:
    lines = [ln.strip() for ln in evidence.splitlines() if ln.strip() and not ln.strip().startswith("`")]
    return lines[-1] if lines and lines[-1] != "(none)" else ""


def triage_detail(names: set[str], body: str) -> dict:
    """The failing check or test, criterion, last error and diagnosis of an alert (spec 092) or smoke-failure (spec 091)
    issue body; `{}` when the body has none of them."""
    body = body or ""
    out: dict[str, str] = {}
    if "smoke-failure" in names:
        smoke = _section_text(body, "Smoke")
        tests = re.findall(r"^\s+- (\S.*)$", smoke.split("- failing tests:", 1)[-1], re.M) if "- failing tests:" in smoke else []
        out["test"] = ", ".join(tests)
        out["criterion"] = ", ".join(dict.fromkeys(re.findall(r"AC-\d+\.\d+", " ".join(tests) + " " + _section_text(body, "Reason"))))
        out["error"] = _last_error(_section_text(body, "Evidence"))
        klass = _fact(smoke, "failure class")
        out["diagnosis"] = f"failure class {klass}" if klass and klass != "unknown" else _section_text(body, "Reason")
    elif "alert" in names:
        alert = _section_text(body, "Alert")
        out["check"] = _fact(alert, "alert")
        out["error"] = _section_text(body, "Summary") if _section_text(body, "Summary") != "(none)" else ""
        where = ", ".join(x for x in (_fact(alert, "severity"), _fact(alert, "environment"), _fact(alert, "service")) if x)
        out["diagnosis"] = f"alert firing ({where})" if where else ""
    return {k: v for k, v in out.items() if v}


def _engine_of(names) -> str | None:
    """The engine named by an `engine:<name>` label."""
    return next((n[len("engine:"):] for n in sorted(n for n in names if n) if n.startswith("engine:")), None)


def _triage(slug: str, all_triage: bool = False) -> list[dict]:
    """The open `triage` issues of a repo with an alert, smoke-failure or signal label; every one with `all_triage`."""
    issues = _json(["issue", "list", "-R", slug, "--state", "open", "--label", "triage",
                    "--json", "number,title,createdAt,url,labels,body"]) or []
    items = []
    for i in issues:
        names = {(x.get("name") if isinstance(x, dict) else x) for x in i.get("labels") or []}
        if "triage" not in names or not (all_triage or names & TRIAGE_LABELS):
            continue
        extra: dict = {}
        detail = triage_detail(names, i.get("body") or "")
        if "signal" in names:
            extra["engine"] = _engine_of(names)
            detail = {**detail, "signal": engine_issue.parse(i.get("body") or "", sorted(names))}
        items.append({"id": f"triage:{slug}:{i['number']}", "kind": "triage", "stage": "Issue",
                      "object": _obj("issue", slug, issue=i["number"], url=i.get("url"), detail=detail, **extra), "since": i.get("createdAt") or "",
                      "reason": f"{i.get('title') or 'issue'} (not routed yet)", "command": f"/issue:triage {i['number']}",
                      "cwd_repo": slug, "consequence": None, "way_back": None})
    return items


def _issues(slug: str, since_days: int) -> list[dict]:
    """Open issues of one repo without the `tracked` label, and closed ones of the last `since_days` days (the Board's
    Issue column and the Done view): `{repo, number, title, labels, state, created_at, closed_at, url}`."""
    cutoff = (runs.utcnow() - datetime.timedelta(days=since_days)).strftime("%Y-%m-%d")
    out = []
    for state, extra in (("open", []), ("closed", ["--search", f"closed:>={cutoff}"])):
        rows = _json(["issue", "list", "-R", slug, "--state", state, "--limit", "200", *extra,
                      "--json", "number,title,labels,createdAt,closedAt,url,body"]) or []
        for i in rows:
            names = [(x.get("name") if isinstance(x, dict) else str(x)) for x in i.get("labels") or []]
            if "tracked" in names:
                continue
            out.append({"repo": slug, "number": i.get("number"), "title": i.get("title") or "", "labels": names, "state": state,
                        "created_at": i.get("createdAt") or "", "closed_at": i.get("closedAt") or None, "url": i.get("url") or "",
                        "engine": _engine_of(names), "signal": engine_issue.parse(i.get("body") or "", names)})
    return out


def _releases(components: dict[str, str], since_days: int) -> list[dict]:
    """The releases of the components' repos published within `since_days`: `{repo, component, tag, published_at, url}`."""
    cutoff = (runs.utcnow() - datetime.timedelta(days=since_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for name, repo in components.items():
        for r in _json(["release", "list", "-R", repo, "--json", "tagName,publishedAt"]) or []:   # gh has no `url` field here
            at = r.get("publishedAt") or ""
            if r.get("tagName") and at and at >= cutoff:
                out.append({"repo": repo, "component": name, "tag": r["tagName"], "published_at": at,
                            "url": f"{core.web_url(repo)}/releases/tag/{r['tagName']}"})
    return sorted(out, key=lambda r: r["published_at"], reverse=True)


PROMOTION_BRANCH = re.compile(r"^promote/.+-prod$")      # the branch `instance promote --to prod` opens its pull request from
_PIN = re.compile(r"^- ([\w.-]+): `([^`]+)`", re.MULTILINE)


def open_promotions(slug: str | None) -> list[dict]:
    """#1167: a `review` item per open prod promotion pull request of the gitops repo `slug`: the platform leaves it for a
    person to review and merge (`instance promote --to prod` never merges it). The item names what the pull request pins,
    its CI and gate evidence, its link and the merge command."""
    if not slug:
        return []
    prs = _json(["pr", "list", "-R", slug, "--state", "open", "--json", "number,title,url,headRefName,createdAt,body,isDraft"]) or []
    items = []
    for pr in prs:
        if not isinstance(pr, dict) or pr.get("isDraft") or not PROMOTION_BRANCH.match(str(pr.get("headRefName") or "")):
            continue
        n, body = pr["number"], str(pr.get("body") or "")
        pins = dict(_PIN.findall(body))
        ci, is_open = _ci(slug, n)
        if not is_open:
            continue
        shown = ", ".join(f"{c} {t.lstrip('v')}" for c, t in pins.items())
        items.append({
            "id": f"review:{slug}#{n}", "kind": "review", "stage": "Prod",
            "object": _obj("pr", slug, pr=n, url=pr.get("url"), component=", ".join(pins) or None),
            "since": str(pr.get("createdAt") or ""),
            "reason": f"the prod promotion{' of ' + shown if shown else ''} is open (PR #{n}) and waits for your review and merge",
            "command": f"gh pr merge {n} -R {slug} --squash --delete-branch", "cwd_repo": slug,
            "consequence": {"promotion": True, "env": "prod", "pins": pins, "ci": ci, "evidence": "## Evidence" in body,
                            "title": pr.get("title"), "url": pr.get("url")},
            "way_back": {"text": "After the merge, a revert pull request takes prod back; Argo CD converges."}})
    return items


def pinned_by(prs: list[dict], component: str, version: str | None) -> dict | None:
    """The open promotion item (of `open_promotions`) that pins `component` at `version` (with or without the `v`)."""
    want = str(version or "").lstrip("v")
    return next((i for i in prs if want and str((i["consequence"]["pins"] or {}).get(component, "")).lstrip("v") == want), None)


def _without_opened(items: list[dict], prs: list[dict]) -> list[dict]:
    """#1167: a promote item whose promotion pull request is open already: its review item replaces it, so nothing recommends
    opening a second pull request."""
    return [i for i in items if not (i.get("kind") == "promote" and pinned_by(prs, (i.get("object") or {}).get("component") or "",
                                                                                (i.get("object") or {}).get("version")))]


def _dispatch_items(repos: list[str], src: _Sources) -> list[dict]:
    """The `budget` and `stuck` items the dispatchers wrote (`dispatch/*/needs.json`) for these repos."""
    items = []
    for path in dispatch_state.needs_files():
        try:
            doc = json.loads(path.read_text())
            found = doc.get("items") if isinstance(doc, dict) else None
            items += [i for i in found or [] if isinstance(i, dict) and (i.get("object") or {}).get("repo") in repos]
        except (OSError, ValueError, AttributeError) as e:
            src.fail("dispatcher", f"{path}: {e}", ["budget", "stuck"])
    return items


def _hold_items(repos: list[str], src: _Sources) -> list[dict]:
    """The `hold` items of the caller holds of these repos (spec 264), built from the dispatcher's steering state."""
    import dispatch_hold    # here: dispatch_hold imports dispatch_notify, which imports this module
    try:
        return dispatch_hold.items_for(repos)
    except (OSError, ValueError, AttributeError) as e:
        src.fail("dispatcher", f"caller holds: {e}", ["hold"])
        return []


def _has_holds(repo_dir: Path) -> bool:
    import dispatch_hold
    try:
        return dispatch_hold.has_holds(dispatch_state.slug_of(repo_dir))
    except (PlatformError, OSError, ValueError, AttributeError):
        return False


def collect_repo(repo_dir: Path) -> dict:
    """The needs document of one repo without a system (spec 167): its drafts, escalations, every `triage` issue, and the
    `budget` and `stuck` items of its dispatcher."""
    slug = dispatch_state.slug_of(repo_dir)
    src, items = _Sources(), []
    done: list[dict] = []
    # the runs, the drafts and the triage issues ask GitHub on their own: asked at once (as `collect` does)
    with runlist.shared_reads(), ThreadPoolExecutor(max_workers=8) as pool:
        rows_f = pool.submit(lambda: runlist.collect(30, repo=slug)["runs"])
        drafts_f = pool.submit(_drafts, slug)
        triage_f = pool.submit(_triage, slug, all_triage=True)
        drafts: list[dict] = []
        try:
            drafts = drafts_f.result()          # first: the escalations read the spec texts it read
        except Exception as e:  # noqa: BLE001
            src.fail("github", e, ["approve", "answer"])
        try:
            rows = rows_f.result()
            done = [r for r in rows if r.get("phase") == "done"]
            items += frozen_need.group(_escalations(rows, {slug: texts} if (texts := _MAIN_TEXTS.pop(slug, None)) is not None else None), rows)
        except Exception as e:  # noqa: BLE001
            src.fail("runs", e, ["escalation"])
        try:
            items += [_draft_item(d, None, done) for d in drafts]
        except Exception as e:  # noqa: BLE001
            src.fail("github", e, ["approve", "answer"])
        try:
            items += triage_f.result()
        except Exception as e:  # noqa: BLE001
            src.fail("github", e, ["triage"])
    items += _dispatch_items([slug], src)
    items += _hold_items([slug], src)
    items.sort(key=lambda i: i["since"] or "")
    return {"schema": SCHEMA, "system": slug.rsplit("/", 1)[-1], "read_at": runs._iso(runs.utcnow()), "items": items,
            "issues": [], "releases": [], "unavailable": src.listing()}


def collect(repo_dir: Path, system: str | None = None, since_days: int = 90) -> dict:
    """The needs document (schema 1); sources that fail are listed under `unavailable`. `issues` lists the untracked
    issues of the system's repos (open, and closed within `since_days`). Without a system but with a dispatcher policy
    file the document is that of the repo (`collect_repo`). gh reaches the host of origin, a GitHub Enterprise one too (#1348)."""
    with core.origin_gh_host(repo_dir):
        return _collect(repo_dir, system, since_days)


def _collect(repo_dir: Path, system: str | None, since_days: int) -> dict:
    try:
        app_dir = find_system(repo_dir, system)
    except PlatformError as e:
        if system is None and str(e).startswith("no applications/<system>/system.yaml") and \
                ((repo_dir / dispatch_policy.FILE).is_file() or _has_holds(repo_dir)):
            return collect_repo(repo_dir)
        raise
    m = model.load_dir(app_dir)
    gitops_slug, repos = _repos(repo_dir, m)
    src, items, issues = _Sources(), [], []
    components = {c.name: c.repo for c in m.components if c.repo}
    # J20-1: every source asks GitHub or the cluster on its own, so they are asked at once, not one after the other
    with runlist.shared_reads(), ThreadPoolExecutor(max_workers=8) as pool:
        rows_f = pool.submit(lambda: runlist.collect(30, repos=set(repos))["runs"])
        per_repo = [(pool.submit(_drafts, slug), pool.submit(_triage, slug), pool.submit(_issues, slug, since_days)) for slug in repos]
        status_f = pool.submit(status.collect, repo_dir, system, None)
        releases_f = pool.submit(_releases, components, since_days)
        opened_f = pool.submit(open_promotions, gitops_slug)
        done: list[dict] = []
        try:
            rows = rows_f.result()
            done = [r for r in rows if r.get("phase") == "done"]
            items += frozen_need.group(_escalations(rows), rows)
            items += _reviews(rows, m, gitops_slug)
        except Exception as e:  # noqa: BLE001
            src.fail("runs", e, ["escalation"])
        for drafts_f, triage_f, issues_f in per_repo:
            try:
                items += [_draft_item(d, gitops_slug, done) for d in drafts_f.result()]
            except Exception as e:  # noqa: BLE001
                src.fail("github", e, ["approve", "answer"])
            try:
                items += triage_f.result()
            except Exception as e:  # noqa: BLE001
                src.fail("github", e, ["triage"])
            try:
                issues += issues_f.result()
            except Exception as e:  # noqa: BLE001
                src.fail("github", e, ["issues"])
        try:
            _, _, status_rows, _ = status_f.result()
            items += _promotions(status_rows, components, _prod_promotion(m), {c: missing_prod_backups(m, [c]) for c in components})
        except Exception as e:  # noqa: BLE001
            src.fail("cluster", e, ["promote"])
        try:
            opened = opened_f.result()
            items = _without_opened(items, opened) + opened
        except Exception as e:  # noqa: BLE001
            src.fail("github", e, ["review"])
        items += _dispatch_items(repos, src)
        items += _hold_items(repos, src)
        releases: list[dict] = []
        try:
            releases = releases_f.result()
        except Exception as e:  # noqa: BLE001
            src.fail("github", e, ["releases"])
    items.sort(key=lambda i: i["since"] or "")
    return {"schema": SCHEMA, "system": app_dir.name, "read_at": runs._iso(runs.utcnow()), "items": items,
            "issues": issues, "releases": releases, "unavailable": src.listing()}


def _what(item: dict) -> str:
    """`<item>: ` for a hold (`#<N>` or the spec directory), nothing for any other kind."""
    if item.get("kind") != "hold":
        return ""
    obj = item.get("object") or {}
    return f"{'#' + str(obj['issue']) if obj.get('issue') else obj.get('spec')}: "


def render(doc: dict) -> str:
    """One line per item, then the count."""
    lines = []
    for i in doc["items"]:
        lines.append(f"{i['kind']:<10} {i['stage']:<8} {_what(i)}{i['reason']}" + (f" (cause {i['cause']})" if i.get("cause") else "")
                     + f"  [{i['command']}]")
        lines += [f"  question {q['key']}: {(q.get('text') if q.get('person_only') else q.get('reason') or q.get('text')) or ''}" + (" (answered)" if q.get("answered") else "")
                  for q in i.get("questions") or []]
    lines.append(f"{len(doc['items'])} item{'s' if len(doc['items']) != 1 else ''} need you")
    lines += [f"unavailable: {u['source']}: {u['error']} (hides {', '.join(u['kinds'])})" for u in doc["unavailable"]]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cplat needs", description="List the open decision points of a system (spec 122).")
    p.add_argument("--json", action="store_true")
    p.add_argument("--repo-dir", default=".", metavar="DIR", help="a system repo clone (default .)")
    p.add_argument("--system", metavar="NAME")
    p.add_argument("--since", type=int, default=90, metavar="DAYS", help="closed issues of the last DAYS days (default 90)")
    return p


def main(argv: list[str]) -> int:
    try:
        ns = build_parser().parse_args(argv)
    except SystemExit as e:
        return 1 if e.code else 0
    doc = collect(Path(ns.repo_dir), ns.system, ns.since)
    print(json.dumps(doc, indent=2) if ns.json else render(doc))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
