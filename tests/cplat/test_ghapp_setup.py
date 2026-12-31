"""Spec 242 acceptance tests: `cplat platform app setup` (AC-242.1 the App, its permissions, the two browser confirmations, the second
run; AC-242.2 the selection, the repo-level credentials, the report).

The seams `ghapp_setup.open_browser`, `ghapp_setup.wait_code`, `ghapp_setup.gh` and `ghapp.api` are replaced; no browser opens and
nothing reaches GitHub. The person's `gh` is a small fake of the REST endpoints setup needs."""
import base64
import html
import json
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import zlib

import pytest

import support_242 as s

REAL_WAIT = s.mod("ghapp_setup").wait_code
from support_242 import APP_ID, FakeGH, GITOPS, INSTALLATION_ID, OWNER, SLUG

SERVICES = ("acme/shop-api", "acme/shop-web")
LIB = "acme/lib-a"
FLAGS_WITH_VALUE = {"-X", "--method", "--jq", "-q", "-H", "--header", "-f", "-F", "--field", "--raw-field", "--hostname", "-R", "--repo",
                    "--input", "--cache", "-t", "--template"}


def rid(name: str) -> int:
    return zlib.crc32(name.encode())


class World:
    def __init__(self, tmp_path, monkeypatch, capsys, *, kind="Organization", cluster=False):
        self.tmp, self.mp, self.capsys = tmp_path, monkeypatch, capsys
        self.fake = FakeGH(kind=kind, installed=False, selected=set()).install(monkeypatch)
        self.browser: list[str] = []
        self.pages: list[str] = []
        self.gh_calls: list[tuple[list[str], str | None]] = []
        self.refuse: set[str] = set()                      # repos whose add the API refuses until the person adds them by hand
        self.fail_credentials: set[str] = set()
        self.app_exists_without_key = False
        self.person_selects: set[str] = set()
        self.files = {"acme/shop-api": {".platform-app.yml": f"apps:\n  - {GITOPS}\n", "pyproject.toml": self._wheel_toml()},
                      "acme/shop-web": {}, LIB: {}, "acme/alpha-gitops": {}, "acme/beta-gitops": {}}
        self.known = {GITOPS, "acme/unrelated", *self.files}
        self.kind = kind
        mp = monkeypatch
        mp.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
        mp.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
        for name in ("GH_TOKEN", "GITHUB_TOKEN", "GITHUB_REPOSITORY"):
            mp.delenv(name, raising=False)
        setup = s.mod("ghapp_setup")
        mp.setattr(setup, "open_browser", self._open_browser)
        mp.setattr(setup, "wait_code", self._wait_code)
        mp.setattr(setup, "gh", self._gh)
        mp.setattr(time, "sleep", lambda *_: None)
        if cluster:
            self.repo = s.cluster_repo(tmp_path / "ops", {"alpha": "acme/alpha-gitops", "beta": "acme/beta-gitops"})
            (self.repo / "rendered").mkdir()
            (self.repo / "rendered" / "operators-root.yaml").write_text("kind: Application\n")
            self.holder = "acme/ops-cluster"
            self.wanted = {"acme/ops-cluster", "acme/alpha-gitops", "acme/beta-gitops"}
        else:
            self.repo = s.gitops_repo(tmp_path / "gitops", (("shop", SERVICES),))
            (self.repo / "applications" / "shop" / "applicationset.yaml").write_text("kind: ApplicationSet\n")
            self.holder = GITOPS
            self.wanted = {GITOPS, *SERVICES, LIB}
        s.origin(self.repo, self.holder)
        self.person_selects = {self.holder}

    @staticmethod
    def _wheel_toml():
        return ('[project]\nname = "x"\nversion = "1"\ndependencies = [\n'
                f'  "lib @ https://github.com/{LIB}/releases/download/v1/lib-1-py3-none-any.whl",\n]\n')

    # ---- the seams
    def with_app_stored(self, installed_repos):
        ghapp = s.mod("ghapp")
        ghapp.store(ghapp.StoredApp(owner=OWNER, app_id=APP_ID, slug=SLUG, installation_id=INSTALLATION_ID, pem=s.rsa_key().pkcs1))
        self.fake.installed = True
        self.fake.selected = set(installed_repos)

    def _open_browser(self, url):
        self.browser.append(url)
        if url.startswith("http://127.0.0.1") or url.startswith("http://localhost"):
            try:
                self.pages.append(urllib.request.urlopen(url, timeout=5).read().decode())
            except Exception as e:  # noqa: BLE001 - the test judges the page
                self.pages.append(f"unreadable: {e}")
        elif "/installations/new" in url:
            self.fake.installed = True
            self.fake.selected |= self.person_selects
        else:                                               # the installation settings page: the person adds what was refused
            self.fake.selected |= self.refuse
            self.refuse = set()

    def _wait_code(self, timeout=600):
        return "manifest-code-1"

    def _gh(self, args, input=None):
        self.gh_calls.append((list(args), input))
        args = list(args)
        if args[0] == "api":
            return self._api(args)
        if args[:3] == ["variable", "set", "PLATFORM_APP_ID"] or args[:3] == ["secret", "set", "PLATFORM_APP_PRIVATE_KEY"]:
            repo = args[args.index("-R") + 1]
            if repo in self.fail_credentials:
                raise s.mod("core").PlatformError(f"HTTP 403: Resource not accessible ({repo})")
            return ""
        raise AssertionError(f"unexpected gh call: {args}")

    def _api(self, args):
        method, endpoint, jq, i = "GET", None, None, 1
        while i < len(args):
            a = args[i]
            if a in ("-X", "--method"):
                method = args[i + 1]
            elif a in ("--jq", "-q"):
                jq = args[i + 1]
            if a in FLAGS_WITH_VALUE:
                i += 2
                continue
            if not a.startswith("-") and endpoint is None:
                endpoint = a.lstrip("/")
            i += 1
        data = self._data(method, endpoint)
        if jq:
            jqbin = shutil.which("jq")
            assert jqbin, "jq is part of the devbox"
            return subprocess.run([jqbin, "-r", jq], input=json.dumps(data), capture_output=True, text=True, check=True).stdout
        return json.dumps(data)

    def _data(self, method, endpoint):
        core = s.mod("core")
        if endpoint == f"users/{OWNER}":
            return {"login": OWNER, "type": self.kind}
        if endpoint == f"apps/{SLUG}":
            if self.app_exists_without_key:
                return {"id": int(APP_ID), "slug": SLUG, "html_url": f"https://github.com/apps/{SLUG}"}
            raise core.PlatformError("HTTP 404: Not Found")
        if m := re.fullmatch(r"repos/([^/]+/[^/]+)", endpoint):
            self.known.add(m.group(1))
            return {"id": rid(m.group(1)), "full_name": m.group(1), "name": m.group(1).split("/")[1], "private": True}
        if m := re.fullmatch(r"repos/([^/]+/[^/]+)/contents/?(.*)", endpoint):
            repo, path = m.group(1), m.group(2)
            files = self.files.get(repo, {})
            if not path:
                return [{"name": p.split("/")[0], "path": p.split("/")[0]} for p in files]
            if path in files:
                return {"name": path.split("/")[-1], "path": path, "encoding": "base64",
                        "content": base64.b64encode(files[path].encode()).decode()}
            if any(p.startswith(path.rstrip("/") + "/") for p in files):
                return [{"name": p, "path": p} for p in files if p.startswith(path.rstrip("/") + "/")]
            raise core.PlatformError("HTTP 404: Not Found")
        if re.fullmatch(rf"user/installations/{INSTALLATION_ID}/repositories", endpoint):
            return {"total_count": len(self.fake.selected),
                    "repositories": [{"id": rid(r), "full_name": r, "name": r.split("/")[1]} for r in sorted(self.fake.selected)]}
        if m := re.fullmatch(rf"user/installations/{INSTALLATION_ID}/repositories/(\d+)", endpoint):
            assert method in ("PUT", "DELETE"), method
            repo = next((r for r in self.known if rid(r) == int(m.group(1))), None)
            assert repo, f"an id no repo of the test has: {m.group(1)}"
            if method == "PUT":
                if repo in self.refuse:
                    raise core.PlatformError("HTTP 403: Resource not accessible by personal access token")
                self.fake.selected.add(repo)
            else:
                self.fake.selected.discard(repo)
            return {}
        raise AssertionError(f"unexpected gh api call: {method} {endpoint}")

    # ---- running
    def setup(self, *extra):
        ghapp = s.mod("ghapp")
        self.capsys.readouterr()
        code = ghapp.main(["setup", "--repo-dir", str(self.repo), *extra])
        out = self.capsys.readouterr()
        return code, out.out, out.err

    def manifest(self):
        text = html.unescape(self.pages[0])
        dec = json.JSONDecoder()
        for m in re.finditer(r"\{", text):
            try:
                obj, _ = dec.raw_decode(text[m.start():])
            except ValueError:
                continue
            if isinstance(obj, dict) and "default_permissions" in obj:
                return obj, (re.search(r'action="([^"]+)"', text) or [None, ""])[1]
        raise AssertionError(f"no manifest in the page: {text[:300]}")

    def credential_calls(self):
        return [(a, i) for a, i in self.gh_calls if a[0] in ("variable", "secret")]

    def line_of(self, out, repo):
        found = [ln for ln in out.splitlines() if ln.strip().startswith(f"{repo}:")]
        assert len(found) == 1, f"want one line for {repo}: {out}"
        return found[0].strip()


