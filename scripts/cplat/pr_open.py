"""`pr open`: commit (signed off), push and open the pull request in one command (spec 100, ADR-037).

  cplat pr open --title "<type>(<scope>): <subject>" [--body-file .pr-body.md] [--message <commit subject>]
                [--base main] [--issues "#12 #7"] [--spec <id>] [--no-pr] [--json]

Fixed operations only: `git add -A`, `git commit -s`, `git push -u origin <branch>` (never forced, never amended) and
`gh pr create` when the repo's `.claude/settings*.json` allows it, else a ready PR (spec 051). Safe to run again after
a failure: a clean tree is not committed twice and an open PR is not opened twice. With a run in the checkout, the body gets
the generated "How this was built" block (spec 133). The body starts with a four-line summary rendered from records
(spec 157, `pr_summary`).
Exit 0: PR opened or ready; 1: a part failed; 2: refused before starting (nothing changed).
"""
from __future__ import annotations

import json
import os
import re
import shlex
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import core
import ghaccess
import pr_rules
import settings
import spec as specmod
from core import PlatformError, run

BRANCH = re.compile(r"^(feature|fix|chore|docs|refactor|perf|test|release)/[A-Za-z0-9._/-]+$")
WIP_NOTE = "Contains WIP commits from an interrupted build: squash-merge."
PR_RULES = ("Bash(gh pr create *)", "Bash(gh pr create:*)", "Bash(gh pr *)", "Bash(gh pr:*)", "Bash(gh *)", "Bash(gh:*)")


class Refused(PlatformError):
    """Exit 2: nothing was changed."""


@dataclass
class Opts:
    title: str
    body_file: str = core.PR_BODY
    message: str | None = None
    base: str = "main"
    issues: str = ""
    spec: str | None = None
    no_pr: bool = False
    no_spec: bool = False
    docs_none: str | None = None


@dataclass
class Result:
    commit: tuple[str, str | None, str] = ("not run", None, "")
    push: tuple[str, str] = ("not run", "")
    pr: tuple[str, str | None, str | None, str] = ("not run", None, None, "")
    closes: list[int] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def exit(self) -> int:
        failed = "failed" in (self.commit[0], self.push[0], self.pr[0])
        return 1 if failed else 0

    def lines(self) -> list[str]:
        def one(status: str, detail: str) -> str:
            return f"{status}: {detail}" if status == "failed" or (status == "ready") else (detail or status)
        c, p, r = self.commit, self.push, self.pr
        commit = f"commit: {c[0]} {c[1]}" if c[0] == "done" else f"commit: {c[2] if c[0] == 'skipped' else one(c[0], c[2])}"
        push = "push: done" if p[0] == "done" else f"push: {one(*p)}"
        if r[0] == "opened":
            pr = f"pr: opened {r[1]}"
        elif r[0] == "ready":
            pr = f"pr: ready: {r[2]}"
        else:
            pr = f"pr: {one(r[0], r[3])}"
        return [commit, push, pr, *self.notes]

    def as_json(self) -> dict:
        return {"commit": {"status": self.commit[0], "sha": self.commit[1], "detail": self.commit[2]},
                "push": {"status": self.push[0], "detail": self.push[1]},
                "pr": {"status": self.pr[0], "url": self.pr[1], "command": self.pr[2], "detail": self.pr[3]},
                "closes": self.closes, "exit": self.exit}


def _ok(cmd: list[str], repo: Path) -> bool:
    try:
        return run(cmd, cwd=repo, check=False).returncode == 0
    except PlatformError:
        return False


def _out(cmd: list[str], repo: Path) -> str:
    return (run(cmd, cwd=repo, check=False).stdout or "").strip()


def _last(res) -> str:
    return ((res.stderr or res.stdout or "").strip().splitlines() or ["unknown error"])[-1]


def pr_allowed(repo: Path) -> bool:
    """ADR-037: `gh pr create` needs an allow rule and no deny or ask rule among the listed ones."""
    rules: dict[str, set[str]] = {"allow": set(), "deny": set(), "ask": set()}
    for name in ("settings.json", "settings.local.json"):
        f = repo / ".claude" / name
        try:
            perms = json.loads(f.read_text()).get("permissions", {})
        except (OSError, ValueError):
            continue
        for key in rules:
            rules[key] |= {r for r in perms.get(key, []) if isinstance(r, str)}
    try:   # spec 131: the per-run grant of `cplat headless` (an invalid value is ignored)
        grant = json.loads(os.environ.get("CPLAT_RUN_ALLOWLIST", "[]"))
    except ValueError:
        grant = []
    if isinstance(grant, list):
        rules["allow"] |= {r for r in grant if isinstance(r, str)}
    listed = set(PR_RULES)
    return bool(rules["allow"] & listed) and not (rules["deny"] & listed) and not (rules["ask"] & listed)


