"""Spec 236 (#1263), AC-236.5: a prod promotion's evidence says UNKNOWN (with one re-check) for a read that failed, and a
WARNING only for data that was read; the PR is still opened.

Contract: design.md, "Prod evidence (t5)". Seams as in the evidence tests of specs 093 and #1196."""
import json
import re

import pytest

import core
import evidence
import gitops
import promote
from test_gitops import SHA, gh, gitops_repo  # noqa: F401  (fixtures)
from test_promote_evidence_1196 import FlakyStore, use, waits  # noqa: F401  (fixtures)
from test_staging_093_evidence import E, GREEN, EvGh, at_staging, dev_rec, stg, summary  # noqa: F401  (fixtures)
from test_staging_093_evidence import ev as base_ev  # noqa: F401  (fixture, wrapped below)

RECHECK = "cplat instance promote --refresh-evidence"
DOWN = "HTTP 502: Bad Gateway"          # a read that failed; a 404 is a read that found nothing (design.md, A4)


@pytest.fixture()
def ev(base_ev, monkeypatch):
    """The 093 fake of the service repo, plus: `.trivyignore.yaml` is a 404 (no file: a read that worked), and a call whose
    text contains a string of `ev.down` fails with HTTP 502."""
    base_ev.down = []

    def gh(args, *, cwd=None, check=True):
        said = " ".join(args)
        if any(needle in said for needle in base_ev.down):
            raise core.PlatformError(DOWN)
        if "/contents/" in said:
            raise core.PlatformError("HTTP 404: Not Found")
        return base_ev(args, cwd=cwd, check=check)
    monkeypatch.setattr(evidence, "gh", gh)
    return base_ev


def unknown_lines(s):
    return [ln for ln in s.lines() if ln.startswith("UNKNOWN: ")]


def test_an_unreadable_run_store_is_unknown_with_one_recheck_and_no_warning_ac_236_5(ev, waits, monkeypatch):  # AC-236.5, AC-236.7
    use(monkeypatch, FlakyStore(GREEN, [RuntimeError(DOWN)] * 50))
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
    assert s.data().get("unknown") == []


def test_a_different_staging_commit_that_was_read_still_warns_ac_236_5(ev, waits, monkeypatch):  # AC-236.5
    use(monkeypatch, FlakyStore(GREEN))
    s = summary(staging_tag="sha-" + "d" * 40)
    assert s.warning and s.lines()[0].startswith("WARNING: ") and not unknown_lines(s)
    assert s.data().get("unknown") == []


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
    use(monkeypatch, FlakyStore(GREEN, [RuntimeError(DOWN)] * 50))
    s = summary()
    assert "<this PR>" in "\n".join(s.lines())
    assert f"Re-check: {RECHECK} 19" in s.lines(pr="19")


def test_the_pr_is_still_opened_with_the_unknown_item_in_body_and_json_ac_236_5(at_staging, ev, waits, monkeypatch, capsys):  # AC-236.5
    ev.commits["v1.3.0"] = EvGh.commit(SHA)
    use(monkeypatch, FlakyStore({}, [RuntimeError(DOWN)] * 50))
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


def test_a_refresh_that_still_cannot_read_the_store_keeps_unknown_with_the_pr_number_ac_236_5(  # AC-236.5
        at_staging, gh, ev, waits, monkeypatch, capsys):
    from test_promote_evidence_1196 import PrGh
    ev.commits["v1.3.0"] = EvGh.commit(SHA)
    use(monkeypatch, FlakyStore({}, [RuntimeError(DOWN)] * 50))
    stale = ("- todo-api: `1.3.0`\n\n## Evidence\n\nUNKNOWN: the smoke records in the run store acme/runs: timeout\n"
             f"Re-check: {RECHECK} <this PR>\n- smoke (staging): unknown")
    fake = PrGh(gh, stale)
    monkeypatch.setattr(promote, "gh", fake)
    assert promote.main(["--refresh-evidence", "19", "--repo-dir", str(at_staging)]) == 0
    (body,) = fake.edits
    assert "UNKNOWN: the smoke records in the run store" in body and f"Re-check: {RECHECK} 19" in body
    assert "<this PR>" not in body and "WARNING" not in body