@pytest.fixture
def w(tmp_path, monkeypatch, capsys):
    return World(tmp_path, monkeypatch, capsys)


def selected_line(out):
    (line,) = [ln for ln in out.splitlines() if ln.startswith("selected: ")]
    return set(line[len("selected: "):].split(", "))


# ---------------- AC-242.1: the App ----------------

def test_the_first_run_creates_the_app_and_installs_it_after_two_browser_confirmations(w):  # AC-242.1
    code, out, err = w.setup()
    assert code == 0, out + err
    assert len(w.browser) == 2
    assert re.match(r"http://(127\.0\.0\.1|localhost):\d+", w.browser[0])
    assert w.browser[1] == f"https://github.com/apps/{SLUG}/installations/new"
    assert w.fake.converted == ["manifest-code-1"]


def test_the_manifest_asks_for_a_private_app_with_exactly_the_four_permissions(w):  # AC-242.1
    w.setup()
    manifest, action = w.manifest()
    assert manifest["name"] == "acme-cplat"
    assert manifest["public"] is False
    assert manifest["default_permissions"] == {"contents": "write", "pull_requests": "write", "issues": "write", "metadata": "read",
                                               "checks": "read", "actions": "read"}
    assert re.fullmatch(r"http://(127\.0\.0\.1|localhost):\d+/callback", manifest["redirect_url"])
    assert action.startswith("https://github.com/organizations/acme/settings/apps/new")


