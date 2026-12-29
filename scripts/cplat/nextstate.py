"""`cplat next` state (spec 192): every source the screen and the questions read, collected read-only.

Public API:
- `collect(repo_dir) -> state`: the `needs` items of the repo or system, release items, running work, the parked count,
  the notification channels, the notified age of each item and the size estimates. Each source is read in its own `try`;
  a failing one, or one without an answer within `SOURCE_SECONDS` (20 s; `TOTAL_SECONDS` = 60 s for all, spec 203; then
  `state["abandoned"]` is true and the caller ends the process with its `hard_exit`), is listed under
  `state["unavailable"]` (`{source, error, kinds}`), never raised. #1480: a github read that failed or timed out is
  asked once more while the total deadline leaves time. Nothing here writes: no
  `gh` writing verb, no state file, no run record, no claim.
- `groups(state, later) -> (group, shown, also, later_count)`: the group that is shown (`stopped`, `specs`, `issues`,
  `build`, `ship`, `release` or None), its items oldest first, the count per kind of every other waiting item not put off (in
  group order), and how many items `later` puts off. #1350: while a stopped run is put off (`deferred_stops`), its build
  is unfinished: `held(state, later)` lists the release and promote items held back, which `groups` neither shows nor counts.
- Spec 193: `state["build"]` is the `nextbuild.collect` document (queue, running build, flow, deploy step; None when none
  exists); the `build:<repo>` item (kind `build`) waits while a queue is ready and nothing builds; stopped items carry `stop`;
  release items of every component shape carry `consequence.sections`; a deployable repo lists only the item of its
  `deploy.step` (staging promote, release, prod promote).
- #891: a `ship` item (group `ship`, step Build, `/component:ship <n>`) per approved spec of a component repo that nothing
  runs, queues or stopped; a first-parent commit that changes only `docs/specs/` is no release change.
- #921: in a gitops repo the `ship` item of an approved system spec recommends `/system:plan <n>` (no `docs/plan/<id>.md`)
  or `/system:ship <n>` (planned, no system ship run, or a stopped one to resume).
- #1225: when the repo, runs, github or dispatcher source failed or timed out, no deploy-step item (promote, release step)
  and no `ship` item is derived from the partial state.
- Spec 252: a `follow-up` item (group `stopped`) per release follow-up PR whose background waiter ended without a merge
  (`sysrelease_waiter.next_items`); its command runs `cplat pr wait <url> --merge` again. Putting it off holds nothing back.
- Spec 254: a `spec-land` item (group `stopped`) per spec PR whose background land did not merge
  (`spec_land_bg.next_items`); its command runs `cplat spec land <id>`, then `/component:ship <n>` resumes. An `escalation`
  item of the same spec is dropped (one stopped item per spec), so no `ship` item follows it either.
- `plain(text)`: the plain words of the screen (no dispatcher, slot, unit, claim, escalation or held).
- `what(item)`, `size_of(criteria)`, `assumption_of(text)`: item descriptions the screen and the questions share.

State: `{repo, shape, system, items, running, slots, parked, channels, estimates, unavailable}`. An item is a needs item
plus `group`, `what`, `notified_at`, `waiting_minutes` and, for `answer` and `approve`, a `draft` dict (`spec`, `title`,
`tracks`, `criteria`, `size`, `assumptions`, `questions`, `problem`, `pr`, `url`). A release item (`kind: release`) has
`consequence.changes` (titles) and `consequence.since_tag`. A running entry is `{what, step, bar_step, spec, issue}`.
Git goes through the module-level `git(repo, *args)`, the clock through `notify.now`.
"""
from __future__ import annotations

import datetime
import json
import re
import statistics
import threading
import time
from pathlib import Path

import comprelease
import dispatch_policy
import dispatch_state
import dispatch_notify
import dispatch_view
import needs
import nextbuild
import onesession_state
import notify
import notify_config
import runlist
import runs
import shapecmd
import spec as specmod
import stages
import tokens
import core
from core import run

SOURCE_SECONDS = 20
TOTAL_SECONDS = 60
PARTIAL_SOURCES = ("repo", "runs", "github", "dispatcher")   # #1225: without them the derived items are not shown
GROUPS = ("stopped", "specs", "issues", "build", "ship", "release")
GROUP_OF = {"escalation": "stopped", "stuck": "stopped", "budget": "stopped", "token": "stopped", "deploy": "stopped", "follow-up": "stopped", "spec-land": "stopped", "hold": "stopped", "answer": "specs", "approve": "specs",
            "triage": "issues", "build": "build", "ship": "ship", "release": "release", "promote": "release", "review": "release"}
