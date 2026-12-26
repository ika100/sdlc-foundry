"""Spec 258 acceptance tests, `cplat component add|set` and the slash commands (AC-258.6).

Contract: design.md, section "cplat component add / set". The world is the one of the spec 114 command tests: a hand-built gitops-app
checkout with the real renderer and `gh` faked. A test names its criterion in a `# AC-258.n` comment."""
import os
import re
import subprocess

import pytest
import yaml

import cplat
import gitops
from system_fixtures import ROOT, files
from test_commands_114 import APP, commit, gitops5, render_check, run, sysdoc  # noqa: F401  (gitops5 is a fixture)

CRON = "0 3 * * *"
HTTP_KEYS = {"port", "probes", "expose", "metrics", "replicas"}


def call(*argv, capsys):
    """(exit code, stdout, stderr); an argument the command does not know (argparse exits 2) is code 2."""
    try:
        code = cplat.main([*map(str, argv)])
    except SystemExit as e:
        code = e.code
    cap = capsys.readouterr()
    return code, cap.out, cap.err


@pytest.fixture()
def scheduled(gitops5, capsys):
    """todo-api as a scheduled component, committed. The entry is written by hand: this fixture does not need the flags under test, and
    the overlay on disk is the Deployment's until the first command regenerates it."""
    assert call("component", "add", "todo-api", "--repo-dir", gitops5, capsys=capsys)[0] == 0
    doc = sysdoc(gitops5)
    entry = doc["components"]["todo-api"]
    for key in ("port", "probes", "metrics", "expose", "replicas"):
        entry.pop(key, None)
    entry["schedule"] = CRON
    (gitops5 / APP / "system.yaml").write_text(yaml.safe_dump(doc, sort_keys=False))
    commit(gitops5)
    return gitops5


# ---------------- add ----------------

def test_add_schedule_writes_the_schedule_and_no_http_keys_ac_258_6(gitops5, capsys):  # AC-258.6
    code, out, err = call("component", "add", "todo-api", "--schedule", CRON, "--repo-dir", gitops5, capsys=capsys)
    assert code == 0, err
    c = sysdoc(gitops5)["components"]["todo-api"]
    assert c["schedule"] == CRON and c["image"] == "ghcr.io/acme/todo-api" and c["instances"] == {"dev": {}}
    assert (c["type"], c["lang"]) == ("service", "java") and c["user"] == 65532
    assert not HTTP_KEYS & set(c) and "command" not in c


def test_add_schedule_renders_a_cronjob_and_no_deployment_ac_258_6(gitops5, capsys):  # AC-258.6
    assert call("component", "add", "todo-api", "--schedule", CRON, "--repo-dir", gitops5, capsys=capsys)[0] == 0
    dev = gitops5 / APP / "overlays/dev/todo-api"
    assert (dev / "cronjob.yaml").is_file() and not (dev / "deployment.yaml").exists() and not (dev / "service.yaml").exists()
    assert render_check(gitops5).returncode == 0
    assert "# the shop system (keep this comment)" in (gitops5 / APP / "system.yaml").read_text()


def test_add_command_is_split_into_arguments_ac_258_6(gitops5, capsys):  # AC-258.6
    code, _, err = call("component", "add", "todo-api", "--schedule", CRON, "--command", 'python -m report "two words" --all', "--repo-dir", gitops5, capsys=capsys)
    assert code == 0, err
    assert sysdoc(gitops5)["components"]["todo-api"]["command"] == ["python", "-m", "report", "two words", "--all"]
    assert (gitops5 / APP / "overlays/dev/todo-api/cronjob.yaml").is_file()


def test_add_dry_run_names_the_schedule_in_the_plan_ac_258_6(gitops5, capsys):  # AC-258.6
    before = files(gitops5)
    code, out, err = call("component", "add", "todo-api", "--schedule", CRON, "--dry-run", "--repo-dir", gitops5, capsys=capsys)
    assert code == 0, err
    assert f'add todo-api (service/java): schedule "{CRON}", image ghcr.io/acme/todo-api, instances ' in out
    assert files(gitops5) == before


@pytest.mark.parametrize("extra", [["--expose", "api"], ["--port", "9000"], ["--replicas", "2"], ["--provides", "feed"]])
def test_add_schedule_with_an_http_flag_is_refused_before_any_edit_ac_258_6(gitops5, capsys, extra):  # AC-258.6
    before = files(gitops5)
    code, _, err = call("component", "add", "todo-api", "--schedule", CRON, *extra, "--repo-dir", gitops5, capsys=capsys)
    assert code == 1 and "--schedule" in err and extra[0] in err, err
    assert files(gitops5) == before


def test_add_command_without_schedule_is_refused_ac_258_6(gitops5, capsys):  # AC-258.6
    before = files(gitops5)
    code, _, err = call("component", "add", "todo-api", "--command", "python -m report", "--repo-dir", gitops5, capsys=capsys)
    assert code == 1 and "--command" in err and "--schedule" in err, err
    assert files(gitops5) == before