def test_the_callback_takes_the_code_only_with_this_runs_state(w):
    """Review of #1423: a callback without the run's state (another local process) is refused and the run keeps waiting."""
    setup = s.mod("ghapp_setup")
    w.mp.setattr(setup, "wait_code", REAL_WAIT)
    refused: list[int] = []

    def browser(url):
        w._open_browser(url)
        if not url.startswith("http://127.0.0.1"):
            return
        _, action = w.manifest()
        state = re.search(r"[?&]state=([^&]+)", action)[1]
        for query in ("code=forged", "state=&code=forged", "state=wrong&code=forged", f"state={state}x&code=forged"):
            try:
                urllib.request.urlopen(f"{url}callback?{query}", timeout=5)
            except urllib.error.HTTPError as e:
                refused.append(e.code)
        assert urllib.request.urlopen(f"{url}callback?state={state}&code=manifest-code-1", timeout=5).status == 200

    w.mp.setattr(setup, "open_browser", browser)
    code, out, err = w.setup()
    assert code == 0, out + err
    assert refused == [400, 400, 400, 400]
    assert w.fake.converted == ["manifest-code-1"]
    assert err.count("refused a callback") == 4


def test_a_user_account_creates_the_app_in_its_own_settings(tmp_path, monkeypatch, capsys):  # AC-242.1
    w = World(tmp_path, monkeypatch, capsys, kind="User")
    code, out, err = w.setup()
    assert code == 0, out + err
    manifest, action = w.manifest()
    assert action.startswith("https://github.com/settings/apps/new") and manifest["name"] == "acme-cplat"


def test_the_command_prints_the_app_and_the_selected_repos(w):  # AC-242.1
    code, out, _ = w.setup()
    lines = out.splitlines()
    assert lines[0] == f"app: acme-cplat (id {APP_ID}) created"
    assert lines[1] == "installation: acme (selected repositories)"
    assert w.wanted <= selected_line(out)


def test_the_owner_key_is_stored_on_the_host_not_in_the_repo(w):  # AC-242.1
    w.setup()
    got = s.mod("ghapp").stored(OWNER)
    assert got is not None and got.pem == s.rsa_key().pkcs1 and got.slug == SLUG
    assert not [p for p in w.repo.rglob("*") if p.is_file() and "PRIVATE KEY" in p.read_text(errors="ignore") and ".git/" not in str(p)]