HELD_KINDS = ("release", "promote")   # #1350: wait while a stopped run is put off
KINDS = ("escalation", "stuck", "budget", "token", "deploy", "follow-up", "spec-land", "hold", "answer", "approve", "triage", "build", "ship", "release", "promote", "review")
MIN_COMPARABLE = 3
PROBLEM_LIMIT = 600
ASSUMPTION_LIMIT = 120
NOT_RELEASED_HERE = ("system", "cluster-gitops")   # every other shape is a component with a release step (spec 193, A9)
CHANNELS = ("desktop", "github", "slack", "email")
SPEC_DOCS = "docs/specs/"
_STEP = {"plan": "planning", "build": "building", "red-tests": "testing", "tests": "testing", "review": "review",
         "verify": "review", "pr": "landing", "land": "landing", "landing": "landing", "deploy": "deploying",
         "staging": "in staging"}
_STAGE = {"plan": "Plan", "pr": "Land", "land": "Land", "landing": "Land", "deploy": "Dev", "staging": "Staging"}
_UNITS = {"escalated": "stopped", "escalation": "stop", "escalate": "stop", "escalates": "stops", "escalating": "stopping"}


def git(repo: Path | str, *args: str) -> str:
    """`git -C repo args`, "" on failure (tests replace this)."""
    r = run(["git", "-C", str(repo), *args], check=False)
    return r.stdout.strip() if r.returncode == 0 else ""


# ---------------- plain words and descriptions ----------------

def _keep_case(old: str, new: str) -> str:
    return new[:1].upper() + new[1:] if old[:1].isupper() else new


def plain(text: str) -> str:
    """The plain words of the screen: whole words, any case; JSON keys and ids keep their names."""
    def esc(m: re.Match) -> str:
        return _keep_case(m.group(0), _UNITS.get(m.group(0).lower(), "stopped"))
    text = re.sub(r"\bescalat\w*", esc, text, flags=re.I)
    for pattern, new in ((r"\bdispatchers?\b", "run queue"), (r"\bslots\b", "places"), (r"\bslot\b", "place"),
                         (r"\bunits\b", "runs"), (r"\bunit\b", "run"), (r"\bclaim\w*", "lock"), (r"\bheld\b", "waiting")):
        text = re.sub(pattern, lambda m, n=new: _keep_case(m.group(0), n), text, flags=re.I)
    return text


def size_of(criteria: int) -> str:
    """Active criteria 1-4 small, 5-8 medium, 9 and more large (0 counts as small)."""
    return "small" if criteria <= 4 else "medium" if criteria <= 8 else "large"


def assumption_of(text: str) -> str:
    """An assumption as the screen shows it: the `**A<n>**` marker and the ` (other option...)` tail removed, 120 characters."""
    text = re.sub(r"^\*\*A\d+\*\*\s*", "", text.strip())
    text = re.sub(r"\s*\(other options?\b.*\)\s*$", "", text, flags=re.I).strip()
    return text if len(text) <= ASSUMPTION_LIMIT else text[:ASSUMPTION_LIMIT - 1].rstrip() + "…"


def _title_of(spec_id: str | None, titles: dict[str, str]) -> str:
    if not spec_id:
        return ""
    number = spec_id.split("-", 1)[0]
    title = titles.get(spec_id)
    return f"{title} (spec {number})" if title else f"spec {number}"


