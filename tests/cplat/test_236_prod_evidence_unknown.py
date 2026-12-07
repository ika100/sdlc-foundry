"""Spec 236 (#1263), AC-236.5: a prod promotion's evidence says UNKNOWN (with one re-check) for a read that failed, and a
WARNING only for data that was read; the PR is still opened.

Contract: design.md, "Prod evidence (t5)". Seams as in the evidence tests of specs 093 and #1196."""
import json

import pytest

import core
import evidence
import gitops
import promote
from test_gitops import SHA, gh, gitops_repo  # noqa: F401  (fixtures)
from test_promote_evidence_1196 import FlakyStore, use, waits  # noqa: F401  (fixtures)
from test_staging_093_evidence import E, GREEN, EvGh, at_staging, dev_rec, ev, stg, summary  # noqa: F401  (fixtures)

RECHECK = "cplat instance promote --refresh-evidence"


def unknown_lines(s):
    return [ln for ln in s.lines() if ln.startswith("UNKNOWN: ")]


def test_an_unreadable_run_store_is_unknown_with_one_recheck_and_no_warning_ac_236_5(ev, waits, monkeypatch):  # AC-236.5, AC-236.7
    use(monkeypatch, FlakyStore(GREEN, [RuntimeError("HTTP 404: Not Found")]))
    s = summary()
    lines = s.lines()
    assert lines[0].startswith("UNKNOWN: the smoke records in the run store acme/runs: ")
    assert lines[1].startswith("Re-check: " + RECHECK)
    assert not any(ln.startswith("WARNING:") for ln in lines) and s.warning is None
    assert [u["what"] for u in s.data()["unknown"]] == ["the smoke records in the run store acme/runs"]
    assert s.data()["unknown"][0]["recheck"].startswith(RECHECK) and s.data()["unknown"][0]["reason"]


def test_a_store_that_times_out_for_good_is_unknown_not_unchecked_ac_236_5(ev, waits, monkeypatch):  # AC-236.5
    use(monkeypatch, FlakyStore(GREEN, [RuntimeError("timeout")] * 50))
    s = summary()
    assert unknown_lines(s) and "WARNING" not in "\n".join(s.lines())
    assert not hasattr(evidence, "UNCHECKED")


def test_no_run_store_configured_is_unknown_ac_236_5(ev, monkeypatch):  # AC-236.5
    monkeypatch.delenv("CPLAT_RUNS_REPO", raising=False)
    s = summary()
    assert any("no run store configured: set CPLAT_RUNS_REPO" in ln for ln in unknown_lines(s))
    assert not any(ln.startswith("WARNING:") for ln in s.lines())


def test_a_store_that_was_read_and_holds_no_record_still_warns_ac_236_5(ev, waits, monkeypatch):  # AC-236.5
    use(monkeypatch, FlakyStore({}))
    s = summary()
    assert s.lines()[0].startswith("WARNING: ") and "no staging smoke record" in s.lines()[0]
    assert s.data().get("unknown") == []


def test_a_red_staging_smoke_that_was_read_still_warns_ac_236_5(ev, waits, monkeypatch):  # AC-236.5
    red = {"runs/2026/10/24/r1.json": dev_rec("r1", f"sha-{E}", staging=stg("red", f"sha-{E}", failing=["t::a"]))}
    use(monkeypatch, FlakyStore(red))
    s = summary()
    assert s.lines()[0].startswith("WARNING: ") and "staging smoke red" in s.lines()[0] and not unknown_lines(s)


def test_a_different_staging_commit_that_was_read_still_warns_ac_236_5(ev, waits, monkeypatch):  # AC-236.5
    use(monkeypatch, FlakyStore(GREEN))
    s = summary(staging_tag="sha-" + "d" * 40)
    assert s.warning and s.lines()[0].startswith("WARNING: ") and not unknown_lines(s)


