"""`spec`: feature specs in docs/specs/<NNN>-<slug>/ (ADR-026) — create, check, approve, show, trace, index, list, migrate.

A spec folder holds spec.md (what: stories, acceptance criteria AC-<NNN>.<n>, non-goals, open questions), optional
design.md (how, contract) and plan.md (tasks with `covers: [AC-…]`). The slash commands do the judgement; every
check and every state change of a spec goes through this module so it is deterministic and tested.
`trace --chain` shows the chain from issue to environment (spec 109); `ci` warns about tests naming withdrawn or unknown criteria.
`new --explored` marks a spec made from an explore handoff and `discard` drops such a draft before it is committed (spec 188).
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import functools
import hashlib
import itertools
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

import yaml

import core
import envlimit
import priority
from core import PlatformError

SPECS_DIR = Path("docs") / "specs"
BACKLOG = Path("docs") / "backlog.md"
STATUSES = ["draft", "approved", "building", "done", "superseded"]
RANK = {s: i for i, s in enumerate(STATUSES[:4])}
# Allowed by `set-status`; draft -> approved only through `approve` (it checks the spec first).
TRANSITIONS = {"draft": {"superseded"}, "approved": {"building", "draft", "superseded"},
               "building": {"done", "draft", "superseded"}, "done": {"draft", "superseded"}, "superseded": set()}
PRIORITIES = {"P0", "P1", "P2"}
DEFAULT_TEST_GLOBS = ["tests/**/*"]
FRONT = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.S)
SPEC_ID = re.compile(r"^(\d{3,})-[a-z0-9][a-z0-9-]*$")
AC_LINE = re.compile(r"^\s*[-*]\s+(~~)?\*\*(AC-(\d{3,})\.(\d+))\*\*")
SMOKE_MARK = re.compile(r"\(smoke\)(\s*\(guard\))?\s*$")   # spec 091: a criterion line ending with (smoke) is checkable against a deployment
GUARD_MARK = re.compile(r"\(guard\)(\s*\(smoke\))?\s*$")   # spec 234: a criterion that keeps existing behaviour; its tests pass at red time
SECTION = re.compile(r"^## +(.+?)\s*$", re.M)
START, END = "<!-- spec-index:start -->", "<!-- spec-index:end -->"


def _literal(dumper: yaml.Dumper, data: str):
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|" if "\n" in data else None)


class _Dumper(yaml.SafeDumper):
    pass


def _seq(dumper: yaml.Dumper, data: list):  # `covers: [AC-007.1]` stays on one line; lists of tasks stay block
    flat = all(not isinstance(x, (dict, list)) for x in data)
    return dumper.represent_sequence("tag:yaml.org,2002:seq", data, flow_style=flat)


_Dumper.add_representer(str, _literal)
_Dumper.add_representer(list, _seq)


QUOTE_HINT = "quote the value on that line, e.g. title: \"a: b\""
COLON_HINT = "values that contain ': ' must be quoted, e.g. title: \"a: b\""
FENCE_HINT = "front matter must be: a `---` line, `key: value` lines, a `---` line"


class BrokenSpec(PlatformError):
    """A spec.md or plan.md whose front matter cannot be read; names the file, the line and the fix."""

    def __init__(self, sdir: Path, rel: str, line: int, problem: str, hint: str):
        super().__init__(f"{rel}, line {line}: {problem}", hint=hint)
        self.dir, self.id, self.rel, self.line, self.problem = sdir, sdir.name, rel, line, problem

    def one_line(self) -> str:
        return f"{self.rel}, line {self.line}: {self.problem} (fix: {self.hint})"


@functools.lru_cache(maxsize=4096)
def _front_yaml(text: str) -> object:
    """Front matter parsed once per content: a full check scans every spec and plan many times, and parsing was most of it."""
    return yaml.safe_load(text)


def load(path: Path, root: Path | None = None) -> tuple[dict, str]:
    rel = str(path.relative_to(root)) if root else str(path)
    m = FRONT.match(path.read_text())
    if not m:
        raise BrokenSpec(path.parent, rel, 1, "missing front matter", FENCE_HINT)
    try:
        meta = copy.deepcopy(_front_yaml(m.group(1)))
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None) or getattr(e, "context_mark", None)
        line = mark.line + 2 if mark else 1
        problem = str(getattr(e, "problem", None) or "invalid YAML").strip()
        hint = COLON_HINT if problem == "mapping values are not allowed here" else QUOTE_HINT
        raise BrokenSpec(path.parent, rel, line, f"front matter is not valid YAML: {problem}", hint) from None
    if not isinstance(meta, dict):
        raise BrokenSpec(path.parent, rel, 1, "front matter is not a mapping of keys to values", FENCE_HINT)
    if isinstance(meta.get("shape"), str):
        meta["shape"] = core.registry.canonical(meta["shape"])   # spec 248: a spec of a system repo may still use the formerly named gitops-app
    return meta, m.group(2)


def save(path: Path, meta: dict, body: str) -> None:
    front = yaml.dump(meta, Dumper=_Dumper, sort_keys=False, default_flow_style=False, width=120).rstrip("\n")
    path.write_text(f"---\n{front}\n---\n{body}")


def sections(body: str) -> dict[str, str]:
    """`## Heading` -> text up to the next `## ` heading (lower-cased headings). HTML comments are guidance, not content."""
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    marks = list(SECTION.finditer(body))
    return {m.group(1).strip().lower(): body[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(body)]
            for i, m in enumerate(marks)}


DECISIONS = "decisions taken during the ship"   # spec 141: suggested answers an unattended system ship took for the user


def decisions(body: str) -> list[str]:
    """The bullets of a repo spec's `## Decisions taken during the ship` section (spec 141), in order; [] without one."""
    text = sections(body).get(DECISIONS) or ""
    return [ln[2:].strip() for ln in text.splitlines() if ln.startswith("- ") and ln[2:].strip()]


@dataclass
class AC:
    id: str
    spec_no: str
    withdrawn: bool
    smoke: bool = False
    superseded_by: str | None = None
    guard: bool = False


@dataclass
class Spec:
    dir: Path
    meta: dict
    body: str
    plan: tuple[dict, str] | None = None
    errors: list[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.dir.name

    @property
    def number(self) -> str:
        return self.id.split("-", 1)[0]

    @property
    def status(self) -> str:
        return str(self.meta.get("status", ""))

    def acs(self) -> list[AC]:
        text = sections(self.body).get("acceptance criteria", "")
        import spec_replace
        return [AC(m.group(2), m.group(3), bool(m.group(1)), bool(SMOKE_MARK.search(ln)),
                   s.group(2) if (s := spec_replace.SUPERSEDED.match(ln)) else None, bool(GUARD_MARK.search(ln)))
                for ln in text.splitlines() if (m := AC_LINE.match(ln))]

    def active_acs(self) -> list[str]:
        return [a.id for a in self.acs() if not a.withdrawn]

    def smoke_acs(self) -> list[str]:
        """Active criteria marked `(smoke)` (spec 091), in order."""
        return [a.id for a in self.acs() if a.smoke and not a.withdrawn]

    def guard_acs(self) -> list[str]:
        """Active criteria marked `(guard)` (spec 234), in order."""
        return [a.id for a in self.acs() if a.guard and not a.withdrawn]

    def assumptions(self, *, revised: bool = False) -> list[str]:
        """The bullets of `## Assumptions` (spec 149): decisions the product-manager took by default and the user approves with
        the spec. A revised one is struck through (`~~…~~`) and kept; `revised=True` returns those instead."""
        text = sections(self.body).get("assumptions", "")
        items = [ln.strip()[2:].strip() for ln in text.splitlines() if re.match(r"^\s*[-*]\s+\S", ln)]
        items = [i for i in items if i.rstrip(".").lower() not in {"none", "n/a"}]
        return [i for i in items if i.startswith("~~") == revised]

    def open_questions(self) -> list[str]:
        text = sections(self.body).get("open questions", "")
        items = [ln.strip()[2:].strip() for ln in text.splitlines() if re.match(r"^\s*[-*]\s+\S", ln)]
        return [i for i in items if not i.startswith("~~") and i.rstrip(".").lower() not in {"none", "n/a"}]

    def ac_hash(self) -> str:
        import spec_replace
        text = spec_replace.hash_text(sections(self.body).get("acceptance criteria", ""))
        return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:12]


# ---------------- discovery ----------------

def specs_dir(root: Path) -> Path:
    return root / SPECS_DIR


def scan(root: Path) -> tuple[list[Spec], list[BrokenSpec]]:
    """Readable specs and the broken ones (never drops either)."""
    d = specs_dir(root)
    good: list[Spec] = []
    bad: list[BrokenSpec] = []
    for p in sorted(d.iterdir()) if d.is_dir() else []:
        if (p / "spec.md").is_file():
            try:
                good.append(read(p))
            except BrokenSpec as e:
                bad.append(e)
    return good, bad


def all_specs(root: Path) -> list[Spec]:
    return scan(root)[0]


def read(sdir: Path) -> Spec:
    root = sdir.parents[2]
    meta, body = load(sdir / "spec.md", root)
    plan = load(sdir / "plan.md", root) if (sdir / "plan.md").is_file() else None
    return Spec(sdir, meta, body, plan)


def find(root: Path, ref: str) -> Spec:
    """A spec by full id (`007-price-alerts`), number (`007`, `7`) or slug."""
    specs, bad = scan(root)
    num = ref.zfill(3) if ref.isdigit() else None
    hits = [s for s in [*specs, *bad] if s.id == ref or s.id.split("-", 1)[0] == num or s.id.split("-", 1)[-1] == ref]
    if len(hits) != 1:
        known = ", ".join(sorted(s.id for s in [*specs, *bad])) or "none"
        raise PlatformError(f"no single spec matches '{ref}' (specs: {known})", hint="run `cplat spec list`")
    if isinstance(hits[0], BrokenSpec):
        raise hits[0]
    return hits[0]


def find_switching(root: Path, ref: str) -> Spec:
    """#1696: `find`; when the checkout is not on the spec's branch, the spec on its `feature/<id>` branch (switched to)."""
    import subprocess
    try:
        return find(root, ref)
    except PlatformError as err:
        num = ref.zfill(3) if ref.isdigit() else None
        heads = subprocess.run(["git", "for-each-ref", "--format=%(refname:short)", "refs/heads/feature/"], cwd=root,
                               capture_output=True, text=True).stdout.split()
        names = [b for b in heads if (bid := b.split("/", 1)[1]) == ref or bid.split("-", 1)[0] == num or bid.split("-", 1)[-1] == ref]
        if len(names) != 1:
            raise err from None
        done = subprocess.run(["git", "checkout", "-q", names[0]], cwd=root, capture_output=True, text=True)
        if done.returncode != 0:
            raise PlatformError(f"{err}; its branch {names[0]} could not be checked out: {done.stderr.strip()}") from None
        return find(root, ref)


def next_number(root: Path) -> int:
    """The next free spec number over main, pushed branches and open PRs (spec 183)."""
    import specnumbers
    return specnumbers.next_number(root)[0]


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if len(slug) > 40:  # cut at a word boundary
        slug = slug[:41].rsplit("-", 1)[0] if "-" in slug[:41] else slug[:40]
    return slug.rstrip("-") or "spec"


def repo_shape(root: Path) -> str | None:
    import settings
    import shapecmd
    try:
        return shapecmd.route(root)["shape"]
    except settings.ShapeDeclarationError:
        raise
    except PlatformError:
        return None  # shape-less repo (the platform itself): specs work, shape matching is skipped


def test_globs(shape: str | None) -> list[str]:
    """The shape's test globs from shapes.yml, else the default; callers with a repo use `repo_test_globs` (#1173)."""
    entry = next((s for s in core.registry.load() if s["id"] == shape), None) if shape else None
    return (entry or {}).get("test_globs") or DEFAULT_TEST_GLOBS


def test_globs_source(root: Path | None, shape: str | None) -> tuple[list[str], str]:
    """(effective test globs, where they come from) (#1173): the repo's `test_globs` in .platform-settings.yml, else the
    shape's in shapes.yml, else the default. Raises PlatformError for an invalid override."""
    import settings
    override = settings.test_globs(root) if root is not None else None
    if override:
        return override, f"{settings.PROJECT_FILE} test_globs"
    entry = next((s for s in core.registry.load() if s["id"] == shape), None) if shape else None
    return test_globs(shape), (f"shapes.yml ({shape})" if (entry or {}).get("test_globs") else "default")


def repo_test_globs(root: Path | None, shape: str | None) -> list[str]:
    """The effective test globs of the repo at `root` for `shape` (#1173); see `test_globs_source`."""
    return test_globs_source(root, shape)[0]


def smoke_tag(shape: str | None) -> re.Pattern | None:
    """The shape's smoke-test tag (spec 091); None for shapes without deployment. No shape: service-python's."""
    entry = next((s for s in core.registry.load() if s["id"] == (shape or "service-python")), None)
    tag = (entry or {}).get("smoke_tag")
    return re.compile(tag) if tag else None


def smoke_globs(shape: str | None, root: Path | None = None) -> list[str]:
    """The shape's smoke globs, else the effective test globs (the repo's `test_globs` override when `root` is given)."""
    entry = next((s for s in core.registry.load() if s["id"] == shape), None) if shape else None
    return (entry or {}).get("smoke_globs") or (repo_test_globs(root, shape) if root is not None else test_globs(shape))


# ---------------- check ----------------

def spec_shape(spec: Spec, repo_shape: str | None) -> str | None:
    """A spec's own shape, else the repo's unless that is a declared shape (specs written before it stay shape-less)."""
    return spec.meta.get("shape") or (None if repo_shape in core.registry.declared_ids() else repo_shape)