def what(item: dict, titles: dict[str, str] | None = None) -> str:
    """One phrase for an item: a spec title, an issue title, `a fix for #N`, `<component> <version>`."""
    titles, kind, obj = titles or {}, item.get("kind"), item.get("object") or {}
    if kind in ("answer", "approve"):
        return (item.get("draft") or {}).get("title") or _title_of(obj.get("spec"), titles)
    if kind == "triage":
        return re.sub(r"\s*\(not routed yet\)$", "", item.get("reason") or "") or f"issue #{obj.get('issue')}"
    if kind == "budget":
        return "the daily budget"
    if kind == "token":
        import tokens
        return tokens.canon(obj.get("secret"))
    if kind == "follow-up":
        return item.get("what") or "a release follow-up"
    if kind == "hold":
        if obj.get("type") == "issue" or (obj.get("issue") and not obj.get("spec")):
            return f"issue #{obj.get('issue')}"
        return _title_of(obj.get("spec"), titles)
    if kind == "build":
        return "the run queue"
    if kind == "release":
        return "a release"
    if kind in ("promote", "deploy"):
        return f"{obj.get('component')} {obj.get('version')}".strip()
    if kind == "review" and (item.get("consequence") or {}).get("promotion"):     # #1167
        pins = (item.get("consequence") or {}).get("pins") or {}
        shown = ", ".join(f"{c} {str(t).lstrip('v')}" for c, t in pins.items())
        return f"the prod promotion{' of ' + shown if shown else ''} (PR #{obj.get('pr')})"
    if kind == "review":
        return f"a fix for #{obj['issue']}" if obj.get("issue") else f"a fix (PR #{obj.get('pr')})"
    if obj.get("issue"):
        return f"a fix for #{obj['issue']}"
    if obj.get("spec"):
        return _title_of(obj["spec"], titles)
    return "a run"


# ---------------- sources ----------------

def _draft(item: dict, local: dict[str, specmod.Spec], estimates: dict) -> None:
    obj = item["object"]
    parsed = needs.draft_spec(obj.get("repo"), obj.get("spec"))
    if parsed is None:
        return
    criteria = len(parsed.active_acs())
    size = size_of(criteria)
    problem = re.sub(r"\s+", " ", specmod.sections(parsed.body).get("problem", "")).strip()
    item["draft"] = {
        "spec": parsed.id, "title": str(parsed.meta.get("title") or parsed.id), "tracks": list(parsed.meta.get("tracks") or []),
        "criteria": criteria, "size": size, "estimate_minutes": estimates.get(size),
        "assumptions": [assumption_of(a) for a in parsed.assumptions()],
        "questions": [specmod._question(q) for q in parsed.open_questions()],
        "problem": problem[:PROBLEM_LIMIT], "pr": obj.get("pr"), "url": obj.get("url")}


def _minutes(row: dict) -> float | None:
    used = (row.get("budget") or {}).get("used") or {}
    if isinstance(used.get("minutes"), (int, float)):
        return float(used["minutes"])
    start, end = _when(row.get("started_at")), _when(row.get("ended_at"))
    return (end - start).total_seconds() / 60 if start and end else None


def _when(text: object) -> datetime.datetime | None:
    """An ISO time as an aware UTC time (a naive one counts as UTC), None when it cannot be read."""
    try:
        when = datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=datetime.timezone.utc)


def _round5(minutes: float) -> int:
    return max(5, int(round(minutes / 5.0)) * 5)


def _estimates(slug: str, rows: list[dict], local: dict[str, specmod.Spec]) -> dict[str, int | None]:
    """Minutes per size: the median of at least three of this repo's done `ship` or `product-ship` runs (the latest per
    spec) whose local spec has that size, rounded to 5."""
    latest: dict[str, dict] = {}
    for r in rows:
        if r.get("repo") != slug or r.get("phase") != "done" or r.get("outcome") not in (None, "done"):
            continue
        if r.get("kind") not in ("ship", "product-ship") or r.get("spec") not in local:
            continue
        old = latest.get(r["spec"])
        if old is None or str(r.get("ended_at") or "") > str(old.get("ended_at") or ""):
            latest[r["spec"]] = r
    by_size: dict[str, list[float]] = {"small": [], "medium": [], "large": []}
    for sid, r in latest.items():
        minutes = _minutes(r)
        if minutes is not None:
            by_size[size_of(len(local[sid].active_acs()))].append(minutes)
    return {s: (_round5(statistics.median(v)) if len(v) >= MIN_COMPARABLE else None) for s, v in by_size.items()}


def _commits(repo_dir: Path, rev: str) -> list[tuple[str, str, list[str]]]:
    """(commit time, subject, changed files) of each first-parent commit of `rev`, oldest first; a merge lists its files
    against its first parent."""
    log = git(repo_dir, "log", "--first-parent", "-m", "--reverse", "--name-only", "--format=%x1e%cI|%s", rev)
    out = []
    for block in log.split("\x1e"):
        head, *files = [ln for ln in block.splitlines() if ln.strip()] or [""]
        if "|" in head:
            when, subject = head.split("|", 1)
            out.append((when, subject, files))
    return out