def closes_for(repo: Path, base_ref: str, *, issues: str = "", tracks: Iterable[int] = (),
               message: str | None = None, have_gh: bool = True) -> list[int]:
    """#N of `issues`, `tracks`, `#N` in the branch's commits and in `message`, kept when still OPEN; ascending, unique."""
    cands: set[int] = {int(n) for n in re.findall(r"#(\d+)", issues)} | {int(t) for t in tracks}
    cands |= {int(n) for n in re.findall(r"#(\d+)", _out(["git", "log", f"{base_ref}..HEAD", "--format=%B"], repo))}
    cands |= {int(n) for n in re.findall(r"#(\d+)", message or "")}
    return sorted(n for n in cands if have_gh and
                  _out(["gh", "issue", "view", str(n), "--json", "state", "-q", ".state"], repo) == "OPEN")


def fill_closes(text: str, kept: list[int]) -> str:
    """`{{CLOSES}}` -> one `Closes #N` line per issue, or `N/A` when there is none."""
    return text.replace("{{CLOSES}}", "\n".join(f"Closes #{n}" for n in kept) or "N/A")


def _closes(repo: Path, o: Opts, base_ref: str, have_gh: bool, body_path: Path) -> tuple[list[int], str]:
    """The issues to close and the body as it will be sent (`{{CLOSES}}` resolved in memory, nothing written)."""
    tracks: list[int] = []
    if o.spec:
        try:
            tracks = [int(t) for t in specmod.find(repo, o.spec).meta.get("tracks") or []]
        except PlatformError:
            pass
    kept = closes_for(repo, base_ref, issues=o.issues, tracks=tracks, message=o.message, have_gh=have_gh)
    return kept, fill_closes(body_path.read_text(), kept)


def _uncommitted(repo: Path) -> list[str]:
    """The paths `git add -A` would commit, from `git status --porcelain`."""
    paths = []
    out = run(["git", "status", "--porcelain"], cwd=repo, check=False).stdout or ""
    for line in out.splitlines():
        path = line[3:].split(" -> ")[-1].strip().strip('"')
        if path:
            paths.append(path)
    return paths


def _uncommitted_added(repo: Path) -> list[str]:
    """Spec 289: the uncommitted paths that are new (`git status` A or ??), untracked files listed one by one."""
    paths = []
    out = run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=repo, check=False).stdout or ""
    for line in out.splitlines():
        if line[:2].strip() in ("A", "??") or line[:2] in ("AM", "AD"):
            path = line[3:].split(" -> ")[-1].strip().strip('"')
            if path:
                paths.append(path)
    return paths


DOCS_HINT = 'change the reader page that describes it, or run again with --docs-none "<why no reader page changes>"'


def _how_built(repo: Path, o: Opts, body_path: Path, res: Result) -> None:
    """Spec 133: append (or replace) the "How this was built" block of the checkout's run; never fails the PR."""
    try:
        import runs_built
        section = runs_built.pr_section(repo, o.spec)
        if section:
            body_path.write_text(runs_built.apply(body_path.read_text(), section))
    except Exception as e:  # noqa: BLE001
        res.notes.append(f"note: how-this-was-built skipped: {type(e).__name__}: {e}"[:200])


CHANGES_HEADING = "## Changed tests and checks"


def one_session_spec(repo: Path, o: Opts):
    """The spec of `--spec` when its branch is built on the one-session path (spec 292), else None."""
    if not o.spec:
        return None
    import onesession_state
    try:
        sp = specmod.find(repo, o.spec)
    except PlatformError:
        return None
    return sp if onesession_state.is_one_session(repo, sp.id) else None


def check_one_session(repo: Path, sp) -> None:
    """Exit 2 on a one-session branch whose checks and review have not passed for HEAD."""
    import onesession_state
    if onesession_state.review_current(repo, sp.id):
        return
    sha = _out(["git", "rev-parse", "--short=7", "HEAD"], repo)
    num = re.match(r"\d+", sp.id)
    raise Refused(f"not ready: checks and review have not passed for {sha}; "
                  f"run cplat component build one-session submit {num.group() if num else sp.id}")


