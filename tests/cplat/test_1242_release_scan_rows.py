"""#1242 and #1243 (journey 36): `cplat component release wait --commit` answered RED for clean image scans, because every
line of the scan step carries its name ("... fixable HIGH/CRITICAL vulnerabilities") and the step prints .trivyignore.yaml,
whose template example named a real CVE; and it answered NO RUN for a short SHA, because `gh run list --commit` matches only
the full SHA.

Seams: `ship.gh` (run list, run view --json jobs, run view --job --log, api commits) and the clock of `waits`. The logs are
real `gh run view --log` output of journey 36's docker jobs (tests/cplat/fixtures/trivy/).
"""
import json
import re
import subprocess
from pathlib import Path

import pytest

import cplat
import comprelease
import ship
from trivy_fixtures import TS, real_log

ROOT = Path(__file__).resolve().parents[2]
IMAGE_SHAPES = ("service-python", "service-java", "service-go", "service-typescript", "service-dotnet", "web-nextjs")


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def world(tmp_path, monkeypatch):
    repo = tmp_path / "api"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "remote", "add", "origin", "https://github.com/acme/api.git")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "feat: x")
    full = git(repo, "rev-parse", "HEAD")
    t = {"now": 100.0}
    monkeypatch.setattr("waits.now", lambda: t["now"])
    monkeypatch.setattr("waits.sleep", lambda s: t.__setitem__("now", t["now"] + s))
    w = {"full": full, "remote": {}, "logs": {"7": real_log("clean-scan-run-log.txt")}, "calls": []}

    def gh(args, *, cwd, check=True):
        w["calls"].append(args)
        ship.GH_ERRORS[" ".join(args[:2])] = ""
        if args[:2] == ["run", "list"]:          # GitHub matches --commit on the full SHA only
            known = {w["full"], *w["remote"].values()}
            return json.dumps([{"databaseId": 42, "status": "completed", "conclusion": "success"}]
                              if args[args.index("--commit") + 1] in known else [])
        if args[:2] == ["run", "view"] and "--job" in args:
            return w["logs"].get(args[args.index("--job") + 1], f"x\tBuild\t{TS} ok\n")
        if args[:2] == ["run", "view"]:
            return json.dumps({"jobs": [{"databaseId": 7, "name": "docker (amd64)", "conclusion": "success"}]})
        if args[:1] == ["api"]:
            prefix = args[1].rsplit("/", 1)[-1]
            hits = [s for s in {w["full"], *w["remote"].values()} if s.startswith(prefix)]
            if len(hits) == 1:
                return hits[0] + "\n"
            ship.GH_ERRORS["api " + args[1]] = "gh: No commit found for SHA: x (HTTP 422)"
            return ""
        return ""
    monkeypatch.setattr(ship, "gh", gh)
    return repo, w, t


def wait(capsys, repo, *args):
    capsys.readouterr()
    rc = cplat.main(["component", "release", "wait", "--repo", str(repo), *args])
    cap = capsys.readouterr()
    return rc, cap.out.splitlines(), cap.err


# ---------------- #1242: only Trivy's finding rows count ----------------

def test_a_clean_scan_that_prints_the_ignore_file_example_is_green(world, capsys):
    repo, w, _ = world
    w["logs"] = {"7": real_log("clean-scan-run-log.txt").replace("CVE-0000-00000", "CVE-2026-107494")}  # the v5.35.0 example
    rc, out, _ = wait(capsys, repo, "--commit", w["full"])
    assert rc == 0 and out[0].startswith("GREEN:")


def test_real_findings_are_read_from_the_table_including_a_merged_row():
    assert comprelease.scan_findings(real_log("findings-scan-run-log.txt")) == (2, ["CVE-2026-107494", "CVE-2026-124709"])
    assert comprelease.scan_findings(real_log("clean-scan-run-log.txt")) == (0, [])


def test_real_findings_still_refuse_the_tag(world, capsys):
    repo, w, _ = world
    w["logs"] = {"7": real_log("findings-scan-run-log.txt")}
    rc, out, _ = wait(capsys, repo, "--commit", w["full"])
    assert rc == 1 and out[0].startswith("RED:") and "CVE-2026-107494, CVE-2026-124709" in out[0]