def check(spec: Spec, *, require: str | None = None, shape: str | None = None) -> list[str]:
    errs: list[str] = []
    meta = spec.meta
    for k in ("spec_id", "title", "status", "priority"):
        if k not in meta:
            errs.append(f"spec.md: missing key '{k}'")
    if not SPEC_ID.match(spec.id):
        errs.append(f"folder '{spec.id}' must be <NNN>-<slug> (lowercase, hyphens)")
    if meta.get("spec_id") != spec.id:
        errs.append(f"spec.md: spec_id '{meta.get('spec_id')}' must equal the folder name '{spec.id}'")
    if spec.status not in STATUSES:
        errs.append(f"spec.md: status must be one of {STATUSES}")
    if meta.get("priority") not in PRIORITIES:
        errs.append(f"spec.md: priority must be one of {sorted(PRIORITIES)}")
    if "explored" in meta and not isinstance(meta["explored"], bool):
        errs.append("spec.md: explored must be true or false")
    errs += envlimit.field_errors(meta)          # spec 190: the environments the spec's behaviour may run in
    import spec_ux
    errs += spec_ux.field_errors(meta) + spec_ux.file_errors(spec)   # spec 219: the ux field and ux.md
    import spec_docs
    errs += spec_docs.field_errors(meta)         # spec 261: the docs field
    known = {s["id"] for s in core.registry.load_all()}
    if meta.get("shape") and meta["shape"] not in known:
        errs.append(f"spec.md: unknown shape '{meta['shape']}' (valid: {', '.join(sorted(known))})")
    if shape and meta.get("shape") and meta["shape"] != shape:
        errs.append(f"spec.md: shape '{meta['shape']}' but this repo is '{shape}'")
    acs = spec.acs()
    ids = [a.id for a in acs]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        errs.append(f"duplicate acceptance criterion {dup}")
    for a in acs:
        if a.spec_no != spec.number:
            errs.append(f"{a.id} belongs to spec {a.spec_no}, not {spec.number} (ids are AC-{spec.number}.<n>)")
    eff_shape = spec_shape(spec, shape)
    if eff_shape in known and smoke_tag(eff_shape) is None:
        errs += [f"{ac}: (smoke) needs a deployable shape ({eff_shape} has no smoke tests)" for ac in spec.smoke_acs()]
    rank = RANK.get(spec.status, -1)  # superseded has no rank: it never satisfies --require
    if require and rank < RANK[require]:
        errs.append(f"status is '{spec.status}', needs '{require}' or later"
                    + (f" — approve it with `/component:spec approve {spec.number}`" if require == "approved" else ""))
    if spec.status == "superseded":
        return errs
    import roadmap
    if spec.dir.is_absolute():   # spec 245: a relative folder (the dispatcher's snapshot rebuild) has no repo root to read
        errs += [f"spec.md: {e}" for e in roadmap.field_errors(meta, spec.dir.parents[2])]
    import spec_replace
    if spec_replace.markers(spec):   # spec 183: scan the repo only when a criterion says it replaces another
        by_number = {s.number: s for s in all_specs(spec.dir.parents[2])}
        errs += spec_replace.errors(spec, by_number)
    if rank >= RANK["approved"]:
        if not spec.active_acs() and not any(a.superseded_by for a in spec.acs()):   # all replaced is fine (spec 183)
            errs.append("an approved spec needs at least one acceptance criterion (AC-<NNN>.<n>)")
        if spec.open_questions():
            errs.append(f"{len(spec.open_questions())} open question(s) left; answer them before approving")
    amended = spec.status == "draft" and spec.plan and plan_hash(spec, spec.plan[0]) != spec.ac_hash()
    if spec.plan and not amended:   # an amended draft's plan predates its criteria; approve sets it aside (#208)
        errs += [f"plan.md: {e}" for e in check_plan(spec, *spec.plan)]
        import spec_ux
        errs += spec_ux.link_errors(spec)   # #1765: the plan or design names ux.md
    return errs


def plan_hash(spec: Spec, meta: dict) -> str:
    """The plan's `spec_hash` as written (#536): YAML reads an all-digit hash as an integer, a leading 0 even as octal,
    so it is taken from the text of plan.md, not from the parsed value."""
    path = spec.dir / "plan.md"
    m = re.search(r"^spec_hash:\s*[\"']?([0-9a-fA-F]+)", path.read_text(), re.M) if path.is_file() else None
    return m.group(1) if m else str(meta.get("spec_hash"))


# #1218: the files that declare or lock third-party packages, by file name; `*.csproj` by suffix. #1239: also the files
# that pin the dev environment's tools (devbox packages such as a database server the test fixtures start, the .NET SDK
# and tools) and that pnpm install writes beside its lock file, since the acceptance tests need them as much as a library.
DEPENDENCY_FILES = {"pyproject.toml", "uv.lock", "poetry.lock", "package.json", "package-lock.json", "pnpm-lock.yaml",
                    "pnpm-workspace.yaml", "npm-shrinkwrap.json", "yarn.lock", "go.mod", "go.sum", "pom.xml", "build.gradle",
                    "build.gradle.kts", "gradle.lockfile", "libs.versions.toml", "packages.lock.json",
                    "Directory.Packages.props", "global.json", "dotnet-tools.json", "devbox.json", "devbox.lock"}


def dependency_file(path: str) -> bool:
    name = str(path).rsplit("/", 1)[-1]
    return name in DEPENDENCY_FILES or name.endswith(".csproj") or (name.startswith("requirements") and name.endswith(".txt"))


def before_tests(task: dict) -> bool:
    """#1218: a dependency task (only dependency files, no criteria) runs before the acceptance tests that import its packages."""
    files = task.get("files") or []
    return (not task.get("repo") and not task.get("covers") and bool(files)
            and all(dependency_file(f) for f in files))


def _dependency_errors(spec: Spec, tasks: list[dict]) -> list[str]:
    """#1218: a new package is added by a dependency task, never by a task that also writes code, because the acceptance
    tests run before that code. Plans of a spec that is building or later are left alone, since their tests already ran."""
    if RANK.get(spec.status, 9) >= RANK["building"]:
        return []
    errs = []
    for t in tasks:
        files = [str(f) for f in t.get("files") or []]
        deps = [f for f in files if dependency_file(f)]
        if t.get("repo") or t.get("done") or not deps or before_tests(t):
            continue
        errs.append(f"task {t.get('id', '<no id>')}: {', '.join(deps)} beside code or criteria: move the dependency change "
                    "into its own task with only those files, `covers: []` and `depends_on: []`, which the build runs "
                    "before the acceptance tests that import the packages (#1218)")
    for t in tasks:
        if before_tests(t) and t.get("depends_on"):
            errs.append(f"task {t.get('id', '<no id>')}: a dependency task runs before the acceptance tests, so it "
                        "cannot depend on another task (#1218)")
    return errs


def _protected_errors(spec: Spec, tasks: list[dict]) -> list[str]:
    """#1373: Claude Code protects files under `.claude/` (sensitive files), so no unattended agent can write them and a
    task naming one holds every ship for a person. Plans of a spec that is building or later are left alone."""
    if RANK.get(spec.status, 9) >= RANK["building"]:
        return []
    errs = []
    for t in tasks:
        hit = [str(f) for f in t.get("files") or [] if str(f).removeprefix("./").startswith(".claude/")]
        if hit and not t.get("repo") and not t.get("done"):
            errs.append(f"task {t.get('id', '<no id>')}: {', '.join(hit)} is under .claude/, which Claude Code protects, so "
                        "an unattended coder cannot write it: record project notes and skeleton deviations in "
                        "docs/project-notes.md (CLAUDE.md loads it); any other .claude/ change is a human_steps entry (#1373)")
    return errs


def check_plan(spec: Spec, meta: dict, _body: str) -> list[str]:
    errs: list[str] = []
    for k in ("spec_id", "spec_hash", "tasks"):
        if k not in meta:
            errs.append(f"missing key '{k}'")
    if errs:
        return errs
    if meta["spec_id"] != spec.id:
        errs.append(f"spec_id '{meta['spec_id']}' must be '{spec.id}'")
    if spec.meta.get("shape") and meta.get("shape") != spec.meta["shape"]:
        errs.append(f"shape '{meta.get('shape')}' must equal the spec's shape '{spec.meta['shape']}'")
    if plan_hash(spec, meta) != spec.ac_hash():
        errs.append("the acceptance criteria changed after this plan was written; re-plan with `/component:plan "
                    f"{spec.number}` (or set spec_hash: {spec.ac_hash()} if the change does not affect the tasks)")
    tasks = meta["tasks"]
    if not isinstance(tasks, list) or not tasks:
        return errs + ["tasks must be a non-empty list"]
    tids = [t.get("id") for t in tasks]
    if len(tids) != len(set(tids)):
        errs.append("duplicate task ids")
    active, all_ids = set(spec.active_acs()), {a.id for a in spec.acs()}
    superseded = {a.id for a in spec.acs() if a.superseded_by}
    covered: set[str] = set()
    for t in tasks:
        tid = t.get("id", "<no id>")
        for k in ("id", "title", "files", "covers", "parallel_safe", "depends_on"):
            if k not in t:
                errs.append(f"task {tid}: missing '{k}'")
        for d in t.get("depends_on") or []:
            if d not in tids:
                errs.append(f"task {tid}: depends_on unknown task '{d}'")
        for c in t.get("covers") or []:
            if c not in all_ids:
                errs.append(f"task {tid}: covers unknown criterion '{c}'")
            elif c not in active and c not in superseded:
                errs.append(f"task {tid}: covers withdrawn criterion '{c}'")
        covered |= set(t.get("covers") or [])
        if "done" in t and not isinstance(t["done"], bool):
            errs.append(f"task {tid}: done must be true/false")
        if "repo" in t:
            errs += _gitops_task_errors(spec, t)
    steps = meta.get("human_steps")
    if steps is not None and not (isinstance(steps, list) and all(isinstance(s, str) and s.strip() for s in steps)):
        errs.append("human_steps must be a list of non-empty strings")
    for a in sorted(active - covered):
        errs.append(f"{a} is not covered by any task")
    errs += _dependency_errors(spec, [t for t in tasks if isinstance(t, dict)])
    errs += _protected_errors(spec, [t for t in tasks if isinstance(t, dict)])
    if errs:
        return errs
    try:
        levels = topo_levels(tasks)
    except PlatformError as e:
        return [str(e)]
    by_id = {t["id"]: t for t in tasks}
    for level in levels:
        par = [by_id[i] for i in level if by_id[i].get("parallel_safe")]
        for i, a in enumerate(par):
            for b in par[i + 1:]:
                both = sorted(set(a["files"]) & set(b["files"]))
                if both:
                    errs.append(f"tasks {a['id']} and {b['id']} are parallel_safe at the same level but share {', '.join(both)}")
    return errs


GITOPS_ORDERS = ("before-merge", "after-release")


def _gitops_task_errors(spec: Spec, t: dict) -> list[str]:
    """Spec 076: a task with `repo:` changes a linked system repo; ship opens and merges it around the deploy."""
    tid, errs = t.get("id", "<no id>"), []
    if t.get("order") not in GITOPS_ORDERS:
        errs.append(f"task {tid}: a gitops task needs order: {' | '.join(GITOPS_ORDERS)}")
    if not t.get("files"):
        errs.append(f"task {tid}: a gitops task needs the files it changes in {t['repo']}")
    apps = t.get("apps", [])
    if not (isinstance(apps, list) and all(isinstance(a, str) for a in apps)):
        errs.append(f"task {tid}: apps must be a list of Argo CD application names")
    link = spec.dir.parents[2] / ".platform-app.yml"
    linked = re.findall(r"^\s*-\s*([^\s#]+/[^\s#]+)", link.read_text(), re.M) if link.is_file() else []
    if t["repo"] not in linked:
        errs.append(f"task {tid}: repo {t['repo']} is not a system repo of this repo (.platform-app.yml lists: "
                    f"{', '.join(linked) or 'none'})")
    return errs


def topo_levels(tasks: list[dict]) -> list[list[str]]:
    deps = {t["id"]: set(t.get("depends_on") or []) for t in tasks}
    levels: list[list[str]] = []
    done: set[str] = set()
    while len(done) < len(deps):
        ready = sorted(i for i, d in deps.items() if i not in done and d <= done)
        if not ready:
            raise PlatformError("dependency cycle among tasks: " + ", ".join(sorted(set(deps) - done)))
        levels.append(ready)
        done |= set(ready)
    return levels


# ---------------- trace ----------------

def trace(root: Path, spec: Spec, globs: list[str]) -> dict[str, list[str]]:
    """AC id -> test files that mention it (by name or comment). `AC-007.1` never matches `AC-007.10`."""
    skip = len(root.parts)      # the parts below the root, without building a relative Path per file
    files = sorted({p for g in globs for p in root.glob(g)
                    if p.suffix not in _IGNORED_SUFFIXES and not _IGNORED_DIRS.intersection(p.parts[skip:]) and p.is_file()})
    texts = {p: p.read_text(errors="ignore") for p in files}
    out: dict[str, list[str]] = {}
    for ac in spec.active_acs():
        pat = re.compile(re.escape(ac) + r"(?!\d)")
        out[ac] = [str(p.relative_to(root)) for p, t in texts.items() if ac in t and pat.search(t)]     # `in` skips most files cheaply
    return out