def _one_session_body(repo: Path, sp, body_path: Path, res: Result) -> None:
    """Spec 292: the tests-first line replaced, the path line and the table of changed tests and checks; never fails the PR."""
    try:
        import onesession_state
        import pr_summary
        import runs_built
        text = body_path.read_text()
        if onesession_state.CHECKLIST_NEW not in text:
            fault = pr_summary.fault_line(sp.dir) or "fault check: not recorded"
            text = onesession_state.pr_body(text, onesession_state.rounds(repo, sp.id), fault)
        if CHANGES_HEADING not in text:
            try:
                ver = (sp.dir / "verification.md").read_text()
            except OSError:
                ver = ""
            lines = runs_built._section(ver, "Changed tests and checks")
            table = "\n".join(lines).strip()
            if table:
                text = text.rstrip("\n") + f"\n\n{CHANGES_HEADING}\n\n{table}\n"
        body_path.write_text(text)
    except Exception as e:  # noqa: BLE001
        res.notes.append(f"note: one-session body skipped: {type(e).__name__}: {e}"[:200])


def _deferred(repo: Path, o: Opts, body_path: Path, res: Result) -> None:
    """Spec 239: the "Deferred test approvals" block of the spec's ledger entries; never fails the PR."""
    try:
        import deferred_pr
        section = deferred_pr.section(repo, o.spec) if o.spec else None
        if section:
            body_path.write_text(deferred_pr.apply(body_path.read_text(), section))
    except Exception as e:  # noqa: BLE001
        res.notes.append(f"note: deferred test approvals skipped: {type(e).__name__}: {e}"[:200])


def _corrections(repo: Path, o: Opts, body_path: Path, res: Result) -> None:
    """Spec 269: the "Spec changes awaiting approval" block of the spec's ledger entries; never fails the PR."""
    try:
        import corrections_pr
        section = corrections_pr.section(repo, o.spec) if o.spec else None
        if section:
            body_path.write_text(corrections_pr.apply(body_path.read_text(), section))
    except Exception as e:  # noqa: BLE001
        res.notes.append(f"note: spec corrections skipped: {type(e).__name__}: {e}"[:200])


def _summary(repo: Path, o: Opts, body_path: Path, base_ref: str, res: Result) -> None:
    """Spec 157: the four-line summary on top of the body; a failure leaves the body as it was and adds a note."""
    import pr_summary
    text = body_path.read_text()
    new, note = pr_summary.add(repo, text, title=o.title, spec=o.spec, base=base_ref)
    if new != text:
        body_path.write_text(new)
    if note:
        res.notes.append(note)