def test_evidence_is_read_from_a_captured_run_store_record_ac_236_5(ev, waits, monkeypatch):  # AC-236.5, AC-236.7
    import gate_samples
    rec = gate_samples.load_json("runstore-ship-record.json")
    assert rec["smoke"] and rec["repo"] == "acme/svc"
    image = rec["smoke"]["image"]
    assert re.fullmatch(r"sha-[0-9a-f]{40}", image), "the captured smoke names its image by the full sha"
    commit = image[len("sha-"):]
    ev.commits["v1.4.0"] = EvGh.commit(commit)
    use(monkeypatch, FlakyStore({"runs/2026/10/24/r1.json": rec}))
    monkeypatch.setattr(evidence.registry, "digest", lambda image, tag: rec["smoke"].get("digest") or "sha256:" + "1" * 64)
    s = evidence.summary({"name": "svc", "repo": "acme/svc", "image": "ghcr.io/acme/svc"}, "v1.4.0", image)
    assert s.dev["outcome"] == rec["smoke"]["outcome"], "the dev smoke result of the captured record was read"
    assert "no record" not in s.dev["text"] and not unknown_lines(s)


def test_a_captured_verify_record_gives_the_staging_smoke_ac_236_5(ev, waits, monkeypatch):  # AC-236.5, AC-236.7
    import gate_samples
    rec = gate_samples.load_json("runstore-verify-record.json")
    sec = rec["smoke"]
    assert rec["kind"] == "verify" and rec["repo"] == "acme/svc" and sec["env"] in {"dev", "staging"}
    assert re.fullmatch(r"sha-[0-9a-f]{40}", sec["image"])
    ev.commits["v1.4.0"] = EvGh.commit(sec["image"][len("sha-"):])
    use(monkeypatch, FlakyStore({"runs/2026/10/24/r1.json": rec}))
    s = evidence.summary({"name": "svc", "repo": "acme/svc", "image": "ghcr.io/acme/svc"}, "v1.4.0", sec["image"])
    got = getattr(s, sec["env"])
    assert got["outcome"] == sec["outcome"], f"the {sec['env']} smoke result of the captured verify record was read"
    assert not unknown_lines(s)


# ---------------- every other read of the table in design.md: a failed read is UNKNOWN, never a WARNING ----------------

def test_a_failed_tag_commit_read_is_unknown_not_a_warning_ac_236_5(ev, waits, monkeypatch):  # AC-236.5
    use(monkeypatch, FlakyStore(GREEN))
    ev.down.append("commits/v1.4.0")
    s = summary()
    assert any(ln.startswith("UNKNOWN: the release commit of v1.4.0 in acme/shop-api: ") and "502" in ln for ln in s.lines())
    assert not any(ln.startswith("WARNING:") for ln in s.lines()) and s.warning is None
    assert any(u["what"] == "the release commit of v1.4.0 in acme/shop-api" for u in s.data().get("unknown", []))


def test_a_failed_staging_commit_read_is_unknown_not_a_different_commit_warning_ac_236_5(ev, waits, monkeypatch):  # AC-236.5
    use(monkeypatch, FlakyStore(GREEN))
    ev.down.append("commits/bbbbbbb")
    s = summary(staging_tag="sha-bbbbbbb")
    assert any(ln.startswith("UNKNOWN: the commit of staging's tag sha-bbbbbbb in acme/shop-api: ") for ln in s.lines())
    assert not any(ln.startswith("WARNING:") for ln in s.lines()) and s.warning is None


def test_a_failed_registry_digest_read_is_unknown_not_a_warning_ac_236_5(ev, waits, monkeypatch):  # AC-236.5
    rec = dev_rec("r1", f"sha-{E}", staging=stg("passed", f"sha-{E}"))
    rec["smoke"]["digest"] = "sha256:" + "1" * 64
    use(monkeypatch, FlakyStore({"runs/2026/10/24/r1.json": rec}))

    def digest(image, tag):
        raise core.PlatformError(DOWN)
    monkeypatch.setattr(evidence.registry, "digest", digest)
    s = summary()
    assert any(ln.startswith("UNKNOWN: the staging image digest of ") and "502" in ln for ln in s.lines())
    assert not any(ln.startswith("WARNING:") for ln in s.lines()) and s.warning is None


def test_a_failed_trivyignore_read_is_unknown_not_a_warning_ac_236_5(ev, waits, monkeypatch):  # AC-236.5
    use(monkeypatch, FlakyStore(GREEN))
    ev.down.append("contents/.trivyignore.yaml")
    s = summary()
    assert any(ln.startswith("UNKNOWN: .trivyignore.yaml at aaaaaaa of acme/shop-api: ") and "502" in ln for ln in s.lines())
    assert not any(ln.startswith("WARNING:") for ln in s.lines()) and s.warning is None


def test_a_missing_trivyignore_is_a_read_that_found_nothing_not_unknown_ac_236_5(ev, waits, monkeypatch):  # AC-236.5
    use(monkeypatch, FlakyStore(GREEN))                 # the `ev` fixture answers the file with a 404
    s = summary()
    assert not unknown_lines(s) and s.warning is None
    assert s.data().get("unknown") == []
