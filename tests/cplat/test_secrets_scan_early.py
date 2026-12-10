"""The secrets scan finds a hit where it was written (journeys 38–40, proposal P2): `cplat validate run` still runs the repo's
`secrets-scan` after a red check, `cplat spec mutate --write` scans before verification.md is committed, and the template
`secrets-baseline` recipe stages the baseline and prints what it added. Fake `devbox` / `detect-secrets` on PATH; no network."""
import json
import os
import stat
import subprocess
from types import SimpleNamespace

import pytest

import mutation
import spec
from test_152_mutation import passing_when
from test_152_mutation import repo  # noqa: F401  (fixture)
from test_ci_gates import recipe
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures)
from test_spec_driven import IDS
from test_validate import DEVBOX, calls, env, section, vrun, write  # noqa: F401  (env is a fixture)
from waiting import with_prelude

RED_TEST_AND_SCAN = "run [ts]e[sc]"   # matches `run test-fast` and `run secrets-scan` (not `run security`)


def with_secrets_scan(env):
    scripts = {**DEVBOX["shell"]["scripts"], "secrets-scan": "detect-secrets-hook --baseline .secrets.baseline.json"}
    write(env.repo, {"devbox.json": json.dumps({"shell": {"scripts": scripts}})})


def test_a_red_test_still_runs_the_secrets_scan_and_reports_a_hit(env, capsys):
    """A task whose acceptance tests stay red until a later task lands still gets its secrets scanned."""
    with_secrets_scan(env)
    env.mp.setenv("DEVBOX_FAIL", RED_TEST_AND_SCAN)
    assert vrun() == 1
    out = capsys.readouterr().out
    ran = calls(env)
    assert "run secrets-scan" in ran and "run security" not in ran
    assert "FAILED (exit 1): secrets-scan" in out and "devbox run secrets-baseline" in out
    sec = next(c for c in section(env)["checks"] if c["name"] == "security")
    assert sec["decision"] == "not started" and "secrets-scan ran anyway: failed" in sec["reason"]


def test_a_clean_scan_after_a_red_test_says_ok_and_the_run_stays_red(env, capsys):
    with_secrets_scan(env)
    env.mp.setenv("DEVBOX_FAIL", "run test")
    assert vrun() == 1
    assert "ok: secrets-scan" in capsys.readouterr().out
    assert "run secrets-scan" in calls(env)


def test_no_scan_without_the_recipe_or_when_security_itself_ran(env, capsys):
    env.mp.setenv("DEVBOX_FAIL", "run test")
    assert vrun() == 1                       # the fixture's devbox.json has no secrets-scan recipe
    assert not any("secrets-scan" in c for c in calls(env))
    with_secrets_scan(env)
    env.mp.setenv("DEVBOX_FAIL", "run security")
    assert vrun() == 1                       # security was red itself: it is not `not started`, nothing runs twice
    assert not any("secrets-scan" in c for c in calls(env))


def test_only_the_type_and_location_lines_of_the_scan_reach_the_terminal(env, capsys):
    """A recipe (changed by the repo, say) that prints a value line: only `Secret Type:` / `Location:` and the count are shown."""
    with_secrets_scan(env)
    fake = env.tmp / "bin" / "devbox"
    fake.write_text(with_prelude(f'#!/bin/sh\necho "$@" >> "{env.log}"\ncase "$*" in\n'
                                 '  *"run test-fast"*) exit 1 ;;\n'
                                 '  *"run secrets-scan"*) echo "password=hunter2"; echo "Secret Type: Secret Keyword";'
                                 ' echo "Location:    tests/test_db.py:3"; exit 1 ;;\nesac\nexit 0\n'))
    assert vrun() == 1
    out = capsys.readouterr().out
    assert "hunter2" not in out
    assert "1 hit(s):" in out and "Secret Type: Secret Keyword" in out and "Location:    tests/test_db.py:3" in out
    assert "log:" in out and "devbox run secrets-baseline" in out


# ---------------- verification.md ----------------

