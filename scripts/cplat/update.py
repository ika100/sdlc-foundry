"""`update-service`: re-apply the platform template to an existing repo on a review branch."""
from __future__ import annotations

import argparse
import datetime
import fnmatch
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

import core
import gates
import gitops
import migrate5
import settingsmerge
import shapecmd
import splitsteps
import updatesafety
from core import PLATFORM_ROOT, PlatformError, Report, run
from uvscript import script_cmd


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cplat platform update", description=__doc__)
    p.add_argument("--ref", default=None, help="platform ref being applied (informational; the running checkout is the source)")
    p.add_argument("--data", action="append", default=[], metavar="KEY=VALUE", help="change a template answer (repeatable)")
    p.add_argument("--repo", default=".", help="repo to update (default: current directory)")
    p.add_argument("--migrate", action="store_true", help="4.x → 5.0 (system.yaml, plugins; v1 `k8s/` removal included); a 5.x system repo → 6.0 (its operators move to a cluster repo)")
    p.add_argument("--skip-tasks", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--verify", action="store_true", help="after the update is merged and synced: operators, moved dev pins, every environment's smoke tests (spec 121)")
    p.add_argument("--context", action="append", metavar="[ENV=]CTX", help="with --verify or the 6.0 --migrate: kube context (of one environment, or of all); repeatable")
    p.add_argument("--cluster", metavar="NAME", help="with the 6.0 --migrate: the cluster repo to use or create")
    p.add_argument("--no-github", action="store_true", help="with the 6.0 --migrate: a local cluster repo (--cluster-dir), no GitHub")
    p.add_argument("--cluster-dir", metavar="PATH", help="with the 6.0 --migrate: the cluster repo's working copy (pull requests become branches)")
    p.add_argument("--component-dir", action="append", metavar="C=DIR", help="with --verify: a checkout of a component for the smoke tests; repeatable")
    p.add_argument("--app", help="with --verify: the application (when the repo has several)")
    return p


def detect_shape(repo: Path) -> str:
    out = run(["bash", str(PLATFORM_ROOT / "scripts" / "detect-shape.sh"), str(repo)], check=False)
    if out.returncode != 0 or not out.stdout.strip():
        raise PlatformError("cannot determine the repo's shape", hint="a .copier-answers.yml with _src_path ending in templates/<shape> is required (see docs/ADOPTING.md, Step 5)")
    return out.stdout.strip()


def needs_migration6(repo: Path) -> bool:
    """Spec 247: a gitops-app repo that still installs operators itself (`operators/`, an `environments.<env>.operators` key, or the
    `property_operators` or `resource_metrics` answer) moves to a cluster repo with `--migrate` before it takes 6.0."""
    if (repo / "operators").exists():
        return True
    answers = gitops.answers(repo)
    if isinstance(answers, dict) and ("property_operators" in answers or "resource_metrics" in answers):
        return True
    for f in sorted((repo / "applications").glob("*/system.yaml")):
        try:
            envs = (yaml.safe_load(f.read_text()) or {}).get("environments")
        except (OSError, yaml.YAMLError, AttributeError):
            continue
        if isinstance(envs, dict) and any(isinstance(e, dict) and "operators" in e for e in envs.values()):
            return True
    return False


def resolve(argv: list[str], allow6: bool = False) -> dict:
    """`allow6`: the 6.0 migration resolves the repo itself (it removes the operator inputs first, then runs the regular update)."""
    ns = build_parser().parse_args(argv)
    repo = Path(ns.repo).resolve()
    if not (repo / ".git").exists():   # a file in a git worktree
        raise PlatformError(f"{repo} is not a git repository")
    if shapecmd.resolve(repo) == "platform":
        raise PlatformError("the platform repo is not updated from a template",
                            hint="the platform is released through its own procedure: CONTRIBUTING.md, Releases")
    if not (repo / ".copier-answers.yml").is_file():
        raise PlatformError("no .copier-answers.yml in the repo", hint="see docs/ADOPTING.md → 'Adopt the template for skeleton updates'")
    if run(["git", "status", "--porcelain"], cwd=repo).stdout.strip():
        raise PlatformError("the working tree has uncommitted changes", hint="commit or stash first; the update must be one reviewable commit")
    for kv in ns.data:
        if "=" not in kv:
            raise PlatformError(f"--data expects KEY=VALUE, got '{kv}'")
    shape = detect_shape(repo)
    if shape == "system" and not allow6 and not (ns.migrate and _major(core.read_stamp(repo).get("platform")) >= 5 and needs_migration6(repo)) \
            and (err := splitsteps.refusal(repo)):   # the 6.0 migration names several systems in its own refusal
        raise err
    entry = next(s for s in core.registry.load() if s["id"] == shape)
    ns.data += host_answer(repo, entry["template"], ns.data)
    stamp = core.read_stamp(repo)
    unmigrated = _major(stamp.get("platform")) < 5 or (shape == "system" and bool(_old_files(repo)))
    if unmigrated and not ns.migrate:
        raise PlatformError(f"this repo is on platform {stamp.get('platform') or 'none'}: 5.0 changes its files and plugins",
                            hint="run cplat platform update --migrate (or /platform:update --migrate)")
    if shape == "system" and not unmigrated and not allow6 and needs_migration6(repo):
        if ns.migrate:
            return {"migrate6": True}
        raise PlatformError(f"this repo is on platform {stamp.get('platform') or 'none'}: 6.0 moves the operators to a cluster repo",
                            hint="/platform:update --migrate (preview with --dry-run)")
    return {"unmigrated": unmigrated, "repo": repo, "shape": shape, "template": entry["template"], "data": ns.data, "old": stamp.get("platform"),
            "new": core.platform_version(), "ref": ns.ref or stamp.get("ref") or "main", "skip_tasks": ns.skip_tasks, "migrate": ns.migrate and not allow6,
            "dry_run": ns.dry_run, "json": ns.json}


def host_answer(repo: Path, template: str, data: list[str]) -> list[str]:
    """#1360: `github_host=<origin's host>` for a template that asks it, when the answers lack it and the host is not github.com."""
    try:
        questions = yaml.safe_load((PLATFORM_ROOT / "templates" / template / "copier.yml").read_text()) or {}
    except (OSError, yaml.YAMLError):
        return []
    if "github_host" not in questions or "github_host" in gitops.answers(repo) or any(kv.startswith("github_host=") for kv in data):
        return []
    host = core.gh_host(repo)
    return [] if host == core.GITHUB_HOST else [f"github_host={host}"]


def _major(version: str | None) -> int:
    try:
        return int(str(version).split(".")[0])
    except ValueError:
        return -1


def _old_files(repo: Path) -> list[str]:
    """The 4.x inputs (applications/*/app.yaml, services.yaml) a system repo still has, as repo-relative paths."""
    base = repo / "applications"
    return sorted(p.relative_to(repo).as_posix() for f in ("app.yaml", "services.yaml") for p in base.glob(f"*/{f}"))


def branch_name(repo: Path | None = None) -> str:
    """chore/platform-update-YYYYMMDD, with -2, -3, … when that branch already exists (a second update the same day)."""
    base = "chore/platform-update-" + datetime.date.today().strftime("%Y%m%d")
    if repo is None:
        return base
    taken = set(run(["git", "branch", "--list", "--format=%(refname:short)", base + "*"], cwd=repo).stdout.split())
    name, n = base, 2
    while name in taken:
        name, n = f"{base}-{n}", n + 1
    return name


def project_owned_patterns(template: str) -> list[str]:
    """The template's `_skip_if_exists` globs: bootstrap-only paths (app code, tests, ADRs ...) that updates must never touch."""
    cfg = PLATFORM_ROOT / "templates" / template / "copier.yml"
    try:
        return [str(p) for p in (yaml.safe_load(cfg.read_text()) or {}).get("_skip_if_exists") or []]
    except (OSError, yaml.YAMLError):
        return []


# repo-owned once they exist, but the skeleton needs them: added when missing, never replaced (CLAUDE.md imports the notes, #239)
SEEDS = {".secrets.baseline.json", ".claude/project-notes.md"}

# #678: the #420 exclude-lines pattern before it covered the log tailer's `checksum/tailer` (spec 182)
OLD_GENERATED_LINES = "(checksum/config: "
NEW_GENERATED_LINES = "(checksum/(config|tailer): "


def widen_generated_lines(repo: Path) -> bool:
    """The repo-owned secrets baseline keeps the #420 pattern of the repo's first render; widen exactly that pattern so the
    generated `checksum/tailer` line passes the scan too. Nothing else in the file changes. Returns True when it changed."""
    p = repo / ".secrets.baseline.json"
    try:
        text = p.read_text()
    except OSError:
        return False
    if OLD_GENERATED_LINES not in text:
        return False
    p.write_text(text.replace(OLD_GENERATED_LINES, NEW_GENERATED_LINES))
    return True


def drop_new_project_owned_files(repo: Path, patterns: list[str], keep: tuple[str, ...] = ()) -> list[str]:
    """copier creates files that do not exist yet even inside `_skip_if_exists` paths. For an update that is wrong: a repo that
    evolved its own app code or tests must not receive new starter files (and tests that assert the starter UI). Remove them.
    Paths under `keep` (what the update itself wrote before copier ran, spec 201) stay."""
    dropped = []
    for line in run(["git", "status", "--porcelain", "-uall"], cwd=repo).stdout.splitlines():
        if not line.startswith("??"):
            continue
        path = line[3:]
        if path not in SEEDS and not path.startswith(keep) and any(fnmatch.fnmatch(path, pattern) for pattern in patterns):
            (repo / path).unlink()
            dropped.append(path)
    for directory in sorted({str(Path(d).parent) for d in dropped}, key=len, reverse=True):   # tidy empty directories
        try:
            (repo / directory).rmdir()
        except OSError:
            pass
    return dropped


def _cmd(v) -> str:
    return " && ".join(v) if isinstance(v, list) else str(v)


INIT_HOOK = "shell init_hook"
WHERE_INIT_HOOK = ("add the lines you still need back to shell.init_hook (git show HEAD~1:devbox.json); "
                   "the template's hook syncs every workspace member when pyproject.toml has [tool.uv.workspace]")


def merge_devbox(project: dict, template: dict, baseline: dict | None = None) -> tuple[dict, list[str], list[tuple[str, str]]]:
    """Spec 060: the template's devbox.json wins; recipes, packages and env vars only the project has are kept.
    Returns (merged, kept labels, replaced (label, project's old value)). With a baseline (the template at the repo's
    previous platform version, spec 086), an entry equal to the baseline's is a template change, not a replaced one."""
    import copy
    merged = copy.deepcopy(template)
    kept: list[str] = []
    replaced: list[tuple[str, str]] = []
    base = baseline or {}

    mine = (project.get("shell") or {}).get("scripts") or {}
    theirs = (template.get("shell") or {}).get("scripts") or {}
    bscripts = (base.get("shell") or {}).get("scripts") or {}
    for name, cmd in mine.items():
        if name not in theirs:
            merged.setdefault("shell", {}).setdefault("scripts", {})[name] = cmd
            kept.append(f"scripts {name}")
        elif _cmd(cmd) != _cmd(theirs[name]) and not (name in bscripts and _cmd(bscripts[name]) == _cmd(cmd)):
            replaced.append((f"scripts {name}", _cmd(cmd)))

    pkgs, tpkgs, bpkgs = project.get("packages"), template.get("packages"), base.get("packages")
    if isinstance(pkgs, list) and isinstance(tpkgs, list):
        tnames = {p.split("@", 1)[0]: p for p in tpkgs}
        bnames = {p.split("@", 1)[0]: p for p in bpkgs} if isinstance(bpkgs, list) else {}
        for p in pkgs:
            name = p.split("@", 1)[0]
            if name not in tnames:
                merged["packages"].append(p)
                kept.append(f"packages {p}")
            elif p != tnames[name] and bnames.get(name) != p:
                replaced.append((f"packages {name}", p))
    elif isinstance(pkgs, dict) and isinstance(tpkgs, dict):
        bd = bpkgs if isinstance(bpkgs, dict) else {}
        for name, ver in pkgs.items():
            if name not in tpkgs:
                merged["packages"][name] = ver
                kept.append(f"packages {name}")
            elif ver != tpkgs[name] and not (name in bd and bd[name] == ver):
                replaced.append((f"packages {name}", str(ver)))

    hook, thook = (project.get("shell") or {}).get("init_hook"), (template.get("shell") or {}).get("init_hook")
    bhook = (base.get("shell") or {}).get("init_hook")
    if hook and thook is not None and _cmd(hook) != _cmd(thook) and not (bhook is not None and _cmd(bhook) == _cmd(hook)):
        replaced.append((INIT_HOOK, _cmd(hook)))   # #1188: named, never replaced silently

    tenv = template.get("env") or {}
    benv = base.get("env") or {}
    for name, val in (project.get("env") or {}).items():
        if name not in tenv:
            merged.setdefault("env", {})[name] = val
            kept.append(f"env {name}")
        elif val != tenv[name] and not (name in benv and benv[name] == val):
            replaced.append((f"env {name}", str(val)))
    return merged, kept, replaced


def _archive(tag: str, path: str, root: Path) -> bytes:
    """`git archive <tag> <path>` in the platform checkout. The marketplace clone cplat runs from is shallow and has no
    tags, so a missing tag is fetched from origin first; without it every difference would count as a customisation."""
    cmd = ["git", "archive", tag, path]
    got = subprocess.run(cmd, cwd=root, capture_output=True)
    if got.returncode != 0:
        subprocess.run(["git", "fetch", "-q", "--depth", "1", "origin", f"refs/tags/{tag}:refs/tags/{tag}"], cwd=root,
                       capture_output=True, check=True)
        got = subprocess.run(cmd, cwd=root, capture_output=True, check=True)
    return got.stdout


def render_baseline(template: str, old: str | None, answers: str, dest: Path, root: Path = PLATFORM_ROOT) -> Path | None:
    """The template as rendered at platform `old` with the repo's pre-update answers, or None when it cannot be (spec 086)."""
    if not old:
        return None
    try:
        src = dest / "src"
        src.mkdir(parents=True, exist_ok=True)
        archive = _archive(f"v{old}", "templates", root)
        subprocess.run(["tar", "-x", "-C", str(src)], input=archive, capture_output=True, check=True)
        data = dest / "answers.yml"
        data.write_text(answers)
        out = dest / "out"
        out.mkdir()
        subprocess.run([*core.find_copier(), "copy", str(src / "templates" / template), str(out), "--data-file", str(data),
                        "--overwrite", "--defaults", "--trust", "--skip-tasks"], capture_output=True, check=True)
        return out
    except Exception:   # the baseline is advisory: the update never fails because of it
        return None


def move_ci_gates(project: dict, template: dict, baseline: dict | None) -> tuple[list[str], list[str]]:
    """-> (moved, dropped): gates of the project's old `ci` the new template `ci` does not run (and the baseline `ci`
    did not run). `moved` when the project has no `ci-extra`, else `dropped`."""
    def scripts(d: dict | None) -> dict:
        return {k: _cmd(v) for k, v in ((d or {}).get("shell") or {}).get("scripts", {}).items()}
    mine, theirs, base = scripts(project), scripts(template), scripts(baseline)
    merged = {**mine, **theirs}
    known = {gates._real(g, theirs) for g in gates.chain(theirs.get("ci", ""))}
    if baseline is not None:
        known |= {gates._real(g, base) for g in gates.chain(base.get("ci", ""))}
    missing: list[str] = []
    for g in gates.chain(mine.get("ci", "")):
        if g != gates.CI_EXTRA and g not in missing and gates._real(g, merged) not in known:
            missing.append(g)
    return (missing, []) if gates.CI_EXTRA not in mine else ([], missing)


def _ci_is_template_change(project: dict, template: dict, baseline: dict | None, taken: list[str]) -> bool:
    """True when the project's `ci`, minus the gates moved or dropped, is the old template's `ci` (spec 086)."""
    suffix = " && " + gates.CI_EXTRA_STEP

    def ci(d: dict | None) -> str:
        cmd = _cmd((((d or {}).get("shell") or {}).get("scripts") or {}).get("ci", ""))
        return cmd[:-len(suffix)] if cmd.endswith(suffix) else cmd   # a `ci` from this platform version ends with the step
    mine = ci(project)
    steps = [g for g in gates.chain(mine) if g not in taken]
    if mine != " && ".join(f"devbox run {g}" for g in gates.chain(mine)):
        return False
    if baseline is not None:
        return steps == gates.chain(ci(baseline))
    return steps == [g for g in gates.chain(ci(template)) if g != gates.CI_EXTRA]


def _readme_changed(template: str, old: str | None) -> bool:
    """True when the template's README changed since the repo's platform version, or that version is unknown."""
    path = f"templates/{template}/README.md.jinja"
    if not old:
        return True
    rc = run(["git", "diff", "--quiet", f"v{old}", "--", path], cwd=PLATFORM_ROOT, check=False).returncode
    return rc != 0


def refresh_devbox_lock(repo: Path, changed: list[str]) -> str | None:   # tests replace this
    """devbox.lock must match the merged devbox.json, or the next `devbox install` rewrites it and every run starts with a dirty
    tree. Returns a next step when the lock could not be refreshed here."""
    if "devbox.json" not in changed or not (repo / "devbox.lock").is_file():
        return None
    step = "run `devbox install` and commit devbox.lock in this branch, or the next devbox run rewrites it"
    if shutil.which("devbox") is None:
        return "devbox is not installed here: " + step
    proc = run(["devbox", "install"], cwd=repo, check=False, timeout=1800)
    if proc.returncode != 0:
        return f"`devbox install` failed (exit {proc.returncode}), so devbox.lock may not match devbox.json: " + step
    return None


def ensure_playwright(repo: Path, template: str) -> tuple[bool, str | None]:
    """Spec 091: every web-nextjs repo has the Playwright scaffold, so a project-owned package.json that opted out gets
    `@playwright/test` and the `e2e` script. Returns (added, next step when the lockfile could not be refreshed)."""
    path = repo / "package.json"
    if not path.is_file():
        return False, None
    try:
        pkg = json.loads(path.read_text())
    except ValueError:
        return False, None
    if not isinstance(pkg, dict) or any("@playwright/test" in (pkg.get(k) or {}) for k in ("dependencies", "devDependencies")):
        return False, None
    src = PLATFORM_ROOT / "templates" / template / "package.json.jinja"
    m = re.search(r'"@playwright/test"\s*:\s*"([^"]+)"', src.read_text()) if src.is_file() else None
    pkg.setdefault("devDependencies", {})["@playwright/test"] = m.group(1) if m else "latest"
    if isinstance(pkg.get("scripts"), dict):
        pkg["scripts"].setdefault("e2e", "playwright test")
    path.write_text(json.dumps(pkg, indent=2) + "\n")
    step = "refresh the lockfile: devbox run -- pnpm install, then commit pnpm-lock.yaml"
    try:
        proc = run(["devbox", "run", "--", "pnpm", "install", "--lockfile-only"], cwd=repo, check=False, timeout=600)
    except (PlatformError, OSError):
        return True, step
    return True, (step if proc.returncode != 0 else None)


def merge_devbox_file(repo: Path, before: str | None, baseline: dict | None = None
                      ) -> tuple[list[str], list[tuple[str, str]], str | None, list[str], list[str]]:
    """Merge the project's devbox.json (before the update) into the rendered one. Rewrites only when something is kept or moved.
    Returns (kept, replaced, note, moved to ci-extra, dropped gates)."""
    path = repo / "devbox.json"
    if before is None or not path.is_file():
        return [], [], None, [], []
    try:
        project = json.loads(before)
    except ValueError:
        return [], [], "devbox.json was not valid JSON: replaced by the template's file — re-add your recipes from `git show HEAD~1:devbox.json`", [], []
    text = path.read_text()
    template = json.loads(text)
    merged, kept, replaced = merge_devbox(project, template, baseline)
    moved, dropped = move_ci_gates(project, template, baseline)
    if moved:
        merged.setdefault("shell", {}).setdefault("scripts", {})[gates.CI_EXTRA] = " && ".join(f"devbox run {g}" for g in moved)
    if kept or moved:
        path.write_text(_insert_kept(text, template, merged))
    if _ci_is_template_change(project, template, baseline, moved + dropped):
        replaced = [(k, v) for k, v in replaced if k != "scripts ci"]
    return kept, replaced, None, moved, dropped


def _close(text: str, start: int) -> int:
    """Index of the bracket closing the one at `start`, skipping JSON strings."""
    depth, i, in_str = 0, start, False
    while i < len(text):
        c = text[i]
        if in_str:
            if c == "\\":
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError("unbalanced JSON")


def _insert_kept(text: str, template: dict, merged: dict) -> str:
    """Add the kept entries to the rendered template text without reformatting it (templates align their recipes);
    falls back to a plain dump when the text cannot be edited safely."""
    import json
    out = text
    try:
        for section, path in (("scripts", ("shell", "scripts")), ("packages", ("packages",)), ("env", ("env",))):
            new, old = merged, template
            for k in path:
                new, old = (new or {}).get(k), (old or {}).get(k)
            if new == old:
                continue
            m = re.search(rf'"{section}"\s*:\s*([\[{{])', out)
            if not m or old is None:
                raise ValueError(section)
            end = _close(out, m.start(1))
            body = out[m.start(1) + 1:end]
            indent = (re.findall(r"\n([ \t]+)\S", body) or ["  "])[-1]
            if isinstance(new, list):
                extra = [json.dumps(v) for v in new[len(old):]]
            else:
                extra = [f"{json.dumps(k)}: {json.dumps(v)}" for k, v in new.items() if k not in old]
            head = body.rstrip()
            sep = "," if head.strip() else ""
            insert = sep + "".join(f"\n{indent}{e}" + ("," if i < len(extra) - 1 else "") for i, e in enumerate(extra))
            tail = body[len(head):]
            out = out[:m.start(1) + 1] + head + insert + tail + out[end:]
        if json.loads(out) == merged:
            return out
    except ValueError:
        pass
    return json.dumps(merged, indent=2) + "\n"


def pin_dev_steps(repo: Path, shape: str) -> list[str]:
    """Spec 062: what an existing repo needs once the update brings dev-follows-main."""
    import newsvc
    url = run(["git", "remote", "get-url", "origin"], cwd=repo, check=False).stdout.strip()
    m = core.parse_remote(url)                 # any GitHub host (#1358)
    slug = m[1] if m else f"<org>/{repo.name}"
    if shape == "system" and (repo / ".github/workflows/pin-dev.yml").is_file():
        return ["let pin PRs merge themselves (spec 062): " + " && ".join(" ".join(c) for c in newsvc.pin_settings_cmds(slug))]
    app_file = repo / ".platform-app.yml"
    ci_file = repo / ".github" / "workflows" / "ci.yml"
    if app_file.is_file() and ci_file.is_file() and "\n  pin-dev:" in ci_file.read_text():
        apps = re.findall(r"^\s*-\s*([^\s#]+)", app_file.read_text(), re.M)
        if m is None:
            slug = f"{apps[0].split('/')[0]}/{repo.name}" if apps else slug
        return [newsvc.token_step(app, [slug]) for app in apps]
    return []


RENDER_V4 = PLATFORM_ROOT / "scripts" / "cplat" / "assets" / "render_v4.py"   # the frozen 4.7 renderer (spec 114)
OLD_NAMES = ("app.yaml", "services.yaml")
NOT_RENDERED = (*OLD_NAMES, "system.yaml")


def _owner(repo: Path) -> str | None:
    org = gitops.answers(repo).get("github_org")
    if org:
        return str(org)
    url = run(["git", "remote", "get-url", "origin"], cwd=repo, check=False).stdout.strip()
    found = core.parse_remote(url)             # any GitHub host (#1358)
    return found[1].split("/", 1)[0] if found else None


def _tree(root: Path) -> dict[str, bytes]:
    """Every generated file under applications/ and bootstrap/ (path -> bytes); the system's inputs are not generated."""
    out: dict[str, bytes] = {}
    for base in ("applications", "bootstrap"):
        for p in sorted((root / base).rglob("*")) if (root / base).is_dir() else []:
            if p.is_file() and p.name not in NOT_RENDERED:
                out[p.relative_to(root).as_posix()] = p.read_bytes()
    return out


_CLUSTER_FILE = re.compile(r"^applications/[^/]+/addons/[^/]+/[^/]+/cluster\.yaml$")
_DB_IMAGE = re.compile(rb"(imageName: ghcr\.io/cloudnative-pg/postgresql:)(\d+)\S*")


def _digested_refs(repo: Path) -> list[bytes]:
    """The engine image references of the repo's renderer table that carry a digest (spec 121), except the database ones."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("render_repo_pins", repo / "scripts" / "render.py")
    if spec is None or spec.loader is None:
        return []
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception:  # noqa: BLE001 - an unreadable renderer is reported by the render itself
        return []
    refs = [*mod.VALKEY_IMAGES.values(), *mod.NATS_IMAGES.values(), mod.SEAWEEDFS_IMAGE, mod.VELERO_AWS_PLUGIN_IMAGE, mod.COLLECTOR_IMAGE,
            mod.LGTM_IMAGE]
    return [r.encode() for r in refs if "@sha256:" in r]


def _normalised(tree: dict[str, bytes], pins: list[bytes] = ()) -> dict[str, bytes]:
    """The migration proof ignores the database image beyond its major (AC-115.6, AC-115.17) and the digest the versions
    table (spec 121) adds to the other engine images: exactly those references, mapped back to tag only."""
    out = {}
    for p, b in tree.items():
        b = _DB_IMAGE.sub(rb"\1\2", b) if _CLUSTER_FILE.match(p) else b
        for ref in pins:
            b = b.replace(ref, ref.split(b"@", 1)[0])
        out[p] = b
    return out


_NS_LABEL = b"        managedNamespaceMetadata:\n          labels:\n            app.kubernetes.io/managed-by: gitops-app\n"
_ELEMENT_NS = re.compile(rb"^(      - name: [^\n]+)\n        namespace: [^\n]+\n", re.M)
_SET_NAME = re.compile(rb"^  name: (\S+)\n", re.M)


def _without_namespace_label(tree: dict[str, bytes]) -> dict[str, bytes]:
    """The migration proof ignores what spec 249 adds to the ApplicationSets: the namespace label (`managedNamespaceMetadata`), the
    `namespace` of each list element and the `{{namespace}}` destination, which is the `<system>-<env>` of the set's name again."""
    out = {}
    for p, b in tree.items():
        if p.rsplit("/", 1)[-1].startswith("applicationset") and b"kind: ApplicationSet" in b:
            docs = []
            for doc in b.split(b"---\n"):
                doc = _ELEMENT_NS.sub(rb"\1\n", doc.replace(_NS_LABEL, b""))
                m = _SET_NAME.search(doc)
                docs.append(doc.replace(b"namespace: '{{namespace}}'", b"namespace: " + m.group(1)) if m else doc)
            b = b"---\n".join(docs)
        out[p] = b
    return out


def _generator_backed(text: bytes | str) -> bool:
    """True for an ExternalSecret whose `spec.dataFrom` has a `generatorRef`."""
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError:
        return False
    return isinstance(doc, dict) and any(
        isinstance(item, dict) and "generatorRef" in (item.get("sourceRef") or {}) for item in (doc.get("spec") or {}).get("dataFrom") or [])


def _without_credential_writers(tree: dict) -> dict:
    """The migration proof ignores what writes a generated credential (spec 128): `password-generator.yaml`, `credentials-*.yaml` and
    generator-backed `externalsecret-*.yaml` (values are bytes or text), also in the `resources` of the same directory's `kustomization.yaml` (compared parsed)."""
    def dropped(p: str) -> bool:
        name = p.rsplit("/", 1)[-1]
        return (name == "password-generator.yaml" or (name.startswith("credentials-") and name.endswith(".yaml"))
                or (name.startswith("externalsecret-") and name.endswith(".yaml") and _generator_backed(tree[p])))
    gone = {p for p in tree if dropped(p)}
    out = {p: b for p, b in tree.items() if p not in gone}
    for p in list(out):
        if p.rsplit("/", 1)[-1] != "kustomization.yaml":
            continue
        folder = p.rpartition("/")[0]
        names = {g.rsplit("/", 1)[-1] for g in gone if g.rpartition("/")[0] == folder}
        if not names:
            continue
        try:
            doc = yaml.safe_load(out[p])
        except yaml.YAMLError:
            continue
        if isinstance(doc, dict) and isinstance(doc.get("resources"), list):
            doc["resources"] = [r for r in doc["resources"] if r not in names]
            dumped = yaml.safe_dump(doc, sort_keys=True)
            out[p] = dumped.encode() if isinstance(out[p], bytes) else dumped
    return out


_TAILER_IMAGE = re.compile(r"^python:[\w.\-]+$")
LOG_TAILER_FILES = {"collector.yaml", "kustomization.yaml", "serviceaccount.yaml", "role.yaml", "rolebinding.yaml", "tailer-configmap.yaml"}


def _tailer_parts_out(doc: dict) -> None:
    """Remove from a parsed collector.yaml (Deployment) or kustomization.yaml only what the tailer adds; anything else stays."""
    if doc.get("kind") == "Kustomization" and isinstance(doc.get("resources"), list):
        doc["resources"] = sorted(r for r in doc["resources"] if r not in LOG_TAILER_FILES - {"collector.yaml", "kustomization.yaml"})   # 4.7 listed them in another order
    if doc.get("kind") == "Deployment":
        tpl = doc["spec"]["template"]
        (tpl.get("metadata") or {}).get("annotations", {}).pop("checksum/tailer", None)
        pod = tpl["spec"]
        for key in ("serviceAccountName", "automountServiceAccountToken"):
            pod.pop(key, None)
        pod["containers"] = [c for c in pod["containers"] if c.get("name") != "log-tailer"]
        pod["volumes"] = [v for v in pod.get("volumes", []) if v.get("name") not in ("tailer", "sa-token")]


def _without_log_tailer(tree: dict, only_added_parts: bool = False) -> dict:
    """The migration proof ignores the log tailer (spec 182): an environment with observability gains it in 5.x, so the collector
    Deployment, its kustomization and the tailer's files in `addons/<env>/observability/` differ from the 4.7 render by design.
    Environments without observability are not touched, and the rest of the observability directory (ConfigMap, Service) is still compared.
    The guard-rail policies are compared parsed, without the tailer's image (`python:<tag>`, the credentials image) among the allowed registries."""
    in_obs = lambda p: p.rpartition("/")[0].endswith("/observability") and p.rsplit("/", 1)[-1] in LOG_TAILER_FILES  # noqa: E731
    # only_added_parts (the lost check, every update): collector.yaml and kustomization.yaml stay, minus what the tailer adds,
    # so a local change to them is still compared; the migration proof drops both files whole
    out = {p: b for p, b in tree.items() if not (in_obs(p) and not (only_added_parts and p.rsplit("/", 1)[-1] in ("collector.yaml", "kustomization.yaml")))}
    for p in list(out):
        if only_added_parts and in_obs(p):
            try:
                doc = yaml.safe_load(out[p])
                _tailer_parts_out(doc)
            except (yaml.YAMLError, KeyError, TypeError, AttributeError):
                continue
            dumped = yaml.safe_dump(doc, sort_keys=True)
            out[p] = dumped.encode() if isinstance(out[p], bytes) else dumped
    for p in list(out):
        if not (p.rsplit("/", 1)[-1] == "policy.yaml" and "/policies/" in p):
            continue
        try:
            doc = yaml.safe_load(out[p])
            for var in doc["spec"]["variables"]:
                if var["name"] == "registries":
                    var["expression"] = json.dumps([r for r in json.loads(var["expression"]) if not _TAILER_IMAGE.match(r)])
            for rule in doc["spec"]["validations"]:
                if rule["message"].startswith("images must come from an allowed registry: "):
                    head, _, names = rule["message"].partition(": ")
                    rule["message"] = head + ": " + ", ".join(n for n in names.split(", ") if not _TAILER_IMAGE.match(n))
        except (yaml.YAMLError, KeyError, TypeError, ValueError):
            continue
        dumped = yaml.safe_dump(doc, sort_keys=True)
        out[p] = dumped.encode() if isinstance(out[p], bytes) else dumped
    return out


def convert_systems(repo: Path) -> list[dict]:
    """Convert every 4.x application directory; any problem stops the migration before anything changes."""
    owner = _owner(repo)
    found: list[dict] = []
    problems: list[str] = []
    for rel in _old_files(repo):
        d = Path(rel).parent
        if any(f["dir"] == d for f in found):
            continue
        texts = {n: (repo / d / n).read_text() if (repo / d / n).is_file() else "" for n in OLD_NAMES}
        try:
            docs = {n: yaml.safe_load(t) or {} for n, t in texts.items()}
        except yaml.YAMLError as e:
            raise PlatformError(f"cannot migrate {d} to 5.0: {str(e).splitlines()[0]}", hint="nothing was changed; fix the YAML and run again") from e
        conv = migrate5.convert(d.name, docs["app.yaml"], docs["services.yaml"], owner)
        problems += [f"{d}/{p}" if p.startswith(OLD_NAMES) else p for p in conv.problems]
        found.append({"dir": d, "text": migrate5.dump(conv.doc), "comments": any(migrate5.has_comments(t) for t in texts.values()),
                      "deleted": [f"{d.as_posix()}/{n}" for n in OLD_NAMES if (repo / d / n).is_file()]})
    if problems:
        names = ", ".join(f["dir"].as_posix() for f in found)
        raise PlatformError(f"cannot migrate {names} to 5.0: these values have no place in system.yaml:\n  " + "\n  ".join(problems),
                            hint="nothing was changed; remove or move them, commit, and run again")
    return found


def reference_render(repo: Path, tmp: Path) -> dict[str, bytes]:
    """What the frozen 4.7 renderer makes of HEAD (in a temporary copy)."""
    root = tmp / "v4"
    root.mkdir()
    archive = subprocess.run(["git", "archive", "HEAD"], cwd=repo, capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(root)], input=archive, capture_output=True, check=True)
    (root / "scripts").mkdir(exist_ok=True)
    shutil.copyfile(RENDER_V4, root / "scripts" / "render.py")
    run(script_cmd("scripts/render.py"), cwd=root)
    return _tree(root)