def test_an_unreadable_issues_read_is_unknown_not_a_warning_ac_236_5(ev, waits, monkeypatch):  # AC-236.5
    use(monkeypatch, FlakyStore(GREEN))
    ev.fail_issues = True
    s = summary()
    assert any("the open smoke-failure and alert issues of acme/shop-api: " in ln for ln in unknown_lines(s))
    assert not any(ln.startswith("WARNING:") for ln in s.lines())
    assert any(u["what"] == "the open smoke-failure and alert issues of acme/shop-api" for u in s.data()["unknown"])


def test_unknown_lines_come_first_then_one_recheck_then_the_evidence_block_ac_236_5(ev, waits, monkeypatch):  # AC-236.5
    use(monkeypatch, FlakyStore(GREEN))
    ev.fail_issues = True
    lines = summary().lines()
    assert lines[0].startswith("UNKNOWN: ") and lines[1].startswith("Re-check: ")
    assert sum(ln.startswith("Re-check: ") for ln in lines) == 1
    assert any(ln.startswith("evidence for shop-api v1.4.0") for ln in lines[2:])


def test_lines_name_the_pr_number_when_known_ac_236_5(ev, waits, monkeypatch):  # AC-236.5
    use(monkeypatch, FlakyStore(GREEN, [RuntimeError("HTTP 404")]))
    s = summary()
    assert "<this PR>" in "\n".join(s.lines())
    assert f"Re-check: {RECHECK} 19" in s.lines(pr="19")


def test_the_pr_is_still_opened_with_the_unknown_item_in_body_and_json_ac_236_5(at_staging, ev, waits, monkeypatch, capsys):  # AC-236.5
    ev.commits["v1.3.0"] = EvGh.commit(SHA)
    use(monkeypatch, FlakyStore({}, [RuntimeError("HTTP 404")]))
    opened = []
    monkeypatch.setattr(gitops, "open_pr", lambda repo, branch, title, body: opened.append(body) or "https://github.com/acme/g/pull/19")
    assert promote.main(["todo-api", "--to", "prod", "--pr", "--json", "--repo-dir", str(at_staging)]) == 0
    (body,) = opened
    assert "UNKNOWN: the smoke records in the run store" in body and f"{RECHECK} <this PR>" in body
    assert "WARNING:" not in body
    data = json.loads(capsys.readouterr().out)
    items = data["evidence"]["todo-api"]["unknown"]
    assert items and items[0]["what"].startswith("the smoke records in the run store")
    assert any(f"{RECHECK} 19" in s for s in data["next"])


def test_a_refresh_that_reads_the_store_replaces_the_unknown_ac_236_5(at_staging, gh, ev, waits, monkeypatch, capsys):  # AC-236.5
    from test_promote_evidence_1196 import PrGh
    ev.commits["v1.3.0"] = EvGh.commit(SHA)
    green = {"runs/2026/10/24/r1.json": dev_rec("r1", f"sha-{SHA}", staging=stg("passed", f"sha-{SHA}"), repo="acme/todo-api")}
    use(monkeypatch, FlakyStore(green))
    stale = ("- todo-api: `1.3.0`\n\n## Evidence\n\nUNKNOWN: the smoke records in the run store acme/runs: timeout\n"
             f"Re-check: {RECHECK} <this PR>\n- smoke (staging): unknown")
    fake = PrGh(gh, stale)
    monkeypatch.setattr(promote, "gh", fake)
    assert promote.main(["--refresh-evidence", "19", "--repo-dir", str(at_staging)]) == 0
    (body,) = fake.edits
    assert "UNKNOWN:" not in body and "WARNING" not in body and "- smoke (staging): passed 3/3" in body


def test_evidence_is_read_from_a_captured_run_store_record_ac_236_5(ev, waits, monkeypatch):  # AC-236.5, AC-236.7
    import gate_samples
    rec = gate_samples.load_json("runstore-ship-record.json")
    assert rec["smoke"] and rec["repo"] == "acme/svc"
    use(monkeypatch, FlakyStore({"runs/2026/10/24/r1.json": rec}))
    s = evidence.summary({"name": "svc", "repo": "acme/svc", "image": "ghcr.io/acme/svc"}, "v1.4.0", "sha-" + "a" * 40)
    assert not unknown_lines(s) or all("run store" not in ln for ln in unknown_lines(s))
