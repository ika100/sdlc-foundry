"""`cplat platform app setup`: create, install and select the GitHub App of an owner, and set its credentials (spec 242).

Runs in a system repo or cluster repo with the person's own `gh`. Two browser confirmations create and install the App; later runs
open no browser unless GitHub refuses to add a repo to the selection. The private key goes to the host store and to the repo
secrets (on stdin), never to an argument, a URL or the output.

Seams tests replace: `open_browser(url)`, `wait_code(timeout)`, `gh(args, input=None)` and `ghapp.api`.
"""
from __future__ import annotations

import argparse
import base64
import hmac
import html
import http.server
import json
import os
import queue
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import core
import ghaccess
import ghapp

MANIFEST_URL = "https://github.com/ika100/sdlc-foundry"
WAIT_S = 600
POLL_S = 5
POLLS = WAIT_S // POLL_S
CODES: queue.Queue[tuple[str, str]] = queue.Queue()     # (state, code) the callback of the local server received
_OWNER: list[str] = []                                  # the owner of this run (set by _run), for the full-login step text


class SetupFailed(Exception):
    """The run stops with this line on stdout (exit 1)."""


# ---------------- the seams ----------------

def open_browser(url: str) -> None:   # seam
    print(f"opening {url} (open it yourself when no browser appears)", file=sys.stderr)
    webbrowser.open(url)


def wait_code(timeout: float = WAIT_S) -> str | None:   # seam: the manifest code of the callback, None on time out
    try:
        return CODES.get(timeout=timeout)[1]
    except queue.Empty:
        return None