def apply_systems(repo: Path, systems: list[dict], reference: dict[str, bytes]) -> None:
    """Write system.yaml, delete the old inputs, render with the repo's 5.0 renderer and compare with the 4.7 render."""
    for s in systems:
        (repo / s["dir"] / "system.yaml").write_text(s["text"])
        for rel in s["deleted"]:
            (repo / rel).unlink()
    gitops.render(repo)
    pins = _digested_refs(repo)
    reference = _without_log_tailer(_without_credential_writers(_normalised(reference)))
    after = _without_log_tailer(_without_credential_writers(_normalised(_without_namespace_label(_tree(repo)), pins)))
    diff =[f"{p} (changed)" for p in sorted(reference) if p in after and after[p] != reference[p]]
    diff += [f"{p} (missing)" for p in sorted(reference) if p not in after]
    diff += [f"{p} (extra)" for p in sorted(after) if p not in reference]
    if diff:
        names = ", ".join(s["dir"].as_posix() for s in systems)
        raise PlatformError(f"cannot migrate {names} to 5.0: the 5.0 render differs from 4.7:\n  " + "\n  ".join(diff),
                            hint="nothing was changed; report it with /issue:report")


def _ignored(repo: Path) -> set[str]:
    return set(run(["git", "ls-files", "--others", "--ignored", "--exclude-standard"], cwd=repo, check=False).stdout.splitlines())


