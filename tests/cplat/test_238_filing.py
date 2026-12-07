"""Spec 238: a test reported `flaky` is filed (AC-238.2), a failed filing changes nothing else (AC-238.3), and the quarantine log lists the
quarantined tests with their issues (AC-238.4).

In-process: `autoissue` (kind `flaky`, `file_once`) and `flakyissue`, with the FakeTracker of spec 088. As subprocesses: `scripts/ci-flaky.py`
against a fake `gh` on PATH (support238).
"""
import json
import re

import pytest

import test_autoissue
from support238 import REPO, RUN_URL, SHA, FakeGh, issue, run_script, shard_report, sig, write_json
from test_autoissue import FakeTracker, ai, clk, tr  # noqa: F401  (fixtures and fake of spec 088)

TEST_ID = "tests/cplat/test_timing.py::test_waits_under_load[3]"
OTHER_ID = "tests/cplat/test_other.py::test_flaky_too"
LONG_ID = "tests/cplat/" + "deep/" * 25 + "test_x.py::test_long_name"
TAIL = "\n".join(f"tail-{n:03d}" for n in range(1, 61))


def flakyissue():
    import flakyissue as mod
    return mod


def mk(ai, test_id=TEST_ID, shard=2, failure=TAIL):  # noqa: F811
    return flakyissue().draft(test_id, shard, SHA, RUN_URL, "777", failure)


# ---------------------------------------------------------------- the flaky kind and the draft (AC-238.2)

def test_the_flaky_kind_has_its_labels_signature_line_and_label_colour_ac_238_2(ai):  # AC-238.2
    assert "flaky" in ai.KINDS
    assert ai.KIND_LABELS["flaky"] == ["bug", "flaky"]
    assert "flaky" in ai.EXTRA_LABELS and len(ai.EXTRA_LABELS["flaky"]) == 2
    assert ai.SIGNATURE_LINE.search(f"Signature: {sig(TEST_ID)}")
    assert ai.raw_signature("flaky", TEST_ID) == sig(TEST_ID)


def test_the_draft_carries_the_signature_title_labels_and_sections_ac_238_2(ai):  # AC-238.2
    d = mk(ai)
    assert d.kind == "flaky" and d.signature == sig(TEST_ID) and d.shape == "platform"
    assert d.title == "[auto] flaky test: " + TEST_ID
    assert d.label_list() == ["triage", "auto-filed", "bug", "flaky"]
    assert d.reason == f"flaky test: {TEST_ID} failed and passed on its rerun at the same commit"
    assert d.command == "pytest tests/cplat" and d.phase == "shard 2/4" and d.run_id == "777"
    assert d.repo == ai.default_repo() and d.environment == []
    assert d.evidence.splitlines() == [f"tail-{n:03d}" for n in range(21, 61)]          # the last 40 lines
    (heading, text), = d.sections
    assert heading == "Test"
    assert text == f"- test id: `{TEST_ID}`\n- shard: 2/4\n- commit: {SHA}\n- ci run: {RUN_URL}"
    assert len(d.comment_lines) == 3 and d.comment_lines[1:] == [f"- commit: {SHA}", f"- ci run: {RUN_URL}"]
    assert re.fullmatch(r"- date: \d{4}-\d{2}-\d{2}", d.comment_lines[0])


def test_a_long_test_id_gives_a_title_of_at_most_100_characters_ac_238_2(ai):  # AC-238.2
    d = mk(ai, LONG_ID)
    assert len(d.title) <= 100 and d.title.startswith("[auto] flaky test: …") and d.title.endswith(LONG_ID[-80:])
    assert d.signature == sig(LONG_ID)                                                  # the signature uses the whole id


def test_file_once_creates_one_issue_with_the_title_labels_and_body_of_the_draft_ac_238_2(ai, tr):  # AC-238.2
    out, reason = ai.file_once(mk(ai), cap_count=lambda repo, window: 0)
    assert reason == "" and out.result == "new"
    (_, repo, title, body, labels), = tr.created()
    assert repo == REPO and title == "[auto] flaky test: " + TEST_ID
    assert labels == ["triage", "auto-filed", "bug", "flaky"]
    assert len(re.findall(r"^Signature: ", body, re.M)) == 1 and f"\nSignature: {sig(TEST_ID)}" in body
    for part in (TEST_ID, "2/4", SHA, RUN_URL, "tail-060", "tail-021"):
        assert part in body, part
    assert "tail-020" not in body