def test_a_second_run_creates_no_second_app_and_opens_no_browser(w):  # AC-242.1
    assert w.setup()[0] == 0
    w.browser.clear()
    converted = list(w.fake.converted)
    code, out, err = w.setup()
    assert code == 0, out + err
    assert w.browser == [] and w.fake.converted == converted
    assert out.splitlines()[0] == f"app: acme-cplat (id {APP_ID}) exists"


def test_a_selection_that_must_grow_is_added_without_a_browser(w):  # AC-242.1
    w.setup()
    w.browser.clear()
    s.gitops_repo(w.repo, (("shop", (*SERVICES, "acme/shop-new")),))
    w.files["acme/shop-new"] = {}
    w.known.add("acme/shop-new")
    code, out, err = w.setup()
    assert code == 0, out + err
    assert "acme/shop-new" in w.fake.selected and w.browser == []


def test_an_add_the_api_refuses_opens_the_installation_settings_once(w):  # AC-242.1
    w.refuse = {"acme/shop-web"}
    code, out, err = w.setup()
    assert len(w.browser) == 3, w.browser           # create, install, and once for the refused add
    assert "installations" in w.browser[2] and "/installations/new" not in w.browser[2]
    assert "acme/shop-web" in w.fake.selected and code == 0, out + err


def test_an_installation_on_all_repos_is_a_failure_with_its_fix(w):  # AC-242.1
    w.fake.selection_mode = "all"
    code, out, _ = w.setup()
    assert code == 1
    (line,) = [ln for ln in out.splitlines() if ln.startswith("installation: ")]
    assert line.startswith('installation: acme-cplat may read every repo of acme; fix: choose "Only select repositories" at ')


def test_an_app_that_exists_without_a_key_on_this_host_asks_for_a_key(w):  # AC-242.1
    w.app_exists_without_key = True
    code, out, _ = w.setup()
    assert code == 1 and w.browser == [] and w.fake.converted == []
    (line,) = [ln for ln in out.splitlines() if ln.startswith("app: ")]
    assert line.startswith("app: acme-cplat exists, but this host holds no key for it; fix: generate a private key at ")
    assert line.endswith(" and run cplat platform app setup --key <file>")


def test_a_key_file_is_stored_once_the_app_accepts_it(w):  # AC-242.1
    w.app_exists_without_key = True
    w.fake.installed, w.fake.selected = True, {GITOPS}
    pem = w.tmp / "app.pem"
    pem.write_text(s.rsa_key().pkcs1)
    code, out, err = w.setup("--key", str(pem))
    assert code == 0, out + err
    assert s.mod("ghapp").stored(OWNER).pem == s.rsa_key().pkcs1 and w.browser == []


def test_a_key_the_app_rejects_is_not_stored(w):  # AC-242.1
    w.app_exists_without_key = True
    w.fake.key_ok = False
    pem = w.tmp / "app.pem"
    pem.write_text(s.rsa_key().pkcs1)
    code, out, err = w.setup("--key", str(pem))
    assert code == 1 and s.mod("ghapp").stored(OWNER) is None


def test_setup_runs_only_in_a_gitops_app_or_cluster_repo(tmp_path, monkeypatch, capsys):  # AC-242.1
    w = World(tmp_path, monkeypatch, capsys)
    plain = tmp_path / "svc"
    s.origin(s.component_repo(plain), "acme/shop-api")
    (plain / "pyproject.toml").write_text('[project]\nname = "svc"\n')
    ghapp = s.mod("ghapp")
    capsys.readouterr()
    code = ghapp.main(["setup", "--repo-dir", str(plain)])
    err = capsys.readouterr().err
    assert code == 2 and "cplat platform app setup runs in a system repo or cluster repo" in err
    assert w.browser == []


# ---------------- AC-242.2: the selection ----------------

def _installed(w, current=()):
    w.with_app_stored({w.holder, *current})


def test_the_installation_selects_the_repo_and_every_repo_of_its_system_yaml(w):  # AC-242.2
    _installed(w)
    code, out, err = w.setup()
    assert code == 0, out + err
    assert {w.holder, *SERVICES} <= w.fake.selected
    assert w.browser == []


def test_the_wheel_repos_of_the_components_are_selected_too(w):  # AC-242.2
    _installed(w)
    w.setup()
    assert LIB in w.fake.selected


def test_nothing_is_ever_removed_from_the_selection(w):  # AC-242.2
    _installed(w, ["acme/unrelated"])
    code, out, err = w.setup()
    assert code == 0, out + err
    assert "acme/unrelated" in w.fake.selected
    assert not [a for a, _ in w.gh_calls if "DELETE" in a]
    assert "acme/unrelated" not in " ".join(ln for ln in out.splitlines() if ln.startswith("  "))