def rollback(repo: Path, cur: str, branch: str, created: bool, ignored: set[str]) -> None:
    """Back to the state before the migration: tracked files, untracked files and the ignored files the migration made."""
    run(["git", "reset", "--hard", "-q"], cwd=repo, check=False)
    run(["git", "clean", "-fdq"], cwd=repo, check=False)
    for rel in _ignored(repo) - ignored:
        (repo / rel).unlink(missing_ok=True)
    if created:
        run(["git", "checkout", "-q", cur], cwd=repo, check=False)
        run(["git", "branch", "-D", branch], cwd=repo, check=False)


# ---------------- versions: the change list of a system repo update (spec 121, AC-121.11, AC-121.20, AC-121.23) ----------------

def _targets(mod, app_dir: Path, system: str, r: str, typ: str, env: str):
    """The rendered file of an instance: (path, type)."""
    folder = app_dir / "addons" / env / r
    if typ == "database":
        base = f"{system}-{r}"
        try:
            active = next(c["name"] for c in mod.read_restore_state(app_dir, env, r)[0] if c["role"] == "active")
        except (mod.RenderError, StopIteration):
            return None
        return folder / ("cluster.yaml" if active == base else f"cluster-g{active[len(base) + 2:]}.yaml")
    return folder / {"cache": "statefulset.yaml", "broker": "server.yaml", "bucket": "seaweed.yaml"}[typ]