def test_file_once_comments_on_the_oldest_open_issue_with_the_occurrence_ac_238_2(ai, tr):  # AC-238.2
    sig_line = f"Signature: {sig(TEST_ID)}"
    old = tr.add(body=f"first\n\n{sig_line}", labels=("triage", "auto-filed", "bug", "flaky"), created_at="2026-12-01T08:00:00Z")
    tr.add(body=f"second\n\n{sig_line}", labels=("triage", "auto-filed", "bug", "flaky"), created_at="2026-12-03T08:00:00Z")
    tr.cmts[(REPO, old.number)] = [f"**Occurrence 2** of `{sig(TEST_ID)}`"]
    out, reason = ai.file_once(mk(ai), cap_count=lambda repo, window: 0)
    assert reason == "" and out.result == "+1" and not tr.created()
    (_, repo, number, body), = tr.commented()
    assert number == old.number
    lines = body.splitlines()
    assert lines[0] == f"**Occurrence 3** of `{sig(TEST_ID)}`"
    assert any(re.fullmatch(r"- date: \d{4}-\d{2}-\d{2}", ln) for ln in lines) and f"- commit: {SHA}" in lines and f"- ci run: {RUN_URL}" in lines
    assert not any(ln.startswith(("- platform:", "- shape:", "- run:", "- reason:")) for ln in lines)


def test_file_once_counts_the_cap_on_github_and_files_nothing_beyond_it_ac_238_2(ai, tr):  # AC-238.2
    asked = []

    def count(repo, window):
        asked.append((repo, window))
        return 10

    out, reason = ai.file_once(mk(ai), cap_count=count)
    assert out.result == "pending" and "cap of 10" in reason
    assert tr.created() == [] and asked == [(REPO, 24 * 3600)]


def test_a_closed_wontfix_issue_suppresses_the_filing_ac_238_2(ai, tr):  # AC-238.2
    closed = tr.add(body=f"x\n\nSignature: {sig(TEST_ID)}", labels=("flaky", "wontfix"), state="closed", closed_at="2026-12-02T08:00:00Z")
    out, reason = ai.file_once(mk(ai), cap_count=lambda repo, window: 0)
    assert out.result == "suppressed" and out.number == closed.number and tr.created() == []


def test_a_closed_issue_is_reopened_as_a_new_one_that_says_so_ac_238_2(ai, tr):  # AC-238.2
    closed = tr.add(body=f"x\n\nSignature: {sig(TEST_ID)}", labels=("flaky",), state="closed", closed_at="2026-12-02T08:00:00Z")
    out, _ = ai.file_once(mk(ai), cap_count=lambda repo, window: 0)
    assert out.result == "new"
    assert tr.created()[0][3].startswith(f"Seen again after #{closed.number} was closed.")


def test_file_flaky_reports_filed_and_never_raises_ac_238_3(ai, tr, monkeypatch):  # AC-238.3
    monkeypatch.setattr(ai, "gh", lambda args, **kw: (0, json.dumps({"total_count": 0, "items": []}), ""))
    line, result = flakyissue().file_flaky(mk(ai))
    assert result == "new" and "filed" in line and "not filed" not in line
    line, result = flakyissue().file_flaky(mk(ai))
    assert result == "+1" and "filed" in line


def test_file_flaky_says_not_filed_when_the_tracker_or_the_count_fails_ac_238_3(ai, tr, monkeypatch):  # AC-238.3
    monkeypatch.setattr(ai, "gh", lambda args, **kw: (0, json.dumps({"total_count": 0, "items": []}), ""))
    tr.error = ai.TrackerError("GitHub refused: Resource not accessible by integration")
    line, _ = flakyissue().file_flaky(mk(ai))
    assert "not filed: GitHub refused: Resource not accessible by integration" in line
    tr.error = None
    monkeypatch.setattr(ai, "gh", lambda args, **kw: (1, "", "HTTP 500"))                # the cap count fails
    line, _ = flakyissue().file_flaky(mk(ai))
    assert "not filed" in line and tr.created() == []


def test_the_github_cap_count_searches_the_flaky_issues_of_the_last_24_hours_ac_238_2(ai, monkeypatch):  # AC-238.2
    seen = []

    def gh(args, **kw):
        seen.append(args)
        return 0, json.dumps({"total_count": 7, "items": []}), ""

    monkeypatch.setattr(ai, "gh", gh)
    assert flakyissue().github_cap_count(REPO, 24 * 3600) == 7
    (args,) = seen
    q = next(a for a in args if a.startswith("q="))
    assert "search/issues" in args and f"repo:{REPO}" in q and "is:issue" in q
    assert "label:auto-filed" in q and "label:flaky" in q
    assert re.search(r"created:>=\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", q)


