"""Spec 243 acceptance tests: the CI side (AC-243.1): `delivery.report` / `parse_log`, `cplat tokens check --delivery`, and the
workflows that hand the `DELIVERED_*` booleans to it. Modules are imported inside the tests."""
import re
from pathlib import Path

import pytest

import support_243 as s
from support_243 import SERVER_VALUE, make_repo, mod

ROOT = Path(__file__).resolve().parents[2]
REPO_NAMES = ("GITOPS_TOKEN", "PACKAGES_READ_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", "SYSTEMS_TOKEN", "CI_RUNNER")
STORE_NAMES = ("RETRO_GH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")


# ---------------- the lines ----------------

def test_one_line_per_needed_name_from_the_booleans(tmp_path):  # AC-243.1
    repo = make_repo(tmp_path, host="ghe.example.com")
    env = {"DELIVERED_SERVICE_REPOS_READ_TOKEN": "true", "DELIVERED_CI_RUNNER": "false", "DELIVERED_GITOPS_TOKEN": "true"}
    lines = mod("delivery").report("repo", repo, "ghe.example.com", s.SLUG, env)
    assert lines == ["SERVICE_REPOS_READ_TOKEN: delivered", "CI_RUNNER: not delivered"]


def test_the_boolean_is_read_case_insensitively_and_anything_else_is_not_delivered(tmp_path):  # AC-243.1
    repo = make_repo(tmp_path, host="ghe.example.com")
    lines = mod("delivery").report("repo", repo, "ghe.example.com", s.SLUG,
                                   {"DELIVERED_SERVICE_REPOS_READ_TOKEN": "TRUE", "DELIVERED_CI_RUNNER": ""})
    assert lines == ["SERVICE_REPOS_READ_TOKEN: delivered", "CI_RUNNER: not delivered"]


def test_a_workflow_that_does_not_report_a_name_gets_a_warning_and_no_verdict(tmp_path):  # AC-243.1
    repo = make_repo(tmp_path, host="ghe.example.com")
    lines = mod("delivery").report("repo", repo, "ghe.example.com", s.SLUG, {"DELIVERED_SERVICE_REPOS_READ_TOKEN": "true"})
    assert lines[0] == "SERVICE_REPOS_READ_TOKEN: delivered"
    assert lines[1].startswith("::warning::CI_RUNNER: this workflow does not report whether it receives CI_RUNNER")
    assert "/platform:update" in lines[1] and len(lines) == 2


def test_no_delivered_variable_means_no_lines(tmp_path):  # AC-243.1
    repo = make_repo(tmp_path)
    assert mod("delivery").report("repo", repo, "github.com", s.SLUG, {"PATH": "/usr/bin", "GH_TOKEN": "x"}) == []


def test_the_run_store_scope_lists_its_three_secrets_in_order():  # AC-243.1
    env = {"DELIVERED_RETRO_GH_TOKEN": "true", "DELIVERED_CLAUDE_CODE_OAUTH_TOKEN": "false", "DELIVERED_ANTHROPIC_API_KEY": "true"}
    lines = mod("delivery").report("run-store", Path("."), "github.com", "acme/sdlc-runs", env)
    assert lines == ["RETRO_GH_TOKEN: delivered", "CLAUDE_CODE_OAUTH_TOKEN: not delivered", "ANTHROPIC_API_KEY: delivered"]


def test_no_secret_value_reaches_a_line(tmp_path):  # AC-243.1
    repo = make_repo(tmp_path)
    env = {"DELIVERED_SERVICE_REPOS_READ_TOKEN": "true", "SERVICE_REPOS_READ_TOKEN": SERVER_VALUE,
           "GITOPS_TOKEN": SERVER_VALUE, "CI_RUNNER": SERVER_VALUE, "ALERTS_TOKEN": SERVER_VALUE,
           "SYSTEMS_TOKEN": SERVER_VALUE, "PACKAGES_READ_TOKEN": SERVER_VALUE}
    lines = mod("delivery").report("repo", repo, "github.com", s.SLUG, env)
    text = "\n".join(lines)
    assert lines and SERVER_VALUE not in text and SERVER_VALUE[:12] not in text
    store = mod("delivery").report("run-store", Path("."), "github.com", "acme/sdlc-runs",
                                   {"DELIVERED_RETRO_GH_TOKEN": "true", "RETRO_GH_TOKEN": SERVER_VALUE,
                                    "ANTHROPIC_API_KEY": SERVER_VALUE})
    assert store and SERVER_VALUE not in "\n".join(store)


def test_the_needs_registry_names_what_the_doctor_judges_needed(tmp_path):  # AC-243.1
    needs = mod("secret_needs")
    assert tuple(needs.REPO_NEEDS) == REPO_NAMES and tuple(needs.RUN_STORE_NEEDS) == STORE_NAMES
    assert needs.kind("CI_RUNNER") == "variable" and needs.kind("GITOPS_TOKEN") == "secret"
    repo = make_repo(tmp_path)
    assert [n.name for n in needs.needed(repo, "github.com", s.SLUG)] == ["SERVICE_REPOS_READ_TOKEN"]
    ghe = make_repo(tmp_path / "ghe", host="ghe.example.com")
    assert [n.name for n in needs.needed(ghe, "ghe.example.com", s.SLUG)] == ["SERVICE_REPOS_READ_TOKEN", "CI_RUNNER"]


