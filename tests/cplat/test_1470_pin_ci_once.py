"""#1470: a pin PR (pin-dev, pin-staging) runs CI once.

Journey 46: on a public gitops repo whose main requires status checks, a pin PR ran CI three times (the workflow's own ci job, a
dispatched ci.yml after the refused merge, the approved held PR runs). Now the pin job reads main's required checks; when there
are some, the ci job is skipped, the pin job starts the PR's checks once (approves its held runs on a public repo, dispatches
ci.yml on a private one) and the merge job waits for exactly those checks, then merges. Without required checks the workflow
runs ci.yml itself and merges as before.

Seam: the `run` scripts of the workflow steps, run with bash and a fake `gh` (logs every call, answers by a scenario file) and a
fake `sleep` on PATH; the job graph (`needs`, `if`) is read from the workflow.
"""
import json
import os
import stat
import subprocess
import sys

import pytest
import yaml

import core
from waiting import with_prelude

WORKFLOWS = core.PLATFORM_ROOT / "templates" / "system" / ".github" / "workflows"
NAMES = ["pin-dev.yml", "pin-staging.yml"]
PR = "https://github.com/acme/shop-gitops/pull/21"
REQUIRED = "quality (render-check + kustomize build + kubeconform + labels)\nsecurity (detect-secrets)"

# The scenario (JSON in $GH_SCENARIO) answers by the first matching key; a list answers call by call (the last one repeats).
FAKE_GH = f"""#!{sys.executable}
import json, os, sys
a = sys.argv[1:]
open(os.environ["GH_LOG"], "a").write(json.dumps(a) + "\\n")
sc = json.load(open(os.environ["GH_SCENARIO"]))
line = " ".join(a)
for key, answer in sc.items():
    if key in line:
        if isinstance(answer, list):
            n = os.environ["GH_LOG"] + "." + str(list(sc).index(key))   # a stable name: hash() differs per process
            i = int(open(n).read()) if os.path.exists(n) else 0
            open(n, "w").write(str(i + 1))
            answer = answer[min(i, len(answer) - 1)]
        if answer is not None:
            print(answer)
        break
sys.exit(0)
"""


def workflow(name):
    return yaml.safe_load((WORKFLOWS / name).read_text())


def step(name, job, sid=None, title=None):
    for s in workflow(name)["jobs"][job]["steps"]:
        if (sid and s.get("id") == sid) or (title and title in s.get("name", "")):
            return s
    raise AssertionError(f"no step {sid or title} in {name} {job}")


@pytest.fixture()
def fake(tmp_path):
    b = tmp_path / "bin"
    b.mkdir()
    for name, body in (("gh", FAKE_GH), ("sleep", "#!/bin/sh\nexit 0\n")):
        (b / name).write_text(with_prelude(body))
        (b / name).chmod((b / name).stat().st_mode | stat.S_IEXEC)

    def run(script, scenario, **env):
        log, sc, out = tmp_path / "gh.log", tmp_path / "scenario.json", tmp_path / "out.txt"
        for f in tmp_path.glob("gh.log*"):
            f.unlink()
        log.write_text("")
        out.write_text("")
        sc.write_text(json.dumps(scenario))
        full = {**os.environ, "PATH": f"{b}{os.pathsep}{os.environ['PATH']}", "GH_TOKEN": "t", "GH_REPO": "acme/shop-gitops",
                "GH_LOG": str(log), "GH_SCENARIO": str(sc), "GITHUB_OUTPUT": str(out), "PR": PR, "BRANCH": "pin/dev-shop-api-0123456",
                "PREVIOUS": "sha-old", "RUN_URL": "https://github.com/acme/shop-gitops/actions/runs/9", **env}
        p = subprocess.run(["bash", "-c", script], cwd=tmp_path, env=full, capture_output=True, text=True, timeout=60)
        calls = [json.loads(ln) for ln in log.read_text().splitlines() if ln.strip()]
        return p, calls, out.read_text()
    return run


def detection(name):
    """The lines of the pin step that read main's required checks and write the `required` output."""
    script = step(name, "pin", sid="pin")["run"]
    start = script.index("required=$(")
    end = script.index('>> "$GITHUB_OUTPUT"', start) + len('>> "$GITHUB_OUTPUT"')
    return "set -euo pipefail\nbranch=pin/dev-shop-api-0123456 url=$PR old=sha-old\n" + script[start:end]


def output(text, key):
    lines = text.splitlines()
    i = lines.index(f"{key}<<REQUIRED_EOF")
    return lines[i + 1:lines.index("REQUIRED_EOF", i)]