# ---------------------------------------------------------------- scripts/ci-flaky.py file (AC-238.2, AC-238.3)

def env_for(gh, **extra):
    env = gh.env()
    env.update({"GITHUB_SHA": SHA, "GITHUB_RUN_ID": "777", "RUN_URL": RUN_URL, "GH_TOKEN": "t0ken", "FORK": "false",
                "GITHUB_EVENT_NAME": "push", **extra})
    return env


def reports(tmp_path, *reruns, shard=2):
    path = tmp_path / f"shard-{shard}.json"
    write_json(path, shard_report(shard, rerun=list(reruns)))
    return path


def rerun(test_id, result="flaky", tail=TAIL):
    return {"id": test_id, "result": result, "tail": tail}


def file_run(tmp_path, gh, *reruns, **extra):
    return run_script("ci-flaky.py", "file", reports(tmp_path, *reruns), env=env_for(gh, **extra))


def test_a_flaky_test_is_filed_as_a_new_issue_and_the_line_says_so_ac_238_2(tmp_path):  # AC-238.2
    gh = FakeGh(tmp_path)
    r = file_run(tmp_path, gh, rerun(TEST_ID))
    assert r.returncode == 0, r.stdout + r.stderr
    assert re.fullmatch(rf"{re.escape(TEST_ID)}: filed https://github.com/{REPO}/issues/\d+ new", r.stdout.strip()), r.stdout
    (created,) = gh.state["issues"]
    assert created["title"] == "[auto] flaky test: " + TEST_ID and len(created["title"]) <= 100
    assert sorted(created["labels"]) == ["auto-filed", "bug", "flaky", "triage"]
    body = created["body"]
    assert re.findall(r"^Signature: (flaky:[0-9a-f]{16})$", body, re.M) == [sig(TEST_ID)]
    for part in (TEST_ID, SHA, RUN_URL, "tail-060", "tail-021", "2/4"):
        assert part in body, part
    assert "tail-020" not in body


def test_a_long_test_id_is_filed_with_a_title_of_at_most_100_characters_ac_238_2(tmp_path):  # AC-238.2
    gh = FakeGh(tmp_path)
    r = file_run(tmp_path, gh, rerun(LONG_ID))
    assert r.returncode == 0, r.stdout + r.stderr
    (created,) = gh.state["issues"]
    assert len(created["title"]) <= 100 and created["title"].endswith(LONG_ID[-80:])
    assert f"Signature: {sig(LONG_ID)}" in created["body"].splitlines()


def test_a_known_flaky_test_gets_one_comment_on_the_oldest_open_issue_ac_238_2(tmp_path):  # AC-238.2
    gh = FakeGh(tmp_path, issues=[issue(1240, TEST_ID, created="2026-12-01T08:00:00Z", comments=[f"**Occurrence 2** of `{sig(TEST_ID)}`"]),
                                  issue(1250, TEST_ID, created="2026-12-03T08:00:00Z")])
    r = file_run(tmp_path, gh, rerun(TEST_ID))
    assert r.returncode == 0, r.stdout + r.stderr
    assert re.fullmatch(rf"{re.escape(TEST_ID)}: filed \S+ \+1", r.stdout.strip()), r.stdout
    issues = {i["number"]: i for i in gh.state["issues"]}
    assert len(issues) == 2 and issues[1250]["comments"] == []
    (comment,) = issues[1240]["comments"][1:]
    assert comment.splitlines()[0] == f"**Occurrence 3** of `{sig(TEST_ID)}`"
    assert f"- commit: {SHA}" in comment and f"- ci run: {RUN_URL}" in comment and re.search(r"- date: \d{4}-\d{2}-\d{2}", comment)


def test_a_wontfix_issue_suppresses_the_filing_and_the_line_names_it_ac_238_2(tmp_path):  # AC-238.2
    gh = FakeGh(tmp_path, issues=[issue(1100, TEST_ID, state="closed", labels=("flaky", "wontfix"), closed="2026-12-02T08:00:00Z")])
    r = file_run(tmp_path, gh, rerun(TEST_ID))
    assert r.returncode == 0 and r.stdout.strip() == f"{TEST_ID}: not filed: suppressed by #1100 (wontfix)", r.stdout
    assert len(gh.state["issues"]) == 1


