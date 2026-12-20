"""Spec 257 acceptance tests, declaring side: `observability.notify` in render (AC-257.1), `cplat system set --notify` (AC-257.2),
the workflow and `cplat alerts notify-secrets` (AC-257.7), the docs (AC-257.9). Contract: design.md "Contract".

Render and `system set` run on the spec 114 gitops-app checkout (real renderer). Every URL and credential here is a fake."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import gitops
from changelog_support import changelog_entry
from system_fixtures import ROOT, files, git
from test_commands_114 import APP, gitops5, render_check, run, sysdoc  # noqa: F401  (gitops5 is a fixture)

WHERE = "environments.prod.observability"
TEMPLATE = ROOT / "templates" / "gitops-app"


def put_obs(repo, **obs):
    f = repo / APP / "system.yaml"
    doc = yaml.safe_load(f.read_text())
    doc["environments"]["prod"]["observability"] = obs
    f.write_text(yaml.safe_dump(doc, sort_keys=False))


def render_now(repo):
    return subprocess.run([sys.executable, "scripts/render.py"], cwd=repo, capture_output=True, text=True)


def rendered(repo):
    return {k: v for k, v in files(repo).items() if not k.endswith("system.yaml")}


SLACK = {"to": "slack", "secret": "ALERTS_NOTIFY_PROD_SLACK"}
MAIL = {"to": "email", "secret": "ALERTS_NOTIFY_SMTP", "severity": "critical", "address": "oncall@example.com"}
HOOK = {"to": "webhook", "secret": "ALERTS_NOTIFY_PAGER", "severity": "info"}


# ---------------- AC-257.1 ----------------

def test_a_valid_notify_renders_and_changes_no_rendered_file_ac_257_1(gitops5):  # AC-257.1
    put_obs(gitops5, ui="lgtm")
    assert render_now(gitops5).returncode == 0
    before = rendered(gitops5)
    put_obs(gitops5, ui="lgtm", notify=[SLACK, MAIL, HOOK, ])
    p = render_now(gitops5)
    assert p.returncode == 0, p.stderr
    assert rendered(gitops5) == before
    assert render_check(gitops5).returncode == 0
    put_obs(gitops5, ui="lgtm", notify=[{**SLACK, "severity": "urgent"}])      # and a bad one is refused
    assert render_now(gitops5).returncode == 1


def test_a_teams_target_with_every_severity_is_accepted_ac_257_1(gitops5):  # AC-257.1
    for sev in ("critical", "warning", "info"):
        put_obs(gitops5, ui="lgtm", notify=[{"to": "teams", "secret": "ALERTS_NOTIFY_TEAMS", "severity": sev}])
        assert render_now(gitops5).returncode == 0
    put_obs(gitops5, ui="lgtm", notify=[{"to": "teams", "secret": "ALERTS_NOTIFY_TEAMS", "severity": "loud"}])
    assert render_now(gitops5).returncode == 1


@pytest.mark.parametrize("obs, line", [
    ({"notify": "slack"}, f"{WHERE}.notify must be a list of {{to, secret, severity, address}}"),
    ({"notify": [SLACK, SLACK, SLACK, SLACK]}, f"{WHERE}.notify: at most three targets (got 4)"),
    ({"alerts": False, "notify": [SLACK]}, f"{WHERE}.notify: alerts is false in this environment; remove notify or set alerts: true"),
    ({"notify": ["slack"]}, f"{WHERE}.notify[0] must be a mapping {{to, secret, severity, address}}"),
    ({"notify": [{**MAIL, "address": "smtps://u:p@h"}]}, f"{WHERE}.notify[0].address: the address belongs in the secret ALERTS_NOTIFY_SMTP"),
    ({"notify": [{"to": "slack", "secret": "https://hooks.example.test/fake"}]}, f"{WHERE}.notify[0].secret: the address belongs in the secret "),
    ({"notify": [{**SLACK, "color": "red"}]}, f"{WHERE}.notify[0].color: unknown key (allowed: to, secret, severity, address)"),
    ({"notify": [{"to": "sms", "secret": "ALERTS_NOTIFY_X"}]}, f"{WHERE}.notify[0].to: 'sms' must be one of slack, teams, email, webhook"),
    ({"notify": [{"to": "slack"}]}, f"{WHERE}.notify[0].secret: required: a GitHub Actions secret name starting with ALERTS_NOTIFY_"),
    ({"notify": [{"to": "slack", "secret": "SLACK_HOOK"}]}, f"{WHERE}.notify[0].secret: 'SLACK_HOOK' must match ALERTS_NOTIFY_[A-Z0-9_]+"),
    ({"notify": [{**SLACK, "severity": "urgent"}]}, f"{WHERE}.notify[0].severity: 'urgent' must be one of critical, warning, info"),
    ({"notify": [{"to": "email", "secret": "ALERTS_NOTIFY_SMTP"}]}, f"{WHERE}.notify[0].address: required for email"),
    ({"notify": [{**SLACK, "address": "oncall@example.com"}]}, f"{WHERE}.notify[0].address: only email takes an address"),
    ({"notify": [{**MAIL, "address": "not-an-address"}]}, f"{WHERE}.notify[0].address: 'not-an-address' is not an e-mail address"),
    ({"notify": [SLACK, {"to": "sms", "secret": "ALERTS_NOTIFY_X"}]}, f"{WHERE}.notify[1].to: 'sms' must be one of slack, teams, email, webhook"),
], ids=["not-a-list", "four", "alerts-false", "not-a-mapping", "url-in-address", "url-in-secret", "unknown-key", "bad-to", "no-secret",
        "bad-secret-name", "bad-severity", "email-no-address", "address-on-slack", "bad-address", "second-item"])
def test_an_invalid_notify_fails_the_render_with_one_line_naming_the_key_ac_257_1(gitops5, obs, line):  # AC-257.1
    put_obs(gitops5, ui="lgtm", **obs)
    p = render_now(gitops5)
    assert p.returncode == 1 and line in p.stderr, p.stderr
    assert len([ln for ln in p.stderr.splitlines() if "notify" in ln]) == 1, p.stderr
    assert render_check(gitops5).returncode != 0


def test_the_copy_of_the_renderer_in_the_cluster_template_validates_notify_too_ac_257_1():  # AC-257.1
    text = (ROOT / "templates" / "cluster-gitops" / "scripts" / "system_render.py").read_text()
    assert "ALERTS_NOTIFY_" in text and "at most three targets" in text


# ---------------- AC-257.2 ----------------

@pytest.fixture()
def with_origin(gitops5):
    if "origin" not in git(gitops5, "remote").split():
        git(gitops5, "remote", "add", "origin", "https://github.com/acme/shop-gitops.git")
    assert run("system", "set", "--env", "prod", "--observability", "lgtm", "--repo-dir", gitops5) == 0
    git(gitops5, "add", "-A")
    git(gitops5, "commit", "-m", "fixture")
    return gitops5


@pytest.fixture()
def prs(monkeypatch):
    seen = []
    monkeypatch.setattr(gitops, "open_pr", lambda repo, branch, title, body: seen.append((branch, title, body)) or "https://github.com/acme/shop-gitops/pull/7")
    return seen


def test_notify_adds_a_target_in_one_pr_and_prints_the_secret_step_ac_257_2(with_origin, prs, capsys):  # AC-257.2
    rc, out, err = run("system", "set", "--env", "prod", "--notify", "slack=ALERTS_NOTIFY_PROD_SLACK,severity=critical", "--pr",
                       "--repo-dir", with_origin, capsys=capsys)
    assert rc == 0, err
    assert len(prs) == 1
    assert sysdoc(with_origin)["environments"]["prod"]["observability"]["notify"] == [
        {"to": "slack", "secret": "ALERTS_NOTIFY_PROD_SLACK", "severity": "critical"}]
    step = "gh secret set ALERTS_NOTIFY_PROD_SLACK -R acme/shop-gitops"
    assert step in out and out.index("pull/7") < out.index(step)
    assert render_check(with_origin).returncode == 0


def test_notify_email_takes_an_address_and_a_second_target_is_added_ac_257_2(with_origin, capsys):  # AC-257.2
    assert run("system", "set", "--env", "prod", "--notify", "slack=ALERTS_NOTIFY_PROD_SLACK", "--repo-dir", with_origin) == 0
    assert run("system", "set", "--env", "prod", "--notify", "email=ALERTS_NOTIFY_SMTP,address=oncall@example.com", "--repo-dir", with_origin) == 0
    notify = sysdoc(with_origin)["environments"]["prod"]["observability"]["notify"]
    assert [t["to"] for t in notify] == ["slack", "email"] and notify[1]["address"] == "oncall@example.com"
    assert render_check(with_origin).returncode == 0


def test_notify_json_names_the_secret_and_never_a_value_ac_257_2(with_origin, capsys):  # AC-257.2
    rc, out, _ = run("system", "set", "--env", "prod", "--notify", "teams=ALERTS_NOTIFY_TEAMS", "--json", "--repo-dir", with_origin, capsys=capsys)
    assert rc == 0 and json.loads(out)["notify_secret"] == "ALERTS_NOTIFY_TEAMS"


def test_notify_off_removes_every_target_of_the_environment_ac_257_2(with_origin, capsys):  # AC-257.2
    assert run("system", "set", "--env", "prod", "--notify", "slack=ALERTS_NOTIFY_PROD_SLACK", "--repo-dir", with_origin) == 0
    assert run("system", "set", "--env", "prod", "--notify", "webhook=ALERTS_NOTIFY_PAGER", "--repo-dir", with_origin) == 0
    assert run("system", "set", "--env", "prod", "--notify", "off", "--repo-dir", with_origin) == 0
    assert "notify" not in sysdoc(with_origin)["environments"]["prod"]["observability"]
    rc, out, err = run("system", "set", "--env", "prod", "--notify", "off", "--repo-dir", with_origin, capsys=capsys)
    assert "nothing to remove" in out + err


@pytest.mark.parametrize("value, words", [
    ("slack=SLACK_HOOK", [f"{WHERE}.notify[0].secret", "must match ALERTS_NOTIFY_[A-Z0-9_]+"]),
    ("sms=ALERTS_NOTIFY_X", [f"{WHERE}.notify[0].to"]),
    ("slack", [f"{WHERE}.notify: 'slack' is not <to>=<SECRET>[,severity=<s>][,address=<a>]"]),
    ("slack=https://hooks.example.test/fake", ["the address belongs in the secret"]),
], ids=["bad-name", "bad-to", "malformed", "url"])
def test_a_bad_notify_value_changes_nothing_and_names_the_key_ac_257_2(with_origin, prs, capsys, value, words):  # AC-257.2
    before = files(with_origin)
    rc, _, err = run("system", "set", "--env", "prod", "--notify", value, "--pr", "--repo-dir", with_origin, capsys=capsys)
    assert rc == 1 and all(w in err for w in words), err
    assert files(with_origin) == before and prs == []


def test_notify_needs_an_observability_block_ac_257_2(gitops5, capsys):  # AC-257.2
    before = files(gitops5)
    rc, _, err = run("system", "set", "--env", "staging", "--notify", "slack=ALERTS_NOTIFY_X", "--repo-dir", gitops5, capsys=capsys)
    assert rc == 1 and "environments.staging.observability: notify needs observability (set --observability lgtm or none first)" in err
    assert files(gitops5) == before


# ---------------- AC-257.7: workflow and secret names ----------------

def test_the_workflow_hands_the_poll_only_the_named_notify_secrets_ac_257_7():  # AC-257.7
    text = (TEMPLATE / ".github" / "workflows" / "alerts.yml").read_text()
    wf = yaml.safe_load(text)
    steps = wf["jobs"]["poll"]["steps"]
    names = [s.get("name", "") for s in steps]
    found = [s for s in steps if s.get("id") == "notify"]
    assert len(found) == 1, names
    (notify,) = found
    assert notify.get("continue-on-error") is True and notify["run"].strip() == "devbox run alert-notify-secrets"
    (poll,) = [s for s in steps if s.get("run", "").strip() == "devbox run alert-poll"]
    assert steps.index(notify) < steps.index(poll), names
    assert poll["env"]["ALERTS_NOTIFY_WORKFLOW"] == "1"
    for n in range(1, 10):
        assert poll["env"][f"ALERTS_NOTIFY_SLOT_{n}_NAME"] == f"${{{{ steps.notify.outputs.slot{n} }}}}"
        assert f"secrets[steps.notify.outputs.slot{n}]" in str(poll["env"][f"ALERTS_NOTIFY_SLOT_{n}"])
    assert "ALERTS_NOTIFY_SLOT_10" not in poll["env"]
    assert "toJSON(secrets)" not in text and "secrets }}" not in text and "secrets)" not in text
    assert "--notify-secrets" in (TEMPLATE / "scripts" / "alert-poll.sh").read_text()


def write_app(root, name, notify_by_env):
    d = root / "applications" / name
    d.mkdir(parents=True)
    envs = {e: {"observability": {"ui": "lgtm", "notify": [{"to": "webhook", "secret": s} for s in secrets]}} for e, secrets in notify_by_env.items()}
    (d / "system.yaml").write_text(yaml.safe_dump({"system": name, "owner": "acme", "environments": envs}, sort_keys=False))


def test_notify_secrets_writes_sorted_slots_and_filters_names_ac_257_7(tmp_path, monkeypatch, capsys):  # AC-257.7
    import alerts
    write_app(tmp_path, "shop", {"dev": ["ALERTS_NOTIFY_B", "ALERTS_NOTIFY_A"], "prod": ["ALERTS_NOTIFY_B", "PLATFORM_APP_PRIVATE_KEY"]})
    out_file = tmp_path / "github_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
    assert alerts.main(["notify-secrets", "--repo-dir", str(tmp_path)]) == 0
    assert out_file.read_text().splitlines() == ["slot1=ALERTS_NOTIFY_A", "slot2=ALERTS_NOTIFY_B"]
    said = capsys.readouterr().out
    assert "notify secrets: 2" in said and "PLATFORM_APP_PRIVATE_KEY" not in said + out_file.read_text()


def test_notify_secrets_names_what_is_left_out_beyond_nine_ac_257_7(tmp_path, monkeypatch, capsys):  # AC-257.7
    import alerts
    first = {e: [f"ALERTS_NOTIFY_S{3 * i + k}" for k in range(1, 4)] for i, e in enumerate(("dev", "staging", "prod"))}
    write_app(tmp_path, "shop", first)
    write_app(tmp_path, "blog", {"prod": ["ALERTS_NOTIFY_Z"]})
    out_file = tmp_path / "github_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
    assert alerts.main(["notify-secrets", "--repo-dir", str(tmp_path)]) == 0
    slots = dict(ln.split("=", 1) for ln in out_file.read_text().splitlines())
    assert sorted(slots) == [f"slot{n}" for n in range(1, 10)] and "ALERTS_NOTIFY_Z" not in slots.values()
    assert "notify secrets: ALERTS_NOTIFY_Z left out: at most 9 per repo" in capsys.readouterr().out


def test_notify_secrets_without_github_output_prints_the_slots_and_exits_0_ac_257_7(tmp_path, monkeypatch, capsys):  # AC-257.7
    import alerts
    write_app(tmp_path, "shop", {"prod": ["ALERTS_NOTIFY_A"]})
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    assert alerts.main(["notify-secrets", "--repo-dir", str(tmp_path)]) == 0
    assert "slot1=ALERTS_NOTIFY_A" in capsys.readouterr().out


def test_the_secrets_from_the_workflow_env_are_read_by_name_ac_257_7():  # AC-257.7
    import alertnotify
    ok, values = alertnotify.secrets_from_env({"ALERTS_NOTIFY_WORKFLOW": "1", "ALERTS_NOTIFY_SLOT_1_NAME": "ALERTS_NOTIFY_A",
                                               "ALERTS_NOTIFY_SLOT_1": "https://h.example.test/x", "ALERTS_NOTIFY_SLOT_2_NAME": "ALERTS_NOTIFY_B",
                                               "ALERTS_NOTIFY_SLOT_2": ""})
    assert ok is True and values == {"ALERTS_NOTIFY_A": "https://h.example.test/x"}
    assert alertnotify.secrets_from_env({})[0] is False


# ---------------- AC-257.9 ----------------

def test_the_guide_describes_notify_ac_257_9():  # AC-257.9
    assert (ROOT / "docs" / "ALERTS.md").is_file()
    guide = (ROOT / "docs" / "ALERTS.md").read_text()
    for needle in ("observability.notify", "slack", "teams", "email", "webhook", "smtps://", "ALERTS_NOTIFY_", "gh secret set",
                   "/system:set", "signature", "ERROR: notify", "run /platform:update"):
        assert needle in guide, needle
    assert re.search(r"(?i)duplicate|one message per change", guide)


def test_the_guide_has_a_target_example_for_every_kind_ac_257_9():  # AC-257.9
    guide = (ROOT / "docs" / "ALERTS.md").read_text()
    code = "\n".join(re.findall(r"```[a-z]*\n(.*?)```", guide, re.S))
    for kind in ("slack", "teams", "email", "webhook"):
        assert re.search(rf"to:\s*{kind}\b[^\n]*secret:\s*ALERTS_NOTIFY_[A-Z0-9_]+", code), f"no notify example `to: {kind}` with its ALERTS_NOTIFY_ secret in a code block"


def test_the_domain_model_key_table_lists_notify_ac_257_9():  # AC-257.9
    rows = [ln for ln in (ROOT / "docs" / "DOMAIN-MODEL.md").read_text().splitlines() if ln.startswith("|") and "notify" in ln]
    assert any("observability" in r for r in rows)
    assert any(all(k in r for k in ("to", "secret", "severity", "address")) for r in rows)


def test_a_changelog_entry_lists_the_change_ac_257_9():  # AC-257.9
    assert any("notify" in e and "/system:set --notify" in e for e in changelog_entry("notify"))
