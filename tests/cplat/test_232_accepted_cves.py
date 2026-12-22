"""Spec 232 (#1224): a repo-owned list of reviewed, accepted vulnerabilities (`.trivyignore.yaml`) that both image scans
read, with an expiry at most 30 days ahead that fails the build when it passes; `release wait` and the prod evidence name
the accepted ids.

Seams: `ship.gh` (the ci run and its logs), `accepted.today`, `evidence.gh` and `evidence.today`.
"""
import base64
import datetime as dt
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import shapes
import yaml

import accepted
import cplat
import evidence
import ship
from changelog_support import changelog_entry
from structure import points_to
from trivy_fixtures import trivy_report as real_trivy_report

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "templates"
IMAGE_TEMPLATES = ["service-python", "service-java", "service-go", "service-typescript", "service-dotnet", "web-nextjs"]
SCRIPT = TEMPLATES / "service-python" / "scripts" / "accepted-cves.sh"
RELEASE = ROOT / "plugins" / "component" / "commands" / "release.md"
RELEASE_REL = "plugins/component/commands/release.md"
TODAY = dt.date(2026, 12, 5)
TS = "2026-12-04T14:30:00.0000000Z"
GOOD = """vulnerabilities:
  - id: CVE-2026-107494
    statement: libssl in the distroless base; the app does not use QUIC
    expired_at: 2026-12-20
    paths:
      - usr/lib/libssl.so.3
  - id: GHSA-abcd-efgh-ijkl
    statement: "dev-only tool in the image: not reachable"
    expired_at: 2027-01-04
"""
BAD = """vulnerabilities:
  - id: CVE-2026-107494
    statement: reviewed
    expired_at: 2026-12-05
  - id: CVE-2026-124709
    expired_at: 2026-12-10
  - id: CVE-2026-1
    statement: x
    expired_at: 2027-01-05
  - id: CVE-2026-55555
    statement: quoted date
    expired_at: "2026-12-10"
secrets: []
"""


def ci(template: str) -> dict:
    """The template's ci.yml as YAML (service-python escapes GitHub's `${{ }}` for Jinja)."""
    text = (TEMPLATES / template / ".github" / "workflows" / "ci.yml").read_text()
    return yaml.safe_load(shapes.drop_migrations(text.replace("${{ '{{' }}", "${{").replace("{{ '}}' }}", "}}")))


def step_index(steps: list[dict], pred) -> int:
    return next(i for i, s in enumerate(steps) if pred(s))


def is_check(s: dict) -> bool:
    return s.get("run", "").strip() == "bash scripts/accepted-cves.sh"


def is_vuln_scan(s: dict) -> bool:
    return "trivy-action" in s.get("uses", "") and (s.get("with") or {}).get("format") != "cyclonedx"


# ---------------- AC-232.1 / AC-232.2: the templates ----------------

@pytest.mark.parametrize("template", IMAGE_TEMPLATES)
def test_image_templates_ship_a_repo_owned_ignore_file_and_the_check_ac_232_1(template):
    t = TEMPLATES / template
    assert yaml.safe_load((t / ".trivyignore.yaml").read_text()) == {"vulnerabilities": []}
    assert ".trivyignore.yaml" in yaml.safe_load((t / "copier.yml").read_text())["_skip_if_exists"]
    assert (t / "scripts" / "accepted-cves.sh").read_bytes() == SCRIPT.read_bytes()
    assert "accepted-cves.sh" not in (t / "copier.yml").read_text()       # platform-owned: an update replaces it


@pytest.mark.parametrize("template", IMAGE_TEMPLATES)
def test_both_image_scans_read_the_list_after_checking_it_ac_232_2(template):
    jobs = ci(template)["jobs"]
    for name in ("docker", "release-image"):
        steps = jobs[name]["steps"]
        scan = step_index(steps, is_vuln_scan)
        assert step_index(steps, is_check) < scan, f"{template} {name}: the check runs before the scan"
        assert steps[scan]["with"]["trivyignores"] == ".trivyignore.yaml"
        assert "if" not in steps[step_index(steps, is_check)]        # pull requests are checked too
    rel = jobs["release-image"]["steps"]
    co = rel[step_index(rel, lambda s: s.get("uses", "").startswith("actions/checkout@"))]
    assert co["with"]["sparse-checkout"].split() == [".trivyignore.yaml", "scripts/accepted-cves.sh"]
    assert step_index(rel, lambda s: s.get("uses", "").startswith("actions/checkout@")) < step_index(rel, is_check)