def _cache_url(app_dir: Path, env: str, name: str) -> str | None:
    """The url template of a cache's Secret `<system>-<name>-app`: `data.url` of the credentials plan (5.5), else of the ExternalSecret (5.4);
    None when neither has it (specs 127, 128)."""
    folder = app_dir / "addons" / env / name
    try:
        plan = json.loads(yaml.safe_load((folder / "credentials-configmap.yaml").read_text())["data"]["plan.json"])
        url = next(s["data"]["url"] for s in plan["secrets"] if s["name"].endswith("-app"))
    except Exception:  # noqa: BLE001 - a missing file or key: try the 5.4 form
        url = None
    if url is None:
        try:
            url = yaml.safe_load((folder / "externalsecret.yaml").read_text())["spec"]["target"]["template"]["data"]["url"]
        except Exception:  # noqa: BLE001 - a missing file or key means no url to compare
            return None
    return url if isinstance(url, str) else None


def _instances(mod, repo: Path) -> dict[tuple[str, str, str], dict]:
    """{(system, resource, env): {type, major, pin (rendered now, or None), table}} of every in-cluster resource instance."""
    out: dict[tuple[str, str, str], dict] = {}
    for sysfile in sorted((repo / "applications").glob("*/system.yaml")):
        app_dir = sysfile.parent
        try:
            doc = yaml.safe_load(sysfile.read_text()) or {}
            cfgs = mod.validate_resources(doc, app_dir)
        except Exception:  # noqa: BLE001 - an invalid system is reported by the render itself
            continue
        system = str(doc.get("system") or app_dir.name)
        for r, rc in cfgs.items():
            typ = rc["type"]
            for env, e in rc["envs"].items():
                if e.get("external"):
                    continue
                major = e.get("version")
                path = _targets(mod, app_dir, system, r, typ, env)
                held = mod.rendered_pin(path, typ) if path else None
                try:
                    table = mod.table_pin(typ, major if typ != "bucket" else None)["pin"]
                except KeyError:
                    table = None
                out[(system, r, env)] = {"type": typ, "major": major, "pin": held["pin"] if held else None, "table": table,
                                         "url": _cache_url(app_dir, env, r) if typ == "cache" else None}
    return out