@pytest.fixture()
def scanned(repo, tmp_path, monkeypatch):  # noqa: F811
    """The spec 152 repo with a secrets-scan recipe and a fake devbox whose scan fails on a tracked file holding `pass@localhost`."""
    (repo / "devbox.json").write_text(json.dumps({"shell": {"scripts": {"secrets-scan": "detect-secrets-hook"}}}))
    bin_ = tmp_path / "fakebin"
    bin_.mkdir()
    fake = bin_ / "devbox"
    fake.write_text(with_prelude('#!/bin/sh\n[ "$2" = secrets-scan ] || exit 0\n'
                                 'if git ls-files -z | xargs -0 grep -q "pass@localhost"; then\n'
                                 '  echo "password=hunter2"\n  printf "Secret Type: \\033[1mBasic Auth Credentials\\033[0m\\n"\n'
                                 '  echo "Location:    docs/specs/x/verification.md:5"\n  exit 1\nfi\nexit 0\n'))
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(mutation, "run_tests", passing_when((30, True)))
    return SimpleNamespace(repo=repo, vfile=spec.find(repo, "007").dir / "verification.md")


def test_mutate_write_scans_a_new_verification_md_before_its_commit(scanned, capsys):
    scanned.vfile.write_text("# Verification\n\n**Result:** pass\n\nRan against postgresql://user:pass@localhost/db\n")
    assert spec.main(["--repo", str(scanned.repo), "mutate", "007", "--base", "main", "--write"]) == 1
    out = capsys.readouterr().out
    assert "FAILED (exit 1): secrets-scan before docs/specs/" in out and "verification.md" in out
    assert mutation.HEADING in scanned.vfile.read_text()          # the report is still written
    assert "1 hit(s):" in out and "Secret Type: Basic Auth Credentials" in out
    assert "Location:    docs/specs/x/verification.md:5" in out
    assert "hunter2" not in out                                     # no other line of the scan output reaches the terminal


def test_mutate_write_exits_0_when_verification_md_is_clean(scanned, capsys):
    scanned.vfile.write_text("# Verification\n\n**Result:** pass\n\nRan against the local database\n")
    assert spec.main(["--repo", str(scanned.repo), "mutate", "007", "--base", "main", "--write"]) == 0
    assert "secrets-scan" not in capsys.readouterr().out


# ---------------- the template recipe ----------------

FAKE_SCAN = """#!/bin/sh
# fake detect-secrets: `scan --baseline F ...` records one hit in tests/test_db.py line 3
[ "$1" = scan ] && [ "$2" = --baseline ] || exit 0
cat > "$3" <<'EOF'
{"filters_used": [{"path": "detect_secrets.filters.allowlist.is_line_allowlisted"}],
 "results": {
  "tests/test_db.py": [
   {
    "type": "Basic Auth Credentials",
    "filename": "tests/test_db.py",
    "hashed_secret": "x",
    "is_verified": false,
    "line_number": 3
   }
  ]
 }
}
EOF
"""


@pytest.mark.parametrize("shape", IDS)
def test_secrets_baseline_stages_the_baseline_and_prints_what_it_added(shape, tmp_path):
    cmd = json.loads(f'"{recipe(shape, "secrets-baseline")}"')
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    fake = bin_ / "detect-secrets"
    fake.write_text(with_prelude(FAKE_SCAN))
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    work = tmp_path / "r"
    work.mkdir()
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*git, "init", "-q"], cwd=work, check=True)
    (work / ".secrets.baseline.json").write_text('{"filters_used": [{"path": "is_line_allowlisted"}], "results": {}}\n')
    subprocess.run([*git, "add", "-A"], cwd=work, check=True)
    subprocess.run([*git, "commit", "-qm", "i"], cwd=work, check=True)
    envv = {**os.environ, "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}"}
    p = subprocess.run(["sh", "-c", cmd], cwd=work, env=envv, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert "tests/test_db.py:3 (Basic Auth Credentials)" in p.stdout
    staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=work, capture_output=True, text=True).stdout
    assert ".secrets.baseline.json" in staged.split()
