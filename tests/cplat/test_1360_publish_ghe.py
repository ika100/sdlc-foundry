"""#1360: a library-java repo on a GitHub Enterprise host publishes where that host can take it, and a failed deploy says why.

GitHub Enterprise Server: the host's Maven registry. GitHub Enterprise Cloud with data residency (*.ghe.com): no Maven registry,
so the jars go to the tag's GitHub release. The TypeScript and .NET library scripts stop before building off github.com.

Seams: copier renders of templates/library-java per host (shared per process), `cplat component new` in-process with GH_HOST,
update.host_answer on a git repo with an origin, and the template's real `scripts/publish.sh` in a git repo with a fake `mvn`
(the spec 217 fake, plus a deploy that fails with a status), a fake `curl` (answers the probe with a status and a body) and a
fake `gh` (records the release calls).
"""
import os
import stat
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

import cplat
import update
from test_217_library_java import FAKE_MVN, _render
from waiting import with_prelude

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "templates" / "library-java" / "scripts" / "publish.sh"
NS = {"m": "http://maven.apache.org/POM/4.0.0"}


def _urls(repo: Path) -> tuple[str, str, str, str]:
    root = ET.parse(repo / "pom.xml").getroot()
    t = lambda p: root.find(p, NS).text.strip()  # noqa: E731
    return (t("m:url"), t("m:scm/m:url"), t("m:scm/m:connection"), t("m:distributionManagement/m:repository/m:url"))


def test_the_pom_of_an_enterprise_server_repo_names_the_host_and_its_registry(shared_renders, tmp_path):
    host, registry = "git.example.com", "https://git.example.com/_registry/maven/acmeco/shared-utils"
    repo = shared_renders.copy("1360 ghes", lambda w: _render(w / "shared-utils", github_host=host), tmp_path / "shared-utils")
    assert _urls(repo) == (f"https://{host}/AcmeCo/shared-utils", f"https://{host}/AcmeCo/shared-utils",
                           f"scm:git:https://{host}/AcmeCo/shared-utils.git", registry)
    assert registry in (repo / "CLAUDE.md").read_text() and registry in (repo / "README.md").read_text()
    assert "maven.pkg.github.com/" not in (repo / "pom.xml").read_text()


def test_a_ghe_com_repo_has_no_maven_registry_and_its_guide_says_the_release_takes_the_jars(shared_renders, tmp_path):
    repo = shared_renders.copy("1360 ghe", lambda w: _render(w / "shared-utils", github_host="acme.ghe.com"), tmp_path / "shared-utils")
    root = ET.parse(repo / "pom.xml").getroot()
    assert root.find("m:distributionManagement", NS) is None
    assert root.find("m:scm/m:url", NS).text.strip() == "https://acme.ghe.com/AcmeCo/shared-utils"
    guide = (repo / "CLAUDE.md").read_text()
    assert "as assets of the tag's GitHub release" in guide and "gh release download vX.Y.Z -R AcmeCo/shared-utils" in guide
    assert "needs github.com or GitHub Enterprise Server with the Maven registry" in guide
    assert "maven.acme.ghe.com" not in guide + (repo / "pom.xml").read_text()


def test_component_new_takes_the_host_from_gh_host(tmp_path, monkeypatch):
    monkeypatch.setenv("GH_HOST", "git.example.com")
    rc = cplat.main(["component", "new", "shared-utils", "Shared", "--type", "library", "--lang", "java",
                     "--no-github", "--system", "acme/x-gitops", "--skip-tasks", "--org", "acme", "--dir", str(tmp_path)])
    assert rc == 0
    assert _urls(tmp_path / "shared-utils")[3] == "https://git.example.com/_registry/maven/acme/shared-utils"


def _git_repo(path: Path, origin: str, answers: str) -> Path:
    path.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(["git", "remote", "add", "origin", origin], cwd=path, check=True)
    (path / ".copier-answers.yml").write_text(answers)
    return path


@pytest.mark.parametrize("origin, answers, data, expected", [
    ("https://acme.ghe.com/acme/lib.git", "github_org: acme\n", [], ["github_host=acme.ghe.com"]),
    ("git@github.com:acme/lib.git", "github_org: acme\n", [], []),
    ("https://acme.ghe.com/acme/lib.git", "github_host: acme.ghe.com\n", [], []),
    ("https://acme.ghe.com/acme/lib.git", "github_org: acme\n", ["github_host=x.ghe.com"], []),
])
def test_platform_update_fills_the_host_of_an_older_repo(tmp_path, monkeypatch, origin, answers, data, expected):
    monkeypatch.delenv("GH_HOST", raising=False)
    repo = _git_repo(tmp_path / "lib", origin, answers)
    assert update.host_answer(repo, "library-java", data) == expected
    assert update.host_answer(repo, "service-python", []) == []