_OPERATOR_REV = re.compile(r"^\s*targetRevision:\s*['\"]?([^\s'\"]+)", re.M)


def _operator_revisions(repo: Path) -> dict[str, str]:
    out = {}
    for p in sorted((repo / "operators" / "apps").glob("*.yaml")):
        m = _OPERATOR_REV.search(p.read_text())
        if m:
            out[p.stem] = m.group(1)
    return out


def rerender_cluster(repo: Path, written: set[str]) -> int:
    """A cluster repo: re-render rendered/ with the updated scripts/render.py, which the template update never touches (it is the
    render's output), so the review branch passes its own render check (#264). The render also removes the cluster/ of an earlier
    release (spec 227). Adds the changed paths to `written`; returns their count."""
    before = _generated_snapshot(repo, ("cluster", "rendered"))
    core.drop_render_cache(repo)
    res = run(script_cmd("scripts/render.py"), cwd=repo, check=False, env=core.RENDER_ENV)
    if res.returncode != 0:
        lines = [ln for ln in (res.stderr or res.stdout or "").splitlines() if ln.strip()]
        raise PlatformError("the updated cluster render fails: " + (lines[-1] if lines else f"exit {res.returncode}"),
                            hint="fix cluster.yaml, then run the update again")
    after = _generated_snapshot(repo, ("cluster", "rendered"))
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    written |= changed
    return len(changed)


RELEASE_HEADER = "# Written by /platform:update and /cluster:promote: the platform release this cluster's tree is rendered with.\n"


def _lists_clusters(repo: Path) -> bool:
    """Whether cluster.yaml lists `clusters` (spec 201), so that a bootstrap names the cluster."""
    try:
        doc = yaml.safe_load((repo / "cluster.yaml").read_text())
    except (OSError, yaml.YAMLError):
        return False
    return isinstance(doc, dict) and bool(doc.get("clusters"))


def later_clusters(req: dict) -> list[str]:
    """Spec 201: the clusters after the first one in a cluster repo that lists at least two and moves to another release."""
    repo: Path = req["repo"]
    if req["shape"] != "cluster-gitops" or not (repo / "cluster.yaml").is_file():
        return []
    try:
        doc = yaml.safe_load((repo / "cluster.yaml").read_text())
    except yaml.YAMLError:
        return []
    listed = doc.get("clusters") if isinstance(doc, dict) else None
    if not isinstance(listed, list) or len(listed) < 2 or not all(isinstance(c, str) for c in listed):
        return []
    return listed[1:]


def keep_later_clusters(repo: Path, old: str, later: list[str]) -> list[str]:
    """Design 6 steps 1 and 2: pin each later cluster without `release.yaml` to `old` and keep the renderer of `old`. Returns the frozen."""
    frozen: list[str] = []
    for c in later:
        f = repo / "clusters" / c / "release.yaml"
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f"{RELEASE_HEADER}platform: {old}\n")
            frozen.append(c)
    kept = repo / ".platform" / "releases" / old
    named = [c for c in later if _pinned(repo, c) == old]
    if named and not kept.is_dir():
        kept.mkdir(parents=True)
        for n in ("render.py", "system_render.py"):
            shutil.copy2(repo / "scripts" / n, kept / n)
    return frozen


def _pinned(repo: Path, cluster: str) -> str | None:
    f = repo / "clusters" / cluster / "release.yaml"
    try:
        doc = yaml.safe_load(f.read_text()) if f.is_file() else None
    except yaml.YAMLError:
        return None
    return str(doc["platform"]) if isinstance(doc, dict) and doc.get("platform") else None


def release_unused_clusters(repo: Path, old: str, later: list[str], frozen: list[str], written: set[str]) -> list[str]:
    """Design 6 after the re-render: a frozen cluster whose tree the new renderer leaves unchanged is released again; the kept renderer
    goes when no cluster names `old`. Returns the clusters still kept at `old`."""
    trees = {c: f"rendered/{c}" for c in frozen}
    snap = {c: _generated_snapshot(repo, (t,)) for c, t in trees.items()}
    releases = {c: repo / "clusters" / c / "release.yaml" for c in frozen}
    texts = {c: f.read_text() for c, f in releases.items()}
    for f in releases.values():
        f.unlink()
    core.drop_render_cache(repo)
    res = run(script_cmd("scripts/render.py"), cwd=repo, check=False, env=core.RENDER_ENV)
    if res.returncode != 0:
        lines = [ln for ln in (res.stderr or res.stdout or "").splitlines() if ln.strip()]
        raise PlatformError("the updated cluster render fails: " + (lines[-1] if lines else f"exit {res.returncode}"),
                            hint="fix cluster.yaml, then run the update again")
    still: list[str] = []
    for c in frozen:
        if _generated_snapshot(repo, (trees[c],)) == snap[c]:
            written.add(f"clusters/{c}/release.yaml")
            continue
        shutil.rmtree(repo / trees[c], ignore_errors=True)
        for path, data in snap[c].items():
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_bytes(data)
        releases[c].write_text(texts[c])
        still.append(c)
    kept = repo / ".platform" / "releases" / old
    if kept.is_dir() and not any(_pinned(repo, c) == old for c in later):
        shutil.rmtree(kept)
        if not any(kept.parent.iterdir()):
            kept.parent.rmdir()
            if not any(kept.parent.parent.iterdir()):
                kept.parent.parent.rmdir()
    written.update(f"clusters/{c}/release.yaml" for c in still)
    if still:
        written.add(f".platform/releases/{old}")
        written.update(f".platform/releases/{old}/{n}" for n in ("render.py", "system_render.py"))
    return still


def _generated_snapshot(repo: Path, tops: tuple[str, ...] = ("applications", "operators")) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    for top in tops:
        for p in sorted((repo / top).rglob("*")) if (repo / top).is_dir() else []:
            if p.is_file():
                out[p.relative_to(repo).as_posix()] = p.read_bytes()
    return out


def _url_row(rows: list[dict], system: str, r: str, env: str, b: dict, a: dict) -> None:
    """Append the `url` row of a cache whose rendered url template changed with the re-render (spec 127)."""
    if not b.get("url") or not a.get("url") or b["url"] == a["url"]:
        return
    old, new = (u.replace("{{ .password }}", "<password>") for u in (b["url"], a["url"]))
    rows.append({"env": env, "resource": r, "kind": "url", "from": old, "to": new, "moves": False,
                 "text": f"{env:<8} {r}: url {new} (was {old}); the Secret {system}-{r}-app was written once and keeps its url, "
                         "which authenticates as the same user default: running pods need nothing, new Secrets get the new form"})


_CRED_KINDS = {"cache": ("statefulset.yaml", "the password is", "an ExternalSecret with a Password generator", "passwords",
                         "; a server whose password differs from its Secret restarts once"),
               "broker": ("server.yaml", "the user passwords are", "ExternalSecrets with a Password generator", "passwords",
                          "; a server that refuses a password of its Secrets restarts once"),
               "bucket": ("seaweed.yaml", "the keys are", "an ExternalSecret with two Password generators", "keys", ""),
               "component": (None, "generated secrets are", "ExternalSecrets with a Password generator", "values", "")}


def _writers(repo: Path) -> dict[tuple[str, str, str, str], str]:
    """{(type, system, name, env): "generator" | "job"} of every owner directory that has a credential writer (spec 128)."""
    out: dict[tuple[str, str, str, str], str] = {}
    for app_dir in sorted(p.parent for p in (repo / "applications").glob("*/system.yaml")):
        for sub, depth in (("addons", True), ("overlays", False)):
            for d in sorted((app_dir / sub).glob("*/*")):
                if not d.is_dir():
                    continue
                if (d / "password-generator.yaml").is_file() or (d / "access-key-generator.yaml").is_file():
                    form = "generator"
                elif (d / "credentials-job.yaml").is_file():
                    form = "job"
                else:
                    continue
                typ = "component"
                if depth:
                    typ = next((t for t, v in _CRED_KINDS.items() if v[0] and (d / v[0]).is_file()), "")
                    if not typ:
                        continue
                out[(typ, app_dir.name, d.name, d.parent.name)] = form
    return out


def _credential_rows(rows: list[dict], before: dict, after: dict) -> None:
    """One `credentials` row per resource type whose owners moved from generators to a credentials Job (spec 128, AC-128.9)."""
    order = {e: i for i, e in enumerate(core_envs())}
    for typ, (_, what, old, kept, extra) in _CRED_KINDS.items():
        moved = [k for k, form in after.items() if k[0] == typ and form == "job" and before.get(k) == "generator"]
        if not moved:
            continue
        envs = ",".join(sorted({k[3] for k in moved}, key=lambda e: order.get(e, 9)))
        names = ", ".join(sorted({k[2] for k in moved}))
        rows.append({"env": envs, "resource": typ, "kind": "credentials", "from": "ExternalSecret + Password generator",
                     "to": "credentials Job (create if absent)", "moves": False,
                     "text": f"{envs:<8} {typ} {names}: {what} written once by a credentials Job (create if absent) instead of {old}; "
                             f"existing Secrets keep their {kept}, nothing to do{extra} (#316)"})