def _spec_docs_only(files: list[str]) -> bool:
    """A commit that changes only spec documents (`docs/specs/`): the spec of work not built yet, nothing to release (#891)."""
    return bool(files) and all(f.startswith(SPEC_DOCS) for f in files)


def _release_items(repo_dir: Path, slug: str, shape: str | None) -> list[dict]:
    """A release item when the repo has changes that are not released: fragments (platform) or commits since the last tag."""
    if not shape or shape in NOT_RELEASED_HERE:
        return []
    tag = git(repo_dir, "describe", "--tags", "--abbrev=0", "--match", "v*") or None
    since, changes = "", []
    if shape == "platform":
        folder = repo_dir / "docs" / "changelog.d"
        files = sorted(p for p in folder.glob("*.md") if p.name != "README.md") if folder.is_dir() else []
        for p in files:
            first = next((ln.strip() for ln in p.read_text(errors="replace").splitlines() if ln.strip()), p.stem)
            changes.append(re.sub(r"\s*\(spec \d+\)\.?$", "", first.replace("**", "")).strip() or p.stem)
        stamps = [git(repo_dir, "log", "--diff-filter=A", "--format=%aI", "--", f"docs/changelog.d/{p.name}") for p in files]
        since = min((t.splitlines()[-1] for t in stamps if t), default="")
        command = "/platform:release"
    else:
        found = [(when, subject) for when, subject, files in _commits(repo_dir, f"{tag}..HEAD" if tag else "HEAD")
                 if not comprelease.FOLLOW_UP.match(subject) and not _spec_docs_only(files)]
        changes, since = [s for _, s in found], (found[0][0] if found else "")
        command = "/component:release"
    if not changes:
        return []
    when = _when(since)
    since = when.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if when else ""
    try:
        sections = nextbuild.release_sections(repo_dir, shape, changes)
    except Exception:  # noqa: BLE001 - lines that cannot be sorted into sections are listed as changed
        sections = {"Fixed": [], "Added": [], "Changed": list(changes)}
    return [{"id": f"release:{slug}:{tag or 'first'}", "kind": "release", "stage": "Release",
             "object": needs._obj("release", slug, version=tag), "since": since or runs._iso(runs.utcnow()),
             "reason": f"{len(changes)} change{'s' if len(changes) != 1 else ''} since {tag or 'the start'}",
             "command": command, "cwd_repo": slug,
             "consequence": {"changes": changes, "since_tag": tag, "sections": sections}, "way_back": None}]


def _running(slug: str, rows: list[dict], shape: str | None, titles: dict[str, str],
             doc: dict | None) -> tuple[list[dict], int | None]:
    """The running work, one entry per spec or issue (dispatcher units first, then active run rows), and the places total.
    In memory: `doc` is the dispatcher status document (None when it was not read)."""
    found: dict[str, dict] = {}
    slots = None

    def add(key: str, phase: str, spec_id: str | None, issue: int | None) -> None:
        if key in found:
            return
        stage = _STAGE.get(phase, "Build")
        found[key] = {"what": _title_of(spec_id, titles) if spec_id else f"a fix for #{issue}", "step": _STEP.get(phase, phase),
                      "bar_step": stages.bar_step(stage, shape), "spec": spec_id, "issue": issue}
    if doc:
        slots = int((doc.get("slots") or {}).get("total") or 0) or None
        for u in (doc.get("slots") or {}).get("units") or []:
            item = str(u.get("item") or "")
            m = re.fullmatch(r"(spec|issue)-(\d+)", item)
            if not m:
                continue
            if m.group(1) == "issue":
                add(f"issue-{m.group(2)}", str(u.get("phase") or ""), None, int(m.group(2)))
            else:
                sid = next((s for s in titles if s.split("-", 1)[0].lstrip("0") == m.group(2).lstrip("0")), None)
                add(f"spec-{int(m.group(2))}", str(u.get("phase") or ""), sid, None)
    for r in rows:
        if r.get("repo") != slug or not r.get("active") or r.get("stopped"):
            continue
        issue = needs._issue_of(r)
        if r.get("spec"):
            add(f"spec-{int(r['spec'].split('-', 1)[0] or 0)}", str(r.get("phase") or ""), r["spec"], None)
        elif issue:
            add(f"issue-{issue['number']}", str(r.get("phase") or ""), None, issue["number"])
    return list(found.values()), slots


