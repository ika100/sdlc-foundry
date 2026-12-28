"""Journey 50 (2026-12-17): GitHub answered every `gh pr create` with HTTP 500 for about 7 minutes and the person had to reply
three times. `core.run` now tries a `gh pr create` again after a 5xx or a network error, for up to PR_CREATE_RETRY_MAX_WAIT,
printing one line per wait; before each new try it looks up the open PR of the head branch, since a 5xx may have created it.
A 4xx is final.

`gh` is a fake: each `pr create` takes the next answer of FAKE_CREATE ("ok", "made500": creates the PR and still answers
HTTP 500, or an error text); `pr list` prints the PR once one was made. Every call is logged; waits go through `core.sleep`.
"""
import json
import os
import subprocess
import sys

import pytest

import core
import fleet
from waiting import with_prelude

URL = "https://github.com/acme/shop-api/pull/7"


@pytest.fixture()
def fake(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(with_prelude(f'''#!{sys.executable}
import json, os, sys
from pathlib import Path
tmp = Path({str(tmp_path)!r})
args = sys.argv[1:]
with open(tmp / "log", "a") as f:
    f.write(json.dumps({{"args": args, "stdin": sys.stdin.read() if "-" in args else None}}) + "\\n")
made = tmp / "made"
if args[:2] == ["pr", "list"]:
    print(made.read_text() if made.exists() else "")
    sys.exit(0)
if args[:2] == ["pr", "create"]:
    n = sum(1 for line in open(tmp / "log") if json.loads(line)["args"][:2] == ["pr", "create"])
    answers = os.environ["FAKE_CREATE"].split(",")
    a = answers[min(n, len(answers)) - 1]
    if a == "ok":
        made.write_text({URL!r})
        print({URL!r})
        sys.exit(0)
    if a == "made500":
        made.write_text({URL!r})
        a = "HTTP 500: Internal Server Error (https://api.github.com/graphql)"
    print(a, file=sys.stderr)
    sys.exit(1)
sys.exit(0)
'''))
    (bin_dir / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    slept = []
    monkeypatch.setattr(core, "sleep", slept.append)
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "feat/x", str(repo)], check=True)

    def calls():
        return [json.loads(line) for line in (tmp_path / "log").read_text().splitlines()]
    return repo, slept, calls


CREATE = ["gh", "pr", "create", "--base", "main", "--head", "feat/x", "--title", "t", "--body", "b"]


def creates(calls):
    return [c for c in calls() if c["args"][:2] == ["pr", "create"]]


def test_a_500_is_tried_again_with_one_line_per_wait(fake, monkeypatch, capsys):
    repo, slept, calls = fake
    monkeypatch.setenv("FAKE_CREATE", "HTTP 500: Internal Server Error,HTTP 502: Bad Gateway,ok")
    out = core.run(CREATE, cwd=repo)
    assert out.stdout.strip() == URL and slept == [10, 20] and len(creates(calls)) == 3
    lines = [ln for ln in capsys.readouterr().err.splitlines() if ln.startswith("`gh pr create`")]
    assert len(lines) == 2 and "HTTP 500" in lines[0] and "trying again in 10 s" in lines[0] and "of 10 min" in lines[0]


def test_a_500_that_created_the_pr_uses_it_instead_of_a_second_create(fake, monkeypatch):
    repo, slept, calls = fake
    monkeypatch.setenv("FAKE_CREATE", "made500,ok")
    out = core.run(CREATE, cwd=repo)
    assert out.returncode == 0 and out.stdout.strip() == URL
    assert len(creates(calls)) == 1 and slept == [10]
    look = [c["args"] for c in calls() if c["args"][:2] == ["pr", "list"]]
    assert look and look[0][look[0].index("--head") + 1] == "feat/x" and "open" in look[0]


def test_without_head_the_checked_out_branch_is_looked_up_and_repo_passed_on(fake, monkeypatch):
    repo, _, calls = fake
    monkeypatch.setenv("FAKE_CREATE", "made500")
    out = core.run(["gh", "pr", "create", "-R", "acme/shop-api", "--title", "t", "--body", "b"], cwd=repo)
    assert out.stdout.strip() == URL
    look = next(c["args"] for c in calls() if c["args"][:2] == ["pr", "list"])
    assert look[look.index("--head") + 1] == "feat/x" and look[look.index("-R") + 1] == "acme/shop-api"


@pytest.mark.parametrize("err", ["HTTP 422: Validation Failed (a pull request for branch feat/x already exists)",
                                 "HTTP 404: Not Found", "pull request create failed: GraphQL: No commits between main and feat/x"])
def test_a_4xx_or_other_refusal_is_final(fake, monkeypatch, err):
    repo, slept, calls = fake
    monkeypatch.setenv("FAKE_CREATE", err)
    with pytest.raises(core.PlatformError, match="failed"):
        core.run(CREATE, cwd=repo)
    assert slept == [] and len(creates(calls)) == 1


def test_a_lasting_500_gives_up_after_at_most_10_minutes(fake, monkeypatch):
    repo, slept, calls = fake
    monkeypatch.setenv("FAKE_CREATE", "HTTP 500: Internal Server Error")
    with pytest.raises(core.PlatformError, match="HTTP 500"):
        core.run(CREATE, cwd=repo)
    assert slept == [10, 20, 40] + [60] * 8 and sum(slept) <= core.PR_CREATE_RETRY_MAX_WAIT == 600
    assert len(creates(calls)) == len(slept) + 1


def test_a_dropped_network_is_tried_again(fake, monkeypatch):
    repo, slept, _ = fake
    monkeypatch.setenv("FAKE_CREATE", "Post https://api.github.com/graphql: dial tcp: lookup api.github.com: no such host,ok")
    assert core.run(CREATE, cwd=repo).stdout.strip() == URL and slept == [10]


def test_check_false_returns_the_last_failure_after_the_wait(fake, monkeypatch):
    repo, slept, _ = fake
    monkeypatch.setenv("FAKE_CREATE", "HTTP 503: Service Unavailable")
    out = core.run(CREATE, cwd=repo, check=False)
    assert out.returncode == 1 and "HTTP 503" in out.stderr and sum(slept) <= 600


def test_the_fleet_pr_create_retries_and_resends_its_body_on_stdin(fake, monkeypatch):
    repo, slept, calls = fake
    monkeypatch.setenv("FAKE_CREATE", "HTTP 500: Internal Server Error,ok")
    rc, out, _ = fleet.gh(["pr", "create", "-R", "acme/shop-api", "--head", "feat/x", "--title", "t", "--body-file", "-"],
                          cwd=repo, input="the body")
    assert rc == 0 and out.strip() == URL and slept == [10]
    assert [c["stdin"] for c in creates(calls)] == ["the body", "the body"]