def render_and_compare(req: dict, repo: Path, written: set[str] | None = None) -> dict | None:
    """Re-render with the repo's new renderer (held pins follow from it) and list what moves, per environment; None when nothing does.
    `written` (optional) receives every path under applications/ and operators/ the render created or changed: generated output."""
    import upgrade
    mod = upgrade.load_renderer(repo)
    before = _instances(mod, repo)
    writers_before = _writers(repo)
    ops_before = _operator_revisions(repo)
    snap = _generated_snapshot(repo) if written is not None else {}
    gitops.render(repo)
    if written is not None:
        now = _generated_snapshot(repo)
        written |= {k for k, v in now.items() if snap.get(k) != v}
    after = _instances(mod, repo)
    ops_after = _operator_revisions(repo)
    order = {e: i for i, e in enumerate(core_envs())}
    rows: list[dict] = []
    moved_now = {k[:2] for k in after if k in before and before[k]["pin"] and after[k]["pin"] and before[k]["pin"] != after[k]["pin"]}
    for key in sorted(after, key=lambda k: (k[0], k[1], order.get(k[2], 9))):
        system, r, env = key
        a, b = after[key], before.get(key)
        if b is None:
            continue
        if b["pin"] is None or a["pin"] is None:
            _url_row(rows, system, r, env, b, a)
            continue
        label = f"{r} {a['major']}" if a["type"] != "bucket" else r
        if a["pin"] != b["pin"]:
            rows.append({"env": env, "resource": r, "kind": "pin", "from": b["pin"], "to": a["pin"], "moves": True,
                         "text": f"{env:<8} {label}: {b['pin']} → {a['pin']} (moves now)"})
        elif env != "dev" and (system, r) in moved_now and a["table"] and a["table"] != a["pin"]:
            until = (f"/resource:upgrade {r} --to {a['major']} --env {env}" if a["type"] != "bucket"
                     else "dev is verified and /platform:update runs again")
            rows.append({"env": env, "resource": r, "kind": "pin", "from": a["pin"], "to": a["table"], "moves": False,
                         "text": f"{env:<8} {label}: keeps {a['pin']} until {until}"})
        _url_row(rows, system, r, env, b, a)
    envs = [e for e in core_envs() if any(k[2] == e for k in after)] or core_envs()
    for name in sorted(ops_after):
        if name in ops_before and ops_before[name] != ops_after[name]:
            rows.append({"env": "cluster", "resource": name, "kind": "operator", "from": ops_before[name], "to": ops_after[name], "moves": True,
                         "text": f"{'cluster':<8} operator {name} {ops_before[name]} → {ops_after[name]} "
                                 f"(operators/apps; shared by {', '.join(envs)}: moves with {envs[0]}'s step)"})
    _credential_rows(rows, writers_before, _writers(repo))
    if not rows:
        return None
    return {"from": req["old"] or "none", "to": req["new"], "rows": rows, "lines": [x["text"] for x in rows]}


def core_envs() -> list[str]:
    import model
    return list(model.ENVIRONMENTS)


def versions_block(versions: dict) -> str:
    return "\n".join([f"versions in this system (platform {versions['from']} → {versions['to']}):", *[f"  {ln}" for ln in versions["lines"]]])


# ---------------- --verify (spec 121, AC-121.20 .. AC-121.22) ----------------

OPERATOR_WAIT_S = 900.0
OPERATOR_POLL_S = 10.0


def _wait_operators(repo: Path, contexts: dict[str, str]) -> bool:
    """Wait for every operator row to read `ok` (installed = the table's version and its CRDs serve the table's versions)."""
    import doctor
    start = time.monotonic()
    while True:
        rows = [row for row in doctor.check_operators(repo, contexts) if row.get("operator")]
        pending = [row for row in rows if row["operator"]["state"] != "ok"]
        if not pending:
            for row in rows:
                print(f"  ok   {row['name']}: {row['detail']}")
            return True
        elapsed = time.monotonic() - start
        if elapsed >= OPERATOR_WAIT_S:
            for row in pending:
                print(f"  FAIL {row['name']}: {row['detail']} (not ok after {int(OPERATOR_WAIT_S // 60)} minutes)")
                if row.get("fix"):
                    print(f"       fix: {row['fix']}")
            return False
        time.sleep(OPERATOR_POLL_S)


def verify_update(ns: argparse.Namespace) -> int:
    """After the update is merged and synced: operators once per cluster, the moved dev pins, then every environment's smoke tests; on
    success the staging pin moves. (One cluster_server per gitops repo today, so all environments are one group; grouping by server would
    run AC-121.20's order, dev's cluster first, when a later release gives an environment its own cluster.)"""
    import model
    import status
    import upgradeverify as uv
    repo = Path(ns.repo).resolve()
    app_dir = gitops.find_app(repo, ns.app)
    m = model.load_dir(app_dir)
    contexts = status.parse_contexts(ns.context, list(model.ENVIRONMENTS))
    dirs = uv.parse_dirs(ns.component_dir)
    print("verify platform update: operators")
    if not _wait_operators(repo, contexts):
        print("NOT VERIFIED: an operator is not at the table's version; no environment is checked until it is")
        return 1
    moved = []
    for res in m.resources:
        ri = next((x for x in m.resource_instances if x.resource == res.name and x.environment == "dev"), None)
        if res.type not in ("database", "cache", "broker") or ri is None or ri.external:
            continue
        moved.append(res.name)
    results = []
    for name in moved:
        result = uv.verify(repo, ns.app, name, "dev", contexts, dirs)
        for line in result.lines:
            print(line)
        if not result.ok:
            return 1
        results.append(result)
    print("smoke tests of every component instance")
    comps = {c.name: c for c in m.components}
    for inst in m.instances:
        comp = comps.get(inst.component)
        if comp is None or comp.external:
            continue
        passed, text = uv.run_component_smoke(m, comp, inst.environment, dirs)
        print(f"  {'ok  ' if passed else 'FAIL'} smoke {comp.name} ({inst.environment}): {text}")
        if not passed:
            print("NOT VERIFIED: no later step is started")
            return 1
    import upgrade
    rc = 0
    for result in results:
        if result.auto_staging:
            sub = argparse.Namespace(repo_dir=str(repo), app=ns.app, context=ns.context, component_dir=ns.component_dir, pr=False, wait=False)
            try:
                rc = upgrade.main(uv.staging_argv(sub, result.resource, result.major)) or rc
            except PlatformError as e:
                print(f"the staging step was not started: {e}")
                rc = 1
        elif result.next:
            print(f"next: {result.next}")
    return rc


def _list(names: list[str]) -> str:
    return ", ".join(names) or "none"


def plan_migration(req: dict, r: Report) -> None:
    """--dry-run --migrate: the converted system.yaml, the files to delete and the plugin switch; nothing is written."""
    for s in convert_systems(req["repo"]) if req["shape"] == "system" else []:
        r.will_do.append(f"would write {s['dir'].as_posix()}/system.yaml:\n" + "\n".join("    " + ln if ln else ln for ln in s["text"].splitlines()))
        r.will_do.append("would delete " + ", ".join(s["deleted"]))
    mine = _load_json(req["repo"] / settingsmerge.REL) or {}
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "out"
        cmd = [*core.find_copier(), "copy", str(PLATFORM_ROOT / "templates" / req["template"]), str(out), "--data-file",
               str(req["repo"] / ".copier-answers.yml"), "--overwrite", "--defaults", "--trust", "--skip-tasks"]
        for kv in req["data"]:
            cmd += ["--data", kv]
        run(cmd, cwd=Path(td))
        _, report = settingsmerge.merge_settings(mine, _load_json(out / settingsmerge.REL) or {}, None)
    p = report["plugins"]
    r.will_do.append(f"plugins: would add {_list(p['added'])}; would remove {_list(p['removed'])}")


def plan(req: dict) -> Report:
    was = req["old"] or "none — this repo has no .platform-version stamp yet"
    r = Report(title=f"Update {req['repo'].name} ({req['shape']}) from platform {was} → {req['new']}")
    cur = run(["git", "symbolic-ref", "--short", "HEAD"], cwd=req["repo"], check=False).stdout.strip()
    if cur in ("main", "master"):
        r.will_do.append(f"create review branch {branch_name(req['repo'])}")
    r.will_do.append(f"re-apply templates/{req['template']} with the repo's recorded answers" + (f" plus {', '.join(req['data'])}" if req["data"] else ""))
    r.will_do.append("OVERWRITE skeleton files (CI, Dockerfile, CLAUDE.md, …); project-owned files (README, app code, tests, ADRs) are never touched, and new starter files in those paths are not added")
    r.will_do.append("MERGE devbox.json: the template's recipes and packages, plus the ones only this repo has")
    if req["migrate"] and req["unmigrated"]:
        r.will_do.append("DELETE k8s/ (v1 → v2 migration: manifests are generated in the system's system repo; recoverable from git history)")
    if req["shape"] == "cluster-gitops":
        r.will_do.append("re-render rendered/ with the updated scripts/render.py (its output; the template update leaves it alone)")
    if later_clusters(req):
        r.will_do.append(f"keep the later clusters ({', '.join(later_clusters(req))}) at platform {req['old'] or 'unknown'} unless the release leaves their trees unchanged")
    r.will_do.append("restore the stable template source in .copier-answers.yml and stamp .platform-version")
    r.will_do.append("commit once (nothing is pushed)")
    return r


def _load_json(path: Path) -> dict | None:
    try:
        v = json.loads(path.read_text())
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def _current_ci_extra(devbox_before: str | None) -> str:
    try:
        return _cmd(((json.loads(devbox_before or "{}").get("shell") or {}).get("scripts") or {}).get(gates.CI_EXTRA, ""))
    except ValueError:
        return ""


def _ci_extra_line(current: str, names: list[str]) -> str:
    return '"ci-extra": "' + " && ".join(([current] if current else []) + [f"devbox run {g}" for g in names]) + '"'


WHERE_RECIPE = "re-add it under a new recipe name; gates belong in the ci-extra recipe"
WHERE_FILES = {
    ".github/workflows/ci.yml": "gates belong in the ci-extra recipe, extra jobs in a workflow file of your own in .github/workflows/",
    settingsmerge.REL: "only your own permission entries (allow, ask, deny) are kept; other settings are the platform's",
    "CLAUDE.md": "project guidance belongs in docs/project-notes.md (CLAUDE.md loads it; updates never change it)",
}
NOT_CUSTOMISATION = ("devbox.json", settingsmerge.REL, ".copier-answers.yml", ".platform-version", updatesafety.GITIGNORE,
                     updatesafety.DOCKERIGNORE)   # entries kept (#1173, #1188)