def gh(args: list[str], input: str | None = None) -> str:   # seam: the person's gh (full login, AC-293.7); PlatformError on failure
    env = {**os.environ, **ghaccess.full_login(f"set up the GitHub App {ghapp.app_name(_OWNER[0])}")} if _OWNER else None
    try:
        proc = subprocess.run(["gh", *args], input=input, env=env, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        raise core.PlatformError("`gh` is not installed or not on PATH", hint=core.install_hint("gh")) from None
    if proc.returncode != 0:
        said = " | ".join((proc.stderr or proc.stdout or "").strip().splitlines()[-3:])
        raise core.PlatformError(f"gh {' '.join(args[:2])} failed: {said}")
    return proc.stdout


# ---------------- the manifest page ----------------

def _page(manifest: dict, action: str) -> str:
    return ("<!doctype html><html><body><p>Creating the GitHub App ...</p>"
            f'<form id="f" method="post" action="{html.escape(action)}">'
            f'<input type="hidden" name="manifest" value="{html.escape(json.dumps(manifest))}">'
            '<noscript><button type="submit">Create the GitHub App</button></noscript></form>'
            "<script>document.getElementById('f').submit()</script></body></html>")


def _handler(page: str, state: str = "") -> type[http.server.BaseHTTPRequestHandler]:
    """The local server: `/` serves the manifest page, `/callback` takes the manifest code. A callback whose `state` is not this
    run's is refused (HTTP 400) and the run keeps waiting, so another local process cannot hand in its own manifest code."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            url = urlparse(self.path)
            if url.path == "/callback":
                query = parse_qs(url.query)
                got = (query.get("state") or [""])[0]
                if not state or not hmac.compare_digest(got.encode(), state.encode()):
                    print("app: refused a callback without this run's state; still waiting for GitHub's", file=sys.stderr, flush=True)
                    self.send_error(400, "This callback does not carry the state of this setup run; it was ignored.")
                    return
                CODES.put((got, (query.get("code") or [""])[0]))
                body = "<html><body>The GitHub App is created. You can close this tab.</body></html>"
            elif url.path == "/":
                body = page
            else:
                self.send_error(404)
                return
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args: object) -> None:
            return

    return Handler


# ---------------- the steps ----------------

@dataclass
class Ctx:
    repo_dir: Path
    owner: str
    holder: str
    kind: str
    gitops: bool

    def settings_url(self, slug: str) -> str:
        if self.kind == "Organization":
            return f"https://github.com/organizations/{self.owner}/settings/apps/{slug}"
        return f"https://github.com/settings/apps/{slug}"


def _repo_kind(repo_dir: Path) -> bool | None:
    """True for a system repo, False for a cluster repo, None for any other."""
    if (repo_dir / "cluster.yaml").is_file():
        return False
    apps = repo_dir / "applications"
    return True if apps.is_dir() and any(apps.glob("*/system.yaml")) else None


def _create_app(ctx: Ctx) -> ghapp.StoredApp:
    name = ghapp.app_name(ctx.owner)
    state = secrets.token_urlsafe(16)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _handler(""))
    port = server.server_address[1]
    manifest = {"name": name, "url": MANIFEST_URL, "public": False,
                "hook_attributes": {"url": MANIFEST_URL, "active": False},
                "redirect_url": f"http://127.0.0.1:{port}/callback", "default_permissions": ghapp.APP_PERMISSIONS}
    base = ("https://github.com/settings/apps/new" if ctx.kind == "User"
            else f"https://github.com/organizations/{ctx.owner}/settings/apps/new")
    server.RequestHandlerClass = _handler(_page(manifest, f"{base}?state={state}"), state)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        open_browser(f"http://127.0.0.1:{port}/")
        code = wait_code(WAIT_S)
    finally:
        server.shutdown()
        server.server_close()
    if not code:
        raise SetupFailed(f"app: {name} was not created within {WAIT_S // 60} minutes; fix: run cplat platform app setup again")
    status, doc = ghapp.api("POST", f"/app-manifests/{code}/conversions", bearer="")
    if status not in (200, 201) or not doc.get("pem"):
        raise SetupFailed(f"app: GitHub answered HTTP {status} to the manifest conversion; fix: run cplat platform app setup again")
    app = ghapp.StoredApp(ctx.owner, str(doc["id"]), str(doc["slug"]), 0, str(doc["pem"]))
    ghapp.store(app)
    return app


def _existing_app(ctx: Ctx, key_file: str | None) -> ghapp.StoredApp:
    """The App exists on GitHub but this host holds no key: store the given key, or ask for one."""
    name = ghapp.app_name(ctx.owner)
    try:
        doc = json.loads(gh(["api", f"apps/{name}"]))
    except (core.PlatformError, ValueError):
        raise _NoApp from None
    slug, app_id = str(doc.get("slug") or name), str(doc.get("id") or "")
    if not key_file:
        raise SetupFailed(f"app: {name} exists, but this host holds no key for it; fix: generate a private key at "
                          f"{ctx.settings_url(slug)} and run cplat platform app setup --key <file>")
    try:
        pem = Path(key_file).read_text()
        bearer = ghapp.jwt(app_id, pem, ghapp.now())
        status, _ = ghapp.api("GET", "/app", bearer=bearer)
    except (OSError, ghapp.AppError):
        status = 0
    if status != 200:
        raise SetupFailed(f"app: {name} rejects the key in {key_file}; fix: generate a new private key at "
                          f"{ctx.settings_url(slug)} and run cplat platform app setup --key <file>")
    app = ghapp.StoredApp(ctx.owner, app_id, slug, 0, pem)
    ghapp.store(app)
    return app


class _NoApp(Exception):
    pass


def _find_installation(ctx: Ctx, app: ghapp.StoredApp) -> dict:
    try:
        bearer = ghapp.jwt(app.app_id, app.pem, ghapp.now())
        path = f"/{'orgs' if ctx.kind == 'Organization' else 'users'}/{ctx.owner}/installation"
        status, doc = ghapp.api("GET", path, bearer=bearer)
    except ghapp.AppError:
        raise SetupFailed(f"installation: key rejected; fix: generate a private key at {ctx.settings_url(app.slug)} "
                          "and run cplat platform app setup --key <file>") from None
    except OSError:
        raise SetupFailed("installation: network error; fix: run cplat platform app setup again") from None
    if status == 200 and "id" in doc:
        return doc
    if status == 404:
        return {}
    raise SetupFailed(f"installation: GitHub answered HTTP {status}; fix: run cplat platform app setup again")


def _install(ctx: Ctx, app: ghapp.StoredApp) -> dict:
    doc = _find_installation(ctx, app)
    if not doc:
        open_browser(f"https://github.com/apps/{app.slug}/installations/new")
        for _ in range(POLLS):
            doc = _find_installation(ctx, app)
            if doc:
                break
            time.sleep(POLL_S)
        else:
            raise SetupFailed(f"installation: {app.slug} is not installed on {ctx.owner}; fix: open "
                              f"https://github.com/apps/{app.slug}/installations/new and run cplat platform app setup again")
    url = str(doc.get("html_url") or f"https://github.com/settings/installations/{doc['id']}")
    if doc.get("repository_selection") == "all":
        raise SetupFailed(f"installation: {app.slug} may read every repo of {ctx.owner}; fix: choose "
                          f'"Only select repositories" at {url}')
    return {**doc, "html_url": url}


def _permissions(ctx: Ctx, app: ghapp.StoredApp, inst: dict) -> str | None:
    """Print the permissions line; None when the installation grants all of APP_PERMISSIONS, else the failed line's text."""
    if "permissions" not in inst:
        return None
    name = ghapp.app_name(ctx.owner)
    wanted = ghapp.APP_PERMISSIONS
    gap = ghapp.missing_permissions(inst["permissions"] or {}, wanted)
    if gap:
        def lacks(missing: dict[str, str]) -> str:
            return f"{name} lacks " + ", ".join(f"{k}={v}" for k, v in missing.items())
        perms_url = f"{ctx.settings_url(app.slug)}/permissions"
        print(f"permissions: {lacks(gap)}; grant them at {perms_url}, then accept them at {inst['html_url']}")
        try:
            status, doc = ghapp.api("GET", "/app", bearer=ghapp.jwt(app.app_id, app.pem, ghapp.now()))
        except (ghapp.AppError, OSError):
            status, doc = 0, {}
        app_lacks = status == 200 and bool(ghapp.missing_permissions(doc.get("permissions") or {}, wanted))
        open_browser(perms_url if app_lacks or status != 200 else inst["html_url"])
        for _ in range(POLLS):
            fresh = _find_installation(ctx, app)
            gap = ghapp.missing_permissions((fresh or {}).get("permissions") or {}, wanted)
            if not gap:
                break
            time.sleep(POLL_S)
        if gap:
            return (f"permissions: failed: {lacks(gap)}; fix: grant them at {perms_url}, accept them at {inst['html_url']} "
                    "and run cplat platform app setup again")
    print("permissions: " + ", ".join(f"{k}={v}" for k, v in wanted.items()))
    return None


def _names(repo: str, path: str = "") -> list[str]:
    try:
        out = gh(["api", f"repos/{repo}/contents/{path}", "--jq", ".[].name"])
    except core.PlatformError:
        return []
    return [ln for ln in out.splitlines() if ln]


def _pyproject(repo: str) -> str:
    try:
        raw = gh(["api", f"repos/{repo}/contents/pyproject.toml", "--jq", ".content"])
        return base64.b64decode(raw.strip()).decode(errors="replace")
    except (core.PlatformError, ValueError):
        return ""


def _wheels(text: str, owner: str) -> list[str]:
    import doctor_packages
    found = [f"{o}/{r}" for o, r in doctor_packages.wheel_sources(text)]
    return [r for r in found if r.split("/", 1)[0].lower() == owner.lower()]


def _wanted(ctx: Ctx) -> tuple[list[str], set[str]]:
    """(the repos to select in order, the ones among them that mint tokens)."""
    components = ghapp.repos_for("service-repos" if ctx.gitops else "systems", ctx.repo_dir)
    mints = {ctx.holder}
    wheel_repos: list[str] = []
    for repo in components:
        if repo == ctx.holder:
            continue
        names = _names(repo)
        wheels = _wheels(_pyproject(repo), ctx.owner) if "pyproject.toml" in names else []
        wheel_repos += wheels
        if ".platform-app.yml" in names or "applications" in names or wheels:
            mints.add(repo)
    return list(dict.fromkeys([ctx.holder, *components, *wheel_repos])), mints


def _selected(inst_id: int | str) -> set[str]:
    out = gh(["api", f"user/installations/{inst_id}/repositories", "--paginate", "--jq", ".repositories[].full_name"])
    return {ln.strip() for ln in out.splitlines() if ln.strip()}


def _select(inst: dict, wanted: list[str]) -> dict[str, str]:
    """Add each missing repo to the installation; {repo: reason} for the ones that stay out. Nothing is removed."""
    failed: dict[str, str] = {}
    have = _selected(inst["id"])
    refused: list[str] = []
    for repo in (r for r in wanted if r not in have):
        try:
            repo_id = gh(["api", f"repos/{repo}", "--jq", ".id"]).strip()
        except core.PlatformError as e:
            failed[repo] = str(e)
            continue
        try:
            gh(["api", "-X", "PUT", f"user/installations/{inst['id']}/repositories/{repo_id}"])
        except core.PlatformError:
            refused.append(repo)
    if refused:
        open_browser(inst["html_url"])
        for _ in range(POLLS):
            if set(refused) <= _selected(inst["id"]):
                break
            time.sleep(POLL_S)
        have = _selected(inst["id"])
        for repo in refused:
            if repo not in have:
                failed[repo] = f"the installation does not select it; fix: add it at {inst['html_url']}"
    return failed


def _set_credentials(app: ghapp.StoredApp, repo: str) -> str | None:
    """None when set, else the line's `failed: ...` text."""
    try:
        gh(["variable", "set", "PLATFORM_APP_ID", "-R", repo, "--body", app.app_id])
        gh(["secret", "set", "PLATFORM_APP_PRIVATE_KEY", "-R", repo], input=app.pem)
    except core.PlatformError as e:
        why = " ".join(str(e).split())
        return f"failed: {why}; fix: give your gh admin rights on {repo} (gh auth refresh -s repo) and run cplat platform app setup again"
    return None


# ---------------- the command ----------------

def _run(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo_dir).resolve()
    gitops = _repo_kind(repo_dir)
    if gitops is None:
        print("cplat platform app setup runs in a system repo or cluster repo", file=sys.stderr)
        return 2
    found = core.origin_remote(repo_dir)
    if not found:
        print("cplat platform app setup needs a GitHub origin remote", file=sys.stderr)
        return 1
    holder = found[1]
    owner = holder.split("/", 1)[0]
    _OWNER[:] = [owner]
    kind = gh(["api", f"users/{owner}", "--jq", ".type"]).strip()
    ctx = Ctx(repo_dir, owner, holder, kind, gitops)
    try:
        app = ghapp.stored(owner)
        created = False
        if app is None:
            try:
                app = _existing_app(ctx, args.key)
            except _NoApp:
                app, created = _create_app(ctx), True
        print(f"app: {app.slug} (id {app.app_id}) {'created' if created else 'exists'}")
        inst = _install(ctx, app)
        if str(app.installation_id) != str(inst["id"]):
            ghapp.store(ghapp.StoredApp(owner, app.app_id, app.slug, inst["id"], app.pem))
    except SetupFailed as e:
        print(str(e))
        return 1
    print(f"installation: {owner} (selected repositories)")
    try:
        perm_failed = _permissions(ctx, app, inst)
    except SetupFailed as e:
        print(str(e))
        return 1
    if perm_failed:
        print(perm_failed)
    wanted, mints = _wanted(ctx)
    failed = _select(inst, wanted)
    lines: list[str] = []
    for repo in wanted:
        if repo in failed:
            lines.append(f"  {repo}: failed: {failed[repo]}" if "; fix: " in failed[repo]
                         else f"  {repo}: failed: {failed[repo]}; fix: check the repo name and run cplat platform app setup again")
        elif repo in mints:
            problem = _set_credentials(app, repo)
            lines.append(f"  {repo}: failed: {problem[len('failed: '):]}" if problem else f"  {repo}: selected, credentials set")
        else:
            lines.append(f"  {repo}: selected")
    print("\n".join(lines))
    print("selected: " + ", ".join(r for r in wanted if r not in failed))
    return 1 if perm_failed or any(": failed: " in ln for ln in lines) else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="cplat platform app setup", description="create and install the GitHub App of the owner")
    parser.add_argument("--repo-dir", default=".")
    parser.add_argument("--key", metavar="FILE", help="a private key of the App that already exists (generated in its settings)")
    args = parser.parse_args(argv)
    try:
        return _run(args)
    except core.PlatformError as e:
        print(f"{e}" + (f"; fix: {e.hint}" if e.hint else ""), file=sys.stderr)
        return 1