def test_add_schedule_opens_one_pr_with_the_keys_and_no_port_ac_258_6(gitops5, monkeypatch, capsys):  # AC-258.6
    seen = []
    monkeypatch.setattr(gitops, "open_pr", lambda repo, branch, title, body: seen.append((branch, title, body)) or "https://github.com/acme/shop-gitops/pull/1")
    code, _, err = call("component", "add", "todo-api", "--schedule", CRON, "--command", "python -m report", "--pr", "--repo-dir", gitops5, capsys=capsys)
    assert code == 0, err
    [(branch, title, body)] = seen
    assert branch == "component/add-todo-api" and "todo-api" in title
    c = sysdoc(gitops5)["components"]["todo-api"]
    assert c["schedule"] == CRON and c["command"] == ["python", "-m", "report"] and not HTTP_KEYS & set(c)


def test_an_old_renderer_gets_the_update_hint_and_the_tree_is_restored_ac_258_6(gitops5, capsys):  # AC-258.6
    got = subprocess.run(["git", "show", "8866281b:templates/gitops-app/scripts/render.py"], cwd=ROOT, capture_output=True, text=True)
    if got.returncode != 0:
        if os.environ.get("CI"):
            pytest.fail("commit 8866281b is not available in this CI checkout: fetch full history")
        pytest.skip("commit 8866281b is not available in this checkout")
    (gitops5 / "scripts" / "render.py").write_text(got.stdout)
    commit(gitops5)
    before = files(gitops5)
    code, _, err = call("component", "add", "todo-api", "--schedule", CRON, "--repo-dir", gitops5, capsys=capsys)
    assert code == 1
    assert "the repo's render.py predates scheduled components: run /platform:update first" in err
    assert files(gitops5) == before, "a failed render restores the tree"


# ---------------- set ----------------

def test_set_schedule_replaces_the_components_schedule_ac_258_6(scheduled, capsys):  # AC-258.6
    code, _, err = call("component", "set", "todo-api", "--schedule", "30 4 * * 1-5", "--repo-dir", scheduled, capsys=capsys)
    assert code == 0, err
    assert sysdoc(scheduled)["components"]["todo-api"]["schedule"] == "30 4 * * 1-5"
    cj = yaml.safe_load((scheduled / APP / "overlays/dev/todo-api/cronjob.yaml").read_text())
    assert cj["spec"]["schedule"] == "30 4 * * 1-5"


def test_set_instance_suspend_writes_suspend_true_ac_258_6(scheduled, capsys):  # AC-258.6
    code, _, err = call("component", "set", "todo-api", "--instance", "dev", "--suspend", "--repo-dir", scheduled, capsys=capsys)
    assert code == 0, err
    assert sysdoc(scheduled)["components"]["todo-api"]["instances"]["dev"] == {"suspend": True}
    assert yaml.safe_load((scheduled / APP / "overlays/dev/todo-api/cronjob.yaml").read_text())["spec"]["suspend"] is True


def test_set_instance_resume_removes_the_key_ac_258_6(scheduled, capsys):  # AC-258.6
    assert call("component", "set", "todo-api", "--instance", "dev", "--suspend", "--repo-dir", scheduled, capsys=capsys)[0] == 0
    commit(scheduled)
    code, _, err = call("component", "set", "todo-api", "--instance", "dev", "--resume", "--repo-dir", scheduled, capsys=capsys)
    assert code == 0, err
    inst = sysdoc(scheduled)["components"]["todo-api"]["instances"]["dev"]
    assert "suspend" not in (inst or {})
    assert yaml.safe_load((scheduled / APP / "overlays/dev/todo-api/cronjob.yaml").read_text())["spec"]["suspend"] is False


def test_set_instance_suspend_of_an_instance_written_as_null_ac_258_6(scheduled, capsys):  # AC-258.6
    doc = sysdoc(scheduled)
    doc["components"]["todo-api"]["instances"]["dev"] = None
    (scheduled / APP / "system.yaml").write_text(yaml.safe_dump(doc, sort_keys=False))
    commit(scheduled)
    assert call("component", "set", "todo-api", "--instance", "dev", "--suspend", "--repo-dir", scheduled, capsys=capsys)[0] == 0
    assert sysdoc(scheduled)["components"]["todo-api"]["instances"]["dev"] == {"suspend": True}


def test_set_never_writes_port_probes_or_expose_for_a_scheduled_component_ac_258_6(scheduled, capsys):  # AC-258.6
    assert call("component", "set", "todo-api", "--schedule", "5 5 * * *", "--repo-dir", scheduled, capsys=capsys)[0] == 0
    assert not HTTP_KEYS & set(sysdoc(scheduled)["components"]["todo-api"])