def _where_file(path: str) -> str:
    return WHERE_FILES.get(path) or f"it has no repo-owned companion: keep yours with git checkout HEAD~1 -- {path} and propose the change with /issue:report"


def _lost(repo: Path, modified: list[str], replaced: list[tuple[str, str]], dropped_gates: list[str], settings: dict,
          base_root: Path | None, current_extra: str, notes: list[str | None] = (), generated: frozenset[str] | set[str] = frozenset()) -> list[dict]:
    """Everything the repo had added that the update overwrote (spec 086): empty exactly when nothing was lost."""
    lost: list[dict] = [{"kind": "recipe", "file": "devbox.json", "entry": k, "was": v,
                         "where": WHERE_INIT_HOOK if k == INIT_HOOK else WHERE_RECIPE} for k, v in replaced]
    lost += [{"kind": "gate", "file": "devbox.json", "entry": g, "was": None,
              "where": "add it to ci-extra: " + _ci_extra_line(current_extra, [g])} for g in dropped_gates]
    lost += [{"kind": "setting", "file": settingsmerge.REL, "entry": e["key"], "was": e["was"], "where": WHERE_FILES[settingsmerge.REL]}
             for e in settings["replaced"]]
    for note, path in zip(notes, ("devbox.json", settingsmerge.REL)):
        if note:   # invalid JSON: the template's file replaced the repo's, and its entries are gone
            m = re.search(r"re-add.*", note)
            lost.append({"kind": "file", "file": path, "entry": None, "was": None, "where": m.group(0) if m else note})
    for path in modified:
        if path in NOT_CUSTOMISATION or path in generated:   # generated: the update's own re-render wrote it (spec 121)
            continue
        if base_root is not None:
            mine = run(["git", "show", f"HEAD:{path}"], cwd=repo, check=False)
            theirs = base_root / path
            try:
                if mine.returncode == 0 and theirs.is_file() and theirs.read_text() == mine.stdout:
                    continue   # the repo never touched it: a template change
            except (OSError, UnicodeDecodeError):
                pass
        if path.startswith("applications/"):   # generated output: only the pinned engine images moved (AC-115.6, AC-115.17, spec 121)
            was = run(["git", "show", f"HEAD:{path}"], cwd=repo, check=False)
            try:
                pins = _digested_refs(repo)
                now = _without_namespace_label({path: (repo / path).read_bytes()})   # spec 249: the namespace label of the ApplicationSets is new
                if was.returncode == 0 and _normalised({path: was.stdout.encode()}) == _normalised(now, pins):
                    continue
                if was.returncode == 0 and _without_log_tailer(_normalised({path: was.stdout.encode()}, pins), True) == _without_log_tailer(_normalised(now, pins), True):
                    continue   # spec 182: only the log tailer (observability files, its image among the allowed registries) was added
                if path.endswith("/kustomization.yaml") and was.returncode == 0:   # spec 128: it lists the credentials files instead of the generators
                    folder = path.rpartition("/")[0]
                    names = run(["git", "ls-tree", "--name-only", "HEAD", folder + "/"], cwd=repo, check=False).stdout.splitlines()
                    old_dir = {n: run(["git", "show", f"HEAD:{n}"], cwd=repo, check=False).stdout.encode() for n in names}
                    new_dir = {f.relative_to(repo).as_posix(): f.read_bytes() for f in (repo / folder).iterdir() if f.is_file()}
                    old_dir, new_dir = (_without_credential_writers(_normalised(t, pins)) for t in (old_dir, new_dir))
                    if old_dir.get(path) == new_dir.get(path):
                        continue
            except OSError:
                pass
        lost.append({"kind": "file", "file": path, "entry": None, "was": None, "where": _where_file(path)})
    return lost


def execute(req: dict) -> Report:
    repo: Path = req["repo"]
    r = plan(req)
    migrating = req["migrate"] and req["unmigrated"]
    systems: list[dict] = []
    reference: dict[str, bytes] = {}
    tmp = tempfile.TemporaryDirectory()
    if migrating and req["shape"] == "system":   # before anything changes: problems stop here, the 4.7 render is the reference
        systems = convert_systems(repo)
        if systems:
            reference = reference_render(repo, Path(tmp.name))
    later = later_clusters(req) if req["old"] != req["new"] else []
    if later and not req["old"]:
        raise PlatformError("cannot keep the later clusters at their release: this repo has no .platform-version",
                            hint="restore .platform-version from git history (git log -- .platform-version), then run the update again")
    cur = run(["git", "symbolic-ref", "--short", "HEAD"], cwd=repo).stdout.strip()
    branch = branch_name(repo)
    created = cur in ("main", "master")
    rendering = req["shape"] == "system" and not migrating
    rendering_cluster = req["shape"] == "cluster-gitops"
    ignored = _ignored(repo) if migrating or rendering or rendering_cluster else set()
    if created:
        run(["git", "checkout", "-q", "-b", branch], cwd=repo)
        r.did.append(f"created branch {branch}")
    before = (repo / ".copier-answers.yml").read_text()
    devbox_before = (repo / "devbox.json").read_text() if (repo / "devbox.json").is_file() else None
    settings_file = repo / settingsmerge.REL
    settings_before = settings_file.read_text() if settings_file.is_file() else None
    ci_file = repo / ".github" / "workflows" / "ci.yml"
    had_pin_dev = (ci_file.is_file() and "\n  pin-dev:" in ci_file.read_text()) or (repo / ".github/workflows/pin-dev.yml").is_file()
    gitignore_file = repo / updatesafety.GITIGNORE
    dockerignore_file = repo / updatesafety.DOCKERIGNORE
    keep = {"gitignore": gitignore_file.read_text() if gitignore_file.is_file() else None,   # #1173: what the update must not lose
            "dockerignore": dockerignore_file.read_text() if dockerignore_file.is_file() else None,   # #1188
            "ci": ci_file.read_text() if ci_file.is_file() else None, "ignored": updatesafety.ignored_paths(repo)}

    cmd = [*core.find_copier(), "copy", str(PLATFORM_ROOT / "templates" / req["template"]), ".", "--data-file", ".copier-answers.yml",
           "--overwrite", "--defaults", "--trust", "--skip-tasks"]
    for kv in req["data"]:
        cmd += ["--data", kv]
    mig: dict = {"ran": False, "already_migrated": True}
    generated: set[str] = set()
    frozen: list[str] = []
    try:
        if later:
            frozen = keep_later_clusters(repo, req["old"], later)
        run(cmd, cwd=repo)
        kept_paths = tuple(f"clusters/{c}/release.yaml" for c in later) + (".platform/releases/",) if later else ()
        dropped = drop_new_project_owned_files(repo, project_owned_patterns(req["template"]), kept_paths)
        written = {f"{s['dir'].as_posix()}/system.yaml" for s in systems}   # the migration writes these next, not left out (#238)
        dropped = [d for d in dropped if d not in written]
        if dropped:
            r.did.append(f"left out {len(dropped)} new starter file(s) in project-owned paths (app code, tests, docs): {', '.join(dropped[:4])}{' ...' if len(dropped) > 4 else ''}")
        if widen_generated_lines(repo):
            r.did.append("widened the secrets baseline's generated-lines pattern to the log tailer's checksum/tailer (#678)")
        answers = repo / ".copier-answers.yml"
        answers.write_text(re.sub(r"^_src_path:.*$", f"_src_path: gh:ika100/sdlc-foundry/templates/{req['template']}", answers.read_text(), flags=re.M))
        core.write_stamp(repo, req["shape"], req["ref"])
        if re.search(r"^_src_path:.*templates/gitops-app\s*$", before, flags=re.M):
            r.did.append("template path: templates/gitops-app → templates/system (the shape is called system from 6.0)")
        if migrating and (repo / "k8s").is_dir():
            shutil.rmtree(repo / "k8s")
            r.did.append("removed k8s/ (v1 manifests; import them with `cplat component add <component> --from-k8s` if you have not yet)")
        if migrating:
            mig = {"ran": True, "kind": "system" if req["shape"] == "system" else "component", "byte_identical": None, "compared": 0,
                   "system_yaml": None, "deleted": [], "plugins": {"added": [], "removed": []}, "comments_dropped": False}
            if systems:
                apply_systems(repo, systems, reference)
                mig.update(byte_identical=True, compared=len(reference), system_yaml=f"{systems[0]['dir'].as_posix()}/system.yaml",
                           deleted=sorted(p for s in systems for p in s["deleted"]), comments_dropped=any(s["comments"] for s in systems))
                for s in systems:
                    r.did.append(f"wrote {s['dir'].as_posix()}/system.yaml" + (" (the comments of app.yaml and services.yaml were not carried over)" if s["comments"] else ""))
                r.did.append("deleted " + ", ".join(mig["deleted"]))
                r.did.append(f"the 5.0 render is byte-identical to 4.7 ({mig['compared']} files compared)")
        elif req["migrate"]:
            r.did.append("already migrated to 5.0: nothing of the migration ran")
        if rendering:
            versions = render_and_compare(req, repo, generated)
            if versions:
                r.data["versions"] = versions
                r.did.append(f"re-rendered with the new renderer; {len(versions['lines'])} version change(s) listed below")
        if rendering_cluster:
            had_cluster_tree = (repo / "cluster").is_dir()
            n = rerender_cluster(repo, generated)
            r.did.append(f"re-rendered rendered/ with the updated scripts/render.py ({n} file(s) changed)")
            if had_cluster_tree:
                which = " <cluster>" if _lists_clusters(repo) else ""
                r.did.append("moved the generated tree cluster/ to rendered/; after the merge run KUBE_CONTEXT=<ctx> REPO_TOKEN=<token> "
                             f"devbox run bootstrap{which} once for each cluster (docs/CLUSTERS.md)")
            if later:
                still = release_unused_clusters(repo, req["old"], later, frozen, generated) if frozen else []
                kept_rel = [c for c in later if c not in frozen and _pinned(repo, c) == req["old"]]
                for c in [*still, *kept_rel]:
                    r.did.append(f"kept cluster {c} at platform {req['old']}; promote it with /cluster:promote {c}")
    except BaseException:
        if migrating or rendering or rendering_cluster:
            rollback(repo, cur, branch, created, ignored)
        tmp.cleanup()
        raise
    if req["migrate"]:
        r.data["migration"] = mig
    try:
        return _finish(req, r, before, devbox_before, settings_before, had_pin_dev, cur, branch, Path(tmp.name), generated, keep)
    finally:
        tmp.cleanup()