def test_ids_outside_a_vulnerability_table_never_count():
    step = "docker (amd64)\tScan the image for fixable HIGH/CRITICAL vulnerabilities\t" + TS
    log = "\n".join(f"{step} {t}" for t in [
        "#   - id: CVE-2026-111111", "  - id: CVE-2026-222222   # HIGH", "CRITICAL: CVE-2026-333333 in a message",
        "│ libssl3 │ CVE-2026-444444 │ HIGH │ fixed │ 1 │ 2 │ x │"])            # a row without a table header
    assert comprelease.scan_findings(log) == (0, [])


def test_a_row_below_high_or_without_a_fixed_version_does_not_count():
    log = real_log("findings-scan-run-log.txt")
    assert comprelease.scan_findings(log.replace("│ HIGH     │", "│ MEDIUM   │"))[1] == []
    assert comprelease.scan_findings(log.replace("3.5.10-1~deb13u1 │", "                 │"))[1] == []


def test_template_examples_name_a_placeholder_that_is_no_real_cve():
    for shape in IMAGE_SHAPES:
        text = (ROOT / "templates" / shape / ".trivyignore.yaml").read_text(encoding="utf-8")
        ids = re.findall(r"CVE-\d{4}-\d+|GHSA(?:-[0-9a-z]{4}){3}", text)
        assert ids and all(i.startswith("CVE-0000-") for i in ids), (shape, ids)


def test_the_placeholder_example_entry_passes_the_check(tmp_path):
    text = (ROOT / "templates" / "service-python" / ".trivyignore.yaml").read_text(encoding="utf-8")
    entry = "\n".join(ln[2:] for ln in text.splitlines() if ln.startswith("#   ") or ln == "# vulnerabilities:")
    entry = re.sub(r"expired_at: \S+", "expired_at: 2026-12-20", entry)
    (tmp_path / ".trivyignore.yaml").write_text(entry + "\n")
    script = ROOT / "templates" / "service-python" / "scripts" / "accepted-cves.sh"
    r = subprocess.run(["bash", str(script), str(tmp_path / ".trivyignore.yaml")], capture_output=True, text=True, check=False,
                       env={"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "ACCEPTED_CVES_TODAY": "2026-12-05"})
    assert r.returncode == 0 and "accepted: CVE-0000-00000" in r.stdout, r.stdout + r.stderr


# ---------------- #1243: a short SHA finds the run ----------------

def test_a_short_sha_of_the_clone_finds_mains_green_run(world, capsys):
    repo, w, t = world
    rc, out, _ = wait(capsys, repo, "--commit", w["full"][:7])
    assert rc == 0 and out[0].startswith("GREEN:") and t["now"] == 100.0
    listed = next(c for c in w["calls"] if c[:2] == ["run", "list"])
    assert listed[listed.index("--commit") + 1] == w["full"]


def test_a_short_sha_only_github_knows_is_resolved_there(world, capsys):
    repo, w, _ = world
    w["remote"] = {"other": "7" * 40}
    rc, out, _ = wait(capsys, repo, "--commit", "7777777")
    assert rc == 0 and out[0].startswith("GREEN:")


def test_an_unknown_short_sha_is_refused_at_once(world, capsys):
    repo, w, t = world
    rc, _, err = wait(capsys, repo, "--commit", "abc1234")
    assert rc == 1 and "abc1234" in err and "full SHA" in err and t["now"] == 100.0
    assert not [c for c in w["calls"] if c[:2] == ["run", "list"]]


def test_something_that_is_no_sha_is_refused(world, capsys):
    repo, _, _ = world
    rc, _, err = wait(capsys, repo, "--commit", "main~1")
    assert rc == 1 and "not a commit SHA" in err


def test_an_ambiguous_short_sha_is_refused(world, capsys):
    repo, _, t = world
    stream = "".join(f"commit refs/heads/many\ncommitter t <t@example.com> {1700000000 + i} +0000\ndata 3\nc{i % 10}\n\n"
                     for i in range(2000))                 # one fast-import: enough commits for two to share 4 characters
    subprocess.run(["git", "fast-import", "--quiet"], cwd=repo, input=stream, text=True, check=True)
    seen: dict[str, str] = {}
    sha = next((s for s in git(repo, "rev-list", "many").splitlines() if seen.setdefault(s[:4], s) != s), "")
    assert sha, "no 4-character collision in 2000 commits"
    rc, _, err = wait(capsys, repo, "--commit", sha[:4])
    assert rc == 1 and "ambiguous" in err and t["now"] == 100.0