def test_only_tests_reported_flaky_are_filed_one_line_each_ac_238_2(tmp_path):  # AC-238.2
    gh = FakeGh(tmp_path)
    r = file_run(tmp_path, gh, rerun(OTHER_ID), rerun(TEST_ID), rerun("tests/cplat/test_f.py::test_fails", "failed"))
    assert r.returncode == 0, r.stdout + r.stderr
    lines = r.stdout.strip().splitlines()
    assert len(lines) == 2 and {ln.split(": ")[0] for ln in lines} == {TEST_ID, OTHER_ID}
    assert sorted(i["title"] for i in gh.state["issues"]) == sorted(["[auto] flaky test: " + TEST_ID, "[auto] flaky test: " + OTHER_ID])


def test_reports_without_a_rerun_file_nothing_ac_238_2(tmp_path):  # AC-238.2
    gh = FakeGh(tmp_path)
    path = write_json(tmp_path / "shard-1.json", shard_report(1))
    r = run_script("ci-flaky.py", "file", path, env=env_for(gh))
    assert r.returncode == 0 and r.stdout.strip() == "" and gh.state["issues"] == []


def test_the_cap_is_counted_on_github_over_the_last_24_hours_ac_238_2(tmp_path):  # AC-238.2
    gh = FakeGh(tmp_path, cap_count=9)
    r = file_run(tmp_path, gh, rerun(TEST_ID))
    assert re.search(r": filed \S+ new$", r.stdout.strip()), r.stdout
    queries = [a for call in gh.calls() for a in call if a.startswith("q=") and "created:>=" in a]
    assert queries and "label:flaky" in queries[0] and "label:auto-filed" in queries[0]
    (tmp_path / "again").mkdir()
    gh = FakeGh(tmp_path / "again", cap_count=10)
    r = file_run(tmp_path, gh, rerun(TEST_ID))
    assert r.returncode == 0 and r.stdout.strip().startswith(f"{TEST_ID}: not filed: ") and "cap of 10" in r.stdout
    assert gh.state["issues"] == []


# ---------------------------------------------------------------- filing fails (AC-238.3)

def test_a_pull_request_from_a_fork_files_nothing_and_calls_nothing_ac_238_3(tmp_path):  # AC-238.3
    gh = FakeGh(tmp_path)
    r = file_run(tmp_path, gh, rerun(TEST_ID), rerun(OTHER_ID), FORK="true")
    assert r.returncode == 0, r.stdout + r.stderr
    assert gh.calls() == []
    assert sorted(r.stdout.strip().splitlines()) == sorted(
        f"{i}: not filed: pull request from a fork has a read-only token" for i in (TEST_ID, OTHER_ID))


@pytest.mark.parametrize("reason", ["HTTP 403: Resource not accessible by integration", "HTTP 500: server error"])
def test_a_refused_filing_exits_0_and_the_log_says_not_filed_with_the_reason_ac_238_3(tmp_path, reason):  # AC-238.3
    gh = FakeGh(tmp_path, fail=reason)
    r = file_run(tmp_path, gh, rerun(TEST_ID))
    assert r.returncode == 0, r.stdout + r.stderr
    line = r.stdout.strip()
    assert line.startswith(f"{TEST_ID}: not filed: ") and len(line) > len(f"{TEST_ID}: not filed: ")
    assert "Traceback" not in r.stdout + r.stderr


def test_a_missing_gh_exits_0_and_says_not_filed_ac_238_3(tmp_path):  # AC-238.3
    gh = FakeGh(tmp_path)
    env = env_for(gh)
    env["PATH"] = "/nonexistent-dir"
    r = run_script("ci-flaky.py", "file", reports(tmp_path, rerun(TEST_ID)), env=env)
    assert r.returncode == 0 and r.stdout.strip().startswith(f"{TEST_ID}: not filed: "), r.stdout + r.stderr


def test_a_failed_filing_of_one_test_does_not_stop_the_others_ac_238_3(tmp_path):  # AC-238.3
    gh = FakeGh(tmp_path, issues=[issue(1100, TEST_ID, state="closed", labels=("flaky", "wontfix"), closed="2026-12-02T08:00:00Z")])
    r = file_run(tmp_path, gh, rerun(TEST_ID), rerun(OTHER_ID))
    lines = r.stdout.strip().splitlines()
    assert r.returncode == 0 and len(lines) == 2
    assert f"{TEST_ID}: not filed: suppressed by #1100 (wontfix)" in lines
    assert any(ln.startswith(f"{OTHER_ID}: filed ") for ln in lines)


