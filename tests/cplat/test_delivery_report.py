"""Spec 243 unit tests for `delivery.report` / `delivery.parse_log` and the `tokens check --delivery` wiring."""
from pathlib import Path

import support_243 as s
from support_243 import SERVER_VALUE, make_repo, mod

ALL = ("GITOPS_TOKEN", "PACKAGES_READ_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", "SYSTEMS_TOKEN", "CI_RUNNER")


def test_true_false_and_missing_per_name(tmp_path):
    repo = make_repo(tmp_path, host="ghe.example.com")
    lines = mod("delivery").report("repo", repo, "ghe.example.com", s.SLUG, {"DELIVERED_CI_RUNNER": "true"})
    assert lines[0].startswith("::warning::SERVICE_REPOS_READ_TOKEN:")
    assert lines[1] == "CI_RUNNER: delivered"


def test_no_delivered_key_no_lines(tmp_path):
    assert mod("delivery").report("repo", make_repo(tmp_path), "github.com", s.SLUG, {"CI_RUNNER": "x"}) == []


def test_a_secret_value_in_the_env_appears_in_no_line(tmp_path):
    env = {"DELIVERED_SERVICE_REPOS_READ_TOKEN": "false", **{n: SERVER_VALUE for n in ALL}}
    lines = mod("delivery").report("repo", make_repo(tmp_path), "github.com", s.SLUG, env)
    assert lines == ["SERVICE_REPOS_READ_TOKEN: not delivered"]
    assert SERVER_VALUE not in "\n".join(lines)


def test_run_store_scope_lists_its_three_names():
    env = {"DELIVERED_RETRO_GH_TOKEN": "true"}
    lines = mod("delivery").report("run-store", Path("."), "github.com", "acme/runs", env)
    assert lines[0] == "RETRO_GH_TOKEN: delivered" and len(lines) == 3


def test_parse_log_on_a_gh_run_view_excerpt():
    log = ("check\tRun token check\t2026-12-10T05:00:12.1Z GITOPS_TOKEN: delivered\r\n"
           "check\tRun token check\t2026-12-10T05:00:12.2Z CI_RUNNER: not delivered\r\n"
           "check\tRun token check\t2026-12-10T05:00:13.0Z GITOPS_TOKEN: accepted by GitHub, no expiry\r\n")
    assert mod("delivery").parse_log(log) == {"GITOPS_TOKEN": "delivered", "CI_RUNNER": "not delivered"}