@pytest.mark.parametrize("flag", ["--suspend", "--resume"])
def test_suspend_and_resume_need_an_instance_ac_258_6(scheduled, capsys, flag):  # AC-258.6
    before = files(scheduled)
    code, _, err = call("component", "set", "todo-api", flag, "--repo-dir", scheduled, capsys=capsys)
    assert code == 1
    assert "--suspend and --resume change one instance: component set todo-api --instance <env> --suspend" in err
    assert files(scheduled) == before


@pytest.mark.parametrize("flags", [["--suspend", "--resume"], ["--suspend", "--replicas", "2"], ["--resume", "--replicas", "2"]])
def test_an_instance_takes_exactly_one_of_replicas_suspend_and_resume_ac_258_6(scheduled, capsys, flags):  # AC-258.6
    before = files(scheduled)
    code, _, err = call("component", "set", "todo-api", "--instance", "dev", *flags, "--repo-dir", scheduled, capsys=capsys)
    assert code == 1 and "--instance" in err, err
    assert files(scheduled) == before


def test_suspend_of_a_component_without_a_schedule_restores_the_tree_ac_258_6(gitops5, capsys):  # AC-258.6
    assert call("component", "add", "todo-api", "--repo-dir", gitops5, capsys=capsys)[0] == 0
    commit(gitops5)
    before = files(gitops5)
    code, _, err = call("component", "set", "todo-api", "--instance", "dev", "--suspend", "--repo-dir", gitops5, capsys=capsys)
    assert code == 1 and "suspend needs schedule" in err, err
    assert files(gitops5) == before


def test_set_dry_run_names_the_change_ac_258_6(scheduled, capsys):  # AC-258.6
    before = files(scheduled)
    code, out, err = call("component", "set", "todo-api", "--instance", "dev", "--suspend", "--dry-run", "--repo-dir", scheduled, capsys=capsys)
    assert code == 0, err
    assert "suspend" in out
    assert files(scheduled) == before


# ---------------- the slash commands ----------------

def description(path) -> str:
    return re.search(r'(?m)^description:\s*"(.*)"\s*$', (ROOT / path).read_text()).group(1)


def test_the_add_command_passes_the_schedule_flags_ac_258_6():  # AC-258.6
    desc = description("plugins/component/commands/add.md")
    assert "--schedule" in desc and "--command" in desc


def test_the_set_command_passes_the_schedule_flags_ac_258_6():  # AC-258.6
    desc = description("plugins/component/commands/set.md")
    assert "--schedule" in desc and "--suspend" in desc and "--resume" in desc


# ---------------- one PR per change ----------------

@pytest.fixture()
def prs(monkeypatch):
    seen = []
    monkeypatch.setattr(gitops, "open_pr", lambda repo, branch, title, body: seen.append((branch, title, body)) or "https://github.com/acme/shop-gitops/pull/2")
    return seen


def test_set_schedule_opens_one_pr_writing_the_schedule_ac_258_6(scheduled, prs, capsys):  # AC-258.6
    code, _, err = call("component", "set", "todo-api", "--schedule", "30 4 * * *", "--pr", "--repo-dir", scheduled, capsys=capsys)
    assert code == 0, err
    assert len(prs) == 1
    c = sysdoc(scheduled)["components"]["todo-api"]
    assert c["schedule"] == "30 4 * * *" and not HTTP_KEYS & set(c)


def test_set_instance_suspend_opens_one_pr_writing_suspend_ac_258_6(scheduled, prs, capsys):  # AC-258.6
    code, _, err = call("component", "set", "todo-api", "--instance", "dev", "--suspend", "--pr", "--repo-dir", scheduled, capsys=capsys)
    assert code == 0, err
    assert len(prs) == 1
    assert sysdoc(scheduled)["components"]["todo-api"]["instances"]["dev"] == {"suspend": True}


def test_set_instance_resume_opens_one_pr_removing_suspend_ac_258_6(scheduled, prs, capsys):  # AC-258.6
    doc = sysdoc(scheduled)
    doc["components"]["todo-api"]["instances"]["dev"] = {"suspend": True}
    (scheduled / APP / "system.yaml").write_text(yaml.safe_dump(doc, sort_keys=False))
    commit(scheduled)
    code, _, err = call("component", "set", "todo-api", "--instance", "dev", "--resume", "--pr", "--repo-dir", scheduled, capsys=capsys)
    assert code == 0, err
    assert len(prs) == 1
    assert "suspend" not in (sysdoc(scheduled)["components"]["todo-api"]["instances"]["dev"] or {})


def test_expose_on_a_pre_6_renderer_is_refused_before_any_edit_1679(gitops5, capsys):  # #1679
    render = gitops5 / "scripts" / "render.py"
    text = render.read_text().replace("def operator_needs", "def _renamed_operator_needs")
    render.write_text(text)
    commit(gitops5)
    before = files(gitops5)
    code, out, err = call("component", "set", "todo-api", "--expose", "--repo-dir", gitops5, capsys=capsys)
    assert code != 0
    assert "/platform:update --migrate" in out + err
    assert files(gitops5) == before