# ---------------------------------------------------------------- record and quarantine-log

def test_record_writes_the_durations_and_the_reruns_ac_238_2(tmp_path):  # AC-238.2
    gh = FakeGh(tmp_path)
    r1 = write_json(tmp_path / "s1.json", shard_report(1, durations={"a::x": 1.5, "a::y": 2.0}))
    r2 = write_json(tmp_path / "s2.json", shard_report(2, durations={"b::z": 0.5}, rerun=[rerun(TEST_ID), rerun(OTHER_ID, "failed")]))
    d, rr = tmp_path / "durations.json", tmp_path / "reruns.json"
    r = run_script("ci-flaky.py", "record", r1, r2, "--durations-out", d, "--reruns-out", rr, env=env_for(gh))
    assert r.returncode == 0, r.stdout + r.stderr
    dur = json.loads(d.read_text(encoding="utf-8"))
    assert dur == {"schema": 1, "sha": SHA, "run_id": "777", "durations": {"a::x": 1.5, "a::y": 2.0, "b::z": 0.5}}
    data = json.loads(rr.read_text(encoding="utf-8"))
    assert data["schema"] == 1 and data["sha"] == SHA and data["run_id"] == "777" and "event" in data
    assert sorted(data["reruns"], key=lambda x: x["id"]) == sorted(
        [{"id": TEST_ID, "shard": 2, "result": "flaky"}, {"id": OTHER_ID, "shard": 2, "result": "failed"}], key=lambda x: x["id"])


def test_record_writes_no_reruns_file_when_nothing_was_rerun_ac_238_2(tmp_path):  # AC-238.2
    gh = FakeGh(tmp_path)
    r1 = write_json(tmp_path / "s1.json", shard_report(1, durations={"a::x": 1.5}))
    d, rr = tmp_path / "durations.json", tmp_path / "reruns.json"
    r = run_script("ci-flaky.py", "record", r1, "--durations-out", d, "--reruns-out", rr, env=env_for(gh))
    assert r.returncode == 0, r.stdout + r.stderr
    assert d.exists() and not rr.exists()


def test_the_quarantine_log_lists_each_test_with_its_issue_and_result_ac_238_4(tmp_path):  # AC-238.4
    gh = FakeGh(tmp_path)
    q1, q2, q3 = "t::passes", "t::fails", "t::never_ran"
    rep = shard_report(0, collected=[q1, q2, q3], ran=[q1, q2], quarantined=[q1, q2, q3],
                       quarantine_issues={q1: 1240, q2: 1241, q3: 1242}, failed={q2: "boom"})
    path = write_json(tmp_path / "shard-q.json", rep)
    r = run_script("ci-flaky.py", "quarantine-log", path, env=env_for(gh))
    assert r.returncode == 0, r.stdout + r.stderr
    lines = r.stdout.strip().splitlines()
    assert lines[0] == "quarantined tests: 3"
    assert sorted(lines[1:]) == sorted(["#1240 passed t::passes", "#1241 failed t::fails", "#1242 failed t::never_ran"])


def test_the_quarantine_log_of_an_empty_quarantine_says_zero_ac_238_4(tmp_path):  # AC-238.4
    gh = FakeGh(tmp_path)
    path = write_json(tmp_path / "shard-q.json", shard_report(0))
    r = run_script("ci-flaky.py", "quarantine-log", path, env=env_for(gh))
    assert r.returncode == 0 and r.stdout.strip() == "quarantined tests: 0"


def test_the_quarantine_log_exits_0_for_a_missing_report_ac_238_4(tmp_path):  # AC-238.4
    gh = FakeGh(tmp_path)
    r = run_script("ci-flaky.py", "quarantine-log", tmp_path / "missing.json", env=env_for(gh))
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_spec_088_filing_tests_still_load_the_new_draft_fields_ac_238_2(ai):  # AC-238.2
    old = {"kind": "platform", "signature": "platform:0123456789abcdef", "reason": "r", "command": "c", "phase": "p"}
    d = ai.Draft.from_payload(old)
    assert hasattr(d, "title") and hasattr(d, "comment_lines")
    assert d.title is None and d.comment_lines is None
    assert test_autoissue.PLATFORM_REPO == REPO