def smoke_trace(root: Path, spec: Spec, globs: list[str], tag: re.Pattern) -> dict[str, list[str]]:
    """Smoke criterion -> files that name its id and carry the smoke tag (file level, spec 091)."""
    files = sorted({p for g in globs for p in root.glob(g) if p.is_file() and not _ignored(p.relative_to(root))})
    texts = {p: t for p in files if tag.search(t := p.read_text(errors="ignore"))}
    out: dict[str, list[str]] = {}
    for ac in spec.smoke_acs():
        pat = re.compile(re.escape(ac) + r"(?!\d)")
        out[ac] = [str(p.relative_to(root)) for p, t in texts.items() if pat.search(t)]
    return out


def _smoke_traced(root: Path, spec: Spec, shape: str | None) -> dict[str, list[str]]:
    tag = smoke_tag(shape)
    if not spec.smoke_acs() or tag is None:
        return {}
    return smoke_trace(root, spec, smoke_globs(shape, root), tag)


class Orphan(NamedTuple):
    file: str
    id: str
    spec_id: str
    kind: str     # "withdrawn" | "unknown"


def orphan_tests(root: Path, specs: list[Spec], globs: list[str]) -> list[Orphan]:
    """Test references to withdrawn or unknown criteria of the given specs (spec 109), sorted by file, then id."""
    by_number = {s.number: s for s in specs}
    files = sorted({p for g in globs for p in root.glob(g) if p.is_file() and not _ignored(p.relative_to(root))})
    found: set[Orphan] = set()
    for p in files:
        rel = str(p.relative_to(root))
        for ac_id in set(AC_ANY.findall(p.read_text(errors="ignore"))):
            s = by_number.get(ac_id[3:].split(".", 1)[0])
            if s is None:
                continue
            acs = {a.id: a for a in s.acs()}
            if ac_id not in acs:
                found.add(Orphan(rel, ac_id, s.id, "unknown"))
            elif acs[ac_id].withdrawn:
                found.add(Orphan(rel, ac_id, s.id, "withdrawn"))
    return sorted(found, key=lambda o: (o.file, o.id))


_IGNORED_SUFFIXES = frozenset({".pyc", ".pyo", ".class"})
_IGNORED_DIRS = frozenset({"node_modules", ".venv", ".devbox", ".git", "target", "dist", ".next", "__pycache__"})


def _ignored(rel: Path) -> bool:
    return rel.suffix in _IGNORED_SUFFIXES or any(part in _IGNORED_DIRS for part in rel.parts)


# ---------------- test-diff (spec 048) ----------------

AC_ANY = re.compile(r"AC-\d{3,}\.\d+(?!\d)")


def _py_shape(src: str) -> list[str]:
    """Top-level statements as AST dumps: formatting, comments and line numbers do not count; runs of imports are
    sorted at every level, also inside a fixture (formatters reorder them, #519); string constants are compared with
    whitespace collapsed."""
    import ast

    def sorted_imports(stmts):
        out, run = [], []
        for node in stmts:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                run.append(node)
                continue
            out += sorted(run, key=ast.dump)
            run = []
            out.append(node)
        return out + sorted(run, key=ast.dump)

    class _Normalise(ast.NodeTransformer):
        def visit_Constant(self, node):
            if isinstance(node.value, str):
                return ast.copy_location(ast.Constant(" ".join(node.value.split())), node)
            return node

        def generic_visit(self, node):
            super().generic_visit(node)
            if not isinstance(node, ast.Module):
                for field in ("body", "orelse", "finalbody"):
                    stmts = getattr(node, field, None)
                    if isinstance(stmts, list) and stmts and isinstance(stmts[0], ast.stmt):
                        setattr(node, field, sorted_imports(stmts))
            return node

    tree = _Normalise().visit(ast.parse(src))
    out, run = [], []
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            run.append(ast.dump(node))
            continue
        out += sorted(run)
        run = []
        out.append(ast.dump(node))
    return out + sorted(run)


def formatting_only(old: str, new: str, name: str) -> tuple[bool, str]:
    """True when `new` differs from `old` only in formatting (spec 048); else False and the first difference."""
    if set(AC_ANY.findall(old)) != set(AC_ANY.findall(new)):   # spec 169: a new test may name its criterion again
        return False, f"criterion ids changed: {sorted(set(AC_ANY.findall(old)) ^ set(AC_ANY.findall(new)))}"
    if name.endswith(".py"):
        try:
            a, b = _py_shape(old), _py_shape(new)
        except SyntaxError as e:
            return False, f"does not parse: {e.msg} (line {e.lineno})"
        if a == b:
            return True, ""
        i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        return False, f"top-level statement {i + 1} differs" + (" (statements added or removed)" if len(a) != len(b) else "")
    squash = lambda t: re.sub(r"\s+", "", t)  # noqa: E731
    if squash(old) == squash(new):
        return True, ""
    a, b = squash(old), squash(new)
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return False, f"differs near …{b[max(0, i - 20):i + 20]}…"


# spec 160: line-level linter suppressions that name a rule; file-wide or rule-less ones never match
_SUPPRESS = [
    re.compile(r"[ \t]*//[ \t]?nolint:[\w-]+(?:,[\w-]+)*(?:[ \t]*//[^\n]*)?"),                       # Go
    re.compile(r"[ \t]*#[ \t]*noqa:[ \t]*[A-Z]+[0-9]+(?:[ \t]*,[ \t]*[A-Z]+[0-9]+)*"),                # Python
    re.compile(r"[ \t]*#[ \t]*type:[ \t]*ignore\[[\w-]+(?:,[ \t]*[\w-]+)*\]"),                         # Python
    re.compile(r"^[ \t]*//[ \t]*eslint-disable-next-line[ \t]+[@\w/-]+(?:[ \t]*,[ \t]*[@\w/-]+)*(?:[ \t]+--[^\n]*)?\n", re.M),  # TS/JS
    re.compile(r"^[ \t]*@SuppressWarnings\((?:\"[\w-]+\"|\{[ \t]*\"[\w-]+\"(?:[ \t]*,[ \t]*\"[\w-]+\")*[ \t]*\})\)[ \t]*\n"
               r"(?=(?:[ \t]*@[^\n]*\n)*[ \t]*(?:public|protected|private|static|final|void|[\w<>\[\]]+[ \t]+\w+[ \t]*\())", re.M),  # Java, on a method
]
_BARE = re.compile(r"//[ \t]?nolint(?![:\w])|#[ \t]*noqa(?![:\w])|#[ \t]*type:[ \t]*ignore(?!\[)|"
                   r"//[ \t]*eslint-disable-next-line[ \t]*(?:--[^\n]*)?$", re.M)
_FILE_WIDE = re.compile(r"^package[^\n]*//[ \t]?nolint|#[ \t]*(?:ruff|flake8):[ \t]*noqa|/\*[ \t]*eslint-disable[ \t]*\*/", re.M)


def suppressions(text: str) -> list[tuple[int, str]]:
    """The line-level, rule-naming suppressions in `text` (spec 160): (line, as written)."""
    return sorted((text.count("\n", 0, m.start() + len(m.group(0)) - len(m.group(0).lstrip())) + 1, m.group(0).strip())
                  for rx in _SUPPRESS for m in rx.finditer(text))


def _without_suppressions(text: str) -> str:
    for rx in _SUPPRESS:
        text = rx.sub(lambda m: "\n" if m.group(0).endswith("\n") else "", text)
    return text


def suppression_only(old: str, new: str, name: str) -> tuple[bool, str]:
    """Spec 160 (AC-160.1, AC-160.2): `new` only adds line-level suppressions that name a rule to `old`."""
    if len(_FILE_WIDE.findall(new)) > len(_FILE_WIDE.findall(old)):
        return False, "adds a file-wide suppression"
    if len(_BARE.findall(new)) > len(_BARE.findall(old)):
        return False, "adds a suppression that names no rule"
    before, after = [s for _, s in suppressions(old)], suppressions(new)
    added = list(after)
    for s in before:
        hit = next((a for a in added if a[1] == s), None)
        if hit is None:
            return False, ""                       # a suppression was removed or changed: not only added
        added.remove(hit)
    if not added:
        return False, ""
    ok, _ = formatting_only(_without_suppressions(old), _without_suppressions(new), name)
    return (True, "lint suppression only: " + "; ".join(f"line {n} `{s}`" for n, s in added)) if ok else (False, "")


# spec 165: a test the agents tightened keeps its tests and assertions and adds no skip
_TEST_DEFS = [
    re.compile(r"^[ \t]*(?:async[ \t]+)?def[ \t]+(test\w*)", re.M),                                   # Python
    re.compile(r"\b(?:it|test)(?:\.(?:concurrent|only|skip|todo|fixme|each\([^)]*\)))?\(\s*([\"'`])(.+?)\1"),                # TS/JS
    re.compile(r"^func[ \t]+(Test\w+)[ \t]*\(", re.M),                                                # Go
    re.compile(r"@Test\b(?:\s*@\w+(?:\([^)]*\))?)*\s*(?:(?:public|protected|private)\s+)?void\s+(\w+)\s*\("),  # Java
]
_ASSERTS = re.compile(r"\bassert\b|\bexpect(?:\.\w+)?\(|\bassert[A-Z]\w*\(|\bt\.(?:Error|Errorf|Fatal|Fatalf|Fail|FailNow)\b|"
                      r"\b(?:require|assert)\.\w+\(")
_SKIPS = re.compile(r"pytest\.mark\.(?:skip|skipif|xfail)|pytest\.(?:skip|xfail)\(|\b(?:it|test|describe)\.(?:skip|todo|fixme)\b|"
                    r"\btest\.fixme\(|\bt\.Skip(?:f|Now)?\(|@Disabled\b|@Ignore\b|\bxit\(|\bxdescribe\(")


def _test_names(text: str) -> set[str]:
    return {m.group(m.lastindex) for rx in _TEST_DEFS for m in rx.finditer(text)}


def tightening(old: str, new: str, name: str) -> tuple[bool, str]:
    """Spec 165 (AC-165.1): `new` may be a stricter `old`: same criterion ids, no test removed or newly skipped, no
    fewer assertions. Not a proof of strictness: the obvious weakenings are refused and every tightening is listed."""
    if set(AC_ANY.findall(old)) != set(AC_ANY.findall(new)):   # spec 169: a new test may name its criterion again
        return False, f"criterion ids changed: {sorted(set(AC_ANY.findall(old)) ^ set(AC_ANY.findall(new)))}"
    gone = sorted(_test_names(old) - _test_names(new))
    if gone:
        return False, f"test removed or renamed: {', '.join(gone)}"
    if len(_SKIPS.findall(new)) > len(_SKIPS.findall(old)):
        return False, "adds a skip"
    a, b = len(_ASSERTS.findall(old)), len(_ASSERTS.findall(new))
    if b < a:
        return False, f"fewer assertions ({a} before, {b} now)"
    if old == new:
        return False, "unchanged"
    return True, ""


def _assert_lines(text: str) -> list[str]:
    """The trimmed assertion statements' lines: each `_ASSERTS` line plus the lines continuing it until its brackets balance."""
    out: list[str] = []
    depth = 0
    for line in text.splitlines():
        if depth <= 0 and not _ASSERTS.search(line):
            continue
        if depth <= 0:
            depth = 0
        out.append(line.strip())
        depth += sum(line.count(c) for c in "([{") - sum(line.count(c) for c in ")]}")
    return out


def _def_texts(text: str) -> list[str]:
    return [m.group(0).strip() for rx in _TEST_DEFS for m in rx.finditer(text)]


def type_only(old: str, new: str, name: str) -> tuple[bool, str]:
    """Spec 179 (AC-179.4): only lines that are no test definition, assertion or criterion id differ (annotations, casts, imports)."""
    from collections import Counter
    if Counter(AC_ANY.findall(old)) != Counter(AC_ANY.findall(new)):
        return False, "criterion ids changed"
    if Counter(_def_texts(old)) != Counter(_def_texts(new)):
        return False, "test definitions changed"
    if len(_SKIPS.findall(new)) > len(_SKIPS.findall(old)):
        return False, "adds a skip"
    if Counter(_assert_lines(old)) != Counter(_assert_lines(new)):
        return False, "assertion lines changed"
    if old == new:
        return False, "unchanged"
    return True, ""


def frozen_base(root: Path, base: str) -> str:
    """Spec 169: in a unit-mode run the acceptance tests freeze when the `red-tests` unit ends, not at its first
    'acceptance tests for' commit. When `<git dir>/cplat-units.json` records that unit done at a commit that `base` is an
    ancestor of and HEAD descends from, that commit is the base; otherwise `base` is."""
    import subprocess
    d = core.git_dir(root)
    try:
        data = json.loads((d / "cplat-units.json").read_text()) if d else {}
    except (OSError, ValueError):
        return base
    unit = next((u for u in data.get("units") or [] if isinstance(u, dict) and u.get("id") == "red-tests"), None)
    end = unit.get("commit") if unit and unit.get("status") == "done" else None
    if not end or _red_sha(root, end) == _red_sha(root, base):
        return base

    def ancestor(a: str, b: str) -> bool:
        return subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", a, b], capture_output=True).returncode == 0
    return end if ancestor(base, end) and ancestor(end, "HEAD") else base


def judged_specs(root: Path) -> list[Spec]:
    """Spec 200 (AC-200.7): the `building` specs plus the spec of this clone's unfinished ship run (phase not `done`), whose
    status is already `done` in the `pr` and `land` phases; a missing or broken state file adds nothing."""
    specs = all_specs(root)
    out = [s for s in specs if s.status == "building"]
    d = core.git_dir(root)
    try:
        st = json.loads((d / "cplat-ship.json").read_text()) if d else {}
        sid = "" if st.get("phase") == "done" else str(st.get("spec") or "")
    except (OSError, ValueError, AttributeError):
        return out
    return out + [s for s in specs if sid and s.id == sid and s not in out]