@pytest.mark.parametrize("name", NAMES)
def test_the_pin_job_reports_mains_required_checks_from_protection_and_rulesets(name, fake):
    p, calls, out = fake(detection(name), {
        "rules/branches/main": "ci-extra\nsecurity (detect-secrets)",
        "branches/main": "security (detect-secrets)\nquality (render-check + kustomize build + kubeconform + labels)"})
    assert p.returncode == 0, p.stderr
    assert output(out, "required") == ["ci-extra", "quality (render-check + kustomize build + kubeconform + labels)",
                                       "security (detect-secrets)"]


@pytest.mark.parametrize("name", NAMES)
def test_without_required_checks_the_output_is_empty_even_when_github_does_not_answer(name, fake, tmp_path):
    p, _, out = fake(detection(name), {})
    assert p.returncode == 0, p.stderr
    assert output(out, "required") == []
    failing = tmp_path / "bin" / "gh"
    failing.write_text(with_prelude("#!/bin/sh\nexit 1\n"))
    p, _, out = fake(detection(name), {})
    assert p.returncode == 0, p.stderr
    assert output(out, "required") == []


@pytest.mark.parametrize("name", NAMES)
def test_ci_runs_in_the_workflow_only_when_main_requires_no_pr_checks(name):
    wf = workflow(name)
    jobs = wf["jobs"]
    assert jobs["pin"]["outputs"]["required"] == "${{ steps.pin.outputs.required }}"
    assert "needs.pin.outputs.required == ''" in jobs["ci"]["if"] and jobs["ci"]["uses"] == "./.github/workflows/ci.yml"
    titles = [s.get("name", "") for s in jobs["pin"]["steps"]]
    start = next(i for i, t in enumerate(titles) if "Start the PR's required checks" in t)
    assert start == next(i for i, s in enumerate(jobs["pin"]["steps"]) if s.get("id") == "pin") + 1   # right after the PR opens
    assert jobs["pin"]["steps"][start]["if"] == "steps.pin.outputs.required != ''"
    assert jobs["merge"]["needs"] == ["pin", "ci"]
    merge = jobs["merge"]["steps"][0]
    assert merge["env"]["REQUIRED"] == "${{ needs.pin.outputs.required }}"
    assert "gh workflow run" not in merge["run"]                       # no second CI from the merge job


def held_runs_scenario(private):
    return {"--jq .private": "true" if private else "false", "pr view": "abc123",
            '.conclusion == "action_required"': ["11\n12", ""],     # two held runs, then none
            '.name == "ci" and': "22", "runs/22/jobs": "3"}


@pytest.mark.parametrize("name", NAMES)
def test_on_a_public_repo_the_held_pr_runs_are_approved_and_no_ci_is_dispatched(name, fake):
    p, calls, _ = fake(step(name, "pin", title="Start the PR's required checks")["run"], held_runs_scenario(private=False))
    assert p.returncode == 0, p.stderr
    approved = [c[-1] for c in calls if c[:3] == ["api", "-X", "POST"]]
    assert approved == ["repos/acme/shop-gitops/actions/runs/11/approve", "repos/acme/shop-gitops/actions/runs/12/approve"]
    assert not any(c[:2] == ["workflow", "run"] for c in calls)
    assert not any(c[:2] == ["pr", "merge"] for c in calls)


@pytest.mark.parametrize("name", NAMES)
def test_on_a_private_repo_the_held_pr_runs_are_approved_too_1895(name, fake):
    p, calls, _ = fake(step(name, "pin", title="Start the PR's required checks")["run"], held_runs_scenario(private=True))
    assert p.returncode == 0, p.stderr
    approved = [c[-1] for c in calls if c[:3] == ["api", "-X", "POST"]]
    assert approved == ["repos/acme/shop-gitops/actions/runs/11/approve", "repos/acme/shop-gitops/actions/runs/12/approve"]
    assert not any(c[:2] == ["workflow", "run"] for c in calls)


@pytest.mark.parametrize("name", NAMES)
def test_a_run_that_cannot_be_approved_ends_red_with_a_comment_1895(name, fake):
    scenario = held_runs_scenario(private=True)
    scenario["-X POST"] = None
    p, calls, _ = fake("gh() { if [ \"$1 $2\" = 'api -X' ]; then command gh \"$@\" >/dev/null; return 1; fi; command gh \"$@\"; }\n"
                       + step(name, "pin", title="Start the PR's required checks")["run"], scenario,
                       RUN_URL="https://github.com/acme/shop-gitops/actions/runs/9")
    assert p.returncode == 1
    comment = next(c for c in calls if c[:2] == ["pr", "comment"])
    assert "refused to approve" in comment[-1] and "Checks tab" in comment[-1]
    assert "::error::" in p.stdout