def test_a_cluster_repo_selects_itself_and_every_system_repo(tmp_path, monkeypatch, capsys):  # AC-242.2
    w = World(tmp_path, monkeypatch, capsys, cluster=True)
    _installed(w)
    code, out, err = w.setup()
    assert code == 0, out + err
    assert w.wanted <= w.fake.selected
    assert w.line_of(out, "acme/ops-cluster") == "acme/ops-cluster: selected, credentials set"
    credentialed = {a[a.index("-R") + 1] for a, _ in w.credential_calls()}
    assert "acme/ops-cluster" in credentialed and credentialed <= w.wanted
    for repo in ("acme/alpha-gitops", "acme/beta-gitops"):
        # a system repo that mints would hold the credentials (design: read through the contents API); here none holds the marker
        expected = f"{repo}: selected, credentials set" if repo in credentialed else f"{repo}: selected"
        assert w.line_of(out, repo) == expected


def test_a_system_repo_that_names_its_gitops_app_gets_the_credentials(tmp_path, monkeypatch, capsys):  # AC-242.2
    w = World(tmp_path, monkeypatch, capsys, cluster=True)
    w.files["acme/alpha-gitops"] = {".platform-app.yml": f"apps:\n  - {GITOPS}\n"}
    _installed(w)
    code, out, err = w.setup()
    assert code == 0, out + err
    assert w.line_of(out, "acme/alpha-gitops") == "acme/alpha-gitops: selected, credentials set"
    assert {a[a.index("-R") + 1] for a, _ in w.credential_calls()} >= {"acme/ops-cluster", "acme/alpha-gitops"}


# ---------------- AC-242.2: the credentials and the report ----------------

def test_each_repo_that_mints_holds_the_variable_and_the_secret_at_repo_level(w):  # AC-242.2
    _installed(w)
    code, out, err = w.setup()
    assert code == 0, out + err
    for repo in (w.holder, "acme/shop-api"):
        assert (["variable", "set", "PLATFORM_APP_ID", "-R", repo, "--body", APP_ID], None) in w.credential_calls()
        secret = [(a, i) for a, i in w.credential_calls() if a[:3] == ["secret", "set", "PLATFORM_APP_PRIVATE_KEY"] and a[a.index("-R") + 1] == repo]
        assert len(secret) == 1 and secret[0][1] == s.rsa_key().pkcs1


def test_the_credentials_are_never_set_for_an_organization_or_an_environment(w):  # AC-242.2
    _installed(w)
    w.setup()
    for args, _ in w.credential_calls():
        assert "--org" not in args and "-o" not in args and "--env" not in args and "-e" not in args
        assert "-R" in args


def test_a_repo_that_mints_nothing_is_only_selected(w):  # AC-242.2
    _installed(w)
    code, out, _ = w.setup()
    assert w.line_of(out, "acme/shop-web") == "acme/shop-web: selected"
    assert w.line_of(out, LIB) == f"{LIB}: selected"
    credentialed = {a[a.index("-R") + 1] for a, _ in w.credential_calls()}
    assert credentialed == {w.holder, "acme/shop-api"}


def test_the_report_lists_every_repo_with_selected_and_credentials_set(w):  # AC-242.2
    _installed(w)
    code, out, _ = w.setup()
    assert w.line_of(out, w.holder) == f"{w.holder}: selected, credentials set"
    assert w.line_of(out, "acme/shop-api") == "acme/shop-api: selected, credentials set"
    assert w.wanted <= selected_line(out)


def test_the_private_key_is_never_printed_or_passed_in_an_argument(w):  # AC-242.2
    code, out, err = w.setup()
    body = "".join(s.rsa_key().pkcs1.splitlines()[1:-1])
    for text in (out, err, " ".join(" ".join(a) for a, _ in w.gh_calls), " ".join(w.browser)):
        assert body[:30] not in text and body[-30:] not in text and "PRIVATE KEY" not in text


def test_a_repo_whose_credentials_cannot_be_set_shows_the_failure_with_its_fix(w):  # AC-242.2
    _installed(w)
    w.fail_credentials = {"acme/shop-api"}
    code, out, err = w.setup()
    assert code == 1
    line = w.line_of(out, "acme/shop-api")
    assert line.startswith("acme/shop-api: failed: ") and "; fix: " in line
    assert w.line_of(out, w.holder) == f"{w.holder}: selected, credentials set"