def test_the_check_is_kept_identical_by_the_copy_sync_ac_232_1():
    r = subprocess.run(["python3", "-I", str(ROOT / "scripts" / "sync-template-copies.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "accepted-cves.sh" in (ROOT / "scripts" / "sync-template-copies.py").read_text()


def test_the_check_has_no_jinja_so_the_rendered_python_template_keeps_it_ac_232_1():
    text = SCRIPT.read_text() + (TEMPLATES / "service-python" / ".trivyignore.yaml").read_text()
    assert not any(tok in text for tok in ("{{", "{%", "{#"))


# ---------------- AC-232.3: scripts/accepted-cves.sh ----------------

def sh(tmp_path, text, today=TODAY, *, awk=None):
    f = tmp_path / ".trivyignore.yaml"
    if text is not None:
        f.write_text(text)
    env = {**os.environ, "ACCEPTED_CVES_TODAY": today.isoformat()}
    if awk:
        shim = tmp_path / "bin"
        shim.mkdir(exist_ok=True)
        (shim / "awk").symlink_to(awk)
        env["PATH"] = f"{shim}:{env['PATH']}"
    r = subprocess.run(["bash", str(SCRIPT)], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    return r.returncode, r.stdout.splitlines(), f


AWKS = sorted({p for p in (shutil.which("awk"), shutil.which("gawk"), shutil.which("mawk"), "/usr/bin/awk") if p and Path(p).is_file()})


@pytest.mark.parametrize("awk", AWKS)
def test_valid_entries_pass_and_are_listed_ac_232_3(tmp_path, awk):
    rc, out, _ = sh(tmp_path, GOOD, awk=awk)
    assert rc == 0, out
    assert out == ["accepted: CVE-2026-107494 (until 2026-12-20: libssl in the distroless base; the app does not use QUIC)",
                   "accepted: GHSA-abcd-efgh-ijkl (until 2027-01-04: dev-only tool in the image: not reachable)"]


@pytest.mark.parametrize("awk", AWKS)
def test_expired_unreasoned_and_too_long_entries_fail_the_build_ac_232_3(tmp_path, awk):
    rc, out, _ = sh(tmp_path, BAD, awk=awk)
    assert rc == 1
    bad = [ln for ln in out if ln.startswith("INVALID:")]
    assert any("CVE-2026-107494: expired on 2026-12-05" in ln for ln in bad)
    assert any("CVE-2026-124709: no statement" in ln for ln in bad)
    assert any("CVE-2026-1: id must be" in ln for ln in bad)
    assert any("CVE-2026-1: expired_at 2027-01-05 is more than 30 days ahead (latest 2027-01-04)" in ln for ln in bad)
    assert any("CVE-2026-55555: expired_at must be an unquoted date" in ln for ln in bad)
    assert any("`secrets:` is not supported" in ln for ln in bad)
    assert not [ln for ln in out if ln.startswith("accepted:")]


def test_an_entry_valid_today_fails_once_its_day_comes_ac_232_3(tmp_path):
    assert sh(tmp_path, GOOD, TODAY)[0] == 0
    rc, out, _ = sh(tmp_path, GOOD, dt.date(2026, 12, 20))
    assert rc == 1 and any("CVE-2026-107494: expired on 2026-12-20" in ln for ln in out)


def test_an_empty_or_missing_list_passes_ac_232_3(tmp_path):
    assert sh(tmp_path, "# nothing\nvulnerabilities: []\n")[0] == 0
    (tmp_path / ".trivyignore.yaml").unlink()
    rc, _, f = sh(tmp_path, None)
    assert rc == 0 and yaml.safe_load(f.read_text()) == {"vulnerabilities": []}


# ---------------- AC-232.4: cplat component release accepted (same rules) ----------------

def test_parse_applies_the_same_rules_as_the_ci_check_ac_232_4():
    ok, problems = accepted.parse(GOOD, TODAY)
    assert [e.id for e in ok] == ["CVE-2026-107494", "GHSA-abcd-efgh-ijkl"] and problems == []
    ok, problems = accepted.parse(BAD, TODAY)
    assert ok == [] and len(problems) == 6
    assert accepted.parse(None, TODAY) == ([], [])


def test_the_cplat_check_lists_and_refuses_ac_232_4(tmp_path, capsys):
    (tmp_path / ".trivyignore.yaml").write_text(GOOD)
    capsys.readouterr()
    assert cplat.main(["component", "release", "accepted", "--repo", str(tmp_path), "--today", "2026-12-05"]) == 0
    assert capsys.readouterr().out.splitlines()[0].startswith("accepted: CVE-2026-107494 (until 2026-12-20:")
    (tmp_path / ".trivyignore.yaml").write_text(BAD)
    assert cplat.main(["component", "release", "accepted", "--repo", str(tmp_path), "--today", "2026-12-05", "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is False and len(data["problems"]) == 6 and data["accepted"] == []


# ---------------- AC-232.5: release wait --commit ----------------

def trivy_report(rows):
    return real_trivy_report([("libssl3", cve, "HIGH") for cve in rows])


@pytest.fixture()
def world(tmp_path, monkeypatch):
    repo = tmp_path / "web"
    repo.mkdir()
    git = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    git("init", "-q", "-b", "main")
    git("remote", "add", "origin", "https://github.com/acme/web.git")
    w = {"report": real_trivy_report([])}

    def commit(text):
        if text is None:
            (repo / "README").write_text(str(len(w)))
            w[len(w)] = 1
        else:
            (repo / ".trivyignore.yaml").write_text(text)
        git("add", "-A")
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "c")
        return git("rev-parse", "HEAD")

    t = {"now": 100.0}
    monkeypatch.setattr("waits.now", lambda: t["now"])
    monkeypatch.setattr("waits.sleep", lambda s: t.__setitem__("now", t["now"] + s))
    monkeypatch.setattr(accepted, "today", lambda: TODAY)

    def gh(args, *, cwd, check=True):
        ship.GH_ERRORS[" ".join(args[:2])] = ""
        if args[:2] == ["run", "list"]:
            return json.dumps([{"databaseId": 42, "status": "completed", "conclusion": "success"}])
        if args[:2] == ["run", "download"]:
            out = Path(args[args.index("-D") + 1])
            out.mkdir(parents=True, exist_ok=True)
            (out / "image-scan-amd64.json").write_text(json.dumps(w["report"]))
            return ""
        if args[:2] == ["run", "view"]:
            return json.dumps({"url": "https://github.com/acme/web/actions/runs/42", "jobs": [
                {"databaseId": 7, "name": "docker (amd64, ubuntu-latest)", "conclusion": "success"}]})
        if args[:1] == ["api"] and "/artifacts" in args[1]:
            return json.dumps({"artifacts": [{"name": "image-scan-amd64", "expired": False}]})
        return ""
    monkeypatch.setattr(ship, "gh", gh)
    return repo, w, commit


def wait(capsys, repo, sha):
    capsys.readouterr()
    rc = cplat.main(["component", "release", "wait", "--repo", str(repo), "--commit", sha])
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"Commit: {sha}"
    return rc, out[1:]


def test_accepted_findings_do_not_block_and_are_named_ac_232_5(world, capsys):
    repo, w, commit = world
    sha = commit(GOOD)
    w["report"] = trivy_report(["CVE-2026-107494"])
    rc, out = wait(capsys, repo, sha)
    assert rc == 0 and out[0].startswith("GREEN:")
    assert out[1].startswith("ACCEPTED: CVE-2026-107494 (until 2026-12-20: ") and "GHSA-abcd-efgh-ijkl" in out[1]
    assert out[1].endswith("(reviewed in .trivyignore.yaml; not blocking)")


def test_a_finding_that_is_not_accepted_still_refuses_the_tag_ac_232_5(world, capsys):
    repo, w, commit = world
    sha = commit(GOOD)
    w["report"] = trivy_report(["CVE-2026-107494", "CVE-2026-124709"])
    rc, out = wait(capsys, repo, sha)
    assert rc == 1 and out[0].startswith("RED:") and "CVE-2026-124709" in out[0] and "CVE-2026-107494" not in out[0]
    assert ".trivyignore.yaml" in out[-1] and "30 days" in out[-1]


def test_an_expired_entry_refuses_the_tag_before_the_scan_is_read_ac_232_5(world, capsys):
    repo, w, commit = world
    sha = commit(BAD)
    rc, out = wait(capsys, repo, sha)
    assert rc == 1 and out[0].startswith("RED: .trivyignore.yaml on") and "do not tag" in out[0]
    assert any("CVE-2026-107494: expired on 2026-12-05" in ln for ln in out)
    assert "No tag is pushed" in out[-1]


def test_a_commit_without_the_file_is_unchanged_ac_232_5(world, capsys):
    repo, w, commit = world
    sha = commit(None)
    rc, out = wait(capsys, repo, sha)
    assert rc == 0 and out == [f"GREEN: main's ci run 42 on {sha} passed; its image can be tagged"]


# ---------------- AC-232.6: the release notes ----------------

def test_the_release_brief_puts_the_accepted_line_in_the_changelog_ac_232_6():
    text = RELEASE.read_text()
    phase6 = text.split("## Phase 6")[1].split("## Phase 7")[0]
    assert "### Accepted vulnerabilities" in phase6 and "`ACCEPTED:`" in phase6
    assert points_to(RELEASE_REL, "cplat component release")


# ---------------- AC-232.7: the prod evidence ----------------

class Gh:
    def __init__(self, files):
        self.files, self.calls = files, []

    def __call__(self, args):
        self.calls.append(args)
        path = args[1]
        if "/contents/" in path:
            ref = path.split("?ref=")[1]
            if ref not in self.files:
                raise evidence.PlatformError("gh: Not Found (HTTP 404)")
            if self.files[ref] is Exception:
                raise evidence.PlatformError("gh: HTTP 502")
            return base64.b64encode(self.files[ref].encode()).decode() + "\n"
        raise AssertionError(args)


def test_evidence_lists_the_accepted_ids_at_the_evidence_commit_ac_232_7(monkeypatch):
    monkeypatch.setattr(evidence, "today", lambda: TODAY)
    g = Gh({"abc": GOOD, "old": BAD})
    monkeypatch.setattr(evidence, "gh", g)
    entries, problems, err = evidence._accepted("acme/web", "abc")
    assert [e["id"] for e in entries] == ["CVE-2026-107494", "GHSA-abcd-efgh-ijkl"] and problems == [] and err is None
    assert g.calls[0][1] == "repos/acme/web/contents/.trivyignore.yaml?ref=abc"
    ev = evidence.Evidence(service="web", version="v0.1.1", accepted=entries)
    line = next(ln for ln in ev.lines() if "accepted vulnerabilities" in ln)
    assert line.startswith("- accepted vulnerabilities (.trivyignore.yaml, reviewed, not blocking): CVE-2026-107494 (until 2026-12-20: ")
    assert ev.data()["accepted"] == entries
    entries, problems, _ = evidence._accepted("acme/web", "old")
    ev = evidence.Evidence(service="web", version="v0.1.0", accepted=entries, accepted_problems=problems)
    assert sum(ln.startswith("- WARNING: accepted vulnerability no longer valid:") for ln in ev.lines()) == 6


def test_evidence_without_the_file_or_unreadable_adds_no_line_and_never_raises_ac_232_7(monkeypatch):
    monkeypatch.setattr(evidence, "gh", Gh({"bad": Exception}))
    assert evidence._accepted("acme/web", "none") == ([], [], None)
    entries, problems, err = evidence._accepted("acme/web", "bad")
    assert entries == [] and "HTTP 502" in err
    assert not [ln for ln in evidence.Evidence(service="web", version="v1.0.0").lines() if "accepted" in ln]


# ---------------- AC-232.8: docs ----------------

def test_docs_and_template_guides_name_the_list_ac_232_8():
    assert "scripts/accepted-cves.sh" in (ROOT / "docs" / "templates.md").read_text()
    for t in IMAGE_TEMPLATES:
        guide = next((TEMPLATES / t).glob("CLAUDE.md*"))
        assert ".trivyignore.yaml" in guide.read_text(), t
    assert changelog_entry(re.compile(r"spec 232.*\.trivyignore\.yaml", re.S), fragment="1224-*.added.md")