# ---------------- reading the log back ----------------

def test_parse_log_reads_verdicts_from_a_run_log_with_prefixes_and_crlf():  # AC-243.1
    log = s.log_of(("GITOPS_TOKEN", "delivered"), ("CI_RUNNER", "not delivered"), ("ALERTS_TOKEN", "not delivered"),
                   ("ALERTS_TOKEN", "delivered"))
    log += "check\tstep\t2026-12-10T05:00:13Z NVD_API_KEY: delivered\n"       # not a platform name
    log += "check\tstep\t2026-12-10T05:00:13Z note: delivered late\n"
    assert mod("delivery").parse_log(log) == {"GITOPS_TOKEN": "delivered", "CI_RUNNER": "not delivered",
                                              "ALERTS_TOKEN": "delivered"}


def test_parse_log_of_an_empty_log_is_empty():  # AC-243.1
    assert mod("delivery").parse_log("") == {}


# ---------------- cplat tokens check --delivery ----------------

def test_tokens_check_prints_the_run_store_lines_before_the_token_lines(monkeypatch, capsys, tmp_path):  # AC-243.1
    tokens = mod("tokens")
    for name in (*REPO_NAMES, *STORE_NAMES):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DELIVERED_RETRO_GH_TOKEN", "true")
    monkeypatch.setenv("DELIVERED_CLAUDE_CODE_OAUTH_TOKEN", "false")
    monkeypatch.setenv("DELIVERED_ANTHROPIC_API_KEY", "false")
    for name in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "GITOPS_TOKEN", "SYSTEMS_TOKEN"):
        monkeypatch.setenv(name, SERVER_VALUE)
    code = tokens.main(["check", "--secret", "RETRO_GH_TOKEN", "--delivery", "run-store", "--repo", "acme/sdlc-runs",
                        "--repo-dir", str(tmp_path)])
    out = capsys.readouterr()
    assert code == 0
    verdicts = ["RETRO_GH_TOKEN: delivered", "CLAUDE_CODE_OAUTH_TOKEN: not delivered", "ANTHROPIC_API_KEY: not delivered"]
    lines = out.out.splitlines()
    assert lines[:3] == verdicts                       # first in the stream the token lines share
    assert not any(ln.endswith("delivered") for ln in lines[3:] + out.err.splitlines())
    assert SERVER_VALUE not in out.out + out.err


def test_tokens_check_prints_no_delivery_line_without_the_booleans(monkeypatch, capsys, tmp_path):  # AC-243.1
    tokens = mod("tokens")
    for name in (*REPO_NAMES, *STORE_NAMES, "DELIVERED_RETRO_GH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    code = tokens.main(["check", "--secret", "RETRO_GH_TOKEN", "--delivery", "run-store", "--repo", "acme/sdlc-runs",
                        "--repo-dir", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0 and "delivered" not in out


# ---------------- the workflows ----------------

def tokens_workflows():
    return sorted((ROOT / "templates").glob("*/.github/workflows/tokens.yml"))


def test_every_template_workflow_passes_a_boolean_per_needed_name_on_its_job():  # AC-243.1
    files = tokens_workflows()
    assert len(files) >= 8
    for f in files:
        text = f.read_text(encoding="utf-8")
        for name in REPO_NAMES:
            kind = "vars" if name == "CI_RUNNER" else "secrets"
            pattern = rf"DELIVERED_{name}:\s*\$\{{\{{\s*(?:'\{{\{{'\s*\}}\}}\s*)?{kind}\.{name}\s*!=\s*''"
            assert re.search(pattern, text), f"{f.relative_to(ROOT)}: no DELIVERED_{name} boolean from {kind}.{name}"


def test_no_template_workflow_hands_a_value_to_the_delivery_names():  # AC-243.1
    for f in tokens_workflows():
        lines = [ln for ln in f.read_text(encoding="utf-8").splitlines() if "DELIVERED_" in ln]
        for name in REPO_NAMES:
            assert any(f"DELIVERED_{name}:" in ln and "!= ''" in ln for ln in lines), f"{f.relative_to(ROOT)}: {name}"
        for line in lines:
            assert "!= ''" in line, f"{f.relative_to(ROOT)}: bare value in {line.strip()}"


def test_the_run_store_workflow_reports_its_secrets_and_asks_for_the_run_store_scope():  # AC-243.1
    text = (ROOT / "scripts" / "cplat" / "assets" / "workflows" / "cplat-tokens.yml").read_text(encoding="utf-8")
    for name in STORE_NAMES:
        assert re.search(rf"DELIVERED_{name}:\s*\$\{{\{{\s*secrets\.{name}\s*!=\s*''", text), name
    assert "--delivery run-store" in text