def test_diff(root: Path, base: str, files: list[str], *, red: str | None = None,
              notes: list[str] | None = None) -> dict[str, tuple[bool, str]]:
    """Each changed test file against `base`. Default: files under the shape's `test_globs` (never `docs/` or `*.md`, spec 063)
    that name a criterion of a `building` spec. A file that did not exist at `base` and that a task of a `building`
    spec's plan lists in `files:` is the build's own new file, not a changed acceptance test, and is left out.
    Spec 200: "building" includes the spec of the clone's unfinished ship run (`judged_specs`), so the `pr` and `land`
    phases judge the frozen tests too.
    Spec 172: when a `building` spec's red-tests commit lies between `red` (the base as typed) and HEAD, only the files that
    step committed are checked; otherwise the selection above applies and `notes` gets one line saying so."""
    import fnmatch
    import subprocess
    import testdiff_select
    frozen = None
    explicit = bool(files)
    if not files:
        frozen = testdiff_select.frozen_files(root, red or base, base, judged_specs(root))
        if frozen is not None:
            changed = subprocess.run(["git", "-C", str(root), "diff", "--name-only", base], capture_output=True, text=True,
                                     check=True).stdout.split()
            files = [f for f in changed if f in frozen]
        elif notes is not None:
            notes.append(f"fallback: no 'acceptance tests for' commit of a building spec between {_red_sha(root, red or base)[:7]} "
                         "and HEAD; checking every changed test file that names a criterion of a building spec "
                         "(as before spec 172)")
    if not files and frozen is None:
        changed = subprocess.run(["git", "-C", str(root), "diff", "--name-only", base], capture_output=True, text=True,
                                 check=True).stdout.split()
        building = judged_specs(root)
        ids = {a for s in building for a in (x.id for x in s.acs())}
        planned = [str(p) for s in building if s.plan for t in (s.plan[0].get("tasks") or []) if isinstance(t, dict)
                   for p in (t.get("files") or [])]
        tests = {str(p.relative_to(root)) for g in repo_test_globs(root, repo_shape(root)) for p in root.glob(g)}   # spec 063

        def created_by_plan(f: str) -> bool:
            if not any(p == f or (p.endswith("/") and f.startswith(p)) or fnmatch.fnmatch(f, p) for p in planned):
                return False
            return subprocess.run(["git", "-C", str(root), "cat-file", "-e", f"{base}:{f}"], capture_output=True).returncode != 0

        files = [f for f in changed if f in tests and (root / f).is_file() and not _ignored(Path(f))
                 and not f.startswith("docs/") and not f.endswith(".md")
                 and set(AC_ANY.findall((root / f).read_text(errors="ignore"))) & ids and not created_by_plan(f)]
    out = {}
    texts: dict[str, tuple[str, str]] = {}
    import testdiff_added                                  # spec 230: added tests, a new test file in the fallback
    active = {i for s in judged_specs(root) for i in s.active_acs()}
    fallback = frozen is None and not explicit
    for f in files:
        old = subprocess.run(["git", "-C", str(root), "show", f"{base}:{f}"], capture_output=True, text=True)
        new = (root / f).read_text() if (root / f).is_file() else ""
        if old.returncode != 0 or not new:
            made = testdiff_added.judge_new(new, f, active) if fallback and new else None
            out[f] = (True, made) if made else (False, "new or deleted file")
            continue
        lint = suppression_only(old.stdout, new, f)        # spec 160: before formatting, as a comment can be formatting
        if lint[0] or lint[1]:
            out[f] = lint
        else:
            import testdiff_neutral                        # spec 205: comments, docstrings, static imports change no assertion
            fmt = formatting_only(old.stdout, new, f)
            why = testdiff_neutral.judge(old.stdout, new, f)
            if why:
                out[f] = (True, why)
            elif fmt[0]:
                out[f] = fmt
            else:
                added = testdiff_added.judge(old.stdout, new, f, active)
                out[f] = (True, added) if added else fmt
        texts[f] = (old.stdout, new)
    approved = _approvals(root, base)
    for f, (ok, _) in out.items():
        rec = approved.get(f)
        if not ok and rec and rec.get("sha256") == _content_hash(root / f):
            if rec.get("kind") == "corrected":    # spec 269: pending the person's approval before the merge
                out[f] = (True, f"pending correction ({rec.get('correction_kind')}): {rec.get('reason')}")
                continue
            who = {"tightened": "tightened by an agent",
                   "deferred": f"deferred approval (rule: {rec.get('rule')})"}.get(rec.get("kind"), "approved by the user")
            out[f] = (True, f"{who}{': ' + rec['reason'] if rec.get('reason') else ''}")
    if any(not ok for ok, _ in out.values()):         # spec 269: committed correction approvals, then paths renamed on main
        import testdiff_correct
        import testdiff_defer
        import testdiff_rename
        committed = testdiff_correct.committed_approvals(root)
        for f, (ok, _) in out.items():
            if not ok and (cid := committed.get((f, _content_hash(root / f) or ""))):
                out[f] = (True, f"approved by the user: correction {cid}")
            elif not ok and f in texts and (said := testdiff_rename.judge(
                    root, red or base, testdiff_defer.last_accepted(root, red or base, f) or "", texts[f][1])):
                out[f] = (True, said)
        import testdiff_person                   # spec 296: the person's recorded approve of exactly this content
        for f, (ok, _) in out.items():
            if not ok and (person := testdiff_person.passes(root, red or base, f)):
                out[f] = (True, person)
    for f, (ok, why) in out.items():          # spec 171 (AC-171.7): a refused file that defines no test is a helper
        if not ok and f in texts and not _test_names(texts[f][0]) and not _test_names(texts[f][1]):
            out[f] = (False, "test helper (defines no test): " + why)
        elif not ok and f in texts and not why.startswith("adds a ") and type_only(*texts[f], f)[0]:   # spec 179 (AC-179.4)
            out[f] = (False, "type-only (test definitions, assertion lines and criterion ids unchanged)")
    return out


APPROVALS_FILE = "cplat-test-approvals.json"