def open_pr(repo: Path, o: Opts) -> Result:
    if not _ok(["git", "rev-parse", "--is-inside-work-tree"], repo):
        raise Refused("not a git repository")
    body_path = core.stage_pr_body(repo, o.body_file)
    o.body_file = str(body_path.relative_to(repo)) if repo in body_path.parents else str(body_path)
    if not body_path.is_file():
        raise Refused(f"the PR body file {o.body_file} does not exist", hint="write the PR body there first")
    branch = _out(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo)
    if branch == o.base or not BRANCH.match(branch):
        raise Refused(f"branch '{branch}' cannot be pushed from here",
                      hint=f"work on feature/*, fix/*, chore/*, docs/*, refactor/*, perf/*, test/* or release/*, not {o.base}")
    bad = pr_rules.title_error(o.title)
    if bad:
        raise Refused(bad)
    one_session = one_session_spec(repo, o)
    if one_session is not None:
        check_one_session(repo, one_session)

    base_ref = f"origin/{o.base}" if _ok(["git", "rev-parse", "--verify", "--quiet", f"origin/{o.base}"], repo) else o.base
    have_gh = _ok(["gh", "auth", "status"], repo)
    res = Result()
    platform = settings.declared_shape(repo) == "platform"
    if platform and o.docs_none is not None:
        try:
            body_path.write_text(pr_rules.with_docs_line(body_path.read_text(), o.docs_none))
        except ValueError:
            raise Refused("--docs-none needs a reason", hint='write why no reader page changes: --docs-none "<reason>"') from None
    res.closes, resolved = _closes(repo, o, base_ref, have_gh, body_path)
    branch_files: list[str] = []
    if platform:
        files = branch_files = [f for f in _out(["git", "diff", "--name-only", f"{base_ref}...HEAD"], repo).splitlines() if f]
        no_spec = [pr_rules.NO_SPEC] if o.no_spec else []
        err = pr_rules.spec_error(resolved, no_spec, files + _uncommitted(repo))
        if err:
            raise Refused(err)
        branch_added = [f for f in _out(["git", "diff", "--name-only", "--diff-filter=A", f"{base_ref}...HEAD"], repo).splitlines() if f]
        derr = pr_rules.docs_error(o.title, resolved, files + _uncommitted(repo),
                                   branch_added + _uncommitted_added(repo), pr_rules.reader_paths(repo))
        if derr:
            raise Refused(derr, hint=DOCS_HINT)
    else:
        if o.no_spec:
            res.notes.append("note: --no-spec ignored, only the platform repo has the spec rule")
        if o.docs_none is not None:
            res.notes.append("note: --docs-none ignored, only the platform repo has the docs rule")
    if "{{CLOSES}}" in body_path.read_text():
        body_path.write_text(resolved)

    subjects = _out(["git", "log", f"{base_ref}..HEAD", "--format=%s"], repo).splitlines()
    text = body_path.read_text()
    if any(s.startswith("wip(") for s in subjects) and WIP_NOTE not in text:
        body_path.write_text(text.rstrip("\n") + f"\n\n{WIP_NOTE}\n")
    if one_session is not None:
        _one_session_body(repo, one_session, body_path, res)
    _how_built(repo, o, body_path, res)
    _deferred(repo, o, body_path, res)
    _corrections(repo, o, body_path, res)
    _summary(repo, o, body_path, base_ref, res)

    try:   # #1109: the build of an amendment gets its `done` bullet in this commit
        import amend_done
        branch_all = [f for f in _out(["git", "diff", "--name-only", f"{base_ref}...HEAD"], repo).splitlines() if f]
        for sid in amend_done.add(repo, branch_all + _uncommitted(repo)):
            res.notes.append(f"note: spec {sid}: added the `done` line of the amendment's build")
    except Exception as e:  # noqa: BLE001
        res.notes.append(f"note: done line of an amended spec skipped: {type(e).__name__}: {e}"[:200])

    if _out(["git", "status", "--porcelain"], repo):
        add = run(["git", "add", "-A"], cwd=repo, check=False)
        com = run(["git", *core.git_identity(repo), "commit", "-q", "-s", "-m", o.message or o.title], cwd=repo, check=False) \
            if add.returncode == 0 else add
        if com.returncode == 0:
            sha = _out(["git", "rev-parse", "--short=7", "HEAD"], repo)
            res.commit = ("done", sha, f"done {sha}")
        else:
            res.commit = ("failed", None, _last(com))
    else:
        ahead = int(_out(["git", "rev-list", "--count", f"{base_ref}..HEAD"], repo) or 0)
        ahead = ahead or int(bool(branch_files))   # a diff against the base means the branch is ahead
        if ahead:
            res.commit = ("skipped", None, f"skipped (clean tree, {ahead} commits ahead)")
        else:
            res.commit = ("failed", None, "nothing to commit")
    if res.commit[0] == "failed":
        return res
    if settings.declared_shape(repo) == "platform":   # spec 150: the house rules CI checks, before anything is pushed
        import house_rules
        _, problems = house_rules.check(repo, title=o.title, body=resolved, labels=[pr_rules.NO_SPEC] if o.no_spec else [],
                                        base=base_ref, fix=False, rules=house_rules.PR_OPEN_RULES)
        if problems:
            raise Refused("the platform's house rules fail (spec 150): " + "; ".join(problems),
                          hint="fix them (`cplat platform pr-check --title …` shows each), then run `cplat pr open` again")

    found = core.origin_remote(repo)
    step = ghaccess.update_push_step(repo, o.base, branch, found[1] if found else "")   # spec 293: workflow files need the full login
    push = run(["git", "push", "-u", "origin", branch], cwd=repo, check=False, env=ghaccess.full_login(step) if step else None)
    if push.returncode != 0:
        res.push = ("failed", _last(push))
        return res
    res.push = ("done", "")

    existing = []
    if have_gh:
        try:
            existing = json.loads(_out(["gh", "pr", "list", "--head", branch, "--state", "open", "--json", "url"], repo) or "[]")
        except ValueError:
            existing = []
    if existing:
        res.pr = ("failed", existing[0]["url"], None, f"already open {existing[0]['url']}")
        return res
    create = ["gh", "pr", "create", "--base", o.base, "--head", branch, "--title", o.title, "--body-file", o.body_file]
    if o.no_spec and settings.declared_shape(repo) == "platform":
        create += ["--label", pr_rules.NO_SPEC]
    if o.no_pr or not have_gh or not pr_allowed(repo):
        res.pr = ("ready", None, shlex.join(create), "")
        return res
    made = run(create, cwd=repo, check=False)
    if made.returncode != 0:
        res.pr = ("failed", None, None, _last(made))
    else:
        url = (made.stdout or "").strip().splitlines()[-1:] or [""]
        res.pr = ("opened", url[0], None, "")
    return res
