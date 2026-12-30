"""`new-service`: create a repo of any registered shape from its Copier template (and, optionally, on GitHub)."""
from __future__ import annotations

import argparse
import contextlib
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

import yaml

import compose
import core
import ghaccess
import model
import systemrepo
from core import PLATFORM_ROOT, PlatformError, Report, run

NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
PYTHON_SHAPES = {"service-python", "library-python"}
# 4.x flags that 5.0 replaced: flag -> what to use now
REPLACED = {
    "web": "`--type website --lang typescript`",
    "library": "`--type library --lang python`",
    "gitops": "`cplat system new <manifest>` (/system:new)",
}
# the pair a lone --type or --lang completes to
TYPE_DEFAULT_LANG = {"service": "python", "website": "typescript", "library": "python"}
LANG_DEFAULT_TYPE = {"python": "service", "java": "service", "go": "service", "typescript": "website", "csharp": "service"}
# #1245: every step that talks to GitHub is bounded and says what it waits on; a hang ends with its cause and a resume path
REPO_CREATE_TIMEOUT = 120   # seconds one `gh repo create` may take (two attempts)
GH_STEP_TIMEOUT = 60        # seconds one other gh call may take (repo view, topic, protection, settings; two attempts)
PUSHABLE_TIMEOUT = 30       # seconds one `git ls-remote origin` may take
PUSHABLE_WAIT = 120         # seconds in all the new repo may take to answer git
PUSH_TIMEOUT = 300          # seconds one `git push` may take
PUSH_ATTEMPTS = 3
# git and its credential helpers fail at once instead of waiting for an answer nobody gives (a terminal or GCM prompt)
NO_PROMPT = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
NO_CREDENTIALS = re.compile(r"terminal prompts disabled|could not read (?:username|password)|authentication failed"
                            r"|permission denied \(publickey\)|invalid username or password|host key verification failed", re.IGNORECASE)


def valid_pairs() -> list[tuple[str, str]]:
    """The (type, lang) pairs `component new` accepts: the registry's, never service/unknown."""
    order = [("service", "python"), ("service", "java"), ("service", "go"), ("service", "typescript"), ("service", "csharp"),
             ("website", "typescript"), ("library", "python"), ("library", "typescript"), ("library", "csharp"), ("library", "java")]
    pairs = [p for p in model.TYPE_LANGS if p != ("service", "unknown")]
    return sorted(pairs, key=lambda p: order.index(p) if p in order else len(order))


def pairs_text() -> str:
    return ", ".join(f"{t}/{lang}" for t, lang in valid_pairs())