@pytest.mark.parametrize("name", NAMES)
def test_both_workflows_may_read_checks_and_statuses_1895(name):
    perms = workflow(name)["permissions"]
    assert perms["checks"] == "read" and perms["statuses"] == "read" and perms["actions"] == "write"


@pytest.mark.parametrize("name", NAMES)
def test_a_pr_without_any_check_ends_red_after_about_3_minutes_1895(name, fake):
    p, calls, _ = fake(merge_script(name), {"pr checks": None}, REQUIRED=REQUIRED, PIN_RESULT="success", CI_RESULT="skipped")
    assert p.returncode == 1
    assert len([c for c in calls if c[:2] == ["pr", "checks"]]) < 60   # not the 30 min of 180 polls
    assert not merges(calls)
    comment = next(c for c in calls if c[:2] == ["pr", "comment"])
    assert "no checks" in comment[-1] and "approve" in comment[-1]


def merge_script(name):
    return step(name, "merge", title="Merge")["run"]


def merges(calls):
    return [c for c in calls if c[:2] == ["pr", "merge"]]


@pytest.mark.parametrize("name", NAMES)
def test_with_required_checks_the_merge_waits_for_them_then_merges_once(name, fake):  # AC-065.3
    pending = "pending\tquality (render-check + kustomize build + kubeconform + labels)"
    green = "pass\tquality (render-check + kustomize build + kubeconform + labels)\nskipping\tsecurity (detect-secrets)\npass\tspecs"
    p, calls, _ = fake(merge_script(name), {"pr checks": [pending, green]}, REQUIRED=REQUIRED, PIN_RESULT="success",
                       CI_RESULT="skipped")
    assert p.returncode == 0, p.stderr
    assert len([c for c in calls if c[:2] == ["pr", "checks"]]) == 2
    assert merges(calls) == [["pr", "merge", PR, "--squash", "--delete-branch"]]
    assert not any(c[:2] == ["workflow", "run"] for c in calls)


@pytest.mark.parametrize("name", NAMES)
def test_a_missing_required_check_is_waited_for_not_taken_as_green(name, fake):
    only_one = "pass\tquality (render-check + kustomize build + kubeconform + labels)"
    both = only_one + "\npass\tsecurity (detect-secrets)"
    p, calls, _ = fake(merge_script(name), {"pr checks": [only_one, only_one, both]}, REQUIRED=REQUIRED, PIN_RESULT="success",
                       CI_RESULT="skipped")
    assert p.returncode == 0, p.stderr
    assert len([c for c in calls if c[:2] == ["pr", "checks"]]) == 3
    assert merges(calls) == [["pr", "merge", PR, "--squash", "--delete-branch"]]


@pytest.mark.parametrize("name", NAMES)
def test_a_failed_required_check_leaves_the_pr_open_with_a_comment(name, fake):  # AC-065.2
    red = "fail\tquality (render-check + kustomize build + kubeconform + labels)\npass\tsecurity (detect-secrets)"
    p, calls, _ = fake(merge_script(name), {"pr checks": red}, REQUIRED=REQUIRED, PIN_RESULT="success", CI_RESULT="skipped")
    assert p.returncode == 1
    assert not merges(calls)
    comment = next(c for c in calls if c[:2] == ["pr", "comment"])
    assert "actions/runs/9" in comment[-1]
    assert "::error::" in p.stdout


@pytest.mark.parametrize("name", NAMES)
def test_a_failed_pin_job_does_not_wait_for_checks_it_never_started(name, fake):
    p, calls, _ = fake(merge_script(name), {}, REQUIRED=REQUIRED, PIN_RESULT="failure", CI_RESULT="skipped")
    assert p.returncode == 1
    assert not merges(calls) and not any(c[:2] == ["pr", "checks"] for c in calls)


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("ci, code", [("success", 0), ("failure", 1), ("cancelled", 1)])
def test_without_required_checks_the_workflows_own_ci_gates_the_merge(name, fake, ci, code):  # AC-065.2
    p, calls, _ = fake(merge_script(name), {}, REQUIRED="", PIN_RESULT="success", CI_RESULT=ci)
    assert p.returncode == code, p.stderr
    assert merges(calls) == ([["pr", "merge", PR, "--squash", "--delete-branch"]] if code == 0 else [])
    assert not any(c[:2] == ["pr", "checks"] for c in calls)
    assert any(c[:2] == ["pr", "comment"] for c in calls) == (code == 1)
