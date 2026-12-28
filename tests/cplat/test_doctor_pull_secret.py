"""`doctor._pull_secret_rows` (spec 249, design section 7) with a faked `run`: conflict row, OK row, failure row, metadata-only reads."""
import re
from types import SimpleNamespace

import doctor

PULL = {"key": "ghcr-read", "registry": "ghcr.io", "name": "ghcr-pull"}


def fake_run(namespaces: str, secrets: str, rc: int = 0):
    calls: list[list[str]] = []

    def run(cmd, *a, **k):
        calls.append(list(cmd))
        return SimpleNamespace(stdout=namespaces if "namespaces" in cmd else secrets, stderr="", returncode=rc)
    return run, calls


def test_a_hand_made_secret_is_a_warning_with_the_removal_step(monkeypatch):
    run, _ = fake_run("a-dev a-prod", "a-dev cluster-gitops\na-prod \n")
    monkeypatch.setattr(doctor, "run", run)
    rows = doctor._pull_secret_rows("home", PULL, "ctx", " (home)")
    assert [(r["status"], r["name"]) for r in rows] == [("warn", "pull secret a-prod (home)")]
    assert rows[0]["detail"] == "Secret ghcr-pull in a-prod was made by hand, not by the platform; the platform leaves it alone"
    assert rows[0]["fix"].startswith("kubectl --context ctx -n a-prod delete secret ghcr-pull ")


def test_no_conflict_is_one_ok_row_with_counts(monkeypatch):
    run, _ = fake_run("a-dev a-prod", "a-dev cluster-gitops\n")
    monkeypatch.setattr(doctor, "run", run)
    rows = doctor._pull_secret_rows("home", PULL, "ctx", "")
    assert [(r["status"], r["name"], r["detail"]) for r in rows] == [
        ("ok", "pull secret", "ghcr-pull for ghcr.io in 1 of 2 system namespace(s)")]


def test_a_failing_kubectl_is_one_warning(monkeypatch):
    run, _ = fake_run("", "", rc=1)
    monkeypatch.setattr(doctor, "run", run)
    rows = doctor._pull_secret_rows("home", PULL, "ctx", " (home)")
    assert [(r["status"], r["name"], r["detail"]) for r in rows] == [
        ("warn", "pull secret (home)", "cannot read namespaces or secrets in the context ctx")]


def test_secrets_are_read_as_metadata_only(monkeypatch):
    run, calls = fake_run("a-dev", "")
    monkeypatch.setattr(doctor, "run", run)
    doctor._pull_secret_rows("home", PULL, "ctx", "")
    secret_calls = [" ".join(c) for c in calls if "secrets" in c]
    assert secret_calls
    for text in secret_calls:
        assert "jsonpath" in text and ".data" not in text
        assert not re.search(r"(-o|--output)[ =](json|yaml)", text)