FAKE_MVN_FAILING = r'''#!/usr/bin/env bash
# fake mvn: a deploy fails with $DEPLOY_STATUS when set; everything else is the spec 217 fake
if [ -n "${DEPLOY_STATUS:-}" ] && [ "${*: -1}" = deploy ]; then
  echo "mvn $*" >> "$TOOL_LOG"
  echo "[ERROR] Failed to deploy artifacts: Could not transfer artifact x:y:pom:1.0.0 from/to github: status code: $DEPLOY_STATUS, reason phrase: Nope ($DEPLOY_STATUS)"
  exit 1
fi
exec python3 "$(dirname "$0")/mvn-217" "$@"
'''

FAKE_GH = r'''#!/usr/bin/env bash
# fake gh: records each call with GH_HOST; no release exists yet
echo "gh GH_HOST=${GH_HOST:-} $*" >> "$TOOL_LOG"
[ "$1 $2" = "release view" ] && exit 1
exit 0
'''

FAKE_CURL = r'''#!/usr/bin/env bash
# fake curl: the already-published check finds nothing; the probe (-w) answers $PROBE_STATUS with a body
echo "curl $*" >> "$TOOL_LOG"
case "$*" in *"-w "*) ;; *) exit 22 ;; esac
out=""; prev=""
for a in "$@"; do [ "$prev" = "-o" ] && out="$a"; prev="$a"; done
printf 'This request could not be processed.' > "$out"
printf '%s' "${PROBE_STATUS:-404}"
'''


def _pom(registry: str) -> str:
    dm = (f"  <distributionManagement>\n    <repository>\n      <id>github</id>\n      <url>{registry}</url>\n    </repository>\n"
          "  </distributionManagement>\n") if registry else ""
    return ("<project xmlns=\"http://maven.apache.org/POM/4.0.0\">\n  <groupId>io.acme</groupId>\n  <artifactId>shared-utils</artifactId>\n"
            f"  <version>0.0.0-SNAPSHOT</version>\n{dm}</project>\n")