def _content_hash(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _approvals_path(root: Path) -> Path | None:
    d = core.git_dir(root)
    return d / APPROVALS_FILE if d else None


def _red_sha(root: Path, base: str) -> str:
    import subprocess
    out = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", f"{base}^{{commit}}"], capture_output=True, text=True)
    return out.stdout.strip() or base


def _approvals(root: Path, base: str) -> dict:
    """{path: {"sha256", "reason", "at"}} the user approved against the red commit `base` (#324)."""
    path = _approvals_path(root)
    try:
        data = json.loads(path.read_text()) if path else {}
    except (OSError, ValueError):
        return {}
    found = data.get(_red_sha(root, base)) if isinstance(data, dict) else None
    return found if isinstance(found, dict) else {}


def _approved_text(root: Path, base: str, f: str, rec: dict | None) -> str | None:
    """#987: the newest committed version of `f` since `base` whose content is the recorded approval (or tightening), else None."""
    import subprocess
    digest = (rec or {}).get("sha256")
    if not digest:
        return None
    log = subprocess.run(["git", "-C", str(root), "log", "--format=%H", f"{base}..HEAD", "--", f], capture_output=True, text=True)
    for sha in log.stdout.split():
        blob = subprocess.run(["git", "-C", str(root), "show", f"{sha}:{f}"], capture_output=True)
        if blob.returncode == 0 and hashlib.sha256(blob.stdout).hexdigest() == digest:
            return blob.stdout.decode("utf-8", "replace")
    return None


def tighten_test_change(root: Path, base: str, files: list[str], reason: str | None) -> dict[str, tuple[bool, str]]:
    """Spec 165 (AC-165.1): record each file that passes `tightening` against the red commit `base` as tightened by an
    agent; a refused file is not recorded. {file: (accepted, why)}."""
    import subprocess
    out: dict[str, tuple[bool, str]] = {}
    approved = _approvals(root, base)
    for f in files:
        old = subprocess.run(["git", "-C", str(root), "show", f"{base}:{f}"], capture_output=True, text=True)
        if old.returncode == 0 and (text := _approved_text(root, base, f, approved.get(f))) is not None:
            old = subprocess.CompletedProcess(old.args, 0, text, "")   # #987: judged against what was approved, not the red tests
        if old.returncode != 0 and (root / f).is_file():       # spec 200 (AC-200.7): a new helper defines no test, names no id
            new = (root / f).read_text()
            if not _test_names(new) and not AC_ANY.findall(new):
                out[f] = (True, "tightened by an agent, recorded")
                continue
        if old.returncode != 0 or not (root / f).is_file():
            out[f] = (False, "new or deleted file")
            continue
        out[f] = tightening(old.stdout, (root / f).read_text(), f)
    ok = [f for f, (good, _) in out.items() if good]
    if ok:
        approve_test_change(root, base, ok, reason, kind="tightened")
    return out


def approve_test_change(root: Path, base: str, files: list[str], reason: str | None, kind: str = "approved") -> dict[str, str]:
    """Record that the user approved the current content of `files` against the red commit `base` (#324): `test_diff`
    accepts exactly that content; any later change is flagged again. Kept in the checkout's git dir, per red commit."""
    path = _approvals_path(root)
    if path is None:
        raise PlatformError(f"{root} is not a git checkout")
    missing = [f for f in files if not (root / f).is_file()]
    if missing:
        raise PlatformError(f"no such file: {', '.join(missing)}")
    try:
        data = json.loads(path.read_text())
        data = data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        data = {}
    mine = data.setdefault(_red_sha(root, base), {})
    out = {}
    for f in files:
        digest = out[f] = _content_hash(root / f) or ""
        mine[f] = {"sha256": digest, "reason": reason or "", "kind": kind,
                   "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
        try:  # spec 239: the accepted content as a git blob, so a later `--defer` compares against it though it is uncommitted
            import testdiff_defer
            mine[f]["blob"] = testdiff_defer.store_blob(root, (root / f).read_bytes())
        except Exception:  # noqa: BLE001
            pass
    path.write_text(json.dumps(data, indent=2) + "\n")
    return out


# ---------------- writing ----------------

def today() -> str:
    return dt.date.today().isoformat()


def add_changelog(body: str, line: str) -> str:
    entry = f"- {today()} {line}\n"
    m = re.search(r"^## +Changelog\s*$", body, re.M)
    if not m:
        return body.rstrip("\n") + f"\n\n## Changelog\n\n{entry}"
    nxt = SECTION.search(body, m.end())
    end = nxt.start() if nxt else len(body)
    head = body[:end].rstrip("\n")
    return f"{head}\n{entry}" + ("\n" + body[end:] if nxt else "")


def skeleton(number: str, title: str) -> str:
    return f"""
# {number} — {title}

## Problem

<!-- Who has the problem, what it costs them today, why now. -->

## Stories

<!-- As a <persona>, I want <goal>, so that <benefit>. -->

## Acceptance criteria

<!-- One line each, ids never reused or renumbered; withdraw with ~~**AC-{number}.n**~~ and a reason.
- **AC-{number}.1** Given <context>, when <action>, then <observable outcome>. -->

## Non-goals

## Assumptions

<!-- Spec 149: decisions taken by default, approved with the spec. One bullet each: - **A1** <the decision> (other option: <…>; affects AC-…). A revised one is struck through (~~…~~), never deleted. -->

## Open questions

<!-- Only what may not be decided by default (spec 149): security or access, money, destroying or migrating data, or a request too ambiguous to build. Approval is refused while any is open. Strike answered ones (~~…~~) and fold the answer into the criteria. -->

{priority.skeleton_comment()}

## Changelog

- {today()} created
"""


def branch_from_origin(root: Path, name: str) -> str:
    """Create and switch to `name` from a freshly fetched origin/<default>: a spec branch cut from a stale local main made
    `spec land` update it and wait for CI twice (journey 41). Without an origin, or when the fetch fails, from HEAD."""
    def git(*args: str):
        return core.run(["git", *args], cwd=root, check=False)
    if git("rev-parse", "--verify", "--quiet", f"refs/heads/{name}").returncode == 0:
        raise PlatformError(f"branch {name} already exists", hint=f"`git switch {name}`, or delete it and rerun")
    default = git("symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD").stdout.strip().removeprefix("origin/") or "main"
    base, how = "HEAD", "HEAD (no origin)"
    if git("remote", "get-url", "origin").returncode == 0:
        fetched = git("fetch", "-q", "origin", default).returncode == 0
        if fetched and git("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{default}").returncode == 0:
            base, how = f"origin/{default}", f"origin/{default}, fetched now"
        else:
            how = f"HEAD (fetching origin/{default} failed)"
    p = git("switch", "--no-track", "-c", name, base)
    if p.returncode != 0:
        raise PlatformError(f"cannot create {name} from {base}: {(p.stderr or p.stdout).strip()}",
                            hint="commit or remove the local changes, then rerun")
    return f"branch: created {name} from {how}"


def new(root: Path, title: str, *, shape: str | None, priority: str, tracks: list[int], parent: str | None,
        explored: bool = False, priority_line: str | None = None, roadmap: str | None = None,
        branch: str | None = None, notes: list[str] | None = None) -> Spec:
    """`branch`: a prefix; the spec's own branch <prefix><spec_id> is created from origin/<default> before anything is written."""
    import specnumbers
    num, warning = specnumbers.next_number(root)
    if warning:
        print(warning, file=sys.stderr)
    number = f"{num:03d}"
    sdir = specs_dir(root) / f"{number}-{slugify(title)}"
    if sdir.exists():
        raise PlatformError(f"{sdir} already exists")
    if branch:
        line = branch_from_origin(root, f"{branch}{sdir.name}")
        if notes is not None:
            notes.append(line)
    sdir.mkdir(parents=True)
    meta = {"spec_id": sdir.name, "title": title, "status": "draft", "priority": priority}
    if shape:
        meta["shape"] = shape
    if tracks:
        meta["tracks"] = tracks
    if explored:
        meta["explored"] = True
    if parent:
        meta["parent"] = parent
    if roadmap:
        meta["roadmap"] = roadmap
    body = skeleton(number, title)
    save(sdir / "spec.md", meta, add_changelog(body, priority_line) if priority_line else body)
    spec = read(sdir)
    back = spec.meta.get("title")
    if not isinstance(back, str) or back != title:
        raise PlatformError(f"{sdir.name}: the title {title!r} did not read back as typed (got {back!r})",
                            hint="quote it differently or report this as a platform defect")
    return spec


def _resource_type(app_root: Path, name: str) -> str | None:
    """The `type` of resource `name` in the system's system.yaml; `postgres` alone is a database (spec 115)."""
    for f in sorted((app_root / "applications").glob("*/system.yaml")):
        try:
            entry = ((yaml.safe_load(f.read_text()) or {}).get("resources") or {}).get(name)
        except (OSError, yaml.YAMLError):
            continue
        if isinstance(entry, dict) and entry.get("type"):
            return str(entry["type"])
    return "database" if name == "postgres" else None


def resource_env(app_root: Path, addon: str) -> list[str]:
    """Env variables a resource gives a component that uses it: the TYPES contract of render.py for the resource's type
    (spec 115, ADR-057); a 5.0 render.py still holds it in its ADDONS table under the resource's name (ADR-020)."""
    rtype = _resource_type(app_root, addon)
    for render in (app_root / "scripts" / "render.py", core.PLATFORM_ROOT / "templates" / "system" / "scripts" / "render.py"):
        if not render.is_file():
            continue
        text = render.read_text()
        for table, key in (("TYPES = {", rtype), ("ADDONS = {", addon)):
            if key is None or table not in text:
                continue
            m = re.search(rf'^    "{re.escape(key)}": \{{.*?"env": \{{([^}}]*)\}}', text.split(table, 1)[1], re.M | re.S)
            if m:
                return re.findall(r'"([A-Z0-9_]+)":', m.group(1))
    return []


def provided_by_system(app_root: Path, repos: list[dict], repo_id: str) -> list[str]:
    """Spec 052: what the plan's gitops entry wires for this repo (env, resources with their env, exposure).

    An operation names its component with `component:` (5.0) or `service:` (plans written before), as plan.py accepts.
    """
    lines = []
    for entry in repos:
        if entry.get("shape") != "system":
            continue
        for op in entry.get("gitops") or []:
            if not isinstance(op, dict):
                continue
            target = op.get("component") or op.get("service")
            if op.get("uses") and target == repo_id:
                names = resource_env(app_root, op["uses"])
                lines.append(f"- resource `{op['uses']}`" + (f": env {', '.join(f'`{n}`' for n in names)}" if names else ""))
            elif isinstance(op.get("env"), dict) and target == repo_id:
                lines += [f"- env `{k}={v}`" for k, v in op["env"].items()]
            elif op.get("replicas") is not None and target == repo_id:       # spec 179
                lines.append(f"- replicas `{op['replicas']}`" + (f" in `{op['instance']}`" if op.get("instance") else ""))
            elif isinstance(op.get("resources"), dict) and target == repo_id:
                pairs = [f"{side}.{k}={v}" for side, vals in op["resources"].items() if isinstance(vals, dict)
                         for k, v in vals.items()]
                lines.append(f"- resources `{', '.join(pairs)}`")
            elif op.get("expose") == repo_id:
                lines.append(f"- exposed through the Gateway at host `{op.get('host') or repo_id}`")
    return lines


def slice_from_plan(plan_path: Path, repo_id: str) -> dict:
    """This repo's part of a system plan (ADR-026): title, priority, parent and the System context section.

    The plan lives in the system repo (docs/plan/<spec_id>.md); its spec next to it in docs/specs/<spec_id>/.
    Plans written before ADR-026 have no `spec:`; their `arguments` prompt is then the whole context.
    """
    if not plan_path.is_file():
        raise PlatformError(f"no such plan: {plan_path}", hint="pass the path to docs/plan/<id>.md in the system repo")
    meta, body = load(plan_path)
    repo = next((r for r in meta.get("repos") or [] if r.get("id") == repo_id), None)
    if repo is None:
        ids = ", ".join(str(r.get("id")) for r in meta.get("repos") or [])
        raise PlatformError(f"plan {plan_path.name} has no repo '{repo_id}' (repos: {ids})")
    app_root = plan_path.resolve().parents[2]
    parts = [f"Slice of the system plan `{meta.get('plan_id')}` in `{meta.get('gitops_app')}` for `{repo_id}` "
             f"({repo.get('shape')}). The system criteria and the contract below are binding: every criterion of this "
             "spec implements one of them and names it: `(system AC-<NNN>.<n>)`."]
    priority, problem = "P1", ""
    if meta.get("spec"):
        product = read(app_root / SPECS_DIR / str(meta["spec"]))
        priority = product.meta.get("priority", "P1")
        problem = sections(product.body).get("problem", "").strip()
        wanted = set(repo.get("acs") or [])
        lines = [ln for ln in sections(product.body).get("acceptance criteria", "").splitlines()
                 if (m := AC_LINE.match(ln)) and m.group(2) in wanted and not m.group(1)]
        parts.append("### System criteria\n\n" + ("\n".join(lines) or "(none assigned)"))
        design = product.dir / "design.md"
        contract = sections(design.read_text()).get("contract", "").strip() if design.is_file() else ""
    else:
        contract = ""
    contract = contract or sections(body).get("contract", "").strip()
    if contract:
        parts.append("### Contract\n\n" + contract)
    import contract_copy
    copy = contract_copy.slice(plan_path, repo_id)       # spec 110: a bad contract writes no spec
    if copy["rules"]:
        copy["commit"] = contract_copy.commit(plan_path)
        parts.append(contract_copy.section(copy))
    provided = provided_by_system(app_root, meta.get("repos") or [], repo_id)
    if provided:
        parts.append("### Provided by the system\n\nThe gitops part of this plan wires these for this repo; rely on them, "
                     "do not ask for them again:\n\n" + "\n".join(provided))
    if repo.get("arguments"):
        parts.append("### Notes for this repo\n\n" + str(repo["arguments"]).strip())
    parent = f"{meta.get('gitops_app')}:{meta.get('spec') or meta.get('plan_id')}"
    return {"title": str(repo.get("summary") or repo_id), "priority": priority if priority in PRIORITIES else "P1",
            "parent": parent, "problem": problem, "context": "\n\n".join(parts), "contract_copy": copy,
            "criteria": [str(c).strip() for c in repo.get("criteria") or [] if str(c).strip()]}


def new_from_plan(root: Path, plan_path: Path, repo_id: str, *, shape: str | None, notes: list[str] | None = None,
                  branch: str | None = None) -> Spec:
    sl = slice_from_plan(plan_path, repo_id)
    spec = new(root, sl["title"], shape=shape, priority=sl["priority"], tracks=[], parent=sl["parent"], branch=branch, notes=notes)
    body = spec.body.replace("## Stories", f"## System context\n\n{sl['context']}\n\n## Stories", 1)
    if sl["problem"]:
        body = re.sub(r"(## Problem\n\n)<!--.*?-->", lambda m: m.group(1) + sl["problem"], body, count=1, flags=re.S)
    if sl["criteria"]:      # spec 147 (AC-147.3): the plan wrote this repo's criteria; the spec is ready to approve
        lines = "\n".join(f"- **AC-{spec.number}.{i}** {c}" for i, c in enumerate(sl["criteria"], 1))
        body = re.sub(r"(## Acceptance criteria\n\n)<!--.*?-->", lambda m: m.group(1) + lines, body, count=1, flags=re.S)
        body = body.replace("- " + today() + " created", f"- {today()} created from the system plan, with its criteria (spec 147)", 1)
    save(spec.dir / "spec.md", spec.meta, body)
    import contract_copy
    line = contract_copy.write(root, sl["contract_copy"])
    if notes is not None:
        notes.append(line)
    import spec_replace
    new_spec = read(spec.dir)
    by_number = {s.number: s for s in all_specs(root)}
    for new_id, old_id in spec_replace.markers(new_spec):
        target = by_number.get(old_id.split("-", 1)[1].split(".", 1)[0])
        if target:
            spec_replace.strike(target.dir, old_id, new_id)
    return new_spec


def approve(spec: Spec, shape: str | None, by: str | None = None) -> str | None:
    """Approve a draft. The spec is checked on its own: a plan written for earlier criteria (an amended spec) does not
    block approval, as only an approved spec can be re-planned (#208); it is moved aside, and its new name returned."""
    if spec.status != "draft":
        raise PlatformError(f"{spec.id} is '{spec.status}', only a draft can be approved")
    trial = Spec(spec.dir, {**spec.meta, "status": "approved"}, spec.body, None)
    errs = check(trial, shape=shape)
    if errs:
        raise PlatformError(f"{spec.id} cannot be approved: " + "; ".join(errs),
                            hint=f"fix the spec (`/component:spec --amend {spec.number}`), then approve again")
    aside = _set_plan_aside(spec.dir) if spec.plan and check_plan(trial, *spec.plan) else None
    spec.meta["status"] = "approved"
    save(spec.dir / "spec.md", spec.meta, add_changelog(spec.body, "approved" + (f" by {by}" if by else "")
                                                   + (f"; the old plan is {aside}" if aside else "")))
    return aside


def _set_plan_aside(sdir: Path) -> str:
    """plan.md → plan.v<k>.md, the first free k."""
    k = 1
    while (sdir / f"plan.v{k}.md").exists():
        k += 1
    (sdir / "plan.md").rename(sdir / f"plan.v{k}.md")
    return f"plan.v{k}.md"


VERDICT = re.compile(r"^\*\*Result:\*\*\s*(pass|fail)\b", re.M)


def verification_result(spec: Spec) -> str | None:
    """`pass` / `fail` from verification.md (written by the reviewer), None when there is none."""
    f = spec.dir / "verification.md"
    if not f.is_file():
        return None
    m = VERDICT.search(f.read_text())
    return m.group(1) if m else "fail"


def set_status(spec: Spec, status: str, reason: str | None, *, unverified: bool = False) -> None:
    if status not in TRANSITIONS.get(spec.status, set()):
        allowed = ", ".join(sorted(TRANSITIONS.get(spec.status, set()))) or "none"
        raise PlatformError(f"{spec.id}: '{spec.status}' -> '{status}' is not allowed (allowed: {allowed})",
                            hint="draft -> approved goes through `cplat spec approve`")
    if status == "done" and spec.meta.get("shape") != "system":   # spec 068: done means verified
        result = verification_result(spec)
        if result != "pass" and not unverified:
            why = "has no verification.md" if result is None else "verification.md does not say **Result:** pass"
            raise PlatformError(f"{spec.id} {why}; done means a reviewer checked every criterion",
                                hint=f"run `/component:verify {spec.number}` (or `--unverified --reason <why>` to record an exception)")
        if result != "pass":
            if not reason:
                raise PlatformError("--unverified needs --reason: the exception is recorded in the spec's changelog")
            reason = f"unverified: {reason}"
    spec.meta["status"] = status
    save(spec.dir / "spec.md", spec.meta, add_changelog(spec.body, status + (f": {reason}" if reason else "")))


def task_done(spec: Spec, task_id: str) -> None:
    if not spec.plan:
        raise PlatformError(f"{spec.id} has no plan.md")
    meta, body = spec.plan
    task = next((t for t in meta.get("tasks") or [] if t.get("id") == task_id), None)
    if task is None:
        raise PlatformError(f"{spec.id}: unknown task '{task_id}'")
    path = spec.dir / "plan.md"
    text = path.read_text()
    edited = _set_done_in_text(text, task_id)
    if edited is None:       # an unusual layout: fall back to re-serialising the front matter
        task["done"] = True
        save(path, meta, body)
    elif edited != text:
        path.write_text(edited)


def _set_done_in_text(text: str, task_id: str) -> str | None:
    """Set `done: true` on one task by editing only its line(s); None when the layout is not recognised."""
    m = re.match(r"---\n(.*?\n)---\n", text, flags=re.S)
    if not m:
        return None
    lines = m.group(1).splitlines(keepends=True)
    ident = rf"(?:id:\s*{re.escape(task_id)}\b|\{{[^\n]*?\bid:\s*{re.escape(task_id)}\b)"
    start = next((i for i, ln in enumerate(lines) if re.match(rf"\s*-\s+{ident}", ln)), None)
    if start is None:
        return None
    if re.match(r"\s*-\s+\{", lines[start]):     # flow mapping on one line
        ln = lines[start]
        if re.search(r"\bdone:\s*\w+", ln):
            lines[start] = re.sub(r"(\bdone:\s*)\w+", r"\1true", ln, count=1)
        else:
            close = ln.rstrip().rfind("}")
            if close < 0:
                return None
            lines[start] = ln[:close].rstrip() + ", done: true" + ln[close:]
    else:                                                                          # block mapping
        indent = re.match(r"\s*", lines[start]).group(0)
        end = start + 1
        while end < len(lines) and re.match(rf"{indent}\s+\S", lines[end]) and not re.match(rf"{indent}-\s", lines[end]):
            end += 1
        for i in range(start + 1, end):
            if re.match(r"\s+done:\s*\S", lines[i]):
                lines[i] = re.sub(r"(done:\s*)\S+", r"\1true", lines[i], count=1)
                break
        else:
            key_indent = indent + "  "
            if not lines[end - 1].endswith("\n"):
                lines[end - 1] += "\n"
            lines.insert(end, f"{key_indent}done: true\n")
    return text[:m.start(1)] + "".join(lines) + text[m.end(1):]


# ---------------- list / index ----------------

def next_step(spec: Spec) -> str:
    """The command that moves this spec on. Product specs (system repo) use /system:*, with the plan in docs/plan/<id>.md."""
    n = spec.number
    product = spec.meta.get("shape") == "system"
    prefix = "/system" if product else "/component"
    planned = (spec.dir.parents[2] / "docs" / "plan" / f"{spec.id}.md").is_file() if product else bool(spec.plan)
    if spec.status == "draft":
        return f"{prefix}:spec --amend {n}" if spec.open_questions() or not spec.active_acs() else f"{prefix}:spec approve {n}"
    if spec.status == "approved" and not planned:
        return f"{prefix}:plan {n}"
    if spec.status in {"approved", "building"}:
        return f"/system:ship {n}" if product else f"/component:build {n}"
    if spec.status == "done" and not product and verification_result(spec) != "pass":
        return f"/component:verify {n}"   # spec 068: done without evidence
    return "—"


def _priority_fields(spec: Spec) -> dict:
    import spec_priority
    st = spec_priority.state(spec)
    return {"priority_state": st["state"], "priority_reason": st["reason"]}


def summary(root: Path, spec: Spec) -> dict:
    tasks = (spec.plan[0].get("tasks") or []) if spec.plan else []
    return {"id": spec.id, "title": spec.meta.get("title", ""), "status": spec.status,
            "priority": spec.meta.get("priority", ""), **_priority_fields(spec), "acs": len(spec.active_acs()),
            "open_questions": len(spec.open_questions()), "assumptions": len(spec.assumptions()), "tasks": len(tasks),
            "tasks_done": sum(1 for t in tasks if t.get("done")), "tracks": spec.meta.get("tracks") or [],
            "explored": spec.meta.get("explored") is True, "environments": envlimit.allowed(spec.meta),
            "next": next_step(spec), "path": str(spec.dir.relative_to(root))}


VERDICT_ROW = re.compile(r"^\|\s*(AC-\d{3,}\.\d+)\s*\|\s*([^|]*?)\s*\|")
VERDICTS = {"met", "not met", "partial"}
SUGGESTED = re.compile(r"\s*\(\s*suggested:\s*(.*?)\)\s*$", re.S | re.I)
CONTRACT_CUT = 600


def _verdicts(spec: Spec) -> dict[str, str]:
    f = spec.dir / "verification.md"
    rows = (VERDICT_ROW.match(ln) for ln in f.read_text().splitlines()) if f.is_file() else ()
    return {m.group(1): m.group(2).lower() for m in rows if m and m.group(2).lower() in VERDICTS}


def _question(text: str) -> dict:
    """`Question? (suggested: A; alternatives: B, C)` -> text and options, the suggested answer first."""
    m = SUGGESTED.search(text)
    options: list[str] = []
    if m:
        head, *rest = [p.strip() for p in m.group(1).split(";")]
        options = [head] if head else []
        for part in rest:
            alt = re.sub(r"^(alternatives?:|or\b)\s*", "", part, flags=re.I)
            options += [o.strip() for o in re.split(r",|\bor\b", alt) if o.strip()]
        text = text[:m.start()].strip()
    return {"text": text, "options": options, "answered": False}


def _criteria(root: Path, spec: Spec, shape: str | None) -> list[dict]:
    traced = trace(root, spec, repo_test_globs(root, shape)) if spec.dir.is_relative_to(root) else {}
    smoke = _smoke_traced(root, spec, shape)
    verdicts = _verdicts(spec)
    lines = sections(spec.body).get("acceptance criteria", "").splitlines()
    out = []
    for ln in lines:
        m = AC_LINE.match(ln)
        if not m or m.group(1):
            continue
        ac = m.group(2)
        text = re.sub(r"^\s*[-*]\s+\*\*AC-\d+\.\d+\*\*\s*", "", ln)
        is_smoke = bool(SMOKE_MARK.search(ln))
        out.append({"id": ac, "text": text.strip(), "smoke": is_smoke,
                    "tests": smoke.get(ac, []) if is_smoke and smoke.get(ac) else traced.get(ac, []),
                    "verdict": verdicts.get(ac, "not judged")})
    return out


def _slices(root: Path, spec: Spec) -> list[dict]:
    plan = root / "docs" / "plan" / f"{spec.id}.md"
    if spec.meta.get("shape") != "system" or not plan.is_file():
        return []
    meta, _ = load(plan)
    return [{"repo": str(r.get("repo") or r.get("id")), "spec": str(r.get("spec") or spec.id),
             "status": str(r.get("status") or "")} for r in meta.get("repos") or []]


def _contract_change(spec: Spec) -> str | None:
    for name in ("plan.md", "design.md"):
        f = spec.dir / name
        text = sections(f.read_text()).get("contract", "").strip() if f.is_file() else ""
        if text:
            return text[:CONTRACT_CUT]
    return None


def _draft_pr(spec: Spec) -> dict | None:
    f = spec.dir / ".cplat-draft-pr.json"
    try:
        doc = json.loads(f.read_text())
        return {"number": doc["number"], "url": doc["url"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def detail(root: Path, spec: Spec, shape: str | None) -> dict:
    """`summary` plus what a spec panel shows (spec 122): criteria with tests and verdicts, questions, check, slices."""
    own = spec_shape(spec, shape)
    errors = check(spec, shape=shape)
    return {**summary(root, spec), "level": "system" if spec.meta.get("shape") == "system" else "component",
            "parent": spec.meta.get("parent"), "criteria": _criteria(root, spec, own),
            "questions": [_question(q) for q in spec.open_questions()],
            "assumption_list": spec.assumptions(), "assumptions_revised": len(spec.assumptions(revised=True)),
            "check": {"ok": not errors, "errors": errors}, "slices": _slices(root, spec),
            "contract_change": _contract_change(spec), "draft_pr": _draft_pr(spec)}


def broken_summary(root: Path, b: BrokenSpec) -> dict:
    return {"id": b.id, "title": "", "status": "broken", "priority": "", "priority_state": "unset", "priority_reason": "", "acs": 0, "open_questions": 0,
            "tasks": 0, "tasks_done": 0, "tracks": [], "explored": False, "environments": None, "next": f"fix {b.rel} line {b.line}: {b.hint}",
            "path": str(b.dir.relative_to(root))}


def index_table(root: Path) -> str:
    specs, bad = scan(root)
    rows = sorted([*(summary(root, s) for s in specs), *(broken_summary(root, b) for b in bad)],
                  key=lambda r: (r["status"] in {"done", "superseded"}, r["priority"], r["id"]))
    lines = ["| Spec | Priority | Status | Criteria | Tracks |", "|---|---|---|---|---|"]
    for r in rows:
        tracks = ", ".join(f"#{t}" for t in r["tracks"]) or ""
        lines.append(f"| [{r['id']}]({Path('specs') / r['id'] / 'spec.md'}) — {r['title']} | {r['priority']} | "
                     f"{r['status']} | {r['acs']} | {tracks} |")
    if not rows:
        lines.append("| (no specs yet: `/component:spec <description>`) | | | | |")
    return "\n".join(lines)


def write_index(root: Path) -> Path:
    """Regenerate the block between the spec-index markers in docs/backlog.md; the rest of the file is kept."""
    path = root / BACKLOG
    block = f"{START}\n<!-- generated by `cplat spec index`; edit docs/specs/<id>/spec.md, not this table -->\n{index_table(root)}\n{END}"
    text = path.read_text() if path.is_file() else "# Backlog\n\nOne line per feature spec; the specs live in `docs/specs/`.\n\n"
    if START in text and END in text:
        text = text[:text.index(START)] + block + text[text.index(END) + len(END):]
    elif re.search(r"^#{2,4} +STORY-\d+", text, re.M):
        raise PlatformError("docs/backlog.md still holds STORY-NNN stories", hint="convert them first: `cplat spec migrate --write`")
    else:
        text = text.rstrip("\n") + "\n\n" + block + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


# ---------------- migrate (legacy backlog.md stories -> spec folders) ----------------

STORY_HEAD = re.compile(r"^#### +STORY-(\d+)\s*(?:—|-|:)\s*(.+?)\s*$", re.M)
def legacy_status(text: str) -> str:
    """A legacy story's free-text status as a spec status: superseded, done, building (in progress, partial) or draft."""
    t = text.strip().lower()
    if "superseded" in t:
        return "superseded"
    if t.startswith("done"):
        return "done"
    if t.startswith(("in progress", "in_progress", "partial")):
        return "building"
    return "draft"  # open, planned, not built: needs review and approval


def parse_stories(text: str) -> list[dict]:
    heads = list(STORY_HEAD.finditer(text))
    out = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        nxt = re.compile(r"^#{1,4} ", re.M).search(text, m.end())
        end = min(end, nxt.start() if nxt else end)
        block = text[m.end():end]
        meta_line = next((ln for ln in block.strip().splitlines() if ln.startswith("**Status:**")), "")
        fields = dict(re.findall(r"\*\*([A-Za-z ]+):\*\*\s*([^·]+?)\s*(?=·|$)", meta_line))
        crit_raw = block.split("**Acceptance criteria:**", 1)[1] if "**Acceptance criteria:**" in block else ""
        crits = [re.sub(r"^\s*[-*]\s+(\[[ xX]\]\s+)?", "", ln).strip() for ln in crit_raw.splitlines() if re.match(r"^\s*[-*]\s+", ln)]
        story = block.split("**Acceptance criteria:**", 1)[0].replace(meta_line, "").strip()
        out.append({"number": f"{int(m.group(1)):03d}", "title": m.group(2), "start": m.start(), "end": end,
                    "status": fields.get("Status", "open").strip().lower(), "priority": fields.get("Priority", "P1").strip(),
                    "tracks": [int(t) for t in re.findall(r"#(\d+)", fields.get("Tracks", ""))],
                    "meta_line": meta_line.strip(), "story": story, "criteria": crits})
    return out


def relink(text: str) -> str:
    """Relative Markdown links written in docs/backlog.md, rewritten for docs/specs/<id>/spec.md (two levels deeper)."""
    return re.sub(r"\]\((?![a-z][a-z0-9+.-]*:|#|/)([^)\s]+)\)", r"](../../\1)", text)


def migrate_plan(root: Path, shape: str | None) -> tuple[list[tuple[Path, dict, str]], str]:
    """(spec files to write, new backlog.md text). Pure: writes nothing."""
    path = root / BACKLOG
    text = path.read_text() if path.is_file() else ""
    stories = parse_stories(text)
    legacy_plans: dict[str, str] = {}
    plan_dir = root / "docs" / "plan"
    for p in sorted(plan_dir.glob("*.md")) if plan_dir.is_dir() else []:
        try:
            meta, _ = load(p)
        except PlatformError:
            continue
        for sid in meta.get("stories") or []:
            legacy_plans.setdefault(str(sid).replace("STORY-", "").zfill(3), str(p.relative_to(root)))
    files = []
    for s in stories:
        sid = f"{s['number']}-{slugify(s['title'])}"
        meta = {"spec_id": sid, "title": s["title"], "status": legacy_status(s["status"]),
                "priority": s["priority"] if s["priority"] in PRIORITIES else "P1"}
        if shape:
            meta["shape"] = shape
        if s["tracks"]:
            meta["tracks"] = s["tracks"]
        acs = "\n".join(f"- **AC-{s['number']}.{i}** {c}" for i, c in enumerate(s["criteria"], 1)) or \
            f"<!-- none in the legacy story; add AC-{s['number']}.1 … before approving -->"
        refs = [f"- Legacy metadata: {s['meta_line']}"] if s["meta_line"] else []
        if s["number"] in legacy_plans:
            refs.append(f"- Legacy plan: `{legacy_plans[s['number']]}`")
        body = (f"\n# {s['number']} — {s['title']}\n\n## Stories\n\n{s['story'] or '<!-- none -->'}\n\n"
                f"## Acceptance criteria\n\n{acs}\n\n## Non-goals\n\n## Open questions\n\n"
                + ("## References\n\n" + "\n".join(refs) + "\n\n" if refs else "")
                + f"## Changelog\n\n- {today()} migrated from STORY-{s['number']} in docs/backlog.md\n")
        files.append((specs_dir(root) / sid / "spec.md", meta, relink(body)))
    rest = text
    for i, s in reversed(list(enumerate(stories))):  # the index takes the place of the first story
        rest = rest[:s["start"]] + (f"{START}\n{END}\n\n" if i == 0 else "") + rest[s["end"]:]
    return files, _drop_empty_headings(rest)


def _drop_empty_headings(text: str) -> str:
    """Remove `##`/`###` headings whose section is left empty after the stories moved out.

    Empty means: only blank lines or `---` rules before the next heading of the same or a higher level, the index
    marker, or the end of the file. A heading whose content is a sub-heading is kept.
    """
    lines = text.split("\n")
    changed = True
    while changed:
        changed = False
        for i, ln in enumerate(lines):
            m = re.match(r"^(#{2,3}) ", ln)
            if not m:
                continue
            j = i + 1
            while j < len(lines) and lines[j].strip() in {"", "---"}:
                j += 1
            nxt = re.match(r"^(#{1,6}) ", lines[j]) if j < len(lines) else None
            if j == len(lines) or lines[j] == START or (nxt and len(nxt.group(1)) <= len(m.group(1))):
                del lines[i:j]
                changed = True
                break
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines))


def migrate(root: Path, shape: str | None, write: bool) -> list[str]:
    files, rest = migrate_plan(root, shape)
    if not files:
        raise PlatformError("docs/backlog.md has no STORY-NNN stories to migrate")
    clash = [str(p.parent.relative_to(root)) for p, _, _ in files if p.exists()]
    if clash:
        raise PlatformError("spec folders already exist: " + ", ".join(clash))
    lines = [f"{'create' if write else 'would create'} {p.relative_to(root)}  [{m['status']}, {body.count('**AC-')} criteria]"
             for p, m, body in files]
    if write:
        for p, meta, body in files:
            p.parent.mkdir(parents=True, exist_ok=True)
            save(p, meta, body)
        (root / BACKLOG).write_text(rest)
        write_index(root)
        lines.append(f"rewrote {BACKLOG} as the spec index (non-story sections kept)")
    else:
        lines.append(f"would rewrite {BACKLOG} as the spec index; run again with --write")
    return lines


# ---------------- CI ----------------

def ci_problems(root: Path) -> list[tuple[Spec, str]]:
    """Everything `check` reports, plus untraced criteria of specs that are being built or done.

    Product specs (system repo) are not traced here: their criteria are implemented and tested in the component repos.
    """
    shape = repo_shape(root)
    out: list[tuple[Spec, str]] = []
    for s in all_specs(root):
        out += [(s, e) for e in check(s, shape=shape)]
        own_shape = spec_shape(s, shape)
        if s.status in {"building", "done"} and own_shape != "system":
            out += [(s, f"{ac} is not named by any test") for ac, files in trace(root, s, repo_test_globs(root, own_shape)).items() if not files]
            out += [(s, f"{ac} smoke: no smoke-tagged test") for ac, files in _smoke_traced(root, s, own_shape).items() if not files]
    return out


def ci(root: Path, strict: bool) -> int:
    """GitHub annotations for the spec-check job: warnings by default, errors (and exit 1) with --strict."""
    if not specs_dir(root).is_dir():
        print("spec-check: no docs/specs/ yet, nothing to check")
        return 0
    problems = ci_problems(root)
    bad = scan(root)[1]
    level = "error" if strict else "warning"
    for b in bad:
        print(f"::error file={b.rel},line={b.line},title=spec {b.id}::{b.problem} (fix: {b.hint})")
    for s, msg in problems:
        print(f"::{level} file={(s.dir / 'spec.md').relative_to(root)},title=spec {s.id}::{msg}")
    n = len(all_specs(root)) + len(bad)
    print(f"spec-check: {n} spec(s), {len(problems) + len(bad)} problem(s)" + ("" if strict or not problems else " (warnings only; fix them before this check becomes required)"))
    specs = all_specs(root)
    shape = repo_shape(root)
    globs = sorted({g for s in specs for g in repo_test_globs(root, spec_shape(s, shape))})
    orphans = orphan_tests(root, specs, globs)
    for o in orphans:
        print(f"::warning file={o.file},title=spec {o.spec_id}::{o.file} names {o.kind} criterion {o.id}")
    if orphans:
        print(f"spec-check: {len(orphans)} orphan test reference(s) (warnings only)")
    return 1 if bad or (strict and problems) else 0


# ---------------- CLI ----------------

MANY_CRITERIA = 12


def size_warning(spec: Spec) -> str | None:
    """Spec 147 (AC-147.6): more than 12 active criteria usually means two specs; 3 to 8 is typical."""
    n = len(spec.active_acs())
    if n <= MANY_CRITERIA:
        return None
    return (f"{n} active criteria (more than {MANY_CRITERIA}): each one is a test, code and review; "
            "3 to 8 is typical, so consider splitting the spec")


def _print_errors(results: dict[str, list[str]]) -> int:
    bad = 0
    for sid, errs in results.items():
        for e in errs:
            print(f"ERROR: {sid}: {e}")
            bad += 1
    print(f"OK: {len(results)} spec(s) valid" if not bad else f"{bad} error(s)")
    return 1 if bad else 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat spec", description=__doc__)
    ap.add_argument("--repo", default=".")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new", help="create docs/specs/<NNN>-<slug>/spec.md (draft)")
    p.add_argument("title", nargs="*")
    p.add_argument("--from-plan", nargs=2, metavar=("PLAN", "REPO_ID"),
                   help="this repo's slice of a product plan (docs/plan/<id>.md in the system repo)")
    p.add_argument("--priority", type=str.upper, choices=sorted(PRIORITIES), help="the level; recorded as given by you (spec 196)")
    p.add_argument("--tracks", nargs="*", action="extend", default=None, help="issue numbers; words after them are the title")
    p.add_argument("--take-over", action="store_true", help="move a claim on a tracked issue to this spec (spec 082)")
    p.add_argument("--parent")
    p.add_argument("--no-shape", action="store_true", help="do not record the repo's shape")
    p.add_argument("--explored", action="store_true", help="the spec comes from an explore handoff (spec 188)")
    p.add_argument("--roadmap", metavar="ITEM_ID", help="the item of docs/roadmap.md the spec belongs to (spec 245)")
    p.add_argument("--branch", metavar="PREFIX", help="create and switch to <PREFIX><spec_id> from a freshly fetched origin/main")
    import spec_priority
    spec_priority.add_parser(sub)
    p = sub.add_parser("discard", help="remove a never-committed draft spec and release its claims (spec 188)")
    p.add_argument("id")
    p = sub.add_parser("check", help="validate specs and plans (all if none given)")
    p.add_argument("ids", nargs="*")
    p.add_argument("--require", choices=list(RANK))
    p.add_argument("--expect-shape", metavar="SHAPE", help="refuse a repo of another shape (a command's first call)")
    p = sub.add_parser("adr-next", help="the next ADR number no pushed branch or open PR uses (#337)")
    p.add_argument("--offline", action="store_true", help="do not ask GitHub for open PRs")
    p = sub.add_parser("approve", help="check a draft and set it approved")
    p.add_argument("id")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("show", help="one spec: status, counts, environment limit and next step (spec 190)")
    p.add_argument("id")
    p.add_argument("--json", action="store_true", help="the spec's object of `list --json --detail`")
    p = sub.add_parser("set-status")
    p.add_argument("id")
    p.add_argument("status", choices=STATUSES)
    p.add_argument("--reason")
    p.add_argument("--unverified", action="store_true", help="done without a passing verification.md (needs --reason)")
    p = sub.add_parser("task-done")
    p.add_argument("id")
    p.add_argument("task")
    p = sub.add_parser("hash", help="print the acceptance-criteria hash a plan records as spec_hash")
    p.add_argument("id")
    import mutation
    mutation.add_parser(sub)
    p = sub.add_parser("trace", help="every active criterion must be named by at least one test")
    p.add_argument("id")
    p.add_argument("--json", action="store_true")
    p.add_argument("--chain", action="store_true", help="the chain from issue to environment per criterion; report only, exit 0")
    sub.add_parser("index", help="regenerate the spec table in docs/backlog.md")
    p = sub.add_parser("related", help="the specs whose title or criteria share the most words with a topic, newest first")
    p.add_argument("topic", nargs="+")
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("list")
    p.add_argument("--all", action="store_true", help="include done and superseded")
    p.add_argument("--json", action="store_true")
    p.add_argument("--detail", action="store_true", help="with --json: criteria, questions, check, slices (spec 122)")
    import spec_ux
    spec_ux.add_parser(sub)
    import spec_docs
    spec_docs.add_parser(sub)
    import spec_deferred
    spec_deferred.add_parser(sub)
    import spec_corrections
    spec_corrections.add_parser(sub)
    p = sub.add_parser("publish", help="push the spec's branch and open or update its draft PR; ask the owner to review (spec 122)")
    p.add_argument("id")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("land", help="approved spec: approve the review, mark the draft PR ready and merge it (spec 122)")
    p.add_argument("id")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--detach", action="store_true",
                      help="publish now, then wait for CI and merge in a detached process (spec 254)")
    mode.add_argument("--background", action="store_true", help=argparse.SUPPRESS)
    p = sub.add_parser("review",help="post a changes-requested review, or list the PR's review comments (spec 122)")
    p.add_argument("id")
    p.add_argument("--request-changes", action="store_true")
    p.add_argument("--body-file")
    p.add_argument("--comments", action="store_true")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("test-diff", help="acceptance tests changed only in formatting since BASE? (exit 1 otherwise)")
    p.add_argument("base", nargs="?", help="the commit with the red acceptance tests (Phase 1), or `red`; default: the latest "
                   "'acceptance tests for <spec id>' commit (spec 211, #869)")
    p.add_argument("files", nargs="*")
    p.add_argument("--by", default="coder", help="the agent that changed the tests (coder or quality), for agent metrics")
    p.add_argument("--task", help="the task being built, for agent metrics")
    p.add_argument("--approve", nargs="*", metavar="FILE",
                   help="record that the user approved the current content of FILE (#324); a later change is flagged again")
    p.add_argument("--tighten", nargs="*", metavar="FILE",
                   help="record that an agent tightened FILE to its criterion (spec 165): refused when a test, an assertion "
                        "or a criterion id is gone, or a skip was added")
    p.add_argument("--defer", nargs="*", metavar="FILE",
                   help="unattended only (spec 239): record FILE's fix as a deferred approval when every test, criterion id "
                        "and assertion is kept (or an answer named the file); the user confirms or reverts it later")
    p.add_argument("--correct", metavar="FILE",
                   help="spec 269: record FILE's fix as a correction when an independent review found the test wrong "
                        "(cplat spec corrections review); the person approves it before the merge")
    p.add_argument("--kind", choices=["design", "existing", "main-moved"], help="with --correct: why the test was wrong")
    p.add_argument("--follows", help="with --correct: the merged pull request or approved spec the change follows (main-moved)")
    p.add_argument("--reason", help="with --approve: why the user approved the change; with --tighten: the reviewer's finding, "
                   "or why a test helper changed; with --defer or --correct: the defect in the test")
    p = sub.add_parser("ci", help="check every spec and trace built ones; GitHub annotations (warnings unless --strict)")
    p.add_argument("--strict", action="store_true")
    p = sub.add_parser("migrate", help="convert STORY-NNN stories in docs/backlog.md into spec folders")
    p.add_argument("--write", action="store_true", help="without it, only show what would happen")
    ns = ap.parse_args(argv)
    if ns.cmd == "new" and ns.explored and ns.from_plan:
        ap.error("--explored cannot be combined with --from-plan")
    if ns.cmd == "new" and ns.roadmap and ns.from_plan:
        ap.error("--roadmap cannot be combined with --from-plan")
    root = Path(ns.repo).resolve()

    if ns.cmd == "new":
        shape = None if ns.no_shape else repo_shape(root)
        issues = [int(t) for t in itertools.takewhile(str.isdigit, ns.tracks or [])]   # `--tracks 5 Title words`: the rest is the title
        ns.title = [*(ns.tracks or [])[len(issues):], *ns.title]
        ns.tracks = issues
        notes: list[str] = []
        if ns.from_plan:
            spec = new_from_plan(root, Path(ns.from_plan[0]).expanduser(), ns.from_plan[1], shape=shape, notes=notes,
                                 branch=ns.branch)
        elif not ns.title:
            raise PlatformError("a title or --from-plan PLAN REPO_ID is required")
        else:
            if ns.roadmap is not None:
                import roadmap
                if problems := roadmap.field_errors({"roadmap": ns.roadmap}, root):
                    print(f"ERROR: {problems[0]}")   # nothing is created yet
                    return 1
            import spec_priority
            tracks = list(dict.fromkeys(ns.tracks or []))
            level, line = spec_priority.resolve(root, ns.priority, tracks, spec_priority.headless())
            spec = new(root, " ".join(ns.title), shape=shape, priority=level, tracks=tracks, parent=ns.parent,
                       explored=ns.explored, priority_line=line, roadmap=ns.roadmap, branch=ns.branch, notes=notes)
        print(spec.dir.relative_to(root) / "spec.md")
        for note in notes:
            print(note)
        if spec.meta.get("tracks"):
            import claim
            for note in claim.claim(root, spec.meta["tracks"], f"feature/{spec.id}", take_over=ns.take_over, what=spec.id):
                print(note)
        return 0
    if ns.cmd == "check":
        bad = []
        if ns.ids:
            specs = [find(root, i) for i in ns.ids]
        else:
            specs, bad = scan(root)
        shape = repo_shape(root)
        if ns.expect_shape and shape != ns.expect_shape:     # journey 35: the check is the first call, so no `cplat shape`
            print(f"ERROR: this is a {shape or 'shape-less'} repo, not {ns.expect_shape}")
            return 1
        results = {s.id: check(s, require=ns.require, shape=shape) for s in specs}
        results.update({b.id: [b.one_line()] for b in bad})
        import adr
        if clash := adr.clashes(root):          # #337: an ADR number taken twice, here or on another branch
            results[adr.ADR_DIR] = clash
        import specnumbers
        spec_clash, spec_warning = specnumbers.clashes(root)   # spec 183: a number another branch or open PR uses
        if spec_clash:
            results["docs/specs"] = spec_clash
        if spec_warning:
            print(spec_warning)
        import roadmap
        if road_errs := roadmap.file_errors(root):    # spec 245: the roadmap file's own errors
            results[roadmap.FILE] = road_errs
        for s in specs:                          # spec 147 (AC-147.6): a warning, never an error
            if w := size_warning(s):
                print(f"WARNING: {s.id}: {w}")
        import spec_docs
        for s in specs:                          # spec 261 (AC-261.3): a docs field the detector contradicts, a warning
            if w := spec_docs.disagreement(s):
                print(f"WARNING: {w}")
        return _print_errors(results)
    if ns.cmd == "corrections":
        import spec_corrections
        return spec_corrections.main(ns, root)
    if ns.cmd == "deferred":
        import spec_deferred
        return spec_deferred.main(ns, root)
    if ns.cmd == "docs":
        import spec_docs
        return spec_docs.run(root, ns.id, ns.json)
    if ns.cmd == "ux":
        import spec_ux
        return spec_ux.run(root, ns.id, ns.json)
    if ns.cmd == "adr-next":
        import adr
        print(f"{adr.next_number(root, with_prs=not ns.offline):03d}")
        return 0
    if ns.cmd == "priority":
        import spec_priority
        try:
            return spec_priority.set_priority(find(root, ns.id), ns.level, ns.propose, ns.json)
        except PlatformError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            print(f"  fix: {e.hint}", file=sys.stderr)
            return 1
    if ns.cmd == "discard":
        import spec_discard
        try:
            print(f"{spec_discard.discard(root, find(root, ns.id))}: discarded")
        except PlatformError as e:      # a refusal reads like any cplat error, as `check` prints its own
            print(f"ERROR: {e}", file=sys.stderr)
            print(f"  fix: {e.hint}", file=sys.stderr)
            return 1
        return 0
    if ns.cmd == "approve":
        spec = find(root, ns.id)
        aside = approve(spec, repo_shape(root))
        envs = envlimit.allowed(spec.meta)
        if ns.json:
            print(json.dumps({"id": spec.id, "status": "approved", "plan_aside": aside, "environments": envs}, indent=2))
            return 0
        import spec_land_bg
        spec_land_bg.clear(root, spec.id)
        print(f"{spec.id}: approved")
        if envs is not None:
            print(envlimit.summary_line(envs))
        if aside:
            print(f"plan.md was written for the earlier criteria and is now {aside}; re-plan with `/component:plan {spec.number}`")
        return 0
    if ns.cmd == "related":   # a bounded list instead of `list --all`, whose size grows with every spec
        import explore
        rows = explore.find_specs(root, explore.words(" ".join(ns.topic)), set())[:max(ns.limit, 0)]
        print(json.dumps(rows, indent=2) if ns.json else "\n".join(f"{r['id']}  {r['status']}  {r['title']}" for r in rows))
        return 0
    if ns.cmd == "show":
        spec = find(root, ns.id)
        if ns.json:
            print(json.dumps(detail(root, spec, repo_shape(root)), indent=2))
            return 0
        row = summary(root, spec)
        print(f"{spec.id} — {row['title']}   [{spec.status}]")
        print(f"{row['priority']} · {row['acs']} acceptance criteria · {row['assumptions']} assumptions · "
              f"{row['open_questions']} open questions")
        if row["priority_state"] != "unset":
            print(f"Priority: {row['priority']} ({row['priority_reason']})")
        if row["environments"] is not None:
            print(envlimit.summary_line(row["environments"]))
        print(f"next: {row['next']}")
        return 0
    if ns.cmd == "set-status":
        spec = find(root, ns.id)
        set_status(spec, ns.status, ns.reason, unverified=ns.unverified)
        if ns.status == "done":
            import runs
            runs.mark(root, "build:close")
        print(f"{spec.id}: {ns.status}")
        if ns.status in ("draft", "superseded"):   # spec 254 (AC-254.8): a changed spec stops its background land
            import spec_land_bg
            before = spec_land_bg.load(root, spec.id)
            live = bool(before and before.get("pid") and spec_land_bg.alive(before.get("pid")))
            rec = spec_land_bg.stop(root, spec.id, spec_land_bg.CHANGED.format(id=spec.id))
            if rec and live:
                print(f"stopped the background land of spec PR {rec.get('url')}")
        return 0
    if ns.cmd == "task-done":
        spec = find(root, ns.id)
        import corrections_gate                      # spec 269: the end-of-task check, before the task is marked
        code, lines = corrections_gate.end_of_task(root, spec.id, ns.task)
        for line in lines:
            print(line)
        if code:
            return code
        task_done(spec, ns.task)
        print(f"{spec.id}: {ns.task} done")
        return 0
    if ns.cmd == "hash":
        print(find(root, ns.id).ac_hash())
        return 0
    if ns.cmd == "mutate":
        import mutation
        return mutation.main(ns, root)
    if ns.cmd == "trace":
        spec = find(root, ns.id)
        if ns.chain:
            import spec_chain
            return spec_chain.main_chain(root, spec, as_json=ns.json)
        own_shape = spec_shape(spec, repo_shape(root))
        result = trace(root, spec, repo_test_globs(root, own_shape))
        smoke = _smoke_traced(root, spec, own_shape)
        missing = [a for a, f in result.items() if not f or (a in smoke and not smoke[a])]
        superseded = {a.id: a.superseded_by for a in spec.acs() if a.superseded_by}
        if ns.json:
            doc = {"spec": spec.id, "criteria": result, "missing": missing}
            if superseded:
                doc["superseded"] = superseded
            if smoke:
                doc["smoke"] = smoke
            print(json.dumps(doc, indent=2))
        else:
            for ac, found in result.items():
                if ac in smoke and not smoke[ac]:
                    print(f"MISS {ac}  smoke: no smoke-tagged test")
                else:
                    print(f"{'ok  ' if found else 'MISS'} {ac}  {', '.join(found) or '(no test names it)'}")
            print(f"{len(result) - len(missing)}/{len(result)} criteria traced to tests")
            for old, replacement in superseded.items():
                print(f"superseded {old}  superseded by {replacement}")
        return 1 if missing else 0
    if ns.cmd == "index":
        print(write_index(root).relative_to(root))
        return 0
    if ns.cmd == "list":
        specs, bad = scan(root)
        shape = repo_shape(root) if ns.json and ns.detail else None
        rows = [detail(root, s, shape) if ns.json and ns.detail else summary(root, s)
                for s in specs if ns.all or s.status not in {"done", "superseded"}]
        rows += [broken_summary(root, b) for b in bad]
        if ns.json:
            print(json.dumps(rows, indent=2))
        elif not rows:
            print("(no open specs — start one with `/component:spec <description>`)")
        else:
            for r in rows:
                tasks = f"{r['tasks_done']}/{r['tasks']} tasks" if r["tasks"] else "no plan"
                oq = f", {r['open_questions']} open q" if r["open_questions"] else ""
                print(f"{r['id']:40} {r['priority']:3} {r['status']:10} {r['acs']:>2} AC{oq:12} {tasks:12} next: {r['next']}")
        return 0
    if ns.cmd in ("publish", "land", "review"):
        import spec_pr
        return spec_pr.main(ns, root, find(root, ns.id))
    if ns.cmd == "test-diff" and ns.base is None:   # spec 211: find the base, then run as with it given
        import onesession_state
        import testdiff_base
        for judged in judged_specs(root):    # spec 292: its review judges changed tests; the fallback would list the builder's new ones
            if onesession_state.is_one_session(root, judged.id):
                print(f"ERROR: no base: {judged.id} is built on the one-session path; its review judges changed tests "
                      f"(cplat component build one-session status {judged.number})", file=sys.stderr)
                return 2
        try:
            sha, sid = testdiff_base.resolve(root)
        except testdiff_base.NoBase as e:
            print(f"ERROR: no base: {e.why}; pass it: cplat spec test-diff <base>", file=sys.stderr)
            return 2
        print(f"base: {sha[:7]} (acceptance tests for {sid})")
        ns.base = sha
    if ns.cmd == "test-diff" and ns.base == "red":   # #869: the red commit found here, not by a `git log` call of the model
        found = core.run(["git", "log", "-1", "--format=%H", "--grep", "acceptance tests for"], cwd=root, check=False).stdout.strip()
        if not found:
            raise core.PlatformError("no commit with the red acceptance tests on this branch",
                                     hint="Build Phase 1 commits them as `test(...): acceptance tests for <spec>`")
        print(f"red: {found[:7]}")
        ns.base = found
    given = ns.base if ns.cmd == "test-diff" else None
    if ns.cmd == "test-diff" and core.run(["git", "rev-parse", "--verify", "-q", f"{ns.base}^{{commit}}"], cwd=root,
                                           check=False).returncode != 0:   # #752: a crash on git's exit 128 before
        raise core.PlatformError(f"base {ns.base[:12]} is not a commit of this repository",
                                 hint="pass the commit with the red acceptance tests: git log --oneline --grep 'acceptance tests for'")
    if ns.cmd == "test-diff" and (base := frozen_base(root, ns.base)) != ns.base:
        print(f"base: {base[:7]}, where the red-tests unit ended (spec 169), not {ns.base[:7]}")
        ns.base = base
    if ns.cmd == "test-diff" and ns.defer is not None:   # spec 239
        import testdiff_defer
        if not ns.defer or not ns.reason:
            print("ERROR: --defer needs the files and --reason (the defect)", file=sys.stderr)
            return 2
        if not testdiff_defer.unattended():
            print("ERROR: the user is present: approve with --approve", file=sys.stderr)
            return 1
        try:
            results = testdiff_defer.defer(root, ns.base, ns.defer, ns.task, ns.reason)
        except (OSError, core.PlatformError) as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 1
        for _, _, text in results:
            print(text)
        return 0 if all(ok for _, ok, _ in results) else 1
    if ns.cmd == "test-diff" and ns.correct is not None:   # spec 269
        import testdiff_correct
        try:
            code, lines = testdiff_correct.correct(root, ns.base, ns.correct, ns.task, ns.kind or "", ns.reason or "", ns.follows)
        except (OSError, core.PlatformError) as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 1
        for line in lines:
            print(line, file=sys.stderr if code == 2 else sys.stdout)
        return code
    if ns.cmd == "test-diff" and (ns.approve is not None or ns.tighten is not None):
        # spec 230: added tests need no record, so --approve/--tighten on such files records nothing and just reports them
        named = list(ns.approve or ns.tighten or ns.files)
        verdicts = test_diff(root, ns.base, named) if named else {}
        if verdicts and all(ok and why.startswith("added test") for ok, why in verdicts.values()):
            ns.approve = ns.tighten = None
            ns.files = named
    if ns.cmd == "test-diff" and ns.approve is not None:
        if not ns.approve:
            print("ERROR: --approve needs the files the user approved", file=sys.stderr)
            return 2
        import testdiff_defer
        if testdiff_defer.unattended():
            # #983: no user reads an unattended session, so an approval there is relayed, never the user's own
            print("ERROR: an unattended session cannot approve a test change: only the user approves it\n"
                  "  fix: an unattended run records a frozen-test fix with --defer (cplat spec test-diff --defer <file> "
                  "--task <task> --reason '<the defect>'); --defer applies a retag an approved spec records, an answer the "
                  "person recorded and the person's recorded approve of that exact content; a refused --defer escalates "
                  "with cause decision and the question it prints",
                  file=sys.stderr)
            return 1
        for f, digest in approve_test_change(root, ns.base, ns.approve, ns.reason).items():
            print(f"{f}: approved by the user at sha256 {digest[:12]}")
        try:  # the run record's `approved_test_diffs` (spec 133's PR block reads it); never changes the result
            import runs
            rid = runs.current_run(root)
            for f in ns.approve:
                runs.add_to(rid, "approved_test_diffs", {"file": f, "task": ns.task, "reason": ns.reason})
        except Exception:  # noqa: BLE001
            pass
        return 0
    if ns.cmd == "test-diff" and ns.tighten is not None:
        if not ns.tighten or not ns.reason:
            print("ERROR: --tighten needs the files and --reason (the reviewer's finding)", file=sys.stderr)
            return 2
        result = tighten_test_change(root, ns.base, ns.tighten, ns.reason)
        for f, (ok, why) in result.items():
            print(f"{f}: tightened by an agent, recorded" if ok else f"{f}: refused — {why}")
        try:  # the run record's `approved_test_diffs` (spec 133's PR block reads it); never changes the result
            import runs
            rid = runs.current_run(root)
            for f, (ok, _) in result.items():
                if ok:
                    runs.add_to(rid, "approved_test_diffs", {"file": f, "task": ns.task, "reason": ns.reason, "kind": "tightened"})
        except Exception:  # noqa: BLE001
            pass
        return 0 if all(ok for ok, _ in result.values()) else 1
    if ns.cmd == "test-diff":
        notes: list[str] = []
        result = test_diff(root, ns.base, ns.files, red=given, notes=notes)
        for line in notes:
            print(line)
        for f, (ok, why) in result.items():
            print((f"{f}: {why}" if why else f"{f}: formatting only") if ok else f"{f}: changed — {why}")
        if not result:
            print("no acceptance test changed")
        try:  # spec 269: the paths renamed on main, for the PR; never changes the result
            import runs
            for f, (ok, why) in result.items():
                if ok and why.startswith("path renamed on main: "):
                    for pair in why.removeprefix("path renamed on main: ").split(", "):
                        old_path, new_path = pair.split(" -> ")
                        runs.add_to(runs.current_run(root), "paths_renamed_on_main", {"file": f, "old": old_path, "new": new_path},
                                    unique=True)
        except Exception:  # noqa: BLE001
            pass
        try:  # agent metrics (spec 089): never changes the result
            import runs
            import runs_agents
            runs_agents.refused_test_diff(runs.current_run(root), root, [(f, why) for f, (ok, why) in result.items() if not ok],
                                          by=ns.by, task=ns.task)
        except Exception:  # noqa: BLE001
            pass
        return 0 if all(ok for ok, _ in result.values()) else 1
    if ns.cmd == "ci":
        return ci(root, ns.strict)
    if ns.cmd == "migrate":
        for line in migrate(root, repo_shape(root), ns.write):
            print(line)
        return 0
    return 2
