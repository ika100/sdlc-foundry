"""`instance rollback`: pin components of one environment back to the version it ran before, as one PR (spec 256)."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import gitops
import model
import pinhistory
import registry
import rollback_gates as gates
from core import PlatformError, Report, run

_REPO: Path | None = None   # the checkout `gh` runs in (set by main; tests replace `gh`)


def gh(args: list[str]) -> str:
    """`gh` wrapper (tests replace this)."""
    return run(["gh", *args], cwd=_REPO).stdout


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cplat instance rollback", description=__doc__)
    p.add_argument("items", nargs="+", metavar="component", help="the components to roll back")
    p.add_argument("--env", required=True, help="the environment: " + ", ".join(model.ENVIRONMENTS))
    p.add_argument("--to", help="an older version the environment ran (one component only); default: the one before the current")
    p.add_argument("--reason", help="why (at least three words; required for staging and prod)")
    p.add_argument("--confirm", help="`prod`: the person said yes to a production rollback")
    p.add_argument("--system", dest="app", help="the system (applications/<name>) when the repo holds several")
    p.add_argument("--repo-dir", default=".")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    return p


@dataclass
class Plan:
    component: str
    image: str
    current: str
    previous: str
    set_by: dict
    digest_check: str | None = None
    warnings: list[str] = field(default_factory=list)
    level: str = "observe"
    pin_dir: str = ""


def _open_pr_urls(env: str, paths: dict[str, str]) -> dict[str, str]:
    """{component: url} of an open PR that changes the component's pin file in `env` (found by its files, not its branch)."""
    raw = json.loads(gh(["pr", "list", "--state", "open", "--json", "number,url,files", "--limit", "100"]) or "[]")
    found: dict[str, str] = {}
    for pr in raw if isinstance(raw, list) else []:
        files = {str(f.get("path")) for f in pr.get("files") or [] if isinstance(f, dict)}
        for c, path in paths.items():
            if path in files and c not in found:
                found[c] = str(pr.get("url"))
    return found


def _set_by(repo_slug: str | None, change: pinhistory.PinChange) -> dict:
    """The merged PR that set the current version; else `(#n)` of the commit subject; else the commit itself."""
    pr = None
    if repo_slug:
        try:
            pulls = json.loads(gh(["api", f"repos/{repo_slug}/commits/{change.commit}/pulls"]) or "[]")
        except (PlatformError, ValueError):
            pulls = []
        pr = next((p for p in pulls if isinstance(p, dict) and p.get("number")), None) if isinstance(pulls, list) else None
    if pr:
        return {"pr": int(pr["number"]), "title": str(pr.get("title") or change.subject), "commit": change.commit}
    if m := re.search(r"\(#(\d+)\)", change.subject):
        return {"pr": int(m.group(1)), "title": change.subject, "commit": change.commit}
    return {"pr": None, "title": change.subject, "commit": change.commit}


def _repo_slug() -> str | None:
    try:
        return str(json.loads(gh(["repo", "view", "--json", "nameWithOwner"]) or "{}").get("nameWithOwner") or "") or None
    except (PlatformError, ValueError):
        return None


def _history_problem(c: str, env: str, to: str | None, current: str, h: list[pinhistory.PinChange]) -> tuple[str | None, PlatformError | None]:
    """(target, None) or (None, the refusal) from the pin history of `c` in `env`."""
    ran = pinhistory.ran(h)
    if len(ran) < 2:
        return None, PlatformError(f"{env} never ran another version of {c}")
    if h[0].tag != current:
        return None, PlatformError(f"{c} in {env}: the pin {current} is not the newest value of its history ({h[0].tag})",
                                   hint="merge or close the open change to the pin first")
    if to:
        if to.startswith("v") and to[1:] in ran:
            to = to[1:]
        if to == current:
            return None, PlatformError(f"--to {to}: {c} in {env} already runs {to}")
        if to not in ran:
            return None, PlatformError(f"--to {to}: {env} never ran {to} of {c}", hint="versions it ran: " + ", ".join(sorted(ran)))
        return to, None
    target = pinhistory.previous(h)
    if target is None:
        return None, PlatformError(f"{c} in {env}: every earlier version was rolled back from; pick one with --to",
                                   hint="versions it ran: " + ", ".join(sorted(ran)))
    return target, None