def _notified(state_files: list[Path], items: list[dict]) -> None:
    """`notified_at` and `waiting_minutes`: the earliest send that is not a held one, from the notifier state files."""
    sent: dict[str, str] = {}
    for path in state_files:
        events = (notify.load_state(path) or {}).get("events")
        for key, rec in (events or {}).items() if isinstance(events, dict) else []:
            for entry in ((rec or {}).get("sent") or {}).values():
                if isinstance(entry, dict) and entry.get("ref") != notify.HELD and entry.get("at"):
                    if key not in sent or str(entry["at"]) < sent[key]:
                        sent[key] = str(entry["at"])
    now = notify.now()
    now = now if now.tzinfo else now.astimezone()
    for item in items:
        at = _when(sent.get(item["id"]))
        if at is not None:
            item["notified_at"] = sent[item["id"]]
            item["waiting_minutes"] = max(0, int((now - at).total_seconds() // 60))


def _channels(config: dict, shape: str | None) -> list[str]:
    """The channels a stopped run reaches the person on, desktop first (in memory, from the loaded settings)."""
    cells = notify_config.cells_for(config, "escalation", shape)
    return [c for c in CHANNELS if cells.get(c, "off") != "off"]


class _Task:
    """One source read in a daemon thread, started at once; `wait` joins it within its own and the total deadline."""

    def __init__(self, fn):
        self.fn = fn
        self.box: dict = {}
        self.started = time.monotonic()

        def work() -> None:
            try:
                self.box["value"] = fn()
            except BaseException as e:  # noqa: BLE001 - handed to the main thread
                self.box["error"] = e
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    def wait(self, name: str, kinds: list[str], default, deadline: float, src: needs._Sources, flags: dict,
             retry: bool = False):
        left = min(SOURCE_SECONDS - (time.monotonic() - self.started), deadline - time.monotonic())
        self.thread.join(max(0.0, left))
        if retry and (self.thread.is_alive() or "error" in self.box) and deadline - time.monotonic() > 1:
            # #1480: one flaky GitHub read is asked once more (within the total deadline) before its items are left out
            flags["abandoned"] = flags["abandoned"] or self.thread.is_alive()   # the first call may still hold the process
            return _Task(self.fn).wait(name, kinds, default, deadline, src, flags)
        if self.thread.is_alive():
            flags["abandoned"] = True
            src.fail(name, f"no answer within {SOURCE_SECONDS} s", kinds)
            return default
        if "error" in self.box:
            src.fail(name, self.box["error"], kinds)
            return default
        return self.box.get("value", default)


def _within(name: str, kinds: list[str], fn, default, deadline: float, src: needs._Sources, flags: dict):
    """Read one source in a daemon thread for at most SOURCE_SECONDS (and until `deadline`, a `time.monotonic` time);
    no answer or an exception lists the source under `src` and gives `default`."""
    return _Task(fn).wait(name, kinds, default, deadline, src, flags)


def collect(repo_dir: Path | str) -> dict:
    """The state of one repo (see the module docstring); read-only, exits through `unavailable` rather than raising.
    Group 1 (repo, runs, github, release, dispatcher, notification settings) is read at once, group 2 (notifier state
    files, then the in-memory steps) after it. The runs and github sources share one run store read."""
    with runlist.shared_reads(), core.origin_gh_host(repo_dir):   # #1348: gh reaches the GitHub Enterprise host of origin
        return _collect(Path(repo_dir))


def _collect(repo_dir: Path) -> dict:
    deadline = time.monotonic() + TOTAL_SECONDS
    slug = dispatch_state.slug_of(repo_dir)
    src = needs._Sources()
    flags: dict = {"abandoned": False}

    def repo_part() -> tuple[str | None, dict]:
        try:
            shape = shapecmd.resolve(repo_dir)
        except Exception:  # noqa: BLE001 - an unreadable shape gets the release bar
            shape = None
        try:
            local = {s.id: s for s in specmod.scan(repo_dir)[0]}
        except Exception:  # noqa: BLE001
            local = {}
        return shape, local

    def github_part() -> dict:
        return needs.collect(repo_dir) if any(repo_dir.glob("applications/*/system.yaml")) else needs.collect_repo(repo_dir)

    def release_part() -> list[dict]:
        try:
            shape = shapecmd.resolve(repo_dir)
        except Exception:  # noqa: BLE001
            shape = None
        return _release_items(repo_dir, slug, shape)

    def dispatcher_part() -> tuple[dict | None, int, list[Exception]]:
        errors: list[Exception] = []
        doc, parked = None, 0
        try:
            doc = dispatch_view.status_doc(repo_dir, slug, dispatch_policy.load(repo_dir))
        except Exception as e:  # noqa: BLE001
            errors.append(e)
        try:
            parked = len(dispatch_state.load(slug)["steering"]["skipped"])
        except Exception as e:  # noqa: BLE001
            errors.append(e)
        return doc, parked, errors

    def tokens_part() -> list[dict]:
        holder, workflow = tokens.holder(repo_dir)
        items = tokens.waiting_items(holder, workflow) if holder else []
        today = tokens.now().date()
        for item in items:
            expires = item["object"].get("expires")
            if item["object"].get("state") == "expiring" and expires:
                item["days_left"] = (datetime.date.fromisoformat(expires) - today).days
        return items

    def follow_up_part() -> list[dict]:
        import sysrelease_waiter
        return sysrelease_waiter.next_items(slug)

    def spec_land_part() -> list[dict]:
        import spec_land_bg
        return spec_land_bg.next_items(repo_dir, slug)

    tasks = {"tokens": _Task(tokens_part), "follow-up": _Task(follow_up_part), "spec-land": _Task(spec_land_part),"repo": _Task(repo_part), "runs": _Task(lambda: runlist.collect(30, repo=slug)["runs"]), "github": _Task(github_part),
             "release": _Task(release_part), "dispatcher": _Task(dispatcher_part), "notifications": _Task(notify_config.load)}

    def wait(key: str, name: str, kinds: list[str], default):
        return tasks[key].wait(name, kinds, default, deadline, src, flags, retry=name == "github")
    shape, local = wait("repo", "repo", [], (None, {}))
    rows = wait("runs", "runs", ["escalation"], [])
    doc = wait("github", "github", ["approve", "answer", "triage"], {"system": slug.rsplit("/", 1)[-1], "items": [], "unavailable": []})
    released = wait("release", "github", ["release"], [])
    token_items = wait("tokens", "github", ["token"], [])
    follow_up_items = wait("follow-up", "github", ["follow-up"], [])
    spec_land_items = wait("spec-land", "github", ["spec-land"], [])
    dispatch_doc, parked, errors = wait("dispatcher", "dispatcher", ["budget", "stuck"], (None, 0, []))
    for e in errors:
        src.fail("dispatcher", e, ["budget", "stuck"])
    config = wait("notifications", "notifications", [], None)
    # #1225: a repo, runs, github or dispatcher read that failed or timed out leaves a partial state: the deploy step and
    # the ship items are derived from it (no release items, no running work), so they are left out rather than guessed.
    partial = any(e["source"] in PARTIAL_SOURCES for e in src.listing())

    titles = {sid: str(s.meta.get("title") or "") for sid, s in local.items() if s.meta.get("title")}
    estimates = _estimates(slug, rows, local)
    items = [dict(i) for i in doc.get("items") or []] + list(released) + list(token_items) + list(follow_up_items) + list(spec_land_items)
    items = _one_stop_per_spec(items)
    channels = None
    if config is not None:
        try:
            channels = _channels(config, shape)
        except Exception as e:  # noqa: BLE001
            src.fail("notifications", e, [])
    state_files = [notify.state_path(str(doc.get("system") or slug.rsplit("/", 1)[-1])), dispatch_notify.notify_path(slug)]
    _within("notifications", [], lambda: _notified(state_files, items), None, deadline, src, flags)
    for item in items:
        item["group"] = GROUP_OF.get(item.get("kind"), "release")
        if item.get("kind") in ("answer", "approve"):
            _draft(item, local, estimates)
        item["what"] = what(item, titles)
    running, slots = _running(slug, rows, shape, titles, dispatch_doc)
    build = _within("dispatcher", ["build"], lambda: nextbuild.collect(repo_dir, slug, shape, local, items, src), None, deadline, src, flags)
    partial = partial or any(e["source"] == "dispatcher" and "build" in e["kinds"] for e in src.listing())
    items = _with_build(items, build, slug, titles, partial)
    if not partial:
        items += _ship_items(repo_dir, slug, shape, local, items, running, build, titles)
        _tag_roadmap(repo_dir, shape, items, local)
    items.sort(key=lambda i: i.get("since") or "")
    return {"repo": slug, "shape": shape, "system": doc.get("system"), "items": items, "running": running, "slots": slots,
            "parked": parked, "channels": channels, "estimates": estimates, "abandoned": flags["abandoned"], "build": build,
            "unavailable": [*doc.get("unavailable", []), *src.listing()]}


def _with_build(items: list[dict], build: dict | None, slug: str, titles: dict[str, str], partial: bool = False) -> list[dict]:
    """The items after the build state: the `build:<repo>` item while a queue waits and nothing builds, and in a deployable repo
    only the item of `deploy.step` (staging promote, release or prod promote; a `needs.json` promote item of the same id kept once).
    `partial` (a source failed, #1225) leaves the deploy step out: it is derived from the release items and the running work."""
    if not build:
        return items
    now = runs._iso(runs.utcnow())
    deploy = build.get("deploy")
    if isinstance(deploy, dict) and not partial:
        item = nextbuild.promote_item(slug, deploy, now) or nextbuild.dev_item(slug, deploy, now)
        items = [i for i in items if not (i["kind"] == "release" and deploy.get("step") != "release")]
        if item and (same := next((i for i in items if i["id"] == item["id"]), None)):
            same["consequence"] = {**(same.get("consequence") or {}), "env": "prod"}
        elif item:
            items.append({**item, "group": GROUP_OF[item["kind"]], "what": what(item, titles)})
    queue = build.get("queue") or []
    loop = build.get("loop") or {}
    if queue and not build.get("running") and (not loop.get("running") or build.get("paused")):
        item = {"id": f"build:{slug}", "kind": "build", "stage": "Build", "since": now, "object": needs._obj("repo", slug),
                "reason": f"{len(queue)} item{'s' if len(queue) != 1 else ''} ready to build", "command": "cplat dispatch build",
                "cwd_repo": slug, "consequence": None, "way_back": None, "group": "build"}
        items.append({**item, "what": what(item, titles)})
    return items


def _tag_roadmap(repo_dir: Path, shape: str | None, items: list[dict], local: dict) -> None:
    """Spec 245: in a gitops repo with a roadmap, the `ship` item of the spec `cplat roadmap` names under `next:` carries
    `roadmap: <item-id>, now`. A broken roadmap leaves the items untagged."""
    if shape != "system":
        return
    try:
        import roadmap
        doc = roadmap.load(repo_dir)
        if doc is None:
            return
        pick = roadmap.pick_next([i for i in items if i["kind"] == "ship"], doc, local)
        if pick:
            for i in items:
                if i["id"] == pick["id"]:
                    i["roadmap"] = f"{pick['item']}, now"
    except Exception:  # noqa: BLE001 - a broken roadmap never breaks `cplat next`
        return


def _spec_no(text: object) -> int | None:
    m = re.match(r"(?:spec-)?0*(\d+)", str(text or ""))
    return int(m.group(1)) if m else None


def _ship_items(repo_dir: Path, slug: str, shape: str | None, local: dict, items: list[dict], running: list[dict],
                build: dict | None, titles: dict[str, str]) -> list[dict]:
    """A `ship` item per approved spec of a component repo that nothing builds yet (#891): not running, not in the run queue,
    not stopped. Its step is Build, its command `/component:ship <n>` (it plans, builds and lands the spec). A gitops repo
    gets the items of its system specs instead (`system_items`, #921)."""
    if not shape or shape == "cluster-gitops" or shape == "platform":
        return []

    number = _spec_no
    taken = {number(r.get("spec")) for r in running}
    taken |= {number((i.get("object") or {}).get("spec")) for i in items}
    b = build or {}
    taken |= {number(e.get("key")) for e in [*(b.get("queue") or []), *(b.get("running") or [])]
              if str(e.get("key") or "").startswith("spec-")}
    if shape == "system":
        return system_items(repo_dir, slug, local, taken, titles)
    out = []
    for sid in sorted(local):
        s = local[sid]
        if s.status != "approved" or number(sid) in taken:
            continue
        n = str(number(sid))
        if onesession_state.is_one_session(repo_dir, sid):    # spec 292: built on one path; never planned, and the option is never added here
            out.append(_ship_item(repo_dir, slug, sid, titles, "building on the one-session path", f"/component:ship {n}", None))
            continue
        out.append(_ship_item(repo_dir, slug, sid, titles, "approved, not built yet" if s.plan else "approved, not planned or built yet",
                              f"/component:ship {n}", None if s.plan else f"/component:plan {n}"))
    return out


def _ship_item(repo_dir: Path, slug: str, sid: str, titles: dict[str, str], reason: str, command: str,
               plan_command: str | None) -> dict:
    since = _when(git(repo_dir, "log", "-1", "--format=%cI", "--", f"{SPEC_DOCS}{sid}/spec.md"))
    item = {"id": f"ship:{slug}:{sid}", "kind": "ship", "stage": "Build",
            "object": needs._obj("spec", slug, spec=sid), "group": "ship",
            "since": since.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if since else runs._iso(runs.utcnow()),
            "reason": reason, "command": command, "plan_command": plan_command,
            "cwd_repo": slug, "consequence": None, "way_back": None}
    return {**item, "what": _title_of(sid, titles)}


def system_items(repo_dir: Path, slug: str, local: dict, taken: frozenset | set = frozenset(),
                 titles: dict[str, str] | None = None) -> list[dict]:
    """#921: the `ship` item of an approved system spec in a gitops repo. Without `docs/plan/<id>.md` it recommends
    `/system:plan <n>`; with the plan and no system ship run `/system:ship <n>`, also to resume a stopped (escalated) run.
    A running system ship (its local state file) or a done spec gives none. Local reads only."""
    import appship_state
    number, titles = _spec_no, titles or {}
    try:
        st = appship_state.load_state(repo_dir) or {}
    except Exception:  # noqa: BLE001 - an unreadable state file is no run
        st = {}
    out = []
    for sid in sorted(local):
        if local[sid].status not in ("approved", "building") or number(sid) in taken:
            continue
        n = str(number(sid))
        run_ = st if st.get("spec") == sid else {}
        if run_ and not run_.get("escalated"):
            continue                      # a system ship runs it (or finished its phases)
        if run_:
            reason, command = f"its system ship stopped ({run_['escalated']}); resume it", f"/system:ship {n}"
        elif appship_state.plan_path(repo_dir, sid).is_file():
            reason, command = "approved and planned, not shipped yet", f"/system:ship {n}"
        else:
            reason, command = "approved, not planned yet", f"/system:plan {n}"
        out.append({**_ship_item(repo_dir, slug, sid, titles, reason, command, None), "resume": bool(run_)})
    return out


# ---------------- grouping ----------------

def deferred_stops(state: dict, later=()) -> list[dict]:
    """#1350: the stopped runs (not a token renewal) put off with Later: the build they belong to is unfinished.
    A token renewal and a release follow-up that did not merge (spec 252) hold nothing back."""
    later = set(later)
    return [i for i in state["items"] if i["id"] in later and i["group"] == "stopped" and i["kind"] not in ("token", "follow-up")]


def held(state: dict, later=()) -> list[dict]:
    """#1350: the release and promote items held back while a stopped run is put off (a release would miss its work)."""
    if not deferred_stops(state, later):
        return []
    later = set(later)
    return [i for i in state["items"] if i["id"] not in later and i["kind"] in HELD_KINDS]


def _one_stop_per_spec(items: list[dict]) -> list[dict]:
    """Spec 254: an `escalation` item of a spec that has a `spec-land` item is dropped (the ship stopped on that spec PR)."""
    landing = {(i.get("object") or {}).get("spec") for i in items if i.get("kind") == "spec-land"}
    return [i for i in items if not (i.get("kind") == "escalation" and (i.get("object") or {}).get("spec") in landing)] if landing else items


def groups(state: dict, later=()) -> tuple[str | None, list[dict], dict[str, int], int]:
    """(group shown, its items oldest first (an item tagged `roadmap`, spec 245, first), count per kind of every other waiting item not put off, items put off).
    The items `held` holds back are neither shown nor counted (#1350)."""
    kept = {i["id"] for i in held(state, later)}
    later = set(later)
    waiting = [i for i in _one_stop_per_spec(state["items"]) if i["id"] not in later and i["id"] not in kept]
    group = next((g for g in GROUPS if any(i["group"] == g for i in waiting)), None)
    shown = sorted((i for i in waiting if i["group"] == group), key=lambda i: (0 if i.get("roadmap") else 1, i.get("since") or ""))
    other = [i for i in waiting if i["group"] != group]
    also = {k: n for k in KINDS if (n := sum(1 for i in other if i["kind"] == k))}
    return group, shown, also, sum(1 for i in state["items"] if i["id"] in later)


def dump(state: dict) -> str:
    """The state as JSON (for tests and debugging)."""
    return json.dumps(state, indent=2, default=str)