def shape_of_pair(type_: str | None, lang: str | None) -> str:
    """The shape id of a type/lang pair (a missing half is completed); PlatformError listing the valid pairs otherwise."""
    if not type_ and not lang:
        type_, lang = "service", "python"
    elif not lang:
        lang = TYPE_DEFAULT_LANG.get(type_ or "", "python")
    elif not type_:
        type_ = LANG_DEFAULT_TYPE.get(lang, "service")
    shape = model.shape_for(type_, lang) if (type_, lang) in valid_pairs() else None
    if shape is None:
        raise PlatformError(f"{type_}/{lang} is not a valid component type (valid: {pairs_text()})")
    return shape


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cplat component new", description=__doc__)
    p.add_argument("words", nargs="*", help="<name> [description words...]")
    p.add_argument("--type", dest="type_", help="service, website or library (default service)")
    p.add_argument("--lang", help="python, java, go, typescript or csharp (default python)")
    p.add_argument("--shape", help=argparse.SUPPRESS)  # internal: a shape id (system new, tests)
    for flag in REPLACED:
        p.add_argument(f"--{flag}", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--python", help="Python version (Python shapes only)")
    p.add_argument("--org", help="GitHub org/user (default: the owner of --system, else your gh login)")
    p.add_argument("--ref", default="main", help="platform git ref recorded for the plugin marketplace (default main)")
    p.add_argument("--system", dest="app", metavar="OWNER/REPO", help="required: the system repo <owner>/<repo> the component belongs to (written to .platform-app.yml, listed by pull request)")
    p.add_argument("--in-system-new", action="store_true", help=argparse.SUPPRESS)   # spec 248: `system new` checks and lists once for all
    p.add_argument("--app", dest="old_app", help=argparse.SUPPRESS)
    p.add_argument("--description", help="legacy alias; appended to the description words")
    p.add_argument("--dir", default=".", help="parent directory for the new repo (default: current directory)")
    p.add_argument("--no-github", action="store_true", help="local repo only; do not create a GitHub repo")
    p.add_argument("--public", action="store_true", help="create the GitHub repo as public (default: private); same as --visibility public")
    p.add_argument("--visibility", choices=["private", "public"], help="visibility of the GitHub repo (default: private)")
    p.add_argument("--data", action="append", default=[], metavar="KEY=VALUE", help="template option, e.g. needs_database=true (repeatable; see the template's copier.yml)")
    p.add_argument("--skip-tasks", action="store_true", help="skip the template's bootstrap tasks (tests/CI)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--publish-only", action="store_true", help=argparse.SUPPRESS)   # spec 148 (#540): system new --resume
    return p


def template_options(template_dir: Path) -> list[str]:
    """Names of the template's questions (keys of copier.yml that are not `_settings`)."""
    try:
        cfg = yaml.safe_load((template_dir / "copier.yml").read_text()) or {}
    except (OSError, yaml.YAMLError):
        return []
    return sorted(k for k in cfg if not str(k).startswith("_"))


def require_system(shape: str, app: str | None) -> None:
    """A component belongs to a system (spec 248); the system repo and the cluster repo belong to none."""
    if shape in ("system", "cluster-gitops"):
        return
    if not app:
        raise PlatformError("a component belongs to a system: pass --system <owner>/<repo> for an existing system, or create one with /system:new <manifest>")
    if "/" not in app:
        raise PlatformError("--system takes the system repo <owner>/<repo>, not a system name")


def resolve(argv: list[str]) -> dict:
    """Parse and validate the request; no side effects. Raises PlatformError with a hint on bad input."""
    ns = build_parser().parse_intermixed_args(argv)
    for flag, use in REPLACED.items():
        if getattr(ns, flag):
            raise PlatformError(f"`--{flag}` is {use} in 5.0")
    if ns.old_app:
        raise PlatformError("`--app` is `--system` in 5.0")
    # the repo topic `gitops-app` marks system repos and keeps its name; only the shape id became `system`
    shapes = {s["id"]: s for s in core.registry.load()}
    if ns.type_ and (ns.type_ in shapes or core.registry.canonical(ns.type_) != ns.type_):
        t, lang = model.type_lang(ns.type_)
        if lang == "unknown":   # `system`, `cluster-gitops` and a former id (formerly gitops-app) have no type: not a shape to create here
            raise PlatformError(f"unknown shape '{ns.type_}'", hint="valid shapes: " + ", ".join(sorted(shapes)))
        raise PlatformError(f"`--type {ns.type_}` is `--type {t} --lang {lang}` in 5.0")
    shape = ns.shape or shape_of_pair(ns.type_, ns.lang)
    if shape not in shapes:
        raise PlatformError(f"unknown shape '{shape}'", hint="valid shapes: " + ", ".join(sorted(shapes)))
    entry = shapes[shape]
    if not ns.dry_run:   # a dry run plans what it can; `main` refuses a missing --system before it prints the plan
        require_system(shape, ns.app)
    if entry["status"] == "planned":
        raise PlatformError(f"shape '{shape}' is registered but not available yet (status: planned)")
    template_dir = PLATFORM_ROOT / "templates" / entry["template"]
    if not template_dir.is_dir():
        raise PlatformError(f"templates/{entry['template']} does not exist in this platform checkout")

    if not ns.words:
        raise PlatformError("a project name is required", hint="usage: component new <name> <one-line description> [--type <type>] [--lang <lang>]")
    name, desc_words = ns.words[0], ns.words[1:]
    if ns.description:
        desc_words.append(ns.description)
    if not NAME_RE.match(name):
        raise PlatformError(f"invalid project name '{name}'", hint="kebab-case, 2-40 chars, must start with a letter: ^[a-z][a-z0-9-]{1,39}$")
    description = " ".join(desc_words).strip()
    if not description:
        raise PlatformError("a one-line description is required", hint="usage: component new <name> <one-line description> ...")

    python = entry["default_stack"].get("language") == "python" or shape in PYTHON_SHAPES
    org = ns.org
    if not org and ns.app and "/" in ns.app:    # #497: a component of a system lives where the system's gitops repo lives
        org = ns.app.split("/", 1)[0]
    if not org and not ns.no_github:
        org = core.gh_login()
    org = org or "ika100"

    target = Path(ns.dir).resolve() / name
    if ns.publish_only:
        if not target.is_dir() or run(["git", "rev-parse", "--verify", "-q", "HEAD"], cwd=target, check=False).returncode != 0:
            raise PlatformError(f"{target} has no bootstrap commit to publish", hint="remove the directory and create the repo again")
    elif target.exists() and any(p.name != ".claude" for p in target.iterdir()):
        raise PlatformError(f"{target} already exists and is not empty", hint="choose another name or remove the directory")

    visibility = "public" if ns.public else (ns.visibility or "private")
    if ns.public and ns.visibility == "private":
        raise PlatformError("--public conflicts with --visibility private")
    if visibility == "public" and ns.no_github:
        raise PlatformError("--public needs a GitHub repository", hint="drop --no-github")

    data = {"project_name": name, "description": description, "github_org": org, "platform_marketplace_ref": ns.ref}
    options = template_options(template_dir)
    for kv in ns.data:
        key, sep, value = kv.partition("=")
        if not key or not sep:
            raise PlatformError(f"--data expects KEY=VALUE, got '{kv}'")
        if options and key not in options:
            raise PlatformError(f"template {entry['template']} has no option '{key}'", hint="options: " + ", ".join(options))
        data[key] = value
    if "github_host" in options and "github_host" not in data:   # #1360: the registry and URLs of the host the repo goes to
        data["github_host"] = core.gh_host()
    if python:
        data["module_name"] = name.replace("-", "_")
        data["python_version"] = ns.python or "3.12"
    github = not ns.no_github and core.has_gh()
    return {
        "shape": shape, "entry": entry, "template": entry["template"], "name": name, "description": description,
        "org": org, "target": target, "data": data, "app": ns.app if shape != "system" else None,
        "in_system_new": ns.in_system_new, "check_system": bool(ns.app and shape != "system" and github and not ns.in_system_new),
        "github": github,
        "want_github": not ns.no_github, "visibility": visibility, "set_keys": [kv.partition("=")[0] for kv in ns.data], "skip_tasks": ns.skip_tasks, "dry_run": ns.dry_run, "json": ns.json, "ref": ns.ref,
        "publish_only": ns.publish_only,
    }


def plugin_status(req: dict) -> tuple[list[str], list[str] | None]:
    """#1339: the plugins a repo of this shape needs and those not installed (None: no install record to read)."""
    import plugincheck
    keys = plugincheck.shape_plugins(req["shape"])
    return keys, plugincheck.missing(req["target"], keys)


def plugins_line(keys: list[str], gone: list[str] | None, target: Path | None = None) -> str:
    import plugincheck
    names = ", ".join(k.split("@")[0] + (" (NOT INSTALLED)" if gone and k in gone else "") for k in keys)
    if gone is None:
        return f"plugins this shape needs: {names} (no install record found: not checked)"
    if gone:
        note = plugincheck.elsewhere_note(target, gone) if target else ""
        return f"plugins this shape needs: {names}{'; ' + note if note else ''}; install the missing ones: {plugincheck.install_hint(gone)}"
    return f"plugins this shape needs: {names} (all installed)"


def topic_of(req: dict) -> str | None:
    """The GitHub topic a new repo gets: `deployable-service` (so a system can add it) or `cluster-gitops` (so /system:new finds it, spec 247)."""
    if req["entry"]["deployable"]:
        return "deployable-service"
    return "cluster-gitops" if req["shape"] == "cluster-gitops" else None


def plan(req: dict) -> Report:
    r = Report(title=f"New {req['shape']} repo: {req['name']}")
    keys, gone = plugin_status(req)
    if req["check_system"]:
        r.will_do.append(f"check system repo {req['app']} (one system, you can open a PR)")
    req["_plugins_line"] = ("WARNING: " if gone else "check ") + plugins_line(keys, gone, req["target"])
    r.will_do.append(req["_plugins_line"])
    req["_missing_plugins"] = gone or []
    r.will_do.append(f"render templates/{req['template']} into {req['target']} (answers: " +
                     ", ".join(f"{k}={v}" for k, v in req["data"].items() if k in ("github_org", "module_name", "python_version", *req["set_keys"])) + ")")
    r.will_do.append("run the template's bootstrap tasks (git init, devbox install, lockfiles) and create the first commit")
    if req["app"]:
        r.will_do.append(f"write .platform-app.yml linking the repo to {req['app']}")
    r.will_do.append("stamp .platform-version and record the stable template source in .copier-answers.yml")
    if req["want_github"]:
        if req["github"]:
            r.will_do.append(f"[outward] create {req['visibility'].upper()} GitHub repo {req['org']}/{req['name']} and push")
            if topic_of(req) == "deployable-service":
                r.will_do.append("[outward] add topic deployable-service (so it can be added to a system)")
            elif topic_of(req):
                r.will_do.append(f"[outward] add topic {topic_of(req)} (so /system:new finds the cluster repo)")
            if req["check_system"]:
                r.will_do.append(f"[outward] open a pull request in {req['app']} listing {req['name']}")
            if req["shape"] == "system":
                r.will_do.append("[outward] let pin PRs merge themselves: auto-merge on, Actions may open PRs (spec 062)")
            r.will_do.append("[outward] protect main: require the CI checks " + ", ".join(req["entry"].get("ci_checks") or []) + " (no review requirement)")
        else:
            r.will_do.append("gh is not available: skip GitHub steps and print the commands instead")
    return r


def _next_steps(req: dict) -> list[str]:
    import plugincheck
    n, shape = req["name"], req["shape"]
    desc = (req.get("description") or "<your first feature>").replace('"', "'")
    first = [f"install the plugins this shape needs: {plugincheck.install_hint(gone)}"] if (gone := req.get("_missing_plugins")) else []
    first.append(f"open Claude Code in {req.get('target', n)} (a new session: its .claude/settings.json loads this shape's agents) "
                 "and continue there, not in this session")   # #1340
    if shape == "system":
        return [*first, f"cd {n} && devbox shell", "devbox run quality", "/component:add <component>  (after the components exist)",
                '/component:spec "<feature>" in the component repo for a feature of one component; /system:spec "<feature>" here for one '
                'that spans repos or needs a resource (then /system:plan <NNN> and /system:ship <NNN>)   # spec first (spec 140)',
                "devbox run cluster-up   # local k3d + ArgoCD (needs Docker); start it in the background, wait for it before anything needs the cluster"]
    return [*first, f"cd {n} && devbox shell", "devbox run quality && devbox run test",
            f'/component:spec "{desc}"   # spec first: docs/specs/<NNN>-<slug>/spec.md, it asks you its open questions; approve it',
            "/component:plan <NNN>   # the architect plans the approved spec (design.md, plan.md); review it",
            "/component:build <NNN> # failing acceptance tests first, then the code, verified against the spec; the bootstrap CI runs in parallel, do not wait for it"]


def protection_cmd(slug: str, checks: list[str]) -> list[str]:
    """Spec 054: main requires the shape's CI checks; no review requirement (solo founders cannot approve their own PRs)."""
    cmd = ["gh", "api", "-X", "PUT", f"repos/{slug}/branches/main/protection", "-F", "required_status_checks[strict]=false"]
    cmd += [f for c in checks for f in ("-f", f"required_status_checks[contexts][]={c}")]
    return cmd + ["-F", "enforce_admins=false", "-F", "required_pull_request_reviews=null", "-F", "restrictions=null"]


def pin_settings_cmds(slug: str) -> list[list[str]]:
    """Spec 062: the system repo's pin-dev workflow opens PRs with GITHUB_TOKEN and lets them merge themselves."""
    return [["gh", "api", "-X", "PATCH", f"repos/{slug}", "-F", "allow_auto_merge=true"],
            ["gh", "api", "-X", "PUT", f"repos/{slug}/actions/permissions/workflow",
             "-f", "default_workflow_permissions=read", "-F", "can_approve_pull_request_reviews=true"]]


def has_org_secret(slug: str, name: str = "GITOPS_TOKEN") -> bool:
    """True when the repo's organization gives it the Actions secret `name`, so no per-repo token is needed."""
    try:
        p = run(["gh", "api", f"repos/{slug}/actions/organization-secrets", "--jq", "[.secrets[].name]"], check=False,
                timeout=GH_STEP_TIMEOUT)
        return p.returncode == 0 and name in (p.stdout or "")
    except PlatformError:
        return False


def token_step(app: str, services: list[str]) -> str:
    """Spec 062: the one manual step — a token the services' CI uses to ask the system repo to pin dev."""
    sets = (f"gh secret set GITOPS_TOKEN -R {services[0]}" if len(services) == 1 else
            f"for r in {' '.join(s.split('/')[-1] for s in services)}; do gh secret set GITOPS_TOKEN -R {services[0].split('/')[0]}/$r; done")
    return (f"let dev follow main (spec 062): create a fine-grained token at https://github.com/settings/personal-access-tokens/new "
            f"with repository access {app} only and Contents: Read and write, then paste it into: {sets}")


def say(line: str) -> None:
    """One progress line on stderr, so a coordinator that put the command in the background sees where it is (#1245)."""
    print(f"component new: {line}", file=sys.stderr, flush=True)


# #1507: every step of one execute() with its seconds, so a slow run names its slow step (journey 49: 3 min, no timings)
STEPS: list[tuple[str, float]] = []
TASK_LINE = re.compile(r"^\s*> Running task \d+ of \d+: (.+)$")   # copier announces each template task on its own line
SLOWEST = 3


def clock() -> float:   # tests replace it
    return time.monotonic()


@contextlib.contextmanager
def timed(step: str):
    start = clock()
    try:
        yield
    finally:
        STEPS.append((step, clock() - start))


def timing_line(steps: list[tuple[str, float]], total: float | None = None) -> str:
    """`took 104 s (slowest: devbox install 97 s, git push 4 s, protecting main 1 s)`; `total` defaults to the steps' sum."""
    total = sum(s for _, s in steps) if total is None else total
    top = sorted(steps, key=lambda x: -x[1])[:SLOWEST]
    return f"took {total:.0f} s" + (" (slowest: " + ", ".join(f"{n} {s:.0f} s" for n, s in top) + ")" if top else "")


def render(cmd: list[str]) -> None:
    """Run copier and time its rendering and each template task apart (the install steps are where the network is)."""
    start, label, out = clock(), "copier render", []
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except FileNotFoundError:
        raise PlatformError(f"`{cmd[0]}` is not installed or not on PATH", hint=core.install_hint(cmd[0])) from None
    assert proc.stdout is not None
    for line in proc.stdout:
        out.append(line)
        if m := TASK_LINE.match(line.rstrip()):
            now = clock()
            STEPS.append((label, now - start))
            label, start = m.group(1).strip()[:40], now
    rc = proc.wait()
    STEPS.append((label, clock() - start))
    if rc != 0:
        detail = "".join(out).strip().splitlines()[-6:]
        raise PlatformError(f"`{' '.join(cmd[:4])}` failed (exit {rc}): " + " | ".join(detail))


def _why(proc: subprocess.CompletedProcess) -> str:
    lines = (proc.stderr or proc.stdout or "").strip().splitlines()
    return f"exit {proc.returncode}: " + (" | ".join(lines[-3:]) if lines else "no output")


def bounded(cmd: list[str], timeout: float, *, cwd: Path | None = None, env: dict | None = None) -> subprocess.CompletedProcess:
    """One attempt of `cmd` that ends after `timeout` seconds; a timeout comes back as exit 124 with "no answer within N s"."""
    try:
        return run(cmd, cwd=cwd, check=False, timeout=timeout, env=env)
    except PlatformError as err:
        if "timed out" not in str(err):
            raise
        return subprocess.CompletedProcess(cmd, 124, "", f"no answer within {int(timeout)} s")


def gh_step(cmd: list[str], what: str, timeout: float | None = None) -> subprocess.CompletedProcess:
    """A gh call that is safe to repeat: bounded, and tried once more after a failure, each attempt announced."""
    timeout = timeout or GH_STEP_TIMEOUT
    say(f"{what} (up to {int(timeout)} s)")
    with timed(what):
        res = bounded(cmd, timeout)
        if res.returncode != 0:
            say(f"{what} failed ({_why(res)}); trying once more")
            res = bounded(cmd, timeout)
    return res


def resume_hint(target: Path) -> str:
    return (f"the bootstrap commit is kept in {target}; once the cause is fixed, run the same `cplat component new` command again "
            "with --publish-only: it creates (or reuses) the GitHub repo and pushes (system new: --resume)")


def _clone_url(slug: str) -> str:
    proto = bounded(["gh", "config", "get", "git_protocol"], GH_STEP_TIMEOUT).stdout.strip()
    host = core.gh_host()     # GH_HOST names a GitHub Enterprise host (#1338)
    return f"git@{host}:{slug}.git" if proto == "ssh" else f"https://{host}/{slug}.git"


def _repo_exists(slug: str) -> bool:
    return bounded(["gh", "repo", "view", slug, "--json", "name"], GH_STEP_TIMEOUT).returncode == 0


def _has_origin(target: Path) -> bool:
    return run(["git", "remote", "get-url", "origin"], cwd=target, check=False).returncode == 0


def create_remote(slug: str, visibility: str, description: str, target: Path) -> None:
    """Create the GitHub repo and push main (spec 148, #539). The push is its own step, retried by core.run; a create whose
    answer was lost (the repo exists now) or done by an interrupted run goes on with the push. Each attempt is bounded and
    announced (#1245)."""
    if _has_origin(target) and not _repo_exists(slug):
        run(["git", "remote", "remove", "origin"], cwd=target)   # left by a create that never reached GitHub
    create = ["gh", "repo", "create", slug, f"--{visibility}", "--description", description, "--source=.", "--remote=origin"]
    with ghaccess.full_login_scope(f"create repo {slug}"):
        with timed("gh repo create"):
            _create(create, slug, visibility, target)
        if not _has_origin(target):
            run(["git", "remote", "add", "origin", _clone_url(slug)], cwd=target)
        with timed("git push"):
            push_main(target)


def _create(create: list[str], slug: str, visibility: str, target: Path) -> None:
    for attempt in (1, 2):
        say(f"creating the {visibility} GitHub repo {slug} (gh repo create, attempt {attempt} of 2, up to {REPO_CREATE_TIMEOUT} s)")
        res = bounded(create, REPO_CREATE_TIMEOUT, cwd=target)
        if res.returncode == 0:
            break
        if _repo_exists(slug):         # created, the answer was lost or came too late
            say(f"gh repo create did not finish cleanly ({_why(res)}), but {slug} exists on GitHub: going on")
            break
        if attempt == 2:
            raise PlatformError(f"`gh repo create {slug}` failed twice: {_why(res)}", hint=resume_hint(target))
        say(f"gh repo create failed ({_why(res)}); trying once more")


def wait_pushable(target: Path) -> None:
    """Until GitHub answers `git ls-remote origin` for the new repo, at most PUSHABLE_WAIT seconds, each wait announced."""
    say(f"waiting until GitHub serves the new repo to git (git ls-remote origin, up to {PUSHABLE_WAIT} s)")
    start, pause = core.now(), 5.0
    while True:
        res = bounded(["git", "ls-remote", "origin"], PUSHABLE_TIMEOUT, cwd=target, env=NO_PROMPT)
        if res.returncode == 0:
            return
        why = _why(res)
        if NO_CREDENTIALS.search(why):
            raise PlatformError(f"git has no usable credentials for the new repo: {why}",
                                hint="run `gh auth setup-git` (or fix your git credentials for github.com), then " + resume_hint(target))
        waited = core.now() - start
        if waited + pause > PUSHABLE_WAIT:
            raise PlatformError(f"GitHub does not serve the new repo to git after {int(waited)} s: {why}", hint=resume_hint(target))
        say(f"the new repo does not answer git yet ({why}); asking again in {int(pause)} s")
        core.sleep(pause)
        pause = min(pause * 2, 30.0)


def push_main(target: Path) -> None:   # tests replace this
    """Push main to the new repo: wait until it answers, then up to PUSH_ATTEMPTS bounded pushes, each retry with its cause."""
    wait_pushable(target)
    pause = 15.0
    for attempt in range(1, PUSH_ATTEMPTS + 1):
        say(f"pushing main (git push, attempt {attempt} of {PUSH_ATTEMPTS}, up to {PUSH_TIMEOUT} s)")
        res = bounded(["git", "push", "-q", "-u", "origin", "main"], PUSH_TIMEOUT, cwd=target, env=NO_PROMPT)
        if res.returncode == 0:
            return
        why = _why(res)
        if NO_CREDENTIALS.search(why):
            raise PlatformError(f"git push has no usable credentials: {why}",
                                hint="run `gh auth setup-git` (or fix your git credentials for github.com), then " + resume_hint(target))
        if attempt == PUSH_ATTEMPTS:
            hang = " A push without an answer usually waits for credentials (a keychain dialog, an ssh passphrase)." if res.returncode == 124 else ""
            raise PlatformError(f"git push of main failed {PUSH_ATTEMPTS} times; last: {why}.{hang}", hint=resume_hint(target))
        say(f"git push attempt {attempt} failed ({why}); pushing again in {int(pause)} s")
        core.sleep(pause)
        pause *= 2


def check_system(req: dict) -> None:
    """The system repo exists, holds one system and takes a pull request from this login; PlatformError otherwise."""
    if req["check_system"]:
        try:
            systemrepo.check(req["app"])
        except PlatformError as err:
            raise PlatformError(f"system repo {err}") from None


def execute(req: dict) -> Report:
    STEPS.clear()
    r = plan(req)
    check_system(req)             # spec 248: the system repo is read before anything is created
    if req["_missing_plugins"]:   # #1339: said before any outward step; the repo itself does not need them
        say(req["_plugins_line"])
    target: Path = req["target"]
    if req.get("publish_only"):   # spec 148 (#540): rendered and committed by an interrupted run; only GitHub is left
        r.did.append(f"kept the bootstrap commit in {target} (it never reached GitHub)")
    else:
        if target.exists():  # empty or .claude-only stub (checked in resolve)
            import shutil
            shutil.rmtree(target)

        cmd = [*core.find_copier(), "copy", str(PLATFORM_ROOT / "templates" / req["template"]), str(target), "--defaults", "--trust"]
        if req["skip_tasks"]:
            cmd.append("--skip-tasks")
        for k, v in req["data"].items():
            cmd += ["--data", f"{k}={v}"]
        say(f"rendering templates/{req['template']} into {target} (copier, then the template's own install steps)")
        render(cmd)
        r.did.append(f"rendered templates/{req['template']} → {target}")

        # copier records the (temporary) template path; point it at the stable source so shape detection and docs make sense
        answers = target / ".copier-answers.yml"
        text = answers.read_text()
        answers.write_text(re.sub(r"^_src_path:.*$", f"_src_path: gh:ika100/sdlc-foundry/templates/{req['template']}", text, flags=re.M))
        core.write_stamp(target, req["shape"], req["ref"])
        if req["app"]:
            (target / ".platform-app.yml").write_text(f"gitops_apps:\n  - {req['app']}\n")
            r.did.append(f".platform-app.yml → {req['app']}")

        # one commit owned by the user (copier's task commit uses a generic identity)
        with timed("bootstrap commit"):
            _bootstrap_commit(req, target)
        r.did.append("created the bootstrap commit on branch main")
        say("created the bootstrap commit on branch main")
    _publish(req, target, r)
    r.did.append(timing_line(STEPS))
    r.data["timings"] = [{"step": n, "seconds": round(s, 1)} for n, s in STEPS]
    return r


def _bootstrap_commit(req: dict, target: Path) -> None:
    if not (target / ".git").exists():
        run(["git", "init", "-q"], cwd=target)
    run(["git", "add", "-A"], cwd=target)
    ident = core.git_identity(target)
    msg = (f"chore: bootstrap from {req['template']} template\n\nGenerated by /component:new.\n"
           f"Template: ika100/sdlc-foundry/templates/{req['template']} (platform {core.platform_version()})\nDescription: {req['description']}")
    has_head = run(["git", "rev-parse", "--verify", "-q", "HEAD"], cwd=target, check=False).returncode == 0
    run(["git", *ident, "commit", "-q", *(["--amend", "--reset-author"] if has_head else []), "-m", msg], cwd=target)
    run(["git", "branch", "-M", "main"], cwd=target, check=False)


def _publish(req: dict, target: Path, r: Report) -> None:
    cmds_if_manual = []
    slug = f"{req['org']}/{req['name']}"
    if req["want_github"] and req["github"]:
        create_remote(slug, req["visibility"], req["description"], target)
        url = core.web_url(slug, target)     # the host origin names, not always github.com (#1338)
        r.did.append(f"created {req['visibility']} GitHub repo {url} and pushed")
        say(f"pushed main to {url}")
        if tname := topic_of(req):
            with ghaccess.full_login_scope(f"create repo {slug}"):
                topic = gh_step(["gh", "repo", "edit", slug, "--add-topic", tname], f"adding the topic {tname}")
            if topic.returncode != 0:
                raise PlatformError(f"`gh repo edit {slug} --add-topic {tname}` failed: {_why(topic)}",
                                    hint=f"the repo is created and pushed; add the topic by hand: gh repo edit {slug} --add-topic {tname}")
            r.did.append(f"added topic {tname}")
        protect = protection_cmd(slug, req["entry"].get("ci_checks") or [])
        with ghaccess.full_login_scope(f"set branch protection of {slug}"):
            res = gh_step(protect, "protecting main")
        if res.returncode == 0:
            r.did.append("protected main: " + ", ".join(req["entry"].get("ci_checks") or []) + " must pass before merging")
        else:
            reason = (res.stderr or res.stdout or "").strip().splitlines()[-1:] or ["unknown error"]
            r.did.append(f"WARNING: could not protect main ({reason[0]}); private repos on free plans cannot use branch protection. "
                         "Merges still wait for green CI: pin-dev and /component:ship merge only after every check passed (spec 065, ADR-028)")
            r.next_steps.append("protect main by hand when your plan allows it: " + " ".join(shlex.quote(c) for c in protect))
        if req["shape"] == "system":
            auto, actions = pin_settings_cmds(slug)
            if gh_step(actions, "letting Actions open pull requests").returncode != 0:
                r.did.append("WARNING: could not let Actions open pull requests (needs admin rights on the repo); pin-dev cannot open pin PRs")
                r.next_steps.append("let pin-dev open PRs (spec 062): " + " ".join(shlex.quote(x) for x in actions))
            elif gh_step(auto, "turning on auto-merge").returncode != 0:
                r.did.append("pin PRs merge after green CI; auto-merge is not available on this plan, pin-dev merges itself (spec 065)")
            else:
                r.did.append("allows pin PRs to merge themselves after CI (auto-merge on, Actions may open PRs)")
        r.undo.append(f"gh repo delete {slug} --yes   (needs the delete_repo scope: gh auth refresh -s delete_repo)")
    elif req["want_github"]:
        cmds_if_manual = [f"gh repo create {slug} --{req['visibility']} --source=. --remote=origin --push"]
        if tname := topic_of(req):
            cmds_if_manual.append(f"gh repo edit {slug} --add-topic {tname}")
        r.did.append("skipped GitHub (gh missing)")
        r.next_steps.append("install and log in to gh, then run: " + " && ".join(cmds_if_manual))
    r.undo.append(f"rm -rf {target}")
    req["_listing_error"] = None
    if req["app"] and not req["in_system_new"]:
        finish = f"/component:add {req['name']} --system {req['app']}"
        if req["want_github"] and req["github"]:
            try:
                url = compose.add_remote(req["app"], [slug], ["--type", model.type_lang(req["shape"])[0], "--lang", model.type_lang(req["shape"])[1]])
                r.did.append(f"listed {req['name']} in {req['app']}: {url}")
            except PlatformError as err:
                req["_listing_error"] = PlatformError(f"{slug} is created and kept, but listing it in {req['app']} failed: {err}", hint=finish)
        else:
            r.next_steps.append(f"after the repo is on GitHub: {finish}")
    if req["app"] and req["entry"]["deployable"] and req["shape"] != "system" and not (req["github"] and has_org_secret(slug)):
        r.next_steps.append(token_step(req["app"], [slug]))
    r.next_steps = _next_steps(req) + r.next_steps
    r.data = {"path": str(target), "shape": req["shape"], "repo": slug if req["github"] else None}


def main(argv: list[str]) -> int:
    req = resolve(argv)
    if req["dry_run"]:
        require_system(req["shape"], req["app"])
        check_system(req)
        plan(req).emit(True, req["json"])
        return 0
    execute(req).emit(False, req["json"])
    if req.get("_listing_error"):
        raise req["_listing_error"]
    return 0