@pytest.fixture
def publish(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("mvn", FAKE_MVN_FAILING), ("mvn-217", FAKE_MVN), ("curl", FAKE_CURL), ("gh", FAKE_GH)):
        p = bin_dir / name
        p.write_text(with_prelude(body) if name != "mvn-217" else body)
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "tools.log"
    base = {k: v for k, v in os.environ.items() if k not in ("GITHUB_SERVER_URL", "GH_HOST")}
    env = {**base, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "TOOL_LOG": str(log), "MVN_STATE": str(tmp_path / "reg"),
           "GH_TOKEN": "tok", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

    def run(registry: str, origin: str, *args: str, **extra: str):
        repo = tmp_path / "shared-utils"
        if not repo.exists():
            (repo / "scripts").mkdir(parents=True)
            (repo / "scripts" / "publish.sh").write_bytes(SCRIPT.read_bytes())
            (repo / "pom.xml").write_text(_pom(registry))
            (repo / ".gitignore").write_text("target/\n")
            for cmd in (["init", "-q", "-b", "main"], ["remote", "add", "origin", origin], ["add", "-A"], ["commit", "-qm", "init"],
                        ["tag", "v1.0.0"]):
                subprocess.run(["git", *cmd], cwd=repo, env=env, check=True, capture_output=True)
        r = subprocess.run(["bash", "scripts/publish.sh", "v1.0.0", *args], cwd=repo, env={**env, **extra},
                           capture_output=True, text=True)
        r.calls = log.read_text().splitlines() if log.exists() else []
        return r

    return run


@pytest.mark.parametrize("registry, origin", [
    ("https://maven.pkg.github.com/acme/shared-utils", "git@github.com:acme/shared-utils.git"),
    ("https://git.example.com/_registry/maven/acme/shared-utils", "https://git.example.com/acme/shared-utils.git"),
    ("https://maven.git.example.com/acme/shared-utils", "ssh://git@git.example.com/acme/shared-utils.git"),
])
def test_the_host_s_own_registry_is_accepted(publish, registry, origin):
    r = publish(registry, origin, "--dry-run")
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().endswith(f"as io.acme:shared-utils:1.0.0 to {registry}")


def test_another_registry_is_refused_with_the_host_s_one(publish):
    r = publish("https://repo.example.com/maven", "https://git.example.com/acme/shared-utils.git", "--dry-run")
    assert r.returncode == 1
    assert "not to a GitHub Packages Maven registry" in r.stderr and "https://git.example.com/_registry/maven/<owner>/<repo>" in r.stderr
    assert not [c for c in r.calls if c.endswith(" package")]


def test_ci_refuses_the_registry_of_another_host_before_building(publish):
    r = publish("https://maven.pkg.github.com/acme/shared-utils", "https://git.example.com/acme/shared-utils.git",
                GITHUB_SERVER_URL="https://git.example.com")
    assert r.returncode == 1
    assert "the repo lives on git.example.com" in r.stderr
    assert not [c for c in r.calls if c.split()[-1] in ("package", "deploy")]


@pytest.mark.parametrize("registry", ["", "https://maven.pkg.github.com/acme/shared-utils", "https://maven.acme.ghe.com/acme/shared-utils"])
def test_a_ghe_com_dry_run_names_the_release_and_calls_no_registry(publish, registry):
    r = publish(registry, "https://acme.ghe.com/acme/shared-utils.git", "--dry-run", GH_TOKEN="")
    assert r.returncode == 0, r.stderr
    assert "has no GitHub Packages Maven registry" in r.stderr
    assert r.stdout.strip() == ("publish: would attach target/shared-utils-1.0.0.jar, target/shared-utils-1.0.0-sources.jar, "
                                "target/shared-utils-1.0.0-javadoc.jar and target/shared-utils-1.0.0.pom (io.acme:shared-utils:1.0.0) "
                                "to the GitHub release v1.0.0 on acme.ghe.com")
    assert not [c for c in r.calls if c.startswith(("curl", "gh")) or c.endswith(" deploy")]


def test_a_ghe_com_publish_attaches_the_jars_to_the_tag_s_release(publish):
    r = publish("", "https://acme.ghe.com/acme/shared-utils.git", GITHUB_SERVER_URL="https://acme.ghe.com")
    assert r.returncode == 0, r.stderr
    gh = [c for c in r.calls if c.startswith("gh ")]
    assert gh == ["gh GH_HOST=acme.ghe.com release view v1.0.0",
                  "gh GH_HOST=acme.ghe.com release create v1.0.0 --verify-tag --title v1.0.0 --generate-notes",
                  "gh GH_HOST=acme.ghe.com release upload v1.0.0 target/shared-utils-1.0.0.jar target/shared-utils-1.0.0-sources.jar "
                  "target/shared-utils-1.0.0-javadoc.jar target/shared-utils-1.0.0.pom --clobber"]
    assert not [c for c in r.calls if c.endswith(" deploy") or c.startswith("curl")]
    assert "attached io.acme:shared-utils:1.0.0" in r.stdout


@pytest.mark.parametrize("status, hint", [
    ("400", "the Maven registry may be off"),
    ("401", "does not accept the token"),
    ("403", "packages: write"),
])
def test_a_failed_deploy_prints_the_status_the_registry_s_answer_and_a_hint(publish, status, hint):
    reg = "https://git.example.com/_registry/maven/acme/shared-utils"
    r = publish(reg, "https://git.example.com/acme/shared-utils.git", DEPLOY_STATUS=status, PROBE_STATUS=status)
    assert r.returncode == 1
    assert f"the deploy to {reg} failed with HTTP {status}" in r.stderr
    assert f"answered HTTP {status}: This request could not be processed." in r.stderr
    assert hint in r.stderr
    assert "published io.acme" not in r.stdout


@pytest.mark.parametrize("template", ["library-typescript", "library-dotnet"])
def test_the_npm_and_nuget_scripts_stop_before_building_off_github_com(tmp_path, template):
    script = ROOT / "templates" / template / "scripts" / "publish.sh"
    env = {k: v for k, v in os.environ.items() if k != "GITHUB_SERVER_URL"}
    r = subprocess.run(["bash", str(script), "v1.0.0", "--dry-run"], cwd=tmp_path, capture_output=True, text=True,
                       env={**env, "GITHUB_SERVER_URL": "https://acme.ghe.com"})
    assert r.returncode == 1
    assert "the repo lives on acme.ghe.com" in r.stderr and "nothing was published" in r.stderr