def _finish(req: dict, r: Report, before: str, devbox_before: str | None, settings_before: str | None, had_pin_dev: bool,
            cur: str, branch: str, tmp: Path, generated: set[str] = frozenset(), keep: dict | None = None) -> Report:
    repo: Path = req["repo"]
    answers = repo / ".copier-answers.yml"
    base_root: Path | None = None
    if run(["git", "status", "--porcelain"], cwd=repo).stdout.strip():   # a no-op update renders no baseline
        base_root = render_baseline(req["template"], req["old"], before, tmp)
    base_devbox = _load_json(base_root / "devbox.json") if base_root else None
    base_settings = _load_json(base_root / settingsmerge.REL) if base_root else None
    kept, replaced, devbox_note, moved, dropped_gates = merge_devbox_file(repo, devbox_before, base_devbox)
    settings, settings_note = settingsmerge.merge_settings_file(repo, settings_before, base_settings)
    keep = keep or {}
    kept_ignores = updatesafety.merge_gitignore_file(repo, keep.get("gitignore"))
    base_dockerignore = base_root / updatesafety.DOCKERIGNORE if base_root else None
    kept_docker = updatesafety.merge_gitignore_file(
        repo, keep.get("dockerignore"), updatesafety.DOCKERIGNORE,
        base_dockerignore.read_text() if base_dockerignore and base_dockerignore.is_file() else None)
    ci_after = (repo / updatesafety.CI).read_text() if (repo / updatesafety.CI).is_file() else None
    runners = updatesafety.dropped_runs_on(keep.get("ci"), ci_after)

    if req["shape"] == "web-nextjs":
        added, lock_next = ensure_playwright(repo, req["template"])
        if added:
            r.did.append("added @playwright/test to package.json (spec 091: browser smoke tests)")
        if lock_next:
            r.next_steps.append(lock_next)

    new_keys = sorted(set(re.findall(r"^([a-z_]+):", answers.read_text(), re.M)) - set(re.findall(r"^([a-z_]+):", before, re.M)))
    changed = [ln[3:] for ln in run(["git", "status", "--porcelain"], cwd=repo).stdout.splitlines()]
    modified = [ln[3:] for ln in run(["git", "status", "--porcelain"], cwd=repo).stdout.splitlines() if ln[:2].strip() == "M"
                and not (ln[3:] == "devbox.json" and not replaced and not devbox_note)]   # merged, nothing lost (spec 060)
    if r.data.get("migration", {}).get("ran"):
        r.data["migration"]["plugins"] = settings["plugins"]
        r.did.append(f"plugins added: {_list(settings['plugins']['added'])}; removed: {_list(settings['plugins']['removed'])}")
    if kept:
        r.did.append("kept in devbox.json: " + "; ".join(kept))
    if moved:
        r.did.append("moved to ci-extra: " + ", ".join(moved))
    if settings["kept"]:
        r.did.append("kept in .claude/settings.json: " + "; ".join(f"{k['list']} {k['entry']}" for k in settings["kept"]))
    if kept_ignores:
        r.did.append("kept in .gitignore: " + ", ".join(kept_ignores))
    if kept_docker:
        r.did.append("kept in .dockerignore: " + ", ".join(kept_docker))
    if settings["removed_by_platform"]:
        r.did.append("removed by the platform from .claude/settings.json: " + "; ".join(f"{k['list']} {k['entry']}" for k in settings["removed_by_platform"]))
    if not changed:
        if cur in ("main", "master"):  # do not leave an empty review branch behind
            run(["git", "checkout", "-q", cur], cwd=repo)
            run(["git", "branch", "-D", branch], cwd=repo)
        r.did.append(f"already up to date with platform {req['new']} — nothing changed")
        return r
    current_extra = _current_ci_extra(devbox_before)
    lost = _lost(repo, modified, replaced, dropped_gates, settings, base_root, current_extra, [devbox_note, settings_note], generated)
    if runners:   # #1173: the "replaced ci.yml" note names the dropped runs-on and how to keep it
        note = updatesafety.runs_on_note(runners, ci_after)
        entry = next((e for e in lost if e["file"] == updatesafety.CI and e["entry"] is None), None)
        if entry:
            entry["where"] = f"{note}; {entry['where']}"
        else:
            lost.append({"kind": "file", "file": updatesafety.CI, "entry": "runs-on", "was": None, "where": note})
    lock_step = refresh_devbox_lock(repo, changed)
    if lock_step:
        r.next_steps.append(lock_step)
    elif "devbox.json" in changed and (repo / "devbox.lock").is_file():
        r.did.append("refreshed devbox.lock for the merged devbox.json")
    run(["git", "add", "-A"], cwd=repo)
    left_out = updatesafety.unstage_ignored(repo, keep.get("ignored") or set())   # #1173: never publish what was ignored
    if left_out:
        r.next_steps.append(updatesafety.left_out_note(left_out))
    run(["git", *core.git_identity(repo), "commit", "-q", "-m", f"chore: update skeleton from platform {req['new']}"], cwd=repo)
    r.did.append(f"re-applied the template; {len(changed)} file(s) changed, committed on {branch if cur in ('main','master') else cur}")
    notes = core.changelog_between(req["old"], req["new"])
    r.data |= {"changed": changed, "modified": modified, "new_answers": new_keys, "changelog": notes,
              "baseline": req["old"] if base_root else None,
              "devbox": {"kept": kept, "replaced": [{"entry": k, "was": v} for k, v in replaced],
                         "moved_to_ci_extra": moved, "dropped_gates": dropped_gates},
              "settings": settings, "lost": lost,
              "gitignore": {"kept": kept_ignores, "left_out": left_out}, "dockerignore": {"kept": kept_docker}, "dropped_runs_on": runners}
    if dropped_gates:
        r.next_steps.append(f"dropped from ci (ci-extra exists and was left unchanged): {', '.join(dropped_gates)}; add them with "
                            + _ci_extra_line(current_extra, dropped_gates))
    if settings_note:
        r.next_steps.append(settings_note)
    if replaced:
        r.next_steps.append("replaced in devbox.json (the template's version wins): " +
                            "; ".join(f"{k} (was {v!r})" for k, v in replaced) + " — re-add yours under a new recipe name if you need it"
                            + ("; " + WHERE_INIT_HOOK if any(k == INIT_HOOK for k, _ in replaced) else ""))
    if devbox_note:
        r.next_steps.append(devbox_note)
    if not had_pin_dev:
        r.next_steps += pin_dev_steps(repo, req["shape"])
    if (repo / "README.md").is_file() and _readme_changed(req["template"], req["old"]):
        r.next_steps.append(f"README.md kept (project-owned, spec 060); the template's current version: "
                            f"git -C {PLATFORM_ROOT} show HEAD:templates/{req['template']}/README.md.jinja")
    for e in lost:
        r.next_steps.append(f"replaced {e['file']}{' ' + e['entry'] if e['entry'] else ''}: the template's version wins; {e['where']}")
    if new_keys:
        r.next_steps.append("new template answers took their defaults: " + ", ".join(new_keys))
    if notes:
        r.next_steps.append("platform changes since your version are in docs/CHANGELOG.md of sdlc-foundry (see changelog in --json output)")
    poms = [repo / "pyproject.toml", *repo.glob("*/pyproject.toml")]
    if (repo / "pyproject.toml").is_file() and not any("bandit" in q.read_text() for q in poms if q.is_file()):
        r.next_steps.append("bandit is not in your dev dependencies (pyproject.toml is repo-owned, #1327): uv add --dev bandit")
    r.next_steps.append("run the repo's checks: devbox run quality && devbox run test-fast, then push the branch and open a PR")
    r.undo.append(updatesafety.safe_undo(repo, cur, branch, cur in ("main", "master")))   # keeps untracked files (#1173)
    return r


def main(argv: list[str]) -> int:
    ns = build_parser().parse_args(argv)
    if ns.verify:
        return verify_update(ns)
    req = resolve(argv)
    if req.get("migrate6"):
        import migrate6
        return migrate6.main(argv)
    if req["dry_run"]:
        r = plan(req)
        if req["migrate"] and req["unmigrated"]:
            plan_migration(req, r)
        r.emit(True, req["json"])
        return 0
    report = execute(req)
    report.emit(False, req["json"])
    if report.data.get("versions") and not req["json"]:
        print("\n" + versions_block(report.data["versions"]))
    if req["shape"] == "cluster-gitops":
        add_cluster_topic(req["repo"])
    return 0


def add_cluster_topic(repo: Path) -> None:
    """Spec 247 (A1): cluster repos are found by the GitHub topic `cluster-gitops`; a cluster repo made earlier gets it with its next update.
    A failure (no gh, no access) is a warning that names the command, never an error."""
    found = core.origin_remote(repo)
    if not found:
        return
    cmd = ["gh", "repo", "edit", found[1], "--add-topic", "cluster-gitops"]
    if core.has_gh() and run(cmd, check=False).returncode == 0:
        return
    print(f"warning: could not add the topic cluster-gitops to {found[1]}, so the system commands cannot find it: run {' '.join(cmd)}", file=sys.stderr)