def main(argv: list[str]) -> int:
    global _REPO
    ns = build_parser().parse_args(argv)
    env = ns.env
    names = list(dict.fromkeys(ns.items))
    if env not in model.ENVIRONMENTS:
        raise PlatformError(f"unknown environment '{env}' (environments: {', '.join(model.ENVIRONMENTS)})")
    if problem := gates.confirm_problem(env, ns.confirm):
        raise PlatformError(problem)
    if ns.to and len(names) > 1:
        raise PlatformError("--to names the version of one component")
    repo = Path(ns.repo_dir).resolve()
    _REPO = repo
    gitops.say_sync(repo, pr=not ns.dry_run)
    app_dir = gitops.find_app(repo, ns.app)
    if not ns.dry_run:
        gitops.require_clean(repo)
    m = model.load_dir(app_dir)

    plans: list[Plan] = []
    paths: dict[str, str] = {}
    for c in names:
        comp = m.component(c)
        if comp is None:
            raise PlatformError(f"{c} is not a component of {m.system}", hint="components: " + ", ".join(x.name for x in m.components))
        if m.instance(c, env) is None:
            raise PlatformError(f"{c} has no instance in {env}")
        paths[c] = (app_dir / model.pin_path(env, c)).relative_to(repo).as_posix()
    for c, url in _open_pr_urls(env, paths).items():
        raise PlatformError(f"an open pull request changes {c}'s pin in {env}: {url}")

    slug = _repo_slug()
    _, data = gitops.load(app_dir)
    for c in names:
        comp = m.component(c)
        inst = m.instance(c, env)
        current = model.read_pin(app_dir, env, c)
        h = pinhistory.changes(repo, app_dir, env, c)
        target, refusal = _history_problem(c, env, ns.to, current, h)
        if refusal or target is None:
            raise refusal or PlatformError(f"{env} never ran another version of {c}")
        if registry.digests(comp.image, [target]).get(target) is None:
            raise PlatformError(f"image {comp.image}:{target} is no longer in the registry")
        databases = [r.name for r in m.resources if r.type == "database" and r.name in comp.uses]
        entry = gitops.components_of(data).get(c)
        migrate = bool(entry.get("migrate")) if hasattr(entry, "get") else False
        plan = Plan(c, comp.image, current, target, _set_by(slug, h[0]), level=str((inst.autonomy or {}).get("effective") or "observe"),
                    warnings=gates.db_warnings(c, target, databases, migrate), pin_dir=str(Path(paths[c]).parent.as_posix()))
        if env == "prod" and (span := pinhistory.ran_between(h, target)):
            plan.digest_check = gates.digest_line(target, *span)
        plans.append(plan)

    problem = (gates.autonomy_problem(env, {p.component: p.level for p in plans}, gates.unattended(os.environ), ns.dry_run, names)
               or gates.reason_problem(env, ns.reason, ns.dry_run))
    if problem:
        raise PlatformError(problem)

    pairs = [(p.component, p.current, p.previous) for p in plans]
    confirm_needed = env == "prod" and ns.confirm != "prod"
    warnings = [w for p in plans for w in p.warnings]
    r = Report(title=f"rollback {', '.join(names)}: {env} ({app_dir.name})")
    lines: list[str] = []
    for p in plans:
        lines.append(f"{p.component}: {env} {p.current} → {p.previous} (rollback)")
        by = p.set_by
        lines.append(f"{p.component}: current {p.current} set by PR #{by['pr']}: {by['title']}" if by["pr"] is not None
                     else f"{p.component}: current {p.current} set by commit {by['commit'][:7]}: {by['title']}")
        if p.digest_check:
            lines.append(p.digest_check)
        lines += p.warnings
    if env == "dev":
        lines.append(gates.DEV_LINE)
    if ns.reason:
        lines.append(f"reason: {ns.reason}")
    r.will_do += lines
    r.will_do.append(f"[outward] open a pull request (branch {gates.branch(names, env)})")
    r.data.update({
        "environment": env,
        "rollbacks": [{"component": p.component, "current": p.current, "previous": p.previous, "set_by": p.set_by,
                       "digest_check": p.digest_check.removeprefix("digest check ") if p.digest_check else None} for p in plans],
        "warnings": warnings, "reason": ns.reason, "confirm_needed": confirm_needed,
    })
    if ns.dry_run:
        r.emit(True, ns.json)
        return 0
    if confirm_needed:
        r.emit(True, ns.json)
        about = gates.about_line(pairs)
        print(about, file=sys.stderr if ns.json else sys.stdout, flush=True)
        return 1

    for p in plans:
        model.write_pin(app_dir, env, p.component, p.previous)
    try:
        gitops.render(repo)
        # the pin is part of the engine model of its environment (spec 226, AC-226.4): that ConfigMap changes with it
        engine = (app_dir / "engine" / env).relative_to(repo).as_posix() + "/"
        extra = [ch for ch in gitops.rendered_changes(repo)
                 if not ch.startswith(engine) and not any(ch.startswith(p.pin_dir + "/") for p in plans)]
        if extra:
            raise PlatformError(f"the render changed more than the pins being rolled back: {', '.join(extra)}",
                                hint="run scripts/render.py on main and merge its result first")
    except PlatformError:
        gitops.discard_changes(repo)
        raise
    r.did += lines
    body = gates.body([(p.component, p.previous, p.current, p.set_by["pr"], p.set_by["title"]) for p in plans], env, ns.reason,
                      [p.digest_check for p in plans if p.digest_check], warnings, dev=env == "dev")
    url = gitops.open_pr(repo, gates.branch(names, env), gates.title(pairs, env), body)
    r.did.append("opened " + url)
    r.data["pr"] = url
    r.next_steps.append("a person reviews and merges; the PR is never merged by cplat" if env == "prod"
                        else f"review and merge; Argo rolls {env} after the merge")
    r.undo += [f"cplat instance rollback {p.component} --env {env} --to {p.current}" for p in plans]
    r.emit(False, ns.json)
    return 0
