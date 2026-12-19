"""Unit tests for scripts/cplat/alertnotify.py (spec 257)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "cplat"))

import alertnotify as an  # noqa: E402

W = "environments.dev.observability.notify"
OK = {"to": "slack", "secret": "ALERTS_NOTIFY_SLACK"}


def _err(obs: dict) -> str:
    with pytest.raises(ValueError) as e:
        an.check_targets("dev", obs)
    return str(e.value)


@pytest.mark.parametrize(("obs", "line"), [
    ({"notify": "x"}, f"{W} must be a list of {{to, secret, severity, address}}"),
    ({"notify": [OK] * 4}, f"{W}: at most three targets (got 4)"),
    ({"notify": [OK], "alerts": False}, f"{W}: alerts is false in this environment; remove notify or set alerts: true"),
    ({"notify": ["x"]}, f"{W}[0] must be a mapping {{to, secret, severity, address}}"),
    ({"notify": [{**OK, "address": "https://h/x"}]}, f"{W}[0].address: the address belongs in the secret ALERTS_NOTIFY_SLACK"),
    ({"notify": [{"to": "teams", "secret": "bad", "x": "http://h"}]}, f"{W}[0].x: the address belongs in the secret ALERTS_NOTIFY_TEAMS"),
    ({"notify": [{**OK, "x": 1}]}, f"{W}[0].x: unknown key (allowed: to, secret, severity, address)"),
    ({"notify": [{"to": "sms", "secret": "ALERTS_NOTIFY_A"}]}, f"{W}[0].to: 'sms' must be one of slack, teams, email, webhook"),
    ({"notify": [{"to": "slack"}]}, f"{W}[0].secret: required: a GitHub Actions secret name starting with ALERTS_NOTIFY_"),
    ({"notify": [{"to": "slack", "secret": "foo"}]}, f"{W}[0].secret: 'foo' must match ALERTS_NOTIFY_[A-Z0-9_]+"),
    ({"notify": [{**OK, "severity": "high"}]}, f"{W}[0].severity: 'high' must be one of critical, warning, info"),
    ({"notify": [{"to": "email", "secret": "ALERTS_NOTIFY_M"}]}, f"{W}[0].address: required for email"),
    ({"notify": [{**OK, "address": "a@b.de"}]}, f"{W}[0].address: only email takes an address"),
    ({"notify": [{"to": "email", "secret": "ALERTS_NOTIFY_M", "address": "nope"}]}, f"{W}[0].address: 'nope' is not an e-mail address"),
])
def test_check_targets_lines(obs, line):
    assert _err(obs) == line


def test_check_targets_ok():
    obs = {"notify": [OK, {"to": "email", "secret": "ALERTS_NOTIFY_M", "address": "a@b.de", "severity": "info"}]}
    t = an.check_targets("prod", obs)
    assert [x.key for x in t] == ["prod/slack/ALERTS_NOTIFY_SLACK", "prod/email/ALERTS_NOTIFY_M"]
    assert t[0].severity == "warning" and t[1].address == "a@b.de"
    assert an.check_targets("dev", {}) == []


def _app(root: Path, name: str, text: str) -> Path:
    d = root / "applications" / name
    d.mkdir(parents=True)
    (d / "system.yaml").write_text(text)
    return d


def _yaml(*secrets: str) -> str:
    items = "".join(f"        - {{to: slack, secret: {s}}}\n" for s in secrets)
    return f"environments:\n  dev:\n    observability:\n      notify:\n{items}  staging: {{}}\n"


def test_load_targets(tmp_path):
    d = _app(tmp_path, "a", _yaml("ALERTS_NOTIFY_X"))
    got = an.load_targets(d)
    assert list(got) == ["dev"] and got["dev"][0].secret == "ALERTS_NOTIFY_X"


def test_load_targets_invalid(tmp_path):
    d = _app(tmp_path, "a", _yaml("nope"))
    with pytest.raises(ValueError, match="must match"):
        an.load_targets(d)


def test_secret_names_split_and_filter(tmp_path):
    _app(tmp_path, "a", _yaml(*[f"ALERTS_NOTIFY_N{i}" for i in range(7)], "PLATFORM_APP_PRIVATE_KEY"))
    _app(tmp_path, "b", _yaml("ALERTS_NOTIFY_N0", "ALERTS_NOTIFY_Z1", "ALERTS_NOTIFY_Z2", "ALERTS_NOTIFY_Z3"))
    _app(tmp_path, "c", "{{ not yaml")
    first, rest = an.secret_names(tmp_path)
    assert len(first) == 9 and first == sorted(first)
    assert rest == ["ALERTS_NOTIFY_Z3"]
    assert "PLATFORM_APP_PRIVATE_KEY" not in first + rest


def test_secret_names_empty(tmp_path):
    assert an.secret_names(tmp_path) == ([], [])


def test_secrets_from_env():
    env = {
        "ALERTS_NOTIFY_WORKFLOW": "1",
        "ALERTS_NOTIFY_SLOT_1_NAME": "ALERTS_NOTIFY_A", "ALERTS_NOTIFY_SLOT_1": "u1",
        "ALERTS_NOTIFY_SLOT_2_NAME": "ALERTS_NOTIFY_B", "ALERTS_NOTIFY_SLOT_2": "",
        "ALERTS_NOTIFY_SLOT_3_NAME": "OTHER", "ALERTS_NOTIFY_SLOT_3": "u3",
        "ALERTS_NOTIFY_SLOT_4_NAME": "", "ALERTS_NOTIFY_SLOT_4": "u4",
        "ALERTS_NOTIFY_SLOT_9_NAME": "ALERTS_NOTIFY_I", "ALERTS_NOTIFY_SLOT_9": "u9",
        "ALERTS_NOTIFY_SLOT_10_NAME": "ALERTS_NOTIFY_J", "ALERTS_NOTIFY_SLOT_10": "u10",
    }
    assert an.secrets_from_env(env) == (True, {"ALERTS_NOTIFY_A": "u1", "ALERTS_NOTIFY_I": "u9"})
    assert an.secrets_from_env({"ALERTS_NOTIFY_WORKFLOW": "0"}) == (False, {})
